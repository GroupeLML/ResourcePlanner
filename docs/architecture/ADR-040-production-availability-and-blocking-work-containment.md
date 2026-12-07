# ADR-040 — Production availability and bounded blocking-work containment

Status: Accepted
Date: 2026-12-02
Architecture gate: ASTRA-910
Parent WorkItem: [#910](https://github.com/GroupeLML/ResourcePlanner/issues/910)
Reviewed main: 9b7d95c4530199b732ee482b12bdd65e05ff4163

Decision authority: explicit human Product Owner acceptance on 2026-12-02 of the complete ASTRA-910 architecture, quantitative acceptance contract and two physical qualification levels, canonical delivery subdivision, and documentation-only publication of this ADR, its implementation contract and architecture index.

Architectural acceptance does not mean implementation, physical qualification, release or merge acceptance. The current authorization is documentation-only; ASTRA-910 remains READY and 910A/910B/910D/910C remain BLOCKED until separate PO verification and reconciliation. The complete normative technical perimeter, evidence, budgets, residual limitations and STOP conditions are retained in the [ASTRA-910 reliability correction contract](ASTRA-910-reliability-correction-contract.md).

## Context

The December 2 production incident recorded in #910 confirms exhaustion of the application's SQLAlchemy QueuePool, with size 5, overflow 10 and a 30-second acquisition timeout. Long authentication waits, delayed SQL-independent health checks and batched completions support event-loop blocking as an amplification mechanism. They do not identify the first connection holders or initial starvation cause. Recovery preceded the recorded logout; a coordinator's long-running session is not established as the cause.

At the reviewed main and reported deployed source revision 5fc737e33042f8ada376bff0977a52a230295b8c, asynchronous authorization middleware directly invokes synchronous authentication and CSRF SQL operations. Public asynchronous OIDC login/callback contain further SQL transactions outside that middleware path. The SQL-independent /health handler is synchronous and therefore also depends on general worker availability.

PR #897 contains an offloading correction and six executed liveness/security tests at adcc213b3946f646aa2f9d1c429e6109d3ded9fe. It is a useful foundation, but its default-executor helper does not establish bounded admission, cover OIDC SQL blocks or prove real-health responsiveness under worker saturation. That PR remains independently blocked for #894 and must not be imported wholesale.

The application runs one backend process against an external SQL Server, sharing its pool among requests and background work. General framework workers, asyncio's default executor and ERP-owned workers have distinct admission and cleanup behavior. Existing DEV and PROD resources are shared; separate databases are not resource isolation.

## Decision

### 1. Deliver containment independently

Correct the confirmed asynchronous-to-synchronous SQL execution defect before requiring attribution of the original saturation. Retain synchronous domain/repository authority and the shared engine. Offload complete synchronous authentication SQL units while preserving their existing transaction boundaries and exact security/session contracts.

Adapt selected #897 ideas/tests to current main. Do not cherry-pick broadcast functionality, route permissions, presence, caches, retention, filtered-index settings, unrelated Planning optimization or diagnostic profilers. No existing #894 or #869 acceptance/gate is changed.

### 2. Bound execution and preserve cleanup ownership

HTTP composition owns a per-application four-slot security gate with fail-fast admission and zero waiting queue, together with a separate AnyIO worker limiter. It is independent of the default AnyIO limiter and asyncio default executor; do not change their process-wide limits. There is no new engine or per-request executor.

The four security slots are accepted initial containment limits, not demonstrated production capacity or reserved database connections. They still wait on the existing shared SQL pool. A missing OIDC session cookie must produce SQL-free rejection without security admission; it never creates an inferred principal or bypasses a custom resolver's authority.

Each whole synchronous unit creates, uses, exits its transaction and closes its SQLAlchemy Session in its worker. Do not pass a live Session or result iterator across the boundary. Retain admission until actual worker completion, including cancellation, disconnection and shutdown. Cleanup must not need a fresh security slot or a token from an exhausted business worker limiter. Preserve the framework's independent dependency-exit mechanism and ADR-033 scheduler ownership.

No worker/connection is held while awaiting provider HTTP or admission. Avoid nested offloads. Stop new admission during shutdown, prove owned work has drained before engine disposal, and report unresolved drain rather than calling a cancelled waiter completed work. Browser cancellation cannot prove a DBAPI operation stopped or undo a committed transaction.

### 3. Separate process liveness and database readiness

Make /health a small asynchronous, SQL-independent handler requiring no worker token. A successful liveness response is not database readiness or successful authentication.

Use one independently admitted readiness execution slot and separate worker limiter, zero queue. Preserve exact SQL connectivity/schema checks; occupied/unavailable readiness returns not-ready/503. Include QueuePool acquisition failure classification rather than treating it as a DBAPIError.

### 4. Cover OIDC and preserve security semantics

Phase 1 includes offloading whole login-transaction creation, callback state consumption, preprovisioned identity linkage and server-session creation transactions. Keep provider HTTP asynchronous and release each SQL unit's slot before it. Preserve one-time state, browser binding, PKCE, nonce/signature validation, AppUser identity/activation/roles, audit, session expiry/revocation, cookie flags, CSRF and RBAC.

Existing synchronous logout/break-glass routes already use framework workers. Preserve their transaction, scrypt/rate-limit, audit and cookie behavior; do not add nested offloads or gate their dependency cleanup. Add narrowly typed availability handling/coverage without redesigning those contracts.

Admission full/closing and recognized auth-path SQL infrastructure unavailability return safe 503 service_temporarily_unavailable with Retry-After: 2. Do not clear cookies or convert infrastructure failure into invalid identity. Preserve authoritative 400/401/403, break-glass 429 and identity/integrity failures. Do not relabel arbitrary exceptions as overload and do not replay mutations.

### 5. Keep timeout meanings distinct

Retain existing pool capacity 5+10 and the 30-second acquisition timeout. Do not change serving-process count, Nginx settings, SQL database options or scheduler authority. Acquisition timeout is neither query/commit/rollback timeout nor complete-request deadline. A pure pool-acquisition failure must terminate within the accepted 35-second test budget; arbitrary driver stalls remain an explicit limitation.

Do not wrap noncancellable synchronous SQL in an outer coroutine timeout and claim the thread stopped. Visibly occupied slots contain unresolved work until genuine completion. Retain existing commit semantics after response loss, including the distinction between persisted AuthSession rows and leaked live SQLAlchemy Sessions/connections.

### 6. Include bounded telemetry and evidence-driven correction

Containment includes minimal bounded, privacy-safe execution/error/event-loop telemetry. Detailed acquisition, occupancy, ongoing/completed connection hold and worker/request/background ownership follow in 910B. Acquisition begins at actual acquisition, not Session construction; checkout events alone do not measure waiting. Current cursor/HTTP-header timings are not full fetch, complete-body or cleanup measurements.

Keep fixed cardinality, monotonic measurements, bounded nonblocking export and the accepted accuracy/overhead budgets. Instrumentation cannot add SQL probes, raw SQL/parameters, identities, addresses, tokens/session identifiers/credentials or business data. Preserve audit durability separately; slow/failed diagnostic output cannot block serving/cleanup. Missing/censored evidence fails qualification rather than granting acceptance.

Identify actual saturation contributors before selecting root-cause-specific optimization in 910C. Investigate Planning fan-out/overlap, transaction residence, SQL waits, cancellation, workers and ADR-033 background work. No arbitrary pool/worker expansion, forced periodic logout or broad async database rewrite is authorized.

### 7. Bound frontend authentication recovery

910D follows containment without requiring 910C completion. Bound /auth/me through complete body consumption at 10 seconds and show the unavailable UI within 10.5 seconds in the active-browser test. Distinguish deadline from lifecycle cancellation so loading always ends correctly.

Use intelligible French service-unavailable messaging and explicit Réessayer for the safe authentication GET. One in-flight attempt per document; no periodic/focus/wake retry loop, automatic OIDC redirect, false logout or mutation replay. Preserve known identity only for display while disabling privileged mutations when authorization is unverified; authoritative server authentication and permission decisions remain decisive. Reject stale attempt/identity responses. Separate recognized provider transport failures from actual invalid-token failures without replaying consumed OIDC state.

### 8. Preserve separate delivery and qualification gates

Canonical #851 contains four independently mergeable slices under parent #910, in order **910A containment → 910B observability → 910D frontend recovery → 910C evidence-driven correction**. Parallel progress after containment requires separate PO authorization. Delivering 910A alone does not complete parent #910.

910A requires deterministic old-mechanism/candidate-liveness, security and cleanup proof, actual relevant SQL coverage and a separately authorized bounded DEV containment qualification. The limited healthy authentication cohort must meet its budgets with zero unexpected admission rejections. It does not require completing the sustained representative campaign first.

Sustained representative A-B-B-A reliability acceptance remains mandatory for the relevant subsequent corrective scope, with complete workload accounting and independently passing candidate absolute budgets. A failing control is not a waiver. The full quantitative matrix in the linked contract is accepted, including the explicitly adopted ordinary SQL-backed route budgets and observability accuracy/overhead limits; this transfers no historical execution result.

Existing DEV is a conditional venue without an assumed additional database. Before physical testing require a separately approved envelope, operator/IT authority, named stop/recovery owner, protected DEV backup and restoration evidence, positively identified test sessions, fresh protected-service telemetry and numerical abort limits. Proposed protective limits still requiring IT approval remain conditional. No PROD/ERP load test, database access or qualification is authorized by this publication.

## Alternatives considered

- **Unchanged whole-PR #897 extraction:** rejected; imports unrelated broadcast work and leaves OIDC, admission, real-health and cancellation-proof gaps.
- **Bare shared/default offloading:** rejected as the containment contract; moving work alone does not bound submission or protect cleanup/probe scheduling.
- **Pool/worker expansion, longer proxy timeout or additional infrastructure first:** not justified by current attribution; changes capacity or masks failure without fixing the confirmed execution edge.
- **Authorization caching or periodic logout:** rejected as this correction; changes session/security behavior without establishing the starvation cause.
- **Broad asynchronous database rewrite:** deferred; substantially larger than the demonstrated defect and unnecessary for independent containment.
- **Wait for complete native/SQL root-cause proof before containment:** rejected; the reachable blocking defect supports a bounded independently validated correction now. Mechanism-specific optimization still needs evidence.

## Consequences

### Positive

- SQL/auth acquisition waits no longer need to halt the event loop under the specified mechanism; process liveness is independently serviceable.
- Execution, ownership, overload and recovery have explicit measurable bounds while existing business/security authority is preserved.
- Containment, observation, user recovery and causal correction are separately reviewable/deliverable without importing #894 or interrupting #869.

### Trade-offs and limitations

- SQL unavailability may still prevent authenticated operations; controlled overload can correctly return bounded 503 responses.
- Four security slots and one readiness slot constrain work, not database capacity or reservation. Healthy cohort acceptance must prove the accepted envelope.
- Python cancellation cannot forcibly stop running synchronous DBAPI work. Driver/rollback stalls and unresolved shutdown ownership remain visible limitations requiring evidence/operator handling.
- A network/client timeout cannot atomically reverse a committed login/link/session/mutation; safe recovery must preserve authoritative state and avoid replay.
- Existing synchronous performance-log I/O remains a known containment limitation until detailed observability delivery; no claim that Phase 1 removes every event-loop blocker.
- Shared-host off-hours results establish only recorded conditions; production capacity claims require representative competing-load/headroom evidence.

## Implementation notes

The [implementation contract](ASTRA-910-reliability-correction-contract.md) retains exact source/CI evidence, approved file perimeters, complete acceptance matrix, measurement definitions, qualification profiles, production/rollback controls and STOP conditions. This ADR and contract are the accepted target; code/tests remain the authority for actual implemented behavior.

910A is provisionally **HIGH** production risk with **SPECIAL RUNBOOK REQUIRED**, exact-head Architect conformance and final exact-head PMRA before human merge/release. No schema migration or backfill is proposed. Verify drain/readiness and PREV compatibility; rollback is expected to preserve schema/state compatibility but is not proven. Rollback to the reported production revision restores the known blocking defect. No automatic downgrade, session deletion, forced logout, pool-disposal cure or mutation replay.

Assess this documentation PR's own production impact separately; it changes no runtime behavior. Each implementation slice, physical test, deployment and subsequent reconciliation requires its own explicit authorization. Stop after the documentation-only PR handoff; no automatic gate completion, slice promotion, implementation, merge or auto-merge.

## References

- [Issue #910](https://github.com/GroupeLML/ResourcePlanner/issues/910); AGENTS.md sections 3B/3C/3D, 6, 13/14, 19, 22/23.
- [ASTRA-910 reliability correction contract](ASTRA-910-reliability-correction-contract.md).
- ADR-011, ADR-012, ADR-014, ADR-027, ADR-030, ADR-033 and ADR-038; ASTRA-894 implementation contract.
- [Pinned #897 foundation](https://github.com/GroupeLML/ResourcePlanner/tree/adcc213b3946f646aa2f9d1c429e6109d3ded9fe); [historical CI #3247](https://github.com/GroupeLML/ResourcePlanner/actions/runs/45381834289).
- [Conditional DEV venue and prior SQL-backed route-budget authority](https://github.com/GroupeLML/ResourcePlanner/issues/894#issuecomment-7143993151).
- [AnyIO worker execution/cancellation](https://anyio.readthedocs.io/en/stable/threads.html); [Starlette worker sharing](https://starlette.dev/threadpool/); [SQLAlchemy QueuePool](https://docs.sqlalchemy.org/en/20/core/pooling.html).

## Amendment 2026-12-03 — Authentication result ownership and abandonment

Status: Accepted amendment
Date: 2026-12-03 (America/Toronto)
Decision authority: explicit human Product Owner approval of the Primary Architect's bounded ownership assessment, Option B's owned/borrowed semantics expressed through Option C's immutable per-producer registration, the compatibility narrowing, registered borrowed Future/Task shielding, and temporary preservation of unstaged composition. The PO separately authorized documentation-only publication of this amendment and the corresponding ASTRA-910 contract amendment on the existing branch and Draft PR #914. No corrective implementation is authorized by this publication.

### Reason and precise supersession

At rejected implementation head 857e34135f654c91437bd049f9c2f2009902d98f, `AuthResolverResult` and `CsrfGuardResult` accept arbitrary `Awaitable` results and successful consumption supports them. `_invoke` registers abandonment cleanup only for native coroutines. Independent resolver-shaped and CSRF-shaped wrapper experiments reproduce 910A.2a-F01: requester cancellation before worker return can leave a contained native coroutine unstarted and unclosed after worker admission drains. This is an ownership-contract defect, not proof of SQL leakage, authorization bypass, transaction failure or the original starvation trigger.

This amendment supersedes the unrestricted compatibility interpretation of the original ASTRA-910 section 5, 910A source-perimeter phrase **"exact-once sync/awaitable support"**. The section 3 statement that the inspected #897 source **"retains the sync/awaitable protocol"** remains historical source evidence; it is no longer a promise of unrestricted result compatibility for bounded execution. This amendment supplements this ADR's Decision 2 cleanup and Decision 4 security contracts with explicit result ownership. All other original decisions, historical evidence and accepted budgets remain in force. It does not amend ADR-038 or reopen #894.

### Approved decision

Bounded authentication execution requires a validated producer declaration before invocation. Supported results are detached immediate values, fresh exclusively transferred native coroutines, explicitly owned custom awaitables with a safe nonexecuting abandonment operation, or explicitly borrowed serving-loop Futures/Tasks with an independent completion owner.

A single atomic claim transfers consumption responsibility. Before claim, the handoff owner performs exactly one permitted disposal attempt for owned asynchronous results; after claim, ordinary consumption governs cleanup. Registered borrowed work is shielded from requester cancellation and remains externally owned.

Undeclared opaque-awaitable compatibility is removed from bounded execution. Invalid configuration is rejected before invocation; runtime producer violations fail closed without a universal disposal promise. Worker completion, asynchronous result disposition and transaction outcome remain distinct. Accepted BlockingWork, security authority and SQL ownership invariants remain unchanged.

The [complete normative amendment in ASTRA-910 section 11](ASTRA-910-reliability-correction-contract.md#11-amendment-2026-12-03--authentication-result-ownership-and-abandonment) is part of this decision. It includes both complete result-form and ownership matrices, declaration/validation timing, producer construction and publication duties, the atomic PENDING-to-CLAIMED boundary, disposal failure, borrowed cancellation, unsupported producer limits, shutdown acknowledgement, migration and the executable acceptance matrix.

### Required consequences and boundaries

- One small immutable registration binds the producer to STANDARD, OWNED_CUSTOM or BORROWED_FUTURE semantics and its declared disposer or external owner. Unknown, missing or incomplete registration fails before producer invocation, producer-specific prechecks and worker admission. There is no automatic STANDARD assumption, annotation-based proof or invocation-based discovery.
- Registration governs ownership, not execution or security authority. Actual native async functions and native async bound methods execute on the serving loop; synchronous functions, wrappers, partials and other callable invocation execute within the bounded security worker. Returned asynchronous bodies execute on the serving loop. Native async bodies produce the declared immediate result. Preserve exact OIDC implementation identity and its SQL-free prechecks after registration validation.
- Publication transfers custody and pre-claim disposition responsibility to the per-call handoff cell. Atomic claim and abandonment are mutually exclusive. A claimed result never receives pre-claim disposal. Native CORO_CREATED state is necessary but cannot prove exclusivity.
- Owned custom disposal is explicitly declared, synchronous, nonblocking, serving-loop-affine and nonexecuting with respect to the abandoned authentication body. It covers the complete owned result, including contained unstarted coroutines, requires no new SQL, worker token, security admission or detached task, and declares no exception and a None return. Exactly one attempt is required, not guaranteed successful disposal. Failure preserves the original requester cancellation/error, records a bounded privacy-safe unresolved outcome and never triggers retry or a false clean-recovery claim.
- The external owner retains borrowed work and a strong reference, observes completion and exceptions, and governs its independently bounded lifecycle. Verify actual serving-loop affinity before consumption. Pre-claim abandonment leaves the source untouched; after claim, explicit shielding prevents requester cancellation from cancelling the registered source. External-owner cancellation still propagates normally. The PO intentionally approves this change from previous direct-await cancellation behavior. Shielding must not schedule an opaque awaitable implicitly.
- Invalid configuration is rejected before invocation/admission. An unsupported result from a registered producer is a runtime contract violation: prevent authorization, preserve the programming-error path and record only bounded privacy-safe technical outcomes. Do not convert it to authoritative 401/403 or recognized infrastructure 503, clear cookies, fall back, replay, or infer disposal from arbitrary internals or method names. Uncooperative extension code cannot receive a universal disposal guarantee.
- Actual worker completion, asynchronous handoff/result disposition, external-owner completion and SQL transaction/cleanup outcome require distinct evidence. BlockingWork.drain() proves its accepted worker-ownership condition only. The serving loop stays alive until required handoff/disposal acknowledgements are observed; scheduling is not execution. Failed delivery, rejected scheduling, disposal failure or missing acknowledgement remains unresolved. Do not move loop-affine disposal into a worker or revoke a legitimate claim when admission closes. 910A.3 must integrate these obligations and actual worker-outcome telemetry independently of cancelled requesters. No new general executor, generic registry or lifecycle framework is approved.

The compatibility change is material to the supported Python composition/extension contract. Previously successful opaque-awaitable consumers must migrate to an approved owned or borrowed declaration. Inspected OIDC, local-development, development-switcher, static and E2E callers need no opaque/shared-Future result behavior, but external consumers cannot be ruled out. Native/immediate behavior is retained with explicit registration at bounded activation. The temporary unstaged `blocking_work=None` path remains compatible during R1; it is never a fallback after bounded admission or policy rejection. Production activation and audited caller registration belong to separately authorized 910A.3.

### Publication and remaining gates

This is the approved architecture publication, not a correction or acceptance of rejected 910A.2a. 910A.1 remains ACCEPTED; 910A.2a original publication and applicable CI were accepted, complete bounded conformance remains REJECTED, and 910A.2a-F01 remains OPEN. R1 implementation is suspended pending independent PO verification of this durable publication and separate bounded DEV authorization. Its minimum correction perimeter is `app/server/security.py` and `tests/test_server_security_910a.py`; preserve accepted BlockingWork and its twelve foundation methods, oidc.py, http.py, workflows and production composition. Stop for separate authorization if that perimeter is insufficient.

The original four security slots, independent readiness slot, zero queue, worker/pool/timeout/infrastructure settings, whole worker-owned SQL lifetimes, quantitative/privacy budgets and integrated evidence requirements are unchanged. Actual assembled F01/F02 proof, relevant live SQL CI, physical DEV qualification and final production runbook remain outstanding. The initial SQL starvation cause remains unresolved. Whole-910A risk remains HIGH / SPECIAL RUNBOOK REQUIRED.

Only this ADR and the existing ASTRA-910 contract change in this publication; the living PR description records exact commit/tree/blob identities and historical versus current validation. No new ADR number, document, PR, source/test change, workflow wiring, main synchronization, roadmap mutation, later-phase implementation, shared database access, qualification, deployment, Ready transition, merge or auto-merge is authorized. Original December 2 status snapshots and publication instructions above remain historical; canonical #851 supplies current state and this amendment does not mutate it.
