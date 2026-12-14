# Architecture escalation and documentation

Read the [shared governance and role read map](../../AGENTS.md) first. Section numbers retain their original governance meaning.

## 22. Architecture escalation package

When an architecture decision is genuinely required, stop implementation before building several speculative alternatives.

Provide:

### Problem
What cannot safely be decided during normal implementation.

### Current behavior
What the repository currently does.

### Requested behavior
What the issue requires.

### Relevant code
Files, models, services, APIs and tests involved.

### Constraints
Data compatibility, migrations, API contracts, security, performance or deployment constraints.

### Options
The realistic implementation options found during investigation.

### Decision required
One precise architectural question.

This package should allow an architect/senior reviewer to analyze the problem without repeating the developer's entire exploration.

---

## 23. Documentation

Update durable documentation when behavior or architecture materially changes.

Relevant existing documentation is under `docs/`.

Do not create documentation merely to restate obvious implementation details.

If a new long-term architectural decision has important alternatives or consequences, document it in an appropriate architecture/decision document rather than leaving it only in a PR or conversation.
