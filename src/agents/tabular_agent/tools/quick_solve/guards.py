from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class GuardResult:
    ok: bool
    result: Any = None
    error: str | None = None


_ACCEPTED_TYPES = (int, float, str, list, dict, tuple)


def guard_result(payload: dict | None) -> GuardResult:
    """Accept any JSON-serializable result from sandbox execution.

    Rejects only:
      - unparseable / missing payload
      - execution failure (non-zero exit)
      - missing `result` assignment
      - explicit None
      - NaN / Inf for numeric values
      - bool (subtype of int; usually reflects a wrong answer type)
    """
    if not payload:
        return GuardResult(False, error="result_guard_failed: unparseable_execute_payload")

    if payload.get("exit_code", 0) != 0:
        stderr = str(payload.get("stderr") or payload.get("stdout") or "").strip()
        return GuardResult(False, error=f"execution_failed: {stderr[:500]}")

    if not payload.get("has_result"):
        return GuardResult(False, error="result_guard_failed: missing_result")

    value: Any = payload.get("result")
    if value is None or isinstance(value, bool):
        return GuardResult(False, error=f"result_guard_failed: unsupported_result_type: {type(value).__name__}")

    if isinstance(value, (int, float)):
        if not math.isfinite(float(value)):
            return GuardResult(False, error="result_guard_failed: nan_or_inf")
        return GuardResult(True, result=value)

    if isinstance(value, str):
        text = value.strip()
        cleaned = text.replace(",", "")
        try:
            numeric = float(cleaned)
        except ValueError:
            return GuardResult(True, result=text)
        if not math.isfinite(numeric):
            return GuardResult(False, error="result_guard_failed: nan_or_inf")
        return GuardResult(True, result=numeric)

    if isinstance(value, _ACCEPTED_TYPES):
        return GuardResult(True, result=value)

    return GuardResult(False, error=f"result_guard_failed: unsupported_result_type: {type(value).__name__}")
