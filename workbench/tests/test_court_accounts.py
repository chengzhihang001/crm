# -*- coding: utf-8 -*-
"""法院账号库回归测试：打码、文件解析、DPAPI 加密落盘、打码对外输出。"""
import io
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from court_query import (  # noqa: E402
    ACCOUNT_TEMPLATE_HEADERS,
    AccountStore,
    CourtQuery,
    _mask_account,
    build_account_template,
    dpapi_protect,
    dpapi_unprotect,
    parse_account_file,
)


def test_mask_account_hides_middle():
    """手机号打码：保留前 3 位与后 2 位，中间全部隐藏。"""
    assert _mask_account("13812345678") == "138*****78"
    assert _mask_account(" 138 1234 5678 ") == "138*****78"
    assert _mask_account("12345") == "*****"
    assert _mask_account("") == "*****"


def test_mask_account_never_exposes_full_number():
    """打码结果不得包含完整号码的中间段。"""
    masked = _mask_account("13812345678")
    assert "1234" not in masked
    assert "123456" not in masked


def test_parse_account_file_csv():
    """CSV 导入：列名兼容中文，类型归一化，缺密码的行跳过，户名/证件号提取。"""
    csv_text = (
        "账号类型,户名,账号,密码,身份证号,备注\n"
        "个人用户,张三,13812345678,pw1,340101199001011234,备注甲\n"
        "律师,李四,13987654321,pw2,,备注乙\n"
        "个人用户,王五,13000000000,,,,\n"
    )
    rows = parse_account_file("accounts.csv", csv_text.encode("utf-8"))
    assert len(rows) == 2
    assert rows[0] == {"account_type": "personal", "account": "13812345678",
                       "password": "pw1", "holder_name": "张三",
                       "cert_number": "340101199001011234", "remark": "备注甲"}
    assert rows[1]["account_type"] == "lawyer"
    assert rows[1]["cert_number"] == ""


def test_parse_account_file_invalid_format():
    """不支持的扩展名与空数据应报错。"""
    with pytest.raises(ValueError):
        parse_account_file("accounts.txt", b"x")
    with pytest.raises(ValueError):
        parse_account_file("accounts.csv", "账号,密码\n".encode("utf-8"))


def test_account_store_roundtrip(tmp_path):
    """账号库：加密落盘、对外只见打码号码、按 ID 解密完整凭据。"""
    store = AccountStore(tmp_path)
    rows = parse_account_file(
        "a.csv",
        "账号类型,户名,账号,密码\n个人用户,张三,13812345678,pw1\n".encode("utf-8"),
    )
    added = store.import_rows(rows)
    assert added == 1
    # 落盘文件中不得出现明文账号或密码
    raw = (tmp_path / "accounts.json").read_text(encoding="utf-8")
    assert "13812345678" not in raw
    assert "pw1" not in raw
    assert "138*****78" in raw  # 打码号码用于展示
    # 对外清单只有打码号码
    listed = store.list_masked()
    assert listed[0]["account_masked"] == "138*****78"
    assert listed[0]["holder_name"] == "张三"
    assert "13812345678" not in str(listed)
    # 按 ID 解密完整凭据
    resolved = store.resolve(listed[0]["id"])
    assert resolved == ("personal", "13812345678", "pw1")
    # 重复导入去重
    assert store.import_rows(rows) == 0
    # 删除
    assert store.delete(listed[0]["id"]) == 1
    assert store.list_masked() == []


def _import_two(store: AccountStore) -> None:
    """导入两条测试账号（户名/证件号齐全）。"""
    store.import_rows(parse_account_file(
        "a.csv",
        ("账号类型,户名,账号,密码,身份证号,备注\n"
         "个人用户,殷琪琪,13812345678,pw1,340101199001011234,合肥分所\n"
         "律师用户,李四,13987654321,pw2,,备注乙\n").encode("utf-8"),
    ))


def test_search_fuzzy_by_holder_and_phone(tmp_path):
    """模糊检索：户名部分字命中；完整号码仅在本机参与匹配，返回仍是打码。"""
    store = AccountStore(tmp_path)
    _import_two(store)
    # 户名片段
    got = store.search("殷琪")
    assert len(got) == 1 and got[0]["holder_name"] == "殷琪琪"
    # 多关键词（可分布在不同字段）
    assert len(store.search("李四 律师")) == 1
    assert store.search("李四 个人") == []
    # 完整号码只在本机匹配，返回结果不含完整号码
    got = store.search("13812345678")
    assert len(got) == 1
    assert "13812345678" not in str(got)
    assert got[0]["account_masked"] == "138*****78"
    # 中间片段也能命中账号
    assert len(store.search("123456")) == 1
    # 相关度排序：户名命中排在备注命中之前
    got = store.search("合肥")
    assert got[0]["holder_name"] == "殷琪琪"


def test_search_normalize_and_pinyin(tmp_path):
    """全角/大小写规范化；拼音匹配（安装了 pypinyin 时生效）。"""
    store = AccountStore(tmp_path)
    _import_two(store)
    assert len(store.search("ＬＩＳＩ")) == 1  # 全角字母 → 李四
    try:
        import pypinyin  # noqa: F401
        has_pinyin = True
    except ImportError:
        has_pinyin = False
    if has_pinyin:
        assert len(store.search("yinqiqi")) == 1       # 全拼
        assert len(store.search("yqq")) == 1           # 首字母
        assert len(store.search("zhangsan")) == 0      # 未导入张三


def test_dpapi_roundtrip():
    """DPAPI 加密后可在本机解密还原。"""
    token = dpapi_protect("secret-密码123")
    assert token != "secret-密码123"
    assert dpapi_unprotect(token) == "secret-密码123"

def test_parse_account_file_excel_keeps_digits(tmp_path):
    """Excel 数字型手机号/身份证按文本读取，空账号不被导入。"""
    from openpyxl import Workbook

    path = tmp_path / "acct.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.append(["户名", "账号", "密码", "账号类型", "备注"])
    ws.append(["张三", 13812345678, "p1", "个人用户", ""])
    ws.append(["李四", 340102199001011234, "p2", "个人用户", ""])
    ws.append(["王五", None, "p3", "个人用户", ""])
    wb.save(path)

    rows = parse_account_file("acct.xlsx", path.read_bytes())
    accounts = {r["holder_name"]: r["account"] for r in rows}
    assert accounts["张三"] == "13812345678"
    # Excel 数字单元格本身是双精度，18 位身份证在文件里已丢精度；
    # 这里保证不再输出科学计数法，且仍是 18 位数字文本
    assert re.fullmatch(r"\d{18}", accounts["李四"])
    assert "e+" not in accounts["李四"].lower()
    assert "王五" not in accounts
    assert all(r["remark"] != "nan" for r in rows)


def test_parse_account_file_matches_filing_tool_format():
    """与原立案工具模板同格式（六列）及旧四列格式均可直接导入。"""
    six = ("账号类型,户名,账号,密码,证件号码,备注\n"
           "个人用户,张三,13812345678,pw1,340101199001011234,合肥分所\n"
           "律师用户,李四,13987654321,pw2,,备注乙\n")
    rows = parse_account_file("accounts.csv", six.encode("utf-8"))
    assert [r["account"] for r in rows] == ["13812345678", "13987654321"]
    assert rows[0]["account_type"] == "personal"
    assert rows[1]["account_type"] == "lawyer"
    assert rows[0]["holder_name"] == "张三"
    assert rows[0]["cert_number"] == "340101199001011234"
    assert rows[0]["remark"] == "合肥分所"
    # 旧版四列格式（账号类型/账号/密码/备注）同样可读
    old = "账号类型,账号,密码,备注\n个人用户,13800000000,pw0,旧备注\n"
    rows_old = parse_account_file("old.csv", old.encode("utf-8"))
    assert rows_old[0]["remark"] == "旧备注"
    assert rows_old[0]["holder_name"] == ""


def test_build_account_template_columns():
    """模板列顺序与原立案工具一致，账号类型列带下拉，模板本身可被解析。"""
    from openpyxl import load_workbook

    data = build_account_template()
    book = load_workbook(io.BytesIO(data))
    sheet = book.worksheets[0]
    headers = [str(cell.value).strip() for cell in sheet[1]]
    assert headers == list(ACCOUNT_TEMPLATE_HEADERS)
    assert headers == ["账号类型", "户名", "账号", "密码", "证件号码", "备注"]
    assert sheet["A2"].value == "个人用户"
    assert sheet.data_validations.dataValidation  # 账号类型下拉校验存在
    # 模板中的两行示例数据可正常解析
    assert len(parse_account_file("模板.xlsx", data)) == 2


def test_import_rows_updates_existing_account(tmp_path):
    """同账号重复导入时覆盖密码与备注，便于与原立案工具互相同步。"""
    store = AccountStore(tmp_path)
    first = parse_account_file(
        "a.csv",
        "账号类型,户名,账号,密码\n个人用户,张三,13812345678,旧密码\n".encode("utf-8"),
    )
    assert store.import_rows(first) == 1
    updated = parse_account_file(
        "a.csv",
        ("账号类型,户名,账号,密码,证件号码,备注\n"
         "个人用户,张三,13812345678,新密码,,新备注\n").encode("utf-8"),
    )
    assert store.import_rows(updated) == 0  # 覆盖更新不计新增
    item = store.list_masked()[0]
    assert item["remark"] == "新备注"
    assert store.resolve(item["id"]) == ("personal", "13812345678", "新密码")


def test_import_keeps_accounts_with_same_masked_value(tmp_path):
    """打码后相同的两个账号不能被合并：去重键必须用完整账号。"""
    store = AccountStore(tmp_path)
    rows = [
        {"account_type": "personal", "account": "13812345678",
         "password": "p1", "holder_name": "甲", "cert_number": "", "remark": ""},
        {"account_type": "personal", "account": "13899999678",
         "password": "p2", "holder_name": "乙", "cert_number": "", "remark": ""},
    ]
    assert rows[0]["account"][:3] == rows[1]["account"][:3]
    assert rows[0]["account"][-2:] == rows[1]["account"][-2:]
    assert store.import_rows(rows) == 2
    assert len(store.list_masked()) == 2
    # 再次导入同一批：按完整账号覆盖更新，不新增、不丢条目
    assert store.import_rows(rows) == 0
    assert len(store.list_masked()) == 2
