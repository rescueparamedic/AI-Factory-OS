# AFDE Workflow v1

## Standard Sprint Workflow

Effective from AFDE-6.23 (`AD-AFDE-6.23-001`), every Sprint follows one path:

```text
Product Owner approves the Sprint plan
↓
Claude designs, implements, tests, commits, pushes, and opens the PR
↓
Review by risk grade
↓
Product Owner reads the result and approves the merge
↓
Merge Commit into develop
```

One plan approval covers the work inside that plan: design, edits, tests,
commits, pushes to an `agent/*` branch, and the pull request. It never covers
the merge.

## Collaboration Roles

| Role | Responsibility |
| --- | --- |
| Product Owner | Approves the plan, any scope or cost change, and every merge |
| Claude | Audits, designs, implements, tests, commits, pushes, and reports |
| Independent Claude session | Reviews without the implementation conversation |
| Codex | Reviews read-only; it does not edit, commit, push, or merge |

These are development roles. The roles of AI workers inside the product are a
separate decision and are not defined here.

## Review by Risk Grade

| Grade | Applies to | Required review |
| --- | --- | --- |
| Low | Documentation and simple fixes | CI |
| Normal | Ordinary features | CI and an independent Claude session |
| High | Security, approval, executor, or merge rules, in code or in documents | CI, an independent Claude session, and a Codex read-only review |

- When the grade is unclear, the higher grade applies.
- Each review result names the reviewer, the reviewed commit, and the outcome.
  A later commit is reviewed again to the extent of what it changed.
- A review that did not run is reported as not run. It is never recorded as
  passed.
- Codex reviews use the Product Owner's existing subscription in a read-only
  sandbox. Paid API access is not used without separate approval, and API keys
  are removed from the environment of the review process.

## Stop and Ask

Claude stops and asks the Product Owner when:

- work would leave the approved plan or change the technology stack;
- a cost, paid service, secret key, or production account is needed;
- the branch or commit differs from the approved one;
- a large deletion or a protected path is involved;
- a verification failure cannot be resolved; or
- a merge, release, or deployment is the next step.

## Development Process

1. Claude confirms that local and remote `develop` match and the working tree
   is clean, then creates one `agent/*` branch for the Sprint.
2. Claude implements the approved scope with tests and runs the full suite.
3. Claude checks the outgoing commits for secrets before every push, because
   the repository is public and a push publishes immediately.
4. Claude opens a pull request targeting `develop`.
5. The reviews for the risk grade run, and confirmed findings are fixed.
6. Claude reports the result and stops.
7. After the Product Owner approves that exact pull request and commit, Claude
   rechecks the head commit and CI, merges with a Merge Commit, and
   synchronizes local `develop`. Branch deletion needs its own approval.

The previous Chat, Work, Codex, and PowerShell stages are retired. The merge
script still carries switches named after them; see
`docs/standards/POWERSHELL_MERGE_AUTOMATION_STANDARD_v1.md`.

## Historical AFDE-1 Scope

AFDE-1 implemented the local foundation only.

- Create task JSON
- Create workspace folders
- Save mock execution artifact
- Report provider configuration status
- Prepare Git commit command list

## Historical AFDE-1 Completion Criteria

AFDE-1 was complete when:

- `pytest tests/test_afde.py` passed
- `python -m afde.cli providers` worked
- `python -m afde.cli run-mock ...` created a report artifact

## Git Rule

- New work uses one `agent/*` branch per Sprint, based on synchronized
  `develop`. `feature/*` remains recognized for earlier branches.
- Pull requests target `develop`. Merge Commit is the only merge strategy.
- `main`, force push, and rebasing published commits are out of bounds.
- Merge is never automatic. The Product Owner approves each one explicitly.

These rules govern development of this repository. Inside the product, a push
requested by an AI worker always waits for user approval; see
`docs/standards/APPROVAL_GUARDIAN_V2_POLICY.md`.
