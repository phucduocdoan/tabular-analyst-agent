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


async def profile_file_core(
    session_id: str,
    filename: str,
    profile_cache: dict[str, str],
    *,
    schema_mode: str,
) -> str:
    local_cache_key = f"{schema_mode}:{filename}"
    if local_cache_key in profile_cache:
        return profile_cache[local_cache_key]

    cache_path: Path | None = None
    file_path = safe_workspace_file(session_id, filename)
    if file_path is not None and file_path.exists():
        cache_path = _profile_cache_path(_file_sha256(file_path), schema_mode)
        if cache_path.exists():
            cached = _with_current_profile_filename(
                cache_path.read_text(encoding="utf-8"),
                filename,
            )
            profile_cache[local_cache_key] = cached
            return cached

    safe = filename.replace("\\", "\\\\").replace("'", "\\'")
    code = f"from _profiler import WorkbookProfiler; print(WorkbookProfiler().profile('{safe}'))"
    result = await execute_python_code(session_id, code)
    profile_cache[local_cache_key] = result
    if cache_path is not None and _is_successful_profile_result(result):
        _write_profile_cache(cache_path, result)
    return result
