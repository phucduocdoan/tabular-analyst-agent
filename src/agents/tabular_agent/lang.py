"""Language of the fixed (non-model) strings. The model itself follows the question's language.

Vietnamese only when most words are clearly Vietnamese; English when unsure.
"""
from __future__ import annotations

import re

# Letters that occur in Vietnamese but not in plain English text (đ + tone/vowel marks).
_VI_CHARS = frozenset(
    "ăâđêôơưàáạảãằắặẳẵầấậẩẫèéẹẻẽềếệểễìíịỉĩòóọỏõồốộổỗờớợởỡùúụủũừứựửữỳýỵỷỹ"
)
# Common Vietnamese words written without diacritics. Words that are also English
# (so, ban, hay, bang, ...) are left out on purpose.
_VI_PLAIN = frozenset(
    "bao nhieu doanh thu thang cua khong nao nhat thap tong trung binh theo cho toi "
    "gi san pham khach hang luong".split()
)


def _is_vi_word(word: str) -> bool:
    return word in _VI_PLAIN or any(ch in _VI_CHARS for ch in word)


def is_vietnamese(text: str) -> bool:
    words = re.findall(r"[^\W\d_]+", text.lower())
    return bool(words) and 2 * sum(map(_is_vi_word, words)) >= len(words)


def pick(question: str, vi: str, en: str) -> str:
    return vi if is_vietnamese(question) else en
