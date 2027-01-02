# AI Factory OS Project Status

## AFDE-6.25 Truthful Session Results

- Status: `IN REVIEW`. Not merged.
- A session is labelled `VERIFIED` only when a test passed after the last file
  change, no command is left failing, and no action was denied or left out. The
  reason is stored next to the label.
- A test that the Runtime saw fail starts a QA revision even when QA claims that
  everything passed. A test that still fails, is skipped, or is not run again at
  the revision limit ends the session as failed.
- A denied action by the Developer or QA ends the session as blocked, also
  during a QA revision and when another action needs approval.
- The operator commands and `final_report.md` show the label, its reason, and
  every observed action.
- `VERIFIED` does not prove that the test covers the request. The label of an
  already finished session is not changed.
- No new Capability, no breaking public contract change, and no schema change.
  `execution_verification` gains the optional field `reason`, test evidence gains
  `tests_passed`, `tests_skipped`, `failed_tests`, `repaired_tests`,
  `replaced_tests`, and `aborted`, and the QA output gains
  `unresolved_test_failures`.

## AFDE-6.24 Generated Code Execution Safety

- Status: `COMPLETE / MERGED` through PR #76 with merge commit
  `31cf47045bdacdcbec52971d0fa106428645f044`.
- Controlled execution no longer runs a sandbox file with pytest or Python
  unless every Python file in the sandbox is limited to literal values. New
  sandbox files are still written automatically.
- A pytest run over repository tests skips the sandbox.
- Commands run by controlled execution no longer receive `OPENAI_API_KEY`.
- Tests that a live provider writes with real code cannot run for now. The
  request is denied, the test is never listed as verified, and the session ends
  as blocked.
- No new Capability, no breaking public contract change, and no schema change.
  Command evidence gains the optional field `added_arguments`.

## AFDE-6.23 Governance Synchronization

- Status: `COMPLETE / MERGED` through PR #75 with merge commit
  `e27038366e0428bf0f72e655a85100815dd025a9`.
- The runtime file-read adapter and production action planning share one
  credential-file rule, so the adapter no longer returns `.env` variants or
  `settings.json`.
- `agent/*` and `feature/*` are both recognized as work branches. Local commits
  on them stay automatic, and every push requested inside the product now
  requires user approval.
- The development workflow, governance, merge, and approval documents describe
  the workflow approved by the Product Owner, and the records missing since
  AFDE-6.7 are filled in.
- Automatic branch commands are limited to creating a new work branch. A single
  `&` between commands requires approval or is denied, except in controlled
  execution, which runs without a shell and treats it as plain text.
- No new Capability, no breaking public contract change, and no schema change.
  `ApprovalRequest` gains the optional field `runs_without_shell`. The merge
  script is unchanged.

## AFDE-6.22 Governed Production Action Planning

- Status: `COMPLETE / MERGED` through PR #74 with merge commit
  `ed070f4d721a3362b88cb80e6d2ec49cd68eabe3`.
- `afde/production_action_planning` turns one natural-language request into
  exactly one validated read-only `ToolAction` (`FILE_READ`, `GIT_STATUS`, or
  `GIT_DIFF`) without executing it.
- Planning rejects credential-like file targets.

## AFDE-6.21 Production Governed Result Finalization

- Status: `COMPLETE / MERGED` through PR #73 with merge commit
  `eb896908c3baa5d90d2f03dd823a081133be7e1b`.
- `afde/production_governed_result_finalization` carries one governed execution
  through observation, event, bounded stream, and local durable history to one
  final result, with exactly one Runtime execution.

## AFDE-6.20 Production Runtime-to-Worker Operational Dispatch

- Status: `COMPLETE / MERGED` through PR #72 with merge commit
  `f4637b21805d57da270a751cf8ab781dc489210b`.
- `afde/production_planner_worker_dispatch` projects the Runtime result into the
  existing Worker result contract without a second Runtime execution.

## AFDE-6.19 Production Planner-to-Runtime Operational Orchestration

- Status: `COMPLETE / MERGED` through PR #71 with merge commit
  `6af4182efaf065ca932776897f9964596bbec1e4`.
- `afde/production_orchestration` connects the existing planning, resolution,
  selection, binding, and Runtime execution services behind one entry point.

## AFDE-6.18 Codex Automation Bridge Production Adapter Binding

- Status: `COMPLETE / MERGED` through PR #70 with merge commit
  `69a4aa5f6bd31dbd743118a41d0605a689fe67d8`.
- Credential readiness is projected into Runtime integration, and the existing
  `CodexAutomationBridge` is bound as a concrete production adapter. The bridge
  is a local structured executor and does not call the Codex service.

## AFDE-6.18 to AFDE-6.22 Operational Boundary

- These Sprints registered no new Capability. The registry stays at 24.
- The production path is not connected to the CLI, Desktop, or operator
  surfaces, and no production `RuntimeExecutionAuthorityProvider` exists. Only
  tests supply one. Live external execution is `NOT_VERIFIED`.

## AFDE-6.13 to AFDE-6.17 Consistency Sprints

| Sprint | Result | PR | Merge commit |
|---|---|---|---|
| AFDE-6.17 | Cross-platform path semantics of controlled execution repaired | #69 | `cd550dcb85c6d4c6c364d0d930071c4ad8b481d8` |
| AFDE-6.16 | Capability descriptions made consistent in the registry | #68 | `4ba9645ca84d886219201ce4bab00df62abc0e13` |
| AFDE-6.15 | `CAP-EXECPATH-0001` canonical name made consistent | #67 | `8fa25ae281d00269adcbe4a85214d8e7805089da` |
| AFDE-6.14 | `CAP-PLANRES-0001` normative registry entry restored | #66 | `7c56488cc08dc4af0779e7c284b7e2f4759b6c1d` |
| AFDE-6.13 | Project status synchronized after AFDE-6.12 | #65 | `eab2b15030bba8d691fd90f245c0e27afddafdc1` |

## AFDE-6.12 Documentation Synchronization after Runtime Event Stream

- Status: `COMPLETE / MERGED`.
- Project status, the Decision Log, and existing Documentation Registry
  metadata were synchronized after the AFDE-6.11 merge.
- No Capability, Runtime, public contract, package boundary, Architecture, or
  ROADMAP change was introduced.
- PR #64 was merged into `develop` with merge commit
  `67b07979330784ef61b0940fbfbe2a4df14bfcd3`.

## AFDE-6.11 Production Adapter Runtime Event Stream Foundation

- `CAP-PRODUCTIONADAPTERRUNTIMEEVENTSTREAM-0001` is `implemented`, maturity
  `M3`, with `implementation_status: implemented`.
- Each finite synchronous in-memory Stream instance owns the explicit
  `CREATED` to `OPEN` to `CLOSED` lifecycle using caller-supplied open and close
  timestamps.
- Open Streams accept existing immutable Runtime Events through sequential
  `append()` operations. The final frozen snapshot preserves exact event order,
  object identity, count, lifecycle timestamps, and `CLOSED` state; closing an
  empty open Stream is valid.
- Runtime Event Stream is independent from Runtime Event Collection's unchanged
  point-in-time tuple validation responsibility and does not call `collect()`.
- The existing `stream(request)` Request/Result contract remains available as
  an additive compatibility helper.
- Async streams, `AsyncIterator`, subscription, publishing, brokers, queues,
  polling, background execution, persistence, history, monitoring, metrics,
  telemetry, health projection, replay, aggregation, query, and concurrency
  orchestration remain excluded.
- PR #63 was approved and merged into `develop` at baseline
  `299e3074329a61d9ef43faa77271610b3228faf8`.

## AFDE-6.10 Production Adapter Runtime Event Collection Foundation

- `CAP-PRODUCTIONADAPTERRUNTIMEEVENTCOLLECTION-0001` is `implemented`,
  maturity `M3`, with `implementation_status: implemented`.
- The additive package exposes immutable Runtime Event, explicit Collection
  Request, immutable Collection Result, typed errors, and one synchronous
  stateless `collect()` operation.
- Events retain exact caller identities and timezone-aware ISO timestamps.
  Supported nested payload data is defensively copied and deeply frozen.
- Ordered event tuples, including an empty tuple, produce deterministic
  point-in-time results using the caller-supplied collection timestamp.
- At the AFDE-6.10 boundary, Runtime Event Stream, subscription, publishing,
  consumer loops, Runtime History, persistence, background collection, polling,
  metrics, telemetry, aggregation, query, replay, and health projection were
  not implemented.
- Runtime Observation, Runtime Execution, Worker Execution, Startup,
  Invocation, and Creation contracts and behavior remain unchanged.

## AFDE-6.9 Production Adapter Runtime Observation Foundation

- `CAP-PRODUCTIONADAPTERRUNTIMEOBSERVATION-0001` is `implemented`, maturity
  `M3`, with `implementation_status: implemented`.
- The package-scoped public contract adds an immutable observation identity,
  result model, and synchronous stateless service over one existing completed
  `ProductionAdapterWorkerExecutionResult`.
- Observation identity is explicitly bound to Worker, Adapter, Runtime
  projection, Execution Path, Capability, and Tool Adapter binding identities;
  malformed or conflicting identities fail closed.
- The result retains the exact existing execution evidence, reports only its
  completed status, and grants no Runtime or execution authority.
- Runtime Event Collection, Runtime History, Runtime Monitoring, Runtime Health
  Projection, Background Polling, Persistent Storage, Metrics, and Telemetry
  are not implemented.
- Existing Runtime Execution and Worker Execution behavior, signatures,
  lifecycle ownership, and root exports remain unchanged.

## AFDE-6.8 PowerShell Merge Automation Standard Foundation

- `CAP-POWERSHELLMERGEAUTOMATIONSTANDARD-0001` is `implemented`, maturity
  `M3`, with `implementation_status: implemented`.
- The normative standard and executable PowerShell reference require Work
  PASS, Chat Merge PASS, explicit user approval, and exact repository, PR,
  base/head branch, and full SHA inputs before any merge behavior.
- CI CheckRun and StatusContext shapes are normalized through StrictMode-safe
  property discovery. Missing, pending, failed, unknown, or empty checks fail
  closed; success, skipped, and neutral terminal results are accepted.
- Native Git/GitHub CLI output captures stdout and stderr independently and
  uses only exit code for success. Non-zero errors retain command, code, and
  both captured streams.
- Merge Commit is mandatory. Already-Ready, already-Merged, synchronized, and
  already-deleted branch states converge through repeated current-state
  validation without force deletion.
- Windows PowerShell 5.1 is validated in this repository. PowerShell 7 and
  cross-project reusability are `NOT_VERIFIED`; tests perform no live merge.
- Runtime, Application, Production Adapter, Worker, Provider, CI workflow,
  approval, and Release Policy behavior remain unchanged.

## AFDE-6.7 Production Adapter Worker Execution Foundation

- `CAP-PRODUCTIONADAPTERWORKEREXECUTION-0001` is `implemented`, maturity
  `M3`, with `implementation_status: implemented`.
- The package accepts the existing immutable `ExecutionInput`, startup,
  Tool Adapter request/binding, and Runtime authority contracts, then assembles
  the existing `ProductionAdapterRuntimeExecutionRequest` without duplicating
  Runtime contracts.
- It delegates exactly once to `ProductionAdapterRuntimeExecutionService` and
  returns its unchanged result alongside an existing immutable
  `WorkerExecutionResult`.
- Invalid Worker identities fail closed without Worker Registry lookup.
  Existing Runtime execution errors propagate unchanged.
- Provider metadata is copied only; Provider/ProviderBridge selection or calls,
  Worker Manager dispatch, RealWorkerRuntime integration, Worker/Runtime
  lifecycle transitions, sessions, retry, scheduling, and background execution
  remain excluded.

## AFDE-6.6 Production Adapter Runtime Execution Foundation

- `CAP-PRODUCTIONADAPTERRUNTIMEEXECUTION-0001` is `implemented`, maturity
  `M3`, with `implementation_status: implemented`.
- Runtime authority is immutable and bound to the existing adapter,
  projection, path, Capability, and Tool Adapter binding identity chain.
- The package consumes the existing startup composition and delegates exactly
  to its existing Creation and Invocation services without changing them.
- Missing, malformed, denied, or mismatched authority fails before factory or
  target behavior. Creation and invocation failures remain stage-specific.
- Each validated authority reference is atomically consumed once before factory behavior;
  same-request, same-identity new-request, and concurrent reuse are rejected
  before factory or target calls.
- The completed result retains neither the original request nor authority data;
  it exposes only non-authoritative identity metadata and existing results.
- Existing Runtime lifecycle/session ownership, root exports, Worker,
  Provider, Product, CLI, Desktop, network, background services, operational
  validation, production readiness, and M4 remain unchanged or excluded.

## AFDE-6.5 Production Adapter Runtime Startup Integration Foundation

- `CAP-PRODUCTIONADAPTERRUNTIMESTARTUPINTEGRATION-0001` is `implemented`,
  maturity `M3`, with `implementation_status: implemented`.
- The package-scoped startup entry point accepts explicit Knowledge Provider,
  Runtime policy, adapter identity, Discovery Source, factory, credential
  readiness evidence, allowlisted configuration metadata, and invocation
  target dependencies.
- It reuses discovered Registry construction and the existing production
  composition, Availability, Credential Readiness, Creation, and Invocation
  services without changing their signatures or behavior.
- The frozen result preserves one Registry/Catalog/Descriptor identity chain,
  a validated Creation Context, and exact factory/evidence/target identities.
- Unavailable metadata, insufficient credential readiness, malformed
  dependencies, identity conflicts, and authority assertions fail closed with
  typed errors.
- Startup performs composition only: factory `create()` and target `invoke()`
  are not called, no Runtime session or background service is created, and
  Runtime lifecycle state is not mutated. Runtime and execution authority are
  false.
- Root exports, Worker, Provider, Product, CLI, Desktop, Provider SDK,
  network, credential secrets, retry, timeout, streaming, M4, and production
  readiness remain excluded.

## AFDE-6.4 Production Adapter Invocation Contract Foundation

- `CAP-PRODUCTIONADAPTERINVOCATION-0001` is `implemented`, maturity `M3`,
  with `implementation_status: implemented`.
- `InvocationService` accepts one immutable request and one explicit
  caller-supplied `InvocationTarget`; it performs no discovery or registration.
- The request preserves the exact Creation Result, inert Instance, Descriptor,
  Availability, Credential Readiness, existing Tool Adapter request, and
  existing Binding object identity chain.
- Invocation fails closed for malformed creation/instance/request/target
  types, any identity mismatch, unavailable metadata, insufficient required
  readiness, invalid target return, authority assertion, and target exception.
- The test-only Fake Target returns safe opaque result references. No Provider
  SDK, network, credential secret, retry, timeout, streaming, Worker, or
  Runtime behavior is implemented.
- `ProductionAdapterInstance`, Registry, Catalog, Creation, Tool Adapter
  Contract, Runtime contracts, builders, Root exports, startup, lifecycle, and
  session remain unchanged. Runtime and execution authority remain false.

## AFDE-6.3 Production Adapter Creation Foundation

- `CAP-PRODUCTIONADAPTERCREATION-0001` is `implemented`, maturity `M3`, with
  `implementation_status: implemented`.
- `ProductionAdapterCreationService` accepts an immutable caller-supplied
  factory snapshot and performs deterministic exact adapter identity lookup.
- Creation Context preserves the existing descriptor, Availability result,
  Credential Readiness result, optional existing `ToolAdapterBinding`, and
  allowlisted opaque configuration references.
- Creation fails closed for missing/duplicate/invalid factories, identity
  mismatches, unavailable metadata, insufficient credential readiness,
  invalid returns, and result invariant violations.
- Successful creation returns one inert immutable `ProductionAdapterInstance`
  with no invoke, execute, run, start, connect, call, or dispatch method.
- Registry and Catalog remain metadata authorities and are not instance
  stores. Discovery and factories remain separate; no automatic factory
  discovery is added.
- Runtime and execution authority remain false. Runtime binding/startup/
  lifecycle/session, credentials, Provider clients, probes, Worker, Product,
  CLI, Desktop, M4, and production-ready claims remain excluded.

## AFDE-6.2 Production Adapter Credential Readiness Foundation

- `CAP-PRODUCTIONADAPTERCREDENTIALREADINESS-0001` is `implemented`, maturity
  `M3`, with `implementation_status: implemented`.
- `ProductionAdapterCredentialReadinessService` uses only the existing
  `ToolAdapterDescriptor.credentials_required` metadata and caller-supplied
  `CredentialReadinessEvidence`.
- The result is `NOT_REQUIRED` when credentials are not declared as required,
  `READY` only for required credentials with explicit ready evidence, and
  otherwise `NOT_READY`. Missing evidence is a normal fail-closed result.
- Evidence contains only adapter identity, boolean readiness, a format-limited
  opaque reference, and allowlisted source metadata. No credential or secret
  value can be supplied to the contract.
- Existing Discovery, Availability, Registration, Registry, Catalog,
  Execution Path, Runtime Projection, policy, builders, and Runtime lifecycle
  remain unchanged. Runtime and execution authority remain false.
- Credential lookup/validation/storage, authorization, encryption, secret
  stores, OAuth, refresh, Adapter behavior, probes, Runtime integration,
  Worker, Provider, Product, CLI, and Desktop remain excluded.

## AFDE-6.1 Production Adapter Availability Foundation

- `CAP-PRODUCTIONADAPTERAVAILABILITY-0001` is `implemented`, maturity `M3`,
  with `implementation_status: implemented`.
- `ProductionAdapterAvailabilityService` accepts exactly one existing
  `ToolAdapterDescriptor` and projects only its exact `AdapterAvailability`
  metadata into an immutable deterministic result.
- Available and unavailable metadata are distinguished without credential
  lookup/validation, health checks, network probes, Adapter creation,
  invocation, execution, or external I/O.
- Discovery, static Registration, `OperationalAdapterRegistry`,
  `ToolAdapterCatalog`, `ExecutionPathService`, `RuntimeProjection`, and
  `RuntimeIntegrationPolicy` remain unchanged and compatible.
- The result always keeps `runtime_allowed` and `execution_allowed` false.
  Runtime startup, lifecycle, session, Worker, Provider, Product, CLI, and
  Desktop integration remain excluded.

## AFDE-6.0 Production Adapter Discovery Foundation

- `CAP-PRODUCTIONADAPTERDISCOVERY-0001` is `implemented`, maturity `M3`,
  with `implementation_status: implemented`.
- `afde.production_adapter_discovery` queries only the exact
  `ai_factory_os.tool_adapters` entry-point group through an injectable source;
  the default source uses standard-library `importlib.metadata`.
- Every entry point must load exactly one existing `ToolAdapterDescriptor`.
  Fake sources provide installation-free focused validation.
- Discovered descriptors merge with unchanged static registrations through the
  existing `OperationalAdapterRegistry` and `ToolAdapterCatalog`.
- Entry-point source/load/type failures and existing Catalog duplicate and
  Capability ambiguity failures remain typed and fail closed.
- `build_production_adapter_registry()` and `build_production_composition()`
  are unchanged. Runtime startup, lifecycle, composition, and authority remain
  unchanged; `runtime_allowed` and `execution_allowed` remain false.
- Binding, invocation, credential handling, health/network probes, hot reload,
  scans, Provider/Worker/CLI/Desktop integration, M4, and production readiness
  remain excluded.

## AFDE-5.9 Production Adapter Registration Foundation

- `CAP-PRODUCTIONADAPTERREGISTRATION-0001` is `implemented`, maturity `M3`,
  with `implementation_status: implemented`.
- `build_production_adapter_registry()` returns an independent existing
  `OperationalAdapterRegistry` containing exactly one frozen Codex Automation
  Bridge descriptor.
- Descriptor fields and the three approved implementation/report metadata
  references are static and deterministic.
- Each Registry retains one existing `ToolAdapterCatalog`; its Catalog is
  shared unchanged when injected into `build_production_composition()`.
- Runtime and execution authority remain false. No bridge import, binding,
  instantiation, invocation, probe, credential operation, discovery, external
  I/O, Runtime, Worker, Provider, application startup, or lifecycle behavior
  was added.
- Additional production registrations, downstream executable integration,
  operational Evidence, production-ready claims, and M4 remain deferred.

## AFDE-5.8 Production Composition Foundation

- `CAP-PRODUCTIONCOMPOSITION-0001` is `implemented`, maturity `M3`, with
  `implementation_status: implemented`.
- `afde.production_composition` accepts an explicit read-only Knowledge
  Provider, Operational Adapter Registry, and immutable Runtime policy.
- The Registry-projected existing `ToolAdapterCatalog` is the authoritative
  Catalog shared by Tool Selection, Execution Path, and Tool Adapter Contract.
- The existing seven services and frozen `NonExecutableComposition` result are
  reused without changing the AFDE-5.6 public contract.
- Runtime and execution authority remain false. No Adapter binding, discovery,
  import, instantiation, invocation, availability probe, credential,
  filesystem, network, environment, Worker, Evidence, Operator, Product, CLI,
  Desktop, or lifecycle behavior was added.
- Additional production registrations, downstream executable integration,
  operational Evidence, and M4 remain deferred.

## AFDE-5.7 Operational Adapter Registry Foundation

- `CAP-ADAPTERREGISTRY-0001` is `implemented`, maturity `M3`, with
  `implementation_status: implemented`.
- `afde.operational_adapter_registry` accepts only explicitly supplied existing
  `ToolAdapterDescriptor` registrations.
- Registration validation reuses existing Tool Adapter Catalog errors,
  duplicate detection, exact Capability mapping validation, deterministic
  ordering, and immutable snapshot contracts.
- One projected existing `ToolAdapterCatalog` remains compatible with Tool
  Selection, Execution Path, and Tool Adapter Contract.
- No discovery, import, adapter execution, availability probe, credential,
  filesystem, network, environment, Runtime, Worker, Evidence, Operator,
  Product, or lifecycle behavior was added.
- Registered metadata does not guarantee executable or operational
  availability. Additional production registrations, executable composition,
  downstream integration, and M4 remain deferred.

## AFDE-5.6 Non-executable Composition Foundation

- `CAP-COMPOSITION-0001` is `implemented`, maturity `M3`, with
  `implementation_status: implemented`.
- `afde.non_executable_composition` explicitly constructs the existing
  Resolver, Planner Resolution, Catalog, Selection, Execution Path, Runtime
  Integration, and Tool Adapter Contract services.
- Selection, Execution Path, and Tool Adapter Contract share one immutable
  constructor-supplied Catalog instance.
- The caller supplies the Knowledge Provider, adapter descriptors, and Runtime
  policy. No Registry, filesystem, environment, or configuration is loaded.
- The frozen composition has no execution facade and always keeps
  `runtime_allowed` and `execution_allowed` false.
- Executable production composition, concrete production Adapter
  registrations, Worker/Evidence/Product integration, and M4 remain deferred.

## AFDE-5.5 Tool Adapter Execution Contract Foundation

- `CAP-TOOLADAPTER-CONTRACT-0001` is `implemented`, maturity `M3`, with
  `implementation_status: implemented`.
- `afde.tool_adapter_contract` consumes one immutable AFDE-5.4
  `RuntimeProjection` and constructor-injected read-only adapter metadata.
- Immutable request, binding, result, and error contracts preserve
  `projection_id`, `path_id`, `capability_id`, and `adapter_id`.
- Malformed snapshots, duplicate identities, mismatched bindings, and
  unregistered adapters fail closed with deterministic trace and errors.
- The Catalog exposes its existing immutable descriptor snapshot through one
  additive `list_adapters()` lookup method.
- Runtime and execution authority remain false. No adapter, Worker, Runtime,
  Provider, command, filesystem, Evidence, approval, credential, lifecycle,
  Product, Desktop, Operator, or Beta Execute behavior was added.
- The limited external audit adopted standard-library frozen dataclasses and a
  structural protocol; no third-party dependency was required.

## AFDE-5.4 Runtime Integration Foundation

- `CAP-RUNTIME-0001` is `implemented`, maturity `M3`, with
  `implementation_status: implemented`.
- The audit found extensive executable Beta and real-worker Runtime behavior
  but no immutable non-executable Runtime-ready projection.
- `afde.runtime_integration` consumes AFDE-5.3 `ExecutionPathResult` and a
  constructor-injected immutable policy without invoking existing Runtime.
- A structurally complete path may produce `runtime_ready: true`, while
  `runtime_allowed` and `execution_allowed` remain false.
- Projection IDs derive deterministically from stable path, policy, adapter,
  and Catalog metadata.
- The external open-source audit evaluated 15 mature candidates. None was
  adopted because engines, queues, plugins, graphs, monitoring, logging, and UI
  would add execution authority or unnecessary dependencies to this boundary.
- Runtime/Worker/adapter execution, lifecycle mutation, Provider, Evidence,
  Product, orchestration, retry, recovery, resume, and M4 remain deferred.

## AFDE-5.3 Execution Path Foundation

- `CAP-EXECPATH-0001` is `implemented`, maturity `M3`, with
  `implementation_status: implemented`.
- The audit found no non-executable Execution Path. Planner `ExecutionPlan`
  owns goal/task planning, while execution and Runtime models own executable
  lifecycle behavior and were not reused across this authority boundary.
- `afde.execution_path` consumes immutable AFDE-5.1 Selection and exact
  AFDE-5.2 Catalog metadata through a constructor-injected lookup.
- Results preserve exact identity, Catalog metadata, Resolver state, gaps,
  rationale, references, and trace plus Selection rationale and trace.
- Path IDs derive deterministically from stable metadata without timestamps,
  randomness, filesystem state, or environment discovery.
- `path_constructed` and `runtime_handoff_ready` are structural only;
  `runtime_allowed` and `execution_allowed` remain false in every outcome.
- Credentials remain an explicit unmet prerequisite without retrieval,
  authorization, storage, or secret handling.
- Runtime/Worker/adapter execution, Provider, Evidence, Product, command,
  process, orchestration, operations, and M4 remain deferred. Actual authority
  belongs to a future Runtime Integration capability.

## AFDE-5.2 Tool Adapter Catalog Foundation

- `CAP-TOOLCATALOG-0001` is `implemented`, maturity `M3`, with
  `implementation_status: implemented`.
- The existing capability audit found AFDE-5.1's reusable immutable
  `ToolAdapterCandidate` and `AdapterCandidateSource`, but no governed Catalog,
  complete descriptor, or safe operational runtime-adapter metadata.
- `afde.tool_catalog` is the read-only Single Source of Truth for discovery
  metadata supplied through its constructor and immutable Catalog snapshot.
- Descriptors govern identity, semantic version, exact Capability IDs,
  availability, Runtime compatibility, execution contract, privacy, cost,
  credential requirement, description, and references.
- Exact lookups and candidate projections are deterministic. Duplicate
  identities and multiple selectable mappings for one Capability fail closed.
- The Knowledge Registry continues to govern Document, Knowledge, and
  Capability lifecycle; adapter rows are not duplicated there.
- Existing runtime adapters remain isolated and are not claimed as operational
  Catalog entries. Execution, dynamic discovery, ranking, fallback, Runtime,
  Worker, Provider, Evidence, Product Assembly, and M4 remain deferred.

## AFDE-5.1 Tool Adapter Selection Foundation

- `CAP-TOOLSELECT-0001` is `implemented`, maturity `M3`, with
  `implementation_status: implemented`.
- The existing capability audit found Resolver and Planner Resolution outputs
  suitable for reuse, but no governed adapter descriptor, adapter Registry, or
  read-only adapter-selection service.
- `afde.tool_selection` accepts either existing structured result, snapshots an
  injected candidate source, and selects only one exact Capability ID match.
- Immutable request, candidate, and result models preserve Resolver status,
  gaps, rationale, source/reference details, and ordered trace.
- Invalid metadata, invalid or non-selectable resolution, no match, and
  ambiguous matches fail closed. Runtime and execution are always disallowed.
- Adapter execution, Runtime, Worker, Provider, Product Assembly, Evidence,
  discovery/ranking, concrete production Adapter registrations, and M4 remain
  deferred.
  The read-only Catalog foundation is implemented separately at M3.

## AFDE-5.0 Planner-Resolver Integration

- `CAP-PLANRES-0001` is `implemented`, maturity `M3`, with
  `implementation_status: implemented`.
- `afde.planner_resolution` combines an immutable structured Planner snapshot
  with an explicit requirement and an injected Capability Resolver.
- Resolver status, gaps, source/reference details, decision flag, and ordered
  rationale remain available through the immutable integration result.
- Existing Planner and Resolver public contracts are unchanged; no Product
  Layer or Runtime code is modified.
- Natural-language requirement extraction, candidate ranking, Tool Adapter
  execution, Runtime execution, Evidence, Product Assembly, and M4 validation
  remain deferred. Exact Tool Adapter selection is implemented separately.

## AFDE-4.9 Capability Resolver Foundation

- `CAP-RESOLVER-0001` is `implemented`, maturity `M3`, with
  `implementation_status: implemented`.
- `afde.resolver` accepts immutable structured capability requirements and
  returns immutable deterministic resolution results.
- Resolution evaluates exact Capability ID, lifecycle status, implementation
  status, maturity threshold, scope, required Knowledge, direct Capability
  dependencies, Provider gaps, explicit constraints, and ordered rationale.
- All Registry, Knowledge, document, gap, and reference-priority data is
  consumed through the injected `afde.knowledge` Provider.
- Resolver has no Planner, Tool Adapter, Runtime, Product Layer, CLI, Desktop,
  network, filesystem, external-provider, or external-package dependency.
- Planner and exact Tool Adapter selection are implemented separately at M3.
  Runtime and Adapter execution integration, multiple-candidate
  discovery/ranking, operational Evidence, and M4 validation remain deferred.
- `CAP-KNOW-0001` remains implemented at M3; only its obsolete
  Resolver-not-implemented gap was removed.

## AFDE-4.8 Knowledge Foundation Provider MVP

- `CAP-KNOW-0001` is `implemented`, maturity `M3`, with
  `implementation_status: implemented`.
- PR #38 and AFDE-4.7 architecture are present on the `develop` merge baseline.
- A governed JSON snapshot projects 15 Document entries, 3 Knowledge entries,
  7 Capability entries, authority levels, and deterministic reference priority.
- `afde.knowledge` provides immutable models, repository-contained loading,
  cross-registry fail-closed validation, read-only queries,
  `CapabilityContext`, and explicit typed gaps.
- The Provider reads only the configured JSON snapshot and leaves Registry and
  source-document bytes unchanged.
- Knowledge Foundation has no dependency on Runtime, Product Layer, Planner,
  Resolver, AI Provider, Tool Adapter, CLI, Desktop, network, or external packages.
- Focused Knowledge Foundation tests and full repository regression pass.
- Capability Resolver and Tool Adapter implementation remain absent.
- Operational integration and M4 validation remain deferred.

## AFDE-4.7 Knowledge Foundation Architecture

- Status: architecture merged through PR #38; superseded for current capability
  status by AFDE-4.8 implementation.
- `CAP-KNOW-0001` is `architecture_approved`, maturity `M2`, with
  `implementation_status: not_implemented`.
- The official flow is Capability -> Knowledge Foundation -> Capability
  Resolver -> Tool Adapter -> Runtime -> Evidence -> Product Assembly.
- Document, Knowledge, Capability Registry, Governance, and AI Reference
  standards define official-source discovery, authority, scope, lifecycle,
  dependencies, conflicts, supersession, traceability, and gap reporting.
- Product Layer architecture now acknowledges Knowledge Foundation before
  resolution while preserving the AFDE-4.5 implementation and compatibility
  boundaries.
- Runtime, Product Layer, Planner, Resolver, Tool Adapter, Evidence schemas,
  Beta Execute, Desktop, and public contracts were not changed.
- Machine-readable Registry services, Capability Resolver, Tool Adapters, RAG,
  vector databases, embeddings, and multimodal implementation remain deferred.

## AFDE-4.5 Product Layer Reconciliation

- The internal `afde/product/` implementation is present on `develop` at the
  AFDE-4.5 merge baseline.
- Product coordination and read-only projection reuse existing Operator and
  Runtime capabilities without replacing Runtime or changing public contracts.
- The Product Layer architecture document now distinguishes its historical
  implementation plan from current repository implementation truth.

## AFDE-3.9 Runtime History Foundation

- Runtime events now carry required IDs, session identity, canonical event type,
  actor, status, optional worker, and metadata through the existing EventStream.
- Existing session `events.jsonl` files are the append-only history ledger; no
  database, dependency, second event engine, or state mutation path was added.
- RuntimeHistoryStore provides validated per-session reads, timezone-safe stable
  ordering, event/actor/status/worker/time filtering, summaries, and CSV export.
- Dashboard Snapshot and DashboardAPI expose read-only history and error events,
  while CLI users can inspect or export history without changing runtime state.
- Historical legacy rows remain byte-identical and receive deterministic
  read-time IDs and canonical fields only in the projection.

## AFDE-3.8 Operations Center

- OperationsAnalytics derives ephemeral multi-session comparisons and KPIs
  only from copied Dashboard Snapshots; RuntimePipeline remains authoritative.
- The API accepts 2 to 5 unique validated discovered IDs, degrades malformed
  sessions to Unavailable, and never accepts filesystem paths.
- Duration, approval, failure, and staleness analysis uses documented
  measured/inferred/heuristic/unavailable provenance and does not fabricate
  timestamps or claim root cause.
- Browser comparison refresh is consolidated, guarded against overlap and stale
  responses, preserves URL-only selection, and provides accessible client-side
  JSON/CSV export without server filesystem writes.
- Authentication/RBAC/TLS, remote access, WebSocket/SSE, persistent history,
  AI root-cause analysis, and every dashboard mutation remain deferred.

## AFDE-3.7 Interactive Operations Dashboard

- Existing runtime session files are now discoverable through safe snapshot
  summaries; no registry, analytics store, database, or session mutation exists.
- Browser users can switch only among discovered session IDs, search the loaded
  snapshot, filter and sort operational panels, inspect metadata details, and
  view ephemeral snapshot-derived statistics.
- Runtime polling remains one non-overlapping `/runtime` request. Session-list
  refresh is a separate low-frequency discovery read with its own overlap guard.
- DashboardAPI remains transport-neutral and RuntimePipeline remains the Single
  Source of Truth; controllers do not access runtime execution logic.
- Authentication/RBAC/TLS, remote access, WebSocket/SSE, production hosting,
  and every dashboard mutation operation remain deferred.

## AFDE-3.6 Live Web Dashboard

- The AFDE-3.5 browser foundation is now a practical localhost live operations
  console while `RuntimePipeline` and Dashboard Snapshot remain authoritative.
- One `/runtime` request updates every view. The browser prevents overlapping
  requests, preserves the last valid display during failure, and recovers on a
  later successful poll without creating a second state store.
- Runtime, current task/worker, five lifecycle stages, worker progress and
  provenance, approvals, timeline, evidence metadata, repository, and
  connection status are presented responsively.
- The web boundary remains GET/HEAD-only. Evidence is metadata-only and
  session-contained; approval, execution, repository, and evidence mutations
  remain unavailable.
- WebSocket/SSE, authentication/RBAC/TLS, remote access, and multi-session
  aggregation remain explicitly deferred.

## AFDE-3.5 Web Dashboard Foundation

- A localhost-only browser presentation layer now consumes the AFDE-3.4
  Dashboard Snapshot through a reusable read-only JSON API.
- RuntimePipeline remains the Single Source of Truth; HTTP controllers never
  access it directly and browser polling uses one full snapshot endpoint.
- The embedded server has no database, external service, cloud deployment,
  authentication, or mutation route.
- Browser cards cover runtime, workers, timeline, approval queue, evidence,
  and repository status with configurable polling.
- DashboardAPI is transport-neutral for later WebSocket/SSE adapters;
  authentication, RBAC, remote access, and multi-session views are deferred.

## AFDE-3.4 Live Terminal Dashboard

- RuntimePipeline remains the Single Source of Truth for dashboard lifecycle
  and task projection.
- Live Dashboard polls read-only snapshots and never executes work, changes
  pipeline state, or consumes or alters approvals.
- Snapshot provider, polling controller, and terminal renderer are separated
  so a future Web Dashboard can consume the same structured projection.
- Progress is labeled as explicit pipeline/session state,
  lifecycle-derived state, or unavailable.
- Terminal live refresh supports bounded scripted use, Ctrl+C, and safe
  no-clear fallback without new dependencies.

## AFDE-3.3 Runtime Dashboard MVP

- Runtime Dashboard is available through the AFDE CLI in text or JSON form.
- The dashboard reads persisted RuntimeSession and RuntimePipeline snapshots;
  it does not own transitions, execute work, or duplicate orchestration.
- Runtime status, five delivery worker rows, pending approval, timeline,
  evidence artifacts, and repository status are included.
- The MVP is a local on-demand view; live web updates and multi-session
  aggregation remain outside this increment.

## AFDE-3.2 Codex Automation Bridge

- Structured `ToolAction` output is the canonical runtime automation path.
- File, command, test, and safe Git adapters reuse the existing execution and
  approval boundary.
- Exact context binding, action fingerprints, redacted evidence, and atomic
  duplicate-ID prevention are active.
- Mock AUTO/ASK/DENY demos and CLI evidence lookup require no external API.
- Merge, release, deployment, destructive Git, protected-branch push, and
  secret input remain unsupported.

## AFDE-3.1 Safe Auto Approval Engine

- Existing Approval Guardian and Controlled Execution policies are enforced
  together at the real runtime side-effect boundary.
- AUTO_APPROVE requires both policies and durable evidence; ASK_USER preserves
  exact action/context and waits; DENY and subsystem failures fail closed.
- Resume revalidates branch, cwd, repository, environment, task/session,
  action payload, target, and one-time approval state.
- Sprint Auto Runner and Sprint 5 lifecycle/handoff/revision behavior remain
  compatible without double execution.

## AFDE-3.0 Sprint 5

- Runtime lifecycle finalization and structured failure propagation are
  implemented from the verified Sprint 4 merge baseline
  `7546487699b79495fd4f8ad1b39bd06dd638e895`.
- `RuntimeTask` remains the lifecycle state owner and now persists validated
  terminal/pause state, ordered transitions, per-role attempts, normalized
  failures, and a derived final execution summary.
- Successful, revision, revision-exhaustion, required-role failure, invalid
  result, approval wait/resume, and approval rejection paths now finalize
  deterministically without replacing role results or result handoffs.
- AFDE-2.7 approval and Guardian semantics, controlled execution, Execution
  Truth, provider behavior, and Sprint 1-4 public contracts remain preserved.

## AFDE-3.0 Sprint 4

- Multi-Agent Result Handoff and QA Revision Loop is implemented on
  `feature/afde-3.0-sprint-4-result-handoff-qa-revision` from the verified
  Sprint 3 merge baseline.
- Typed Planner-to-Developer, Developer-to-QA, QA-to-Developer, and
  QA-to-Documentation result handoffs now persist producer/consumer roles,
  task identity, result reference, validation metadata, revision state, and
  append-only delivery history.
- Typed QA decisions persist acceptance, revision request, limit exhaustion,
  reason, count, configured maximum, and the source QA result reference.
- `RuntimeOrchestrator` owns handoff creation/delivery and QA decisions while
  retaining the existing pipeline, role executor, task, and context layers.
- Approval, Guardian, controlled execution, Execution Truth, provider
  behavior, and deterministic bounded revision limits remain unchanged.

## AFDE-3.0 Sprint 3

- Agent Role Execution is implemented on
  `feature/afde-3.0-sprint-3-agent-role-execution` from the verified Sprint 2
  merge baseline.
- Planner, Developer, QA, and Documentation now execute through one typed,
  provider-neutral `RoleExecutor` boundary requested by `RuntimeOrchestrator`.
- Typed role requests/results persist task, role, worker, state, output,
  evidence references, handoff, error, and append-only execution history.
- Role failures, invalid results, identity mismatches, invalid handoffs,
  missing evidence, and terminal execution fail through existing task/session
  and event semantics.
- AFDE-2.7 approval, Guardian, controlled execution, Execution Truth, provider
  behavior, and bounded QA revisions remain authoritative and unchanged.

## AFDE-3.0 Sprint 2

- The first real Multi-Agent Runtime Orchestrator is implemented on
  `feature/afde-3.0-sprint-2-runtime-orchestrator`.
- `RuntimeOrchestrator` now owns deterministic Planner, Developer, QA,
  Documentation, approval-boundary, and bounded revision routing through the
  existing `RuntimePipeline` and registered workers.
- Revision count, decisions, limits, and safe limit errors persist with the
  existing `RuntimeTask`; `WorkerContext` remains the canonical serialized
  handoff and approval-continuation context.
- Actual orchestration decisions are append-only event evidence alongside the
  existing task, pipeline, approval, provider, controlled-execution, and
  Execution Truth events.
- QA revision-controlled actions can pause and resume through the unchanged
  AFDE-2.7 approval boundary before returning to QA.

## AFDE-3.0 Sprint 1

- Multi-Agent Development Pipeline Foundation is implemented on
  `feature/afde-3.0-sprint-1-runtime-pipeline`.
- Planner-created tasks now carry explicit ownership and handoff metadata
  through Developer, QA, Documentation, and Runtime completion.
- Controlled actions enter the existing AFDE-2.7 approval boundary and resume
  into QA without changing approval records, binding, or consumption.
- Pipeline lifecycle and events are additive to the AFDE-2.9 task state engine
  and AFDE-2.8 Worker Context.

## AFDE-2.9

- Runtime Task and Worker State Engine is implemented on
  `feature/afde-2.9-runtime-task-state`.
- Planner output creates one persisted Developer task with validated state
  transitions, task history, runtime-owned evidence, and task-scoped events.
- Approval pause/resume uses `WAITING_APPROVAL` and `RESUMED` task states while
  retaining the exact AFDE-2.7 approval records, bindings, and single-use
  execution path.
- AFDE-2.8 Worker Context remains the sole Planner-to-Developer context layer.

## AFDE-2.8 PR-1

- Worker Context is implemented on
  `feature/afde-2.8-worker-context`.
- Planner output, task metadata, runtime evidence, and prior worker artifacts
  now move through one runtime-owned context to the Developer.
- Legacy mapping access and approval continuation restoration preserve the
  AFDE-2.7 provider, Guardian, controlled-execution, and Execution Truth paths.

## AFDE-2.7

- Human approval pause/resume is implemented on its feature branch.
- Existing-file writes persist exact `ASK_USER` state and remain unchanged until
  one bound approval is consumed.
- The Product Owner-gated live lifecycle completed with an exact LF payload,
  one runtime-observed bounded fixture test, and Execution Truth `VERIFIED`.
- The invalid provider payload from the earlier fail-closed attempt remains
  unapproved evidence; runtime data is excluded from the source commit set.

## AFDE-2.5

- Executable five-worker mock Demo operates without external API keys.

## AFDE-2.4

- Sprint Auto Runner implemented on a feature branch.
- Every Runner command is evaluated by Approval Guardian v2.
- ASK_USER state is resumable only with matching definition and context.
- Direct pushes to protected branches remain forbidden and merge remains a
  user-controlled operation.

## AFDE-2.3

- Approval Guardian v2 implemented on a feature branch.
- Command decisions use `AUTO_APPROVE`, `ASK_USER`, and `DENY` with fail-closed
  and deny-overrides behavior.
- Existing release approval workflows remain backward compatible.
- Central enforcement across every worker executor remains planned work.

## 현재 상태

| 항목 | 내용 |
|---|---|
| Version | v1.0.0 |
| Latest completed Sprint | AFDE-6.24 Generated Code Execution Safety |
| Current Sprint | AFDE-6.25 Truthful Session Results |
| Latest completed Capability | `CAP-PRODUCTIONADAPTERRUNTIMEEVENTSTREAM-0001` (`implemented`, `M3`) |
| Registered Capabilities | 24 |
| Current Baseline | `31cf47045bdacdcbec52971d0fa106428645f044` |
| Current Scope | Session status and verification label from observed evidence; no new Capability |

## 현재 진행

- Complete the high-grade reviews of AFDE-6.25 and wait for the Product Owner's
  merge approval.
- Next candidate: showing the new file content in the approval summary, as
  listed in `TECH_DEBT.md`. It needs its own approval.
