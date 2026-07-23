from __future__ import annotations

import json
import re
import warnings
from pathlib import Path

import pandas as pd

warnings.filterwarnings("ignore")


class WorkbookProfiler:
    def profile(self, path: str) -> str:
        p = Path(path)
        ext = p.suffix.lower()
        if ext in (".xlsx", ".xls"):
            result = self._profile_xlsx(path)
        else:
            result = self._profile_csv(path)
        return json.dumps(result, ensure_ascii=False, default=str)

    def _profile_csv(self, path: str) -> dict:
        df_raw = pd.read_csv(path, header=None, dtype=str)
        sheet = self._profile_sheet(df_raw, "csv")
        return {"filename": Path(path).name, "file_type": "csv", "sheets": [sheet]}

    def _profile_xlsx(self, path: str) -> dict:
        try:
            import openpyxl
            wb = openpyxl.load_workbook(path, data_only=True)
        except Exception:
            wb = None

        xl = pd.ExcelFile(path)
        sheets = []
        for sheet_name in xl.sheet_names:
            df_raw = xl.parse(sheet_name, header=None, dtype=str)
            ws = wb[sheet_name] if wb and sheet_name in wb.sheetnames else None
            if ws is not None:
                df_raw = self._unmerge(df_raw, ws)
            sheets.append(self._profile_sheet(df_raw, sheet_name, ws))
        return {"filename": Path(path).name, "file_type": "xlsx", "sheets": sheets}

    def _unmerge(self, df: pd.DataFrame, ws) -> pd.DataFrame:
        """Fill merged cell ranges by propagating the top-left value."""
        df = df.copy()
        try:
            for merged in ws.merged_cells.ranges:
                val = df.iat[merged.min_row - 1, merged.min_col - 1]
                for row in range(merged.min_row - 1, merged.max_row):
                    for col in range(merged.min_col - 1, merged.max_col):
                        if row < df.shape[0] and col < df.shape[1]:
                            df.iat[row, col] = val
        except Exception:
            pass
        return df

    def _profile_sheet(self, df_raw: pd.DataFrame, sheet_name: str, ws=None) -> dict:
        warnings: list[str] = []

        fmt = self._detect_format(df_raw)
        header_row = self._detect_header_row(df_raw, ws)

        # Re-read with correct header for normal/multi-table
        if fmt == "eav":
            df = df_raw.copy()
            col_names = [str(i) for i in range(df.shape[1])]
            df.columns = col_names

            # Detect which column is the field-name column: lowest nunique among non-mostly-null cols
            field_col, value_col = self._detect_eav_cols(df)

            subtotal_rows: list[int] = []
            field_names = df.iloc[:, field_col].dropna().unique()[:20].tolist()
            warnings.append(
                f"EAV format: each entity spans multiple rows. "
                f"col[{field_col}] has field names {field_names}, col[{value_col}] has the value. "
                f"Read with header=None. DO NOT use header_row."
            )
            search_hint = (
                "import pandas as pd\n"
                f"df = pd.read_csv('FILENAME', header=None, dtype=str)\n"
                f"# field_col={field_col}, value_col={value_col}\n"
                f"results = df[(df[{field_col}]=='<field_name>') & (df[{value_col}].astype(str).str.contains('keyword', case=False, na=False))]\n"
                f"print(results[{value_col}].tolist())"
            )
        else:
            # Build df with detected header
            header_vals = df_raw.iloc[header_row].tolist()
            df = df_raw.iloc[header_row + 1 :].copy()
            df.columns = [str(v) if pd.notna(v) else f"col_{i}" for i, v in enumerate(header_vals)]
            df = df.reset_index(drop=True)
            subtotal_rows = self._detect_subtotal_rows(df)
            if subtotal_rows:
                warnings.append(
                    f"Subtotal rows at index {subtotal_rows} — exclude from aggregation"
                )
            search_hint = ""

        # Column profiling (skip EAV structural cols)
        columns = []
        null_warn_count = 0
        profile_cols = list(df.columns)
        for col in profile_cols[:50]:  # cap at 50 cols to stay within token budget
            col_info = self._profile_column(df[col], str(col))
            columns.append(col_info)
            if col_info.get("null_pct", 0) > 0.9 and null_warn_count < 3:
                warnings.append(f"Column '{col}' is {int(col_info['null_pct']*100)}% null")
                null_warn_count += 1
        if null_warn_count == 3 and any(c.get("null_pct", 0) > 0.9 for c in columns[null_warn_count:]):
            warnings.append("… and more high-null columns omitted")

        data_rows = len(df) - len(subtotal_rows)

        # Raw sample: first 6 rows of original file for agent to cross-check
        raw_rows = []
        for _, row in df_raw.head(6).iterrows():
            raw_rows.append([str(v) if pd.notna(v) else None for v in row.tolist()[:20]])

        result: dict = {
            "sheet_name": sheet_name,
            "format": fmt,
            "header_row": None if fmt == "eav" else header_row,
            "data_rows": data_rows,
            "subtotal_rows": subtotal_rows,
            "raw_sample": raw_rows,
            "columns": columns,
            "warnings": warnings,
        }
        if search_hint:
            result["search_hint"] = search_hint
        return result

    def _detect_header_row(self, df_raw: pd.DataFrame, ws=None) -> int:
        """Return 0-indexed row index most likely to be the header."""
        max_rows = min(10, len(df_raw))
        best_row = 0
        best_score = -1.0

        for i in range(max_rows):
            row = df_raw.iloc[i]
            non_null = row.dropna()
            if len(non_null) == 0:
                continue
            # string_ratio: fraction of cells that are non-numeric strings
            def is_string_label(v) -> bool:
                s = str(v).strip()
                if not s or s.lower() in ("nan", "none", ""):
                    return False
                try:
                    float(s.replace(",", "").replace(".", ""))
                    return False
                except ValueError:
                    return True

            str_ratio = sum(is_string_label(v) for v in non_null) / len(non_null)

            # Bold bonus from openpyxl
            bold_bonus = 0.0
            if ws is not None:
                try:
                    bold_count = sum(
                        1 for cell in list(ws.rows)[i]
                        if cell.font and cell.font.bold
                    )
                    bold_bonus = bold_count / max(len(list(ws.rows)[i]), 1) * 0.3
                except Exception:
                    pass

            score = str_ratio + bold_bonus
            if score > best_score:
                best_score = score
                best_row = i

        return best_row

    def _detect_format(self, df_raw: pd.DataFrame) -> str:
        """Detect normal / eav / multi-table from structural signals."""
        if df_raw.shape[1] < 2:
            return "normal"

        col0_nan_ratio = df_raw.iloc[:, 0].isna().mean()
        col1_nunique = df_raw.iloc[:, 1].dropna().nunique()

        # EAV: col[0] mostly empty (entity ID rows), col[1] has few distinct field names
        if col0_nan_ratio > 0.3 and col1_nunique < 15:
            return "eav"

        # Multi-table: at least 2 fully-empty rows act as separators
        all_nan_rows = df_raw.isna().all(axis=1).sum()
        if all_nan_rows >= 2:
            return "multi-table"

        return "normal"

    def _detect_eav_cols(self, df: pd.DataFrame) -> tuple[int, int]:
        """Return (field_col_index, value_col_index) by finding the column with lowest
        nunique among cols that are not mostly-null (null_ratio < 0.5)."""
        n_cols = min(df.shape[1], 6)
        candidates = []
        for i in range(n_cols):
            col = df.iloc[:, i]
            null_ratio = col.isna().mean()
            if null_ratio < 0.5:
                candidates.append((col.dropna().nunique(), i))
        if not candidates:
            return (1, 2)
        candidates.sort()
        field_col = candidates[0][1]
        # value_col = next non-null col after field_col, or field_col+1
        for i in range(field_col + 1, n_cols):
            if df.iloc[:, i].isna().mean() < 0.5:
                return (field_col, i)
        return (field_col, min(field_col + 1, df.shape[1] - 1))

    def _detect_subtotal_rows(self, df: pd.DataFrame) -> list[int]:
        _SUBTOTAL_KEYWORDS = re.compile(
            r"(tổng|cộng|total|subtotal|grand\s*total)", re.IGNORECASE
        )
        result = []
        for col in list(df.columns)[:3]:
            for idx, val in df[col].items():
                if isinstance(idx, int) and pd.notna(val) and _SUBTOTAL_KEYWORDS.search(str(val)):
                    if idx not in result:
                        result.append(idx)
        return sorted(result)

    def _profile_column(self, series: pd.Series, name: str) -> dict:
        non_null = series.dropna()
        total = len(series)
        null_pct = round((total - len(non_null)) / max(total, 1), 3)
        base: dict = {"name": name, "null_pct": null_pct}

        if len(non_null) == 0:
            base["dtype"] = "empty"
            return base

        # Try numeric
        numeric = pd.to_numeric(non_null.str.replace(",", "").str.replace(".", ""), errors="coerce")
        numeric_ratio = numeric.notna().mean()
        if numeric_ratio > 0.7:
            nums = numeric.dropna()
            base["dtype"] = "integer" if (nums == nums.round()).all() else "float"
            base["min"] = int(nums.min()) if base["dtype"] == "integer" else round(float(nums.min()), 2)
            base["max"] = int(nums.max()) if base["dtype"] == "integer" else round(float(nums.max()), 2)
            base["mean"] = int(nums.mean()) if base["dtype"] == "integer" else round(float(nums.mean()), 2)
            return base

        # Try datetime — require date-like pattern AND year >= 1900 to avoid false positives
        _DATE_PATTERN = re.compile(r"\d{1,4}[-/]\d{1,2}[-/]\d{1,4}|\d{2}/\d{2}/\d{4}")
        date_sample = non_null.head(20)
        pattern_hits = date_sample.astype(str).str.match(_DATE_PATTERN).mean()
        if pattern_hits > 0.7:
            parsed_dates = pd.to_datetime(date_sample, dayfirst=True, errors="coerce")
            valid = parsed_dates.dropna()
            if len(valid) > 0 and (valid.dt.year >= 1900).all():
                all_dates = pd.to_datetime(non_null, dayfirst=True, errors="coerce").dropna()
                all_dates = all_dates[all_dates.dt.year >= 1900]
                base["dtype"] = "datetime"
                base["min"] = str(all_dates.min().date()) if len(all_dates) else None
                base["max"] = str(all_dates.max().date()) if len(all_dates) else None
                return base

        # String
        base["dtype"] = "string"
        base["unique_count"] = int(non_null.nunique())
        examples = non_null.dropna().unique()[:3].tolist()
        base["examples"] = [str(e) for e in examples]
        return base
