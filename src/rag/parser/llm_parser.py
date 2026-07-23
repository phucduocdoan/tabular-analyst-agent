"""LLM-based query parser for Vietnamese BCTC questions.

Replaces hardcoded ticker regex approach with LLM structured output
so all companies in the dataset are handled correctly.
"""
from __future__ import annotations

from llm.factory import get_catalog_llm
from agents.tabular_agent.prompt import get_parser_prompt
from schemas.retrieval import ParsedQuery


class LLMParser:
    def __init__(self, schema_mode: str = "general") -> None:
        self._llm = get_catalog_llm()
        self._schema_mode = schema_mode

    def parse(self, question: str) -> ParsedQuery:
        structured = self._llm.with_structured_output(ParsedQuery)
        return structured.invoke([
            {"role": "system", "content": get_parser_prompt(self._schema_mode)},
            {"role": "user", "content": question},
        ])


def parse_query(question: str, schema_mode: str = "general") -> ParsedQuery:
    return LLMParser(schema_mode=schema_mode).parse(question)
