"""Preview, column stats, data health and suggested questions for an uploaded CSV/XLSX.

Everything is computed by pandas on the whole file (the preview rows are only the first PREVIEW_ROWS).
The file is read the plain way (first row = header), so the panel shows what pandas sees.
"""
from __future__ import annotations

import re
import warnings
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from tools.profiler import WorkbookProfiler

PREVIEW_ROWS = 100
_MAX_SUGGESTIONS = 3
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}([ T]\d{2}:\d{2}(:\d{2})?)?$")
_ID_LIKE = ("id", "code", "zip", "phone", "year", "index", "no")


def sheet_names(path: Path) -> list[str]:
    if path.suffix.lower() == ".csv":
        return []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return list(pd.ExcelFile(path).sheet_names)


def read_frame(path: Path, sheet: str | None = None) -> pd.DataFrame:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        if path.suffix.lower() == ".csv":
            profiler = WorkbookProfiler()
            encoding = profiler._sniff_encoding(str(path))
            sep = profiler._sniff_delimiter(str(path), encoding)
            return pd.read_csv(path, encoding=encoding, sep=sep, engine="python")
        return pd.read_excel(path, sheet_name=sheet or 0)


def _is_iso_date(text: str) -> bool:
    """The shape of an ISO date and a real calendar date ("2024-13-45" is neither)."""
    if not _ISO_DATE.match(text):
        return False
    try:
        datetime.fromisoformat(text)
    except ValueError:
        return False
    return True


def column_type(series: pd.Series) -> str:
    if pd.api.types.is_bool_dtype(series):
        return "boolean"
    if pd.api.types.is_integer_dtype(series):
        return "integer"
    if pd.api.types.is_numeric_dtype(series):
        return "decimal"
    if pd.api.types.is_datetime64_any_dtype(series):
        return "date"
    values = series.dropna()
    if len(values) and values.map(lambda v: isinstance(v, str) and _is_iso_date(v.strip())).all():
        return "date"  # CSV dates arrive as text; ISO ones sort correctly as strings
    return "text"


def _plain(value):
    """numpy / pandas scalars to JSON-friendly Python values."""
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    if hasattr(value, "item"):
        value = value.item()
    return round(value, 4) if isinstance(value, float) else value


def column_stats(df: pd.DataFrame) -> list[dict]:
    stats = []
    for name in df.columns:
        s = df[name]
        kind = column_type(s)
        entry = {
            "name": str(name), "type": kind,
            "missing": int(s.isna().sum()), "unique": int(s.nunique(dropna=True)),
        }
        if kind in {"integer", "decimal"} and s.notna().any():
            finite = s[np.isfinite(s)]  # inf would make min/max/mean unusable (null in JSON)
            entry["nonfinite"] = int(s.notna().sum() - len(finite))
            if len(finite):
                entry.update(min=_plain(finite.min()), max=_plain(finite.max()), mean=_plain(finite.mean()))
        elif kind == "date" and s.notna().any():
            d = s.dropna()
            entry.update(min=_plain(d.min()), max=_plain(d.max()))
        stats.append(entry)
    return stats


def data_health(df: pd.DataFrame) -> dict:
    return {
        "missing_cells": int(df.isna().sum().sum()),
        "duplicate_rows": int(df.duplicated().sum()),
    }


def _cell(value) -> str:
    if pd.isna(value):
        return ""
    if isinstance(value, pd.Timestamp):
        return value.strftime("%Y-%m-%d") if value == value.normalize() else value.isoformat(sep=" ")
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def preview_rows(df: pd.DataFrame, limit: int = PREVIEW_ROWS) -> list[list[str]]:
    return [[_cell(v) for v in row] for row in df.head(limit).itertuples(index=False, name=None)]


def _is_id_like(name: str) -> bool:
    parts = name.lower().replace("-", "_").replace(" ", "_").split("_")
    return any(p in _ID_LIKE for p in parts)


def suggest_questions(columns: list[dict], rows: int) -> list[str]:
    """Fixed templates filled with this file's column names. Not model output."""
    measures = [c["name"] for c in columns if c["type"] in {"integer", "decimal"} and not _is_id_like(c["name"])]
    cats = [
        c["name"] for c in columns
        if c["type"] == "text" and 1 < c["unique"] <= min(50, max(2, rows // 2)) and not _is_id_like(c["name"])
        and "date" not in c["name"].lower()
    ]
    dates = [c["name"] for c in columns if c["type"] == "date"] or [
        c["name"] for c in columns if c["type"] == "text" and "date" in c["name"].lower()
    ]
    out: list[str] = []
    if cats and measures:
        out.append(f"Which {cats[0]} has the highest total {measures[0]}?")
    if cats:
        out.append(f"How many rows are there per {cats[0]}?")
    if measures and len(cats) > 1:
        out.append(f"What is the average {measures[-1]} by {cats[1]}?")
    elif measures and cats:
        out.append(f"What is the average {measures[-1]} by {cats[0]}?")
    if dates and measures:
        out.append(f"How does total {measures[0]} change by month of {dates[0]}?")
    if not out and measures:
        out.append(f"What are the minimum, maximum and average of {measures[0]}?")
    if not out and columns:
        out.append(f"How many rows are there, and what does {columns[0]['name']} contain?")
    return out[:_MAX_SUGGESTIONS]


def summarize(path: Path, sheet: str | None = None) -> dict:
    """The whole payload of the preview panel and the upload summary card."""
    sheets = sheet_names(path)
    if sheets and sheet is None:
        sheet = sheets[0]
    if sheet is not None and sheet not in sheets:
        raise KeyError(sheet)
    df = read_frame(path, sheet)
    columns = column_stats(df)
    return {
        "filename": path.name,
        "kind": path.suffix.lower().lstrip("."),
        "size_bytes": path.stat().st_size,
        "sheets": sheets,
        "sheet": sheet,
        "rows": int(len(df)),
        "columns": columns,
        "preview": preview_rows(df),
        "health": data_health(df),
        "suggestions": suggest_questions(columns, len(df)),
    }
