from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import sys
from pathlib import Path

from config import settings

_SAFE_SESSION = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
_RESULT_MARKER = "__AGENT_RESULT_JSON__="
_PROFILER_SRC = Path(__file__).parent / "profiler.py"


def stage_profiler(workspace: Path) -> None:
    stage_workspace_file(_PROFILER_SRC, workspace / "_profiler.py")


class SandboxError(RuntimeError):
    pass


def session_dir(session_id: str) -> Path:
    if not _SAFE_SESSION.fullmatch(session_id):
        raise SandboxError("Invalid session_id")
    path = (settings.workspace_root / session_id).resolve()
    root = settings.workspace_root.resolve()
    if root not in path.parents:
        raise SandboxError("Workspace escape blocked")
    path.mkdir(parents=True, exist_ok=True)
    return path


def stage_workspace_file(src: Path, dst: Path) -> None:
    """Place src at dst with minimal IO while keeping Docker mounts valid."""
    src = src.resolve()
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() or dst.is_symlink():
        dst.unlink()

    if settings.execution_backend == "local":
        try:
            dst.symlink_to(src)
            return
        except OSError:
            pass

    try:
        os.link(src, dst)
        return
    except OSError:
        shutil.copy2(src, dst)


def _instrument_code(code: str) -> str:
    return f"""{code.rstrip()}

try:
    __agent_result_value = result
except NameError:
    __agent_has_result = False
    __agent_result_value = None
else:
    __agent_has_result = True
    try:
        __agent_result_str = str(__agent_result_value)
        if len(__agent_result_str) > {settings.max_execute_python_stdout_chars}:
            __agent_result_str = None
    except Exception:
        __agent_result_str = None
    try:
        __agent_result_repr = repr(__agent_result_value)
        if len(__agent_result_repr) > {settings.max_execute_python_stdout_chars}:
            __agent_result_repr = None
    except Exception:
        __agent_result_repr = None
    try:
        import numpy as __agent_np
        if isinstance(__agent_result_value, __agent_np.generic):
            __agent_result_value = __agent_result_value.item()
    except Exception:
        pass

import json as __agent_json
print({_RESULT_MARKER!r} + __agent_json.dumps({{
    "has_result": __agent_has_result,
    "result": __agent_result_value,
    "result_type": type(__agent_result_value).__name__ if __agent_has_result else None,
    "result_str": __agent_result_str if __agent_has_result else None,
    "result_repr": __agent_result_repr if __agent_has_result else None,
}}, ensure_ascii=False, default=str))
"""


def _extract_structured_result(stdout_text: str) -> tuple[str, dict]:
    lines = stdout_text.splitlines(keepends=True)
    result_payload = {
        "has_result": False,
        "result": None,
        "result_type": None,
        "result_str": None,
        "result_repr": None,
    }

    for i in range(len(lines) - 1, -1, -1):
        line_body = lines[i].rstrip("\r\n")
        if not line_body.startswith(_RESULT_MARKER):
            continue
        try:
            parsed = json.loads(line_body[len(_RESULT_MARKER):])
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            result_payload["has_result"] = bool(parsed.get("has_result"))
            result_payload["result"] = parsed.get("result")
            result_payload["result_type"] = parsed.get("result_type")
            result_payload["result_str"] = parsed.get("result_str")
            result_payload["result_repr"] = parsed.get("result_repr")
            del lines[i]
            break

    return "".join(lines), result_payload


def _result_payload(returncode: int, stdout: bytes, stderr: bytes) -> str:
    max_chars = settings.max_output_chars
    stdout_text = stdout.decode("utf-8", errors="replace")
    clean_stdout, structured = _extract_structured_result(stdout_text)
    payload = {
        "exit_code": returncode,
        "stdout": clean_stdout[-max_chars:],
        "stderr": stderr.decode("utf-8", errors="replace")[-max_chars // 2:],
        "execution_backend": settings.execution_backend,
        **structured,
    }
    return json.dumps(payload, ensure_ascii=False)


def _error_payload(message: str) -> str:
    payload = {
        "exit_code": 1,
        "stdout": "",
        "stderr": message[-settings.max_output_chars // 2:],
        "execution_backend": settings.execution_backend,
        "has_result": False,
        "result": None,
        "result_type": None,
        "result_str": None,
        "result_repr": None,
    }
    return json.dumps(payload, ensure_ascii=False)


async def run_python_local(session_id: str, code: str, timeout: int | None = None) -> str:
    workspace = session_dir(session_id)
    script = workspace / "_agent_code.py"
    script.write_text(_instrument_code(code), encoding="utf-8")
    timeout = timeout or settings.execution_timeout_seconds

    child_env = {
        "PATH": os.environ.get("PATH", ""),
        "PYTHONPATH": os.environ.get("PYTHONPATH", ""),
        "PYTHONUNBUFFERED": "1",
        "HOME": str(workspace),
        "TMPDIR": str(workspace),
    }

    process = await asyncio.create_subprocess_exec(
        sys.executable,
        str(script),
        cwd=str(workspace),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=child_env,
    )
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        process.kill()
        await process.communicate()
        raise SandboxError(f"Execution exceeded {timeout}s")
    finally:
        script.unlink(missing_ok=True)

    return _result_payload(process.returncode, stdout, stderr)


async def run_python_in_docker(session_id: str, code: str, timeout: int | None = None) -> str:
    workspace = session_dir(session_id)
    script = workspace / "_agent_code.py"
    script.write_text(_instrument_code(code), encoding="utf-8")
    timeout = timeout or settings.execution_timeout_seconds

    cmd = [
        "docker", "run", "--rm",
        "--network", "none",
        "--read-only",
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "--pids-limit", "64",
        "--memory", "768m",
        "--cpus", "1.0",
        "--tmpfs", "/tmp:rw,noexec,nosuid,size=128m",
        "-e", "PYTHONUNBUFFERED=1",
        "-v", f"{workspace}:/workspace:rw",
        "-w", "/workspace",
        settings.sandbox_image,
        "python", "/workspace/_agent_code.py",
    ]

    try:
        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env={"PATH": os.environ.get("PATH", "")},
        )
    except FileNotFoundError as exc:
        raise SandboxError("Docker is not installed or not on PATH") from exc

    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        process.kill()
        await process.communicate()
        raise SandboxError(f"Execution exceeded {timeout}s")
    finally:
        script.unlink(missing_ok=True)

    return _result_payload(process.returncode, stdout, stderr)


async def execute_python_code(session_id: str, code: str) -> str:
    try:
        if settings.execution_backend == "local":
            return await run_python_local(session_id, code)
        if settings.execution_backend == "docker":
            return await run_python_in_docker(session_id, code)
        raise SandboxError(f"Unsupported execution backend: {settings.execution_backend}")
    except Exception as exc:
        return _error_payload(str(exc))
