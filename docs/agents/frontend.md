# Frontend and browser validation

Read the [shared governance and role read map](../../AGENTS.md) first. Section numbers retain their original governance meaning.

## 7. Frontend rules

The active Web frontend is React + TypeScript + Vite under `frontend/`.

For frontend changes:

- reuse the existing API instead of recreating backend rules;
- use backend IDs as identifiers rather than display names;
- preserve loading, empty and error behavior;
- keep forms efficient for their intended user;
- avoid duplicating server state unnecessarily;
- do not redesign unrelated screens as part of a focused issue.

For local React development:

```bash
cd frontend
npm run dev
```

Production validation requires:

```bash
cd frontend
npm run build
```

`npm run build` performs TypeScript validation before the Vite build.

## 11. Frontend and browser validation

CI uses Node 22.

Install frontend dependencies with:

```bash
cd frontend
npm install --prefer-offline --no-audit --no-fund
```

Build:

```bash
npm run build
```

Run browser acceptance tests:

```bash
npm run test:e2e
```

After a production frontend build, the complete FastAPI + React runtime can be validated from the repository root with:

```bash
python tools/check_web_runtime.py
```

When changing a user-visible workflow, prefer exercising the actual browser/API behavior rather than relying only on static source assertions.
