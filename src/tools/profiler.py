from __future__ import annotations

import csv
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
        encoding = self._sniff_encoding(path)
        sep = self._sniff_delimiter(path, encoding)
        df_raw = pd.read_csv(
            path, header=None, dtype=str, encoding=encoding, sep=sep, engine="python"
        )
        sheet = self._profile_sheet(df_raw, "csv")
        return {"filename": Path(path).name, "file_type": "csv", "sheets": [sheet]}

    @staticmethod
    def _sniff_encoding(path: str) -> str:
        with open(path, "rb") as f:
            head = f.read(64 * 1024)
        if head.startswith(b"\xef\xbb\xbf"):
            return "utf-8-sig"
        try:
            head.decode("utf-8")
            return "utf-8"
        except UnicodeDecodeError:
            pass
        try:
            from charset_normalizer import from_bytes
            best = from_bytes(head).best()
            if best and best.encoding:
                return best.encoding
        except Exception:
            pass
        return "cp1252"

    @staticmethod
    def _sniff_delimiter(path: str, encoding: str) -> str:
        try:
            with open(path, "r", encoding=encoding, errors="replace") as f:
                sample = f.read(16 * 1024)
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
            return dialect.delimiter
        except Exception:
            return ","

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

        if fmt == "eav":
            df_view = df_raw.copy()
            df_view.columns = [str(i) for i in range(df_view.shape[1])]

            field_col, value_col = self._detect_eav_cols(df_view)
            field_series = df_view.iloc[:, field_col]
            value_series = df_view.iloc[:, value_col]

            subtotal_rows: list[int] = []
            unique_fields = field_series.dropna().unique().tolist()
            warnings.append(
                f"EAV format: col[{field_col}] = tên field, col[{value_col}] = giá trị. "
                f"Xem search_hint cho pattern indexing."
            )
            search_hint = (
                "import pandas as pd\n"
                f"df = pd.read_csv('FILENAME', header=None, dtype=str)\n"
                f"mask = df.iloc[:, {field_col}] == '<field_name>'\n"
                f"# case-insensitive substring:\n"
                f"hits = df[mask & df.iloc[:, {value_col}].str.contains('keyword', case=False, na=False)]\n"
                f"print(hits.iloc[:, {value_col}].tolist())"
            )

            columns: list[dict] = []
            _EAV_MAX_FIELDS = 40
            for field_name in unique_fields[:_EAV_MAX_FIELDS]:
                mask = field_series == field_name
                col_info = self._profile_column(value_series[mask], str(field_name))
                col_info["eav_field_col"] = field_col
                col_info["eav_value_col"] = value_col
                columns.append(col_info)

            data_rows = len(df_view)
        else:
            header_vals = df_raw.iloc[header_row].tolist()
            df = df_raw.iloc[header_row + 1:].copy()
            raw_names = [str(v) if pd.notna(v) else f"col_{i}" for i, v in enumerate(header_vals)]
            df.columns = self._dedupe_names(raw_names)
            df = df.reset_index(drop=True)
            subtotal_rows = self._detect_subtotal_rows(df)
            if subtotal_rows:
                warnings.append(
                    f"Subtotal rows at index {subtotal_rows} — exclude from aggregation"
                )
            search_hint = ""

            columns = []
            null_warn_count = 0
            for col in list(df.columns)[:50]:
                col_info = self._profile_column(df[col], str(col))
                columns.append(col_info)
                if col_info.get("null_pct", 0) > 0.9 and null_warn_count < 3:
                    warnings.append(f"Column '{col}' is {int(col_info['null_pct']*100)}% null")
                    null_warn_count += 1

            data_rows = len(df) - len(subtotal_rows)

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

    @staticmethod
    def _dedupe_names(names: list[str]) -> list[str]:
        seen: dict[str, int] = {}
        out: list[str] = []
        for n in names:
            if n in seen:
                seen[n] += 1
                out.append(f"{n}.{seen[n]}")
            else:
                seen[n] = 0
                out.append(n)
        return out

    def _detect_header_row(self, df_raw: pd.DataFrame, ws=None) -> int:
        max_rows = min(10, len(df_raw))
        best_row = 0
        best_score = -1.0

        for i in range(max_rows):
            row = df_raw.iloc[i]
            non_null = row.dropna()
            if len(non_null) == 0:
                continue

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
        if df_raw.shape[1] < 2:
            return "normal"

        col0_nan_ratio = df_raw.iloc[:, 0].isna().mean()
        col1_nunique = df_raw.iloc[:, 1].dropna().nunique()

        if col0_nan_ratio > 0.3 and col1_nunique < 15:
            return "eav"

        all_nan_rows = df_raw.isna().all(axis=1).sum()
        if all_nan_rows >= 2:
            return "multi-table"

        return "normal"

    def _detect_eav_cols(self, df: pd.DataFrame) -> tuple[int, int]:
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

        stripped = non_null.astype(str).str.strip()
        leading_zero_ratio = stripped.str.match(r"^0\d+$").mean()
        if leading_zero_ratio > 0.5:
            base["dtype"] = "string"
            base["unique_count"] = int(non_null.nunique())
            uniq = non_null.unique()
            step = max(1, len(uniq) // 20)
            base["examples"] = [str(e) for e in uniq[::step][:20].tolist()]
            return base

        numeric = pd.to_numeric(non_null.str.replace(",", "").str.replace(".", ""), errors="coerce")
        numeric_ratio = numeric.notna().mean()
        if numeric_ratio > 0.7:
            nums = numeric.dropna()
            base["dtype"] = "integer" if (nums == nums.round()).all() else "float"
            base["min"] = int(nums.min()) if base["dtype"] == "integer" else round(float(nums.min()), 2)
            base["max"] = int(nums.max()) if base["dtype"] == "integer" else round(float(nums.max()), 2)
            base["mean"] = int(nums.mean()) if base["dtype"] == "integer" else round(float(nums.mean()), 2)
            return base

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

        base["dtype"] = "string"
        base["unique_count"] = int(non_null.nunique())
        uniq = non_null.dropna().unique()
        _MAX_EXAMPLES = 40
        if len(uniq) <= _MAX_EXAMPLES:
            base["examples"] = [str(e) for e in uniq.tolist()]
        else:
            base["examples"] = [f"[{len(uniq)} unique values — gọi run_code để xem danh sách đầy đủ trước khi filter]"]
        return base
