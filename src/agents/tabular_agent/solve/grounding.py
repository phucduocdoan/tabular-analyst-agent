from __future__ import annotations

import json
import re
import unicodedata
from difflib import SequenceMatcher
from typing import Any

from agents.tabular_agent.utils import parse_execute_python_result


def normalize_text(value: Any) -> str:
    text = str(value or "").lower().strip()
    text = unicodedata.normalize("NFD", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def parse_profile_payload(raw: str) -> dict | None:
    payload = parse_execute_python_result(raw)
    if not payload or payload.get("exit_code") != 0:
        return None
    try:
        profile = json.loads(payload.get("stdout") or "")
    except (TypeError, json.JSONDecodeError):
        return None
    return profile if isinstance(profile, dict) else None


def _score_text(query_norm: str, text: Any) -> float:
    candidate = normalize_text(text)
    if not query_norm or not candidate:
        return 0.0
    score = SequenceMatcher(None, query_norm, candidate).ratio()
    query_tokens = set(query_norm.split())
    candidate_tokens = set(candidate.split())
    if query_tokens and candidate_tokens:
        score += 0.15 * (len(query_tokens & candidate_tokens) / len(query_tokens))
    if candidate in query_norm or query_norm in candidate:
        score += 0.2
    return score


def _top_scored(items: list[dict], limit: int) -> list[dict]:
    items = [item for item in items if item.get("score", 0) > 0]
    items.sort(key=lambda item: item.get("score", 0), reverse=True)
    return items[:limit]


def build_solve_context(
    question: str,
    profiled_files: list[tuple[str, dict | None]],
    *,
    schema_mode: str,
) -> dict:
    query_norm = normalize_text(question)
    context = {
        "question": question,
        "schema_mode": schema_mode,
        "allowed_csv_paths": [csv_path for csv_path, _ in profiled_files],
        "files": [],
    }

    for csv_path, profile in profiled_files:
        if not profile:
            context["files"].append({
                "csv_path": csv_path,
                "profile_error": "unparseable_profile",
            })
            continue

        file_entry = {
            "csv_path": csv_path,
            "filename": profile.get("filename", ""),
            "file_type": profile.get("file_type", ""),
            "sheets": [],
        }

        for sheet in (profile.get("sheets") or [])[:5]:
            columns = []
            candidate_columns = []
            candidate_values = []

            for col in (sheet.get("columns") or [])[:80]:
                if not isinstance(col, dict):
                    continue
                compact_col = {
                    "name": col.get("name", ""),
                    "dtype": col.get("dtype", ""),
                }
                if "examples" in col:
                    compact_col["examples"] = col.get("examples", [])[:8]
                for stat_key in ("min", "max", "mean", "null_pct"):
                    if stat_key in col:
                        compact_col[stat_key] = col[stat_key]
                columns.append(compact_col)

                col_score = _score_text(query_norm, col.get("name", ""))
                examples = col.get("examples") or []
                best_example_score = 0.0
                best_examples = []
                for example in examples:
                    score = _score_text(query_norm, example)
                    if score > best_example_score:
                        best_example_score = score
                    if score > 0.25:
                        best_examples.append(str(example))
                        candidate_values.append({
                            "column": col.get("name", ""),
                            "value": str(example),
                            "score": round(score, 3),
                        })
                if col_score > 0.15 or best_example_score > 0.25:
                    candidate_columns.append({
                        "name": col.get("name", ""),
                        "dtype": col.get("dtype", ""),
                        "score": round(max(col_score, best_example_score), 3),
                        "matched_examples": best_examples[:5],
                    })

            file_entry["sheets"].append({
                "sheet_name": sheet.get("sheet_name", ""),
                "format": sheet.get("format", "normal"),
                "header_row": sheet.get("header_row"),
                "data_rows": sheet.get("data_rows"),
                "subtotal_rows": sheet.get("subtotal_rows", []),
                "warnings": sheet.get("warnings", [])[:8],
                "raw_sample": (sheet.get("raw_sample") or [])[:6],
                "columns": columns[:50],
                "candidate_columns": _top_scored(candidate_columns, 10),
                "candidate_values": _top_scored(candidate_values, 15),
            })

        context["files"].append(file_entry)

    return context


def format_solve_context(context: dict) -> str:
    return json.dumps(context, ensure_ascii=False, indent=2, default=str)


def summarize_solve_context(context: dict) -> dict:
    files = []
    for file_entry in context.get("files", []):
        sheets = []
        for sheet in file_entry.get("sheets", []):
            sheets.append({
                "sheet_name": sheet.get("sheet_name", ""),
                "format": sheet.get("format", ""),
                "candidate_columns": sheet.get("candidate_columns", [])[:5],
                "candidate_values": sheet.get("candidate_values", [])[:8],
                "warnings": sheet.get("warnings", [])[:4],
            })
        files.append({
            "csv_path": file_entry.get("csv_path", ""),
            "profile_error": file_entry.get("profile_error"),
            "sheets": sheets,
        })
    return {
        "allowed_csv_paths": context.get("allowed_csv_paths", []),
        "files": files,
    }
