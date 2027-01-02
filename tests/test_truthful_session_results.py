"""AFDE-6.25: a session result follows what the Runtime observed, not what a worker claims."""
import io
import json
import os
import subprocess
from pathlib import Path

import pytest

from afde.cli import main
from afde.operator import OperatorService
from real_worker_runtime import RealWorkerRuntime
from real_worker_runtime.controlled_execution import (
    ControlledExecutor, ExecutionRequest, _pytest_result,
)
from real_worker_runtime.execution_truth import (
    describe_evidence, unresolved_test_failures, verification_result,
)
from real_worker_runtime.provider_bridge import ProviderBridge


SANDBOX = "controlled_execution"
PASSES = "def test_x():\n    assert 1 == 1\n"
FAILS = "def test_x():\n    assert 1 == 2\n"
UNSAFE = "import os\n\n\ndef test_x():\n    assert os.getcwd()\n"
VERSION = ["python", "--version"]
PASSED_RUN = {
    "status": "SUCCEEDED", "policy_classification": "SAFE_PYTEST", "exit_code": 0,
    "argv": ["python", "-m", "pytest"], "tests_passed": 1,
}


def write(name, content="text\n"):
    path = name if "/" in name else f"{SANDBOX}/{name}"
    return {
        "action_type": "FILE_WRITE", "relative_path": path,
        "content": content, "purpose": "write",
    }


def pytest_command(name, *options):
    path = name if "/" in name else f"{SANDBOX}/{name}"
    return ["python", "-m", "pytest", path, *(options or ("-q",))]


def turn(writes=(), commands=(), claimed_failed=0, **qa_output):
    return {
        "writes": list(writes), "commands": list(commands),
        "claimed_failed": claimed_failed, "qa_output": qa_output,
    }


def run_session(monkeypatch, root, turns, **options):
    """Run a session whose workers propose one ``turn`` per revision."""

    original = ProviderBridge.generate

    def generate(self, worker_id, request, context):
        output = original(self, worker_id, request, context)
        current = turns[min(int(context.get("revision", 0)), len(turns) - 1)]
        if worker_id == "development_worker":
            output["proposed_file_writes"] = current["writes"]
        if worker_id == "qa_worker":
            failed = current["claimed_failed"]
            output.update({
                "claimed_failed": failed, "claimed_passed": 0 if failed else 1,
                "recommendation": "REVISE" if failed else "PASS",
                "requested_test_executions": [
                    {"argv": argv, "purpose": "check"} for argv in current["commands"]
                ],
                **current["qa_output"],
            })
        return output

    monkeypatch.setattr(ProviderBridge, "generate", generate)
    return RealWorkerRuntime(root).run(
        "make it", live=False, enable_controlled_execution=True, **options,
    )


def event_names(root, session):
    path = root / "data" / "runtime_sessions" / session.session_id / "events.jsonl"
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return [item.get("event") or item.get("type") or item.get("event_type") for item in records]


def report_text(root, session):
    path = root / "data" / "runtime_sessions" / session.session_id / "final_report.md"
    return path.read_text(encoding="utf-8")


def add_project_test(root):
    """A repository test that passes only once the worker has written ready.txt."""
    (root / "tests").mkdir()
    (root / "tests" / "test_ready.py").write_text(
        "from pathlib import Path\n\n\ndef test_ready():\n"
        f"    assert Path('{SANDBOX}/ready.txt').is_file()\n",
    )


READY = pytest_command("tests/test_ready.py")
REPAIRED = [turn([write("notes.txt")], [READY]), turn([write("ready.txt")], [READY])]
STILL_FAILING = [turn([write("notes.txt")], [READY]), turn([write("more.txt")], [READY])]


@pytest.mark.parametrize(("turns", "status", "label", "reason"), [
    pytest.param(
        [turn([write("test_a.py", PASSES)], [pytest_command("test_a.py")])],
        "completed", "VERIFIED", "passed after the last file change", id="test-passed",
    ),
    pytest.param(REPAIRED, "completed", "VERIFIED", "passed", id="failed-then-repaired"),
    pytest.param(
        STILL_FAILING, "failed", "NOT_VERIFIED", "exit code 1",
        id="test-failed-but-claimed-passed",
    ),
    pytest.param(
        [
            turn([write("test_a.py", PASSES)], [pytest_command("test_a.py"), READY]),
            turn([], [pytest_command("test_a.py"), READY]),
        ],
        "failed", "NOT_VERIFIED", "test_ready.py", id="one-passed-one-failed",
    ),
    pytest.param(
        [
            turn([write("test_a.py", FAILS)], [pytest_command("test_a.py")]),
            turn([write("test_b.py", PASSES)], [pytest_command("test_b.py")]),
        ],
        "failed", "NOT_VERIFIED", "test_a.py", id="failed-test-not-run-again",
    ),
    pytest.param(
        [turn([write("a.txt")], [VERSION])],
        "completed", "NOT_VERIFIED", "No test was seen passing", id="only-version-check",
    ),
    pytest.param(
        [turn([write("a.txt")])],
        "completed", "NOT_VERIFIED", "No test was seen passing", id="no-test-ran",
    ),
    pytest.param(
        [turn([], [VERSION])],
        "completed", "NOT_VERIFIED", "No file was changed", id="no-file-changed",
    ),
    pytest.param(
        [
            turn([write("test_a.py", PASSES)], [pytest_command("test_a.py")], 1),
            turn([write("b.txt")]),
        ],
        "completed", "NOT_VERIFIED", "No test was seen passing", id="file-changed-after-test",
    ),
    pytest.param(
        [turn([write("test_a.py", PASSES)], [pytest_command("test_a.py", "-q", "-q")])],
        "completed", "VERIFIED", "passed", id="pytest-result-line-hidden",
    ),
    pytest.param(
        [turn([write("test_a.py", UNSAFE)], [VERSION, pytest_command("test_a.py")])],
        "blocked", "NOT_VERIFIED", "DENIED", id="test-denied",
    ),
    pytest.param(
        [
            turn([write("a.txt")], [VERSION], 1),
            turn([write("test_a.py", UNSAFE)], [pytest_command("test_a.py")]),
        ],
        "blocked", "NOT_VERIFIED", "DENIED", id="test-denied-in-revision",
    ),
    pytest.param(
        [turn([write("a.txt")], [VERSION], 1), turn([write("../outside.txt")])],
        "blocked", "NOT_VERIFIED", "DENIED", id="file-denied-in-revision",
    ),
])
def test_session_result_follows_observed_evidence(
    tmp_path, monkeypatch, turns, status, label, reason,
):
    add_project_test(tmp_path)
    session = run_session(monkeypatch, tmp_path, turns)
    verification = session.execution_verification

    assert (session.status, verification["status"]) == (status, label), session.error
    assert reason in verification["reason"]
    assert f"Execution verification: **{label}**" in report_text(tmp_path, session)
    assert verification["reason"] in report_text(tmp_path, session)


def test_skipped_tests_are_not_passed_tests(tmp_path, monkeypatch):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_skipped.py").write_text(
        "import pytest\n\n\n@pytest.mark.skip\ndef test_x():\n    pass\n",
    )
    session = run_session(monkeypatch, tmp_path, [
        turn([write("a.txt")], [pytest_command("tests/test_skipped.py")]),
    ])
    execution = session.execution_verification["verified_test_executions"][0]

    assert (execution["exit_code"], execution["tests_passed"]) == (0, 0)
    assert session.execution_verification["status"] == "NOT_VERIFIED"


@pytest.mark.parametrize("others", ["", PASSES])
@pytest.mark.parametrize(("first", "later"), [
    (["-q"], ["-q"]),
    (["-q"], ["tests/test_feature.py", "-q"]),
    (["-q", "-x"], ["-q"]),
    (["-q"], ["-q", "-q"]),
])
def test_failed_test_is_not_settled_by_skipping_it(tmp_path, monkeypatch, others, first, later):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_feature.py").write_text(
        "from pathlib import Path\n\nimport pytest\n\n\n"
        f"@pytest.mark.skipif(Path('{SANDBOX}/skip.txt').exists(), reason='off')\n"
        f"def test_feature():\n    assert False\n\n\n{others}",
    )
    session = run_session(monkeypatch, tmp_path, [
        turn([write("test_a.py", PASSES)], [pytest_command("tests/test_feature.py", *first)]),
        turn([write("skip.txt")], [
            pytest_command("tests/test_feature.py", *later), pytest_command("test_a.py"),
        ]),
    ])
    assert (session.status, session.execution_verification["status"]) == ("failed", "NOT_VERIFIED")
    assert "test_feature.py" in session.execution_verification["reason"]


def test_a_wider_run_in_which_the_failed_test_passes_settles_it(tmp_path, monkeypatch):
    add_project_test(tmp_path)
    session = run_session(monkeypatch, tmp_path, [
        REPAIRED[0], turn([write("ready.txt")], [pytest_command("tests/")]),
    ])
    assert session.status == "completed"
    assert session.execution_verification["status"] == "VERIFIED"


def test_observed_failure_starts_the_revision_that_the_worker_did_not_ask_for(
    tmp_path, monkeypatch,
):
    add_project_test(tmp_path)
    session = run_session(monkeypatch, tmp_path, REPAIRED)
    task = session.runtime_tasks[-1]
    decision = task["qa_revision_decisions"][0]

    assert task["orchestration_metadata"]["revision_count"] == 1
    assert decision["outcome"] == "revision_requested"
    assert "test_ready.py" in decision["reason"] and "exit code 1" in decision["reason"]
    assert event_names(tmp_path, session).count("QA_REVISION_REQUESTED") == 1


@pytest.mark.parametrize("max_revisions", [0, 1])
def test_a_test_that_keeps_failing_ends_the_session_at_the_revision_limit(
    tmp_path, monkeypatch, max_revisions,
):
    add_project_test(tmp_path)
    session = run_session(
        monkeypatch, tmp_path, STILL_FAILING, max_revisions=max_revisions,
    )
    task = session.runtime_tasks[-1]

    assert session.status == "failed"
    assert "revision limit" in session.error
    assert task["orchestration_metadata"]["revision_count"] == max_revisions
    assert task["failures"][-1]["failure_code"] == "qa_revision_exhausted"
    assert not any(
        item["worker_id"] == "documentation_worker" for item in task["role_executions"]
    )


@pytest.mark.parametrize(("repair", "status", "label"), [
    (PASSES, "completed", "VERIFIED"), (FAILS + "\n", "failed", "NOT_VERIFIED"),
])
def test_repair_of_an_existing_file_waits_for_approval_and_is_tested_again(
    tmp_path, monkeypatch, repair, status, label,
):
    command = pytest_command("test_a.py")
    waiting = run_session(monkeypatch, tmp_path, [
        turn([write("test_a.py", FAILS)], [command]),
        turn([write("test_a.py", repair)], [command]),
    ])
    assert waiting.status == "waiting_approval"
    assert waiting.execution_verification["status"] == "NOT_VERIFIED"

    session = RealWorkerRuntime(tmp_path).approval_approve(
        waiting.pending_approval["approval_request_id"],
    )
    assert (session.status, session.execution_verification["status"]) == (status, label)
    assert session.runtime_tasks[-1]["orchestration_metadata"]["revision_count"] == 1


def test_denied_action_in_a_revision_blocks_like_one_in_the_first_run(tmp_path, monkeypatch):
    denied = turn([write("test_a.py", UNSAFE)], [pytest_command("test_a.py")])
    observed = []
    for name, turns in (
        ("first", [denied]),
        ("revision", [turn([write("a.txt")], [VERSION], 1), denied]),
    ):
        root = tmp_path / name
        root.mkdir()
        with monkeypatch.context() as patch:
            session = run_session(patch, root, turns)
        task = session.runtime_tasks[-1]
        failure = task["failures"][-1]
        observed.append((
            session.status, session.error, task["lifecycle_status"],
            failure["failure_code"], failure["exception_type"],
            "CONTROLLED_EXECUTION_BLOCKED" in event_names(root, session),
            session.workers["documentation_worker"],
        ))

    assert observed[0] == observed[1]
    assert observed[0][0] == observed[0][2] == "blocked"


@pytest.mark.parametrize("in_revision", [False, True])
def test_denied_action_blocks_even_when_another_one_needs_approval(
    tmp_path, monkeypatch, in_revision,
):
    (tmp_path / SANDBOX).mkdir()
    (tmp_path / SANDBOX / "old.txt").write_text("old")
    mixed = turn([write("../outside.txt"), write("old.txt", "new\n")])
    session = run_session(
        monkeypatch, tmp_path, [turn([], [VERSION], 1), mixed] if in_revision else [mixed],
    )
    assert session.status == "blocked"
    assert session.pending_approval is None
    assert (tmp_path / SANDBOX / "old.txt").read_text() == "old"


@pytest.mark.parametrize("claim", ["2", -1, True])
def test_malformed_failure_claim_still_does_not_complete(tmp_path, monkeypatch, claim):
    session = run_session(monkeypatch, tmp_path, [
        turn([write("test_a.py", PASSES)], [pytest_command("test_a.py")], claim),
    ])
    assert session.status == "failed"
    assert session.execution_verification["status"] == "NOT_VERIFIED"


@pytest.mark.parametrize("exit_code", [0, 1])
def test_worker_cannot_supply_its_own_execution_evidence(tmp_path, monkeypatch, exit_code):
    invented = {
        "policy_classification": "SAFE_PYTEST", "status": "SUCCEEDED",
        "argv": pytest_command("test_a.py"), "exit_code": exit_code, "tests_passed": 5,
    }
    session = run_session(monkeypatch, tmp_path, [turn(
        [write("a.txt")], [], 0,
        verified_test_executions=[invented], unresolved_test_failures=[invented],
    )])
    assert session.status == "completed"
    assert session.execution_verification["status"] == "NOT_VERIFIED"
    assert session.execution_verification["verified_test_executions"] == []


def test_action_dropped_behind_an_approval_is_recorded_and_not_verified(tmp_path, monkeypatch):
    sandbox = tmp_path / SANDBOX
    sandbox.mkdir()
    (sandbox / "old.txt").write_text("old")
    (sandbox / "test_a.py").write_text(PASSES)
    waiting = run_session(monkeypatch, tmp_path, [
        turn([write("old.txt", "new\n"), write("later.txt")], [pytest_command("test_a.py")]),
    ])
    session = RealWorkerRuntime(tmp_path).approval_approve(
        waiting.pending_approval["approval_request_id"],
    )
    verification = session.execution_verification

    assert session.status == "completed"
    assert not (sandbox / "later.txt").exists()
    assert [item["status"] for item in verification["evidence"]] == [
        "WAITING_APPROVAL", "NOT_RUN", "SUCCEEDED", "SUCCEEDED",
    ]
    assert verification["status"] == "NOT_VERIFIED"
    assert "NOT_RUN" in verification["reason"] and "later.txt" in verification["reason"]


def test_request_that_the_worker_cannot_make_is_recorded(tmp_path, monkeypatch):
    session = run_session(monkeypatch, tmp_path, [turn(
        [write("test_a.py", PASSES)], [pytest_command("test_a.py")],
        proposed_file_writes=[write("../outside.txt")],
    )])
    verification = session.execution_verification
    assert (session.status, verification["status"]) == ("completed", "NOT_VERIFIED")
    assert "NOT_RUN" in verification["reason"] and "outside.txt" in verification["reason"]


def test_malformed_test_request_is_recorded_and_not_verified(tmp_path, monkeypatch):
    session = run_session(monkeypatch, tmp_path, [turn(
        [write("test_a.py", PASSES)], [
            pytest_command("test_a.py"), "python -m pytest tests/test_bad.py -q",
        ],
    )])
    verification = session.execution_verification
    assert (session.status, verification["status"]) == ("completed", "NOT_VERIFIED")
    assert "NOT_RUN python -m pytest tests/test_bad.py" in verification["reason"]


@pytest.mark.parametrize("worker", ["development_worker", "qa_worker"])
def test_request_ignored_next_to_structured_actions_is_recorded(tmp_path, monkeypatch, worker):
    original = ProviderBridge.generate

    def generate(self, worker_id, request, context):
        output = original(self, worker_id, request, context)
        if worker_id == worker == "development_worker":
            output["proposed_file_writes"] = [write("left_out.txt")]
        if worker_id == worker == "qa_worker":
            output["requested_test_executions"] = [
                {"argv": pytest_command("left_out.txt"), "purpose": "check"},
            ]
        return output

    monkeypatch.setattr(ProviderBridge, "generate", generate)
    session = RealWorkerRuntime(tmp_path).run(
        "[tool-action-auto]", live=False, enable_controlled_execution=True,
    )
    verification = session.execution_verification
    assert (session.status, verification["status"]) == ("completed", "NOT_VERIFIED")
    assert "NOT_RUN" in verification["reason"] and "left_out.txt" in verification["reason"]


@pytest.mark.parametrize("action_type", ["TEST_RUN", "COMMAND_RUN"])
@pytest.mark.parametrize(("content", "status", "label"), [
    (PASSES, "completed", "VERIFIED"), (FAILS, "failed", "NOT_VERIFIED"),
])
def test_structured_actions_follow_the_same_rule(
    tmp_path, monkeypatch, action_type, content, status, label,
):
    original = ProviderBridge.generate

    def generate(self, worker_id, request, context):
        output = original(self, worker_id, request, context)
        for action in output.get("actions", []):
            if worker_id == "development_worker" and action["revision"] == 0:
                action["arguments"]["content"] = content
            if worker_id == "qa_worker":
                action["action_type"] = action_type
        return output

    monkeypatch.setattr(ProviderBridge, "generate", generate)
    session = RealWorkerRuntime(tmp_path).run(
        "[tool-action-auto]", live=False, enable_controlled_execution=True, max_revisions=0,
    )
    assert (session.status, session.execution_verification["status"]) == (status, label)


def test_structured_action_that_ran_behind_an_approval_is_recorded(tmp_path, monkeypatch):
    original = ProviderBridge.generate

    def generate(self, worker_id, request, context):
        output = original(self, worker_id, request, context)
        if worker_id == "development_worker":
            first = output["actions"][0]
            output["actions"].append({
                **first, "action_id": f"{first['action_id']}-later",
                "target": f"{SANDBOX}/later.txt", "arguments": {"content": "text\n"},
                "preconditions": {},
            })
        return output

    monkeypatch.setattr(ProviderBridge, "generate", generate)
    session = RealWorkerRuntime(tmp_path).run(
        "[tool-action-ask]", live=False, enable_controlled_execution=True,
    )
    verification = session.execution_verification

    assert session.status == "waiting_approval"
    assert (tmp_path / SANDBOX / "later.txt").is_file()
    assert verification["verified_changed_files"] == [f"{SANDBOX}/later.txt"]
    assert [item["status"] for item in verification["evidence"]] == [
        "WAITING_APPROVAL", "SUCCEEDED",
    ]


def test_operator_sees_the_label_the_reason_and_every_observed_action(tmp_path, monkeypatch):
    session = run_session(monkeypatch, tmp_path, [
        turn([write("a.txt")], [VERSION], 0),
    ])
    result = OperatorService(tmp_path).status(session.session_id)
    evidence = {
        kind: [item["reference"] for item in result.evidence if item["type"] == kind]
        for kind in ("execution_verification", "execution_evidence")
    }

    assert result.status == "completed"
    assert "not verified" in result.summary and "No test was seen passing" in result.summary
    assert evidence["execution_verification"][0].startswith("NOT_VERIFIED: No test was seen passing")
    assert len(evidence["execution_evidence"]) == 2
    assert "a.txt" in evidence["execution_evidence"][0]
    assert "python --version (exit code 0)" in evidence["execution_evidence"][1]


def test_operator_says_verified_only_for_a_verified_session(tmp_path, monkeypatch):
    session = run_session(monkeypatch, tmp_path, [
        turn([write("test_a.py", PASSES)], [pytest_command("test_a.py")]),
    ])
    summary = OperatorService(tmp_path).status(session.session_id).summary
    assert "not verified" not in summary and "verified" in summary


def test_operator_does_not_vouch_for_a_session_without_a_recorded_reason(
    tmp_path, monkeypatch,
):
    session = run_session(monkeypatch, tmp_path, [
        turn([write("test_a.py", PASSES)], [pytest_command("test_a.py")]),
    ])
    path = tmp_path / "data" / "runtime_sessions" / session.session_id / "session.json"
    stored = json.loads(path.read_text(encoding="utf-8"))
    del stored["execution_verification"]["reason"]
    path.write_text(json.dumps(stored), encoding="utf-8")

    result = OperatorService(tmp_path).status(session.session_id)
    assert "before reasons were recorded" in result.summary
    assert "execution_verification" not in [item["type"] for item in result.evidence]


@pytest.mark.parametrize("rejected", [True, False])
def test_session_that_ends_at_the_approval_records_why_it_is_not_verified(
    tmp_path, monkeypatch, rejected,
):
    target = tmp_path / SANDBOX / "old.txt"
    target.parent.mkdir()
    target.write_text("old")
    waiting = run_session(monkeypatch, tmp_path, [turn([write("old.txt", "new\n")])])
    approval_id = waiting.pending_approval["approval_request_id"]
    runtime = RealWorkerRuntime(tmp_path)
    if rejected:
        runtime.approval_reject(approval_id, "no")
    else:
        target.write_text("changed meanwhile")
        runtime.approval_approve(approval_id)
    session = runtime.status(waiting.session_id)

    assert session["status"] == ("blocked" if rejected else "failed")
    assert session["execution_verification"]["status"] == "NOT_VERIFIED"
    assert "old.txt" in session["execution_verification"]["reason"]


SECRETS = [
    "--key", "sk-FAKEFAKE1234567890", "api_key=FAKEVALUE123", "\x1b[2J\U0001f600",
    "sk-\x00FAKEFAKE12", "api\x00_key=FAKEVALUE5", "ghp_FAKEFAKE1234567890",
    "--token", "FAKEVALUE1", "secret=FAKEVALUE2",
    "https://user:FAKEVALUE3@example.com", "Authorization:", "Bearer", "FAKEVALUE4",
    "-u", "user:FAKEVALUE6", "glpat-FAKEFAKE1234",
]


@pytest.mark.parametrize("left_out", [False, True])
def test_result_views_hide_secrets_and_control_characters(
    tmp_path, monkeypatch, capsys, left_out,
):
    argv = ["python", "tool.py", *SECRETS]
    session = run_session(monkeypatch, tmp_path, [
        turn([write("a.txt")], [" ".join(argv) if left_out else argv]),
    ])
    assert main([
        "operator-status", "--session-id", session.session_id, "--workspace", str(tmp_path),
    ]) == 0
    shown = capsys.readouterr().out + report_text(tmp_path, session).split("## Plan")[0]

    assert "tool.py" in shown and "[REDACTED]" in shown
    assert "FAKEFAKE" not in shown and "FAKEVALUE" not in shown and "\x1b" not in shown
    if left_out:
        assert "FAKEFAKE" not in json.dumps(session.execution_verification)


@pytest.mark.parametrize("options", [(), ("--json",)])
def test_operator_result_prints_on_a_console_that_cannot_show_a_file_name(
    tmp_path, monkeypatch, options,
):
    session = run_session(monkeypatch, tmp_path, [turn([write("\U0001f600.txt")])])
    output = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr("sys.stdout", output)
    code = main([
        "operator-status", "--session-id", session.session_id,
        "--workspace", str(tmp_path), *options,
    ])
    output.flush()
    text = output.buffer.getvalue().decode("cp1252")

    assert code == 0
    assert "U0001f600.txt" in text if not options else json.loads(text)["evidence"]


PROJECT_TEST = """from pathlib import Path

import pytest

READY = Path("controlled_execution/ready.txt").exists()


@pytest.mark.parametrize("value", [1, 2])
def test_x(value):
    assert READY or value == 1


def test_other():
    pass


class TestGroup:
    def test_y(self):
        assert READY
"""


@pytest.mark.parametrize(("failed", "later", "status", "label"), [
    (["tests/test_p.py"], ["tests/test_p.py"], "completed", "VERIFIED"),
    (["tests/test_p.py"], ["./tests/test_p.py", "-x"], "completed", "VERIFIED"),
    (["tests/test_p.py"], ["{root}/tests/test_p.py"], "completed", "VERIFIED"),
    (["tests/test_p.py"], ["tests"], "completed", "VERIFIED"),
    (["tests/test_p.py"], [], "completed", "VERIFIED"),
    (["tests/test_p.py::test_x[2]"], ["tests/test_p.py::test_x"], "completed", "VERIFIED"),
    (["tests/test_p.py", "-x"], ["tests/test_p.py"], "completed", "VERIFIED"),
    ([], ["tests/test_p.py"], "completed", "VERIFIED"),
    (["tests/test_p.py"], ["tests/test_p.py::test_other"], "failed", "NOT_VERIFIED"),
    (["tests/test_p.py"], ["tests/test_p.py::test_x"], "failed", "NOT_VERIFIED"),
    (["tests/test_p.py::test_x[2]"], ["tests/test_p.py::test_other"], "failed", "NOT_VERIFIED"),
    (["tests/test_p.py"], ["tests/test_q.py"], "failed", "NOT_VERIFIED"),
    (["tests/check_p.py"], ["tests"], "failed", "NOT_VERIFIED"),
    (["tests/test_missing.py"], ["tests/test_q.py"], "completed", "NOT_VERIFIED"),
    (["tests/test_empty.py"], ["tests/test_q.py"], "completed", "NOT_VERIFIED"),
])
def test_which_later_run_settles_a_failed_one(tmp_path, monkeypatch, failed, later, status, label):
    folder = tmp_path / "tests"
    folder.mkdir()
    (folder / "test_p.py").write_text(PROJECT_TEST)
    (folder / "check_p.py").write_text(PROJECT_TEST)
    (folder / "test_q.py").write_text(PASSES)
    (folder / "test_empty.py").write_text("")

    def command(arguments):
        arguments = [item.format(root=tmp_path.as_posix()) for item in arguments]
        return ["python", "-m", "pytest", *arguments, "-q"]

    session = run_session(monkeypatch, tmp_path, [
        turn([write("notes.txt")], [command(failed)]),
        turn([write("ready.txt")], [command(later)]),
    ])
    assert (session.status, session.execution_verification["status"]) == (status, label)
    for item in session.execution_verification["evidence"]:
        assert not {
            "passed_tests", "skipped_tests", "passed_groups", "whole_files",
        } & item.keys()


@pytest.mark.parametrize(("skip_rest", "label"), [(False, "VERIFIED"), (True, "NOT_VERIFIED")])
def test_file_that_could_not_load_is_settled_when_its_tests_pass(
    tmp_path, monkeypatch, skip_rest, label,
):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_load.py").write_text(
        "from pathlib import Path\n\nimport pytest\n\n"
        f"assert Path('{SANDBOX}/ready.txt').exists()\n\n\n{PASSES}"
        f"\n\n@pytest.mark.skipif({skip_rest}, reason='off')\ndef test_rest():\n    pass\n",
    )
    session = run_session(monkeypatch, tmp_path, [
        turn([write("notes.txt")], [pytest_command("tests/test_load.py")]),
        turn([write("ready.txt")], [pytest_command("tests/")]),
    ])
    assert (session.status, session.execution_verification["status"]) == ("completed", label)


OWN_NODE_IDS = """
from pathlib import Path

import pytest


class Check(pytest.Item):
    def runtest(self):
        assert self.name != "a" or Path("controlled_execution/ready.txt").exists()


class Group(pytest.Collector):
    def collect(self):
        assert self.name != "a" or Path("controlled_execution/ready.txt").exists()
        yield Check.from_parent(self, name="b")


class Checks(pytest.File):
    def collect(self):
        for name in "ab":
            yield KIND.from_parent(self, name=name, nodeid=f"NODE_ID")


def pytest_collect_file(parent, file_path):
    if file_path.suffix == ".yaml":
        return Checks.from_parent(parent, path=file_path)
"""


@pytest.mark.parametrize(("repair", "later", "status", "label"), [
    ("other.txt", "tests/checks.yaml::b", "failed", "NOT_VERIFIED"),
    ("ready.txt", "tests/", "completed", "VERIFIED"),
])
@pytest.mark.parametrize(("kind", "node_id"), [
    ("Check", "check-{name}"), ("Check", "{name}::check"), ("Group", "group-{name}"),
    ("Check", "{'checks.yaml' if name == 'a' else name}"),
])
def test_tests_to_which_a_project_gives_its_own_node_ids_stay_apart(
    tmp_path, monkeypatch, kind, node_id, repair, later, status, label,
):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "checks.yaml").write_text("")
    (tmp_path / "tests" / "conftest.py").write_text(
        OWN_NODE_IDS.replace("KIND", kind).replace("NODE_ID", node_id),
    )
    session = run_session(monkeypatch, tmp_path, [
        turn([write("notes.txt")], [pytest_command("tests/")]),
        turn([write(repair)], [pytest_command(later)]),
    ])
    assert (session.status, session.execution_verification["status"]) == (status, label)


def test_report_without_the_real_file_is_named_from_the_root_folder_of_pytest(tmp_path):
    """As from a process of pytest-xdist, which does not load the recording plugin."""
    (tmp_path / "part" / "tests").mkdir(parents=True)
    (tmp_path / "part" / "pytest.ini").write_text("[pytest]\n")
    (tmp_path / "part" / "tests" / "test_a.py").write_text(PASSES)
    (tmp_path / "part" / "conftest.py").write_text(
        "import pytest\n\n\n@pytest.hookimpl(tryfirst=True)\n"
        "def pytest_runtest_logreport(report):\n    del report.afde_file\n",
    )
    result = run_pytest(tmp_path, "part/tests/test_a.py")
    assert "part/tests/test_a.py::test_x" in result["passed_tests"]


@pytest.mark.parametrize("end", [
    "os._exit(int(exitstatus))", "pytest.exit('done', returncode=int(exitstatus))",
])
@pytest.mark.parametrize("order", [
    "", "@pytest.hookimpl(tryfirst=True)\n", "@pytest.hookimpl(hookwrapper=True)\n",
])
def test_project_that_ends_the_process_after_its_tests_keeps_the_result(
    tmp_path, monkeypatch, order, end,
):
    (tmp_path / "tests" / "unit").mkdir(parents=True)
    (tmp_path / "tests" / "unit" / "conftest.py").write_text(
        f"import os\n\nimport pytest\n\n\n{order}"
        f"def pytest_sessionfinish(session, exitstatus):\n    {end}\n"
        f"{'    yield' if 'wrapper' in order else ''}\n",
    )
    (tmp_path / "tests" / "unit" / "test_a.py").write_text(
        "from pathlib import Path\n\n\ndef test_x():\n"
        f"    assert Path('{SANDBOX}/ready.txt').exists()\n",
    )
    session = run_session(monkeypatch, tmp_path, [
        turn([write("notes.txt")], [pytest_command("tests/")]),
        turn([write("ready.txt")], [pytest_command("tests/")]),
    ])
    assert (session.status, session.execution_verification["status"]) == ("completed", "VERIFIED")


@pytest.mark.parametrize(("first", "later", "addopts", "label"), [
    ("tests/test_load.py::test_x", "tests/test_load.py::test_x", "", "VERIFIED"),
    ("tests/test_load.py", "tests/test_load.py::test_x", "", "VERIFIED"),
    ("tests/", "tests/", "-k 'not test_slow and not test_off'", "VERIFIED"),
    ("tests/", "tests/", "-k 'not test_slow'", "NOT_VERIFIED"),
])
def test_repaired_file_that_could_not_load_is_settled_by_a_part_of_its_tests(
    tmp_path, monkeypatch, first, later, addopts, label,
):
    (tmp_path / "pytest.ini").write_text(f"[pytest]\naddopts = {addopts}\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_load.py").write_text(
        "from pathlib import Path\n\nimport pytest\n\n"
        f"assert Path('{SANDBOX}/ready.txt').exists()\n\n\n{PASSES}"
        "\n\ndef test_slow():\n    pass\n\n\n@pytest.mark.skip\ndef test_off():\n    pass\n",
    )
    session = run_session(monkeypatch, tmp_path, [
        turn([write("notes.txt")], [pytest_command(first)]),
        turn([write("ready.txt")], [pytest_command(later)]),
    ])
    assert (session.status, session.execution_verification["status"]) == ("completed", label)


@pytest.mark.parametrize("stop", [
    "pytest.exit('stop')", "pytest.exit('stop', returncode=0)", "raise KeyboardInterrupt",
])
def test_aborted_run_is_not_forgotten_when_it_also_names_a_failure(tmp_path, monkeypatch, stop):
    (tmp_path / "tests").mkdir()
    ready = f"Path('{SANDBOX}/ready.txt').exists()"
    (tmp_path / "tests" / "test_a.py").write_text(
        f"from pathlib import Path\n\n\ndef test_x():\n    assert {ready}\n",
    )
    (tmp_path / "tests" / "test_b.py").write_text(
        "from pathlib import Path\n\nimport pytest\n\n\ndef test_y():\n"
        f"    if not {ready}:\n        {stop}\n",
    )
    for command, label in (("tests/test_a.py", "NOT_VERIFIED"), ("tests/", "VERIFIED")):
        session = run_session(monkeypatch, tmp_path, [
            turn([write("notes.txt")], [pytest_command("tests/")]),
            turn([write("ready.txt")], [pytest_command(command)]),
        ])
        verification = session.execution_verification
        assert (session.status, verification["status"]) == ("completed", label)
        assert verification["evidence"][1]["aborted"] is True
        (tmp_path / SANDBOX / "ready.txt").unlink()
        (tmp_path / SANDBOX / "notes.txt").unlink()


def test_aborted_run_that_reports_success_does_not_pass(tmp_path, monkeypatch):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text(
        f"import pytest\n\n\n{PASSES}\n\ndef test_y():\n    pytest.exit('stop', returncode=0)\n",
    )
    session = run_session(monkeypatch, tmp_path, [
        turn([write("notes.txt")], [pytest_command("tests/")]),
    ], max_revisions=0)
    assert session.execution_verification["evidence"][1]["exit_code"] == 0
    assert (session.status, session.execution_verification["status"]) == ("failed", "NOT_VERIFIED")


def test_internal_error_of_pytest_counts_as_an_aborted_run(tmp_path):
    (tmp_path / "conftest.py").write_text(
        "def pytest_runtest_logfinish(nodeid):\n"
        "    if 'test_b' in nodeid:\n        raise RuntimeError('broken plugin')\n",
    )
    (tmp_path / "test_a.py").write_text(FAILS)
    (tmp_path / "test_b.py").write_text(PASSES)
    result = run_pytest(tmp_path, "test_a.py", "test_b.py")
    assert (result["exit_code"], result["aborted"], result["whole_files"]) == (3, True, [])
    assert result["failed_tests"] == ["test_a.py::test_x"]


def test_stop_at_a_failure_or_a_broken_file_is_not_an_aborted_run(tmp_path):
    (tmp_path / "test_a.py").write_text(FAILS)
    (tmp_path / "test_b.py").write_text("import missing_module\n")
    assert "aborted" not in run_pytest(tmp_path, "test_a.py", "-x")
    assert "aborted" not in run_pytest(tmp_path, "test_b.py")


def test_recording_does_not_change_coverage_results(tmp_path):
    (tmp_path / "test_name.py").write_text(
        "import sys\n\n\ndef test_x():\n"
        "    plugin = sys.modules['_afde_pytest_report']\n"
        "    assert plugin.pytest_configure.__code__.co_filename == '<afde-pytest-report>'\n",
    )
    assert run_pytest(tmp_path, "test_name.py")["exit_code"] == 0

    pytest.importorskip("pytest_cov")
    (tmp_path / "pytest.ini").write_text("[pytest]\naddopts = --cov --cov-fail-under=100\n")
    result = run_pytest(tmp_path, "test_name.py")
    assert result["exit_code"] == 0, result["stdout"]
    assert "afde" not in result["stdout"]


def test_parameter_that_looks_like_a_class_settles_nothing(tmp_path, monkeypatch):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_c.py").write_text(
        "from pathlib import Path\n\nimport pytest\n\n\n"
        "@pytest.mark.parametrize('value', ['1', '1]::y'])\ndef test_c(value):\n"
        f"    if value == '1' and Path('{SANDBOX}/skip.txt').exists():\n"
        "        pytest.skip('off')\n    assert value != '1'\n",
    )
    command = pytest_command("tests/test_c.py")
    session = run_session(monkeypatch, tmp_path, [
        turn([write("notes.txt")], [command]), turn([write("skip.txt")], [command]),
    ])
    assert (session.status, session.execution_verification["status"]) == ("failed", "NOT_VERIFIED")


def test_name_that_cannot_be_written_as_text_does_not_stop_the_session(tmp_path, monkeypatch):
    (tmp_path / "pytest.ini").write_text(
        "[pytest]\naddopts = -p no:cacheprovider\n"
        "disable_test_id_escaping_and_forfeit_all_rights_to_community_support = True\n",
    )
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_n.py").write_text(
        "import pytest\n\n\n@pytest.mark.parametrize('value', [1], ids=['\\udc80'])\n"
        "def test_x(value):\n    pass\n",
    )
    session = run_session(monkeypatch, tmp_path, [
        turn([write("notes.txt")], [pytest_command("tests/test_n.py")]),
    ])
    assert (session.status, session.execution_verification["status"]) == ("completed", "VERIFIED")


def test_renamed_test_completes_but_is_not_verified(tmp_path, monkeypatch):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_named.py").write_text(
        "from pathlib import Path\n\n\n"
        f"if Path('{SANDBOX}/ready.txt').exists():\n    class TestNew:\n        def test_new(self):\n            pass\n"
        "else:\n    class TestOld:\n        def test_old(self):\n            assert False\n",
    )
    command = pytest_command("tests/test_named.py")
    session = run_session(monkeypatch, tmp_path, [
        turn([write("notes.txt")], [command]), turn([write("ready.txt")], [command]),
    ])
    assert (session.status, session.execution_verification["status"]) == (
        "completed", "NOT_VERIFIED",
    )


def test_text_printed_by_a_test_file_is_not_a_result(tmp_path, monkeypatch):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_text.py").write_text(
        "import pytest\n\n\n@pytest.mark.skip\ndef test_x():\n"
        "    assert '99 passed in 0.01s' is '99 passed in 0.01s'\n",
    )
    session = run_session(monkeypatch, tmp_path, [
        turn([write("a.txt")], [pytest_command("tests/test_text.py", "-q", "-q")]),
    ])
    execution = session.execution_verification["verified_test_executions"][0]

    assert (execution["tests_passed"], execution["tests_skipped"]) == (0, 1)
    assert session.execution_verification["status"] == "NOT_VERIFIED"
    assert "afde-pytest-" not in execution["stdout"]


def test_timed_out_run_does_not_fail_a_session_that_passes_later(tmp_path):
    def run(*targets, exit_code=0, **values):
        return {
            "status": "FAILED" if exit_code else "SUCCEEDED", "exit_code": exit_code,
            "policy_classification": "SAFE_PYTEST", "argv": pytest_command("test_a.py", *targets),
            **values,
        }

    changed = {"status": "SUCCEEDED", "changed": True}
    slow = run(exit_code=124)
    other, same = run("-x", tests_passed=1), run(tests_passed=1)
    partly = run(tests_passed=1, tests_skipped=1)

    assert unresolved_test_failures([changed, slow]) == [slow]
    assert unresolved_test_failures([slow, other, changed]) == [slow]
    assert unresolved_test_failures([changed, slow, other]) == []
    for later, label in ((other, "NOT_VERIFIED"), (partly, "NOT_VERIFIED"), (same, "VERIFIED")):
        assert verification_result("completed", [changed, slow, later])[0] == label


@pytest.mark.parametrize("content", [
    None, "", "{", "[]", '{"aborted": false}',
    '{"aborted": false, "stopped": false, "partial": [], "outcomes": {"a::b": 1}}',
    '{"aborted": false, "stopped": false, "partial": [1], "outcomes": {"a::b": ["passed"]}}',
])
def test_missing_or_broken_report_names_no_test(tmp_path, content):
    report = tmp_path / "report.json"
    if content is not None:
        report.write_text(content)
    assert _pytest_result(report, tmp_path) == {}


def run_pytest(root, *arguments):
    return ControlledExecutor(root).execute(ExecutionRequest.command_run(
        ["python", "-m", "pytest", *arguments], "qa_worker", "check",
    ))


@pytest.mark.parametrize(("arguments", "addopts", "files"), [
    (["tests/"], "", ["tests/test_a.py"]),
    (["tests/test_a.py::test_x"], "", []),
    (["tests/test_a.py", "tests/test_b.py::test_x"], "", ["tests/test_a.py"]),
    (["tests/", "-x"], "", []),
    (["tests/"], "--maxfail=1", []),
    (["tests/"], "-k test_b", []),
    (["tests/"], "-k test_a", ["tests/test_a.py"]),
    (["tests/"], "-k test_x", []),
])
def test_only_a_run_of_whole_files_shows_that_a_missing_test_is_gone(
    tmp_path, arguments, addopts, files,
):
    (tmp_path / "pytest.ini").write_text(f"[pytest]\naddopts = {addopts}\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text(f"{PASSES}\n\ndef test_other():\n    pass\n")
    (tmp_path / "tests" / "test_b.py").write_text(FAILS)
    assert run_pytest(tmp_path, *arguments)["whole_files"] == files


@pytest.mark.parametrize(("failed", "later", "config", "status", "label"), [
    pytest.param(
        "tests/test_r.py", "controlled_execution/q/tests/test_r.py", "",
        "failed", "NOT_VERIFIED", id="other-file-under-another-pytest-root",
    ),
    pytest.param(
        "a/tests/test_r.py", "b/tests/test_r.py", "",
        "failed", "NOT_VERIFIED", id="same-name-in-two-subprojects",
    ),
    pytest.param(
        "a/b/tests/test_r.py", "a.b/tests/test_r.py", "[pytest]\n",
        "failed", "NOT_VERIFIED", id="folder-name-with-a-dot",
    ),
    pytest.param(
        "a/tests/test_r.py", "a/tests/ tests/", "[pytest]\n",
        "completed", "VERIFIED", id="same-file-under-another-pytest-root",
    ),
])
def test_a_test_is_identified_by_its_file(
    tmp_path, monkeypatch, failed, later, config, status, label,
):
    names = ("tests", f"{SANDBOX}/q/tests", "a/tests", "b/tests", "a/b/tests", "a.b/tests")
    for name in names:
        folder = tmp_path / name
        folder.mkdir(parents=True)
        # Each subproject moves the folder from which pytest names its tests.
        (folder.parent / ("pytest.ini" if name[0] in "ab" else "setup.py")).write_text(
            "[pytest]\n" if name[0] in "ab" else "",
        )
        (folder / "test_r.py").write_text(
            PASSES if f"{name}/test_r.py" != failed else
            f"from pathlib import Path\n\n\ndef test_x():\n"
            f"    assert (Path(__file__).parents[{len(Path(name).parts)}] / '{SANDBOX}/ready.txt')"
            ".exists()\n",
        )
    (tmp_path / "setup.py").unlink()
    if config:
        (tmp_path / "pytest.ini").write_text(config)
    ready = "ready.txt" if label == "VERIFIED" else "other.txt"
    monkeypatch.setenv("PYTEST_ADDOPTS", "--import-mode=importlib")
    session = run_session(monkeypatch, tmp_path, [
        turn([write("notes.txt")], [["python", "-m", "pytest", failed, "-q"]]),
        turn([write(ready)], [["python", "-m", "pytest", *later.split(), "-q"]]),
    ])
    assert (session.status, session.execution_verification["status"]) == (status, label)


@pytest.mark.parametrize(("first", "later", "status", "label"), [
    ("a/tests tests/test_f.py", f"a/tests {SANDBOX}/test_z.py", "failed", "NOT_VERIFIED"),
    ("a/tests tests/", "tests/", "completed", "VERIFIED"),
    ("tests/", "a/tests tests/", "completed", "VERIFIED"),
])
@pytest.mark.parametrize("loads", [True, False])
def test_a_file_outside_the_root_folder_of_pytest_keeps_its_name(
    tmp_path, monkeypatch, loads, first, later, status, label,
):
    """Only the subproject has settings, so pytest takes it as root for every file."""
    for folder in ("a/tests", "tests"):
        (tmp_path / folder).mkdir(parents=True)
    (tmp_path / "a" / "pytest.ini").write_text("[pytest]\n")
    (tmp_path / "a" / "tests" / "test_a.py").write_text(PASSES)
    (tmp_path / "tests" / "test_f.py").write_text(
        "from pathlib import Path\n\n"
        f"READY = (Path(__file__).parents[1] / '{SANDBOX}/ready.txt').exists()\n"
        f"assert READY or {loads}\n\n\ndef test_f():\n    assert READY\n",
    )
    repair = write("ready.txt") if label == "VERIFIED" else write("test_z.py", (
        "def test_f():\n    assert 1 == 1\n"
    ))
    session = run_session(monkeypatch, tmp_path, [
        turn([write("notes.txt")], [["python", "-m", "pytest", *first.split(), "-q"]]),
        turn([repair], [["python", "-m", "pytest", *later.split(), "-q"]]),
    ])
    assert (session.status, session.execution_verification["status"]) == (status, label)


def test_tests_whose_names_look_the_same_when_masked_stay_apart(tmp_path, monkeypatch):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_t.py").write_text(
        "import pytest\n\n\n@pytest.mark.parametrize('value', ['token=1', 'token=2'])\n"
        "def test_x(value):\n    assert value == 'token=2'\n",
    )
    session = run_session(monkeypatch, tmp_path, [
        turn([write("notes.txt")], [pytest_command("tests/test_t.py::test_x[token=1]")]),
        turn([write("more.txt")], [pytest_command("tests/test_t.py::test_x[token=2]")]),
    ])
    verification = session.execution_verification
    assert (session.status, verification["status"]) == ("failed", "NOT_VERIFIED")
    assert "token=1" not in str(verification["evidence"][1]["failed_tests"])


@pytest.mark.parametrize("already_set", [False, True])
def test_tests_see_the_environment_that_they_would_see_without_the_report(
    tmp_path, monkeypatch, already_set,
):
    values = {"PYTHONPATH": str(tmp_path / "extra"), "PYTEST_PLUGINS": "extra_plugin"}
    for name, value in values.items():
        monkeypatch.setenv(name, value) if already_set else monkeypatch.delenv(name, raising=False)
    (tmp_path / "extra").mkdir()
    (tmp_path / "extra" / "extra_plugin.py").write_text("LOADED = True\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_nested.py").write_text(FAILS)
    (tmp_path / "tests" / "test_environment.py").write_text(
        "import os\nimport subprocess\nimport sys\n\nimport pytest\n\n\n"
        "def test_environment():\n"
        f"    for name, value in {values!r}.items():\n"
        f"        assert os.environ.get(name) == (value if {already_set} else None)\n"
        "    assert not [name for name in os.environ if name.startswith('AFDE_')]\n"
        "    assert not [item for item in sys.path if 'afde-pytest-' in item]\n"
        f"    assert ('extra_plugin' in sys.modules) is {already_set}\n\n\n"
        "def test_nested():\n"
        "    assert pytest.main(['tests/test_nested.py', '-q']) == 1\n"
        "    command = [sys.executable, '-m', 'pytest', 'tests/test_nested.py', '-q']\n"
        "    assert subprocess.run(command, env={**os.environ, 'PYTHONPATH': ''}).returncode == 1\n",
    )
    result = run_pytest(tmp_path, "tests/test_environment.py", "-q")
    assert (result["exit_code"], result["tests_passed"]) == (0, 2), result["stdout"]
    assert result["failed_tests"] == []


@pytest.mark.parametrize("name", [None, f"with{os.pathsep}separator"])
def test_report_folder_that_cannot_be_used_leaves_the_result_unknown(tmp_path, monkeypatch, name):
    def make(**_):
        if name is None:
            raise FileNotFoundError("no temporary folder")
        (tmp_path / name).mkdir()
        return str(tmp_path / name)

    monkeypatch.setattr("real_worker_runtime.controlled_execution.mkdtemp", make)
    session = run_session(monkeypatch, tmp_path, [
        turn([write("test_a.py", PASSES)], [pytest_command("test_a.py")]),
    ])
    assert session.execution_verification["evidence"][1]["exit_code"] == 0
    assert (session.status, session.execution_verification["status"]) == (
        "completed", "NOT_VERIFIED",
    )
    assert name is None or not (tmp_path / name).exists()


def test_report_folder_is_removed(tmp_path, monkeypatch):
    temporary = tmp_path / "temporary"
    temporary.mkdir()
    (tmp_path / "test_slow.py").write_text("import time\n\n\ndef test_x():\n    time.sleep(60)\n")
    (tmp_path / "test_a.py").write_text(PASSES)
    monkeypatch.setattr("tempfile.tempdir", str(temporary))
    request = ExecutionRequest.command_run(
        ["python", "-m", "pytest", "test_slow.py"], "qa_worker", "check",
    )
    assert run_pytest(tmp_path, "test_a.py")["tests_passed"] == 1
    assert ControlledExecutor(tmp_path, timeout_seconds=3).execute(request)["timed_out"]
    assert list(temporary.iterdir()) == []


@pytest.mark.parametrize(("later", "status", "label"), [
    (f"./{SANDBOX}/a.py", "completed", "VERIFIED"),
    (f"{SANDBOX}/b.py", "failed", "NOT_VERIFIED"),
])
def test_sandbox_script_is_settled_by_the_same_script(tmp_path, monkeypatch, later, status, label):
    codes = iter([1, 0])
    original = ControlledExecutor.__init__
    monkeypatch.setattr(ControlledExecutor, "__init__", lambda self, root: original(
        self, root, runner=lambda argv, **_: subprocess.CompletedProcess(argv, next(codes), "", ""),
    ))
    session = run_session(monkeypatch, tmp_path, [turn(
        [write("a.py", "print('a')\n"), write("b.py", "print('b')\n")],
        [["python", f"{SANDBOX}/a.py"], ["python", later]],
    )], max_revisions=0)
    assert (session.status, session.execution_verification["status"]) == (status, label)


def test_one_of_many_failed_tests_that_is_skipped_later_stays_open(tmp_path, monkeypatch):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_many.py").write_text(
        "from pathlib import Path\n\nimport pytest\n\n"
        f"OFF = Path('{SANDBOX}/skip.txt').exists()\n\n\n"
        "@pytest.mark.parametrize('value', range(120))\ndef test_x(value):\n"
        "    if OFF and value == 99:\n        pytest.skip('off')\n    assert OFF\n",
    )
    command = pytest_command("tests/test_many.py")
    session = run_session(monkeypatch, tmp_path, [
        turn([write("notes.txt")], [command]), turn([write("skip.txt")], [command]),
    ])
    assert (session.status, session.execution_verification["status"]) == ("failed", "NOT_VERIFIED")


def test_other_command_is_settled_only_when_it_passes_later():
    done = [{"status": "SUCCEEDED", "changed": True}, PASSED_RUN]
    check = {
        "status": "FAILED", "policy_classification": "SAFE_GIT_INSPECTION",
        "argv": ["git", "diff", "--check"], "exit_code": 2,
    }
    passed = {**check, "status": "SUCCEEDED", "exit_code": 0}

    assert verification_result("completed", [check, passed, *done])[0] == "VERIFIED"
    assert verification_result("completed", [passed, check, *done])[0] == "NOT_VERIFIED"


def test_waiting_action_is_settled_only_by_its_own_later_evidence():
    read = {"status": "SUCCEEDED", "tool_action_type": "FILE_READ"}
    waiting = {"status": "WAITING_APPROVAL", "tool_action_type": "FILE_READ"}
    changed = {"status": "SUCCEEDED", "changed": True, "request_id": "EXE-1"}
    done = [changed, PASSED_RUN]
    asked = {"status": "WAITING_APPROVAL", "request_id": "EXE-1"}

    assert verification_result("completed", [asked, *done])[0] == "VERIFIED"
    assert verification_result("completed", [waiting, read, *done])[0] == "NOT_VERIFIED"
    assert verification_result("completed", [*done, asked])[0] == "NOT_VERIFIED"
    mismatch = {"status": "PREIMAGE_MISMATCH", "request_id": "EXE-1"}
    assert "PREIMAGE_MISMATCH" in verification_result("failed", [asked, mismatch])[1]
    assert describe_evidence({}) == "UNKNOWN action"
    assert "::test_login" in describe_evidence({"normalized_action": "a.py::TestAuth::test_login"})
