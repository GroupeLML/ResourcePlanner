# AGENTS.md

This file defines the working rules for coding agents operating in the RessourcePlanner repository.

Its purpose is to let an agent complete approved development work autonomously while preserving the application's architecture, business rules, tests, CI reliability, and GitHub roadmap.

---

## 1. Source of truth

For implementation work, use the following sources in this order:

1. current code and tests on `main`;
2. the GitHub Issue defining the requested work;
3. related roadmap / parent GitHub Issues and their checklists;
4. architecture and technical documentation under `docs/`;
5. existing PR discussions when directly relevant.

Do not treat previous chat conversations as more authoritative than the repository.

Do not redo an analysis that is already documented unless the relevant code or requirements have materially changed.

When starting work, always synchronize with the current `main`.

---

## 2. Main architecture

The target Web application is:

```text
React
  ↓
FastAPI
  ↓
Application / Domain
  ↓
Infrastructure
  ↓
SQLAlchemy / database / external integrations
```

Relevant source areas include:

```text
frontend/                    React / TypeScript / Vite
app/server/                  FastAPI HTTP layer and composition
app/application/             application services and use cases
app/domain/                  business/domain rules
app/infrastructure/sql/      SQLAlchemy persistence
app/infrastructure/acumatica/
app/infrastructure/m365/
app/infrastructure/smtp/
migrations/                  Alembic migrations
tests/                       Python verification suite
tools/                       validation, benchmark and maintenance tools
```

Preserve these boundaries unless an approved architectural change explicitly requires otherwise.

### Web V2 authority rules

The following rules are architectural constraints:

- FastAPI is the mutation boundary for the React application.
- Python remains authoritative for planning and capacity business rules.
- React must not duplicate authoritative planning calculations or non-double-counting rules.
- The browser must not call Acumatica directly.
- The canonical Web/SQL server runtime must remain independent from NiceGUI and Excel dependencies.

Do not reintroduce legacy V1 dependencies into the canonical Web/SQL runtime.

## Governance freshness

Read the live core and the role's default documents once per session. Record the authoritative governance revision (latest commit affecting `AGENTS.md` or `docs/agents/` on the authoritative repository branch). Use lightweight Git/GitHub path-affecting commit metadata to verify freshness, including before governed writes and whenever governance may have changed. Read conditional documents before first undertaking their governed task. Do not speculatively retrieve unchanged contents. If governance changes, reread the updated core and affected applicable role documents before proceeding. If authoritative freshness cannot be established, report the limitation and resolve it before governed actions or writes; never assume an unverifiable cache is current.

This changes content retrieval only, not exact-head, pre-write, repository authority, drift or concurrency controls. Candidate governance has no operative authority until accepted and merged. Before roadmap mutation, verify governance freshness and retain the complete current #851 body and updated_at reread, applicable preview, validation, optimistic concurrency, authorization and independent post-write verification under [§19](docs/agents/roadmap-pipeline.md).

## Role read map

Mandatory session-start reads, all in addition to this core (paths relative to `docs/agents/`):

- PO: phasing.md, architect-review.md, pr-description.md, merge-policy.md.
- DEV: phasing.md, pr-description.md, execution-fallback.md, validation.md, privacy.md.
- ARCH: architect-review.md.

Conditional reads are mandatory for every role before undertaking any governed action or review not covered by its default reads. No applicable rule is waived by conditional loading. Load by subject, including evidence review and planning. The numbered destinations below also resolve existing references to AGENTS.md sections.

| Document | Mandatory trigger |
| --- | --- |
| §3B [phasing](docs/agents/phasing.md) | phased execution or corrective-phase boundaries |
| §3B [architect-review](docs/agents/architect-review.md) | architecture classification, escalation, Architect implementation ownership or review requirements |
| §18 [pr-description](docs/agents/pr-description.md) | opening PR description, traceability or authoritative delivery records |
| §18 [merge-policy](docs/agents/merge-policy.md) | applicable merge obligations, DEV handoff conditions, Ready status or authorized automation |
| §3C [pmra](docs/agents/pmra.md) | merge-risk assessment, DEV production-impact contribution, architectural risk review |
| §16 [ci](docs/agents/ci.md) | CI execution, evidence interpretation or independent validation review |
| §19, 20 (Chained execution) [roadmap-pipeline](docs/agents/roadmap-pipeline.md) | WorkItem selection, roadmap interpretation, mutation, reconciliation or chaining |
| §5, 6, 10 [backend](docs/agents/backend.md) | business-domain, backend or server-boundary work |
| §7, 11 [frontend](docs/agents/frontend.md) | frontend or browser-related work |
| §12 [database](docs/agents/database.md) | database, persistence, transaction or migration work |
| §3A, 8, 9, 13, 15, 17 [validation](docs/agents/validation.md) | executable validation or validation review |
| §14 [privacy](docs/agents/privacy.md) | privacy-sensitive evidence, handling or scanning |
| §3D [execution-fallback](docs/agents/execution-fallback.md) | execution capability/limitations, fallback validation or Draft exceptions |
| §19 (Flow Analytics) [cockpit-analytics](docs/agents/cockpit-analytics.md) | applicable Dev Cockpit or Flow Analytics tasks |
| §22, 23 [escalation](docs/agents/escalation.md) | architecture escalation and documentation obligations |

## 3. Normal development lifecycle

### Orchestration mode

Two equivalent modes:

- **Manual Product Owner orchestration — default:** PO monitors PR, CI, reviews, merge and roadmap progression; may reactivate the same DEV session with exact evidence/corrective instructions and explicitly authorize post-merge reconciliation by DEV or another authorized agent.
- **DevCockpit/supported browser extension — optional:** only when explicitly active, may perform the same observation, corrective reactivation, merge monitoring, reconciliation and prompt chaining, subject to the same authorization, architecture-gate, CI, roadmap and stop rules.

Unless expressly established otherwise assume manual PO orchestration. "Orchestrator" means the PO by default or explicitly active automation. Automation is a convenience, never product authority; GitHub, repository, accepted architecture and explicit PO decisions remain authoritative.

DEV owns one authorized implementation or correction turn, not the entire WorkItem: understand scope → inspect code → implement → targeted then broader relevant validation (or explicitly authorized §3D Draft checkpoint) → create/update PR → report PR number, exact head SHA, validation and CI run number/ID if already available → STOP. The orchestrator owns subsequent observation; do not poll or wait for CI, review or merge (synchronous CI monitoring only if explicitly requested). DevCockpit/browser-extension automation may perform observation only when explicitly active.

For exact-current-head CI or review defects, the orchestrator may reactivate the same logical DEV session: inspect exact evidence, make the smallest correct fix, run targeted validation, push correction to the existing PR, report new head and available CI run, and stop again. For complex correction scope the orchestrator must use bounded §3B phase prompts rather than ask DEV to clear all failure families at once; DEV completes only the authorized phase and stops for PO handoff.

After authoritative merged PR and green required CI evidence, only explicit PO instruction or explicitly active DevCockpit orchestration may initiate deterministic §19 reconciliation of #851: mark the proven delivery DONE, promote the true next already-defined item to READY according to order/dependencies/gates, keep later items BLOCKED as applicable. No changes to scope, ordering, dependencies, REPLACES, identity or decomposition. #55 is human context, never fallback machine authority.

Early Draft checkpoint ≠ complete implementation handoff ≠ WorkItem DONE. Do not start the next item on your own; a new orchestrator prompt or explicit user instruction is required. A READY architecture gate is never authorization to start ARCH work; explicit human authorization is required before any ARCH prompt (manual or automated).

Under manual orchestration, the PO independently assesses the exact merge head and completes required review, CI, PMRA and traceability gates; only the human repository operator performs the actual merge after PO authorization and Ready transition. Follow §18; no implied automation or auto-merge authority. Read the applicable merge-policy before handoff, PMRA before production-impact or merge-risk assessment, and architect-review for applicable classification/review/escalation requirements.

### Shared GitHub write restraint

Routine orchestration handoffs, status updates and ordinary read-only review reports remain in chat. GitHub writes are limited to explicitly authorized actions, required authoritative records, and permitted workflow-state advancement under repository governance; preserve stricter role-specific boundaries. Authorized branch commits and PR publication are normal implementation writes. Do not post routine duplicate PR or issue comments, change unrelated state or infer merge authority from a handoff.

## 4. Scope discipline

Implement the smallest coherent change that satisfies the GitHub Issue.

Prefer incremental changes over broad refactors.

Do not:

- redesign unrelated components;
- clean up unrelated code merely because it was noticed;
- expand an issue into adjacent roadmap work;
- introduce a new abstraction without a concrete need;
- change business semantics only to simplify implementation.

If neighboring cleanup is useful but unnecessary, leave it for a separate issue.

The Dev Cockpit's existing handoff summary reads the following shared guardrails directly from this core, so retain their exact wording as pointers to the applicable rules:

- Do not modify a failing test merely to make CI green. (§9)
- A PR should represent one coherent issue or sub-issue. (§18)
- A task is not complete merely because code exists on a branch. (§19)

## 21. Stop conditions

Stop and request a decision when:

- the business requirement is materially ambiguous;
- several incompatible business behaviors are plausible;
- implementation requires a significant architecture change not already approved;
- a destructive migration is required;
- an unexpected breaking API change is required;
- a substantial new dependency is required;
- security implications are unclear or significant;
- the requested behavior conflicts with existing documented architecture;
- an unrelated defect prevents reliable validation;
- essential validation or repository access cannot be satisfied through an available authorized execution mode or safely deferred under section 3D;
- CI remains unresolved after reasonable targeted investigation;
- the next roadmap item is insufficiently defined.

Do not stop for:

- ordinary coding problems;
- normal debugging;
- normal test failures caused by the implementation;
- lint/type/build errors;
- straightforward merge conflicts;
- small refactors necessary to implement the requested behavior;
- a failed clone or missing local dependency when another authorized execution mode can safely advance the WorkItem under section 3D.

## 24. Definition of Done

For normal autonomous implementation work, an item is DONE only when:

- the requested behavior is implemented;
- appropriate targeted tests pass;
- relevant regression tests pass;
- any validation deferred under section 3D has been resolved with actual exact-head executable evidence appropriate to the required behavior and risk;
- required CI is green;
- the Production Merge Risk Assessment has been completed on the merge head and its deployment disposition is acceptable;
- the PR is merged;
- required migrations are present;
- durable documentation is updated when necessary;
- the relevant GitHub roadmap/issue state reflects reality;
- no known blocker related to the change remains.

DEV stops at the explicit §3 GitHub handoff (pushed implementation, PR/exact head, targeted validation and available started CI run); subsequent observation and authorized correction/review/reconciliation belong to the orchestrator. A deterministic ROADMAP_RECONCILE turn ends after #851 is updated, reread, verified and reported.

**DEV TURN COMPLETE ≠ WORKITEM DONE.** Code complete, CI started, Draft checkpoint delivered, and DEV turn complete do not imply WorkItem DONE.

## 25. Communication during execution

Keep progress updates concise: implementation/tests, PR number and exact current head, available CI run, corrective prompt/cause and pushed correction, proven merged delivery reconciliation request/result (#851 reread and verified), or decision required. Do not produce lengthy routine status reports or repeat updates merely because CI is running; the orchestrator owns waiting/observation.

## 26. Guiding principle

Prefer:

```text
small
+ coherent
+ testable
+ reversible
+ documented when necessary
```

over:

```text
large speculative refactors
```

The goal is not merely to write code.

The goal is to move an approved development item safely from requirement to merged, validated functionality.
