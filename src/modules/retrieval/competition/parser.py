"""F-10 · Query Parser.

Parses Vietnamese financial questions into a structured ParsedQuery
using regex + keyword lookup. No LLM calls — deterministic and zero cost.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# Known ticker symbols (expand when real data arrives)
# ---------------------------------------------------------------------------
_KNOWN_TICKERS: set[str] = {
    "VNM", "HPG", "FPT", "MWG", "VIC", "TCB", "VHM", "VCB", "BID", "CTG",
    "GAS", "SAB", "MSN", "ACB", "STB", "HDB", "VPB", "MBB", "VRE", "PLX",
    "PNJ", "REE", "DGC", "DPM", "DCM", "GVR", "HAG", "HCM", "KDH", "NLG",
    "PDR", "PHR", "POW", "PVD", "PVS", "SCS", "SHB", "SSI", "VCI", "VND",
}

# ---------------------------------------------------------------------------
# Metric keyword → report type(s) mapping
# Longer / more specific phrases must come before shorter ones.
# ---------------------------------------------------------------------------
_METRIC_MAP: list[tuple[str, list[str]]] = [
    # Derived metrics requiring multiple tables
    ("ROE",                       ["bcdk", "kqkd"]),
    ("ROA",                       ["bcdk", "kqkd"]),
    ("return on equity",          ["bcdk", "kqkd"]),
    ("return on asset",           ["bcdk", "kqkd"]),
    # Balance sheet
    ("lợi nhuận chưa phân phối",  ["bcdk"]),
    ("lợi nhuận sau thuế chưa phân phối", ["bcdk"]),
    ("chưa phân phối",            ["bcdk"]),
    ("D/E",                       ["bcdk"]),
    ("tỉ lệ nợ",                  ["bcdk"]),
    ("tỷ lệ nợ",                  ["bcdk"]),
    ("nợ trên vốn",               ["bcdk"]),
    ("tổng tài sản",              ["bcdk"]),
    ("tổng cộng tài sản",         ["bcdk"]),
    ("nợ phải trả",               ["bcdk"]),
    ("nợ dài hạn",                ["bcdk"]),
    ("vốn chủ sở hữu",            ["bcdk"]),
    ("vốn điều lệ",               ["bcdk"]),
    ("hàng tồn kho",              ["bcdk"]),
    ("tài sản ngắn hạn",          ["bcdk"]),
    ("tài sản dài hạn",           ["bcdk"]),
    ("cân đối kế toán",           ["bcdk"]),
    # Cash flow
    ("lưu chuyển tiền",           ["lctt"]),
    ("tiền thuần",                ["lctt"]),
    ("hoạt động đầu tư",          ["lctt"]),
    ("hoạt động tài chính",       ["lctt"]),
    ("hoạt động kinh doanh",      ["lctt"]),
    # Income statement
    ("doanh thu thuần",           ["kqkd"]),
    ("doanh thu",                 ["kqkd"]),
    ("lợi nhuận gộp",             ["kqkd"]),
    ("lợi nhuận sau thuế",        ["kqkd"]),
    ("lợi nhuận trước thuế",      ["kqkd"]),
    ("lợi nhuận ròng",            ["kqkd"]),
    ("lợi nhuận",                 ["kqkd"]),
    ("giá vốn",                   ["kqkd"]),
    ("chi phí bán hàng",          ["kqkd"]),
    ("chi phí quản lý",           ["kqkd"]),
    ("chi phí lãi vay",           ["kqkd"]),
    ("chi phí",                   ["kqkd"]),
    ("thuế thu nhập doanh nghiệp",["kqkd"]),
    ("EPS",                       ["kqkd"]),
    ("lãi cổ phiếu",              ["kqkd"]),
    ("kết quả kinh doanh",        ["kqkd"]),
    # YoY growth — same type, uses nam_truoc column
    ("tăng trưởng",               ["kqkd"]),
    ("tăng hay giảm",             ["kqkd"]),
    ("chênh lệch",                ["kqkd"]),
    ("so với năm trước",          ["kqkd"]),
]

# Phrases that signal a comparison question
_COMPARISON_SIGNALS = [
    "so sánh", "vs", "và", "công ty nào", "cao hơn", "thấp hơn",
    "lớn hơn", "nhỏ hơn", "hơn", "tăng hay giảm",
]

# Phrases that signal derived metrics needing multiple tables
_DERIVED_SIGNALS = ["ROE", "ROA", "return on", "D/E", "tỉ lệ nợ", "tỷ lệ nợ", "nợ trên vốn"]

_YEAR_RE = re.compile(r"\b(20\d{2})\b")


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

@dataclass
class ParsedQuery:
    companies: list[str]         # ["VNM", "HPG"]
    years: list[int]             # [2024]
    report_types: list[str]      # ["kqkd"] or ["bcdk", "kqkd"]
    metric_keywords: list[str]   # raw keywords found in question text
    is_comparison: bool          # True if comparing ≥2 entities
    is_derived: bool             # True if needs multiple table types (ROE/ROA)


def parse_query(question: str) -> ParsedQuery:
    """Parse a Vietnamese financial question into structured fields."""
    text_upper = question.upper()
    text_lower = question.lower()

    # 1. Extract ticker symbols (uppercase words matching known tickers, or in parentheses)
    companies: list[str] = []
    # Look for known tickers directly in the uppercased text
    for ticker in sorted(_KNOWN_TICKERS):
        pattern = rf"\b{re.escape(ticker)}\b"
        if re.search(pattern, text_upper):
            companies.append(ticker)
    # Also extract tickers from parentheses: (VNM), (HPG)
    paren_tickers = re.findall(r"\(([A-Z]{2,5})\)", question)
    for t in paren_tickers:
        if t not in companies:
            companies.append(t)

    # 2. Extract years
    years = sorted({int(y) for y in _YEAR_RE.findall(question)})

    # 3. Extract metric keywords and infer report types
    found_keywords: list[str] = []
    report_types_set: set[str] = set()

    for phrase, rts in _METRIC_MAP:
        if phrase.lower() in text_lower or phrase.upper() in text_upper:
            found_keywords.append(phrase)
            report_types_set.update(rts)

    # Default fallback: if nothing matched, check all types
    report_types = sorted(report_types_set) if report_types_set else ["kqkd", "bcdk", "lctt"]

    # 4. Derived flag — needs both bcdk + kqkd
    is_derived = any(sig.lower() in text_lower or sig.upper() in text_upper for sig in _DERIVED_SIGNALS)
    if is_derived:
        report_types_set.update(["bcdk", "kqkd"])
        report_types = sorted(report_types_set)

    # 5. Comparison flag
    is_comparison = len(companies) >= 2 or any(
        sig in text_lower for sig in _COMPARISON_SIGNALS
    )

    # Deduplicate keywords preserving order
    seen: set[str] = set()
    unique_keywords: list[str] = []
    for kw in found_keywords:
        if kw.lower() not in seen:
            seen.add(kw.lower())
            unique_keywords.append(kw)

    return ParsedQuery(
        companies=companies,
        years=years,
        report_types=report_types,
        metric_keywords=unique_keywords,
        is_comparison=is_comparison,
        is_derived=is_derived,
    )


if __name__ == "__main__":
    import json
    _samples = [
        "Doanh thu thuần của Công ty CP Sữa Việt Nam (VNM) năm 2024 là bao nhiêu VNĐ?",
        "Lợi nhuận sau thuế của VNM năm 2024 tăng hay giảm so với năm 2023, chênh lệch bao nhiêu?",
        "Tổng tài sản của Hòa Phát (HPG) năm 2024 là bao nhiêu VNĐ?",
        "Tỉ lệ nợ trên vốn chủ sở hữu (D/E ratio) của HPG năm 2024 là bao nhiêu?",
        "So sánh lợi nhuận gộp của VNM và HPG năm 2024, công ty nào cao hơn và chênh lệch bao nhiêu?",
    ]
    for q in _samples:
        result = parse_query(q)
        print(json.dumps({
            "q": q[:60],
            "companies": result.companies,
            "years": result.years,
            "report_types": result.report_types,
            "is_comparison": result.is_comparison,
            "is_derived": result.is_derived,
        }, ensure_ascii=False))
