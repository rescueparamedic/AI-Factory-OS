"""Content rules for running files that an AI worker wrote into the execution sandbox.

Writing a new file there needs no approval, so nothing in the sandbox may run
unless every Python file in it is limited to literal values. Checking only the
requested file is not enough: pytest also loads conftest.py and __init__.py, and
Python imports a sandbox file named like a standard library module, such as
linecache.py, when it reports a warning or an error.
"""
from __future__ import annotations

import ast
from pathlib import Path
import re
import warnings


SAFE_EXECUTION_DIR = "controlled_execution"
# Python could decode such a file differently from the text that was checked. The
# whole file is searched because Python also counts a lone "\r" as a line end.
_ENCODING_DECLARATION = re.compile(rb"coding[:=]")


def sandbox_directories(root: Path) -> list[Path]:
    """Return the sandbox folder, or each spelling of it where case matters."""

    return [
        entry for entry in root.iterdir()
        if entry.name.lower() == SAFE_EXECUTION_DIR and entry.is_dir()
    ]


def in_sandbox(target: Path, root: Path) -> bool:
    """Classify a resolved target below a resolved root."""

    parts = target.relative_to(root).parts
    return bool(parts) and parts[0].lower() == SAFE_EXECUTION_DIR


def is_runnable_script(target: Path, root: Path) -> bool:
    """Accept only print calls with literal arguments."""

    return _matches(target, _is_literal_print) and _sandbox_is_literal(root)


def is_runnable_test(target: Path, root: Path) -> bool:
    """Accept only test functions that compare literal values."""

    return (
        target.suffix.lower() == ".py"
        and _matches(target, _is_literal_test)
        and _sandbox_is_literal(root)
    )


def _sandbox_is_literal(root: Path) -> bool:
    return all(
        _matches(path, _is_literal_statement, allow_empty=True)
        for directory in sandbox_directories(root)
        for path in directory.rglob("*")
        if path.suffix.lower() == ".py"
    )


def _matches(path: Path, accepts, allow_empty: bool = False) -> bool:
    try:
        source = path.read_bytes()
        if _ENCODING_DECLARATION.search(source):
            return False
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            body = ast.parse(source.decode("utf-8")).body
    except (OSError, SyntaxError, ValueError, RecursionError, MemoryError):
        return False
    return (allow_empty or bool(body)) and all(accepts(statement) for statement in body)


def _is_literal_statement(statement: ast.stmt) -> bool:
    return _is_literal_print(statement) or _is_literal_test(statement)


def _is_literal_print(statement: ast.stmt) -> bool:
    if not isinstance(statement, ast.Expr) or not isinstance(statement.value, ast.Call):
        return False
    call = statement.value
    return (
        isinstance(call.func, ast.Name) and call.func.id == "print"
        and not call.keywords and all(_is_literal(item) for item in call.args)
    )


def _is_literal_test(statement: ast.stmt) -> bool:
    if not isinstance(statement, ast.FunctionDef) or not statement.name.startswith("test_"):
        return False
    arguments = statement.args
    return not (
        statement.decorator_list or statement.returns
        or getattr(statement, "type_params", None)
        or arguments.posonlyargs or arguments.args or arguments.kwonlyargs
        or arguments.vararg or arguments.kwarg
    ) and all(
        isinstance(item, ast.Assert) and item.msg is None and _is_literal_check(item.test)
        for item in statement.body
    )


def _is_literal_check(node: ast.expr) -> bool:
    if isinstance(node, ast.Compare):
        return _is_literal(node.left) and all(_is_literal(item) for item in node.comparators)
    return _is_literal(node)


def _is_literal(node: ast.expr) -> bool:
    return isinstance(node, ast.Constant) and isinstance(
        node.value, (str, int, float, bool, type(None))
    )
