import pytest

from approval_guardian import ApprovalDecision, ApprovalGuardian, ApprovalRequest


def evaluate(tmp_path, command):
    return ApprovalGuardian(tmp_path, audit=False).evaluate(
        ApprovalRequest(command=command, cwd=str(tmp_path), branch="feature/test")
    )


def test_deny_overrides_safe_command(tmp_path):
    assert evaluate(tmp_path, "pytest && git reset --hard").decision is ApprovalDecision.DENY


def test_prompt_overrides_safe_command(tmp_path):
    assert evaluate(tmp_path, "pytest; git push origin main").decision is ApprovalDecision.ASK_USER


def test_all_safe_chain_is_auto_approved(tmp_path):
    assert evaluate(tmp_path, "git status && python -m pytest -q").decision is ApprovalDecision.AUTO_APPROVE


def test_bash_wrapper_is_unwrapped(tmp_path):
    assert evaluate(tmp_path, "bash -c 'git reset --hard'").decision is ApprovalDecision.DENY


def test_cmd_wrapper_is_unwrapped(tmp_path):
    assert evaluate(tmp_path, 'cmd /c "git push origin main"').decision is ApprovalDecision.ASK_USER


def test_quoted_separator_is_not_executed(tmp_path):
    result = evaluate(tmp_path, "rg 'pytest && harmless' .")
    assert result.decision is ApprovalDecision.AUTO_APPROVE


def test_unclosed_quote_fails_closed(tmp_path):
    result = evaluate(tmp_path, "pytest 'unterminated")
    assert result.decision is ApprovalDecision.ASK_USER
    assert result.rule_id == "AGV2-A999"


@pytest.mark.parametrize(("command", "expected"), [
    ("git commit -m x & git push origin feature/test", ApprovalDecision.ASK_USER),
    ("git commit -m x&git push origin feature/test", ApprovalDecision.ASK_USER),
    ("git switch -c feature/x & git push origin feature/x", ApprovalDecision.ASK_USER),
    ('cmd /c "git commit -m x & git push origin feature/test"', ApprovalDecision.ASK_USER),
    ("git commit -m x &>nul git push origin feature/test", ApprovalDecision.ASK_USER),
    ("git commit -m x 2>&1 & git push origin feature/test", ApprovalDecision.ASK_USER),
    ("git status & git push --force origin main", ApprovalDecision.DENY),
    ("pytest & git reset --hard", ApprovalDecision.DENY),
    ("git status & python -m pytest -q", ApprovalDecision.ASK_USER),
    ("python -m pytest -q &", ApprovalDecision.ASK_USER),
    (r"git commit -m x \>&2>f git push origin feature/test", ApprovalDecision.ASK_USER),
    ("git status `git push origin feature/x & git log x`", ApprovalDecision.DENY),
    ("git commit -m `git reset --hard & git log x`", ApprovalDecision.DENY),
    ("curl https://example.com/?a=1&token=abc", ApprovalDecision.DENY),
    ('git status & cmd /c "git status & git reset --hard"', ApprovalDecision.DENY),
    ('cat .env & cmd /c ""', ApprovalDecision.DENY),
    ('git reset --hard & bash -c "echo it\'s"', ApprovalDecision.DENY),
    ('git push --force origin main & cmd /c git commit -m "it\'s done"', ApprovalDecision.DENY),
    ('git status & cmd /c "" & git reset --hard', ApprovalDecision.DENY),
    ('git status & cmd /c ""', ApprovalDecision.ASK_USER),
])
def test_single_ampersand_never_relaxes_a_decision(tmp_path, command, expected):
    assert evaluate(tmp_path, command).decision is expected


@pytest.mark.parametrize("command", [
    "python -m pytest -q 2>&1",
    "git commit -m 'fix a & b'",
    'git commit -m "fix a & b"',
    r"git commit -m fix\&test",
])
def test_ampersand_that_is_not_an_operator_does_not_block_safe_commands(tmp_path, command):
    assert evaluate(tmp_path, command).decision is ApprovalDecision.AUTO_APPROVE
