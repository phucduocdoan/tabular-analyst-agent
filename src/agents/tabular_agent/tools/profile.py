from __future__ import annotations

import hashlib
import json
from pathlib import Path

from config import settings
from tools.sandbox import execute_python_code, session_dir

_PROFILE_CACHE_VERSION = "v2"


def safe_workspace_file(session_id: str, filename: str) -> Path | None:
    rel = Path(filename)
    if rel.is_absolute() or ".." in rel.parts:
        return None
    return session_dir(session_id) / rel


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _profile_cache_path(file_hash: str, schema_mode: str) -> Path:
    cache_dir = settings.workspace_root / ".profile_cache" / _PROFILE_CACHE_VERSION / schema_mode
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir / f"{file_hash}.json"


def _is_successful_profile_result(result: str) -> bool:
    try:
        payload = json.loads(result)
    except (TypeError, json.JSONDecodeError):
        return False
    return (
        isinstance(payload, dict)
        and payload.get("exit_code") == 0
        and bool(str(payload.get("stdout") or "").strip())
    )


def _write_profile_cache(path: Path, content: str) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(path)


def _with_current_profile_filename(result: str, filename: str) -> str:
    try:
        payload = json.loads(result)
        profile = json.loads(payload.get("stdout") or "")
    except (AttributeError, TypeError, json.JSONDecodeError):
        return result

    if not isinstance(payload, dict) or not isinstance(profile, dict):
        return result

    profile["filename"] = Path(filename).name
    payload["stdout"] = json.dumps(profile, ensure_ascii=False, default=str)
    return json.dumps(payload, ensure_ascii=False)


def _profile_cache_key(schema_mode: str, filename: str, file_hash: str | None = None) -> str:
    if file_hash:
        return f"{schema_mode}:sha256:{file_hash}:{filename}"
    return f"{schema_mode}:path:{filename}"


def _profile_cache_key_filename(cache_key: str) -> str:
    parts = cache_key.split(":", 3)
    if len(parts) == 4 and parts[1] in {"sha256", "path"}:
        return parts[3]
    return cache_key.split(":", 1)[1] if ":" in cache_key else cache_key


def _store_profile_cache(
    profile_cache: dict[str, str],
    *,
    schema_mode: str,
    filename: str,
    cache_key: str,
    result: str,
) -> None:
    for existing_key in list(profile_cache):
        existing_schema = existing_key.split(":", 1)[0]
        if (
            existing_schema == schema_mode
            and _profile_cache_key_filename(existing_key) == filename
            and existing_key != cache_key
        ):
            profile_cache.pop(existing_key, None)
    profile_cache[cache_key] = result


def has_current_profile_cache(
    session_id: str,
    filename: str,
    profile_cache: dict[str, str],
    *,
    schema_mode: str,
) -> bool:
    """Return whether the in-memory cache has a profile for the current file content."""
    file_hash: str | None = None
    file_path = safe_workspace_file(session_id, filename)
    if file_path is not None and file_path.exists():
        file_hash = _file_sha256(file_path)
    return _profile_cache_key(schema_mode, filename, file_hash) in profile_cache


def _slim_sheet_summary(sheet: dict) -> list[str]:
    lines: list[str] = []
    fmt = sheet.get("format") or "?"
    sheet_name = sheet.get("sheet_name")
    header = f"  format={fmt}"
    if sheet_name and sheet_name != "csv":
        header += f", sheet={sheet_name}"
    if sheet.get("header_row") is not None:
        header += f", header_row={sheet.get('header_row')}"
    if sheet.get("data_rows") is not None:
        header += f", data_rows={sheet.get('data_rows')}"
    lines.append(header)

    cols = sheet.get("columns") or []
    col_names = [str(c.get("name", "?")) for c in cols[:12]]
    if col_names:
        suffix = f" (+{len(cols) - 12} more)" if len(cols) > 12 else ""
        lines.append(f"  columns=[{', '.join(col_names)}]{suffix}")

    subtotal_rows = sheet.get("subtotal_rows") or []
    if subtotal_rows:
        lines.append(f"  subtotal_rows={subtotal_rows[:20]}")

    for w in (sheet.get("warnings") or [])[:3]:
        lines.append(f"  warning: {str(w)[:240]}")

    hint = sheet.get("search_hint")
    if hint:
        lines.append(f"  hint: {str(hint)[:400]}")
    return lines


def format_profile_summaries(
    profile_cache: dict[str, str],
    filenames: set[str] | None = None,
) -> str:
    """Slim per-file summary from cached profile JSONs, for system prompt injection."""
    blocks: list[str] = []
    for cache_key, raw in profile_cache.items():
        filename = _profile_cache_key_filename(cache_key)
        if filenames is not None and filename not in filenames:
            continue
        try:
            payload = json.loads(raw)
            profile = json.loads(payload.get("stdout") or "")
        except (TypeError, json.JSONDecodeError):
            continue
        if not isinstance(profile, dict):
            continue
        sheets = profile.get("sheets") or []
        if not sheets:
            continue
        parts = [f"- {filename}"]
        for sheet in sheets:
            parts.extend(_slim_sheet_summary(sheet))
        blocks.append("\n".join(parts))
    if not blocks:
        return ""
    header = (
        "Đã profile các file (dùng thông tin này khi viết code, "
        "không cần gọi lại profile_file):"
    )
    return header + "\n" + "\n\n".join(blocks)


async def profile_file_core(
    session_id: str,
    filename: str,
    profile_cache: dict[str, str],
    *,
    schema_mode: str,
) -> str:
    cache_path: Path | None = None
    file_path = safe_workspace_file(session_id, filename)
    file_hash: str | None = None
    if file_path is not None and file_path.exists():
        file_hash = _file_sha256(file_path)

    local_cache_key = _profile_cache_key(schema_mode, filename, file_hash)
    if local_cache_key in profile_cache:
        return profile_cache[local_cache_key]

    if file_hash:
        cache_path = _profile_cache_path(file_hash, schema_mode)
        if cache_path.exists():
            cached = _with_current_profile_filename(
                cache_path.read_text(encoding="utf-8"),
                filename,
            )
            _store_profile_cache(
                profile_cache,
                schema_mode=schema_mode,
                filename=filename,
                cache_key=local_cache_key,
                result=cached,
            )
            return cached

    safe = filename.replace("\\", "\\\\").replace("'", "\\'")
    code = f"from _profiler import WorkbookProfiler; print(WorkbookProfiler().profile('{safe}'))"
    result = await execute_python_code(session_id, code)
    _store_profile_cache(
        profile_cache,
        schema_mode=schema_mode,
        filename=filename,
        cache_key=local_cache_key,
        result=result,
    )
    if cache_path is not None and _is_successful_profile_result(result):
        _write_profile_cache(cache_path, result)
    return result
