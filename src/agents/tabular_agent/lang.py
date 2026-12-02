"""Reply language: Vietnamese if the question has Vietnamese diacritics, else English."""
from __future__ import annotations

# Letters that occur in Vietnamese but not in plain English text (đ + tone/vowel marks).
_VI_CHARS = frozenset(
    "ăâđêôơưàáạảãằắặẳẵầấậẩẫèéẹẻẽềếệểễìíịỉĩòóọỏõồốộổỗờớợởỡùúụủũừứựửữỳýỵỷỹ"
)


def is_vietnamese(text: str) -> bool:
    return any(ch in _VI_CHARS for ch in text.lower())


def pick(question: str, vi: str, en: str) -> str:
    return vi if is_vietnamese(question) else en
