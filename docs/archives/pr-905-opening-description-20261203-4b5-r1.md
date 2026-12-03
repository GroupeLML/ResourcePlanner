# #869 — Mandatory superintendent CC and recipient provenance v5

## 1. Objective and accepted architecture

WorkItem [#869](https://github.com/GroupeLML/ResourcePlanner/issues/869), ASTRA-869: automatically CC every eligible active superintendent on each included project scheduling communication, regardless of assignment. Preserve legitimate To/CC, identity/address deduplication, explicit approval/send and immutable history. [Accepted ADR-039](https://github.com/GroupeLML/ResourcePlanner/blob/52f2c15cc93729e73ce4cb6fbfe4097e1d7f7025/docs/architecture/ADR-039-mandatory-superintendent-cc-and-recipient-provenance-v5.md) extends [ADR-037](https://github.com/GroupeLML/ResourcePlanner/blob/52f2c15cc93729e73ce4cb6fbfe4097e1d7f7025/docs/architecture/ADR-037-project-communication-provenance-v4-and-shift-deltas.md). Cross-project recipient exception is specific to scheduling, not application access; security role #901 is independent. Eventual approved cutover to project-only new generation (full confirmation and genuine Shift/business deltas) retires bypass-capable legacy generation and new legacy Graph drafts, preserves authorized history/shared services, never rewrites old records. No recipient-only delta, implicit send or mandatory-recipient opt-out.

## 2. Current exact authority

**PO and independent Secondary Architect ACCEPT complete bounded V2b.2b.4b.4-R1; all six NS111–116 accepted; V2b.2b.4b.4-F01 RESOLVED / CLOSED.** Accepted baseline **119 compiled records / 198 safety methods**, previously 113/189. No further corrective technical phase for 4b.4. Original 4b.4 publication/execution accepted, conformance REJECT retained as historical fact.

| Authority | Exact value |
| --- | --- |
| PR | [#905](https://github.com/GroupeLML/ResourcePlanner/pull/905) OPEN / Draft / unmerged |
| Branch | issue/869-superintendent-recipient-provenance |
| Accepted head | 52f2c15cc93729e73ce4cb6fbfe4097e1d7f7025 |
| Direct rejected parent | ecb94a8080d0db59a24b57f5cad9605732e80271 |
| Prior complete accepted head | d4d56110197560ec43e83a346c742a1b8023a0d3 |
| Main/base | e31af140605ddde30b4b6bb24032764edcc6cd7c |
| Accepted predecessor tree | eb153e36cb957ffa9230cfbe07381b2fff7deb3c |
| Original 4b.5 Draft candidate head | d5c84e9f38ef16cd0bc00013b5c6ef6d87f49772 |
| Current 4b.5-R1 Draft head | 47f5b3e6f7d30be49645c5bf3453eb063908f860 |
| Original 4b.5 candidate parent | 52f2c15cc93729e73ce4cb6fbfe4097e1d7f7025 |
| R1 direct parent | d5c84e9f38ef16cd0bc00013b5c6ef6d87f49772 |
| Original 4b.5 candidate tree | 1ab51586cc2050547cc40e0efb2c79c51a052eae |
| Current R1 candidate tree | 3e28ca258d336526bd5049533450d2288daaccc7 |
| Accepted predecessor tested synthetic merge | 40502df1b6cfa918ce6a06ea1986d1683d2df305; exact same predecessor tree |
| AGENTS.md | bfc46be93c6ddffdee66f8479b24887f67c1973a |
| Accepted predecessor cumulative scope | 62 commits, 64 files, +29,164/-486 |
| Original 4b.5 cumulative scope | 63 commits, 64 files, +29,732/-486 |
| R1 cumulative scope | 64 commits, 64 files, +29,748/-486 |

Canonical [#851](https://github.com/GroupeLML/ResourcePlanner/issues/851): #869 READY/MAIN; ASTRA-869 DONE/MAIN; #907/#912 DONE/PARALLEL; ASTRA-910 DONE/PARALLEL; 910A READY/PARALLEL; 910B/910D/910C BLOCKED/PARALLEL; #894 BLOCKED/PARALLEL; #898 BLOCKED/MAIN. 4b.5 NS117–120 and DEV-F01 published; only bounded R1 CI-F01 source-representation correction subsequently authorized; no main synchronization, 4c or later work. WorkItem incomplete, v4 authoritative, v5 inactive, risk HIGH.

Accepted distribution: C08 7; B06/B11 16; B01/B03/B04 16; B05 17; B02 17; B07 8; B08 4a 10; 4b.1 9; 4b.2 6; 4b.3 7; 4b.4 6 = 119. Fixed 4b inventory 32 cases/28 constraints (8 PK, 11 FK, 11 check cases, 2 alternate-key unique); 4b.5 ProjectCoManager NS117–120 (+4) published in Draft, candidate 123 records / 205 safety methods, not accepted; accepted baseline remains 119/198. All standalone records fixture=null, tier=null, BLOCKED/NOT_RUN; no physical admission.

## 3. Implementation scope and design

**Recipient policy:** canonical human Resource local AND ERP active; stable server-bound Competency.id and canonical ResourceCompetency membership, not project/Shift/availability/login/role. Rename preserves identity; missing/inactive binding blocks, valid zero distinct. No approximate names, legacy text, class inference/backfill. Mandatory Resource.email, requester AppUser, assigned Resource, manager/co-manager BusinessContact precedence and authorized stable Resource fallback, generator trusted principal. Canonical identity before normalized address dedup, To priority, preserve contributors; proven To equivalence may fulfill mandatory delivery. Address missing/invalid/ambiguous/injected handled fail-closed or diagnostic per authority; French employee card correction and regeneration, no auto-repair/opt-out.

**Representation:** typed source/role/project/scope/identity; stable-link graph includes inactive competitors; contradictory closure fails closed. Exact RESOURCEPLANNER/EMPLOYEE namespace, ERP principal, persisted RP nomination and authenticated issuer/subject. Valid direct manager contact survives unrelated ambiguity, invalid nonblank never falls back. Inactive resolved user/contact blocks manager delivery; inactive fallback Resource is excluded from mandatory population but not manager delivery solely for inactivity. P0–P4 historical golden unchanged, current-only P5 and separate generator closure/fingerprint; immutable baseline/current/removed context, actual envelope and artifact integrity. Shared presentation cannot alter independent delivery authority. No retroactive conversion or recipient-only delta.

**Inactive integration/SQL:** dedicated read UOW, one transaction/session/connection, materialize before release, no flush/commit/later SQL, uncertain connection discarded. Generator-disabled bypass; enabled same scope after complete current context; corroborated overlap/disjoint closure, P5 unchanged. SQLite WAL not deployed SNAPSHOT proof. P01-A batching/diagnostics, B materialized contact/physical-key union/negative cache, C qualification/class batching/Cartesian coverage/SQL order/dedup, 900 partition/bind ceiling. Three Medium observations: unbounded request-line IN, inherited per-uncached-Shift-override contact reads, separate asset Planning unbounded statements. Representative SQL Server evidence required.

**Offline qualification:** conditional populated DEV only, exclusive reservation/quiescence, confined credentials/routing, recoverability/shared-server limits; never PROD/ERP. Q2a/R1 deterministic ownership/approval/manifest/journal schema v3, Q869_PHYSICAL_OWNERSHIP_1, Q869_AVAILABILITY_IMPACT_1 and Q869_AVAILABILITY_SCENARIO_REQUIREMENTS_1; 13 admitted/8 gated profiles, RequestApprovalRevision excluded. No field stripping/downgrade/fallback. V1-R2 filtered Resource.external_id, empty resource_multiplicity, unfiltered legacy demand/segment uniqueness, SQL Server vs SQLite null-slot distinction. Distinct-ID B06/B11 bridge; impossible duplicate Resource domain-only. Five live commands disabled exit 3; amended offline plan temporarily rejected exit 2; safe restoration mandatory.

**Standalone specifications:** C08 global holiday authority absent; B06/B11 competing identity/closure/fault; B01/B03/B04 seven writer transitions, legacy text-only NON_MANAGED_BEHAVIORAL, physical B03 blocked; B05 12 managed/five raw, originating projection/raw blockers; B02 17 PROFILE_GATED (7 positive, 8 faults, 2 final), case 68 malformed requester before address reads; B07 comparison/population, no invented raw FK spelling rejection. B08 4a NS79–88 five slices/24 rows, five gated; 4b.1 NS89–97 eight slices/16 rows, NS93 ERP gated, Resource.resource_class logical only; 4b.2 NS98–103 six PK/check cases/eight rows, textual-code/UUID distinction and external completeness predicate/profile boundary; 4b.3 NS104–110 seven competency/membership cases/14 rows, textual FK and ordered composite key. UUID prefix 8694b000, three-digit NS89–120, nine-digit slot 1–999999999, exact integers; prior helpers unchanged. One invalid hypothetical attempt outside valid starting ownership. Independent deployed binding/comparison, competing controls, absence/anchor, rejection/rollback, full nonfixture preservation and cleanup/recovery; fail closed, no retry/fallback/commit/admission.

### 4b.4 accepted Project cases and F01

| NS | Case | Intended constraint |
| --- | --- | --- |
| 111 | PROJECT-PK | pk_projects |
| 112 | PROJECT-NUMBER-UNIQUE | uq_projects_number |
| 113 | PROJECT-MANAGER-CONTACT-FK | fk_projects_project_manager_contact_id_business_contacts |
| 114 | PROJECT-OVERRIDE-CONTACT-FK | fk_projects_operational_responsible_override_contact_id_business_contacts |
| 115 | PROJECT-CO-MANAGERS-VERSION | ck_projects_co_managers_version_positive |
| 116 | PROJECT-OVERRIDE-VERSION | ck_projects_ck_projects_operational_responsible_override_version_positive |

B08 prefix, SCHEMA_COMPATIBLE_SYNTHETIC. Six cases, ten valid starting rows (six Projects/four contacts), six hypothetical attempts, fifteen starting/attempted row identities and seventeen scalar identities incl absent FK targets. Two separate nullable physical contact FKs, other target valid; ERP manager external identity logical only. Unfiltered number unique distinct from lookup index; independent anchors. Both nonnullable versions >=1, valid 1, invalid 0/-1, NULL distinct NOT NULL. Migration 0001 for 111–113, 0010 for 114/116, 0007 for 115; NS114 SQLite unnamed inline FK vs MSSQL named FK.

**F01 resolved:** original regression tested source constant rather than emitted name. Migration 0010:112–116 passes already-prefixed constant without op.f; Base line 13 ck_%(table_name)s_%(constraint_name)s through env.py:23 Base.metadata adds prefix. NS115 migration 0007 uses op.f. Actual offline SQL Server:
```sql
ALTER TABLE projects ADD CONSTRAINT ck_projects_ck_projects_operational_responsible_override_version_positive CHECK (operational_responsible_override_version >= 1);
ALTER TABLE projects ADD CONSTRAINT ck_projects_co_managers_version_positive CHECK (co_managers_version >= 1);
```
NS116 ORM, source constant and SQLite inline identity: ck_projects_operational_responsible_override_version_positive. Predicate operational_responsible_override_version >= 1. Historical migration 0010 unchanged. Corrected exact name propagates to specification, hypothetical mutation, rejection expectation and canonical validation. Independently verify deployed dialect/table/name/column/predicate; verified=false, unknown/mismatch STOP_RETAIN_RECOVERY_OBLIGATIONS; wrong rejection/unexpected success STOP_AND_ROLLBACK. No interchangeable names, normalization, suffix/fuzzy matching, predicate-only or inferred deployed authority. NS111–115 exact canonical replay; reversing only NS116 corrected authority fields and digests restores entire rejected record. All other images, controls, rollback, preservation and recovery unchanged.

## 4. Principal files and preserved contracts

[Files changed](https://github.com/GroupeLML/ResourcePlanner/pull/905/files), [commits](https://github.com/GroupeLML/ResourcePlanner/pull/905/commits): domain superintendent_population/recipient_resolution, communication_recipient_identity/authority/policy/composition/provenance, project_communication/messages/context/actual recipients/artifact integrity; SQL capture/presentation/acquisition/read UOW/repositories, operational_contact_repository, asset_qualification, availability_class_scope; project_communications, server composition/http/runtime, .env.example staged only; qualification compiler/CLI/tests, domain/persistence/integration/golden/batching tests; ADR-037/039, contract/runbook. Full inventory in immutable archives.

Preserve ADR-036 asset/standard-hours/prepared text+HTML, ADR-037 genuine Shift deltas/latest eligible baseline, #593 identity, #879 Resource.email, #880 optional phone, #881 editing, #882 dedup, #892 presentation, ERP/RBAC/Planning, explicit approval/lifecycle, one message/project, historical access/audit. No schema migration, historical rewrite, provider calls/send/replay, new startup jobs, DB options, profile widening, cross-project access, emergency/demand/approval expansion or CI weakening. No activation.

## 5. Concise phase acceptance register

Exact historical checkpoint links, intermediate dispositions, CI jobs and source hashes are preserved verbatim in the three immutable archives (§9) and technical records. This table identifies the scoped accepted boundaries, not new GitHub approvals.

| Scope | Disposition / checkpoint |
| --- | --- |
| 1A/1B | Population/resolution ACCEPT after namespace/fixture/privacy corrections, 06f418c / 49212c5 |
| 1C.1/.2/.3 | Inactive context, serialization, P5/delta/storage ACCEPT, 4562385 / 4999dd8 / 1bb4f35 |
| 2A capture/2A.1a/b | Typed source correction/current-only P5/history/actual envelope/integrity ACCEPT, 66af65a–45df90c |
| 2A.2a/b/c.1/R1 | Persisted ERP/generator/co-manager/nomination ACCEPT, 12ec9c4 / 68c2400 / b651350 / 154c92c |
| R2a/R2b/B01 | Shared presentation/frozen ownership ACCEPT, 6ec5d9f / 044f23c; B01 resolved |
| I.1/F01/I.2a | Inactive UOW/cleanup/current capture ACCEPT, 89352d6 / a0e9ebe |
| P01-A/B/C; I.2b | Batching ACCEPT with three Medium observations; generator inactive ACCEPT, 43f1c99 / c81e5f9 / 3e9a288 / 88168d9 |
| Q1/Q2a/R1 | Conditional populated DEV/offline safety ACCEPT, 46ff21a / 4b4fb54; #907 sync 04260b8 |
| R1a/V1-R2 | Partial catalogue/availability; offline V1-R2 ACCEPT 487562e, V1-F01/F02 and V1-R2a-F01 closed; R1a-C1-F01 OPEN |
| V2a C08, V2b.1 B06/B11 | Standalone ACCEPT ec747f4 / 7797011 |
| V2b.2a B01/B03/B04 | ACCEPT ff9bd76, physical B03 blocked |
| V2b.2b.1 B05 | ACCEPT 0d5e86c, privacy correction e277507; F01 resolved, five raw blockers |
| V2b.2b.2a/b/c B02 | ACCEPT WITH OBSERVATIONS ffd99f4 (N01, 56→63), ACCEPT 68a1b07 (63→71), 1b1803f (71→73); 17 standalone, physical unresolved |
| V2b.2b.3a-R1 B07 | ACCEPT 1f1d64c; 73→76, 150 methods |
| V2b.2b.3b/R1 B07 | ACCEPT e04f7f1 after 6bb0d9f; 76→81, 158 methods; F01 resolved, F02 cleared without frontend changes |
| V2b.2b.4a-R2 | ACCEPT 73d9aac; 81→91, 166 methods; fixed 4b scope |
| V2b.2b.4b.1-R1 | ACCEPT fd4146b; 91→100, 173 methods |
| V2b.2b.4b.2 | ACCEPT d73d989; 100→106, 181 methods |
| V2b.2b.4b.3 | ACCEPT synchronized d4d5611 after 09883fb; 106→113, 189 methods |
| V2b.2b.4b.4 | ecb94a8 publication/source preservation/execution ACCEPTED; conformance REJECT F01 NS116; no blocking defect NS111–115; retained 113/189 |
| V2b.2b.4b.4-R1 | 52f2c15cc93729e73ce4cb6fbfe4097e1d7f7025 complete bounded PO/Secondary Architect ACCEPT; F01 RESOLVED/CLOSED; 113→119, 189→198; six cases, nine targeted methods, both replays and rendering PASS; no further correction |
| V2b.2b.4b.5 + DEV-F01 | d5c84e9f38ef16cd0bc00013b5c6ef6d87f49772 publication, source preservation and both complete Python suites PO ACCEPTED; CI #3321 overall FAILURE (CI-F01 scanner only); DEV-F01 OPEN pending conformance/PO disposition |
| V2b.2b.4b.5-R1 | 47f5b3e6f7d30be49645c5bf3453eb063908f860 one-file representation correction published, fresh CI and independent Secondary Architect review pending; CI-F01 OPEN |
| Later | 4c–4e, physical qualification, integration and activation deferred |

## 6. Actual validation and evidence

### Exact accepted predecessor 4b.4-R1 publication

Four corrective files +219/-7 against ecb94a8; complete recursive tree verification no other leaf change.

| File | Diff | Exact blob |
| --- | --- | --- |
| tools/qualification_869_safety.py | +20/-1 | 6dcfd9c9b8f7bc3e34bdfcb4b47c6ac1cbc74ed0 |
| tests/test_869_sqlserver_qualification_safety.py | +151/-6 | 874c955132c90b3a8e19e466d40257000ae0ed47 |
| docs/SQLSERVER_869_QUALIFICATION_RUNBOOK.md | +24/-0 | 10f9c2228e3b8a0301a1901dd66ca8f6cd6746c0 |
| docs/architecture/ASTRA-869-implementation-contract.md | +24/-0 | f4b3988a09d7e04a2bf5368c6c6c388fdb34b241 |

Accepted compiler prefix and all 189 methods/assertions byte-identical; all seven original 4b.4 identities retained, three affected methods amended and two new methods. Unchanged protected blobs: 0010 f581840a9f85a06d89b690f5ccc431640bbf4b1e; 0007 11c390d673f063da1217e6ee3aeca1dde7b7c7da; Base ca47b1c1702451b7518129860f41aaabd086f772; env a06a207535a58bf0fbc990e3b6157562685017aa; ORM a0ec48d43d74cce84fa833df58d25e1f326d6dc3; workflow 430902b47b7c922f10059d68189af708331ba6d1.

**Full repository CI independently PO ACCEPTED:** [CI #3319](https://github.com/GroupeLML/ResourcePlanner/actions/runs/46978489354) attempt 1 SUCCESS at exact head/tree in §2, actual checkout 40502df1b6cfa918ce6a06ea1986d1683d2df305. Shard 0 job 143812740273: 1376 PASS/53 skipped, all 198 methods individually PASS and nine 4b.4/R1 methods individually PASS. Actual full-repository offline migration rendering, exact rejected-candidate replay, exact accepted 113-record replay PASS (test_v2b2b4b4_r1_actual_offline_migration_rendering, test_v2b2b4b4_r1_exact_rejected_replay_and_wrong_authorities, test_v2b2b4b4_preserve_113_records_and_namespace_disjointness). Shard 1 job 143812740266: 1396 PASS/13 skipped. Aggregate 2772 Python PASS/66 skipped; historical golden, SQLite budgets, actual whole-tree privacy, compilation, runtime, Docker, server isolation PASS; frontend job 143812740945 105/105 PASS; live SQL Server job 143812743763 SKIPPED. [Dev Cockpit #399](https://github.com/GroupeLML/ResourcePlanner/actions/runs/46978489353) attempt 1 SUCCESS, job 143812619219 131 backend tests PASS and applicable remaining checks PASS.

**Independent Secondary Architect full-checkout ACCEPT:** nine targeted methods PASS, actual repository offline Alembic NS115/NS116 rendering, original defective candidate fails new rendering regression, eleven supplemental independently rehashed alternatives refused; exact NS111–115 canonical equality, NS116 authorized-field-only correction, accepted 113-record replay PASS. All 189 accepted predecessor methods/assertions and seven original 4b.4 identities preserved. Six cases/10 rows/6 hypothetical attempts/15 row identities/17 scalar identities; no remaining blocking defect in bounded re-review. PO ACCEPT all six.

**Historical restricted Mode C:** full checkout/DNS unavailable, Python 3.13.5 / SQLAlchemy 2.0.50 / Alembic 1.18.4. Both corrected additions hash-matched/compiled, five exact prior methods PASS on restricted two-model support (0.104s), exact unaffected replay, 30 prior + nine F01 supplemental negatives refused, 594 UUID samples, isolated ORM/MSSQL/SQLite rendering PASS. Full repository entry-point/rendering/replay then deferred, now actual CI and independent full-checkout review passed. No local physical connection. Distinguish these three modes.

### Original bounded 4b.5 Draft publication (publication and Python execution accepted; conformance pending)

Parent 52f2c15cc93729e73ce4cb6fbfe4097e1d7f7025; tree 1ab51586cc2050547cc40e0efb2c79c51a052eae; one guarded nonforced commit d5c84e9f38ef16cd0bc00013b5c6ef6d87f49772, +569/-1, exactly four changed leaves and all 1,104 other leaf entries unchanged.

| File | Diff | Candidate blob |
| --- | --- | --- |
| tools/qualification_869_safety.py | +198/-0 | d81d4454bcbfb4c568997ccf92aaa20a7b883955 |
| tests/test_869_sqlserver_qualification_safety.py | +333/-1 | 10bd118380a27a922f99d8cb705c90aab09984d8 |
| docs/SQLSERVER_869_QUALIFICATION_RUNBOOK.md | +19/-0 | da505423bcbd4a72a326d42dc05fb8f79f95e8e7 |
| docs/architecture/ASTRA-869-implementation-contract.md | +19/-0 | e800f8bcd0dfdb03042afd2a64d5b06d2bbb4d40 |

DEV-F01: only source extraction/verification in test_v2b2b4b4_r1_exact_rejected_replay_and_wrong_authorities changed; pin and verify exact 365928-byte accepted compiler prefix (6dcfd9c9b8f7bc3e34bdfcb4b47c6ac1cbc74ed0), then retain existing three reversals, rejected blob 2d7f30b17d40ad20c48bf0a7856ab717fe1921a3 and all semantic assertions. Positive append and negative changed/truncated prefix tests. Independent byte/hash reversal verified; actual historical semantic replay subsequently PASS at original 4b.5 candidate in CI #3321, not yet at R1. Compiler predecessor byte-identical; restoring the single old test line and removing the new class reconstructs exact accepted test blob 874c955132c90b3a8e19e466d40257000ae0ed47. All other 197 accepted methods preserved.

NS117 CO-MANAGER-COMPOSITE-PK (pk_project_co_managers, project_id then business_contact_id); NS118 CO-MANAGER-PROJECT-FK (projects.id); NS119 CO-MANAGER-CONTACT-FK (business_contacts.id); NS120 CO-MANAGER-CREATOR-FK (app_users.id). Complete typed images, independent creator identity, owned graph, disjoint namespace, competing-reference and deployed constraint-binding obligations, exact duplicate anchor or missing target/absent attempted key, mandatory rollback and independent verification, nonfixture preservation and retained recovery. NS117 valid repeated individual components; contact/project index nonunique and not constraint authority. Four records, 21 starting rows, four hypothetical attempts, 24 distinct row identities and 18 scalar keys. All fixture=null, tier=null, BLOCKED/NOT_RUN; no physical admission. Candidate 123/205; accepted 119/198.

Mode C explicitly authorized; terminal GitHub DNS unavailable. Exact additions compiled and hash-matched. Four exact new methods (namespace/accounting, complete images/graph, attempts/recovery, rehashed semantic negatives) PASS in restricted source-derived four-model support, 400 UUID samples and 91 rehashed alternatives. Exact migration 0007 and ORM model blob verified; isolated actual migration offline SQL Server dialect rendering and isolated SQLAlchemy metadata with source-derived naming and minimal target stubs PASS for all four names, PK order, FK columns/targets, nonnull/default and nonunique index. Not full repository execution; no database connection. At publication full repository validation was deferred; subsequent original-candidate execution evidence is recorded below, not transferred to R1.

**Actual original-candidate CI #3321 — PO accepts publication, preservation and complete Python execution; overall FAILURE.** [Run 47131804231](https://github.com/GroupeLML/ResourcePlanner/actions/runs/47131804231) at d5c84e9f38ef16cd0bc00013b5c6ef6d87f49772, synthetic merge 973824a516e95ad0c3e473c4eef55434422b9591 with exact original candidate tree and ordered parents independently PO verified. Shard 0 job 144343327590: 1537 executed / 1489 PASS / 48 skipped, 1052.569s; all 205 safety methods, all seven new methods and corrected historical DEV-F01 regression individually PASS; actual 119-record replay, actual ORM/full repository offline Alembic and SQLite budgets PASS. Shard 1 job 144343327607: 1308 executed / 1290 PASS / 18 skipped, 783.367s; verification suite SUCCESS, actual whole-tree privacy scan FAILURE, sole finding unc_path in tests/test_869_sqlserver_qualification_safety.py:8202. Aggregate 2779 PASS/66 skipped/zero Python test failures. Frontend 105/105, compilation, runtime, Docker and isolation PASS; live SQL Server SKIPPED. [Cockpit #400](https://github.com/GroupeLML/ResourcePlanner/actions/runs/47131804415) SUCCESS, job 144343217853 actual 131 backend tests. DEV independently confirmed job status, suite counts, seven new methods, corrected historical regression and precise scanner finding in logs; PO's full execution assessment retained.

### Current 4b.5-R1 Draft correction (not accepted)

CI-F01: the line-8202 expected correction bytes literal contains escaped newline representations that match the unchanged line-oriented UNC regex, not an actual network location. Only representation in test_v2b2b4b5_preserve_119_records_and_predecessor_source changed: one long bytes literal replaced by adjacent explicit line bytes literals, with a raw bytes fragment for the historical embedded escaped newlines. Expected value remains independently fixed, exactly 726 bytes, Git blob 84e45b14a81a7bf15b6842e75ca5a1781b3d87f9, SHA-256 5eeb0b0c34d8ec51024f918ff390d8c11ce5470865ea08a48ae66c49aaf77780. No scanner exception or suppression. Old/new representation blobs 81644f9c71db47534c3e3b231d48562df251904a / a5a2f64a5eaae0938c23ec4af305aa7ff4775ced; old/new complete affected method blobs b9fe26e92f9ab9524fbb31ad49d0b521e10ebd93 / 1cfb80163a03faab6ca6159a640c79bd11bae09f. All assertions unchanged; the original DEV-F01 method and other 204 methods byte-identical. All 205 method identities retained; 123/205 candidate, accepted 119/198. Exact predecessor reconstruction retains blob 874c955132c90b3a8e19e466d40257000ae0ed47; compiler d81d4454bcbfb4c568997ccf92aaa20a7b883955 and 365928-byte accepted prefix 6dcfd9c9b8f7bc3e34bdfcb4b47c6ac1cbc74ed0 unchanged. All NS117–120 compilation inputs/records unchanged by the test-only representation correction.

Guarded nonforced advancement to 47f5b3e6f7d30be49645c5bf3453eb063908f860, direct parent d5c84e9f38ef16cd0bc00013b5c6ef6d87f49772, base e31af140605ddde30b4b6bb24032764edcc6cd7c, tree 3e28ca258d336526bd5049533450d2288daaccc7. Exact one-file delta +17/-1: tests/test_869_sqlserver_qualification_safety.py blob ef82ffe18573c26c52859eda39c11152c393d022. Complete recursive tree comparison: 1107 of 1108 leaf entries unchanged, including compiler, runbook, contract, ORM, migration, workflows, scanner and exclusions.

Mode C explicitly authorized: terminal GitHub DNS unavailable and no full checkout. Independently hash-verified actual scanner source ab7cb7dfc0a57f434a89364520632371e29331b7. Python executed both exact representations, confirmed equal bytes, compiled both complete affected-method extracts (hash-matched), ran actual unchanged _scan_text on each exact method at its original line offset: old one finding at line 8202, new zero findings; synthetic UNC positive control detected. Exact complete test source reverse-replacement and predecessor reconstruction independently hash-verified using connector data. Complete module compilation, full affected unittest and historical DEV-F01 execution, full 119-record replay, both complete Python shards and actual whole-tree scan NOT RUN locally; deferred to fresh unchanged exact-head CI, including all remaining validation listed above. This is isolated source execution, not a whole-tree scan.

One immediate lookup for R1: [CI #3322](https://github.com/GroupeLML/ResourcePlanner/actions/runs/47137948977) IN PROGRESS; [Cockpit #401](https://github.com/GroupeLML/ResourcePlanner/actions/runs/47137949043) QUEUED. No polling. Both DEV-F01 and CI-F01 OPEN pending fresh exact-head execution, independent Secondary Architect conformance and PO disposition; 4b.4-F01 remains CLOSED. No physical qualification or additional scope authorized.

### Significant historical execution

4a-R2 [CI #3308](https://github.com/GroupeLML/ResourcePlanner/actions/runs/46798223790) / [Cockpit #393](https://github.com/GroupeLML/ResourcePlanner/actions/runs/46798223707): 2740 PASS/66 skipped, 166 methods/81 replay. 4b.1 [CI #3309](https://github.com/GroupeLML/ResourcePlanner/actions/runs/46906009721) / [Cockpit #394](https://github.com/GroupeLML/ResourcePlanner/actions/runs/46906009719): 2747/66, 173/91 replay. 4b.2 [CI #3310](https://github.com/GroupeLML/ResourcePlanner/actions/runs/46928378604) / [Cockpit #395](https://github.com/GroupeLML/ResourcePlanner/actions/runs/46928378181): 2755/66, 181/100 replay. All SUCCESS.

4b.3 [CI #3311](https://github.com/GroupeLML/ResourcePlanner/actions/runs/46936415730) attempts 1/2 shard 0 jobs 143659338399/143679747226 CANCELLED near 20 minutes, 189 methods/eight new/106 replay passed before cancellation; SQLite budgets not executed, no specific assertion failure. #911/#913 synchronization only inherited three architecture docs and Python timeout 20→30; [CI #3314](https://github.com/GroupeLML/ResourcePlanner/actions/runs/46958833581) maintenance evidence not #869 acceptance. Synchronized d4d5611 [CI #3315](https://github.com/GroupeLML/ResourcePlanner/actions/runs/46962821284) / [Cockpit #397](https://github.com/GroupeLML/ResourcePlanner/actions/runs/46962821477) SUCCESS 2763 PASS/66 skipped, 189/eight new/106 replay. Secondary Architect ACCEPT, supplemental 14/19/17 identities and 11 refused alternatives.

Rejected ecb94a8 [CI #3317](https://github.com/GroupeLML/ResourcePlanner/actions/runs/46972286055) / [Cockpit #398](https://github.com/GroupeLML/ResourcePlanner/actions/runs/46972286038) SUCCESS, synthetic e3f68f9acc98c9c26c456e9034c43d831d7a9a6b, tree 27d3b24e088300030e4638f03ce834cbd2654f0a; shard 0 job 143790130133 1341/48 skipped, shard 1 143790130018 1429/18 skipped, aggregate 2770 PASS/66 skipped, 196 methods/seven new/113 replay, frontend 105/105/Cockpit 131. Publication +666/-0 and source preservation accepted; metadata test missed emitted name; Architect REJECT F01, no blocking defect 111–115; 10/15/17 identities and 15 refused rehashed alternatives. Later corrected only F01. All older detailed evidence retained in archives. No evidence transferred between heads.

## 7. Findings and deferred gates

R1a-C1-F01 OPEN; C1b.2a INCOMPLETE; V2b.2b.1-F01 RESOLVED; V2b.2b.3b-R1 F01 RESOLVED; V2b.2b.2a-N01 unchanged/nonblocking; V2b.2b.4b.4-F01 RESOLVED / CLOSED. V2b.2b.4b.5-DEV-F01 and V2b.2b.4b.5-CI-F01 BLOCKING / OPEN pending fresh R1 candidate execution, independent Secondary Architect conformance and PO disposition.

4c–4e, remaining B-family cases/writers, V3 independent outcomes/background/resource-class/cross-project authority, V4 nonfixture preservation/final binding, C1b.2b integration, amended offline planning restoration, C1b.3 reviewed admission deferred. Preserve gated shapes, originating projection and C08 global holiday blockers. Q2b physical fixture/transaction/recovery/collision/application checks, Q2c A–G scenarios/instrumentation and distinct F storage/representation, independent Q2 readiness, separate Q3 execution and Q4 acceptance. No physical qualification/admission/restoration/integration authorized.

## 8. Production risk and release gates

HIGH, not final PMRA. v4 authoritative; v5 inactive. No migration, rewrite, provider action, DB options or activation. P01 shared paths require v4 and representative SQL Server qualification. Reconcile previews, PREPARED/APPROVED batches, Graph drafts, partial SMTP before promotion; compatible partial completion or postpone audited resolution, no SENT replay/stale bypass/rewrite. Resolve outstanding legacy drafts before cutover. Verify PREV rollback with actual v5 artifacts/schema, no assumed old-code compatibility; backup/drain/readiness/operator authority.

SQL Server 2017 actual constraints/collation/parameter limits/JSON/driver, multi-session SNAPSHOT coherence, isolation restore/pool cleanup, scale/contention/performance/safety. Reserved populated DEV only with restricted routing/credentials, exclusive reservation, backup/log/restore proof, recovery owner/time, abort thresholds/monitoring, deterministic scope, independent nonfixture/cleanup/restart proof. Shared host/SQL isolation not assumed; never PROD/ERP; live commands disabled. Separate operational lifecycle/UI/API/provider, legacy retirement and activation authorization; final integrated exact-head Architect conformance, applicable CI/qualification, final PMRA/deployment/rollback and explicit PO Ready/merge authorization. Human alone merges; post-merge #851 reconciliation separate. No new executable validation claimed by description maintenance.

## 9. Durable historical and technical references

Current pinned [ASTRA-869 implementation contract](https://github.com/GroupeLML/ResourcePlanner/blob/52f2c15cc93729e73ce4cb6fbfe4097e1d7f7025/docs/architecture/ASTRA-869-implementation-contract.md) and [SQL Server qualification runbook](https://github.com/GroupeLML/ResourcePlanner/blob/52f2c15cc93729e73ce4cb6fbfe4097e1d7f7025/docs/SQLSERVER_869_QUALIFICATION_RUNBOOK.md) retain exact technical matrices, source bindings and execution history; historical pending labels superseded only by current scoped disposition.

All three archives are verbatim historical-only, not current acceptance/implementation authority, not for application deployment/merge. Retain dedicated [archive branch](https://github.com/GroupeLML/ResourcePlanner/tree/archive/pr-905-description-20261130).

- First: [description](https://github.com/GroupeLML/ResourcePlanner/blob/82b57214ee230aee3126825f073c414b598ddd06/docs/archives/pr-905-opening-description.md) / [metadata](https://github.com/GroupeLML/ResourcePlanner/blob/82b57214ee230aee3126825f073c414b598ddd06/docs/archives/pr-905-opening-description.metadata.md); commit 82b57214ee230aee3126825f073c414b598ddd06; description c8c3331a9f871328d3112023906697ce8828196c; metadata 111ba7646f51e9e28f8aa9ef82c103611ecdeb63. 257979 UTF-16/258341 UTF-8.
- Second: [description](https://github.com/GroupeLML/ResourcePlanner/blob/6d59f3a8b366bc3f508fbef65963bca66d3b86de/docs/archives/pr-905-opening-description-20261202.md) / [metadata](https://github.com/GroupeLML/ResourcePlanner/blob/6d59f3a8b366bc3f508fbef65963bca66d3b86de/docs/archives/pr-905-opening-description-20261202.metadata.md); commit 6d59f3a8b366bc3f508fbef65963bca66d3b86de; description 394d31e855941e075be13a3bd9b652a1f407e503; metadata 3dab03f271bab5e3061919e4ef114f74dfcf5706. 65026 UTF-16/65108 UTF-8.
- Third: [description](https://github.com/GroupeLML/ResourcePlanner/blob/b3615838322d951f703c3b9648b524fbc866bd24/docs/archives/pr-905-opening-description-20261203.md) / [metadata](https://github.com/GroupeLML/ResourcePlanner/blob/b3615838322d951f703c3b9648b524fbc866bd24/docs/archives/pr-905-opening-description-20261203.metadata.md); commit b3615838322d951f703c3b9648b524fbc866bd24; description 3235e3340751bdf307f14827165956e4be72c452; metadata 1eb747a3c91fac167569357fc577c5d507c5b39f. Source head 52f2c15cc93729e73ce4cb6fbfe4097e1d7f7025, base e31af140605ddde30b4b6bb24032764edcc6cd7c, updated 2026-12-02T21:50:17Z. 59835 UTF-16/59964 UTF-8; SHA-256 d1096ff303ccce061ec8862d1bbb186b7470915081de9fbfc922baf02445595f. Independent PR metadata/REST/file/direct blob equality proven; prior four files unchanged. Old labels kept verbatim.

Maintain material scope, findings, exact-head evidence and gates under AGENTS.md §18. This third consolidation changes only the retained archive branch and opening description, records existing PO acceptance, no implementation/main/CI/roadmap change, no new phase or merge authority.
