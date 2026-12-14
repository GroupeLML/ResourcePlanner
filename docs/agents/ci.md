# CI workflow

Read the [shared governance and role read map](../../AGENTS.md) first. Section numbers retain their original governance meaning.

## 16. CI workflow

The primary PR CI workflow is `.github/workflows/syntax-check.yml`.

Retrieve workflow identity, job and step summaries, and relevant failure sections or log tails first. Retrieve complete logs whenever lesser evidence is insufficient to establish actual execution, diagnose a failure or evaluate a mandatory gate. This changes retrieval order only: preserve exact-head attribution, required-job and test execution verification, detection of skipped/no-op checks, and historical-evidence attribution.

Its main jobs are:

```text
server-isolation
python-tests shard 0
python-tests shard 1
frontend-validation
docker-smoke
```

After the DEV handoff point, the Product Owner observes GitHub CI state by default. When DevCockpit/browser-extension orchestration is explicitly active, it may perform this observation automatically.

The DEV agent must not continuously poll CI or remain idle waiting for checks to finish. After pushing a correction or initial implementation, report the exact head SHA and CI run number / run ID when available, then stop the DEV turn. Do not wait for CI completion unless the user explicitly asks for synchronous monitoring.

When the orchestrator reactivates the same DEV session for a current-head CI failure:

1. verify the PR number and head SHA in the prompt against GitHub;
2. inspect the failing job/check and exact failure;
3. determine whether the failure is caused by the current change;
4. make the smallest correct fix within the authorized WorkItem;
5. run targeted validation locally when available, or follow the explicitly authorized section 3D checkpoint path and disclose outstanding validation;
6. push the fix to the existing PR;
7. report the updated head SHA and newly started CI run when available;
8. stop the DEV turn again.

The orchestrator then resumes observation. Do not manually loop on CI unless the user explicitly asks you to do so.

When the PR later becomes merged with green required CI and the orchestrator requests ROADMAP_RECONCILE, perform the direct post-merge roadmap reconciliation described in section 19, verify the resulting canonical state, report it, and stop the DEV turn again. Do not begin the next WorkItem.

Normal implementation-related CI failures and deterministic post-merge roadmap reconciliation do not require a new product decision. Under manual orchestration they may be returned by the Product Owner; when DevCockpit is explicitly active they may be routed automatically back to the same DEV session.

Do not bypass required checks, delete tests, weaken meaningful validation, or force a merge merely to obtain a green result.
