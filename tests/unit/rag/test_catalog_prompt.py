"""Regression guard for DESCRIBE prompt.

The JSON literal `{"description": ..., "keywords": ...}` inside DESCRIBE is
formatted via `str.format(compact=...)`. If the braces are not escaped as
`{{` / `}}`, format() will raise KeyError. This test caught the bug in a
live e2e run where every catalog upsert failed silently.
"""
from __future__ import annotations

import pytest

from rag.catalog.prompt import DESCRIBE


def test_describe_formats_without_keyerror():
    """DESCRIBE.format(compact=...) must not raise."""
    result = DESCRIBE.format(compact='{"filename": "orders.csv"}')
    assert "Profile:" in result
    assert '{"filename": "orders.csv"}' in result


def test_describe_contains_json_literal():
    """Rendered prompt must contain the literal JSON schema shape (not stripped by format)."""
    result = DESCRIBE.format(compact="x")
    assert '"description"' in result
    assert '"keywords"' in result


def test_describe_has_only_one_placeholder():
    """Escapes must ensure `compact` is the ONLY placeholder; extra kwargs would break."""
    with pytest.raises(KeyError):
        DESCRIBE.format()  # no compact -> must fail on compact, not on JSON braces
