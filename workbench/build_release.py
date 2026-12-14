#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""工作台 发布构建脚本：内置运行时 + Inno Setup 安装包。

构建流程：
    1. 版本一致性预检（界面版本号、更新日志、安装脚本）；
    2. 回归测试（tests/test_core.py）；
    3. 准备内置 Python 3.12 运行时并安装 requirements.txt 依赖；
    4. 安装企业微信命令行依赖，复制内置 Node 运行时；
    5. 组装绿色发布目录 dist/工作台_vX.Y.Z；
    6. 打包真实配置、本机初始数据与立案账号明文种子（内部安装包，换机即用）；
    7. 调用 Inno Setup 编译中文安装包。

用法：
    python build_release.py
    python build_release.py --skip-tests
"""

from __future__ import annotations

import argparse
import json
import logging
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Sequence

import court_query

# ---------------------------------------------------------------------------
# 构建常量
# ---------------------------------------------------------------------------
APP_NAME: str = "工作台"
APP_VERSION: str = "1.11.15"

PROJECT_ROOT: Path = Path(__file__).resolve().parent
BUILD_ROOT: Path = PROJECT_ROOT / "_build"
DIST_ROOT: Path = PROJECT_ROOT / "dist"
DIST_APP_DIR: Path = DIST_ROOT / f"{APP_NAME}_v{APP_VERSION}"
INSTALLER_DIR: Path = PROJECT_ROOT / "installer"
SETUP_PATH: Path = INSTALLER_DIR / "setup.iss"
INSTALLER_PATH: Path = DIST_ROOT / f"{APP_NAME}_安装包_v{APP_VERSION}.exe"

# 内置 Python 运行时（嵌入式发行版，免安装、可随程序分发）
PY_VERSION: str = "3.12.10"
PY_EMBED_URL: str = (
    f"https://www.python.org/ftp/python/{PY_VERSION}/python-{PY_VERSION}-embed-amd64.zip"
)
GET_PIP_URL: str = "https://bootstrap.pypa.io/get-pip.py"
PIP_MIRROR: str = "https://pypi.tuna.tsinghua.edu.cn/simple"

# 需要随安装包分发的程序文件（个人数据与构建产物不在其中）
APP_FILES: tuple[str, ...] = (
    "main.py",
    "server.py",
    "court_query.py",
    "start.bat",
    "requirements.txt",
    "static",
    "更新日志.md",
    "部署与授权指南.md",
    "开发文档.md",
)

# 首次安装随包落地的业务数据：安装时仅复制到不存在的目标，升级安装不覆盖个人数据
INITIAL_FILES: tuple[str, ...] = ("aliases.json", "state.json", "notes_index.json")
INITIAL_DATA_DIRS: tuple[str, ...] = (
    "sheet_cache",
    "uploads",
    "待归档",
    "recognized",
    "daily_report",
    "backup",
)
# 企微登录凭证：只带凭证文件，不带 29 MB 运行日志
WECOM_CREDENTIAL_FILES: tuple[str, ...] = (
    "config/.encryption_key",
    "config/credentials.enc",
)
# 初始数据在发布目录中的容器目录名（与安装脚本中的常量保持一致）
INITIAL_DATA_DIRNAME: str = "initial_data"
# 立案账号明文种子文件名（与 court_query.SEED_FILENAME 一致）
ACCOUNTS_SEED_NAME: str = court_query.SEED_FILENAME

# 运行时导入自检清单
IMPORT_CHECK_MODULES: tuple[str, ...] = (
    "webview",
    "rapidocr_onnxruntime",
    "PIL",
    "numpy",
    "fitz",
    "docx",
    "openpyxl",
    "xlrd",
    "playwright",
)

LOGGER: logging.Logger = logging.getLogger("build_release")


class BuildError(RuntimeError):
    """构建流程中的致命错误。"""


def run_checked(
    command: Sequence[str], *, cwd: Path | None = None, timeout: int | None = None
) -> None:
    """执行外部命令，非零退出码直接抛出构建错误。

    Args:
        command: 参数序列（不经过 shell）。
        cwd: 命令工作目录，默认项目根目录。
        timeout: 超时秒数，None 表示不限制。

    Raises:
        BuildError: 命令无法启动或返回非零退出码。
    """
    display = " ".join(str(item) for item in command)
    LOGGER.info("执行命令: %s", display)
    try:
        completed = subprocess.run(
            [str(item) for item in command],
            cwd=str(cwd or PROJECT_ROOT),
            timeout=timeout,
            check=False,
        )
    except OSError as exc:
        raise BuildError(f"命令无法启动: {display}（{exc}）") from exc
    if completed.returncode != 0:
        raise BuildError(f"命令执行失败（退出码 {completed.returncode}）: {display}")


def run_shell_checked(
    command: str, *, cwd: Path | None = None, timeout: int | None = None
) -> None:
    """经系统 shell 执行命令行字符串（用于 npm.cmd 等批处理入口）。

    Args:
        command: 完整命令行，含引号的路径需自行加双引号。
        cwd: 命令工作目录，默认项目根目录。
        timeout: 超时秒数，None 表示不限制。

    Raises:
        BuildError: 命令返回非零退出码。
    """
    LOGGER.info("执行命令: %s", command)
    completed = subprocess.run(
        command,
        cwd=str(cwd or PROJECT_ROOT),
        shell=True,
        timeout=timeout,
        check=False,
    )
    if completed.returncode != 0:
        raise BuildError(
            f"命令执行失败（退出码 {completed.returncode}）: {command}"
        )


def download(url: str, target: Path) -> None:
    """下载文件到目标路径，已存在时跳过。

    Args:
        url: 下载地址。
        target: 本地保存路径。

    Raises:
        BuildError: 下载失败或文件为空。
    """
    if target.is_file() and target.stat().st_size > 0:
        LOGGER.info("已存在缓存文件: %s", target)
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    LOGGER.info("开始下载: %s", url)
    try:
        with urllib.request.urlopen(url, timeout=120) as response, \
                target.open("wb") as stream:
            shutil.copyfileobj(response, stream)
    except OSError as exc:
        raise BuildError(f"下载失败: {url}（{exc}）") from exc
    if target.stat().st_size == 0:
        raise BuildError(f"下载结果为空文件: {url}")


def ensure_embed_python() -> Path:
    """准备内置 Python 嵌入式运行时（含 pip 与 site-packages 配置）。

    Returns:
        内置 python.exe 的缓存路径。

    Raises:
        BuildError: 解压失败、_pth 配置失败或 pip 引导失败。
    """
    cache_dir = BUILD_ROOT / f"python-{PY_VERSION}-embed-amd64"
    python_exe = cache_dir / "python.exe"
    if not python_exe.is_file():
        archive = BUILD_ROOT / f"python-{PY_VERSION}-embed-amd64.zip"
        download(PY_EMBED_URL, archive)
        cache_dir.mkdir(parents=True, exist_ok=True)
        LOGGER.info("解压内置 Python 运行时到: %s", cache_dir)
        with zipfile.ZipFile(archive) as zf:
            zf.extractall(cache_dir)

    # 嵌入式发行版默认不加载 site-packages，需在 _pth 中显式声明
    pth_files = sorted(cache_dir.glob("python*._pth"))
    if not pth_files:
        raise BuildError("内置 Python 缺少 _pth 配置文件，无法启用 site-packages")
    zip_names = sorted(path.name for path in cache_dir.glob("python*.zip"))
    pth_content = "\n".join(
        [*zip_names, ".", r"Lib\site-packages", "import site", ""]
    )
    pth_files[0].write_text(pth_content, encoding="utf-8")
    (cache_dir / "Lib" / "site-packages").mkdir(parents=True, exist_ok=True)

    # 引导 pip（嵌入式发行版不带 pip）
    if not (cache_dir / "Lib" / "site-packages" / "pip").is_dir():
        get_pip = BUILD_ROOT / "get-pip.py"
        download(GET_PIP_URL, get_pip)
        run_checked([python_exe, get_pip, "--no-warn-script-location", "-i", PIP_MIRROR])

    LOGGER.info("内置 Python 运行时就绪: %s", python_exe)
    return python_exe


def install_python_deps(python_exe: Path) -> None:
    """把 requirements.txt 的全部依赖安装进内置 Python。

    Args:
        python_exe: 内置 Python 解释器。

    Raises:
        BuildError: 依赖安装失败。
    """
    requirements = PROJECT_ROOT / "requirements.txt"
    if not requirements.is_file():
        raise BuildError("未找到 requirements.txt")
    # 嵌入式发行版安装的 pip 不自带 setuptools；pywebview 依赖 proxy_tools
    # 只有源码包，需要 setuptools 构建后端。
    run_checked(
        [
            python_exe,
            "-m",
            "pip",
            "install",
            "--no-warn-script-location",
            "--no-cache-dir",
            "setuptools",
            "wheel",
            "-i",
            PIP_MIRROR,
        ],
        timeout=600,
    )
    run_checked(
        [
            python_exe,
            "-m",
            "pip",
            "install",
            "--no-warn-script-location",
            "--no-cache-dir",
            "-r",
            requirements,
            "-i",
            PIP_MIRROR,
        ],
        timeout=3600,
    )


def verify_python_deps(python_exe: Path) -> None:
    """在目标解释器中逐项导入运行时依赖，确认安装完整。

    Args:
        python_exe: 内置 Python 解释器。

    Raises:
        BuildError: 任一模块导入失败。
    """
    code = (
        "import importlib\n"
        "mods = %r\n"
        "for name in mods:\n"
        "    importlib.import_module(name)\n"
        "print('deps-ok')\n"
    ) % (IMPORT_CHECK_MODULES,)
    run_checked([python_exe, "-c", code], timeout=600)
    LOGGER.info("内置 Python 依赖导入自检通过（%d 项）", len(IMPORT_CHECK_MODULES))


def install_wecom_cli() -> Path:
    """安装企业微信命令行到 tools/wecom，用于随安装包分发。

    Returns:
        本地 node_modules 目录。

    Raises:
        BuildError: 未找到 npm 或安装后缺少 CLI 入口。
    """
    npm = shutil.which("npm")
    if not npm:
        raise BuildError("未找到 npm，请先安装 Node.js 18+")
    prefix = PROJECT_ROOT / "tools" / "wecom"
    command = (
        f'"{npm}" install --prefix "{prefix}" --omit=dev --no-audit --no-fund'
    )
    run_shell_checked(command, timeout=1800)
    entry = prefix / "node_modules" / "@wecom" / "cli" / "bin" / "wecom.js"
    if not entry.is_file():
        raise BuildError(f"企业微信命令行安装不完整，缺少入口: {entry}")
    LOGGER.info("企业微信命令行就绪: %s", entry)
    return prefix / "node_modules"


def copy_node_runtime(app_dir: Path) -> None:
    """复制系统 Node 可执行文件作为内置运行时。

    Args:
        app_dir: 发布目录。

    Raises:
        BuildError: 未找到 node.exe。
    """
    node_exe = shutil.which("node")
    if not node_exe:
        raise BuildError("未找到 Node.js，请先安装 Node.js 18+")
    target_dir = app_dir / "runtime" / "node"
    target_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(node_exe, target_dir / "node.exe")
    LOGGER.info("内置 Node 运行时: %s", target_dir / "node.exe")


def write_default_config(source: Path, target: Path) -> None:
    """把本机配置原样生成为安装包的默认配置模板。

    该安装包仅供内部使用，按需求带上目标文档 docid、LLM API Key、日报群、
    管理员口令与工作文件夹等真实信息：安装完成即与开发机配置一致。

    Args:
        source: 开发机上的 config.json。
        target: 发布目录中的 config.default.json。

    Raises:
        BuildError: 配置文件缺失、不是合法 JSON 或不是 JSON 对象时抛出。
    """
    try:
        config: Any = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise BuildError(f"默认配置模板解析失败: {error}") from error
    if not isinstance(config, dict):
        raise BuildError("默认配置模板格式错误（应为 JSON 对象）")
    target.write_text(json.dumps(config, ensure_ascii=False, indent=2),
                      encoding="utf-8")


def stage_initial_data(app_dir: Path) -> None:
    """打包随安装落地的本机数据、企微凭证与立案账号明文种子。

    数据统一放在发布目录的 ``initial_data`` 下，安装脚本只在目标位置不存在时
    才复制进程序目录，因此升级安装不会覆盖用户已有的别名库、待办与队列。
    立案账号库受 DPAPI（绑定本机本用户）保护，必须导出明文种子，由目标机器
    首次启动时重新加密，换电脑才能继续使用。

    Args:
        app_dir: 发布目录。

    Raises:
        BuildError: 账号库读取或解密导出失败。
    """
    data_dir: Path = app_dir / INITIAL_DATA_DIRNAME
    shutil.rmtree(data_dir, ignore_errors=True)
    data_dir.mkdir(parents=True, exist_ok=True)
    staged: list[str] = []
    for name in INITIAL_FILES:
        source = PROJECT_ROOT / name
        if source.is_file():
            shutil.copy2(source, data_dir / name)
            staged.append(name)
    for name in INITIAL_DATA_DIRS:
        source = PROJECT_ROOT / name
        if source.is_dir():
            shutil.copytree(
                source,
                data_dir / name,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
            )
            staged.append(name + "/")
    for rel in WECOM_CREDENTIAL_FILES:
        source = PROJECT_ROOT / "tools" / "wecom-home" / rel
        if source.is_file():
            target = data_dir / "tools" / "wecom-home" / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            staged.append("tools/wecom-home/" + rel)
    LOGGER.info("初始数据已打包（%d 项）: %s", len(staged), "，".join(staged))

    seed_target: Path = app_dir / ACCOUNTS_SEED_NAME
    try:
        count: int = court_query.export_accounts_seed(PROJECT_ROOT / "court",
                                                     seed_target)
    except OSError as error:
        raise BuildError(f"立案账号库导出失败: {error}") from error
    if count:
        LOGGER.info("立案账号明文种子已导出（%d 条）", count)
    else:
        LOGGER.warning("未导出立案账号种子（本机账号库不存在或为空）")


def stage_app() -> None:
    """组装发布目录：复制程序文件、默认配置模板、内置运行时与企微 CLI。

    Raises:
        BuildError: 缺少必需的程序文件。
    """
    if DIST_APP_DIR.exists():
        LOGGER.info("清理旧发布目录: %s", DIST_APP_DIR)
        shutil.rmtree(DIST_APP_DIR)
    DIST_APP_DIR.mkdir(parents=True, exist_ok=True)

    for name in APP_FILES:
        source = PROJECT_ROOT / name
        target = DIST_APP_DIR / name
        if not source.exists():
            raise BuildError(f"缺少发布所需文件: {source}")
        if source.is_dir():
            shutil.copytree(
                source,
                target,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
            )
        else:
            shutil.copy2(source, target)
    LOGGER.info("程序文件复制完成（%d 项）", len(APP_FILES))

    # 默认配置模板（首装生成 config.json，升级不覆盖个人配置）
    config_path = PROJECT_ROOT / "config.json"
    if not config_path.is_file():
        raise BuildError("缺少 config.json 默认配置模板")
    write_default_config(config_path, DIST_APP_DIR / "config.default.json")
    LOGGER.info("默认配置模板已生成: config.default.json（含真实配置）")

    # 内置 Python 运行时
    python_exe = ensure_embed_python()
    install_python_deps(python_exe)
    verify_python_deps(python_exe)
    python_target = DIST_APP_DIR / "runtime" / "python"
    shutil.copytree(python_exe.parent, python_target)
    LOGGER.info("内置 Python 运行时已复制: %s", python_target)

    # 内置 Node 运行时
    copy_node_runtime(DIST_APP_DIR)

    # 企业微信命令行（node_modules 需随包分发）
    node_modules = install_wecom_cli()
    wecom_target = DIST_APP_DIR / "tools" / "wecom"
    shutil.copytree(node_modules, wecom_target / "node_modules")
    for extra in ("package.json", "package-lock.json"):
        extra_source = PROJECT_ROOT / "tools" / "wecom" / extra
        if extra_source.is_file():
            shutil.copy2(extra_source, wecom_target / extra)
    LOGGER.info("企业微信命令行已复制: %s", wecom_target)

    # 本机初始数据（别名库/待办/队列）、企微凭证与立案账号明文种子
    stage_initial_data(DIST_APP_DIR)


def smoke_test(app_dir: Path) -> None:
    """发布目录自检：语法编译、入口模块导入、内置运行时依赖导入与 Node 版本。

    Args:
        app_dir: 发布目录。

    Raises:
        BuildError: 语法编译或运行时检查失败。
    """
    python_exe = app_dir / "runtime" / "python" / "python.exe"
    node_exe = app_dir / "runtime" / "node" / "node.exe"
    if not python_exe.is_file():
        raise BuildError("发布目录缺少内置 python.exe")
    if not node_exe.is_file():
        raise BuildError("发布目录缺少内置 node.exe")

    run_checked(
        [python_exe, "-m", "py_compile", str(app_dir / "main.py"), str(app_dir / "server.py")],
        timeout=300,
    )
    shutil.rmtree(app_dir / "__pycache__", ignore_errors=True)

    # 模拟启动入口的顶层导入（不创建窗口）：内置 Python 的 ._pth 锁定
    # sys.path，若不显式加入程序目录，import server 会失败，此检查可提前拦截。
    checker = BUILD_ROOT / "smoke_main.py"
    checker.parent.mkdir(parents=True, exist_ok=True)
    checker.write_text(
        "import sys\n"
        "app = sys.argv[1]\n"
        "path = app + r'\\main.py'\n"
        "code = compile(open(path, 'rb').read(), path, 'exec')\n"
        "exec(code, {'__name__': '__selfcheck__', '__file__': path})\n"
        "print('main-import-ok')\n",
        encoding="utf-8",
    )
    # 自检会真正导入 server，触发账号种子导入（消费种子并生成密文库）：
    # 这里先备份种子，检查结束后还原，保证发布目录里的种子原样进安装包。
    seed_path: Path = app_dir / ACCOUNTS_SEED_NAME
    seed_bytes: bytes | None = seed_path.read_bytes() if seed_path.is_file() else None
    run_checked([python_exe, checker, str(app_dir)], timeout=600)
    (app_dir / "court" / "accounts.json").unlink(missing_ok=True)
    if seed_bytes is not None:
        seed_path.parent.mkdir(parents=True, exist_ok=True)
        seed_path.write_bytes(seed_bytes)
    for generated in ("config.json", "state.json", "aliases.json", "writes.log",
                      "notes_index.json"):
        (app_dir / generated).unlink(missing_ok=True)

    verify_python_deps(python_exe)
    run_checked([node_exe, "--version"], timeout=120)
    LOGGER.info("发布目录自检通过")


def check_version_consistency() -> None:
    """校验界面、更新日志、安装脚本中的版本号与本脚本一致。

    Raises:
        BuildError: 任一版本注入点缺失或与 APP_VERSION 不一致。
    """
    checks: tuple[tuple[Path, str], ...] = (
        (
            PROJECT_ROOT / "static" / "index.html",
            f'<span class="ver">v{APP_VERSION}</span>',
        ),
        (
            PROJECT_ROOT / "更新日志.md",
            f"## v{APP_VERSION}",
        ),
        (
            SETUP_PATH,
            f'#define MyAppVersion "{APP_VERSION}"',
        ),
        (
            SETUP_PATH,
            f"工作台_安装包_v{{#MyAppVersion}}",
        ),
    )
    problems: list[str] = []
    for path, token in checks:
        if not path.is_file():
            problems.append(f"缺少文件: {path.relative_to(PROJECT_ROOT)}")
            continue
        if token not in path.read_text(encoding="utf-8"):
            problems.append(f"{path.relative_to(PROJECT_ROOT)} 未包含 {token}")
    if problems:
        raise BuildError("版本一致性检查失败（期望 " + APP_VERSION + "）：" + "；".join(problems))
    LOGGER.info("版本一致性检查通过: %s", APP_VERSION)


def run_tests() -> None:
    """执行回归测试，任何失败均阻断发布。

    Raises:
        BuildError: pytest 未安装或测试失败。
    """
    run_checked([sys.executable, "-m", "pytest", "-q", "tests"], cwd=PROJECT_ROOT, timeout=1800)
    LOGGER.info("回归测试通过")


def find_iscc() -> Path:
    """定位 Inno Setup 6 编译器 ISCC.exe。

    Returns:
        ISCC.exe 路径。

    Raises:
        BuildError: 未安装 Inno Setup 6。
    """
    candidates: list[Path] = []
    found = shutil.which("ISCC")
    if found:
        candidates.append(Path(found))
    candidates.extend(
        [
            Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
            Path(r"C:\Program Files\Inno Setup 6\ISCC.exe"),
        ]
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise BuildError("未找到 Inno Setup 6（ISCC.exe），无法编译安装包")


def build_installer() -> Path:
    """调用 Inno Setup 编译安装包并确认产物存在。

    Returns:
        安装包路径。

    Raises:
        BuildError: 编译失败或未生成安装包。
    """
    iscc = find_iscc()
    LOGGER.info("使用 ISCC: %s", iscc)
    run_checked([iscc, str(SETUP_PATH)], cwd=INSTALLER_DIR, timeout=3600)
    if not INSTALLER_PATH.is_file():
        raise BuildError(f"ISCC 返回成功但未找到安装包: {INSTALLER_PATH}")
    return INSTALLER_PATH


def build_argument_parser() -> argparse.ArgumentParser:
    """构造命令行参数解析器。

    Returns:
        参数解析器。
    """
    parser = argparse.ArgumentParser(description="工作台发布构建")
    parser.add_argument("--skip-tests", action="store_true", help="跳过回归测试（仅调试用）")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """执行完整构建流程并返回进程退出码。

    Args:
        argv: 可选命令行参数。

    Returns:
        全部步骤成功返回 0，否则返回 1。
    """
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    args = build_argument_parser().parse_args(argv)
    started = time.time()
    try:
        LOGGER.info("开始构建 %s v%s", APP_NAME, APP_VERSION)
        check_version_consistency()
        if args.skip_tests:
            LOGGER.warning("已按参数跳过回归测试")
        else:
            run_tests()
        stage_app()
        smoke_test(DIST_APP_DIR)
        installer = build_installer()
        size_mb = installer.stat().st_size / (1024 * 1024)
        LOGGER.info("构建完成，耗时 %.1f 秒", time.time() - started)
        LOGGER.info("绿色发布目录: %s", DIST_APP_DIR)
        LOGGER.info("安装包: %s（%.1f MB）", installer, size_mb)
        return 0
    except BuildError as exc:
        LOGGER.error("构建失败: %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())

