# Roadmap authority, mutation and chaining

Read the [shared governance and role read map](../../AGENTS.md) first. Section numbers retain their original governance meaning.

## 19. GitHub roadmap updates

The current roadmap is represented primarily through GitHub Issues and their related sub-items/checklists.

There is currently no canonical `ROADMAP.md`.

After merging an issue/sub-issue:

- update the relevant GitHub Issue or roadmap checklist when needed;
- mark only work that is actually complete;
- reference the merged PR when useful;
- do not rewrite unrelated roadmap priorities;
- do not invent a new roadmap state system unless explicitly requested.

A task is not complete merely because code exists on a branch.

### Dev Cockpit pipeline contract

The human roadmap and machine pipeline are separate GitHub authorities:

- **#55** is the human roadmap for narrative, planning history and product context;
- **#851** is the sole machine-readable `COCKPIT_PIPELINE_V1` authority;
- the configured source mode is **`DEDICATED_STRICT`**.

The embedded `COCKPIT_PIPELINE_V1` still physically present in #55 is historical/non-authoritative machine text. Supported machine readers and writers must ignore it.

Any change to machine work order or completion state must update the canonical block in **#851** and must:

- preserve stable issue/sub-slice identity (`399`, `399A`, etc.);
- mark a merged/completed step `DONE` and promote the actual next MAIN step to `READY`;
- keep later MAIN steps `BLOCKED`;
- never use a PR, CI run or commit number as `KEY`;
- verify after the edit that the strict canonical parser resolves the expected active step.

Human roadmap edits to #55 may update narrative/context, but must never establish or override machine state.

Do not store the current next issue or current active step in AGENTS.md or these governance documents. Governance contains only durable rules; #851 contains the current machine product state and #55 contains human roadmap context.

The source selector is repository-controlled. Do not dynamically choose between #55 and #851 by title, label, search, environment drift or runtime arbitration. `LEGACY_EMBEDDED` remains supported only for historical compatibility tests/source handling; active authority is #851 with `DEDICATED_STRICT`.

A dedicated machine source requires a valid V1 block, rejects unsupported or mixed pipeline versions, validates referenced parent Issues, and never falls back to human Markdown or the old embedded #55 block. If #851 is missing or invalid, fail closed and correct #851 rather than inferring work elsewhere.

Historical reference (not an active procedure): the one-time #842 selector cutover was delivered by [PR #853](https://github.com/GroupeLML/ResourcePlanner/pull/853); [canonical #851](https://github.com/GroupeLML/ResourcePlanner/issues/851) records #842 DONE. The original procedure is preserved in [the immutable starting AGENTS.md](https://github.com/GroupeLML/ResourcePlanner/blob/e31af140605ddde30b4b6bb24032764edcc6cd7c/AGENTS.md#842-controlled-cutover-operations).

### Dev Cockpit Safe Writeback and deterministic DEV reconciliation

Two different roadmap mutation paths exist and must not be confused.

#### Structural/product roadmap changes

Changes that alter product structure or intent — including scope, split/decomposition, order, dependencies, REPLACES, WorkItem identity, or other non-deterministic roadmap decisions — require an explicit Product Owner decision and a controlled structural write. The control path depends on the active orchestration mode.

**Manual Product Owner orchestration — default**

When manual orchestration is active, Dev Cockpit does not need to be enabled merely to perform a structural roadmap change. The Product Owner may apply the authorized structural mutation directly to canonical issue #851 through GitHub, but must preserve the same safety properties:

- the Product Owner must first state or show the exact intended machine-pipeline mutation and obtain explicit human authorization; a current user instruction that unambiguously authorizes that exact structural change satisfies this confirmation requirement;
- immediately before applying, verify governance freshness using the [session freshness policy](../../AGENTS.md#governance-freshness) and reread the complete current body plus GitHub `updated_at` of #851; read #55 as human context when relevant, but never use it as machine authority;
- validate that the proposed block remains a valid `COCKPIT_PIPELINE_V1`, references valid parent Issues, and changes only the authorized structure/intent;
- use optimistic concurrency against the complete #851 issue body and observed `updated_at`; if #851 changed after preview/authorization, fail closed, reread, re-preview the effective mutation, and obtain renewed confirmation when the effective structural change is no longer identical;
- apply only the exact authorized canonical mutation;
- reread #851 after the write and verify the strict canonical parser resolves the expected ordering/status;
- report the resulting machine state and stop unless a separate Product Owner authorization starts the newly READY WorkItem or architecture gate.

**Dev Cockpit / supported browser-extension orchestration — optional**

When Dev Cockpit or the supported browser extension is explicitly active, the Dev Cockpit Safe Writeback flow remains mandatory for structural/product roadmap changes:

- preview is mandatory before apply;
- apply must require explicit confirmation;
- the backend must recompute the current Reconciler proposal instead of trusting a pipeline block sent by the browser;
- only the exact canonical pipeline mutation authorized by the proposal may be applied;
- writeback must fail closed when the pipeline is legacy, invalid, stale, or the proposal is no longer the one previewed;
- use optimistic concurrency against the complete issue body and GitHub `updated_at`; a concurrent roadmap edit must produce a conflict rather than being overwritten.

Both paths preserve GitHub/#851 as the sole machine-state authority. Dev Cockpit is an orchestration convenience, not a prerequisite for manual Product Owner governance.

#### Post-merge delivery reconciliation

A separate deterministic path restores the historical DEV behavior after a proven delivery.

When authoritative GitHub evidence proves a strongly associated PR is merged with required CI green while the WorkItem is still READY, roadmap reconciliation may be initiated either:

- manually by explicit Product Owner instruction; or
- automatically by DevCockpit when that orchestration mode is explicitly active.

No additional product decision is required for the deterministic reconciliation itself.

The DEV must:

1. synchronize with current `main`;
2. verify governance freshness using the [session freshness policy](../../AGENTS.md#governance-freshness), reread canonical machine issue #851 and human roadmap #55 when human context is relevant;
3. verify the referenced PR is merged and required CI for the delivered head is green;
4. reread the complete #851 body and GitHub `updated_at` immediately before editing so a concurrent machine-state change is not overwritten blindly; apply optimistic concurrency and fail closed on unexpected changes;
5. update the canonical `COCKPIT_PIPELINE_V1` in #851 directly through GitHub;
6. mark only the proven delivered WorkItem `DONE`;
7. promote only the true next already-defined item(s) to `READY` according to existing order, dependencies and gates;
8. keep later items `BLOCKED` when they are not yet authorized;
9. never use human roadmap #55 as a fallback machine-state source; update human narrative separately only when needed;
10. reread #851 after the edit and verify the strict canonical parser resolves the expected active step;
11. report the resulting machine roadmap state and stop. Do not begin the next WorkItem.

This deterministic reconciliation must not invent or change scope, WorkItem identity, decomposition, ordering, dependencies or REPLACES. If such a structural change is needed, stop and use the appropriate architecture/product/Safe Writeback path instead.

A delivery reconciliation may promote an already-defined `ARCHITECTURE_GATE` to `READY`, but it must never launch that architecture work. A READY `ARCHITECTURE_GATE` still requires explicit human authorization in DevCockpit before any ARCH PromptDispatch is created.

GitHub remains the source of truth for both paths.

## 20. Chained execution

The orchestrator, not the DEV agent, owns chaining between roadmap items.

By default, the orchestrator is the Product Owner acting manually. When DevCockpit/browser-extension orchestration is explicitly active, it may perform the same chaining automatically within the authorization rules in the shared governance.

A DEV agent must not automatically continue from one sub-item to the next after creating a PR, after CI turns green, after a review, or after a merge.

The default manual sequence is:

```text
WorkItem A prompt
→ DEV implementation
→ PR + exact head reported
→ CI run reported if already started
→ DEV STOP
→ Product Owner observes CI / review / merge
→ Product Owner sends corrective instructions, a bounded phased-DEV prompt when section 3B applies, or requests ROADMAP_RECONCILE as needed
→ DEV performs only the requested correction/current authorized phase or deterministic reconciliation and STOPS
→ canonical roadmap exposes the next READY item
→ Product Owner explicitly starts the next WorkItem or architecture gate
```

When DevCockpit orchestration is explicitly active, it may substitute for the Product Owner in the observation, deterministic reconciliation and prompt-dispatch steps that are explicitly authorized for automation.

The next WorkItem may start only when it is truly authorized by the canonical roadmap and a new orchestrator prompt or explicit user instruction exists.

A READY `ARCHITECTURE_GATE` is a special human gate: DevCockpit may detect and display it, but must not create or deliver its ARCH prompt automatically. A human must explicitly authorize that gate first.

Do not automatically consume arbitrary backlog issues or infer permission to cross an architecture gate from the completion of neighboring DEV work.
