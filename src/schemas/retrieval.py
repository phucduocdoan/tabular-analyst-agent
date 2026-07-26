from __future__ import annotations

from pydantic import BaseModel, Field


class CatalogEntry(BaseModel):
    doc_id: str
    company: str
    year: int
    report_type: str
    report_type_vi: str
    csv_path: str
    statement: str = ""
    keywords: list[str] = Field(default_factory=list)
    key_items: list[str] = Field(default_factory=list)
    page: int | None = None


class ParsedQuery(BaseModel):
    companies: list[str]
    years: list[int]
    report_types: list[str]
    metric_keywords: list[str]
    is_comparison: bool
    is_derived: bool


class RetrievedTable(BaseModel):
    doc_id: str
    csv_path: str
    score: float
    report_type: str
    description: str = ""
    keywords: list[str] = Field(default_factory=list)


class PredictionOutput(BaseModel):
    id: str
    question: str
    answer: float | None
    relevant_docs: list[str]
    relevant_tables: list[str]
    pandas_query: str
    csv_path: str
