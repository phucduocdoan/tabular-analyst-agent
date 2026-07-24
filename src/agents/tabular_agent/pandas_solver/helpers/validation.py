from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import PurePosixPath


@dataclass(frozen=True)
class ValidationResult:
    ok: bool
    error: str | None = None


_ALLOWED_IMPORTS = {"pandas", "numpy"}
_DANGEROUS_CALLS = {
    "__import__",
    "compile",
    "eval",
    "exec",
    "globals",
    "input",
    "locals",
    "open",
}
_DANGEROUS_ATTRS = {
    # Primary defense is the pandas/numpy-only import allowlist + literal-path
    # check for read_csv/read_excel/ExcelFile. Only unambiguous OS calls here.
    "popen",
    "remove",
    "rmdir",
    "run",
    "system",
    "unlink",
}
_READ_FUNCS = {"read_csv", "read_excel", "ExcelFile"}


def _normalize_allowed_path(path: str) -> str | None:
    p = PurePosixPath(str(path).replace("\\", "/"))
    if p.is_absolute() or ".." in p.parts:
        return None
    return p.as_posix()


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


def _call_name(node: ast.Call) -> tuple[str | None, str | None]:
    func = node.func
    if isinstance(func, ast.Name):
        return None, func.id
    if isinstance(func, ast.Attribute):
        owner = None
        if isinstance(func.value, ast.Name):
            owner = func.value.id
        return owner, func.attr
    return None, None


def _literal_path(node: ast.AST, constants: dict[str, str]) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return constants.get(node.id)
    return None


def validate_generated_code(code: str, allowed_paths: list[str]) -> ValidationResult:
    allowed = {
        normalized
        for path in allowed_paths
        if (normalized := _normalize_allowed_path(path)) is not None
    }
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return ValidationResult(False, f"static_validation_failed: syntax_error: {exc}")

    pandas_aliases = {"pd", "pandas"}
    has_result_assignment = False
    constants = _string_constants(tree)

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".", 1)[0]
                if root not in _ALLOWED_IMPORTS:
                    return ValidationResult(False, f"static_validation_failed: disallowed_import: {alias.name}")
                if root == "pandas":
                    pandas_aliases.add(alias.asname or alias.name)

        elif isinstance(node, ast.ImportFrom):
            root = (node.module or "").split(".", 1)[0]
            if root not in _ALLOWED_IMPORTS:
                return ValidationResult(False, f"static_validation_failed: disallowed_import: {node.module}")

        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            targets = []
            if isinstance(node, ast.Assign):
                targets = list(node.targets)
            else:
                targets = [node.target]
            if any(isinstance(target, ast.Name) and target.id == "result" for target in targets):
                has_result_assignment = True

        elif isinstance(node, ast.Call):
            owner, name = _call_name(node)
            if name in _DANGEROUS_CALLS:
                return ValidationResult(False, f"static_validation_failed: disallowed_call: {name}")
            if name in _DANGEROUS_ATTRS:
                return ValidationResult(False, f"static_validation_failed: disallowed_call: {name}")
            if name in _READ_FUNCS and owner in pandas_aliases:
                if not node.args:
                    return ValidationResult(False, "static_validation_failed: missing_read_path")
                path = _literal_path(node.args[0], constants)
                if path is None:
                    return ValidationResult(False, "static_validation_failed: read_path_must_be_literal")
                normalized = _normalize_allowed_path(path)
                if normalized is None or normalized not in allowed:
                    return ValidationResult(False, f"static_validation_failed: path_not_allowed: {path}")

    if not has_result_assignment:
        return ValidationResult(False, "static_validation_failed: missing_result_assignment")
    return ValidationResult(True)
