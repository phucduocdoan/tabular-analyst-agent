from __future__ import annotations

import asyncio
import json
import os
import re
import sys
from pathlib import Path

from config import settings

_SAFE_SESSION = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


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



def _result_payload(returncode: int, stdout: bytes, stderr: bytes) -> str:
    max_chars = settings.max_output_chars
    payload = {
        "exit_code": returncode,
        "stdout": stdout.decode("utf-8", errors="replace")[-max_chars:],
        "stderr": stderr.decode("utf-8", errors="replace")[-max_chars // 2 :],
        "execution_backend": settings.execution_backend,
    }
    return json.dumps(payload, ensure_ascii=False)


async def run_python_local(session_id: str, code: str, timeout: int | None = None) -> str:
    """Run generated Python with the current interpreter.

    This is convenient for local prototyping, but it is NOT a security sandbox.
    The process runs with the same OS permissions as the FastAPI application.
    """
    workspace = session_dir(session_id)
    script = workspace / "_agent_code.py"
    script.write_text(code, encoding="utf-8")
    timeout = timeout or settings.execution_timeout_seconds

    # Do not forward app secrets such as GOOGLE_API_KEY to generated code.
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
    """Run generated Python inside an isolated Docker container."""
    workspace = session_dir(session_id)
    script = workspace / "_agent_code.py"
    script.write_text(code, encoding="utf-8")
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
    if settings.execution_backend == "local":
        return await run_python_local(session_id, code)
    if settings.execution_backend == "docker":
        return await run_python_in_docker(session_id, code)
    raise SandboxError(f"Unsupported execution backend: {settings.execution_backend}")
