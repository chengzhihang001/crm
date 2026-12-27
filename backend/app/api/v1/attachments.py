"""
统一附件：按业务类型+业务ID 挂到客户/联系人/合同/服务单/节点/案件/收款/费用/付款等
权限：按业务实体所属模块校验权限点（读→module:view，写→module:write）
上传：流式写入并限制大小（settings.MAX_FILE_SIZE），禁止可执行/可渲染脚本类后缀
"""
import hashlib
import hmac
import re
import time
import uuid
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.api.common import d, get_me, has_perm, ok, resolve_scoped_target
from app.models.customer_ext import Attachment
from app.models.user import User

router = APIRouter()  # -> /attachments

BACKEND_DIR = Path(__file__).resolve().parents[3]
UPLOAD_ROOT = BACKEND_DIR / '_runtime' / 'uploads'
ALLOWED_TYPES = {'customer', 'contact', 'contract', 'service', 'service_stage', 'case', 'payment',
                 'expense', 'payout', 'approval', 'partner', 'follow_record', 'case_note'}

# 业务实体 → 权限模块（用于接口级权限点校验）
ENTITY_MODULE = {
    'customer': 'customer', 'contact': 'customer', 'follow_record': 'customer',
    'service': 'service', 'service_stage': 'service',
    'case': 'case', 'case_note': 'case',
    'payment': 'payment',
    'contract': 'opportunity',
    'expense': 'finance', 'payout': 'finance',
    'approval': 'approval',
    'partner': 'basedata',
}

# 后缀格式：小写字母数字，1~10 位（如 .pdf / .docx）
_SUFFIX_RE = re.compile(r'^\.[a-z0-9]{1,10}$')

# 禁止上传的可执行/可在浏览器渲染执行脚本的扩展名
BLOCKED_SUFFIXES = {
    '.html', '.htm', '.xhtml', '.shtml', '.svg', '.xml',
    '.js', '.mjs', '.cjs', '.jsp', '.php', '.asp', '.aspx',
    '.exe', '.dll', '.com', '.bat', '.cmd', '.ps1', '.vbs', '.vbe', '.jsx', '.jse',
    '.msi', '.scr', '.pif', '.hta', '.jar', '.sh', '.py', '.pl', '.rb', '.lnk',
}

# 允许在浏览器内联预览的类型（其余类型强制下载，避免上传文件被当作网页执行）
INLINE_TYPES = {'image/jpeg', 'image/png', 'image/gif', 'image/webp', 'application/pdf'}

# 附件签名下载链接默认有效期（秒）：24 小时
UPLOAD_SIGN_TTL_SECONDS = 24 * 60 * 60


def sign_upload_relpath(relpath: str, exp: int) -> str:
    """计算上传相对路径与过期时间的 HMAC-SHA256 签名（hex 前 32 位）。

    Args:
        relpath: 相对上传根目录的文件路径（正斜杠分隔，无前导斜杠）。
        exp: 过期时间的 Unix 秒时间戳。

    Returns:
        str: 32 位十六进制签名字符串。
    """
    msg = f"{relpath}:{int(exp)}".encode('utf-8')
    return hmac.new(str(settings.SECRET_KEY).encode('utf-8'), msg, hashlib.sha256).hexdigest()[:32]


def build_signed_upload_url(file_url: Optional[str], ttl: int = UPLOAD_SIGN_TTL_SECONDS) -> Optional[str]:
    """为附件相对地址生成带 HMAC 签名的下载 URL（对已有 exp/sign 参数幂等）。

    幂等规则：先剥离原 URL 中的 exp 与 sign 查询参数，再追加新的 exp 与 sign；
    非 /uploads/ 开头的地址（如空值或历史外链）原样返回，不做签名。

    Args:
        file_url: 数据库中保存的附件访问地址（可带旧查询串）。
        ttl: 签名有效期秒数，默认 24 小时。

    Returns:
        Optional[str]: 形如 /uploads/xxx/yyy.pdf?exp=...&sign=... 的签名地址。
    """
    if not file_url:
        return file_url
    raw = str(file_url)
    if not raw.startswith('/uploads/'):
        return raw
    parts = urlsplit(raw)
    rel_path = unquote(parts.path[len('/uploads/'):]).replace('\\', '/').lstrip('/')
    kept = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k not in ('exp', 'sign')]
    exp_ts = int(time.time()) + int(ttl)
    kept.append(('exp', str(exp_ts)))
    kept.append(('sign', sign_upload_relpath(rel_path, exp_ts)))
    return f"{parts.path}?{urlencode(kept)}"


def _dict(a: Attachment, db=None) -> dict:
    file_url = a.file_url
    if not file_url and a.file_path:
        # 兼容历史仅记录本地绝对路径的附件：推导出上传目录相对 URL 后再签名
        try:
            rel = Path(a.file_path).resolve().relative_to(UPLOAD_ROOT.resolve())
            file_url = f"/uploads/{rel.as_posix()}"
        except (ValueError, OSError):
            file_url = None
    return {
        "id": a.id, "entity_type": a.entity_type, "entity_id": a.entity_id,
        "file_name": a.file_name, "file_path": a.file_path,
        "file_url": build_signed_upload_url(file_url),
        "file_size": a.file_size, "mime_type": a.mime_type, "remark": a.remark,
        "uploaded_by": a.uploaded_by, "created_at": d(a.created_at),
    }


def _require_entity_perm(me: User, entity_type: str, action: str) -> None:
    """按业务实体所属模块校验权限点。

    Args:
        me: 当前登录用户。
        entity_type: 附件挂载的业务类型。
        action: 操作类型，view 或 write。

    Raises:
        HTTPException: 不支持的业务类型返回 400，无权限返回 403。
    """
    module = ENTITY_MODULE.get(entity_type)
    if not module:
        raise HTTPException(400, f"不支持的业务类型：{entity_type}")
    code = f"{module}:{action}"
    if not has_perm(me, code):
        raise HTTPException(403, f"无权限：{code}")


def _safe_suffix(filename: str) -> str:
    """校验并返回安全的文件后缀。

    Args:
        filename: 上传的原始文件名。

    Returns:
        str: 规范化后缀（可能为空字符串）。

    Raises:
        HTTPException: 后缀非法或属于禁止上传类型时返回 400。
    """
    suffix = Path(str(filename or '')).suffix.lower()
    if not suffix:
        return ''
    if not _SUFFIX_RE.match(suffix):
        raise HTTPException(400, f"不支持的文件后缀：{suffix}")
    if suffix in BLOCKED_SUFFIXES:
        raise HTTPException(400, f"禁止上传该类型文件：{suffix}")
    return suffix


@router.get("", response_model=dict)
async def list_attachments(entity_type: str = Query(...), entity_id: int = Query(...),
                           db: Session = Depends(get_db), me: User = Depends(get_me)):
    """查询某业务对象的附件列表（返回带时效签名的 file_url）"""
    _require_entity_perm(me, entity_type, 'view')
    resolve_scoped_target(db, me, entity_type, entity_id)
    rows = db.query(Attachment).filter(
        Attachment.entity_type == entity_type, Attachment.entity_id == entity_id,
        Attachment.is_deleted == 0
    ).order_by(Attachment.id.desc()).all()
    return ok([_dict(a) for a in rows])


@router.post("/upload", response_model=dict)
async def upload_attachment(entity_type: str = Form(...), entity_id: int = Form(...),
                            file: UploadFile = File(...), remark: str = Form(None),
                            db: Session = Depends(get_db), me: User = Depends(get_me)):
    """上传附件（流式落盘，超过 settings.MAX_FILE_SIZE 返回 413，危险后缀返回 400）"""
    if entity_type not in ALLOWED_TYPES:
        raise HTTPException(400, f"不支持的业务类型：{entity_type}")
    _require_entity_perm(me, entity_type, 'write')
    if not file or not file.filename:
        raise HTTPException(400, "请选择文件")
    resolve_scoped_target(db, me, entity_type, entity_id)
    display_name = Path(str(file.filename)).name or '未命名文件'
    suffix = _safe_suffix(display_name)
    stored_name = f"{uuid.uuid4().hex}{suffix}"
    target_dir = UPLOAD_ROOT / entity_type / str(entity_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = target_dir / stored_name

    # 流式写入并限制大小，避免大文件一次性读入内存
    size = 0
    try:
        with open(target_path, 'wb') as f:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > settings.MAX_FILE_SIZE:
                    raise HTTPException(
                        413,
                        f"文件超过大小限制（{settings.MAX_FILE_SIZE // (1024 * 1024)}MB）"
                    )
                f.write(chunk)
    except HTTPException:
        target_path.unlink(missing_ok=True)
        raise
    except OSError:
        target_path.unlink(missing_ok=True)
        raise HTTPException(500, "文件保存失败")

    a = Attachment(
        entity_type=entity_type, entity_id=entity_id, file_name=display_name,
        file_path=str(target_path).replace('\\', '/'),
        file_url=f"/uploads/{entity_type}/{entity_id}/{stored_name}",
        file_size=size, mime_type=file.content_type, remark=remark, uploaded_by=me.id,
    )
    db.add(a)
    db.commit()
    db.refresh(a)
    return ok(_dict(a), "上传成功")


@router.post("/link", response_model=dict)
async def link_attachment(data: dict = Body(...), db: Session = Depends(get_db), me: User = Depends(get_me)):
    """关联已存在的附件（仅允许关联上传目录内的地址，防止伪造外链）"""
    if data.get('entity_type') not in ALLOWED_TYPES or not data.get('entity_id') or not data.get('file_name'):
        raise HTTPException(400, "缺少附件信息")
    _require_entity_perm(me, data['entity_type'], 'write')
    resolve_scoped_target(db, me, data['entity_type'], int(data['entity_id']))

    raw_file_url = str(data.get('file_url') or '')
    file_url = ''
    if raw_file_url:
        # 仅按 ? 前的路径部分校验合法性（允许传入已签名的 URL，落库时剥离签名参数以便统一重签）
        clean_url = urlsplit(raw_file_url).path
        if not clean_url.startswith('/uploads/') or '..' in clean_url.split('/'):
            raise HTTPException(400, "附件地址不合法")
        file_url = clean_url
    file_path = data.get('file_path')
    if file_path:
        try:
            resolved = Path(str(file_path)).resolve()
        except OSError:
            raise HTTPException(400, "附件路径不合法")
        if UPLOAD_ROOT.resolve() not in resolved.parents:
            raise HTTPException(400, "附件路径不合法")

    a = Attachment(
        entity_type=data['entity_type'], entity_id=int(data['entity_id']),
        file_name=Path(str(data['file_name'])).name, file_path=file_path,
        file_url=file_url, file_size=data.get('file_size'),
        mime_type=data.get('mime_type'), remark=data.get('remark'), uploaded_by=me.id,
    )
    db.add(a)
    db.commit()
    db.refresh(a)
    return ok(_dict(a), "已关联附件")


@router.delete("/{attachment_id}", response_model=dict)
async def delete_attachment(attachment_id: int, db: Session = Depends(get_db), me: User = Depends(get_me)):
    """删除附件（需对应模块写权限且数据在范围内）"""
    a = db.query(Attachment).filter(Attachment.id == attachment_id, Attachment.is_deleted == 0).first()
    if not a:
        raise HTTPException(404, "附件不存在")
    _require_entity_perm(me, a.entity_type, 'write')
    resolve_scoped_target(db, me, a.entity_type, a.entity_id)
    a.is_deleted = 1
    db.commit()
    return ok(None, "删除成功")
