# -*- coding: utf-8 -*-
"""界面优化层的静态回归：结构、关键文案、交互兜底与响应式规则。"""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HTML_PATH = os.path.join(ROOT, "static", "index.html")
with open(HTML_PATH, "r", encoding="utf-8") as f:
    HTML = f.read()
# 静态结构只检查 <script> 之前的 DOM；脚本里的模板字符串会重复拼接 id。
STATIC_HTML = HTML.split("<script>", 1)[0]
JS = HTML.split("<script>", 1)[1].rsplit("</script>", 1)[0] if "<script>" in HTML else ""


def test_static_ids_are_unique():
    ids = re.findall(r'\bid="([^"]+)"', STATIC_HTML)
    duplicates = sorted({x for x in ids if ids.count(x) > 1})
    assert not duplicates, duplicates


def test_navigation_targets_exist():
    pages = re.findall(r'class="tab(?: on)?" data-page="([^"]+)"', STATIC_HTML)
    assert pages == ["local", "court", "filing", "work", "report", "settings"]
    for page in pages:
        assert 'id="page-%s"' % page in HTML


def test_local_toolbar_keeps_all_actions_and_groups_them():
    match = re.search(r'<div class="barRight">(.*?)</div>\s*</div>\s*<div class="localHint"', STATIC_HTML, re.S)
    assert match, "未找到客户台账操作栏"
    block = match.group(1)
    for button_id in ("remindBtn", "localSyncBtn", "localColumnsBtn", "localPendingBtn",
                      "localRollbackBtn", "localRevertBtn", "localUploadBtn"):
        assert 'id="%s"' % button_id in block
    assert block.count('class="barGroup') == 3
    assert 'class="barGroup barGroupMain"' in block


def test_dynamic_buttons_never_lose_their_variant():
    assert '<button class="act"' not in HTML
    for button_id in ("writeRetry", "archLocateBtn", "archLocalBtn"):
        assert re.search(r'class="act btn-ghost btn-sm" id="%s"' % button_id, HTML), button_id


def test_filing_steps_and_checklist_are_structured():
    for step, title in ((1, "诉讼材料"), (2, "案件信息"), (3, "登录与执行")):
        assert 'class="filingStepTitle" data-step="%d">%s</h3>' % (step, title) in HTML
    assert 'class="filingCheckItem ' in HTML
    assert "尚未开始运行。完成登录后点「开始立案」" in HTML


def test_pending_status_separator_follows_visibility():
    assert 'id="stPendingSep" style="display:none"' in HTML
    assert 'sep.style.display = count > 0 ? "" : "none"' in HTML


def test_safe_modals_close_without_closing_unsaved_forms():
    assert "const SAFE_MODAL_CLOSERS" in HTML
    for modal_id in ("modal", "pendingModal", "jobsModal", "noteViewModal"):
        assert "%s:" % modal_id in HTML
    assert "noteModal:" not in HTML
    assert "courtAccModal:" not in HTML


def test_court_empty_state_matches_the_real_button():
    assert "点「登录并查询」" in HTML
    assert "点击「开始查询」" not in HTML
    assert '<div class="steps"><span>① 选择账号</span>' in HTML


def test_polish_layer_keeps_responsive_and_reduced_motion_support():
    assert "v1.12.4 界面优化层" in HTML
    assert "@media (max-width: 1180px)" in HTML
    assert "@media (max-width: 900px)" in HTML
    assert "@media (prefers-reduced-motion: reduce)" in HTML
    assert '<span class="ver">v1.12.13</span>' in HTML


def test_court_side_never_scrolls_inside_at_common_window_heights():
    """左栏「查询账号 + 查询状态」需要 503px，两栏布局在常见窗口高度下不能被压到内部滚动。

    高度分三档：
      ≥883px        两栏一屏放下，立案记录列表 176px
      761~882px     两栏仍一屏放下，列表收矮到 120px 换回左栏空间
      ≤760px        退化为整页滚动，左栏不再有独立滚动区
    """
    assert "@media (max-height: 760px)" in HTML
    assert "@media (min-height: 761px) and (max-height: 882px)" in HTML
    # 整页滚动档必须放开左栏自身的滚动，否则窄窗口下主按钮会藏进滚动区
    tail = HTML.split("@media (max-height: 760px)", 1)[1]
    block = tail.split("@media", 1)[0]
    assert ".courtSide { overflow: visible; }" in block
    # 中等高度档收矮立案记录列表
    mid = HTML.split("@media (min-height: 761px) and (max-height: 882px)", 1)[1]
    assert ".courtFilingHist .filingHist { max-height: 120px; }" in mid.split("@media", 1)[0]
    # 兜底档的阈值不能比中等高度档还低，否则 1024×720 这类尺寸会漏在中间
    assert "max-height: 660px" not in HTML


def test_filing_login_prompts_account_capture_when_unknown():
    """自动立案手输账号不在库时弹「添加到账号库」并按来源继续登录，与立案进展口径一致。"""
    # 登录/保存先匹配账号库，未命中弹补录窗（预填来源标记 _source: filing）
    assert "/api/court/accounts/match" in JS
    assert JS.count("/api/court/accounts/match") >= 2  # 立案进展 + 自动立案两处
    assert '_source: "filing"' in JS
    assert "filingSelectedId = newId" in JS
    assert "保存并登录" in HTML  # 补录窗按钮文案
    # 弹窗来源三分支：manager 只刷新清单、court/filing 各自回填后继续登录
    assert 'courtAccSource = fromManager ? "manager" : (pre._source || "court")' in JS
    assert 'courtAccSource === "filing"' in JS


def test_llm_settings_section_is_structured_with_presets_and_test():
    """识别引擎设置按用途分三段：识别方式 / 大模型接入 / 本地 OCR 兜底，含预设联动与测试连接。"""
    for anchor in ("识别方式", "大模型接入", "本地 OCR 兜底", "测试连接"):
        assert anchor in HTML, anchor
    # 服务商预设：智谱视觉 / DeepSeek（deepseek-flash 支持读图）/ 自定义；按已存地址反推
    assert 'id="llmProvider"' in HTML
    for key in ("zhipu", "deepseek", "custom"):
        assert 'value="%s"' % key in HTML
    assert "applyLlmProviderFromConfig" in JS
    # 2026-12 校对：DeepSeek 已原生支持读图，「视觉直读 + DeepSeek」不再矛盾，
    # 只对已停用的旧模型名（deepseek-chat 等）报警；预设模型名同步为 deepseek-flash
    assert "不支持读图" not in JS
    assert "deepseek-flash" in JS
    assert "已于 2026-07-24 停用" in JS
    assert "原生支持读图" in JS
    # 测试连接走 /api/llm/test，不落盘
    assert "/api/llm/test" in JS


def test_filing_module_uses_in_page_dialog_instead_of_native():
    """自动立案模块不再用原生 alert/confirm（桌面壳里会贴窗口顶部），改走页面内居中确认框。"""
    # 页面内确认框结构与入口
    assert 'id="dlgModal"' in STATIC_HTML
    for el in ("dlgTitle", "dlgIcon", "dlgText", "dlgList", "dlgOk", "dlgCancel"):
        assert 'id="%s"' % el in STATIC_HTML, el
    assert "function uiConfirm(" in JS
    assert "function uiAlert(" in JS
    assert ".dlgBox { width: 460px; }" in HTML
    # 确认框支持 Esc 与遮罩关闭，且优先级高于下层弹窗
    assert "dlgModal: () => dlgClose(false)" in JS
    assert JS.index("dlgModal: () => dlgClose(false)") > JS.index("noteViewModal: closeNoteView")
    # 整个脚本里不应再残留原生弹窗调用（含不带 window. 前缀的裸调用）
    assert "window.alert(" not in JS
    assert "window.confirm(" not in JS
    bare = re.findall(r'(?<![.\w])(alert|confirm)\(', JS)
    assert not bare, "仍有原生弹窗调用：%s" % bare[:5]
    # 危险操作走红色按钮，清单独立成块
    assert 'tone: "danger"' in JS
    assert "list: names" in JS


def test_all_modules_use_in_page_dialog():
    """台账 / 进度更新 / 立案进展 / 设置等模块的提示与确认也统一走页面内确认框。"""
    # 典型改造点：标题化提示、明细成块、危险操作红色按钮
    for anchor in ('title: "客户台账快照已损坏"', 'title: "上传前检查失败"',
                   'title: "彻底删除本地文件"', 'title: "目标单元格已有内容"',
                   'title: "删除账号"', 'title: "列映射重复"'):
        assert anchor in JS, anchor
    # 原来不在异步上下文的三处已改为 async，保证 await 可用
    assert 'document.getElementById("localColumnsBtn").onclick = async () => {' in JS
    assert 'document.getElementById("pendingList").onclick = async (ev) => {' in JS
    assert "async function addFile(file) {" in JS


def test_llm_settings_hint_and_key_state():
    """识别引擎：联动提示紧跟服务商下拉，API Key 占位符反映是否已配置。"""
    # 提示块在服务商下拉之后、测试按钮之前
    order = [HTML.index('id="llmProvider"'), HTML.index('id="llmProviderHint"'),
             HTML.index('id="llmTestBtn"')]
    assert order == sorted(order)
    # Key 不回显，但占位符要说明当前状态
    assert "已配置（留空保持不变，填写则覆盖）" in JS
    assert "尚未配置，留空则只用本地 OCR 兜底" in JS
    assert 'document.getElementById("cfgKey").value = "";' in JS


def test_settings_page_grouped_and_collapsible():
    """设置页按用途分组、面板与子区块可折叠，且原有面板 ID 全部保留（跳转不失效）。"""
    import re
    # 分组小标题
    for g in ("运行环境与授权", "识别能力", "表格与写入", "文件与归档", "权限与安全", "数据积累"):
        assert g in STATIC_HTML, g
    # 原有面板 ID 一个不少（状态栏、横幅、列映射跳转都靠它们）
    for gid in ("group-conn", "group-llm", "group-target", "group-rules",
                "group-workfolder", "group-archive", "group-role", "group-alias", "group-court"):
        assert 'id="%s"' % gid in STATIC_HTML, gid
    # 每个可折叠块都有 data-fold 键和 .foldBody
    folds = re.findall(r'class="(?:panel|subSec) fold"[^>]*data-fold="([a-zA-Z]+)"', STATIC_HTML)
    assert len(folds) == len(set(folds)) and len(folds) >= 12, folds
    assert STATIC_HTML.count('class="foldBody"') == len(folds)
    # 低频/长内容默认收起
    for key in ("role", "alias", "archIndex", "archClean"):
        assert re.search(r'data-fold="%s"[^>]*data-fold-default="closed"' % key, STATIC_HTML), key
    # 折叠状态持久化、跳转前自动展开
    assert "function expandFoldById(" in JS
    assert "wb_settings_fold_v1" in JS
    assert "document.getElementById(el.dataset.jump)" not in JS  # 状态栏跳转已改为展开目标
    assert JS.count("expandFoldById(") >= 4  # 定义 + 状态栏 + 横幅 + 列映射两处
    # 标题里的按钮不触发折叠；全部收起/展开按钮存在
    assert 'ev.target.closest("button, input, select, textarea, a, label")' in JS
    assert 'id="cfgFoldAll"' in STATIC_HTML
    # 收起时给出状态摘要
    assert "function refreshFoldSummaries(" in JS
    assert 'id="sum-alias"' in STATIC_HTML
