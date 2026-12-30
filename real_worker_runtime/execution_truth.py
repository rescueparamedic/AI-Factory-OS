from __future__ import annotations

from copy import deepcopy
from typing import Any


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


def observed_test_failures(output: dict[str, Any]) -> list[dict[str, Any]]:
    """Return the test runs that the Runtime saw fail for this worker output."""
    executions = output.get("verified_test_executions")
    return [
        item for item in executions if isinstance(item, dict) and item.get("exit_code") != 0
    ] if isinstance(executions, list) else []


def qa_failures(output: dict[str, Any]) -> int:
    """Count failures from the claim or from observed runs, whichever is higher."""
    return max(claimed_qa_failures(output), len(observed_test_failures(output)))


def verification_result(
    session_status: str, evidence: list[dict[str, Any]],
) -> tuple[str, str]:
    """Decide the session label from the ordered evidence, and say why."""
    finished = {
        item.get("request_id") for item in evidence if item.get("status") in _FINISHED
    }
    for item in evidence:
        approved_later = (
            item.get("status") == "WAITING_APPROVAL" and item.get("request_id") in finished
        )
        if item.get("status") not in _FINISHED and not approved_later:
            return NOT_VERIFIED, f"An action did not run normally: {describe_evidence(item)}."
    # A command that failed is settled only when the same command passes later.
    latest = {tuple(item["argv"]): item for item in evidence if "exit_code" in item}
    for item in latest.values():
        if item["exit_code"] != 0:
            return NOT_VERIFIED, f"A command failed: {describe_evidence(item)}."
    changes = [index for index, item in enumerate(evidence) if item.get("changed")]
    if not changes:
        return NOT_VERIFIED, "No file was changed."
    if not any(_is_passed_test(item) for item in evidence[changes[-1] + 1:]):
        return NOT_VERIFIED, "No test passed after the last file change."
    if session_status != "completed":
        return NOT_VERIFIED, f"The session ended as {session_status}."
    return VERIFIED, "A test passed after the last file change and nothing failed."


def describe_evidence(evidence: dict[str, Any]) -> str:
    """Describe one observed action on one line, from its redacted form only."""
    action = (
        evidence.get("normalized_action") or evidence.get("tool_action_type")
        or evidence.get("action_type") or "action"
    )
    text = " ".join(f"{evidence.get('status') or 'UNKNOWN'} {action}".split())[:300]
    return f"{text} (exit code {evidence['exit_code']})" if "exit_code" in evidence else text


def _is_passed_test(evidence: dict[str, Any]) -> bool:
    if not is_test_execution(evidence) or evidence.get("exit_code") != 0:
        return False
    # pytest also exits with 0 when every test was skipped.
    return (
        evidence["policy_classification"] != "SAFE_PYTEST"
        or _nonnegative_int(evidence.get("tests_passed")) > 0
    )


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
