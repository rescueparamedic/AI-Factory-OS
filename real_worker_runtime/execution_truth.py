from __future__ import annotations

from copy import deepcopy
import re
from typing import Any

from approval_guardian.audit import redact_command

from .runtime_lifecycle import safe_message


UNVERIFIED_FILE_CHANGE_CLAIM = "UNVERIFIED_FILE_CHANGE_CLAIM"
UNVERIFIED_TEST_EXECUTION_CLAIM = "UNVERIFIED_TEST_EXECUTION_CLAIM"
VERIFIED = "VERIFIED"
NOT_VERIFIED = "NOT_VERIFIED"
_TEST_CLASSIFICATIONS = {"SAFE_PYTEST", "SAFE_SANDBOX_PYTHON"}
_FINISHED = {"SUCCEEDED", "FAILED", "NO_CHANGE"}
_SECRET_FORMS = (
    # "::" separates a class from its test, as in TestAuth::test_login.
    re.compile(r"(?i)((?:secret|token|passwo?r?d|pwd|credential|api[_-]?key|auth)[\w-]*\s*(?:=|:(?!:))\s*)\S+"),
    re.compile(r"(?i)(--?[\w-]*(?:secret|token|passwo?r?d|pwd|credential|key|auth)[\w-]*\s+)\S+"),
    re.compile(r"()\b(?:sk-|gh[pousr]_|github_pat_|glpat-|xox[a-z]-|npm_|AKIA|AIza)[\w-]{8,}"),
    re.compile(r"(://)[^/\s@]+(?=@)"),
    re.compile(r"(\s-u\s+)\S+:\S+"),
)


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


def record_repeated_tests(
    earlier: list[dict[str, Any]], new: list[dict[str, Any]],
) -> None:
    """Replace the test names of each run with the earlier failures that it settles."""
    failed = [name for item in earlier for name in item.get("failed_tests", [])]
    for item in new:
        passed = set(item.pop("passed_tests", []))
        skipped = set(item.pop("skipped_tests", []))
        groups = set(item.pop("passed_groups", []))
        whole = set(item.pop("whole_files", []))
        if repaired := passed.intersection(failed):
            item["repaired_tests"] = sorted(repaired)
        # A file that could not be loaded is in groups once one of its tests passes.
        if replaced := {
            name for name in failed if name in groups
            or name.split("::", 1)[0] in whole and name not in passed | skipped
        }:
            item["replaced_tests"] = sorted(replaced)
        failed += item.get("failed_tests", [])


def unresolved_test_failures(
    evidence: list[dict[str, Any]], *, by_name: bool = False,
) -> list[dict[str, Any]]:
    """Return failed test runs that no later run settled.

    A failed test is settled when it passes later. Without ``by_name`` it is also
    settled when its file is run as a whole without it, as after a rename.
    Skipping it, or running only other tests, never settles it.
    """
    failed: dict[str, dict[str, Any]] = {}
    unnamed: list[dict[str, Any]] = []
    for item in evidence:
        if not is_test_execution(item):
            continue
        for name in item.get("repaired_tests", []) + (
            [] if by_name else item.get("replaced_tests", [])
        ):
            failed.pop(name, None)
        failed.update(dict.fromkeys(item.get("failed_tests", []), item))
        if item.get("aborted") or item.get("exit_code") != 0 and not item.get("failed_tests"):
            unnamed.append(item)
        elif _is_passed_test(item) and not item.get("tests_skipped"):
            unnamed = [other for other in unnamed if other.get("argv") != item.get("argv")]
    # A missing file, a timeout, or an aborted run does not name what is left open,
    # so for the status any test that passed after the last file change is enough.
    if not by_name and _passed_after_last_change(evidence):
        unnamed = []
    return list({id(item): item for item in [*failed.values(), *unnamed]}.values())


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
    failures = unresolved_test_failures(evidence, by_name=True) + [
        item for item in other_commands.values() if item["exit_code"] != 0
    ]
    if failures:
        return NOT_VERIFIED, (
            f"A command failed and was not seen fully repaired later: {describe_evidence(failures[0])}."
        )
    if not any(item.get("changed") for item in evidence):
        return NOT_VERIFIED, "No file was changed."
    if not _passed_after_last_change(evidence):
        return NOT_VERIFIED, "No test was seen passing after the last file change."
    if session_status != "completed":
        return NOT_VERIFIED, f"The session ended as {session_status}."
    return VERIFIED, "A test passed after the last file change and nothing failed."


def describe_evidence(evidence: dict[str, Any]) -> str:
    """Describe one observed action on one line that is safe to show."""
    text = mask_action(
        evidence.get("normalized_action") or evidence.get("tool_action_type")
        or evidence.get("action_type") or "action"
    )
    text = f"{evidence.get('status') or 'UNKNOWN'} {text}"
    return f"{text} (exit code {evidence['exit_code']})" if "exit_code" in evidence else text


def mask_action(value: Any) -> str:
    """Put an action on one printable line without its secrets."""
    # Control characters are removed first, because one inside a secret would hide it.
    text = "".join(
        char if char.isprintable() else " " if char.isspace() else "" for char in str(value)
    )
    text = safe_message(redact_command(text))
    for pattern in _SECRET_FORMS:
        text = pattern.sub(r"\g<1>[REDACTED]", text)
    return " ".join(text.split())[:300]


def _passed_after_last_change(evidence: list[dict[str, Any]]) -> bool:
    last = max((index for index, item in enumerate(evidence) if item.get("changed")), default=-1)
    return any(_is_passed_test(item) for item in evidence[last + 1:])


def _is_passed_test(evidence: dict[str, Any]) -> bool:
    if (
        not is_test_execution(evidence) or evidence.get("exit_code") != 0
        or evidence.get("aborted")
    ):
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
