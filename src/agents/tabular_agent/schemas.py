from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class OrchestrationOutput(BaseModel):
    action: Literal["chitchat", "retrieve_new", "reuse_previous", "no_data_needed"] = "retrieve_new"
    resolved_question: str = ""
    rewritten_query: str = ""
    multi_queries: list[str] = Field(default_factory=list)
    hyde: str = ""
    direct_answer: str = ""
    reason: str = ""


class QueryPlanOutput(BaseModel):
    resolved_question: str = ""
    rewritten_query: str = ""
    multi_queries: list[str] = Field(default_factory=list)
    hyde: str = ""
    reason: str = ""


class VerifyCoverageOutput(BaseModel):
    relevant: list[str] = Field(default_factory=list)
