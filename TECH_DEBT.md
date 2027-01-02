# Technical Debt

## AFDE-6.25 Truthful Session Results

- `VERIFIED` says that a test passed after the last file change, not that the
  test covers the request. QA chooses the test, and a sandbox script that only
  prints text counts as one.
- A test file or `conftest.py` runs inside the pytest process, so its code could
  change the result report. Preventing that needs an isolated process.
- A failed test whose file is moved stays open, and the session ends as failed.
  So does a test that is run by a name that changes with every run, and a renamed
  test while only a part of its file is run.
- A node id that a project changed, or that belongs to an item with its own
  `path`, can contain a folder that depends on the root folder of pytest. When two
  commands have different root folders, the repair of such a test is not
  recognized, and the session ends as failed or not verified. Leaving that folder
  out of the name was tried in review and settles these cases.
- Node ids of a project that differ only in front of the file name, such as
  `linux/x.yaml::check` and `windows/x.yaml::check`, share one name, so that one
  can settle the failure of the other.
- A project that ends the process in a session fixture, or in a hook wrapper for
  `pytest_sessionfinish` that is marked `tryfirst`, can prevent the result report.
  The session is then not verified, and a repaired failure ends as failed.
- When a `pytest_sessionfinish` hook of a project raises an error, the recording
  plugin adds lines to the traceback. The stored error output is cut at a fixed
  length, so it can then lack the error itself. The exit code stays the same.
- A test or fixture that sets `session.shouldstop` ends a run early without a
  trace. Once the failed tests of that run are repaired, the session is verified,
  although the remaining tests never ran.
- A file that could not be loaded counts as repaired for the label only when all
  of its tests that ran pass. With a permanently skipped test in it, the session
  completes but is not verified.
- If the temporary folder for test results cannot be used, or the settings of a
  project turn the recording plugin off, the tests still run but the session is
  not verified. If a test failed first, it ends as failed, also after the repair.
- When a test file raises `KeyboardInterrupt` while it is loaded, the recording
  plugin adds a warning to the output. With `filterwarnings = error`, pytest then
  ends with exit code 3 instead of 2. The run is aborted in both cases.
- When pytest-xdist runs the tests, the recording plugin sees only their node ids.
  A file outside the root folder of pytest can then be named wrongly.
- When several sessions run at the same time, a test that starts pytest on a path
  in the system temporary folder can fail, because pytest lists that folder while
  another session removes its own result folder from it.
- The saved evidence of a test run lists the name of every test that ran, so a run
  over the whole repository makes those files larger.
- When a file write needs approval, the writes listed after it are not run, also
  after the approval. The session records them as `NOT_RUN` and is not verified.
  Running them belongs with resuming approved commands. Structured actions differ:
  each one is judged and run on its own, so later ones still run.
- These cases leave a session completed but not verified: a repeated action ID, a
  failure to write evidence after a command ran, a denied structured action by
  the PM worker, and a failing test requested by the Documentation worker.
- An approved write whose content equals the current file ends the session as
  failed. Revisions start more often now, so this can appear more often.
- A session that ends at a rejected or outdated approval has a recorded reason
  but no `final_report.md`. The dashboard shows a blocked session as `Failed`.
- A command that needs approval during QA is neither offered for approval nor
  run. The session is not verified, but it can still end as completed.
- `factory-demo` prints the session status without the verification label, except
  with `--json`.
- `redact_command` does not mask a bare `sk-` key. A denied command that contains
  one is saved with it in the session and evidence files. The result views mask
  it there, but show the request text, the names of changed files, and the output
  of test runs unmasked, as before. Masking knows only common forms of secrets,
  and it also cuts some harmless names, such as `TestToken::test_x`.

## AFDE-6.24 Generated Code Execution Safety

- Tests with real code that a live provider writes into the sandbox cannot run.
  Allowing them needs an approval that shows the content and can be resumed, or
  an isolated environment. One such file also blocks the literal sandbox demos
  until it is removed.
- The approval summary for replacing an existing file names the file but does
  not show the new content. An approved change to repository code or tests can
  then run in an automatic pytest run. Resolve this before enabling a live
  provider.
- Approval Guardian on its own auto-approves every pytest command and
  `python controlled_execution/<file>.py` without reading the file. This affects
  the Sprint Auto Runner, whose steps come from a definition file, not from an
  AI worker.
- A workspace whose own pytest settings name `controlled_execution`, for example
  in `testpaths`, still loads generated files in a run over repository tests.
  This repository does not, and an AI worker cannot write those settings files
  without approval. The same applies to an existing folder link between the
  sandbox and the repository tests. An AI worker cannot create links.
- `git add` paths are checked as file names, but Git reads them as patterns, so
  `:(top)*`, `./`, or `*.txt` stages more files than the check saw. When the
  workspace is a subfolder of a larger repository, `:(top)*` includes files
  outside the workspace.
- Controlled execution removes only `OPENAI_API_KEY` from the environment of its
  commands. Other credentials set as environment variables are still passed on.

## AFDE-6.23 Governance Synchronization

Candidates for the next executor safety Sprint:

- File reads return at most the first 4,000 characters without saying that the
  content was cut, and the `GIT_DIFF` action runs only `git diff --check`, so a
  reviewer inside the product would not see the change itself.
- Output redaction does not mask JSON-style keys such as `"api_key": "..."`.
- Approval Guardian sends any command whose text contains `production`,
  `release`, or `deploy` to approval, including reads of such paths.
- The write policy in `real_worker_runtime/controlled_execution.py` and the read
  rule in `approval_guardian/rules.py` keep their own, narrower credential
  lists.
- `.gitignore` covers `.env`, `*.key`, and `*.pem`, but not other `.env`
  variants or `settings.json`.

Other open items:

- The controlled executor cannot resume an approved push. Approving one ends the
  session as failed, so the approval should not be offered until resuming works.
- Approval Guardian judges read-only commands and `git fetch` by their first
  words, so options that run or write something are auto-approved. Examples are
  `find -execdir`, `find -delete`, `rg --pre`, `git log --output`,
  `git fetch --upload-pack`, and a `git fetch` refspec that overwrites a local
  branch.
- Approval Guardian does not recognize process substitution `<( )` and `>( )` or
  a PowerShell `( )` expression. It also misses a command inside backticks that
  contain `&&`, `||`, `;`, `|`, or a line break, because the text is split before
  the backtick check.
- Approval Guardian ignores redirection, so an auto-approved command such as
  `git status > <file>` can overwrite a file.
- `git -C <path>` and `git -c <key=value>` hide the subcommand from the push
  rules, so a forced or protected push written that way asks instead of being
  denied. The Sprint Auto Runner's protected-branch check also misses
  `refs/heads/<branch>`.
- The command parser follows POSIX quoting. A shell with other rules, such as
  `cmd.exe` with single quotes, can split the same text differently. PowerShell
  also splits at Unicode spaces such as U+00A0, which Approval Guardian does not.
- `PROTECTED_BRANCHES` lists `main` and `master` but not `develop`, and
  controlled execution stages files on any branch.
- The credential rule judges names only. Backups such as `settings.json.bak` and
  names such as `tokens.json` match no name, suffix, or fragment in it and are
  still readable.
- The merge script still requires the retired Work and Chat switches. Replacing
  them with reviewed commit, reviewer, and result records is separate work, as
  is GitHub branch protection for `develop`.

## AFDE-6.18 to AFDE-6.22 Production Path

- The path from planning to the final result is not connected to the CLI,
  Desktop, or operator surfaces.
- No production `RuntimeExecutionAuthorityProvider` exists; only tests supply
  one. Live external execution is `NOT_VERIFIED`.
- `RealWorkerRuntime` and the governed production path have not converged.
- Production action planning supports one read-only action per request.

## AFDE-6.11 Production Adapter Runtime Event Stream Foundation

- The stream is synchronous and local to one instance. Subscription, publishing,
  persistence, replay, and concurrency orchestration remain excluded.

## AFDE-6.10 Production Adapter Runtime Event Collection Foundation

- Collection is one explicit synchronous call over caller-supplied events. It
  does not detect events, subscribe, publish, consume continuously, or integrate
  with Runtime/Worker lifecycle state.
- Collection timestamps and event identity uniqueness are caller-owned. No
  clock authority, identity registry, deduplication, ordering across calls,
  replay, aggregation, query, or cross-call state is provided.
- Runtime Event Stream, Runtime History, repositories, persistence, file or
  database storage, background collection, polling, metrics, telemetry,
  alerting, health projection, operational validation, production readiness,
  and M4 remain incomplete or excluded.

## AFDE-6.9 Production Adapter Runtime Observation Foundation

- Observation is an explicit synchronous call over one already completed
  `ProductionAdapterWorkerExecutionResult`; it is not wired into Runtime or
  Worker execution, lifecycle transitions, sessions, or application startup.
- Observation identity uniqueness is caller-owned. No identity registry,
  deduplication ledger, event collection, history, aggregation, monitoring,
  health projection, or background polling is implemented.
- Persistent storage, metrics, telemetry, alerting, dashboards, operational
  validation, production readiness, and M4 remain incomplete or excluded.

## AFDE-6.8 PowerShell Merge Automation Standard Foundation

- Approval switches are explicit caller assertions; cryptographic approval
  provenance, identity attestation, and durable approval records remain
  outside this operations Capability.
- Windows PowerShell 5.1 is validated locally. PowerShell 7 remains
  `NOT_VERIFIED` because that host is unavailable in the current environment.
- Cross-project reuse, non-GitHub hosting, enterprise proxy/authentication
  variants, alternate base-branch policy, and repository-specific branch
  protection combinations are not validated.
- Validation uses mocked native boundaries and parser/unit checks and never
  merges a live pull request. Operational concurrency locking and recovery
  across simultaneous operators remain future work.

## AFDE-6.7 Production Adapter Worker Execution Foundation

- The boundary is caller-invoked and is not connected to Worker Manager
  dispatch, Worker Registry selection, RealWorkerRuntime, RuntimeOrchestrator,
  sessions, scheduling, or Worker/Runtime lifecycle transitions.
- `ExecutionInput` Provider/model fields are preserved as caller metadata only;
  Provider binding, ProviderBridge use, SDK clients, network transport, and
  credential handling remain excluded.
- Execution remains synchronous and single-call. Retry, cancellation,
  background work, broader concurrency policy, operational validation,
  production readiness, and M4 remain incomplete.

## AFDE-6.6 Production Adapter Runtime Execution Foundation

- The immutable authority contract is supplied explicitly. In-process reuse is
  atomically blocked, but authority issuance, revocation, expiry, durable
  cross-process consumption persistence, and lifecycle transition ownership
  remain outside this additive boundary.
- The process-local consumed-identity ledger intentionally retains identities
  for the process lifetime; bounded retention and durable multi-process
  coordination remain deferred.
- Execution is synchronous and single-call. Cancellation, retry, timeout,
  streaming, broader execution concurrency policy, idempotency beyond authority
  single use, and background execution are not implemented.
- The boundary delegates to an explicit caller-supplied invocation target; it
  adds no Worker, Provider, transport, credential-secret access, Product, CLI,
  or Desktop integration.
- Operational validation, production readiness, and M4 remain incomplete.

## AFDE-6.5 Production Adapter Runtime Startup Integration Foundation

- The package-scoped startup boundary assembles and validates dependencies but
  intentionally does not create an Adapter instance or invocation request and
  does not call an invocation target.
- Discovery remains a one-shot metadata operation and caller-owned factories,
  readiness evidence, configuration metadata, and targets are not globally
  registered, automatically discovered, ranked, or refreshed.
- Availability and credential readiness remain declared metadata and caller
  evidence; they are not health, reachability, authorization, or operational
  validation.
- Runtime session/lifecycle integration, background services, Worker,
  Provider, Product, CLI, Desktop, credential secrets, SDK/network, retry,
  timeout, streaming, production readiness, and M4 remain incomplete.

## AFDE-6.4 Production Adapter Invocation Contract Foundation

- Invocation exchanges only safe opaque metadata references. It does not
  define Provider request/response payloads, transport, streaming, retry,
  timeout, cancellation, or execution semantics.
- Targets are supplied explicitly per call. Automatic discovery, ranking,
  fallback, mutable registration, service location, and hot reload are absent.
- Required-credential adapters remain constrained by the existing
  non-executable Execution Path and Runtime Projection prerequisite behavior;
  this Sprint does not couple readiness to Runtime Integration.
- Provider clients, network, credential secrets, health probes, Worker
  dispatch, Runtime startup/lifecycle/session, Product, CLI, Desktop,
  operational validation, production readiness, and M4 remain incomplete.

## AFDE-6.3 Production Adapter Creation Foundation

- Created instances are inert structural metadata contracts and cannot be
  invoked, executed, connected, started, or dispatched.
- Factories are explicitly supplied per creation service; automatic discovery,
  package installation wiring, hot reload, ranking, fallback, global instance
  storage, and service-location semantics are not implemented.
- Safe configuration and creation references do not provide environment
  resolution, credentials, Provider clients, network access, health checks, or
  operational Evidence.
- Creation readiness is not wired into existing Execution Path or Runtime
  Projection. Runtime binding, startup, lifecycle, session, Worker, Product,
  CLI, Desktop, production validation, and M4 remain incomplete.

## AFDE-6.2 Production Adapter Credential Readiness Foundation

- Readiness is an explicit caller assertion and does not establish credential
  validity, authorization, expiry, API access, reachability, Adapter health,
  operational Evidence, or production readiness.
- No credential lookup, validation, storage, encryption, masking framework,
  environment lookup, secret-store/Vault integration, OAuth, or token refresh
  is implemented.
- Readiness is not wired into existing Execution Path or Runtime Projection;
  required credential metadata continues to produce the existing prerequisite
  path regardless of a separate readiness assessment.
- Runtime lifecycle/session, Adapter binding/execution, Worker, Provider,
  Product, CLI, Desktop, operational validation, and M4 remain incomplete.

## AFDE-6.1 Production Adapter Availability Foundation

- Availability is derived only from declared `AdapterAvailability` metadata;
  it is not health, reachability, credential readiness, or operational
  Evidence.
- There is no live refresh, health check, network probe, Adapter invocation,
  credential operation, or environment-specific availability policy.
- The service is package-scoped and is not wired into Runtime startup,
  lifecycle, session, Worker, Provider, Product, CLI, or Desktop flows.
- Operational validation, production readiness, and M4 remain incomplete.

## AFDE-6.0 Production Adapter Discovery Foundation

- Discovery is an explicit one-shot metadata operation; hot reload, caching,
  change notification, filesystem scans, and namespace-package scans are not
  implemented.
- Installed entry points must expose already-constructed
  `ToolAdapterDescriptor` values. Adapter factories, binding, invocation,
  health/network probes, credentials, and Provider/Worker wiring remain
  outside the boundary.
- The static production descriptor and discovered descriptors are merged only
  through the new additive builder; existing application startup and Runtime
  lifecycle do not call discovery.
- Operational Evidence, installed third-party adapter certification,
  production readiness, and M4 validation remain incomplete.

## AFDE-5.9 Production Adapter Registration Foundation

- Only the Codex Automation Bridge has approved static production metadata;
  additional internal adapters and Providers remain unregistered.
- Registration deliberately provides no discovery, binding, instantiation,
  invocation, availability probe, credential lookup/validation/storage,
  executable downstream integration, or application-startup ownership.
- Static `available` and `compatible` classifications are governance metadata,
  not health, reachability, credential readiness, or operational Evidence.
- Operational Evidence, production-ready validation, and M4 remain incomplete.

## AFDE-5.8 Production Composition Foundation

- The production composition is intentionally non-executable; Runtime, Worker,
  Evidence, Operator, Product, CLI, Desktop, and lifecycle integration remain
  unimplemented.
- The Operational Adapter Registry has one static production registration but
  no discovery, binding, import, instantiation, invocation, availability
  validation, or credential integration.
- Knowledge Provider, Registry, and Runtime policy dependencies are still
  supplied by the caller; environment-specific application startup ownership
  remains future work.
- Registry JSON structure and references are validated, but no automated check
  compares capability field values against their Markdown registry entries.
- Operational Evidence and M4 validation remain incomplete.

## AFDE-5.7 Operational Adapter Registry Foundation

- The seven AFDE-5.x services now have explicit repeatable construction, but
  executable production composition remains unimplemented.
- Registry JSON structure and references are validated, but no automated check
  compares capability field values against their Markdown registry entries.
- Capability ID grammar is duplicated across AFDE model and validation modules
  instead of being owned by one shared definition.
- The Operational Adapter Registry foundation accepts explicit registrations,
  but additional production Adapter registrations, discovery, availability
  validation, import, instantiation, and invocation remain unimplemented.
- Worker, Evidence, and Product Assembly are not integrated with this
  non-executable composition.
- Operational Evidence and M4 validation remain incomplete.

## AFDE-3.9 Runtime History Foundation

- JSONL append is local and lightweight but has no multi-process lock,
  transaction, signature, tamper-evident chain, rotation, or retention policy.
- Legacy event IDs are deterministic read-time projections because historical
  rows predate event IDs; no migration rewrites those files.
- Canonical type/status mapping is rule-based and retains each original event
  name for audit context. A formal schema-version registry remains future work.
- History reads load one session ledger in memory. Pagination and streaming are
  deferred until retention volume justifies them.
- CLI export is stdout-only, and Dashboard history remains localhost read-only;
  server-side archives, remote history, RBAC, and multi-user access are deferred.

## AFDE-3.8 Operations Center

- Analytics is intentionally point-in-time. There is no persistent history,
  trend store, telemetry ingestion, background aggregation, or cross-host view.
- Stage inference depends on timestamps and recognizable stage signals already
  present in snapshots; missing boundaries remain unavailable.
- Bottleneck rules are deterministic heuristics, not service-level objectives
  or root-cause analysis. Threshold tuning is code/configuration work and is not
  learned from historical data.
- Only the current pending approval projection is generally available; broad
  approved/rejected timing history is not fabricated.
- JSON/CSV reports are local snapshot representations. PDF, scheduled reports,
  server-side file archives, and unrestricted downloads are deferred.
- Authentication, RBAC, TLS, remote access, production hosting, WebSocket/SSE,
  multi-user coordination, and all dashboard mutations remain deferred.

## AFDE-3.7 Interactive Operations Dashboard

- Session discovery scans local session directories and projects each snapshot;
  large retention sets need authorized pagination, caching, and indexing later.
- Search/filter/sort is in-memory and single-snapshot. There is no server-side
  query language, saved view, cross-session search, export, or analytics store.
- Detail dialogs are metadata-only and have no evidence content preview,
  download, localization, or formal assistive-technology certification.
- Section navigation is sticky but does not use an observer-driven active
  section marker; richer navigation must remain dependency-free and accessible.
- WebSocket/SSE, authentication, RBAC, TLS, remote/multi-user operation,
  production hosting, and all dashboard mutations remain unimplemented.

## AFDE-3.6 Live Web Dashboard

- Browser refresh still uses fixed-interval polling. Visibility-aware cadence,
  exponential backoff, jitter, WebSocket, and SSE transports are deferred.
- Evidence is intentionally metadata-only; safe content preview would require
  an allowlisted content policy, size limits, MIME validation, and a dedicated
  containment-tested endpoint.
- The localhost server still lacks authentication, RBAC, TLS, CSRF/session
  identity, audit identities, rate limiting, and production hardening.
- The view remains single-session. Remote access and multi-session discovery,
  authorization-aware aggregation, pagination, retention, and routing are not
  implemented.
- Browser coverage validates assets, control invariants, and Node syntax but
  does not replace a future cross-browser assistive-technology certification
  suite or visual-regression service.

## AFDE-3.5 Web Dashboard Foundation

- The server is intended only for trusted localhost use and has no
  authentication, authorization, RBAC, TLS, CSRF framework, or remote-access
  hardening.
- Browser refresh uses HTTP polling; WebSocket and SSE transports, backoff,
  visibility-aware refresh, and server-pushed deltas are deferred.
- One server instance is bound to one runtime session. Session discovery,
  multi-session routing, aggregation, pagination, and retention are deferred.
- Static assets are served from the source tree without bundling,
  fingerprinting, compression, localization, or accessibility certification.
- The standard-library HTTP server has no production process manager,
  observability pipeline, rate limiting, request IDs, or graceful drain API.

## AFDE-3.4 Live Terminal Dashboard

- Polling reads local JSON files without filesystem notifications, locking,
  transactional snapshots, or cross-process consistency guarantees.
- ANSI clearing depends on TTY and terminal capability detection; unsupported
  Windows terminals and redirected output use append-only no-clear frames.
- Lifecycle-derived progress is deterministic but coarse and may move backward
  during valid QA revision loops; it is labeled rather than presented as an
  exact execution estimate.
- Live output is single-session and local. Web UI, WebSocket/SSE delivery,
  multi-session aggregation, remote evidence, identity, and RBAC are deferred.
- No-clear mode suppresses repeated timeline entries but repeats summary
  sections on each refresh for readable redirected logs.

## AFDE-3.3 Runtime Dashboard MVP

- The CLI view is an on-demand local snapshot without a web UI, WebSocket
  updates, refresh loop, authentication, or remote access.
- Evidence availability depends on local artifact paths and has no preview,
  pagination, content-type rendering, retention, or remote object storage.
- The MVP shows one persisted runtime session and one pending approval; it
  does not aggregate concurrent sessions or provide a global approval inbox.
- Repository status uses local read-only Git subprocesses and does not expose
  remote branch protection, CI, pull request, or deployment state.

## AFDE-3.2 Codex Automation Bridge

- Local exclusive claim files prevent duplicate action IDs on one filesystem,
  but do not provide a transactional multi-host queue or recovery leases.
- The JSONL evidence ledger is append-only by convention, without locking,
  rotation, signatures, or a tamper-evident hash chain.
- The existing approval-resume consumer is limited to existing-file
  replacement; new files outside the controlled sandbox can pause but are not
  yet consumable through that legacy resume path.
- GitHub PR creation, merge, deployment, release, and remote policy discovery
  remain deliberately outside the bridge.

## AFDE-3.1 Safe Auto Approval Engine

- Local atomic JSON approval evidence has no multi-process lock,
  cryptographic signature, remote identity attestation, or multi-user RBAC.
- Real AFDE runtime and Sprint Auto Runner have authoritative boundaries;
  unrelated legacy executors are not globally intercepted.
- Context fingerprints cover stable context rather than volatile Git HEAD;
  branch, cwd, repository, environment, task/session, action, target, payload,
  and pre-image remain bound.

## AFDE-3.0 Runtime Lifecycle

- Durable resume after waiting approval remains a future Sprint; Sprint 5 only
  preserves sufficient continuation and lifecycle evidence.
- Crash-safe persistence, a SQLite runtime store, process restart recovery,
  concurrent runtime locking, and distributed worker state are not included.
- Tamper-evident audit chaining, cancellation propagation, per-role timeout
  policy, and provider/role retry policy remain future work.

## AFDE-2.7 Approval Resume

- Atomic local JSON does not yet provide multi-process approval locking.
- Approval pause inside the optional QA revision sub-loop is out of scope.
- Approved writes have no automatic rollback; evidence supports manual Git
  restoration after forensic preservation.
- Remote approval UI and identity attestation remain future work.

## Approval Guardian v2

- Command classification is text-based. Shell syntax differs between Windows,
  POSIX shells, and tool-specific parsers; structured tool permissions should
  eventually replace text inference at execution boundaries.
- Legacy subprocess paths outside the real AFDE runtime and Sprint Auto Runner
  remain executor-specific; AFDE-3.1 avoids global process monkey-patching.
- Symlink and junction containment depends on host filesystem resolution and
  should receive platform-specific integration coverage.
- Protected branches currently default to `main` and `master`; repository-host
  branch protection discovery is intentionally not fetched automatically.
- Audit files are local JSON records without locking, rotation, or a tamper-
  evident append-only store.

## Sprint Auto Runner

- Central interception for every legacy executor remains future work; the new
  Runner path is mandatory-Guardian but does not replace all existing engines.
- JSON state should migrate to SQLite with transaction and schema migration
  support before concurrent production use.
- Concurrent Runner locking and duplicate-run prevention are not implemented.
- JSONL audit needs a tamper-evident hash chain, rotation, and retention policy.
- Cross-platform shell parsing needs a structured-command replacement.
- GitHub PR creation is not yet a first-class structured adapter.
- Approval UI/dashboard integration remains future work.

## Real AI Worker Runtime

- Real LLM evaluation, parallel workers, centralized interception, SQLite,
  web/WebSocket UI, locks, cost tracking, sandboxing, and multi-step revision
  remain future work.
