"""AFDE-6.25: a session result follows what the Runtime observed, not what a worker claims."""
import json

import pytest

from afde.operator import OperatorService
from real_worker_runtime import RealWorkerRuntime
from real_worker_runtime.provider_bridge import ProviderBridge


SANDBOX = "controlled_execution"
PASSES = "def test_x():\n    assert 1 == 1\n"
FAILS = "def test_x():\n    assert 1 == 2\n"
UNSAFE = "import os\n\n\ndef test_x():\n    assert os.getcwd()\n"
VERSION = ["python", "--version"]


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
        "completed", "NOT_VERIFIED", "test_a.py", id="failed-test-not-run-again",
    ),
    pytest.param(
        [turn([write("a.txt")], [VERSION])],
        "completed", "NOT_VERIFIED", "No test passed", id="only-version-check",
    ),
    pytest.param(
        [turn([write("a.txt")])],
        "completed", "NOT_VERIFIED", "No test passed", id="no-test-ran",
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
        "completed", "NOT_VERIFIED", "No test passed", id="file-changed-after-test",
    ),
    pytest.param(
        [turn([write("test_a.py", PASSES)], [pytest_command("test_a.py", "-q", "-q")])],
        "completed", "NOT_VERIFIED", "No test passed", id="pytest-result-count-hidden",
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
    session = run_session(monkeypatch, tmp_path, [
        turn([write("a.txt")], [], 0, verified_test_executions=[invented]),
    ])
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
    assert "not verified" in result.summary and "No test passed" in result.summary
    assert evidence["execution_verification"][0].startswith("NOT_VERIFIED: No test passed")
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
