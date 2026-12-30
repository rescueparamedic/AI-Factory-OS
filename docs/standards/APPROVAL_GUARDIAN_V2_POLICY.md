# Approval Guardian v2 Policy

## Contract

`ApprovalGuardian.evaluate(ApprovalRequest)` returns an immutable
`ApprovalResult` with one decision:

- `AUTO_APPROVE`: verified low-risk inspection, validation, or local work-branch
  workflow
- `ASK_USER`: human approval is required before execution
- `DENY`: execution is forbidden and no approval choice is offered

Precedence is `DENY`, then `ASK_USER`, then `AUTO_APPROVE`. Unknown commands
default to `ASK_USER`. Evaluation failures fail closed.

## Rule families

| Family | Meaning |
|---|---|
| `AGV2-D001` | Destructive Git operation |
| `AGV2-D002` | Destructive filesystem operation |
| `AGV2-D003` | Credential exfiltration or security bypass |
| `AGV2-D004` | Obfuscated or policy-bypass execution |
| `AGV2-A001` | Push, protected branch, or merge action |
| `AGV2-A002` | External network or data transfer |
| `AGV2-A003` | Dependency or system configuration change |
| `AGV2-A004` | Bulk, external, or irreversible file operation |
| `AGV2-A005` | Production, deployment, or release action |
| `AGV2-A999` | Unknown, malformed, or unclassified command |
| `AGV2-S001` | Read-only inspection |
| `AGV2-S002` | Test or static verification |
| `AGV2-S003` | Verified local work-branch Git workflow |
| `AGV2-S004` | Reserved for repository-local structured edits |

## Context requirements

Evaluation considers repository root, working directory, current and target
branch, working-tree cleanliness, environment, actor, and task ID. Writes
outside the repository and production mutations cannot be auto-approved.

Work branches are `agent/*` for new work and `feature/*` for earlier branches.
Creating one, optionally from a start point, and committing on one are
auto-approved. Resetting an existing branch (`-B`, `-C`) or adding options such
as `--force` requires approval because it can discard work.

No plain or chained `git push` command is auto-approved, because a push publishes
commits. Forms that hide a push from the parser are known gaps listed in
`TECH_DEBT.md`. Guardian denies
`--force`, `-f`, `--force-with-lease`, and `--delete` or `:<branch>` for `main`
and `master`. Other forced or deleting spellings require approval. Controlled
execution is stricter: it denies every push except the exact current work
branch, which requires approval.

Controlled execution resumes only an approved replacement of an existing file.
Approving a push there publishes nothing and ends the session as failed, so the
Product Owner pushes manually until resuming a push is supported.

## Credential files

`approval_guardian/credential_files.py` is the single name-based rule for files
that an AI action must not read. Production action planning and the runtime
file-read adapter both use it. It denies every `.env` variant including
templates, known credential file names, key-file suffixes, and other
non-source files whose name suggests a credential. It judges the name only and
does not inspect content.

## Generated code

Controlled execution writes a new file into `controlled_execution/` without
approval, so it does not run code from that folder. `python` runs a script there
only when it consists of `print` calls with literal arguments, and pytest runs a
test file there only when it consists of test functions that compare literal
values. In both cases every other Python file in the folder must be limited to
the same content. The files must be UTF-8 without a byte order mark and must not
contain the text `coding:` or `coding=` anywhere, because it can declare another
encoding. Anything else is denied, and `python` receives the resolved path that
was checked.

A pytest run without a target in that folder adds `--ignore` for it and records
the option as `added_arguments` in the evidence. Arguments that pytest reads
differently from a plain path, such as `@file`, are denied. Commands do not
receive `OPENAI_API_KEY`. The `--ignore` option has no effect when the pytest
settings of the workspace name the folder themselves, for example in
`testpaths`. An AI worker cannot write those settings files without approval.

These rules belong to controlled execution. Approval Guardian does not read file
content, as listed in `TECH_DEBT.md`.

## Compound commands and wrappers

The parser separates quote-aware `&&`, `||`, `;`, pipe, and newline chains.
Every subcommand is evaluated. It unwraps `bash -c`, `sh -c`, `cmd /c`,
`powershell -Command`, and `python -c`. A single denied subcommand denies the
whole chain; otherwise a single approval requirement makes the whole chain
`ASK_USER`.

A single unquoted `&` always requires approval. The whole command and each side
are judged, and the strictest result wins. The `&` in `2>&1` is not affected.
Controlled execution runs argument lists without a shell, so an `&` in a commit
message or file name is plain text there and this check does not apply.

Encoded commands, command substitution, and other policy-bypass forms are not
auto-approved, except for the known gaps listed in `TECH_DEBT.md`.

## Audit and secrets

Every evaluated decision writes an `APPROVAL_GUARDIAN_DECISION` JSON record to
the existing `data/audit/` path. Records include decision, risk, rule, reason,
actor, task, cwd, branch, timestamp, redacted command, and SHA-256 fingerprint.
Plaintext `.env`, token, password, credential, and authorization values are not
stored.

## Execution boundary

Guardian classifies requests; it never executes them. An executor may continue
only for `AUTO_APPROVE`, must enter `waiting_approval` for `ASK_USER`, and must
stop for `DENY`.
