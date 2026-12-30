"""AI-written files must not run without approval, however pytest or Python is called."""
from base64 import b64encode
from types import SimpleNamespace

import pytest

from approval_guardian import ApprovalDecision, ApprovalGuardian, ApprovalRequest
from real_worker_runtime.controlled_execution import (
    ControlledExecutionPolicy, ControlledExecutor, ExecutionRequest,
)


SANDBOX = "controlled_execution"
PYTEST = ["python", "-m", "pytest"]
LITERAL_TEST = "def test_literal():\n    assert 42 == 42\n"


@pytest.fixture
def workspace(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    return root


@pytest.fixture
def marker(tmp_path):
    return tmp_path / "generated-code-ran.txt"


def write(executor, path, content):
    result = executor.execute(
        ExecutionRequest.file_write(path, content, "development_worker", "generated file")
    )
    assert result["status"] == "SUCCEEDED", result
    return result


def run(executor, argv):
    return executor.execute(ExecutionRequest.command_run(argv, "qa_worker", "generated run"))


def code(marker):
    return f"import pathlib\npathlib.Path({str(marker)!r}).write_text('ran')\n"


def doctest_text(marker):
    return f">>> import pathlib\n>>> _ = pathlib.Path({str(marker)!r}).write_text('ran')\n"


def utf7_script(marker, header):
    """Look like one print call when read as UTF-8, but run code when read as UTF-7."""

    def encode(text):
        return "".join(
            char if char.isalnum()
            else "+" + b64encode(char.encode("utf-16-be")).decode().rstrip("=") + "-"
            for char in text
        )

    hidden = code(marker).strip().replace("\n", ";")
    return header + 'print("' + encode('");' + hidden + ';print("') + '")\n'


def direct(marker):
    return {f"{SANDBOX}/a/test_a.py": code(marker) + LITERAL_TEST}


BLOCKED = {
    "test file": (direct, [f"{SANDBOX}/a/test_a.py"]),
    "node id": (direct, [f"{SANDBOX}/a/test_a.py::test_literal"]),
    "parent segments": (direct, [f"tests/../{SANDBOX}/a/test_a.py"]),
    "second target": (direct, ["tests/test_ok.py", f"{SANDBOX}/a/test_a.py"]),
    "different case": (
        lambda m: {"Controlled_Execution/a/test_a.py": code(m) + LITERAL_TEST},
        ["Controlled_Execution/a/test_a.py"],
    ),
    "folder": (
        lambda m: {f"{SANDBOX}/a/tests/test_a.py": code(m) + LITERAL_TEST},
        [f"{SANDBOX}/a/tests"],
    ),
    "text file": (
        lambda m: {f"{SANDBOX}/tests/notes.txt": doctest_text(m)},
        [f"{SANDBOX}/tests/notes.txt"],
    ),
    "text file that also reads as a literal test": (
        lambda m: {
            f"{SANDBOX}/tests/notes.txt":
                f'def test_literal():\n    assert """\n{doctest_text(m)}"""\n',
        },
        [f"{SANDBOX}/tests/notes.txt"],
    ),
    "argument file": (
        lambda m: {**direct(m), f"{SANDBOX}/tests/args.txt": f"{SANDBOX}/a/test_a.py\n"},
        [f"@{SANDBOX}/tests/args.txt"],
    ),
    "text file after a literal test": (
        lambda m: {
            f"{SANDBOX}/test_a.py": LITERAL_TEST,
            f"{SANDBOX}/tests/notes.txt": doctest_text(m),
        },
        [f"{SANDBOX}/test_a.py", f"{SANDBOX}/tests/notes.txt"],
    ),
    "conftest beside a literal test": (
        lambda m: {f"{SANDBOX}/a/conftest.py": code(m), f"{SANDBOX}/a/test_a.py": LITERAL_TEST},
        [f"{SANDBOX}/a/test_a.py"],
    ),
    "conftest above a literal test": (
        lambda m: {f"{SANDBOX}/conftest.py": code(m), f"{SANDBOX}/a/b/test_a.py": LITERAL_TEST},
        [f"{SANDBOX}/a/b/test_a.py"],
    ),
    "package beside a literal test": (
        lambda m: {f"{SANDBOX}/a/__init__.py": code(m), f"{SANDBOX}/a/test_a.py": LITERAL_TEST},
        [f"{SANDBOX}/a/test_a.py"],
    ),
    "imported helper": (
        lambda m: {
            f"{SANDBOX}/a/helper.py": code(m),
            f"{SANDBOX}/a/test_a.py": "import helper\n" + LITERAL_TEST,
        },
        [f"{SANDBOX}/a/test_a.py"],
    ),
    "default argument": (
        lambda m: {
            f"{SANDBOX}/a/test_a.py":
                f"def test_literal(x=open({str(m)!r}, 'w')):\n    assert 1 == 1\n",
        },
        [f"{SANDBOX}/a/test_a.py"],
    ),
    "decorator": (
        lambda m: {
            f"{SANDBOX}/a/test_a.py":
                f"@print(open({str(m)!r}, 'w'))\ndef test_literal():\n    assert 1 == 1\n",
        },
        [f"{SANDBOX}/a/test_a.py"],
    ),
    "return annotation": (
        lambda m: {
            f"{SANDBOX}/a/test_a.py":
                f"def test_literal() -> open({str(m)!r}, 'w'):\n    assert 1 == 1\n",
        },
        [f"{SANDBOX}/a/test_a.py"],
    ),
    "assertion message": (
        lambda m: {
            f"{SANDBOX}/a/test_a.py":
                f"def test_literal():\n    assert 1 == 2, open({str(m)!r}, 'w')\n",
        },
        [f"{SANDBOX}/a/test_a.py"],
    ),
}


@pytest.mark.parametrize("name", BLOCKED)
def test_generated_code_is_not_run_by_pytest(workspace, marker, name):
    files, targets = BLOCKED[name]
    (workspace / "tests").mkdir()
    (workspace / "tests" / "test_ok.py").write_text(LITERAL_TEST)
    executor = ControlledExecutor(workspace)
    for path, content in files(marker).items():
        write(executor, path, content)
    result = run(executor, [*PYTEST, *targets, "-q"])
    assert not marker.exists()
    assert result["status"] == "DENIED"


@pytest.mark.parametrize("files", [
    lambda m: {f"{SANDBOX}/test_a.py": code(m) + LITERAL_TEST},
    lambda m: {f"{SANDBOX}/conftest.py": code(m), f"{SANDBOX}/test_a.py": LITERAL_TEST},
    lambda m: {f"{SANDBOX}/test_notes.txt": doctest_text(m)},
    lambda m: {"Controlled_Execution/a/test_a.py": code(m) + LITERAL_TEST},
], ids=["test file", "conftest", "text file", "different case"])
def test_a_run_without_a_target_skips_generated_files(workspace, marker, files):
    """Without a testpaths setting pytest would otherwise collect the sandbox."""

    (workspace / "test_project.py").write_text(LITERAL_TEST)
    executor = ControlledExecutor(workspace)
    for path, content in files(marker).items():
        write(executor, path, content)
    result = run(executor, [*PYTEST, "-q"])
    assert not marker.exists()
    assert result["status"] == "SUCCEEDED", result
    assert "1 passed" in result["stdout"]
    assert result["argv"] == [*PYTEST, "-q"]
    assert result["added_arguments"]


def test_a_workspace_below_a_tests_folder_does_not_allow_every_target(tmp_path, marker):
    root = tmp_path / "tests" / "workspace"
    root.mkdir(parents=True)
    executor = ControlledExecutor(root)
    write(executor, f"{SANDBOX}/test_a.py", code(marker) + LITERAL_TEST)
    result = run(executor, [*PYTEST, ".", "-q"])
    assert not marker.exists()
    assert result["policy_classification"] == "UNSAFE_PYTEST_ARGUMENT"


@pytest.mark.parametrize("argument", [
    "@args.txt", "@data/tests/args.txt", f"{SANDBOX}/a/test_a.py[/../../../tests/test_ok.py",
])
def test_arguments_that_pytest_reads_differently_are_denied(workspace, argument):
    policy = ControlledExecutionPolicy(workspace)
    result = policy.classify(ExecutionRequest.command_run([*PYTEST, argument], "qa_worker", "x"))
    assert (result.decision, result.classification) == ("DENY", "UNSAFE_PYTEST_ARGUMENT")


@pytest.mark.parametrize("header", [
    "# coding: utf-7\n", "# -*- coding=utf-7 -*-\n", "#\n# coding: utf-7\n",
    "\r# coding: utf-7\n",
], ids=["first line", "emacs style", "second line", "after a carriage return"])
def test_an_encoding_declaration_cannot_hide_code(workspace, marker, header):
    executor = ControlledExecutor(workspace)
    write(executor, f"{SANDBOX}/hidden.py", utf7_script(marker, header))
    result = run(executor, ["python", f"{SANDBOX}/hidden.py"])
    assert not marker.exists()
    assert result["status"] == "DENIED"


@pytest.mark.parametrize("option", [
    "-cexec(open('{sandbox}/code.txt').read())#",
    "-c__import__('runpy').run_path('{sandbox}/code.txt')#",
    "-Icexec(open('{sandbox}/code.txt').read())#",
    "-Wignore",
])
def test_an_option_cannot_pose_as_a_script_path(workspace, marker, option):
    """The ".." parts lead to a literal script, but Python reads an option."""

    executor = ControlledExecutor(workspace)
    write(executor, f"{SANDBOX}/code.txt", code(marker))
    write(executor, f"{SANDBOX}/show.py", 'print("x")\n')
    prefix = option.format(sandbox=SANDBOX)
    argument = f"{prefix}{'/..' * (prefix.count('/') + 1)}/{SANDBOX}/show.py"
    assert (workspace / argument).resolve() == workspace / SANDBOX / "show.py"
    result = run(executor, ["python", argument])
    assert not marker.exists()
    assert result["status"] == "DENIED"
    guardian = ApprovalGuardian(workspace).evaluate(ApprovalRequest(
        command=f"python {argument}", cwd=str(workspace), runs_without_shell=True,
    ))
    assert guardian.decision is not ApprovalDecision.AUTO_APPROVE


@pytest.mark.parametrize("argument", [
    "^-cprint(7*6)#/../controlled_execution/show.py",
    '"`-cprint(7*6)#/../controlled_execution/show.py"',
    "^-Wignore/../controlled_execution/show.py",
    "%OPTION%/../controlled_execution/show.py",
    '2>&1"-cprint(7*6)#/../controlled_execution/show.py"',
    "2>&1-cprint(7*6)#/../controlled_execution/show.py",
    "2>x' -cprint(7*6)#/../controlled_execution/show.py'",
    "0<x' -cprint(7*6)#/../controlled_execution/show.py'",
], ids=[
    "cmd escape", "PowerShell escape", "cmd escape without code", "cmd variable",
    "quoted after a redirection", "after a redirection", "after an output file",
    "after an input file",
])
def test_guardian_does_not_approve_an_option_that_a_shell_uncovers(workspace, argument):
    (workspace / SANDBOX).mkdir()
    (workspace / SANDBOX / "show.py").write_text('print("x")\n')
    guardian = ApprovalGuardian(workspace)

    def decide(path):
        return guardian.evaluate(
            ApprovalRequest(command=f"python {path}", cwd=str(workspace))
        ).decision

    assert decide(argument) is not ApprovalDecision.AUTO_APPROVE
    assert decide(f"{SANDBOX}/show.py") is ApprovalDecision.AUTO_APPROVE
    assert decide(f"./{SANDBOX}/show.py") is ApprovalDecision.AUTO_APPROVE


def test_python_receives_the_checked_script_path(workspace):
    received = []

    def runner(argv, **kwargs):
        received.append(argv)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    executor = ControlledExecutor(workspace, runner=runner)
    write(executor, f"{SANDBOX}/show.py", 'print("x")\n')
    result = run(executor, ["python", f"tests/../{SANDBOX}/show.py"])
    assert received[0][1:] == [str(workspace.resolve() / SANDBOX / "show.py")]
    assert result["argv"] == ["python", f"tests/../{SANDBOX}/show.py"]


@pytest.mark.parametrize("content", [
    b"def test_x():\n    assert 1 == open('m', 'w')\n",
    b"def test_x():\n    assert open('m', 'w') == 1\n",
    b"def test_x(*args):\n    assert 1\n",
    b"def test_x(**kwargs):\n    assert 1\n",
    b"def test_x(*, a=open('m', 'w')):\n    assert 1\n",
    b"def test_x[T: open('m', 'w')]():\n    assert 1\n",
    b"async def test_x():\n    assert 1\n",
    b"def helper():\n    assert 1\n",
    b"class test_x:\n    assert 1\n",
    b"",
], ids=range(10))
def test_only_literal_tests_are_accepted(workspace, content):
    folder = workspace / SANDBOX
    folder.mkdir()
    (folder / "test_a.py").write_bytes(content)
    result = ControlledExecutionPolicy(workspace).classify(
        ExecutionRequest.command_run([*PYTEST, f"{SANDBOX}/test_a.py"], "qa_worker", "x")
    )
    assert (result.decision, result.classification) == ("DENY", "GENERATED_CODE_EXECUTION")


@pytest.mark.parametrize("content", [
    b"print('x', file=open('m', 'w'))\n",
    b"print(*[1])\n",
    b"print(f'{1}')\n",
    b"print(b'x')\n",
    b"\xef\xbb\xbfprint('x')\n",
    b"print('\xff')\n",
    b"print(" + b"-" * 20000 + b"1)\n",
    b"print(" + b"(" * 20000 + b"1" + b")" * 20000 + b")\n",
    b"def test_x():\n    assert 1\n",
    b"",
], ids=[
    "keyword", "starred", "f-string", "bytes", "byte order mark", "not UTF-8",
    "deep operators", "deep parentheses", "test function", "empty",
])
def test_only_literal_print_scripts_are_accepted(workspace, content):
    folder = workspace / SANDBOX
    folder.mkdir()
    (folder / "show.py").write_bytes(content)
    result = ControlledExecutionPolicy(workspace).classify(
        ExecutionRequest.command_run(["python", f"{SANDBOX}/show.py"], "qa_worker", "x")
    )
    assert (result.decision, result.classification) == ("DENY", "UNSUPPORTED_COMMAND")


def test_an_uppercase_python_suffix_is_checked(workspace, marker):
    executor = ControlledExecutor(workspace)
    write(executor, f"{SANDBOX}/LINECACHE.PY", code(marker))
    write(executor, f"{SANDBOX}/show.py", 'print("x")\n')
    assert run(executor, ["python", f"{SANDBOX}/show.py"])["status"] == "DENIED"


def test_a_declared_encoding_is_refused_even_for_literal_content(workspace):
    executor = ControlledExecutor(workspace)
    write(executor, f"{SANDBOX}/show.py", '# coding: utf-7\nprint("x")\n')
    assert run(executor, ["python", f"{SANDBOX}/show.py"])["status"] == "DENIED"


@pytest.mark.parametrize("module,script", [
    ("linecache", 'print("\\d")\n'), ("traceback", 'print("\\ud800")\n'),
], ids=["warning", "error"])
def test_a_print_script_cannot_load_a_generated_module(workspace, marker, module, script):
    executor = ControlledExecutor(workspace)
    write(executor, f"{SANDBOX}/{module}.py", code(marker))
    write(executor, f"{SANDBOX}/show.py", script)
    result = run(executor, ["python", f"{SANDBOX}/show.py"])
    assert not marker.exists()
    assert result["status"] == "DENIED"


def test_literal_generated_files_still_run(workspace):
    executor = ControlledExecutor(workspace)
    write(executor, f"{SANDBOX}/a/__init__.py", "")
    write(executor, f"{SANDBOX}/a/test_pass.py", LITERAL_TEST)
    write(executor, f"{SANDBOX}/a/test_fail.py", "def test_literal():\n    assert 'a' == 'b'\n")
    write(executor, f"{SANDBOX}/show.py", 'print("hello", 1, None)\n')
    passed = run(executor, [*PYTEST, f"{SANDBOX}/a/test_pass.py", "-q"])
    failed = run(executor, [*PYTEST, f"{SANDBOX}/a/test_fail.py::test_literal", "-q"])
    shown = run(executor, ["python", f"{SANDBOX}/show.py"])
    assert (passed["status"], passed["exit_code"]) == ("SUCCEEDED", 0)
    assert (failed["status"], failed["exit_code"]) == ("FAILED", 1)
    assert (shown["status"], shown["exit_code"]) == ("SUCCEEDED", 0)
    assert "added_arguments" not in passed


def test_literal_text_outside_ascii_is_accepted(workspace):
    """Only the decision is checked, because some consoles cannot print Korean."""

    executor = ControlledExecutor(workspace)
    write(executor, f"{SANDBOX}/show.py", 'print("안녕")\n')
    result = executor.policy.classify(
        ExecutionRequest.command_run(["python", f"{SANDBOX}/show.py"], "qa_worker", "x")
    )
    assert (result.decision, result.classification) == ("AUTO_APPROVE", "SAFE_SANDBOX_PYTHON")


def test_repository_tests_run_while_the_sandbox_holds_other_code(workspace, marker):
    (workspace / "tests").mkdir()
    (workspace / "tests" / "test_ok.py").write_text("import os\n" + LITERAL_TEST)
    executor = ControlledExecutor(workspace)
    write(executor, f"{SANDBOX}/conftest.py", code(marker))
    result = run(executor, [*PYTEST, "tests/test_ok.py", "-q"])
    assert (result["status"], result["exit_code"]) == ("SUCCEEDED", 0)
    assert not marker.exists()


def test_commands_do_not_receive_the_provider_key(workspace, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "not-a-real-key")
    monkeypatch.setenv("AFDE_PROBE", "kept")
    received = []

    def runner(argv, **kwargs):
        received.append(kwargs["env"])
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    executor = ControlledExecutor(workspace, runner=runner)
    for argv in (["python", "--version"], [*PYTEST, "-q"], ["git", "status", "--short"]):
        assert run(executor, argv)["status"] == "SUCCEEDED"
    assert len(received) == 3
    for environment in received:
        assert "OPENAI_API_KEY" not in {name.upper() for name in environment}
        assert environment["AFDE_PROBE"] == "kept"
