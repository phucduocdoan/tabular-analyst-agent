"""LLM-based query parser for Vietnamese BCTC questions.

Replaces hardcoded ticker regex approach with LLM structured output
so all companies in the dataset are handled correctly.
"""
from __future__ import annotations

from llm.factory import get_chat_model
from modules.rag.parser.prompt import SYSTEM_PROMPT
from schemas.retrieval import ParsedQuery


class LLMParser:
    def __init__(self) -> None:
        self._llm = get_chat_model(temperature=0)

    def parse(self, question: str) -> ParsedQuery:
        structured = self._llm.with_structured_output(ParsedQuery)
        return structured.invoke([
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": question},
        ])


def parse_query(question: str) -> ParsedQuery:
    return LLMParser().parse(question)
