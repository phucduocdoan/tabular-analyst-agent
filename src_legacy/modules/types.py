"""Shared types for retrieval and execution modules."""
from __future__ import annotations

from dataclasses import dataclass

_QUERY_RT_TO_CATALOG: dict[str, str] = {
    "bcdk": "balance_sheet",
    "kqkd": "income_statement",
    "lctt": "cash_flow",
    "tm":   "notes",
}
_ALL_QUERY_RT = frozenset(_QUERY_RT_TO_CATALOG)


@dataclass
class RetrievedTable:
    doc_id: str
    csv_path: str
    score: float
    report_type: str    # bcdk / kqkd / lctt / tm / ""
