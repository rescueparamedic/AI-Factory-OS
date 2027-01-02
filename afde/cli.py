# -*- coding: utf-8 -*-
"""AFDE CLI."""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
import math
from pathlib import Path
import sys

from approval_guardian import ApprovalGuardian, ApprovalRequest
from sprint_auto_runner import SprintAutoRunner
from real_worker_runtime import (
    CodexAutomationBridge, LiveDashboardController, RealWorkerRuntime,
    RuntimeDashboard, RuntimeDashboardWebServer, RuntimeHistoryStore,
    TerminalLiveDashboardRenderer,
)
from real_worker_runtime.runtime_history import (
    history_csv, RuntimeHistoryInvalid, SESSION_ID_PATTERN,
)
from real_worker_runtime.errors import RuntimeErrorBase, RuntimeSessionError
from real_worker_runtime.openai_probe import OpenAIResponsesProbe
from real_worker_runtime.raw_openai_probe import RawOpenAIResponsesProbe
from real_worker_runtime.http_boundary_probe import HTTPBoundaryDiagnostic
from .environment_checker import EnvironmentChecker
from .execution import (
    BetaEvidenceReadError, BetaExecutionInputError, BetaExecutionService,
)
from .provider_manager import ProviderManager
from .real_ai_worker_bootstrap import RealAIWorkerBootstrap
from .task_runner import TaskRunner
from .operator import OperatorError, OperatorService
from .operator.presenter import (
    render_json as render_operator_json,
    render_preflight, render_result, safe_text,
)
from .planner import PlanNotFoundError, PlannerService


def _print_json(data):
    print(json.dumps(data, ensure_ascii=False, indent=2))


def cmd_providers(args):
    _print_json(ProviderManager().as_dicts())


def cmd_git_status(args):
    # lightweight status helper; avoids hard dependency on previous GitManager implementation details
    import subprocess
    result = subprocess.run(["git", "status", "--short"], capture_output=True, text=True)
    _print_json({"status": "success" if result.returncode == 0 else "failed", "output": result.stdout.strip(), "error": result.stderr.strip()})


def cmd_run_mock(args):
    runner = TaskRunner()
    result = runner.run_mock(title=args.title, request=args.request)
    _print_json(result)


def cmd_env_check(args):
    checker = EnvironmentChecker()
    report = checker.run_all()
    path = checker.save_report()
    report["report_path"] = str(path)
    _print_json(report)


def cmd_bootstrap_worker(args):
    result = RealAIWorkerBootstrap().run()
    _print_json(result)


def cmd_approval_check(args):
    request = ApprovalRequest(
        command=args.exec_command,
        cwd=str(Path.cwd()),
        actor=args.actor,
        task_id=args.task_id,
        branch=args.branch,
        environment=args.environment,
    )
    result = ApprovalGuardian(Path.cwd()).evaluate(request)
    _print_json(asdict(result))


def _runner_summary(run):
    current = None
    if 0 <= run.current_step_index < len(run.step_results):
        current = asdict(run.step_results[run.current_step_index])
    return {
        "run_id": run.run_id,
        "sprint_id": run.sprint_id,
        "status": run.status,
        "branch": run.branch,
        "current_step_index": run.current_step_index,
        "current_step": current,
        "last_error": run.last_error,
        "pending_approval": run.pending_approval,
        "completed_at": run.completed_at,
    }


def _print_runner(data, json_output=False):
    if json_output:
        _print_json(data)
        return
    print("\n=== Sprint Auto Runner ===")
    for key in ("run_id", "sprint_id", "status", "branch", "current_step_index", "last_error"):
        if key in data:
            print(f"{key:20}: {data.get(key, '')}")
    if data.get("pending_approval"):
        pending = data["pending_approval"]
        print("\nApproval required")
        for key in ("step_id", "redacted_command", "rule_id", "reason"):
            print(f"{key:20}: {pending.get(key, '')}")


def cmd_sprint_validate(args):
    definition = SprintAutoRunner(Path.cwd()).validate(args.file)
    result = {
        "status": "valid",
        "sprint_id": definition.sprint_id,
        "title": definition.title,
        "version": definition.version,
        "steps": len(definition.steps),
        "fingerprint": definition.fingerprint,
    }
    _print_runner(result, args.json)


def cmd_sprint_run(args):
    runner = SprintAutoRunner(Path.cwd())
    if args.dry_run:
        result = runner.dry_run(args.file)
        _print_json(result) if args.json else _print_runner({"status": "dry_run", **result})
        if not args.json:
            for step in result["steps"]:
                print(f"- {step['step_id']} | {step['decision']} | {step['rule_id']} | {step['reason']}")
        return
    _print_runner(_runner_summary(runner.start(args.file)), args.json)


def cmd_sprint_status(args):
    _print_runner(_runner_summary(SprintAutoRunner(Path.cwd()).status(args.run_id)), args.json)


def cmd_sprint_resume(args):
    run = SprintAutoRunner(Path.cwd()).resume(
        args.run_id,
        {
            "step_id": args.approve_step,
            "decision": "approved",
            "approved_by": args.approved_by,
            "reason": args.reason,
        },
    )
    _print_runner(_runner_summary(run), args.json)


def cmd_sprint_cancel(args):
    run = SprintAutoRunner(Path.cwd()).cancel(args.run_id, actor=args.actor)
    _print_runner(_runner_summary(run), args.json)

def cmd_factory_demo(args):
    session=RealWorkerRuntime(Path.cwd()).run(args.request,args.provider,not args.no_live,args.include_approval_demo,args.max_revisions,args.model,args.allow_live_api,enable_controlled_execution=args.enable_controlled_execution)
    data=session.to_dict()
    if args.json: _print_json(data)
    else:
        print("\n=== Demo Complete ===")
        print(f"Session ID : {session.session_id}\nStatus     : {session.status}\nMessages   : {len(session.messages)}\nProgress   : {session.progress}%")
        print("Artifacts:")
        for item in session.artifacts: print(f"- {item['type']}: {item['path']}")
        if session.pending_approval and session.status == "waiting_approval":
            print(f"Approval required: {session.pending_approval['approval_request_id']}")
            print(f"Action: {session.pending_approval.get('safe_action_summary', '')}")
            print(f"Reason: {session.pending_approval.get('guardian_reason', '')}")
            print(f"Next: {session.pending_approval.get('next_action', '')}")


def cmd_execute(args):
    result = BetaExecutionService(args.workspace).execute(
        args.request, args.provider, model=args.model,
        allow_live_api=args.allow_live_api,
    )
    data = result.to_dict()
    cause, next_action = _beta_execution_guidance(result, args.workspace)
    if result.error:
        data["cause"] = cause
        data["next_action"] = next_action
    if args.json:
        _print_json(data)
    else:
        print("AI Factory OS - Beta Execution")
        print(f"Execution ID: {result.execution_id}")
        print(f"Session ID: {result.session_id}")
        print(f"Status: {result.status}")
        print(f"Stage: {result.stage}")
        print(f"Provider: {result.provider}")
        print(f"Model: {result.model or 'default'}")
        print(f"Worker: {result.worker_id}")
        print(f"Evidence: {result.evidence_path or 'unavailable'}")
        if result.error:
            print(f"Error: {result.error['message']}")
            print(f"Cause: {cause}")
            print(f"Next action: {next_action}")
        else:
            print("Result: Execution completed with persisted Runtime evidence.")
    return result.exit_code


def _beta_execution_guidance(result, workspace):
    if not result.error:
        return "", ""
    category = str(result.error.get("category") or "runtime_failure")
    if category == "invalid_input":
        return ("The request or provider selection is invalid.",
                "Run python -m afde.cli execute --help and correct the request.")
    if category == "provider_configuration":
        return ("The selected provider is not configured for this execution.",
                "Run python -m afde.cli providers and verify the provider configuration.")
    if category == "evidence_persistence":
        return ("Runtime could not persist the execution evidence.",
                "Verify workspace write access before running execute again.")
    cause = f"Runtime failed during {result.stage} ({category})."
    next_action = (
        "Inspect evidence: python -m afde.cli execution-evidence "
        f"--session-id {result.session_id} --workspace \"{Path(workspace).resolve()}\""
    )
    return cause, next_action


def cmd_execution_evidence(args):
    try:
        evidence = BetaExecutionService(args.workspace).evidence(args.session_id)
    except (BetaExecutionInputError, FileNotFoundError,
            BetaEvidenceReadError, OSError) as exc:
        return _execution_evidence_failure(args, exc)
    if args.json:
        _print_json(evidence)
        return 0
    _render_execution_evidence(evidence, args.session_id)
    return 0


def _render_execution_evidence(evidence, session_id):
    provider = evidence.get('provider')
    provider = provider if isinstance(provider, dict) else {}
    error = evidence.get('error')
    error = error if isinstance(error, dict) else {}
    duration = evidence.get('duration_ms')
    duration_text = (
        f'{duration} ms'
        if isinstance(duration, (int, float)) and not isinstance(duration, bool)
        else 'unavailable'
    )
    retryable = error.get('retryable')
    retryable_text = (
        str(retryable).lower() if isinstance(retryable, bool) else 'false'
    )
    print('AI Factory OS - Beta Execution Evidence')
    for label, value in (
        ('Execution ID', evidence.get('execution_id')),
        ('Session ID', evidence.get('session_id') or session_id),
        ('Request ID', evidence.get('request_id')),
        ('Status', evidence.get('execution_status')),
        ('Stage', evidence.get('stage')),
        ('Provider', provider.get('name')),
        ('Model', provider.get('model')),
        ('Execution mode', provider.get('execution_mode')),
        ('Started at', evidence.get('started_at')),
        ('Completed at', evidence.get('completed_at')),
        ('Duration', duration_text),
        ('Error code', error.get('code') or 'none'),
        ('Error category', error.get('category') or 'none'),
        ('Error message', error.get('message') or 'none'),
        ('Error retryable', retryable_text),
        ('Evidence', _execution_evidence_relative_path(session_id)),
    ):
        print(f'{label}: {safe_text(value) or "unavailable"}')


def _execution_evidence_failure(args, error):
    session_id = safe_text(getattr(args, 'session_id', ''))[:128] or None
    if isinstance(error, BetaExecutionInputError):
        code = 2
        message = 'Invalid Beta execution session ID or Evidence path.'
        cause = 'The requested Evidence location failed input or containment checks.'
        next_action = 'Run python -m afde.cli execution-evidence --help.'
    elif isinstance(error, FileNotFoundError):
        code = 4
        message = 'Beta execution Evidence was not found.'
        cause = 'No execution_evidence.json exists for the supplied session ID.'
        next_action = 'Verify the session ID and workspace, then run the command again.'
    else:
        code = 5
        message = 'Beta execution Evidence could not be read.'
        cause = 'The Evidence file is unreadable, corrupt, or structurally invalid.'
        next_action = 'Do not overwrite it; verify file access and JSON integrity.'
    evidence_path = (
        _execution_evidence_relative_path(session_id)
        if session_id and SESSION_ID_PATTERN.fullmatch(session_id)
        else 'unavailable'
    )
    data = {
        'status': 'failed', 'session_id': session_id, 'approval_id': None,
        'error': message, 'cause': cause, 'next_action': next_action,
        'evidence': evidence_path,
    }
    return _render_runtime_failure(data, code, args.json)


def _execution_evidence_relative_path(session_id):
    return str(
        Path('data') / 'runtime_sessions' / str(session_id)
        / 'execution_evidence.json'
    )

def cmd_openai_probe(args):
    probe=OpenAIResponsesProbe(model=args.model,allow_live_api=args.allow_live_api)
    result=probe.run_many() if args.probe=="all" else probe.run(args.probe)
    _print_json(result)

def cmd_openai_raw_probe(args):
    result=RawOpenAIResponsesProbe(model=args.model,allow_live_api=args.allow_live_api,timeout_seconds=args.timeout).run()
    _print_json(result)

def cmd_openai_http_boundary(args):
    result=HTTPBoundaryDiagnostic(model=args.model,include_post=args.include_post,include_curl_post=args.include_curl_post,include_curl_error_details=args.include_curl_error_details,allow_live_api=args.allow_live_api,timeout_seconds=args.timeout).run()
    _print_json(result)

def _runtime_failure(args, error, *, command, json_output):
    session_id = safe_text(getattr(args, "session_id", ""))[:128] or None
    approval_id = safe_text(getattr(args, "id", ""))[:128] or None
    workspace = Path(getattr(args, "workspace", ".")).expanduser().resolve()
    evidence = (
        str(Path("data") / "runtime_sessions" / session_id)
        if session_id and SESSION_ID_PATTERN.fullmatch(session_id)
        else "unavailable"
    )
    code, message, cause, next_action = _runtime_failure_details(
        error, command, session_id, approval_id, workspace,
    )
    data = {
        "status": "failed", "session_id": session_id,
        "approval_id": approval_id, "error": message,
        "cause": cause, "next_action": next_action, "evidence": evidence,
    }
    return _render_runtime_failure(data, code, json_output)


def _render_runtime_failure(data, code, json_output):
    if json_output:
        _print_json(data)
        return code
    return _render_runtime_failure_text(data, code)


def _render_runtime_failure_text(data, code):
    labels = {
        "status": "Status", "session_id": "Session ID", "error": "Error",
        "approval_id": "Approval ID", "cause": "Cause",
        "next_action": "Next action", "evidence": "Evidence",
    }
    for key, label in labels.items():
        if data[key]:
            print(f"{label}: {data[key]}")
    return code


def _runtime_failure_details(error, command, session_id, approval_id, workspace):
    if (command.startswith("approval-")
            and "unknown approval" in safe_text(error).lower()):
        next_action = (
            "Verify the approval ID, then run: python -m afde.cli "
            f"approval-show --id {approval_id or 'APR-...'}"
        )
        return (4, "Runtime approval was not found.",
                "No approval exists for the supplied approval ID.", next_action)
    if isinstance(error, FileNotFoundError):
        if command.startswith("approval-"):
            next_action = (
                "Verify the approval ID, then run: python -m afde.cli "
                f"approval-show --id {approval_id or 'APR-...'}"
            )
            return (4, "Runtime approval was not found.",
                    "No approval exists for the supplied approval ID.", next_action)
        next_action = (
            "Verify the session ID, then run: python -m afde.cli "
            f'runtime-history --session-id {session_id or "RWS-..."} '
            f'--workspace "{workspace}"'
        )
        session_file = workspace / "data" / "runtime_sessions" / str(session_id) / "session.json"
        if session_file.is_file():
            return (5, "Runtime result was not found.",
                    "The session exists, but the requested result or evidence is unavailable.",
                    next_action)
        return (4, "Runtime session was not found.",
                "No session exists for the supplied session ID.", next_action)
    if isinstance(error, json.JSONDecodeError):
        return (5, "Runtime evidence could not be read.",
                "The persisted Runtime data is not valid JSON.",
                "Inspect Runtime history and the evidence path; do not overwrite the persisted session.")
    if isinstance(error, (RuntimeHistoryInvalid, ValueError)):
        cause = safe_text(error) or "The supplied Runtime arguments are invalid."
        next_action = f"Run python -m afde.cli {command} --help and correct the request."
        return 2, "Runtime request is invalid.", cause, next_action
    if isinstance(error, RuntimeErrorBase):
        cause = safe_text(error) or "The Runtime rejected the requested operation."
        next_action = (
            "Inspect the session with: python -m afde.cli runtime-status "
            f"--session-id {session_id or 'RWS-...'}"
        )
        return 5, "Runtime operation failed.", cause, next_action
    return (5, "Runtime evidence could not be read.",
            safe_text(error) or "The persisted Runtime data is unavailable.",
            "Verify workspace access and inspect the evidence path.")


def cmd_approval_show(args):
    try:
        _print_json(RealWorkerRuntime(Path.cwd()).approval_show(args.id))
    except (FileNotFoundError, ValueError, RuntimeSessionError, OSError, json.JSONDecodeError) as exc:
        return _runtime_failure(args, exc, command="approval-show", json_output=True)
    return


def cmd_approval_approve(args):
    try:
        value = RealWorkerRuntime(Path.cwd()).approval_approve(args.id).to_dict()
        _print_json(value)
    except (FileNotFoundError, ValueError, RuntimeSessionError, OSError, json.JSONDecodeError) as exc:
        return _runtime_failure(args, exc, command="approval-approve", json_output=True)
    return


def cmd_approval_reject(args):
    try:
        _print_json(RealWorkerRuntime(Path.cwd()).approval_reject(args.id))
    except (FileNotFoundError, ValueError, RuntimeSessionError, OSError, json.JSONDecodeError) as exc:
        return _runtime_failure(args, exc, command="approval-reject", json_output=True)
    return


def cmd_runtime_status(args):
    try:
        RuntimeHistoryStore(args.workspace).events(args.session_id, limit=1)
        _print_json(RealWorkerRuntime(args.workspace).status(args.session_id))
    except (FileNotFoundError, ValueError, RuntimeSessionError, OSError, json.JSONDecodeError) as exc:
        return _runtime_failure(args, exc, command="runtime-status", json_output=True)
    return


def cmd_runtime_report(args):
    try:
        RuntimeHistoryStore(args.workspace).events(args.session_id, limit=1)
        print(RealWorkerRuntime(args.workspace).report(args.session_id))
    except (FileNotFoundError, ValueError, RuntimeSessionError, OSError, json.JSONDecodeError) as exc:
        return _runtime_failure(args, exc, command="runtime-report", json_output=False)
    return


def cmd_runtime_cancel(args):
    try:
        RuntimeHistoryStore(args.workspace).events(args.session_id, limit=1)
        _print_json(RealWorkerRuntime(args.workspace).cancel(args.session_id))
    except (FileNotFoundError, ValueError, RuntimeSessionError, OSError, json.JSONDecodeError) as exc:
        return _runtime_failure(args, exc, command="runtime-cancel", json_output=True)
    return


def cmd_runtime_dashboard(args):
    try:
        dashboard = RuntimeDashboard(args.workspace)
        if args.live:
            renderer = TerminalLiveDashboardRenderer(no_clear=args.no_clear)
            controller = LiveDashboardController(
                dashboard, renderer, refresh_interval=args.refresh_interval,
                max_refreshes=args.max_refreshes, max_duration=args.max_duration,
            )
            result = controller.run(args.session_id)
            if result.interrupted:
                print('\nLive dashboard stopped.')
        elif args.json:
            _print_json(dashboard.snapshot(args.session_id))
        else:
            print(dashboard.render(args.session_id))
    except (FileNotFoundError, ValueError, RuntimeSessionError, OSError, json.JSONDecodeError) as exc:
        return _runtime_failure(
            args, exc, command="runtime-dashboard", json_output=args.json,
        )
    return


def cmd_runtime_dashboard_web(args):
    dashboard = RuntimeDashboard(Path.cwd())
    server = RuntimeDashboardWebServer(
        dashboard, args.session_id,
        host=args.host, port=args.port,
        poll_interval=args.poll_interval,
    )
    print('AFDE Web Dashboard: {}'.format(server.url))
    print('Read-only localhost server. Press Ctrl+C to exit.')
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\nWeb dashboard stopped.')
    finally:
        server.close()


def _history_filters(args):
    return {
        'event_type': args.event_type,
        'actor': args.actor,
        'status': args.status,
        'worker_id': args.worker_id,
        'since': args.since,
        'until': args.until,
        'limit': args.limit,
    }


def _print_history_events(events):
    if not events:
        print('No runtime history events')
        return
    for item in events:
        print(
            '{timestamp} | {event_type} | actor={actor} | status={status} | '
            'worker={worker}'.format(
                timestamp=item.get('timestamp', 'unavailable'),
                event_type=item.get('event_type', 'RUNTIME_EVENT'),
                actor=item.get('actor', 'runtime'),
                status=item.get('status', 'recorded'),
                worker=item.get('worker_id') or '-',
            )
        )


def cmd_runtime_history(args):
    try:
        summary = RuntimeHistoryStore(args.workspace).summary(
            args.session_id, **_history_filters(args),
        )
    except (FileNotFoundError, RuntimeHistoryInvalid, OSError, json.JSONDecodeError) as exc:
        return _runtime_failure(
            args, exc, command="runtime-history", json_output=args.json,
        )
    if args.json:
        _print_json(summary)
        return
    print('AI Factory OS - Runtime History')
    print('Session: {}'.format(summary['session_id']))
    print('Events: {} | Errors: {}'.format(
        summary['event_count'], summary['error_event_count'],
    ))
    print('Range: {} -> {}'.format(
        summary['first_event_at'], summary['last_event_at'],
    ))
    _print_history_events(summary['events'])
    return


def cmd_runtime_events(args):
    try:
        events = RuntimeHistoryStore(args.workspace).events(
            args.session_id, **_history_filters(args),
        )
    except (FileNotFoundError, RuntimeHistoryInvalid, OSError, json.JSONDecodeError) as exc:
        return _runtime_failure(
            args, exc, command="runtime-events", json_output=args.json,
        )
    if args.json:
        _print_json({
            'session_id': args.session_id,
            'events': events,
            'event_count': len(events),
            'read_only': True,
        })
        return
    _print_history_events(events)
    return


def cmd_runtime_export(args):
    try:
        summary = RuntimeHistoryStore(args.workspace).summary(
            args.session_id, **_history_filters(args),
        )
    except (FileNotFoundError, RuntimeHistoryInvalid, OSError, json.JSONDecodeError) as exc:
        return _runtime_failure(
            args, exc, command="runtime-export", json_output=args.format == "json",
        )
    if args.format == 'csv':
        print(history_csv(summary), end='')
    else:
        _print_json(summary)
    return


def _print_operator(value, json_output=False):
    text = render_operator_json(value) if json_output else render_result(value)
    encoding = sys.stdout.encoding or "utf-8"
    try:
        text.encode(encoding)
    except UnicodeEncodeError:
        # A file name from a worker must not stop the result from being shown.
        text = (
            json.dumps(value.to_dict(), indent=2) if json_output
            else text.encode(encoding, "backslashreplace").decode(encoding)
        )
    print(text)


def _operator_failure(args, error):
    status = "blocked" if error.exit_code == 3 else "failed"
    data = {
        "status": status,
        "session_id": getattr(args, "session_id", None),
        "request": safe_text(getattr(args, "request", "")),
        "provider": getattr(args, "provider", "mock"),
        "approval_id": getattr(args, "approval_id", None),
        "summary": safe_text(error),
        "next_action": "",
        "evidence": [],
        "dashboard_hint": "",
        "history_hint": "",
    }
    if getattr(args, "json", False):
        _print_json(data)
    else:
        print("Operator command failed: {}".format(data["summary"]))
    return error.exit_code


def cmd_operator_preflight(args):
    value = OperatorService(args.workspace).preflight(
        args.provider, args.allow_live_api,
    )
    print(render_operator_json(value) if args.json else render_preflight(value))
    return 3 if value.blocking else 0


def cmd_operator_run(args):
    try:
        value = OperatorService(args.workspace).run(
            args.request, args.provider, allow_live_api=args.allow_live_api,
            model=args.model,
        )
    except OperatorError as exc:
        return _operator_failure(args, exc)
    _print_operator(value, args.json)
    return 5 if value.status == "failed" else 0


def cmd_operator_status(args):
    try:
        value = OperatorService(args.workspace).status(args.session_id)
    except OperatorError as exc:
        return _operator_failure(args, exc)
    _print_operator(value, args.json)
    return 0


def cmd_operator_approve(args):
    try:
        value = OperatorService(args.workspace).approve(
            args.session_id, args.approval_id,
        )
    except OperatorError as exc:
        return _operator_failure(args, exc)
    _print_operator(value, args.json)
    return 0


def cmd_operator_reject(args):
    try:
        value = OperatorService(args.workspace).reject(
            args.session_id, args.approval_id, args.reason,
        )
    except OperatorError as exc:
        return _operator_failure(args, exc)
    _print_operator(value, args.json)
    return 0


def cmd_operator_resume(args):
    try:
        value = OperatorService(args.workspace).resume(args.session_id)
    except OperatorError as exc:
        return _operator_failure(args, exc)
    _print_operator(value, args.json)
    return 5 if value.status == "failed" else 0


def _print_plan(plan, json_output=False):
    if json_output:
        _print_json(plan.to_dict())
        return
    print("AI Factory OS - Execution Plan")
    print(f"Plan ID: {plan.plan_id}")
    print(f"Goal: {plan.goal}")
    print(f"Status: {plan.status}")
    print(f"Created: {plan.created_at}")
    print("Tasks:")
    for task in plan.tasks:
        dependencies = ", ".join(task.depends_on) or "none"
        print(
            f"- {task.task_id} | {task.title} | priority={task.priority} | "
            f"status={task.status} | depends_on={dependencies}"
        )


def cmd_plan_create(args):
    try:
        plan = PlannerService(args.workspace).create_plan(args.goal)
    except ValueError as exc:
        if args.json:
            _print_json({"status": "invalid", "error": str(exc)})
        else:
            print(f"Execution plan invalid: {exc}")
        return 2
    _print_plan(plan, args.json)
    return 0


def cmd_plan_show(args):
    try:
        plan = PlannerService(args.workspace).show_plan(args.plan_id)
    except PlanNotFoundError as exc:
        if args.json:
            _print_json({"status": "not_found", "error": str(exc)})
        else:
            print(str(exc))
        return 4
    except ValueError as exc:
        if args.json:
            _print_json({"status": "invalid", "error": str(exc)})
        else:
            print(str(exc))
        return 2
    _print_plan(plan, args.json)
    return 0


def _positive_float(value):
    try:
        number = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError('value must be a positive number') from exc
    if number <= 0 or not math.isfinite(number):
        raise argparse.ArgumentTypeError('value must be a positive number')
    return number


def _positive_int(value):
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError('value must be a positive integer') from exc
    if number <= 0:
        raise argparse.ArgumentTypeError('value must be a positive integer')
    return number


def cmd_tool_action_demo(args):
    session = RealWorkerRuntime(Path.cwd()).run(
        f"[tool-action-{args.path}] AFDE-3.2 structured action demo",
        provider="mock", live=False, enable_controlled_execution=True,
    )
    _print_json({
        "session_id": session.session_id, "status": session.status,
        "pending_approval": session.pending_approval,
        "execution_verification": session.execution_verification,
    })


def cmd_tool_action_status(args):
    _print_json(CodexAutomationBridge(Path.cwd()).status(args.action_id))


def build_parser():
    parser = argparse.ArgumentParser(prog="afde", description="AI Factory Development Environment CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("providers", help="List AI provider status")
    p.set_defaults(func=cmd_providers)

    p = sub.add_parser("git-status", help="Show git short status")
    p.set_defaults(func=cmd_git_status)

    p = sub.add_parser("run-mock", help="Run AFDE mock pipeline")
    p.add_argument("--title", required=True)
    p.add_argument("--request", required=True)
    p.set_defaults(func=cmd_run_mock)

    p = sub.add_parser("env-check", help="Check local development environment")
    p.set_defaults(func=cmd_env_check)

    p = sub.add_parser("bootstrap-worker", help="Create Real AI Worker bootstrap manifest")
    p.set_defaults(func=cmd_bootstrap_worker)

    p = sub.add_parser("approval-check", help="Classify a command with Approval Guardian v2")
    p.add_argument("--command", dest="exec_command", required=True)
    p.add_argument("--actor", default="afde-cli")
    p.add_argument("--task-id", default=None)
    p.add_argument("--branch", default=None)
    p.add_argument("--environment", default="dev")
    p.set_defaults(func=cmd_approval_check)

    p = sub.add_parser("sprint-validate", help="Validate a Sprint Auto Runner JSON definition")
    p.add_argument("--file", required=True)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_sprint_validate)

    p = sub.add_parser("sprint-run", help="Run an approval-guarded Sprint definition")
    p.add_argument("--file", required=True)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_sprint_run)

    p = sub.add_parser("sprint-status", help="Show persisted Sprint run state")
    p.add_argument("--run-id", required=True)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_sprint_status)

    p = sub.add_parser("sprint-resume", help="Resume the currently waiting Sprint step")
    p.add_argument("--run-id", required=True)
    p.add_argument("--approve-step", required=True)
    p.add_argument("--approved-by", default="user")
    p.add_argument("--reason", default="Approved by user")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_sprint_resume)

    p = sub.add_parser("sprint-cancel", help="Cancel a non-terminal Sprint run")
    p.add_argument("--run-id", required=True)
    p.add_argument("--actor", default="user")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_sprint_cancel)

    p=sub.add_parser("factory-demo",help="Run the Real AI Worker Runtime demo")
    p.add_argument("--request",required=True); p.add_argument("--provider",default="mock",choices=["mock","openai","gemini"]); p.add_argument("--model"); p.add_argument("--allow-live-api",action="store_true",help="Explicitly allow paid external API calls"); p.add_argument("--enable-controlled-execution",action="store_true",help="Enable bounded approved local execution proposals"); p.add_argument("--json",action="store_true"); p.add_argument("--no-live",action="store_true"); p.add_argument("--include-approval-demo",action="store_true"); p.add_argument("--max-revisions",type=int,default=1,choices=range(0,4)); p.set_defaults(func=cmd_factory_demo)
    p = sub.add_parser(
        "execute", help="Run the official AFDE-4.0 Beta execution path",
    )
    p.add_argument("--request", required=True)
    p.add_argument("--provider", default="mock")
    p.add_argument("--model")
    p.add_argument("--allow-live-api", action="store_true")
    p.add_argument("--workspace", default=".")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_execute)
    p = sub.add_parser(
        'execution-evidence',
        help='Inspect one persisted Beta execution Evidence document',
    )
    p.add_argument('--session-id', required=True)
    p.add_argument('--workspace', default='.')
    p.add_argument('--json', action='store_true')
    p.set_defaults(func=cmd_execution_evidence)
    p=sub.add_parser("openai-probe",help="Run a minimal opt-in OpenAI Responses API probe")
    p.add_argument("--probe",required=True,choices=["A","B","C","all"]); p.add_argument("--model"); p.add_argument("--allow-live-api",action="store_true",help="Explicitly allow one or more paid probe calls"); p.set_defaults(func=cmd_openai_probe)
    p=sub.add_parser("openai-raw-probe",help="Run an SDK-free opt-in raw HTTPS Responses probe")
    p.add_argument("--model",required=True); p.add_argument("--timeout",type=float,default=60.0); p.add_argument("--allow-live-api",action="store_true",help="Explicitly allow one paid raw HTTPS call"); p.set_defaults(func=cmd_openai_raw_probe)
    p=sub.add_parser("openai-http-boundary",help="Diagnose DNS, TLS, HEAD clients, and optional one-time POST")
    p.add_argument("--model",default="gpt-4.1-mini"); p.add_argument("--timeout",type=float,default=15.0); p.add_argument("--include-post",action="store_true"); p.add_argument("--include-curl-post",action="store_true",help="Include one minimal curl.exe POST (also requires --allow-live-api)"); p.add_argument("--include-curl-error-details",action="store_true",help="Allowlist JSON error fields from the curl POST response"); p.add_argument("--allow-live-api",action="store_true",help="Required with either POST option"); p.set_defaults(func=cmd_openai_http_boundary)
    p=sub.add_parser("approval-show",help="Show one exact pending runtime approval"); p.add_argument("--id",required=True); p.set_defaults(func=cmd_approval_show)
    p=sub.add_parser("approval-approve",help="Approve and resume one exact pending runtime action"); p.add_argument("--id",required=True); p.set_defaults(func=cmd_approval_approve)
    p=sub.add_parser("approval-reject",help="Reject one exact pending runtime action"); p.add_argument("--id",required=True); p.set_defaults(func=cmd_approval_reject)
    p=sub.add_parser("runtime-status"); p.add_argument("--session-id",required=True); p.add_argument("--workspace",default="."); p.set_defaults(func=cmd_runtime_status)
    p=sub.add_parser("runtime-report"); p.add_argument("--session-id",required=True); p.add_argument("--workspace",default="."); p.set_defaults(func=cmd_runtime_report)
    p=sub.add_parser("runtime-cancel"); p.add_argument("--session-id",required=True); p.add_argument("--workspace",default="."); p.set_defaults(func=cmd_runtime_cancel)
    p=sub.add_parser("tool-action-demo",help="Run the deterministic AFDE-3.2 structured action demo"); p.add_argument("--path",choices=["auto","ask","deny"],default="auto"); p.set_defaults(func=cmd_tool_action_demo)
    p=sub.add_parser("tool-action-status",help="Show persisted evidence for one structured action"); p.add_argument("--action-id",required=True); p.set_defaults(func=cmd_tool_action_status)

    p = sub.add_parser('runtime-dashboard', help='Show the persisted Runtime Dashboard')
    p.add_argument('--session-id', required=True)
    p.add_argument('--workspace', default='.')
    p.add_argument('--json', action='store_true')
    p.add_argument('--live', action='store_true')
    p.add_argument('--refresh-interval', type=_positive_float, default=1.0)
    p.add_argument('--max-refreshes', type=_positive_int)
    p.add_argument('--max-duration', type=_positive_float)
    p.add_argument('--no-clear', action='store_true')
    p.set_defaults(func=cmd_runtime_dashboard)

    p = sub.add_parser(
        'runtime-dashboard-web',
        help='Serve the read-only Runtime Dashboard on localhost',
    )
    p.add_argument('--session-id', required=True)
    p.add_argument('--host', default='127.0.0.1', choices=['127.0.0.1', 'localhost'])
    p.add_argument('--port', type=int, default=8765)
    p.add_argument('--poll-interval', type=_positive_float, default=1.0)
    p.set_defaults(func=cmd_runtime_dashboard_web)

    for command, help_text, function in (
        ('runtime-history', 'Show a runtime session history summary', cmd_runtime_history),
        ('runtime-events', 'List filtered runtime history events', cmd_runtime_events),
        ('runtime-export', 'Export runtime history to stdout', cmd_runtime_export),
    ):
        p = sub.add_parser(command, help=help_text)
        p.add_argument('--session-id', required=True)
        p.add_argument('--workspace', default='.')
        p.add_argument('--event-type', action='append')
        p.add_argument('--actor')
        p.add_argument('--status')
        p.add_argument('--worker-id')
        p.add_argument('--since')
        p.add_argument('--until')
        p.add_argument('--limit', type=_positive_int)
        if command == 'runtime-export':
            p.add_argument('--format', choices=['json', 'csv'], default='json')
        else:
            p.add_argument('--json', action='store_true')
        p.set_defaults(func=function)

    p = sub.add_parser(
        'operator-preflight', help='Check guided operator workflow readiness',
    )
    p.add_argument('--provider', default='mock')
    p.add_argument('--workspace', default='.')
    p.add_argument('--allow-live-api', action='store_true')
    p.add_argument('--json', action='store_true')
    p.set_defaults(func=cmd_operator_preflight)

    p = sub.add_parser('operator-run', help='Start a guided operator workflow')
    p.add_argument('--request', required=True)
    p.add_argument('--provider', default='mock')
    p.add_argument('--workspace', default='.')
    p.add_argument('--model')
    p.add_argument('--allow-live-api', action='store_true')
    p.add_argument('--json', action='store_true')
    p.set_defaults(func=cmd_operator_run)

    for command, help_text, function in (
        ('operator-status', 'Show one operator workflow session', cmd_operator_status),
        ('operator-resume', 'Resume one approved operator workflow', cmd_operator_resume),
    ):
        p = sub.add_parser(command, help=help_text)
        p.add_argument('--session-id', required=True)
        p.add_argument('--workspace', default='.')
        p.add_argument('--json', action='store_true')
        p.set_defaults(func=function)

    p = sub.add_parser('operator-approve', help='Approve one exact workflow action')
    p.add_argument('--session-id', required=True)
    p.add_argument('--approval-id', required=True)
    p.add_argument('--workspace', default='.')
    p.add_argument('--json', action='store_true')
    p.set_defaults(func=cmd_operator_approve)

    p = sub.add_parser('operator-reject', help='Reject one exact workflow action')
    p.add_argument('--session-id', required=True)
    p.add_argument('--approval-id', required=True)
    p.add_argument('--reason', required=True)
    p.add_argument('--workspace', default='.')
    p.add_argument('--json', action='store_true')
    p.set_defaults(func=cmd_operator_reject)

    p = sub.add_parser('plan', help='Create or show a deterministic execution plan')
    plan_sub = p.add_subparsers(dest='plan_command', required=True)

    create = plan_sub.add_parser('create', help='Create an execution plan')
    create.add_argument('--goal', required=True)
    create.add_argument('--workspace', default='.')
    create.add_argument('--json', action='store_true')
    create.set_defaults(func=cmd_plan_create)

    show = plan_sub.add_parser('show', help='Show a persisted execution plan')
    show.add_argument('--plan-id', required=True)
    show.add_argument('--workspace', default='.')
    show.add_argument('--json', action='store_true')
    show.set_defaults(func=cmd_plan_show)

    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, 'live', False) and getattr(args, 'json', False):
        parser.error('--live cannot be combined with --json')
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
