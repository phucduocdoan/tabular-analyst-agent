"""Guards: result acceptance, bool regression, evidence population."""
from __future__ import annotations

from unittest.mock import patch

from agents.tabular_agent.pandas_solver.helpers.guards import GuardResult, guard_result


def _payload(result, *, stdout="", has_result=True, exit_code=0):
    return {
        "exit_code": exit_code,
        "stdout": stdout,
        "stderr": "",
        "has_result": has_result,
        "result": result,
    }


def test_numeric_string_coerced_to_float():
    g = guard_result(_payload("123.5", stdout="debug 999\n"))
    assert g.ok is True
    assert g.result == 123.5


def test_plain_text_string_accepted():
    g = guard_result(_payload("Alice"))
    assert g.ok is True
    assert g.result == "Alice"


def test_list_accepted():
    g = guard_result(_payload(["Alice", "Bob"]))
    assert g.ok is True
    assert g.result == ["Alice", "Bob"]


def test_dict_accepted():
    g = guard_result(_payload({"key": "value"}))
    assert g.ok is True
    assert g.result == {"key": "value"}


def test_bool_accepted_regression():
    """Fix #2: bool must not be rejected as unsupported_result_type."""
    g = guard_result(_payload(True))
    assert g.ok is True
    assert g.result is True

    g_false = guard_result(_payload(False))
    assert g_false.ok is True
    assert g_false.result is False


def test_rejects_none():
    g = guard_result(_payload(None))
    assert g.ok is False
    assert "unsupported_result_type" in g.error


def test_rejects_missing_result():
    g = guard_result({
        "exit_code": 0, "stdout": "999\n", "stderr": "",
        "has_result": False, "result": None,
    })
    assert g.ok is False
    assert "missing_result" in g.error


def test_rejects_nan():
    g = guard_result(_payload("nan"))
    assert g.ok is False
    assert "nan_or_inf" in g.error


def test_rejects_nonzero_exit_code():
    g = guard_result(_payload(42, exit_code=1))
    assert g.ok is False
    assert "execution_failed" in g.error


def test_evidence_populated_from_stdout():
    """Fix #1: evidence carries the trimmed stdout."""
    stdout = "Doãn Văn Sơn\nNguyễn Sơn\n2"
    g = guard_result(_payload(2, stdout=stdout))
    assert g.ok is True
    assert "Doãn Văn Sơn" in g.evidence
    assert "Nguyễn Sơn" in g.evidence


def test_evidence_truncated_to_settings_limit():
    long_stdout = "x" * 10_000
    with patch("agents.tabular_agent.pandas_solver.helpers.guards.settings") as mock_settings:
        mock_settings.max_execute_python_stdout_chars = 100
        g = guard_result(_payload(1, stdout=long_stdout))
    assert g.ok is True
    assert len(g.evidence) <= 100


def test_evidence_empty_when_no_stdout():
    g = guard_result(_payload(42, stdout=""))
    assert g.ok is True
    assert g.evidence == ""
