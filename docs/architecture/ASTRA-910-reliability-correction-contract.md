# ASTRA-910 — Production reliability correction and acceptance contract

Date: 2026-12-02 (America/Toronto)
Architecture: [ADR-040](ADR-040-production-availability-and-blocking-work-containment.md), Accepted
Parent Issue: [#910](https://github.com/GroupeLML/ResourcePlanner/issues/910)
Reviewed main: 9b7d95c4530199b732ee482b12bdd65e05ff4163

Decision authority: explicit human Product Owner acceptance on 2026-12-02 of the complete ASTRA-910 architecture, quantitative acceptance budgets and two physical qualification levels, canonical delivery subdivision, and documentation-only publication of the ADR, this contract and architecture index.

The architecture and numerical requirements below are accepted. They are implementation targets, not claims that the target behavior exists or has passed physical validation. This publication authorizes no application implementation, database access, load generation, qualification, deployment, merge, roadmap mutation or automatic next-slice execution. The PO separately authorizes each action under AGENTS.md. ASTRA-910 remains READY and all four delivery slices remain BLOCKED at this documentation checkpoint; publication alone does not complete the gate.

This contract formalizes the complete accepted technical assessment. Its supporting source was ASTRA-910-architectural-assessment-and-proposed-contract.md, 47,959 UTF-8 bytes, SHA-256 4a15d25f7838dbc561f3d38b8d8d1633b452bf5d585bef777564cc2c7a624cdd. Technical decisions, evidence boundaries, perimeters, budgets, residual limitations and STOP conditions are retained here; accepted decisions replace the assessment's proposal labels. The ADR holds the durable decision without publishing a fourth duplicate assessment.

## 1. Verified authority and limits of evidence

| Authority | Independently observed result |
| --- | --- |
| Live AGENTS.md | Blob bfc46be93c6ddffdee66f8479b24887f67c1973a; reread current instructions, especially sections 3B/3C/3D, 6, 13/14, 19, 22/23. |
| Current main | 9b7d95c4530199b732ee482b12bdd65e05ff4163; tree 2926a8b9664a5510f3897ddb2caef90e631252e0. |
| Reported production source revision | 5fc737e33042f8ada376bff0977a52a230295b8c exists. main is 10 commits ahead; the complete comparison contains no backend/authentication changes. |
| Direct deployed/main checks | security.py blob 427d0cb0957a2d5cbcec73bcf32e637f72d0aa5e; oidc.py a5a185a2fa146da88bba1dbb2752016de526ae5e; routes_auth.py 4f67cfa444aa598906aa2ceb7c5ff604c6623407 are identical at both refs. |
| PR #897 | OPEN, Draft, unmerged; issue/894-emergency-broadcast; head adcc213b3946f646aa2f9d1c429e6109d3ded9fe; recorded PR base 5fc737e33042f8ada376bff0977a52a230295b8c. |
| PR #905 | OPEN, Draft, unmerged; head d73d98910c35494f64c938f852b1c06a8799b2db; base 9b7d95c4530199b732ee482b12bdd65e05ff4163. Independently managed #869 delivery; no mutation authorized. |
| Canonical #851 | updated_at 2026-12-02T17:38:42Z; ASTRA-910 READY/PARALLEL; 910A, 910B, 910D and 910C BLOCKED/PARALLEL in that order; ASTRA-869 DONE; 869 READY/MAIN; ASTRA-894 DONE; 894 BLOCKED/PARALLEL; 907 DONE/PARALLEL; 898 BLOCKED/MAIN. The former unsliced 910 WORK entry is absent; parent Issue #910 remains OPEN and is the common authority. |
| Issue #910 | OPEN; incident summary, product objective and explicit exclusions match the supplied assessment request. |

The running production container/image was not independently inspected: the production revision is operator-supplied and corroborated against repository source, not a fresh host attestation. The four raw performance logs and Docker logs were not attached to this assessment; their numerical results are incident evidence supplied by the PO and recorded in #910, not a new independent reanalysis.

During the original architectural assessment, source reconstruction was limited to read-only inspection; no SQL connection, workload generation, repository write, PR change, deployment or host change was performed. SQLAlchemy was unavailable in that assessment environment and repository unit/integration suites were NOT RUN locally. Exact historical CI execution was inspected where stated below. The separately authorized publication uses a verified full checkout for documentation validation only; its actual validation and published identity belong in its PR record. No application/SQL validation result is inferred from documentation checks.

### Incident conclusions

The supplied Docker exception establishes exhaustion of the application's QueuePool: 5 persistent plus 10 overflow connections, 30-second acquisition timeout. It does not establish exhaustion of SQL Server's global connection capacity.

The incident summary records 6,654 performance samples, 53 backend 500s including 51 TimeoutError records, 49 auth failures around 30 seconds with zero recorded SQL statements, very long Planning/health intervals and batched completions. Treat these as backend instrumentation observations. Proxy 504s, browser elapsed time, time before middleware entry and post-response cleanup need separate accounting.

A synchronous SQL checkout on the event loop is a confirmed reachable source defect. Its ability to delay unrelated requests is a direct consequence of that source. The incident pattern strongly supports amplification through this defect; it does not prove the initial owner of any connection, an exact ownership timeline, a leak, SQL blocking, GIL/ODBC contention or a particular user's responsibility.

The recorded recovery precedes the recorded 11:36:45 logout. A long-lived browser session is not established as the cause. A durable AuthSession row does not, by itself, own a continuously checked-out SQL connection.

## 2. Exact source findings and reachability

All main links below are pinned to 9b7d95c4530199b732ee482b12bdd65e05ff4163.

| Path / source | Reachability and consequence |
| --- | --- |
| [security.py:238](https://github.com/GroupeLML/ResourcePlanner/blob/9b7d95c4530199b732ee482b12bdd65e05ff4163/app/server/security.py#L238), :245, :266 | Async middleware directly calls synchronous resolver and CSRF guard before testing whether the returned value is awaitable. Awaitability detection occurs after synchronous work has already run. Every protected API request can reach the resolver; authenticated unsafe OIDC/break-glass requests can reach CSRF SQL. |
| [oidc.py:89](https://github.com/GroupeLML/ResourcePlanner/blob/9b7d95c4530199b732ee482b12bdd65e05ff4163/app/server/oidc.py#L89), :154 | Missing cookie returns before SQL. A supplied opaque token enters a short-lived SQLAlchemy Session; principal resolution queries AuthSession/AppUser and related identity data. CSRF validates cookie/header/origin first, then uses its own SQL Session. |
| [routes_auth.py:80](https://github.com/GroupeLML/ResourcePlanner/blob/9b7d95c4530199b732ee482b12bdd65e05ff4163/app/server/routes_auth.py#L80), :108 | Public async login directly creates a SQL login transaction. Public async callback directly consumes state, links/resolves the preprovisioned identity, and creates the server session. Public middleware bypass means ordinary resolver offload cannot protect these SQL blocks. |
| [oidc.py:101](https://github.com/GroupeLML/ResourcePlanner/blob/9b7d95c4530199b732ee482b12bdd65e05ff4163/app/server/oidc.py#L101), :120, :133, :179 | Login creation, state consumption, session creation and revocation use explicit context-managed transactions. Move whole units of work; do not create a Session on the loop and use/close it in a different worker. LoginTransactionRecord is already a detached value object. |
| [routes_auth.py:243](https://github.com/GroupeLML/ResourcePlanner/blob/9b7d95c4530199b732ee482b12bdd65e05ff4163/app/server/routes_auth.py#L243) and routes_break_glass.py:47 | Logout and break-glass login are synchronous route functions, already dispatched through the framework's worker mechanism. They do not have the direct async-to-sync SQL defect. Preserve their transaction, rate-limit, audit and cookie contracts. They still share SQL capacity and require failure/recovery coverage. |
| [http.py:159](https://github.com/GroupeLML/ResourcePlanner/blob/9b7d95c4530199b732ee482b12bdd65e05ff4163/app/server/http.py#L159), :255 | Synchronous yield dependencies create request-owned transactions and yield repositories/facades sharing the request dependency. Planning and other business route functions are synchronous. Request work, dependency exit and actual checkout/return must be distinguished. |
| [session.py:13](https://github.com/GroupeLML/ResourcePlanner/blob/9b7d95c4530199b732ee482b12bdd65e05ff4163/app/infrastructure/sql/session.py#L13), :53 | create_engine has no explicit runtime pool override. transactional_session closes in finally. Constructing a Session is not itself a checkout; the first database use is relevant. Context-managed cleanup exists; a production leak is not proven by exhaustion alone. |
| [http.py:759](https://github.com/GroupeLML/ResourcePlanner/blob/9b7d95c4530199b732ee482b12bdd65e05ff4163/app/server/http.py#L759) | /health is SQL-independent but currently synchronous, so it can queue behind the general worker limiter. Make its small handler async in containment; testing an async substitute alone misses this production path. |
| http.py:767; readiness.py:36 | /ready really checks SQL connectivity/schema. It must remain distinct from liveness. QueuePool TimeoutError is not a DBAPIError, so the current readiness wrapper does not classify that exception as database_unavailable. |
| [http.py:645](https://github.com/GroupeLML/ResourcePlanner/blob/9b7d95c4530199b732ee482b12bdd65e05ff4163/app/server/http.py#L645); erp_sync_orchestration.py:143 | Scheduler ticks use asyncio.to_thread, while the orchestrator owns a one-worker executor and heartbeat work. They share the SQL engine. Startup reconciliation/shutdown are synchronous lifecycle work. Preserve ADR-033 fencing/recovery and investigate occupancy without changing scheduler policy in containment. |
| [performance.py:127](https://github.com/GroupeLML/ResourcePlanner/blob/9b7d95c4530199b732ee482b12bdd65e05ff4163/app/server/performance.py#L127), :307, :349 | Existing cursor timings omit checkout wait and do not measure complete fetch/connection residence. Async middleware performs synchronous JSONL rotation/write. This is another reachable blocking path, not an established incident cause. Its call_next timing is not a guaranteed complete-body or final-cleanup boundary. |
| [AuthContext.tsx:30](https://github.com/GroupeLML/ResourcePlanner/blob/9b7d95c4530199b732ee482b12bdd65e05ff4163/frontend/src/AuthContext.tsx#L30); auth-api.ts:90 | Startup waits on /auth/me with lifecycle cancellation but no elapsed deadline. AbortError is ignored and finalization checks the same signal: simply adding a timer to that controller would risk retaining loading=true. |
| [PlanningPage.tsx:1272](https://github.com/GroupeLML/ResourcePlanner/blob/9b7d95c4530199b732ee482b12bdd65e05ff4163/frontend/src/PlanningPage.tsx#L1272) | One current Planning load starts up to six parallel reads: snapshot, actions, capacity, resources (permission-dependent), resource order and resource classes. Cleanup aborts browser requests. This proves potential fan-out, not that server SQL stopped or that this fan-out caused the incident. |
| infrastructure/acumatica/oidc.py:183–306 | Provider discovery/token/JWKS I/O uses AsyncClient with a configured 10-second HTTPX timeout. Keep that I/O asynchronous. A per-HTTPX-operation timeout is not a whole-login deadline. Token validation also performs bounded synchronous CPU work; no incident attribution to it is established. |

The installed review environment has FastAPI 0.141.1, matching the repository pin. Its dependency exit helper uses a separate exit limiter specifically to avoid pool/worker deadlocks. Preserve that mechanism and verify the candidate's actual package identities. Starlette/AnyIO runtime identities in the deployed image still require operator evidence; a local installation is not that evidence.

## 3. Reuse decision for #897

**Accept the principle and selected tests as a foundation; require adaptation rather than wholesale cherry-pick.**

At adcc213b3946f646aa2f9d1c429e6109d3ded9fe:

- security.py offloads ordinary synchronous resolver/CSRF calls through run_sync_cancellation_safe and retains the sync/awaitable protocol.
- concurrency.py uses asyncio.to_thread, context propagation, shield and a drain after one cancellation.
- Ordinary authorization and CSRF decisions are preserved by six focused tests.
- The helper uses asyncio's default executor, also used by scheduler ticks; worker count bounds running threads but does not establish bounded submission/admission.
- The post-cancellation await is not shielded again. Repeated cancellation/AnyIO task-group shutdown needs its own proof and must not return a permit while the worker still owns SQL.
- OIDC login/callback are unchanged. They remain blocking SQL paths.
- The liveness test app defines an async /health; it does not test the synchronous production health handler or general-worker saturation.
- Emergency-route permission branches, feature errors, broadcast admission, presence/cache/retention, filtered-index SET changes, Planning optimizations and diagnostics are outside the extraction.

Historical evidence verified: [CI #3247](https://github.com/GroupeLML/ResourcePlanner/actions/runs/45381834289), head adcc213…, Python shard 0 job 138402614980 contains actual PASS lines for all six OrdinarySecurityOffloadTests, not a no-op. Shard 0 reports 1,396 run / 47 skipped; shard 1 1,168 run / 25 skipped. These are historical counts, not candidate acceptance. Ordinary jobs passed; the overall run failed its separate GDB capability job. No #894 gate is reopened or waived.

Accepted ADR-038 / ASTRA-894 already require auth offload, thread-owned Sessions and cancellation-aware feature ownership. The later accepted #894 evidence boundary leaves initial starvation unresolved and does not authorize importing its diagnostic apparatus. The November 24 PO record provides a conditional DEV venue and approved rp894-sql-ordinary-v1 route budgets. That is reusable design evidence, not authorization to run #910 tests.

## 4. Architectural decisions

| Decision | Accepted contract |
| --- | --- |
| D01 — independently deployable containment | Phase 1 covers every identified runtime async-to-sync authentication SQL edge, real liveness, isolated bounded security admission, readiness overload handling and minimal safe telemetry. It does not wait for identification of the original 15 holders. |
| D02 — ownership | HTTP composition owns per-application gates/limiters and their lifecycle. Domain/repositories remain synchronous and authoritative. Reuse the existing engine and transaction boundaries. No authentication cache, new engine or per-request executor. |
| D03 — security execution | Use an application-owned AnyIO worker limiter with an initial limit of four security units, separate from the default AnyIO limiter and asyncio default executor. A separate fail-fast four-slot gate bounds accepted/submitted work; no waiting queue. The human PO approved these initial containment limits. They are not proven capacity settings or reserved SQL connections; executable validation is still required. |
| D04 — probe execution | /health uses no SQL or worker token. /ready uses its own single-slot gate/worker limiter, no queue, and returns not-ready/503 when occupied or SQL unavailable. It still checks exact schema when admitted. A successful /health never declares SQL healthy. |
| D05 — cleanup | Each new synchronous unit creates, uses, rolls back/commits and closes its own Session in the worker. Cleanup never reacquires the security gate/default worker token. Keep existing FastAPI dependency-exit independence. Permits reflect actual worker completion, including repeated cancellation, disconnect and shutdown. |
| D06 — OIDC | Include login-transaction creation, callback state consumption, identity linkage and server-session creation in Phase 1. Each whole existing transaction is offloaded. Release its slot before awaiting provider HTTP. Preserve one-time state, browser binding, PKCE/nonce/signatures, preprovisioned AppUser policy, audit, cookie flags, TTL, RBAC and CSRF. |
| D07 — errors | Admission full/closing: 503 service_temporarily_unavailable, Retry-After: 2. Recognized pool acquisition timeout/unavailable connection in these auth/probe paths: safe 503; no cookies cleared. Preserve true 401/403 and break-glass 429. Do not translate arbitrary SQL/identity/integrity failures into overload. No automatic replay. |
| D08 — execution timeouts | Keep current 30-second pool acquisition timeout and all runtime capacity/proxy/worker settings. It is not a query, commit, rollback or HTTP deadline. Do not add wait_for around noncancellable SQL and pretend the thread stopped. A pure acquisition-failure test must terminate within 35 seconds; arbitrary driver stalls are an explicit residual limitation. |
| D09 — telemetry | A minimal subset accompanies Phase 1; detailed pool-holder observability is Phase 2. Instrumentation cannot acquire SQL or depend on an exhausted business/security executor. |
| D10 — delivery units | Separate independently mergeable WorkItem slices/PRs are required for containment, observability, evidence-driven correction(s) and frontend recovery. Canonical #851 contains 910A, 910B, 910D and 910C under parent #910, in that order. Each slice remains separately authorized; parent #910 is not complete merely because 910A is delivered. |
| D11 — durable decision | Accepted ADR-040 and this implementation/acceptance contract establish the cross-cutting decision; the architecture index links both. ADR-038 and all #894 delivery gates remain unchanged. |
| D12 — release risk | Phase 1 risk HIGH because execution, authentication and shutdown ownership change. SPECIAL RUNBOOK REQUIRED pending exact-head review. No schema/data migration is proposed. A final PMRA is required on each actual merge head. |

A distinct AnyIO limiter is an admission partition, not a physically reserved SQL connection or a new serving process. Security units can still wait for the same exhausted 15-connection pool. Four security slots plus one probe slot do not reserve five database connections. They bound the new waiting work and preserve scheduling opportunities elsewhere.

Missing-cookie rejection must stay SQL-free and must not queue for a security slot. Implement this in the known OIDC resolver/precheck contract; do not bypass arbitrary custom resolvers or infer a principal. Cheap CSRF rejection stays cheap; successful validation remains authoritative SQL work.

Existing synchronous logout/break-glass/business routes remain in the framework's execution model for Phase 1. Do not wrap them in nested thread offloads or put request dependency exits behind the new security gate. Cover their cleanup and typed infrastructure failures; migrate their execution only if a separate finding justifies it.

## 5. Revised phased delivery

The approved canonical order is **910A → 910B → 910D → 910C**. Parallel progress after containment requires separate PO authorization. Frontend recovery does not require completion of 910C. Corrective optimization requires new causal evidence and a separately bounded authorization. Parent Issue #910 remains incomplete until its applicable slices and delivery gates are actually satisfied.

### 910A — Outage containment (Phase 1)

Minimum source perimeter:

- New app/server/concurrency.py: bounded per-app security/probe execution, cancellation/ownership contract; adapt ideas from #897.
- app/server/security.py: synchronous resolver/CSRF offload, exact-once sync/awaitable support, fail-closed structured availability failures.
- app/server/oidc.py and app/server/routes_auth.py: no-cookie fast path and whole SQL transaction units off the loop; retain native async provider I/O.
- app/server/http.py: construct/pass app-owned policies, async /health, admitted /ready, owned-worker drain before engine disposal; preserve ERP lifecycle semantics.
- app/server/readiness.py: distinguish pool timeout/known infrastructure unavailability from schema/readiness failures.
- app/server/performance.py and a narrowly scoped diagnostic helper if needed: minimal telemetry below.
- Relevant tests plus a focused new containment test module and a small qualification/operations document.
- routes_break_glass.py only for narrowly typed availability mapping if a common auth error handler cannot cover it safely; no hashing/rate-limit/audit redesign.
- No pool/SQL model/repository behavior, Planning implementation, provider protocol, frontend feature, dependency-version, Nginx or worker-count change.

Minimum telemetry: active security/probe units, admission rejections, actual worker completions/cancellation-drains, recognized acquisition failures, safe operation/outcome and event-loop lag. Use monotonic time and fixed labels; the lag sampler is 100 ms, no SQL. Maintain constant-space aggregates, at most 32 operation labels, <=2 MiB extra memory. Export at most one aggregate per minute and a bounded first incident transition through a nonblocking diagnostic sink. Any new export queue is capped at 64 summary records, counts drops and uses one independent writer; its failure must not delay responses or cleanup. Preserve security/business audit separately. Do not add another per-request/per-connection file stream. Existing synchronous performance-file I/O remains a known limitation until Phase 2; do not claim Phase 1 removes every possible event-loop blocker.

Before submitting each offloaded unit, fail fast if no slot exists. Retain ownership through actual completion, transaction exit and Session.close. No Session/result iterator crosses that boundary. No nested submission while holding a gate. No connection or worker held during provider HTTP or admission waiting. Admission policy has zero waiting queue.

Cancellation before submission performs no SQL. Cancellation after submission must not release its slot or close its Session from another thread. Test normal completion, exception, first and repeated cancellation, task-group cancellation, ASGI disconnect and shutdown. An operation committed immediately before a lost response can remain committed: preserve existing semantics, never report a rollback merely because the browser timed out and never replay. A persisted AuthSession row awaiting normal expiry is different from a leaked live SQLAlchemy Session/connection; the design must not invent zero-orphan atomicity between database commit and browser receipt.

No outer hard execution timeout is added to SQL work in Phase 1. Existing checkout timeout bounds only waiting for the pool. A stuck driver/rollback keeps its slot visibly occupied until genuinely finished; rapid rejection of further work contains that condition. Unresolved worker drain blocks a claim of clean recovery and requires operator handling. Do not dispose the shared engine underneath supposedly drained work.

### 910B — Detailed production-safe observability (Phase 2)

Instrument acquisition attempts/success/failure, checked-out gauge/capacity/overflow, checkout/checkin/invalidation, completed and ongoing hold age, request operation, transaction/worker ownership, and event-loop delay. Include scheduler/background work with explicit fixed operation labels.

Measurement boundaries:

- Start acquisition at the actual pool acquisition call, not Session construction or before_cursor_execute. Public checkout fires after acquisition, so checkout events alone cannot measure waiting.
- Use public events for occupancy and hold accounting. If a narrow acquisition wrapper is necessary, a version-pinned QueuePool subclass overriding public connect() and delegating exactly once is an accepted implementation perimeter when this instrumentation is separately authorized; preserve defaults and error behavior. Avoid private _do_get monkey-patches.
- Label inclusive acquisition correctly: queue wait, physical connect and checkout hooks may all contribute. Pure queue time requires separate proof.
- Measure hold from successful checkout until actual checkin/invalidation and retain original owner metadata through later request-context loss. Clear it on reuse, close and invalidation.
- Maintain an in-memory maximum-15 active-holder table for this engine, bounded overflow/anomaly counters and separate operation labels for non-request work. Do not hide an ongoing long hold merely because it has not checked in.
- Separate cursor execution, result fetch/materialization, application work and post-query residence when additional instrumentation can measure them accurately. Existing cursor events do not measure all of these.
- HTTP primary latency is scheduled offer through complete body in qualification. Record HTTP-start through final ASGI body separately; transaction cleanup/worker drain is its own boundary. Keep backend header-time metrics explicitly labeled.

No raw SQL, parameters, identifiers from routes/query strings, identities, addresses, session cookies/tokens/hashes, credentials or business data. Technical ownership keys are fresh process-local non-user correlation values, not stable browser/session identifiers. No @@SPID probe or privileged DMV call per checkout. No profiler/native observer production import. Reuse #897's measurement concepts and tests selectively; its SPID probing, statement/fetch tracing and diagnostic monkey-patches are not suitable wholesale production instrumentation.

Use bounded nonblocking export; move existing diagnostic file rotation/writes off the event loop without changing audit durability. Drop counted diagnostic records rather than block serving; missing evidence invalidates qualification, not authorization. Accepted hard limits: extra memory <=8 MiB; retained new technical output <=4 MiB total; <=1 aggregate/operation/minute plus <=1 incident snapshot/10 seconds; collector/formatter cardinality fixed.

Calibration: attempt = successful acquisition + failed acquisition + still pending; checkout - checkin - invalidation reconciles with active records under the same sample boundary. Define exact handling of connect failures/reset/reconnect to avoid double count. Synthetic clock checks require <=5 ms error; real comparison tolerance <=max(5 ms, 2%). Compare timestamped observations, not supposedly atomic reads of unrelated gauges.

Overhead acceptance against same candidate without detailed instrumentation: per-route p95/p99 increase <=max(5%, 20 ms), CPU increase <=5 percentage points, extra RSS <=8 MiB, all existing absolute budgets still pass. Log sink failure/slow rotation must preserve /health and cleanup budgets; count dropped exports.

### 910D — Frontend authentication recovery

Deliver after 910A without requiring completion of 910C, respecting the canonical order or a separate PO authorization for parallel progress. Backend transport/error classification belongs here where not required by Phase 1.

Use an initial 10-second deadline for /auth/me covering response body consumption. Combine lifecycle cancellation with a separately identified timeout; clear loading in both applicable paths. Timeout, network failure and 502/503/504 mean temporary service unavailability, never invalid credentials or an instruction to clear cookies.

French message: **« Le service est temporairement indisponible. Veuillez réessayer dans quelques instants. »** Provide an explicit Réessayer action for the safe authentication GET; one in-flight attempt per document and no periodic/focus/wake retry loop. Honor Retry-After for retry availability. No automatic OIDC redirect, logout, session clearing or mutation replay.

Existing known principal may be retained for display during a transient outage, but privileged mutations must be disabled while current authorization is unverified; server authorization remains decisive. Only an actual authoritative authentication_required response moves to sign-in-required. Late responses from old attempts/identity epochs cannot restore stale privileges.

Audit callback exception handling: current callback catches HTTPX transport failures with token-validation failures and returns 401 oidc_token_invalid. Separate recognized provider transport/unavailability into safe 503; keep actual invalid-token/state/binding/identity outcomes at their established 400/401/403. No callback/code replay after consumed state: a fresh user-initiated login is required if interrupted.

Logout and break-glass submission are mutations. A timeout does not prove rollback. Do not auto-resubmit, report successful logout, clear local/server cookies on an unavailable response, or pretend an uncertain login is invalid. Preserve existing lockout/rate-limit/audit and ask for fresh deliberate action after state reconciliation.

Browser acceptance uses actual AuthProvider and shell, not source assertions alone. Within 10.5 seconds of a stalled auth GET in an active test browser, loading ends and the French message/retry appears. Test 401/403/503, proxy HTML 504, offline, timeout, unmount, overlapping retry, late completion, identity change, long session and multiple tabs. Hidden-tab timer throttling is acknowledged; on resumed execution the expired deadline must be enforced immediately.

### 910C — Evidence-driven starvation correction

First produce a bounded evidence package, then authorize one specific correction at a time. A diagnosis scope alone does not authorize an optimization.

Identify the earliest observed rise in checked-out/hold age and the owners that remain active, including non-HTTP work. Reconcile offers, admitted work, requests, SQL acquisition, transactions, workers and returns. Distinguish blocked SQL execution, long fetch, open transaction/ORM processing, waiting on application work, default-executor queues and missing cleanup.

Investigate the actual six-read Planning fan-out, rapid navigation/week changes, repeated refreshes, multiple tabs and detached windows. Browser AbortController is not proof that synchronous server work stopped. Examine scope-dependent query work and request-wide transaction lifetime without changing Planning authority, visibility or data-preservation contracts.

Have IT collect an approved, sanitized SQL blocking/wait/resource snapshot for positively identified test work if application evidence points there. Do not elevate the application login or target ERP/PROD. Preserve ADR-033 lease, generation, per-project transactions, deadlines, recovery and heartbeat priority. No claim that a scheduler run occurred during the incident without evidence.

Possible corrections must be tied to a demonstrated boundary (unnecessary overlap, excessive connection residence, leaked exit, query/fetch cost, blocking, or external I/O inside a transaction). Do not prescribe pool/worker expansion, DB options, periodic logout, global cache flushing or a broad async database rewrite.

Acceptance requires reproducible before/after evidence, semantic preservation and the ordinary SQL-backed budgets below. Zero persistent backlog/timeouts/rejections at the target healthy workload. Long-lived sessions and 1/3/6-tab cases must recover and remain bounded. The approved operational profile must contain enough fixture volume and co-tenant conditions to support the claim.

## 6. Quantitative acceptance and qualification

The human PO explicitly approved the complete #910 quantitative contract below. The ordinary SQL-backed route budgets are adopted as #910 acceptance requirements; their prior rp894-sql-ordinary-v1 origin remains documented. This adoption transfers no historical executable result to a #910 candidate.

| Check | Required result |
| --- | --- |
| Deterministic old mechanism | Exact predecessor resolver/CSRF/OIDC path plus controlled blocking acquisition demonstrates missed independent loop/health progress. External watchdog/release avoids hanging the test runner. |
| Deterministic candidate liveness | While a worker is held >=1 second, actual candidate /health completes <=500 ms and an independent loop marker progresses before release. Repeat for resolver, CSRF, each OIDC SQL block, exhausted security gate and exhausted default worker limiter. |
| No-cookie request | /auth/me returns authentication_required/401 without a SQL call or security slot, even while all security slots are held. Candidate deterministic response <=500 ms. |
| Admission bounds | <=4 accepted security units, <=1 probe unit; zero waiting queue. Excess receives safe 503 <=500 ms in deterministic tests and <=1 second maximum in qualified DEV. No early permit release. |
| Real SQL exhaustion | QueuePool actually rejects a checkout; admitted pure-acquisition failure returns safe 503 within 35 seconds with the unchanged 30-second pool timeout. Do not require authentication success. |
| Representative health/no-cookie | Through Nginx: health p95 <=100 ms / p99 <=250 ms / max <=1 second; no-cookie auth p95 <=250 ms / p99 <=500 ms / max <=1 second during controlled SQL waits. |
| Event loop | p99 scheduling lag <=100 ms during qualification, with max/stall distribution retained. |
| Cleanup/recovery | Once controlled blockers are released and DB is responsive, test-owned in-flight units/transactions/checkouts return to their pretest baseline <=5 seconds; next valid SQL auth and safe read succeed <=2 seconds. Timed-out workers already finished must not remain registered. |
| Healthy auth | /auth/me through Nginx p95 <=500 ms / p99 <=1000 ms, no infrastructure failures/admission rejection at the frozen ordinary target workload. |
| Planning snapshot/capacity/actions | Each route separately: p95 <=2000 ms / p99 <=4000 ms with frozen five-day window, dataset, principal/scope. |
| Projects | GET projects?active_only=true: p95 <=500 ms / p99 <=1000 ms. |
| Resources/demands | Each measured GET: p95 <=1000 ms / p99 <=2000 ms. |
| Synthetic create/edit/save | Existing approved Resource POST/PATCH scopes: p95 <=1000 ms / p99 <=2000 ms with complete durable semantic verification. |
| Candidate comparison | For healthy cohorts, p95/p99 regression <=max(10% of control, 50 ms), and candidate independently passes absolute budgets. A failing control is diagnostic, not a waiver. |
| Frontend recovery | Active-browser stalled /auth/me resolves to unavailable UI <=10.5 seconds; zero automatic mutation replay, false logout, parallel retry or stale-principal restoration. |

Deterministic regression is independent of physical database capacity: use a controlled real SQLAlchemy QueuePool (test-owned fake DBAPI or isolated ephemeral test resources), barriers and watchdogs; record the old blocking behavior and candidate responsiveness. Tests must not simply assert that a helper was called.

Focus security preservation on existing tests/test_server_auth.py, test_server_oidc.py, test_security_hardening.py, test_erp_oidc_provisioning.py, test_module_read_security_706a.py, test_planning_authorization_guard.py, test_runtime_readiness.py, test_server_performance.py and break-glass tests. Preserve existing OIDC state/browser-binding/one-use, preprovisioned identities, session expiry/revocation, CSRF origin/token and forbidden-role cases. New tests must cover actual assembled app/dependency exits and real cancellation/error cleanup.

Phase 1 requires targeted tests, applicable neighboring tests and unchanged repository CI. A disposable SQL CI job must actually execute the relevant new concurrency/cleanup cases; an unchanged old live-SQL test list is not coverage of new tests. Minimal trigger/test-list wiring is allowed only when separately included in DEV authorization. Normal compile/privacy/isolation/runtime/browser/Docker checks remain applicable; no weakening or result transfer.

### Budget applicability by delivery slice

910A must pass all applicable deterministic containment/security/cleanup checks, actual relevant SQL coverage, and its separately authorized bounded containment pre-promotion proof. Its frozen limited healthy authentication cohort must meet the healthy auth budget and produce **zero unexpected admission rejections**; controlled-saturation 503s are a separately declared expected cohort. The entire 600-second sustained representative campaign is not a prerequisite to accepting the initial 910A correction. The ordinary route budgets remain normative where those routes are measured; do not claim unmeasured capacity acceptance.

910B adds the accepted calibration, ongoing-holder attribution, memory/output bounds and overhead comparison. 910D adds the active-browser 10.5-second recovery and security-state/retry requirements. 910C requires its demonstrated causal package and applicable sustained representative workload acceptance before a specific correction can be accepted. No slice may use a failing control as a waiver of candidate absolute budgets.

### Two physical qualification levels

**Containment pre-promotion proof:** separately authorize a bounded DEV/SQL Server 2017 semantic smoke and controlled saturation/release exercise. Use the existing pool ceiling, SQL-backed auth/CSRF, actual Nginx and one backend process, known synthetic accounts and positively identified test-only holders. Freeze an envelope such as one <=35-second saturation interval with 1 Hz liveness probes and a declared small unauthenticated/admitted-auth cohort. Its exact envelope and stop packet must be approved before execution. This verifies containment, not production throughput. It does not wait for the full root-cause investigation or the #894 broadcast matrix.

**Sustained reliability/capacity acceptance:** later separately authorize the frozen ordinary workload: two-minute warmup, 600-second measurement, >=10 scheduled offers/second, concurrency 32, A-B-B-A with equivalent restored fixtures/fresh processes. Exactly 6,000 offers; every offer starts in-window; zero missed offers, failures, cancellations or timeouts in the healthy campaign; no unstarted queue; started tail drains <=10 seconds; reconcile completed/drained/remaining work and server quiescence. Both candidate runs pass independently. Controlled-outage cohorts are reported separately with their expected 503s; never pool them into healthy success or clip latency at timeouts.

The conditional venue is existing rplanner_dev on the shared external SQL Server and DEV application route on SVR-RP1, with external generator and a reserved DEV window. No new SQL database is assumed. Verify DEV's own SQL version/settings/driver, routing, one-process identity, source/image/dependencies, fixtures and outbound/background isolation. Disabled test ERP/SMTP/M365 side effects must not change PROD.

Before either shared-host exercise, require IT/operator authorization for its actual envelope, a named stop/recovery owner, fresh PROD/ERP/host/SQL telemetry and approved numerical abort limits, positively identified test sessions, a protected DEV backup and demonstrated restore/recovery. No general permission to test exists from architecture acceptance or this documentation publication. Backup/restore also consumes shared resources and needs the same protection.

At minimum stop on a new PROD/ERP availability error, test-related blocking/deadlock, breached approved SLO, or telemetry older than 10 seconds. Proposed protective defaults, pending IT approval: CPU >=80% for 30 seconds; app available RAM <1 GiB for 10 seconds; immediate OOM; protected-service p95 increase >max(10%,50 ms). IT must freeze SQL memory/I/O/free-space limits and stricter existing limits prevail. Off-hours is a scheduling safeguard, not resource isolation or busy-period capacity proof. Do not publish a production capacity conclusion until representative competing-load/headroom evidence supports it.

## 7. Phase gates, production impact and rollback

| Slice | Gate before its own merge/promotion |
| --- | --- |
| 910A containment | Accepted durable contract; independently verified source scope; deterministic blocking/liveness/security/cleanup proof; actual relevant SQL CI; bounded qualified DEV pre-promotion proof; exact-head Architect conformance; full applicable CI; HIGH-risk PMRA/runbook; explicit PO authorization and human merge. |
| 910B observability | Exact measurement semantics, privacy/cardinality/failure tests, no added queries, calibration and overhead comparison; source review/CI; exact-head PMRA and rollback. |
| 910D frontend recovery | Approved failure semantics, actual browser cases and secure-state behavior, backend compatibility, exact-head conformance/CI/PMRA. May precede the root-cause correction. |
| 910C correction(s) | Causal evidence package; narrow correction authorization; preservation tests; representative ordinary campaign; exact-head conformance/CI/PMRA. Add slices only for demonstrated independently deliverable corrections. |

Phase 1 provisional PMRA:

- Risk: HIGH; direct authentication/concurrency and lifecycle behavior changes.
- Production data: no migration, backfill, Planning rewrite or deployment-triggered data correction. Explicit login/link/session/revocation/audit transactions retain existing authority. Threading changes can affect completion/ordering and therefore require exact-head proof.
- Automatic behavior: a bounded in-memory lag/diagnostic task only; no new SQL job/provider action. Existing ERP scheduling remains governed by existing configuration/ADR-033. Restart can still run its established reconciliation/tick work; do not call restart inert.
- Migration/configuration: no schema change, pool increase, extra serving worker, SQL database option, Nginx timeout or new required secret proposed.
- Deployment disposition: SPECIAL RUNBOOK REQUIRED until assessed on the actual implementation head.
- Required steps: immutable image/source/dependency identity; target/schema/config comparison; operator window and backup position; existing drain procedure; verify no owned worker/transaction remains before stop; explicit existing migration step only if normal promotion requires it and it is a verified no-op; readiness then liveness, auth/CSRF/login/logout and authorized read smoke; observe ordinary error/latency and recovery after restart.
- Rollback: verify PREV against the exact target schema/state and known fixes merged after the reported production image. New persisted formats are not introduced, so code rollback is expected to be compatible, not yet proven. Drain new owned work first; no Alembic downgrade, session-table deletion, forced all-user logout, pool disposal as a cure or mutation replay.
- Operational caveat: rolling back to the reported production revision restores the known blocking defect. It is a containment reversal, not a reliability fix. Verify the selected rollback image and safe operating procedure.

A backend restart is not a substitute for proving connection/worker return. An HTTP timeout is not a database rollback. Server liveness, SQL readiness, successful authentication and safe business mutations have distinct outcomes.

## 8. First DEV authorization boundary — separately gated

The architecture and canonical subdivision are human-PO-approved. After the documentation publication is merged and the PO separately reconciles the architecture gate and explicitly authorizes DEV, start only 910A on a new branch/PR from freshly verified main. Do not branch from #897 or #905. Permit the bounded Phase 1 files/tests/diagnostics/runbook above; retain current SQL/security/domain contracts. Reverify other active branches before any conflict resolution.

Require executable targeted regression evidence, exact source head, changed-file inventory, execution mode, actual checks/results, any deferred evidence, started CI identity and explicit residual limitations. If the existing generic cleanup mechanism proves insufficient, cancellation requires cross-thread Session sharing, healthy-load admission fails, or the minimum scope grows into transaction/security redesign, stop for a bounded architecture decision; do not improvise pool/worker/timeout changes.

The first DEV authorization is not permission to run a shared DEV load test or deploy. Qualification execution, promotion and later slices each need the explicit scope appropriate to that action. Default manual PO orchestration and human-only GitHub merge remain in force.

## 9. Accepted decision publication and scope

The human PO authorized documentation-only publication of exactly three files: ADR-040-production-availability-and-blocking-work-containment.md, this ASTRA-910-reliability-correction-contract.md, and the architecture README.md index. ADR-040 follows established repository ADR conventions with Status: Accepted and records explicit human decision authority. Architectural acceptance is distinct from completed implementation, physical qualification and release acceptance.

No application, configuration, tests, test policy, CI, AGENTS.md, unrelated accepted ADR, roadmap or active PR #897/#905 mutation belongs to this publication. The original supporting assessment is formalized into this contract and the linked ADR; no fourth duplicate document is published. The documentation PR's own production impact must be assessed separately from the future HIGH-risk 910A implementation. The PO independently verifies publication and actual CI before authorizing a human merge and any subsequent gate reconciliation.

## 10. Remaining execution decisions and STOP conditions

The four-security/one-readiness limits, zero-queue policy, availability semantics, full quantitative matrix, observability accuracy/overhead/privacy bounds, two qualification levels, and canonical delivery subdivision are accepted; they do not await another product approval merely to remain the design target.

Still required before the dependent action: separate DEV authorization; exact-head implementation conformance and actual CI; the approved operator/IT packet and a frozen qualification envelope before physical DEV execution; representative dataset/principal/scope and co-tenant/headroom evidence for capacity claims; a causal evidence package and specific authorization before root-cause optimization; final exact-head PMRA, runbook/rollback proof, PO release authorization and human merge. Conditional IT protective thresholds remain pending IT approval and are not operational authorization.

Stop on material repository-authority drift, ADR collision, deviation from accepted decisions/budgets, or scope outside the current authorized slice. For future implementation, also stop if generic cleanup proves insufficient, cancellation requires cross-thread Session sharing, healthy-load admission fails, or the minimum scope grows into transaction/security redesign. Return bounded evidence; do not improvise pool/worker/timeout/database changes, weaken assertions, or advance to a later slice.

No further product decision about session duration or forced logout is needed to prepare containment. No new SQL database or complete native-wait attribution is a prerequisite for implementing the accepted bounded containment scope under separate authorization. The initial starvation cause remains unresolved.

This publication does not mark ASTRA-910 DONE, promote 910A, complete parent #910, authorize DEV, enable auto-merge or merge the documentation PR. Stop after the documentation-only PR handoff. The PO owns independent publication/CI verification, human merge authorization and subsequent canonical reconciliation.

## Technical references

Primary source documentation consulted to check mechanisms; actual candidate/deployed dependency identities remain part of validation:

- Python 3.12 asyncio.to_thread/context propagation: https://docs.python.org/3.12/library/asyncio-task.html#asyncio.to_thread
- Python futures cancellation of running calls: https://docs.python.org/3.12/library/concurrent.futures.html#concurrent.futures.Future.cancel
- AnyIO threading/limiters/context/cancellation: https://anyio.readthedocs.io/en/stable/threads.html
- Starlette sync worker sharing: https://starlette.dev/threadpool/
- SQLAlchemy QueuePool defaults, checkout/reset/return: https://docs.sqlalchemy.org/en/20/core/pooling.html
- Prior scoped offload acceptance/evidence: https://github.com/GroupeLML/ResourcePlanner/pull/897#issuecomment-7059668689
- Closed #894 diagnostic boundary: https://github.com/GroupeLML/ResourcePlanner/issues/894#issuecomment-7133434503
- Approved conditional DEV venue/ordinary budgets: https://github.com/GroupeLML/ResourcePlanner/issues/894#issuecomment-7143993151

## 11. Amendment 2026-12-03 — Authentication result ownership and abandonment

Status: Accepted normative amendment
Date: 2026-12-03 (America/Toronto)
Authority: explicit human Product Owner approval of the Primary Architect's bounded assessment and Option B's owned/borrowed semantics expressed through Option C's immutable per-producer registration. Approval explicitly includes the compatibility narrowing, registered borrowed Future/Task shielding and temporary preservation of the unstaged composition boundary. The PO authorized publication of exactly this existing contract and the dated ADR-040 amendment, as one documentation-only commit on existing `issue/910A-outage-containment`, Draft PR #914. No corrective implementation is authorized.

### 11.1 Authority, defect and precise supersession

The publication starts at rejected implementation head 857e34135f654c91437bd049f9c2f2009902d98f, parent 46b02e667b667352210aece8336000de33173c85, main/base e31af140605ddde30b4b6bb24032764edcc6cd7c, tree 88e590ea2b7374a46493a100036af4de409ac4a3. Synthetic merge 909dc83e65c12dff85f1e38d01ae0c30e2ac23e9 has that same tree. Starting AGENTS.md is bfc46be93c6ddffdee66f8479b24887f67c1973a; original ADR-040 blob 33824ee572f299476692694bb6691e245f6a76bb and original contract blob 6908fbdf00f0b6c81f8f4c3b36a3c17aee52bfe3 are preserved in repository history. The new exact documentation commit/tree/blob identities belong in the living PR record, not a self-referential source claim.

At that rejected head, `AuthResolverResult` and `CsrfGuardResult` declare arbitrary Awaitable results and successful custom-awaitable consumption is real behavior. The exported `app.server.create_api_app` exposes resolver injection. This is a supported Python composition/extension contract, not merely an unused annotation; no separate external plugin SDK/versioning promise was found, and external consumers cannot be ruled out from repository search.

910A.2a-F01 is MEDIUM severity and BLOCKING for bounded conformance. Before successful handoff, a synchronous producer can create a native coroutine inside a legitimate custom awaitable. Requester cancellation followed by worker return leaves that coroutine CORO_CREATED, while the directly returned native control reaches CORO_CLOSED. Worker admission can drain without asynchronous result disposal. Resolver-shaped and CSRF-shaped reproductions establish an ownership-contract gap, not SQL leakage, authorization bypass, transaction failure or initial starvation attribution. The unrestricted Awaitable protocol supplies no universal ownership, nonexecuting abandonment, cancellation or exception-observation operation.

This amendment supersedes the unrestricted compatibility interpretation of section 5's 910A source-perimeter requirement **"exact-once sync/awaitable support"**. Section 3's statement that the inspected #897 helper **"retains the sync/awaitable protocol"** remains historical source evidence, not an ongoing promise of unrestricted bounded-result compatibility. ADR-040 Decision 2 cleanup and Decision 4 security are supplemented by the explicit ownership rules below. All other original architecture, historical evidence, quantitative/privacy budgets and gates remain in force; ADR-038 and #894 are unchanged.

Canonical #851 was independently verified for this publication: ASTRA-910 DONE/PARALLEL; 910A READY/PARALLEL; 910B/910D/910C BLOCKED/PARALLEL; #869 READY/MAIN and ASTRA-869 DONE; #907/#912 DONE/PARALLEL; #894 BLOCKED/PARALLEL; #898 BLOCKED/MAIN. Parent #910 is OPEN. This is a dated evidence snapshot, not a second machine authority. The original December 2 snapshots and initial publication instructions above remain historical. No roadmap change is authorized.

### 11.2 Approved decision and alternatives

Bounded authentication execution requires a validated producer declaration before invocation. Supported results are detached immediate values, fresh exclusively transferred native coroutines, explicitly owned custom awaitables with a safe nonexecuting abandonment operation, or explicitly borrowed serving-loop Futures/Tasks with an independent completion owner.

A single atomic claim transfers consumption responsibility. Before claim, the handoff owner performs exactly one permitted disposal attempt for owned asynchronous results; after claim, ordinary consumption governs cleanup. Registered borrowed work is shielded from requester cancellation and remains externally owned.

Undeclared opaque-awaitable compatibility is removed from bounded execution. Invalid configuration is rejected before invocation; runtime producer violations fail closed without a universal disposal promise. Worker completion, asynchronous result disposition and transaction outcome remain distinct. Accepted BlockingWork, security authority and SQL ownership invariants remain unchanged.

| Direction evaluated | Approved disposition and rationale |
| --- | --- |
| A — Immediate values and exclusive native coroutines only | Simpler, but would remove adaptable custom-awaitable behavior unnecessarily. Not selected as the complete result contract. |
| B — Explicit owned and borrowed results | Selected ownership semantics; separates disposal responsibility from permission to await. |
| C — Per-producer policy | Selected declaration mechanism for B, validated before invocation. It cannot make arbitrary uncooperative code safe. |

Use one small immutable registration binding the producer, applicable result policy, and declared disposer or external-owner responsibility. No parallel general registry, new executor, generic lifecycle framework or speculative alternative implementation is approved. The registration is fixed for the invocation; do not change its policy while that invocation is in flight.

### 11.3 Registration and complete supported-result matrix

Use three policies with semantics equivalent to STANDARD, OWNED_CUSTOM and BORROWED_FUTURE. Unknown, missing or incomplete registration must fail before producer invocation, applicable producer-specific prechecks and worker admission. Validate registration at staged middleware composition and at any directly used bounded invocation entry. Never automatically assume STANDARD for an unknown callback, infer ownership from annotations or arbitrary method names, or invoke a producer to discover its result form.

Registration governs ownership only. Preserve conservative execution classification: actual native async functions and native async bound methods execute on the appropriate serving loop; synchronous functions, wrappers, partials and other callable invocation execute within the bounded security worker. Returned asynchronous bodies execute on the serving loop. Native async bodies must produce the declared immediate final result. Registration is not permission to execute synchronous SQL on that loop.

Preserve exact original OIDC implementation identity and its SQL-free no-cookie/cheap-CSRF prechecks. Validate the applicable registration before invoking those prechecks. A registration wrapper must not confer authentication/authorization authority, bypass a custom resolver, or turn an arbitrary object into the exact known OIDC implementation.

| Result form | Supported declaration and validation | Creation and consumption |
| --- | --- | --- |
| Principal, None, boolean | Allowed immediate results under the applicable registration | Synchronous producer executes in its worker; detached value is delivered to the serving loop. |
| Native async function | STANDARD; validate registration before invocation | Coroutine is created and consumed on the serving loop; final result must be the declared immediate value. |
| Synchronous producer returning a native coroutine | STANDARD; producer guarantees freshness, exclusivity and no prior scheduling or execution | Coroutine object created in worker; body consumed on serving loop. |
| Owned custom awaitable, including generator-based wrappers | OWNED_CUSTOM; validate the declared disposer before invocation; validate the returned form before consumption | Object may be created in worker; __await__ and asynchronous body execute on serving loop. |
| Independently owned Future/Task | BORROWED_FUTURE; declare external owner beforehand; verify actual serving-loop affinity before consumption | External owner creates and manages it on its loop; worker may return its reference. |
| Undeclared opaque awaitable, or custom form lacking a safe policy | Unsupported | Reject invalid configuration before invocation. A producer that violates an otherwise valid declaration is a runtime contract violation. |

All policies may return immediate values conditionally. STANDARD otherwise permits only fresh exclusively transferred native coroutines; OWNED_CUSTOM permits the declared custom form with its safe disposer; BORROWED_FUTURE permits the independently owned serving-loop Future/Task. A producer needing different custom ownership modes must use an explicit adaptation; the helper must not guess from arbitrary result internals. Final consumed results must match the declared principal/None/boolean contract; do not recursively consume arbitrary nested results.

Structural registration validation occurs before producer execution. Actual returned-form, native-coroutine-state and Future/Task loop-affinity checks occur when the result exists and before consumption. Such runtime checks cannot prove exclusivity or external-owner compliance. A producer remains responsible for the declared guarantees and any pre-publication failure; a valid registration is not universal verification of arbitrary extension code.

### 11.4 Complete ownership matrix and atomic transfer

The producer owns an object while constructing it and is responsible for cleanup if construction, adaptation or publication fails before custody is transferred. Publication into the per-call handoff cell transfers custody and pre-claim disposition responsibility to that cell together with the immutable policy. The requester acquires consumption responsibility only through an atomic PENDING-to-CLAIMED transition on the serving loop, with no intervening suspension before entering the await. Claim and abandonment are mutually exclusive; a claimed result never receives pre-claim disposal.

| Form | Before successful claim | Pre-claim abandonment | After legitimate consumption begins |
| --- | --- | --- | --- |
| Immediate value | Producer, then handoff cell | Discard detached value; no asynchronous disposal | Requester consumes value; existing principal/boolean behavior. |
| Native async invocation | Creation and claim occur together without a worker handoff | If entry fails after creation but before claim, close the exclusively owned, unstarted coroutine | Ordinary await cancellation; requester observes result/exception; coroutine owns its cleanup. |
| Native coroutine returned by worker | Producer, then handoff cell | Exactly one disposer closes the unclaimed coroutine on the serving loop; body must not execute | Ordinary await cancellation; never invoke pre-claim abandonment after claim. |
| Owned custom awaitable | Producer, then handoff cell with its declared disposer | Exactly one invocation of the declared abandonment operation on the serving loop | Ordinary await cancellation; awaitable owns its in-consumption cleanup; no abandonment callback afterward. |
| Borrowed Future/Task | External owner retains ownership throughout | Leave source untouched; external owner remains responsible for completion and exception observation | Explicitly shield the borrowed source from requester cancellation; requester abandons its wait, while external ownership continues. |
| Unsupported runtime result | Producer retains responsibility for its contract violation | No inferred disposal operation | Fail closed; do not consume it or authorize the protected action. |

For native coroutines, CORO_CREATED is a necessary runtime condition, not sufficient proof of exclusivity. The producer guarantees no other party has scheduled, started, claimed or retained a competing right to consume the coroutine. Do not close a legitimately claimed, running, previously consumed or externally owned coroutine. Preserve exact-once producer invocation and context propagation; cancellation never grants permission for another invocation.

Once an owned result is claimed, ordinary await result/exception propagation and cancellation apply. Its legitimate consumption owns cleanup, including cancellation during that body; pre-claim disposal must not run afterward. Repeated native cancellation or applicable AnyIO cancellation must not give another party a disposal claim. The accepted worker gate remains held through actual synchronous completion even if asynchronous result disposition has already occurred.

### 11.5 Owned custom disposal and failure handling

The declared custom abandonment operation must be explicit for the producer's known result form, synchronous, nonblocking, serving-loop-affine and nonexecuting with respect to the abandoned authentication body. It covers the complete owned result, including contained unstarted coroutines. Its declared contract is no exception and a None return.

The operation requires no new SQL, security admission, worker token or detached task. It must not transfer a live SQLAlchemy Session, connection or result iterator; perform arbitrary blocking I/O; invoke arbitrary __await__, close or cancel methods to discover cleanup; recursively inspect arbitrary internals; or start the abandoned body. A known producer-specific adapter may explicitly dispose the objects it owns; method-name discovery is not ownership proof.

Exactly one disposal attempt is required, not guaranteed successful disposal. The boundary must contain disposal failure or contract violation, preserve the original requester cancellation/error, and record a bounded privacy-safe unresolved technical outcome. Do not retry the disposer, replay authentication, infer success from a failed attempt, or claim clean shutdown/recovery without the required evidence. A cancelled requester is not the observer of eventual disposal success; the handoff owner must retain an observable disposition outcome independently.

Keep all observations bounded under the existing fixed-cardinality/privacy/export budgets. Do not expose arbitrary result representations, exception text, request data, identities, addresses, tokens, SQL or credentials. Safe observation cannot require blocking diagnostic I/O or another admission/worker token. A disposal failure remains distinct from actual synchronous worker failure and transaction outcome.

### 11.6 Borrowed work, cancellation and compatibility

The declared external owner retains ownership and a strong reference throughout, observes completion and exceptions, and governs an independently bounded lifecycle. Establish that responsibility before producer invocation/publication; the helper must not invent retrospective ownership. The owner creates and manages Future/Task work on its loop; verify actual serving-loop affinity before consumption. A worker may return a reference, not operate on the source as though asyncio objects were thread-safe.

Pre-claim requester abandonment leaves the source untouched. After claim, explicitly shield the registered Future/Task from requester cancellation. The requester may stop waiting while external ownership continues. External-owner cancellation still propagates normally to the requester; successful results and exceptions propagate to a requester that remains. Restrict this policy to already independently owned Future/Task work so shielding cannot implicitly schedule an opaque awaitable.

Shielding intentionally changes previous direct-await cancellation behavior, which could cancel a pending Future/Task when its requester was cancelled. The human PO explicitly approves that compatibility change. Do not silently cancel shared work, introduce authentication caching, start an abandoned authentication body for cleanup, create an unbounded background task, or introduce another generic lifecycle subsystem. Independently owned work may continue under its own established authority; that is not permission for the helper to start work after abandonment.

The supported Python composition/extension contract is materially narrowed. Previously successful opaque-awaitable consumers must migrate to an approved owned or borrowed declaration. Immediate/native producers retain their result behavior but require an audited declaration at bounded activation. Inspected OIDC session/CSRF, local-development, development-switcher, static/test/benchmark and frontend-E2E combined resolvers use immediate values; existing asynchronous/wrapper controls require native coroutines. No inspected production composition needs opaque/shared-Future behavior, but repository search cannot exclude external consumers.

The temporary unstaged `blocking_work=None` path remains compatible during R1. Preserve its explicit pre-910A.3 composition boundary; never fall back to it after bounded admission or ownership-policy rejection. Production activation and audited registrations for OIDC, local development, development switcher, static/test callers and the E2E wrapper belong to separately authorized 910A.3. Migration must validate those caller contracts instead of automatically declaring every supplied callback STANDARD.

### 11.7 Unsupported producers and fail-closed security

| Boundary | Required handling and limitation |
| --- | --- |
| Invalid configuration | Reject unknown, missing or incomplete registration before producer invocation, producer-specific prechecks and worker admission. Do not execute a producer merely to discover its output. |
| Compliant producer | Declare ownership before invocation, adapt its opaque result to an approved policy, and clean up resources created but not successfully published. Do not return a live Session, connection or result iterator. |
| Runtime producer violation | A registered producer returns an undeclared/unsupported result or violates its declared guarantees. Prevent authorization and protected-action execution, preserve the programming-error path and record only bounded privacy-safe technical outcomes. Do not consume an unsupported result or infer an arbitrary cleanup operation. |
| Security classification | A contract violation is not authoritative authentication_required/401, csrf_validation_failed/403 or a recognized infrastructure 503. Do not clear cookies, fall back, retry, replay or manufacture a principal. Preserve existing genuine 400/401/403/429 and narrowly typed availability handling. |
| Residual limit | A helper cannot guarantee disposal of arbitrary resources hidden by uncooperative code. Post-creation detection alone is not an abandonment solution; registration, producer compliance, adaptation and migration are required. No universal disposal promise is made. |

Preserve existing authentication authority, permission ordering, OIDC identity/state/browser binding, CSRF origin/token rules, transaction and Session ownership, independent cleanup and no-overload-fallback behavior. Ownership registration never confers security authority. No warning suppression, garbage collection as cleanup, arbitrary abandoned-body execution or speculative cancellation is permitted.

### 11.8 Shutdown, failed delivery and later integration

Distinguish four observations: actual synchronous worker completion; asynchronous handoff/result disposition; external-owner completion where applicable; and actual SQL transaction/cleanup outcome. BlockingWork.drain() proves its accepted worker-ownership condition only. Neither a cancelled waiter nor zero drained admission establishes commit, rollback, successful result disposal or completed external work.

Closing admission rejects new synchronous work with the accepted safe availability semantics. It does not discard already accepted work, revoke legitimate claims, or cancel externally owned borrowed work. Existing accepted work may finish; unclaimed results whose requesters abandon remain governed by their handoff owners. Preserve zero queue, four security slots, the independent single readiness slot and actual-completion admission retirement.

Keep the serving loop alive until required handoff/disposal acknowledgements are observed. A successful callback scheduling operation is not proof that the callback executed. Failed delivery leaves disposition responsibility with the handoff owner. Rejected scheduling, disposal failure or missing acknowledgement remains an unresolved outcome, not a successful drain/recovery claim. Do not move loop-affine disposal into a worker as an improvised fallback. Premature loop closure cannot carry a universal cleanup guarantee.

910A.3 must integrate these result-ownership acknowledgements with its separately authorized composition/lifecycle obligations before engine disposal and loop shutdown, alongside the existing actual-worker drain proof and request/owner lifecycle. Worker-outcome telemetry must eventually observe actual synchronous worker completion/failure independently of cancelled requesters; drained admission is not successful transaction evidence. Keep result observations bounded and privacy-safe under the existing budgets. This is an additional integration obligation, not a defect finding against accepted BlockingWork and not permission for a new executor, generic registry or lifecycle framework.

### 11.9 Subsequent bounded R1 perimeter and complete executable acceptance

No correction is authorized by this publication. After independent PO verification and separate DEV authorization, the minimum correction perimeter is `app/server/security.py` and `tests/test_server_security_910a.py`. Preserve `app/server/concurrency.py`, its twelve foundation methods, oidc.py, http.py, workflows and production composition. If the approved contract cannot be implemented within that perimeter, DEV must stop and obtain separate PO authorization. No implementation may proceed into 910A.2b, 910A.3, 910A.4 or another WorkItem through this correction.

| Proof family | Required executable evidence for the subsequently authorized correction |
| --- | --- |
| Original F01 and controls | Reproduce the original wrapper defect at the rejected head for both resolver and boolean CSRF shapes. At the correction, reject unregistered producers before creating results and demonstrate adapted owned-wrapper abandonment. Preserve direct native-coroutine controls. |
| Supported consumption | Immediate, native async, synchronous-returned native, owned custom and borrowed forms: correct results, original exception propagation, context propagation, thread/loop placement and exact-once producer invocation. Native async bodies produce the declared immediate result. |
| Cancellation boundaries | Deterministic cancellation before invocation/admission, during synchronous execution, after publication/before claim, and during legitimate asynchronous consumption; first and repeated native cancellation and applicable AnyIO cancellation. Preserve actual-completion worker ownership, including the relevant private-owner cancellation interleavings. |
| Disposal ownership | Independent observations of claim and disposal attempts; mutually exclusive claim/abandonment, no duplicate or premature disposal, no pre-claim disposer after legitimate consumption, no abandoned owned-authentication-body side effects and no unawaited-coroutine warning in supported compliant scenarios. |
| Borrowed work | Both Future and Task preservation before claim and after shielded consumption starts; external completion/exception observation after requester loss; owner cancellation propagation; wrong-loop rejection; no unauthorized cancellation of shared work and no implicit scheduling of opaque awaitables. |
| Invalid contracts | Pre-invocation rejection of unregistered/invalid configurations; undeclared runtime result forms, incorrect native-coroutine state, runtime producer violations and disposer failure/contract violation. Protected actions never execute; original requester cancellation/error and programming-error classification are preserved. |
| Shutdown and capacity | Closing-admission races, failed delivery, rejected scheduling, delayed acknowledgement and unresolved shutdown; scheduling versus actual disposal acknowledgement distinguished. Disposal needs no new admission/token/task. Admission remains held through actual worker completion even if result disposition occurs earlier. |
| Transaction/security preservation | Worker-owned commit, rollback, Session closure and checkout return; existing actual ASGI disconnect and committed-after-response-loss evidence; permission ordering, exact OIDC/custom authority, true 401/403, narrow infrastructure availability mapping and no cookie clearing/fallback/replay. |

Use barriers, independent observations and bounded watchdogs. Assert actual coroutine state, body execution, claim/disposal counters, external-owner completion/exception observations, worker counts, Session/thread ownership, checkout return and durable SQL results. Do not rely only on helper-call assertions, eventual garbage collection or warning suppression. Diagnostic warning capture may provide evidence; garbage collection must not implement cleanup.

Preserve all eleven authentication and twelve foundation regression methods and their behavioral assertions. Explicit staged test-registration changes are permitted only within a subsequently authorized correction; do not delete or weaken existing proof. Add targeted compatibility coverage for the audited producer forms and temporary unstaged path. Actual production-composition migration/lifecycle proof belongs to separately authorized 910A.3; assembled application and relevant SQL acceptance remain separately gated. Supported compliant guarantees do not imply impossible universal guarantees for arbitrary uncooperative awaitables.

### 11.10 Preserved budgets, historical evidence and publication STOP

All accepted decisions outside this ownership amendment remain unchanged: four security slots, one independent readiness slot, zero waiting queue, worker/pool/timeout/infrastructure settings, whole worker-owned SQL transaction and Session lifecycle, independent cleanup and the existing quantitative/privacy budgets. In particular, the following integrated targets remain acceptance requirements, not achieved results:

| Integrated target | Preserved requirement |
| --- | --- |
| Actual liveness | Actual /health <=500 ms while controlled SQL hold lasts >=1 second, with independent event-loop progress. |
| No-cookie authentication | SQL-free authoritative no-cookie 401 <=500 ms under saturation. |
| Excess admission | Safe 503 <=500 ms deterministically and <=1 second maximum in qualified DEV. |
| Pool acquisition failure | Real checkout failure with the unchanged 30-second timeout returns safe 503 <=35 seconds. |
| Cleanup and recovery | Test-owned work/transactions/checkouts return to baseline <=5 seconds after release; next valid authentication and safe read succeed <=2 seconds. |

Historical CI #3318, run [46974474872](https://github.com/GroupeLML/ResourcePlanner/actions/runs/46974474872), succeeded at rejected implementation head 857e34135f654c91437bd049f9c2f2009902d98f: 2,299 Python PASS/66 skipped; eleven authentication and twelve foundation methods PASS; frontend 105/105; compilation, SQLite budgets, privacy, runtime, Docker and isolation PASS; live SQL Server SKIPPED. These results are historical and must not be transferred to this documentation head or a future correction.

The preceding independent architecture investigation used a full exact-head checkout with Python 3.12.16, AnyIO 4.16.0, Starlette 1.10.0, FastAPI 0.141.1, SQLAlchemy 2.0.52 and HTTPX 0.28.1. Its 23/23 existing repository methods passed; 17 supplemental mechanism/control scenarios matched expected observations, including original resolver/CSRF wrapper F01 reproduction, native abandonment, successful custom result/exception consumption, borrowed cancellation and loop-shutdown mechanisms. Unclosed diagnostic coroutines were manually closed after observation. These are investigation results, not corrective implementation or new-head validation. No shared database was accessed. The living PR description records this publication's actual validation and its at-most-one immediate CI lookup separately.

910A.1 remains ACCEPTED. Original 910A.2a publication and applicable execution were accepted by the PO, but complete bounded conformance remains REJECTED and 910A.2a-F01 remains OPEN. R1 implementation remains suspended pending independent PO acceptance of the durable publication and separate bounded DEV authorization. Documentation approval/publication does not correct F01, accept rejected source, authorize further implementation or complete 910A.

Actual assembled F01/F02 proof, relevant live SQL CI, physical DEV qualification, exact-head conformance, final PMRA and production runbook remain outstanding. The initial SQL starvation cause remains unresolved. Whole-910A risk remains HIGH / SPECIAL RUNBOOK REQUIRED. Do not claim successful transactions or safe promotion from drained admission, historical tests or a green documentation workflow.

Only this existing contract and ADR-040 may change in this publication, as one guarded documentation-only commit on existing PR #914. Preserve original text/history and the complete protected source tree. Update the living description with immutable amendment references, exact new documentation head, unchanged rejected implementation identities, current findings/authorization and validation limitations; do not perform archival consolidation or add routine GitHub comments. At most one immediate CI lookup after publication; no polling or waiting.

No corrective source/test change, migration, dependency/configuration/AGENTS.md/workflow change, main synchronization, #851/#905/#897 mutation, production composition activation, SQL CI wiring, shared database access, qualification, deployment, Ready transition, merge or auto-merge is authorized. Do not begin 910A.2b/.3/.4 or another WorkItem. STOP after the exact two-document publication and verified handoff; the PO independently verifies this durable decision before issuing any R1 correction prompt.
