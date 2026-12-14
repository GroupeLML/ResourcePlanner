# Development and validation

Read the [shared governance and role read map](../../AGENTS.md) first. Section numbers retain their original governance meaning.

## 3A. Long-running and verbose commands

Interactive agent sessions should avoid unnecessary terminal output and avoid making a long local command the only place where validation state exists.

For commands that can produce large logs or run for a long time:

- prefer `-q`, `--quiet`, or an equivalent reduced-output mode when it preserves useful warnings, errors, and a reliable exit status;
- do not use `--silent` blindly when it would hide diagnostics needed to understand a failure;
- avoid `--verbose` unless diagnosing a specific failure;
- when practical, redirect full output to a temporary log and print only a concise summary on success;
- on failure, inspect or print only the relevant tail/section first, then rerun the failing command with greater verbosity only if needed;
- run the smallest targeted tests first instead of repeatedly running the full suite locally;
- use GitHub Actions for complete repository validation when the equivalent local command is unusually long or noisy;
- never treat reduced output as reduced validation: exit codes and required checks remain authoritative.

For work that may span a long validation cycle:

- keep the implementation on a named branch;
- create coherent commits/checkpoints before unusually long external validation when the current change is in a valid intermediate state;
- create or update the PR early enough that GitHub contains a recoverable record of the work;
- do not create meaningless checkpoint commits solely to satisfy this rule;
- if an interactive session is interrupted, resume from the branch/PR and observable CI state rather than restarting the implementation from memory.

A quiet command that fails should become more verbose only for the failing scope. Do not flood the conversation with successful logs that add no diagnostic value.

## 8. Python environment

CI uses Python 3.12.

The complete compatibility dependency profile is:

```bash
python -m pip install -r requirements.txt
```

The canonical Web/SQL server profile is intentionally smaller:

```bash
python -m pip install -r requirements-server.txt
```

Do not add NiceGUI, Excel or other legacy dependencies to `requirements-server.txt` unless an explicit architectural decision requires it.

## 9. Python validation

During development, run the smallest tests that directly exercise the changed behavior first.

For a targeted unittest module:

```bash
python -m unittest tests.<module> -v
```

or use another precise unittest target appropriate to the changed code.

Before considering a substantial backend change validated, run relevant neighboring tests.

The CI verification suite is divided into two deterministic shards:

```bash
python tools/run_test_shard.py \
  --shard-index 0 \
  --shard-count 2 \
  --top-slowest 25
```

and:

```bash
python tools/run_test_shard.py \
  --shard-index 1 \
  --shard-count 2 \
  --top-slowest 25
```

Python sources are also compilation-checked with:

```bash
python -m compileall -q app tests tools migrations main.py
```

Do not modify a failing test merely to make CI green.

First determine whether:

- the implementation is incorrect;
- the test represents the intended contract;
- the intended contract deliberately changed.

## 13. Performance

CI contains explicit V2 API performance budgets.

For changes likely to affect database access, planning projections, API volume or hot endpoints, run:

```bash
python tools/benchmark_v2_api.py --iterations 3 --ci
```

Do not optimize based solely on intuition.

Preserve the project's existing principle of separating:

- database cost;
- external integration cost;
- Python/domain calculation;
- serialization/API work;
- frontend work.

SQLite measurements must not be presented as representative SQL Server production performance.

## 15. Docker validation

Changes affecting Dockerfiles, runtime composition, migrations, frontend serving, startup or deployment should validate Docker configuration:

```bash
docker compose config
```

For substantial runtime changes, use the actual stack when practical:

```bash
docker compose up -d --build
```

The runtime must expose healthy FastAPI/backend behavior and the React application through the configured stack.

Clean up local validation afterward when appropriate:

```bash
docker compose down -v --remove-orphans
```

Do not casually modify deployment behavior merely to satisfy a local test.

## 17. Pre-existing or unrelated failures

If CI appears to fail for a reason unrelated to the current issue:

1. verify that conclusion;
2. check whether the current change exposed a latent defect;
3. determine whether a small, safe correction is necessary to validate the requested work.

Fix the unrelated problem only when the correction is small, well understood and necessary.

Otherwise stop and report:

- failing job/test;
- evidence it is unrelated;
- likely cause;
- impact on the current PR.
