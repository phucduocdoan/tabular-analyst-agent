"""Catalog builder for BCTC competition data.

Scans a directory for CSV files named {TICKER}_{YEAR}_bctc.csv (long format:
one file per company-year, columns = [company, year, statement, line_item, value]).
Each file expands into up to 3 catalog entries (CDKT / KQKD / LCTT), all
pointing to the same csv_path but with distinct `doc_id`, `report_type`, and
a row-level `statement` filter hint for the solver.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

STATEMENT_TO_META: dict[str, tuple[str, str, str]] = {
    # statement value (in file) -> (code, report_type, report_type_vi)
    "CDKT": ("cdkt", "balance_sheet",    "Bảng cân đối kế toán"),
    "KQKD": ("kqkd", "income_statement", "Báo cáo kết quả kinh doanh"),
    "LCTT": ("lctt", "cash_flow",        "Báo cáo lưu chuyển tiền tệ"),
}

KEYWORDS_BY_CODE: dict[str, list[str]] = {
    "cdkt": ["tài sản", "nguồn vốn", "nợ phải trả", "vốn chủ sở hữu",
             "hàng tồn kho", "tiền", "cân đối kế toán"],
    "kqkd": ["doanh thu", "lợi nhuận", "giá vốn", "chi phí", "thuế",
             "EPS", "lãi cổ phiếu", "kết quả kinh doanh"],
    "lctt": ["lưu chuyển tiền", "tiền thuần", "hoạt động đầu tư",
             "hoạt động tài chính", "hoạt động kinh doanh"],
}

_FILENAME_RE = re.compile(
    r"^(?P<ticker>[A-Z0-9]+)_(?P<year>\d{4})_bctc\.csv$",
    re.IGNORECASE,
)

_STANDARD_COLUMNS = ["company", "year", "statement", "line_item", "value"]


def _parse_filename(path: Path) -> dict | None:
    m = _FILENAME_RE.match(path.name)
    if not m:
        return None
    return {
        "ticker": m.group("ticker").upper(),
        "year":   int(m.group("year")),
    }


def _statements_in_file(csv_path: Path) -> list[str]:
    try:
        import pandas as pd
        df = pd.read_csv(csv_path, usecols=["statement"])
        return [s for s in df["statement"].dropna().unique().tolist() if s in STATEMENT_TO_META]
    except Exception:
        return list(STATEMENT_TO_META)


def _read_columns(csv_path: Path) -> list[str]:
    try:
        import pandas as pd
        df = pd.read_csv(csv_path, nrows=0)
        return list(df.columns)
    except Exception:
        return _STANDARD_COLUMNS


def build_catalog(data_dir: str | Path, output_path: str | Path | None = None) -> list[dict]:
    """Scan data_dir for {TICKER}_{YEAR}_bctc.csv, emit 1 entry per (file × statement)."""
    data_dir = Path(data_dir)
    if not data_dir.exists():
        raise FileNotFoundError(f"data_dir not found: {data_dir}")

    entries: list[dict] = []
    for csv_path in sorted(data_dir.glob("*.csv")):
        parsed = _parse_filename(csv_path)
        if not parsed:
            continue

        ticker  = parsed["ticker"]
        year    = parsed["year"]
        columns = _read_columns(csv_path)

        for statement in _statements_in_file(csv_path):
            code, report_type, report_type_vi = STATEMENT_TO_META[statement]
            entries.append({
                "doc_id":         f"{ticker}_{code}_{year}",
                "company":        ticker,
                "year":           year,
                "statement":      statement,
                "report_type":    report_type,
                "report_type_vi": report_type_vi,
                "description":    f"{ticker} {year} {report_type_vi}",
                "csv_path":       f"data/{csv_path.name}",
                "columns":        columns,
                "keywords":       KEYWORDS_BY_CODE[code],
            })

    if output_path:
        output_path = Path(output_path)
        output_path.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")

    return entries


def main() -> None:
    parser = argparse.ArgumentParser(description="Build catalog.json from BCTC data directory")
    parser.add_argument("--data-dir", default="data")
    parser.add_argument("--output", default=None)
    args = parser.parse_args()

    entries = build_catalog(args.data_dir, args.output)
    if not args.output:
        print(json.dumps(entries, ensure_ascii=False, indent=2))
    else:
        print(f"Wrote {len(entries)} entries to {args.output}")


if __name__ == "__main__":
    main()
