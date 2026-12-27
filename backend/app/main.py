"""
CRM系统主应用入口
"""
import hmac
import logging
import mimetypes
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import or_

from app.api.v1 import api_router
from app.api.v1.attachments import INLINE_TYPES, UPLOAD_ROOT, sign_upload_relpath
from app.core.config import settings
from app.core.database import engine, Base, SessionLocal
from app.models.customer_ext import Attachment

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    应用生命周期管理
    """
    # 启动时创建数据库表
    Base.metadata.create_all(bind=engine)
    yield
    # 关闭时清理资源


# 创建FastAPI应用实例（生产环境关闭 Swagger/OpenAPI 文档，仅 DEBUG=true 时开放）
app = FastAPI(
    title=settings.PROJECT_NAME,
    description="CRM客户关系管理系统API",
    version=settings.VERSION,
    docs_url="/docs" if settings.DEBUG else None,
    redoc_url="/redoc" if settings.DEBUG else None,
    openapi_url="/openapi.json" if settings.DEBUG else None,
    lifespan=lifespan
)

# 配置CORS（仅允许配置的前端来源，方法与请求头使用显式白名单）
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


# 健康检查端点
@app.get("/health", tags=["健康检查"])
async def health_check():
    """健康检查接口"""
    return {
        "code": 200,
        "message": "服务运行正常",
        "data": {
            "status": "healthy",
            "version": settings.VERSION
        }
    }


# 注册API路由
app.include_router(api_router, prefix=settings.API_V1_STR)

# 附件签名下载（替换公开静态挂载：必须携带有效 exp/sign，防路径穿越；非图片/PDF 强制下载）
UPLOAD_DIR = UPLOAD_ROOT.resolve()
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


def _is_deleted_attachment(relpath: str, resolved: Path) -> bool:
    """判断请求路径对应的附件是否已作废（软删除），用于让已发出的签名链接立即失效。

    历史落库格式不统一，因此按同一相对路径生成多组候选值做等值匹配：
    ``attachments.file_path`` 可能是 ``/uploads/xxx``、``xxx``（相对上传根目录）或
    绝对路径（当前上传接口写入的形式），``attachments.file_url`` 则是 ``/uploads/xxx``。

    放行策略：命中记录中存在未删除的附件（``is_deleted=0``）或表中完全没有该路径的
    记录（如前端静态资源、导入模板等非附件资源）时放行，保持原有行为；仅当命中的
    记录全部已作废时判定为需要拒绝。

    Args:
        relpath: 请求的文件相对上传根目录路径（正斜杠、无前导斜杠）。
        resolved: 请求路径解析后的绝对路径。

    Returns:
        bool: True 表示附件已作废，应拒绝下载。
    """
    rel = (relpath or '').replace('\\', '/').lstrip('/')
    path_candidates = {rel, f"/uploads/{rel}", f"uploads/{rel}", resolved.as_posix()}
    url_candidates = {rel, f"/{rel}", f"/uploads/{rel}"}
    db = SessionLocal()
    try:
        rows = (db.query(Attachment.is_deleted)
                .filter(or_(Attachment.file_path.in_(list(path_candidates)),
                            Attachment.file_url.in_(list(url_candidates))))
                .all())
    finally:
        db.close()
    if not rows:
        return False
    return all(int(is_deleted or 0) == 1 for (is_deleted,) in rows)


@app.get("/uploads/{file_path:path}", include_in_schema=False)
async def download_signed_upload(
    file_path: str,
    exp: Optional[str] = Query(None, description="过期时间（Unix 秒）"),
    sign: Optional[str] = Query(None, description="HMAC 签名（hex 前 32 位）"),
) -> FileResponse:
    """带 HMAC 签名验证的附件下载接口。

    校验顺序：exp/sign 存在性与有效期 → HMAC 签名一致性（compare_digest）→
    解析后真实路径必须位于 uploads 根目录内（防路径穿越）→ 附件作废状态校验
    （已软删除的附件即使签名未过期也拒绝下载）→ 文件存在性检查。

    Args:
        file_path: 相对 uploads 根目录的文件路径（由 Starlette 完成 URL 解码）。
        exp: 过期 Unix 秒字符串。
        sign: 32 位十六进制 HMAC 签名。

    Returns:
        FileResponse: 文件响应，附带 nosniff 与 Content-Disposition 安全响应头。

    Raises:
        HTTPException: 参数缺失/过期返回 401；签名错误/越界/附件已作废返回 403；
            文件不存在返回 404。
    """
    if not exp or not sign:
        raise HTTPException(status_code=401, detail="缺少附件下载签名参数")
    try:
        exp_ts = int(exp)
    except (TypeError, ValueError):
        raise HTTPException(status_code=401, detail="无效的下载过期时间")
    if exp_ts < int(time.time()):
        raise HTTPException(status_code=401, detail="下载链接已过期")

    relpath = str(file_path or '').replace('\\', '/').lstrip('/')
    expected = sign_upload_relpath(relpath, exp_ts)
    if not hmac.compare_digest(expected, str(sign)):
        raise HTTPException(status_code=403, detail="附件下载签名无效")

    try:
        resolved = (UPLOAD_DIR / file_path).resolve()
    except OSError:
        raise HTTPException(status_code=403, detail="文件路径不合法")
    if resolved == UPLOAD_DIR or UPLOAD_DIR not in resolved.parents:
        raise HTTPException(status_code=403, detail="禁止访问上传目录外的文件")
    # 附件作废后签名链接立即失效（不物理删除文件，保留证据材料可追溯）
    if _is_deleted_attachment(relpath, resolved):
        # 仅记录相对路径，绝不记录 exp/sign，避免日志泄露仍在有效期内的下载凭证
        logger.warning("拒绝下载已作废附件：relpath=%s", relpath)
        raise HTTPException(status_code=403, detail="附件已作废，无法下载")
    if not resolved.is_file():
        raise HTTPException(status_code=404, detail="文件不存在")

    media_type = mimetypes.guess_type(resolved.name)[0] or "application/octet-stream"
    content_type = media_type.split(";")[0].strip().lower()
    disposition = "inline" if content_type in INLINE_TYPES else "attachment"
    return FileResponse(
        path=str(resolved),
        media_type=media_type,
        filename=resolved.name,
        headers={"X-Content-Type-Options": "nosniff"},
        content_disposition_type=disposition,
    )


def mount_frontend_dist() -> bool:
    """在生产模式下托管前端构建产物（SPA 路由回退到 index.html）。

    仅在 SERVE_FRONTEND=true 且 dist 目录存在时挂载；所有 API、健康检查与 /uploads
    路由均已在上方注册，优先于兜底路由匹配，不受影响。

    Returns:
        bool: 成功挂载返回 True，否则返回 False。
    """
    if not settings.SERVE_FRONTEND:
        return False
    if settings.FRONTEND_DIST_DIR.strip():
        dist_dir = Path(settings.FRONTEND_DIST_DIR).resolve()
    else:
        # backend/app/main.py -> parents[2] 为项目根目录
        dist_dir = (Path(__file__).resolve().parents[2] / "frontend" / "dist").resolve()
    index_file = dist_dir / "index.html"
    if not index_file.is_file():
        return False

    # 前端构建资源目录兼容：本项目 Vite 配置 assetsDir 为 static，同时兼容默认 assets
    for sub_name in ("static", "assets"):
        sub_dir = dist_dir / sub_name
        if sub_dir.is_dir():
            app.mount(f"/{sub_name}", StaticFiles(directory=str(sub_dir)), name=f"frontend_{sub_name}")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str) -> FileResponse:
        """返回前端静态资源或回退到 SPA 入口 index.html。

        Args:
            full_path: 请求路径（不含前导斜杠）。

        Returns:
            FileResponse: 静态文件或 index.html。
        """
        clean_path = (full_path or "").strip("/")
        if clean_path in ("health", "docs", "redoc", "openapi.json") or clean_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        if clean_path:
            try:
                candidate = (dist_dir / clean_path).resolve()
            except OSError:
                candidate = dist_dir
            if candidate.is_file() and dist_dir in candidate.parents:
                return FileResponse(path=str(candidate))
        # index.html 禁止强缓存，确保发布新版本后浏览器拿到最新资源引用
        return FileResponse(path=str(index_file), headers={"Cache-Control": "no-cache"})

    return True


# 生产一体化挂载（开发模式 SERVE_FRONTEND=False 时为空操作）
mount_frontend_dist()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "app.main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=settings.DEBUG
    )
