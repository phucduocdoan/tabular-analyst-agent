from __future__ import annotations

import ast
import json

from agents.tabular_agent.tools.profile import has_current_profile_cache

_READ_FUNCS = {"read_csv", "read_excel", "ExcelFile"}


def profile_required_error(message: str) -> str:
    return json.dumps({
        "exit_code": 1,
        "stdout": "",
        "stderr": message,
        "has_result": False,
        "result": None,
        "result_type": None,
    }, ensure_ascii=False)


def validate_profiled_table_reads(
    code: str,
    *,
    session_id: str,
    profile_cache: dict[str, str],
    schema_mode: str,
) -> str | None:
    read_paths, path_error = _read_paths(code)
    if path_error:
        return path_error

    missing_profiles = [
        path
        for path in read_paths
        if not has_current_profile_cache(
            session_id,
            path,
            profile_cache,
            schema_mode=schema_mode,
        )
    ]
    if not missing_profiles:
        return None

    filenames = ", ".join(repr(path) for path in missing_profiles)
    return (
        "PROFILE_REQUIRED: call profile_file for these files before execute_python: "
        f"{filenames}. Then rewrite the code using the profile summary."
    )


def _string_constants(tree: ast.AST) -> dict[str, str]:
    constants: dict[str, str] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        if not isinstance(node.value, ast.Constant) or not isinstance(node.value.value, str):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name):
                constants[target.id] = node.value.value
    return constants


def _read_paths(code: str) -> tuple[list[str], str | None]:
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return [], None

    constants = _string_constants(tree)
    paths: list[str] = []
    unresolved = False
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else None
        if name not in _READ_FUNCS:
            continue
        if not node.args:
            unresolved = True
            continue
        arg = node.args[0]
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            paths.append(arg.value)
        elif isinstance(arg, ast.Name) and arg.id in constants:
            paths.append(constants[arg.id])
        else:
            unresolved = True

    if unresolved:
        return paths, (
            "PROFILE_REQUIRED: table read paths must be literal strings or string constants; "
            "call profile_file(filename) before execute_python."
        )
    return paths, None
