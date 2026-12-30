from __future__ import annotations

from copy import deepcopy
import os
from typing import Any

from approval_guardian.audit import redact_command

from .generated_code import SAFE_EXECUTION_DIR
from .runtime_lifecycle import safe_message


UNVERIFIED_FILE_CHANGE_CLAIM = "UNVERIFIED_FILE_CHANGE_CLAIM"
UNVERIFIED_TEST_EXECUTION_CLAIM = "UNVERIFIED_TEST_EXECUTION_CLAIM"
VERIFIED = "VERIFIED"
NOT_VERIFIED = "NOT_VERIFIED"
_TEST_CLASSIFICATIONS = {"SAFE_PYTEST", "SAFE_SANDBOX_PYTHON"}
_FINISHED = {"SUCCEEDED", "FAILED", "NO_CHANGE"}


def apply_execution_truth_contract(
    worker_id: str, output: dict[str, Any], runtime_evidence: dict[str, Any] | None = None
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Separate provider claims from evidence observed by the Runtime itself."""
    normalized = deepcopy(output)
    normalized.pop("truth_contract_findings", None)
    evidence = runtime_evidence or {}
    findings: list[dict[str, Any]] = []

    if worker_id == "development_worker":
        proposed = _string_list(normalized.pop("proposed_files", None))
        proposed += _string_list(normalized.pop("changed_files", None))
        proposed = _unique(proposed)
        normalized["proposed_files"] = proposed
        normalized["proposed_test_commands"] = _unique(
            _string_list(normalized.pop("proposed_test_commands", None))
            + _string_list(normalized.pop("commands_requested", None))
        )
        normalized["claimed_artifacts"] = _string_list(
            normalized.pop("claimed_artifacts", normalized.pop("artifacts", None))
        )
        verified = _string_list(evidence.get("verified_changed_files"))
        normalized["verified_changed_files"] = verified
        unsupported = [item for item in proposed if item not in verified]
        if unsupported:
            findings.append(_finding(UNVERIFIED_FILE_CHANGE_CLAIM, unsupported))

    if worker_id == "qa_worker":
        claimed_commands = _unique(
            _string_list(normalized.pop("claimed_test_commands", None))
            + _string_list(normalized.pop("tests_run", None))
        )
        passed = _nonnegative_int(normalized.pop("claimed_passed", normalized.pop("passed", 0)))
        failed = _nonnegative_int(normalized.pop("claimed_failed", normalized.pop("failed", 0)))
        normalized["claimed_test_commands"] = claimed_commands
        normalized["claimed_test_results"] = {
            "passed": passed,
            "failed": failed,
            "recommendation": normalized.get("recommendation"),
        }
        verified_executions = evidence.get("verified_test_executions")
        normalized["verified_test_executions"] = (
            deepcopy(verified_executions) if isinstance(verified_executions, list) else []
        )
        # Never taken from the worker, which could otherwise supply its own.
        normalized["unresolved_test_failures"] = deepcopy(
            evidence.get("unresolved_test_failures", [])
        )
        if (claimed_commands or passed or failed) and not normalized["verified_test_executions"]:
            findings.append(
                _finding(UNVERIFIED_TEST_EXECUTION_CLAIM, claimed_commands or [f"passed={passed}", f"failed={failed}"])
            )

    if findings:
        normalized["truth_contract_findings"] = findings
    return normalized, findings


def claimed_qa_failures(output: dict[str, Any]) -> int:
    results = output.get("claimed_test_results", {})
    return _nonnegative_int(results.get("failed", 0)) if isinstance(results, dict) else 0


def is_test_execution(evidence: dict[str, Any]) -> bool:
    """Only a finished pytest or sandbox script run counts, not any allowed command."""
    return (
        evidence.get("policy_classification") in _TEST_CLASSIFICATIONS
        and evidence.get("status") in {"SUCCEEDED", "FAILED"}
    )


def unresolved_test_failures(
    evidence: list[dict[str, Any]], *, same_tests: bool = False,
) -> list[dict[str, Any]]:
    """Return failed test runs that no later passing run settled.

    By default a later run that includes the failed files settles them. With
    ``same_tests`` it must be the same run with at least as many passed tests,
    so that a failed test cannot be settled by skipping it.
    """
    unresolved: list[dict[str, Any]] = []
    for item in evidence:
        if not is_test_execution(item):
            continue
        if item.get("exit_code") != 0:
            unresolved.append(item)
        elif _is_passed_test(item):
            unresolved = [
                failed for failed in unresolved if not _settles(item, failed, same_tests)
            ]
    return unresolved


def qa_failures(output: dict[str, Any]) -> int:
    """Count failures from the claim or from observed runs, whichever is higher."""
    unresolved = output.get("unresolved_test_failures")
    return max(
        claimed_qa_failures(output), len(unresolved) if isinstance(unresolved, list) else 0,
    )


def verification_result(
    session_status: str, evidence: list[dict[str, Any]],
) -> tuple[str, str]:
    """Decide the session label from the ordered evidence, and say why."""
    for index, item in enumerate(evidence):
        answered = item.get("status") == "WAITING_APPROVAL" and any(
            later.get("request_id") == item.get("request_id")
            for later in evidence[index + 1:] if later.get("request_id")
        )
        if item.get("status") not in _FINISHED and not answered:
            return NOT_VERIFIED, f"An action did not run normally: {describe_evidence(item)}."
    other_commands = {
        tuple(item["argv"]): item for item in evidence
        if "exit_code" in item and not is_test_execution(item)
    }
    failures = unresolved_test_failures(evidence, same_tests=True) + [
        item for item in other_commands.values() if item["exit_code"] != 0
    ]
    if failures:
        return NOT_VERIFIED, (
            f"A command failed and was not seen passing later: {describe_evidence(failures[0])}."
        )
    changes = [index for index, item in enumerate(evidence) if item.get("changed")]
    if not changes:
        return NOT_VERIFIED, "No file was changed."
    if not any(_is_passed_test(item) for item in evidence[changes[-1] + 1:]):
        return NOT_VERIFIED, "No test was seen passing after the last file change."
    if session_status != "completed":
        return NOT_VERIFIED, f"The session ended as {session_status}."
    return VERIFIED, "A test passed after the last file change and nothing failed."


def describe_evidence(evidence: dict[str, Any]) -> str:
    """Describe one observed action on one line that is safe to show."""
    action = safe_message(redact_command(str(
        evidence.get("normalized_action") or evidence.get("tool_action_type")
        or evidence.get("action_type") or "action"
    )))
    text = " ".join(f"{evidence.get('status') or 'UNKNOWN'} {action}".split())[:300]
    text = "".join(char if char.isprintable() else "?" for char in text)
    return f"{text} (exit code {evidence['exit_code']})" if "exit_code" in evidence else text


def _is_passed_test(evidence: dict[str, Any]) -> bool:
    if not is_test_execution(evidence) or evidence.get("exit_code") != 0:
        return False
    # pytest also exits with 0 when every test was skipped.
    return (
        evidence["policy_classification"] != "SAFE_PYTEST"
        or _nonnegative_int(evidence.get("tests_passed")) > 0
    )


def _settles(passed: dict[str, Any], failed: dict[str, Any], same_tests: bool) -> bool:
    if passed["policy_classification"] != failed["policy_classification"]:
        return False
    if passed["policy_classification"] != "SAFE_PYTEST":
        return passed.get("argv") == failed.get("argv")
    wanted, ran = _pytest_targets(failed), _pytest_targets(passed)
    if same_tests:
        needed = _nonnegative_int(failed.get("tests_passed")) + max(
            1, _nonnegative_int(failed.get("tests_failed")),
        )
        return wanted == ran and _nonnegative_int(passed.get("tests_passed")) >= needed
    if not wanted or not ran:
        # A run without targets covers the repository tests but not the sandbox.
        return not ran and not any(_includes((SAFE_EXECUTION_DIR, ""), item) for item in wanted)
    return all(any(_includes(target, item) for target in ran) for item in wanted)


def _pytest_targets(evidence: dict[str, Any]) -> set[tuple[str, str]]:
    targets = set()
    for item in evidence.get("argv", [])[3:]:
        if not item.startswith("-"):
            path, _, test = item.partition("::")
            targets.add((os.path.normcase(os.path.normpath(path)), test))
    return targets


def _includes(target: tuple[str, str], item: tuple[str, str]) -> bool:
    if target[0] == item[0]:
        return not target[1] or f"{item[1]}::".startswith(f"{target[1]}::")
    return not target[1] and item[0].startswith(target[0] + os.sep)


def _finding(classification: str, claims: list[str]) -> dict[str, Any]:
    return {"classification": classification, "claimed_items": claims[:20]}


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item[:255] for item in value if isinstance(item, str) and item]


def _unique(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))


def _nonnegative_int(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0
