# Execution environments and validation fallbacks

Read the [shared governance and role read map](../../AGENTS.md) first. Section numbers retain their original governance meaning.

## 3D. Execution environments and validation fallbacks

GitHub connector access, terminal network access, repository checkout, dependency availability and execution capability are independent. Do not assume that a connected GitHub account grants terminal GitHub access, or that a repository URL creates a local checkout. Never extract, copy or expose connector credentials for shell use.

Before implementation, discover the available repository and execution capabilities, read applicable live governance under the [session freshness policy](../../AGENTS.md#governance-freshness), verify the authorized Issue/PR and exact starting SHA, and select the strongest practical execution mode:

1. **Full checkout:** use a verified existing or synchronizable checkout and normal local targeted and broader validation when available. Verify repository root, branch, exact HEAD and worktree cleanliness before modifying files.
2. **Reconstructed workspace:** retrieve exact-ref source and tests through the connector and materialize only the files and dependencies sufficient for meaningful isolated checks. Do not call a partial reconstruction a full checkout or claim repository-wide coverage from it.
3. **Connector implementation + CI:** when a functioning full checkout cannot be obtained, the Product Owner may explicitly authorize a bounded Draft implementation checkpoint using GitHub connector reads/writes, static inspection, feasible isolated checks and unchanged exact-head GitHub Actions for outstanding executable validation. The authorization is specific to the WorkItem/phase; do not infer it from past work or a failed clone.

A failed clone or missing dependencies is a capability limitation, not automatically a reason to stop. Determine whether another permitted mode satisfies the authorized work. If essential validation cannot be performed or safely deferred under the current authorization, report the precise limitation and request a Product Owner decision. Do not repeatedly attempt a known unavailable operation or spend the turn reconstructing an entire checkout without the necessary dependencies.

For connector-based writes, read files at the exact authorized ref; preserve unrelated files; prefer a coherent multi-file commit when implementation and tests belong together. Verify the branch parent before writing, use available expected-head protection and non-forced updates, fail closed if the branch unexpectedly changes, and verify the resulting commit, PR head/base and changed files. Discover actual tool contracts rather than assuming identical capabilities across environments. Never modify main directly or bypass repository protection.

### Early Draft checkpoint

For an explicitly authorized connector/CI fallback, DEV may create or update the existing Draft PR before all executable validation is available. Before the checkpoint:

- implement the authorized scope and meaningful targeted regression coverage;
- inspect the complete proposed diff, relevant contracts and existing tests;
- run any genuinely available appropriate local/isolated checks;
- report the execution mode, actual results and outstanding validation in the PR description and handoff;
- identify which unchanged CI jobs/tests are expected to exercise the outstanding behavior.

A checkpoint is recoverable implementation evidence, not completed acceptance, a completed normal DEV handoff, Ready status, or merge authorization. DEV reports the exact head and one immediate CI lookup if available, then stops. Do not poll CI. Subsequent corrections remain on the same PR/branch and may use the same explicitly authorized fallback within its scope.

The Product Owner must independently verify actual exact-head test execution and outcomes, not just job names or a green overall conclusion. A skipped/no-op job is not an executed test suite. Accept CI execution in place of unavailable local execution only when it demonstrably covers the required targeted and relevant regression behavior; obtain additional executable evidence in an appropriate environment whenever CI coverage or environment fidelity is insufficient. Preserve all required architecture/review gates, production-risk assessment, acceptance criteria, branch protection and manual merge authority. Never weaken assertions, change CI merely to compensate for workspace limitations, or treat a checkpoint or green CI alone as permission to merge.

Report validation as PASS or FAIL only for genuinely executed checks, NOT RUN for unexecuted checks, DEFERRED TO CI for identified outstanding checks, and SKIPPED/NO-OP for checks that did not execute. Distinguish static review from executable validation and disclose material environment differences and limitations. Neither a local binary nor a declared CI job proves dependency availability or test execution.

This section also applies to exceptionally authorized Architect implementation under section 3B; it does not authorize an Architect takeover or relax independent-review requirements. Read-only reviews can use exact-ref connector evidence without a local checkout, but must disclose unavailable execution evidence.
