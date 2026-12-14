# Database and migrations

Read the [shared governance and role read map](../../AGENTS.md) first. Section numbers retain their original governance meaning.

## 12. Database and migrations

Schema changes use Alembic under `migrations/`.

SQL Server is the reference database for integrated validation, staging and production. SQLite remains permitted for local development and fast tests when the scenario does not depend on database-engine semantics. See [ADR-011](../architecture/ADR-011-sql-server-authoritative-database.md).

A SQLite result alone is not sufficient evidence for behavior that depends on multi-session concurrency, transaction isolation, SQL Server constraints/types, migrations or production performance.

For schema changes:

- create an appropriate forward migration;
- preserve existing data when reasonably possible;
- consider both SQLite behavior and target SQL Server compatibility;
- inspect foreign keys, nullability, uniqueness and cascade behavior;
- update SQLAlchemy models and tests consistently;
- run SQL Server readiness validation.

Do not rewrite an already-shared migration simply to alter current behavior.

Do not perform destructive migrations without explicit approval.

Never change relationship semantics only to make a test pass.
