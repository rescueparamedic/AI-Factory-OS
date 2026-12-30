"""AFDE-6.25: a session result follows what the Runtime observed, not what a worker claims."""
import io
import json

import pytest

from afde.cli import main
from afde.operator import OperatorService
from real_worker_runtime import RealWorkerRuntime
from real_worker_runtime.controlled_execution import _test_counts
from real_worker_runtime.execution_truth import (
    describe_evidence, unresolved_test_failures, verification_result,
)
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


@pytest.mark.parametrize(("others", "status"), [("", "failed"), (PASSES, "completed")])
def test_failed_test_is_not_settled_by_skipping_it(tmp_path, monkeypatch, others, status):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_feature.py").write_text(
        "from pathlib import Path\n\nimport pytest\n\n\n"
        f"@pytest.mark.skipif(Path('{SANDBOX}/skip.txt').exists(), reason='off')\n"
        f"def test_feature():\n    assert False\n\n\n{others}",
    )
    command = pytest_command("tests/test_feature.py")
    session = run_session(monkeypatch, tmp_path, [
        turn([write("test_a.py", PASSES)], [command]),
        turn([write("skip.txt")], [command, pytest_command("test_a.py")]),
    ])
    assert (session.status, session.execution_verification["status"]) == (status, "NOT_VERIFIED")
    assert "test_feature.py" in session.execution_verification["reason"]


def test_a_wider_passing_run_settles_the_status_but_not_the_label(tmp_path, monkeypatch):
    add_project_test(tmp_path)
    session = run_session(monkeypatch, tmp_path, [
        REPAIRED[0], turn([write("ready.txt")], [pytest_command("tests/")]),
    ])
    assert session.status == "completed"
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


SECRETS = ["--key", "sk-FAKEFAKE1234567890", "api_key=FAKEVALUE123", "\x1b[2J\U0001f600"]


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


def run_of(*targets, exit_code=0, passed=1, failed=0, classification="SAFE_PYTEST"):
    return {
        "status": "FAILED" if exit_code else "SUCCEEDED",
        "policy_classification": classification, "exit_code": exit_code,
        "argv": ["python", "-m", "pytest", *targets, "-q"],
        "tests_passed": passed, "tests_failed": failed,
    }


@pytest.mark.parametrize(("failed", "later", "settled", "settled_for_label"), [
    (["tests/test_a.py"], ["tests/test_a.py"], True, True),
    (["tests/test_a.py"], ["./tests/test_a.py", "-x"], True, True),
    (["tests/test_a.py"], ["tests"], True, False),
    (["tests/test_a.py::test_x"], ["tests/test_a.py"], True, False),
    (["tests/test_a.py::TestA::test_x"], ["tests/test_a.py::TestA"], True, False),
    (["tests/test_a.py", "tests/test_b.py"], ["tests/test_a.py"], False, False),
    (["tests/test_a.py"], ["tests/test_ab.py"], False, False),
    (["tests/test_a.py"], ["tests/test_a.py::test_x"], False, False),
    (["tests/test_a.py::test_xy"], ["tests/test_a.py::test_x"], False, False),
    (["tests_more/test_a.py"], ["tests"], False, False),
    ([], ["tests/test_a.py"], False, False),
    (["tests/test_a.py"], [], True, False),
    (["controlled_execution/test_a.py"], [], False, False),
    ([], [], True, True),
])
def test_which_later_run_settles_a_failed_one(failed, later, settled, settled_for_label):
    evidence = [run_of(*failed, exit_code=1, passed=0, failed=1), run_of(*later)]
    assert (not unresolved_test_failures(evidence)) is settled
    assert (not unresolved_test_failures(evidence, same_tests=True)) is settled_for_label


def test_other_command_is_settled_only_when_it_passes_later():
    done = [{"status": "SUCCEEDED", "changed": True}, run_of("tests/test_a.py")]
    check = {
        "status": "FAILED", "policy_classification": "SAFE_GIT_INSPECTION",
        "argv": ["git", "diff", "--check"], "exit_code": 2,
    }
    passed = {**check, "status": "SUCCEEDED", "exit_code": 0}

    assert verification_result("completed", [check, passed, *done])[0] == "VERIFIED"
    assert verification_result("completed", [passed, check, *done])[0] == "NOT_VERIFIED"


def test_label_needs_every_test_of_the_failed_run_to_pass():
    failed = run_of("tests/test_a.py", exit_code=1, passed=3, failed=2)
    for passed, settled in ((4, False), (5, True)):
        evidence = [failed, run_of("tests/test_a.py", passed=passed)]
        assert (not unresolved_test_failures(evidence, same_tests=True)) is settled


def test_waiting_action_is_settled_only_by_its_own_later_evidence():
    read = {"status": "SUCCEEDED", "tool_action_type": "FILE_READ"}
    waiting = {"status": "WAITING_APPROVAL", "tool_action_type": "FILE_READ"}
    changed = {"status": "SUCCEEDED", "changed": True, "request_id": "EXE-1"}
    done = [changed, run_of("tests/test_a.py")]
    asked = {"status": "WAITING_APPROVAL", "request_id": "EXE-1"}

    assert verification_result("completed", [asked, *done])[0] == "VERIFIED"
    assert verification_result("completed", [waiting, read, *done])[0] == "NOT_VERIFIED"
    assert verification_result("completed", [*done, asked])[0] == "NOT_VERIFIED"
    mismatch = {"status": "PREIMAGE_MISMATCH", "request_id": "EXE-1"}
    assert "PREIMAGE_MISMATCH" in verification_result("failed", [asked, mismatch])[1]
    assert describe_evidence({}) == "UNKNOWN action"


@pytest.mark.parametrize(("stdout", "passed", "failed"), [
    ("..  [100%]\n2 passed in 0.01s\n", 2, 0),
    ("== 1 failed, 3 passed, 2 skipped, 1 warning in 65.32s (0:01:05) ==\n", 3, 1),
    ("== 2 passed, 2 errors in 0.20s ==\n", 2, 2),
    ("1 skipped in 0.01s\n", 0, 0),
    ("no tests ran in 0.00s\n", 0, 0),
    (".F.sxE   [ 50%]\n..  [100%]\nFAILED tests/test_a.py::test_x - assert 0\n", 4, 2),
])
def test_pytest_counts_are_read_from_its_output(stdout, passed, failed):
    assert _test_counts(stdout) == {"tests_passed": passed, "tests_failed": failed}
    assert _test_counts("nothing to see") == {}
