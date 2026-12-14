# Business concepts, backend and server boundary

Read the [shared governance and role read map](../../AGENTS.md) first. Section numbers retain their original governance meaning.

## 5. Existing business concepts

Do not collapse distinct business concepts because they contain similar fields.

Important concepts currently include, among others:

- Project
- WorkforceRequest
- RequestLine
- WorkPackage
- ResourceRequirement
- Shift
- Resource
- AppUser / authentication identity
- operational responsibility / contacts
- ERP project and task information

Identity, business responsibility, requested resource, planned requirement, and actual shift assignment are not automatically equivalent concepts.

When changing relationships between these concepts, inspect existing services, projections, API contracts, migrations and tests before modifying the model.

## 6. Backend rules

For backend changes:

- keep business rules in the appropriate application/domain layer;
- avoid moving authoritative business logic into HTTP routes;
- avoid duplicating the same rule in several endpoints;
- prefer stable IDs over display names for relationships and commands;
- preserve existing API contracts unless the issue explicitly changes them;
- update serialization/API schemas consistently with model changes;
- verify authorization when adding or changing mutations.

When planning behavior changes, inspect effects on relevant:

- requirements;
- shifts;
- assignments;
- locked/manual decisions;
- capacity;
- projections;
- approvals;
- diagnostics;
- historical/audit behavior.

## 10. Server boundary validation

Changes affecting the Web/SQL backend, dependencies, architecture boundaries or migrations should consider the same validations enforced by CI:

```bash
python tools/cutover_inventory.py --check-boundaries
python tools/check_server_dependency_isolation.py
python tools/check_sqlserver_readiness.py
```

The canonical Web/SQL source set includes:

```text
app/application
app/domain
app/infrastructure/sql
app/infrastructure/acumatica
app/infrastructure/m365
app/server
migrations
```

Maintain its isolation from the legacy NiceGUI/Excel runtime.
