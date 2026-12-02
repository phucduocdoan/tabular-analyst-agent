"""Language of the fixed (non-model) strings. The model itself follows the question's language.

Vietnamese only when most words are clearly Vietnamese; English when unsure.
"""
from __future__ import annotations

import re

# Letters that occur in Vietnamese but not in plain English text (đ + tone/vowel marks).
_VI_CHARS = frozenset(
    "ăâđêôơưàáạảãằắặẳẵầấậẩẫèéẹẻẽềếệểễìíịỉĩòóọỏõồốộổỗờớợởỡùúụủũừứựửữỳýỵỷỹ"
)
# Common Vietnamese words written without diacritics (none is an English word).
_VI_PLAIN = frozenset(
    "bao nhieu doanh thu thang nam cua khong nao cao nhat thap nhat tong trung binh "
    "cho toi hay ban la gi co bang san pham khach hang so luong".split()
)


def _is_vi_word(word: str) -> bool:
    return word in _VI_PLAIN or any(ch in _VI_CHARS for ch in word)


def is_vietnamese(text: str) -> bool:
    words = re.findall(r"[^\W\d_]+", text.lower())
    return bool(words) and 2 * sum(map(_is_vi_word, words)) >= len(words)


def pick(question: str, vi: str, en: str) -> str:
    return vi if is_vietnamese(question) else en
