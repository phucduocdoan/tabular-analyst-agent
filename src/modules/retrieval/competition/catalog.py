"""F-01 · Catalog Builder.

Scans a data directory for CSV files named {TICKER}_{TYPE}_{YEAR}.csv
and generates a catalog.json index used by the retrieval pipeline.

Usage:
    python -m preprocess.build_catalog --data-dir data/ --output catalog.json
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

REPORT_TYPE_MAP: dict[str, tuple[str, str]] = {
    "bcdk": ("balance_sheet",    "Bảng cân đối kế toán"),
    "kqkd": ("income_statement", "Báo cáo kết quả kinh doanh"),
    "lctt": ("cash_flow",        "Báo cáo lưu chuyển tiền tệ"),
    "tm":   ("notes",            "Thuyết minh BCTC"),
}

KEYWORDS_BY_TYPE: dict[str, list[str]] = {
    "bcdk": ["tài sản", "nguồn vốn", "nợ phải trả", "vốn chủ sở hữu",
             "hàng tồn kho", "tiền", "cân đối kế toán"],
    "kqkd": ["doanh thu", "lợi nhuận", "giá vốn", "chi phí", "thuế",
             "EPS", "lãi cổ phiếu", "kết quả kinh doanh"],
    "lctt": ["lưu chuyển tiền", "tiền thuần", "hoạt động đầu tư",
             "hoạt động tài chính", "hoạt động kinh doanh"],
    "tm":   ["thuyết minh", "chú thích", "giải trình"],
}

_FILENAME_RE = re.compile(
    r"^(?P<ticker>[A-Z0-9]+)_(?P<type>bcdk|kqkd|lctt|tm)_(?P<year>\d{4})\.csv$",
    re.IGNORECASE,
)

_STANDARD_COLUMNS = ["chi_tieu", "ma_so", "thuyet_minh", "nam_nay", "nam_truoc"]


def _parse_filename(path: Path) -> dict | None:
    m = _FILENAME_RE.match(path.name)
    if not m:
        return None
    report_code = m.group("type").lower()
    report_type, report_type_vi = REPORT_TYPE_MAP[report_code]
    return {
        "ticker":       m.group("ticker").upper(),
        "report_code":  report_code,
        "report_type":  report_type,
        "report_type_vi": report_type_vi,
        "year":         int(m.group("year")),
    }


def _read_columns(csv_path: Path) -> list[str]:
    try:
        import pandas as pd
        df = pd.read_csv(csv_path, nrows=0)
        return list(df.columns)
    except Exception:
        return _STANDARD_COLUMNS


def build_catalog(data_dir: str | Path, output_path: str | Path | None = None) -> list[dict]:
    """Scan data_dir for {TICKER}_{TYPE}_{YEAR}.csv, return catalog entries."""
    data_dir = Path(data_dir)
    if not data_dir.exists():
        raise FileNotFoundError(f"data_dir not found: {data_dir}")

    entries: list[dict] = []
    for csv_path in sorted(data_dir.glob("*.csv")):
        parsed = _parse_filename(csv_path)
        if not parsed:
            continue

        ticker       = parsed["ticker"]
        report_code  = parsed["report_code"]
        year         = parsed["year"]
        doc_id       = f"{ticker}_{report_code}_{year}"

        entry = {
            "doc_id":         doc_id,
            "company":        ticker,
            "year":           year,
            "report_type":    parsed["report_type"],
            "report_type_vi": parsed["report_type_vi"],
            "csv_path":       f"data/{csv_path.name}",
            "columns":        _read_columns(csv_path),
            "keywords":       KEYWORDS_BY_TYPE[report_code],
        }
        entries.append(entry)

    if output_path:
        output_path = Path(output_path)
        output_path.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")

    return entries


def main() -> None:
    parser = argparse.ArgumentParser(description="Build catalog.json from data directory")
    parser.add_argument("--data-dir", default="data", help="Directory containing CSV files")
    parser.add_argument("--output", default=None, help="Output JSON path (default: print to stdout)")
    args = parser.parse_args()

    entries = build_catalog(args.data_dir, args.output)

    if not args.output:
        print(json.dumps(entries, ensure_ascii=False, indent=2))
    else:
        print(f"Wrote {len(entries)} entries to {args.output}")
        for e in entries:
            print(f"  {e['doc_id']}")


if __name__ == "__main__":
    main()
