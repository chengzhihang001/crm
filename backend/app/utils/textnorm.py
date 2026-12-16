"""文本归一化（客户查重/别名匹配用）"""
import re
import unicodedata


def norm_text(s) -> str:
    if s is None:
        return ''
    s = unicodedata.normalize('NFKC', str(s))
    s = re.sub(r'\s+', '', s)
    return s.strip().lower()


def norm_phone(s) -> str:
    if s is None:
        return ''
    digits = re.sub(r'\D', '', unicodedata.normalize('NFKC', str(s)))
    return digits[-11:] if len(digits) >= 11 else digits
