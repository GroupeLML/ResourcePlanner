# Merge policy

Read the [shared governance and role read map](../../AGENTS.md) first. Section numbers retain their original governance meaning.

## 18. Merge policy

Under the default manual Product Owner workflow, the Product Owner evaluates the evidence and authorizes or declines merge, but the **human repository operator performs the actual GitHub merge manually**. When all required gates are satisfied and the Product Owner issues merge authorization for an exact PR head, the Product Owner must also transition that PR from **Draft** to **Ready for review** as part of the same authorization handoff. The human repository operator then performs the actual merge manually. If the PR head changes after authorization, the prior merge authorization is void and the Product Owner must re-evaluate the new exact head before marking or re-confirming it Ready for review. After the operator reports that merge, the Product Owner verifies the merged state against GitHub evidence and completes the required issue/roadmap reconciliation from section 19. The DEV agent, DevCockpit and the supported browser extension have no implicit authority to initiate a merge in this default manual workflow.

Using DevCockpit or the supported browser extension does **not** by itself enable automated merging. Any automated merge capability requires a separate explicit authorization or an approved automation policy; it must not be inferred from green CI, completed review, PR readiness, or browser-assisted handoffs.

Under the default manual Product Owner workflow, the DEV agent must **not** enable auto-merge unless the Product Owner explicitly authorizes it for that WorkItem or class of work.

The normal manual DEV handoff flow is:

```text
PR complete
→ report PR + exact head SHA
→ report CI run if already started
→ DEV STOP
→ Product Owner observes CI/review evidence
→ if red: Product Owner returns corrective instructions
→ if green and review is required: Product Owner obtains the review
→ Product Owner performs the Production Merge Risk Assessment from section 3C
→ Product Owner decides whether to merge
→ if merge is authorized, Product Owner marks the exact authorized PR head Ready for review
→ human repository operator performs the manual merge
```

When DevCockpit/browser-extension orchestration is explicitly active and the WorkItem is eligible for automated merge under the configured policy, it may use the existing auto-merge flow:

```text
PR complete
→ enable auto-merge when explicitly permitted by the active automation policy
→ report PR + head SHA
→ DEV STOP
→ DevCockpit observes required CI checks
→ if red: DevCockpit sends a corrective prompt to the same DEV session
→ if green: GitHub merges automatically
```

Do not enable auto-merge when:

- the user explicitly asked to stop before merge;
- a product or architecture decision is still unresolved;
- the change requires a destructive migration;
- the change introduces an unexpected breaking contract;
- a significant security/authentication decision is still open;
- a required review or repository rule intentionally blocks automatic merge;
- a known blocking defect remains.

Auto-merge is not permission to weaken branch protection, required checks or tests.

Before the DEV handoff, verify:

- requested behavior is implemented;
- appropriate local/targeted validation has been performed, except for an explicitly authorized early Draft checkpoint under section 3D (outstanding validation must be resolved before merge authorization);
- migrations/documentation are updated when required;
- no known blocking defect remains;
- production-impact notes are reported when section 3C applies;
- no stop condition from [core §21](../../AGENTS.md#21-stop-conditions) applies.

When auto-merge has been explicitly authorized and armed, the DEV agent stops rather than polling CI. Under the default manual workflow, no auto-merge is required at handoff. If repository protection, required approval or another rule prevents an explicitly authorized auto-merge, report that blocker; do not circumvent it.
