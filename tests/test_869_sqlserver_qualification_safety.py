"""Offline Q2a safety contracts: no application, DBAPI or SQL Server fixtures."""
from __future__ import annotations

import copy
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from tools import qualification_869_safety as s
from tools import qualify_869_sqlserver as cli


NOW = datetime(2030, 1, 1, 12, 0, tzinfo=timezone.utc)
ROW_ID = "11111111-1111-4111-8111-111111111111"
RUN_ID = "22222222-2222-4222-8222-222222222222"


def prior_review(ch):
    return dict(status="PASS", evidence_digest=ch*64, review_ref="REVIEW-01")


def approval():
    return dict(schema_version=3, ownership_contract=s.OWNERSHIP_CONTRACT, source_head="a"*40, source_tree="b"*40,
                protected=dict(s.PROTECTED),
                target=dict(server="fixture-host", database="q869_test", classification="DEDICATED_ISOLATED"),
                routing=dict(host="fixture-host", port=None),
                prerequisites=dict(version="14.0.3445.2", alembic_revision="revision", driver="driver-build"),
                mode="WORKLOAD", window=dict(start="2030-01-01T11:55:00Z", end="2030-01-01T12:35:00Z"),
                recovery_until="2030-01-01T12:45:00Z", manifest_digest=None,
                grants=[dict(scenario="A06", tier="T0")],
                fixture_limits={"T0": {"Project": 2}},
                limits=dict(s.CANDIDATE_LIMITS),
                performance={k: dict(metric=v[0], samples=v[1], target=v[2], maximum=v[3])
                             for k, v in s.CANDIDATE_PERFORMANCE.items()},
                monitoring=dict(authority="IT-01", reserved=True, monitoring_available=True, recovery_authorized=True),
                operator="operator-01", approval_ref="PO-01", it_approval_ref="IT-01",
                recovery_approval_ref="REC-01", capacity_tiers={}, deadlock_approval=None,
                environment=dict(reservation_ref="RES-01", reservation_until="2030-01-01T13:00:00Z",
                                 quiescence_ref="QUI-01", credential_scope_ref="CRED-01",
                                 backup_ref="BACKUP-01", backup_at="2030-01-01T10:00:00Z",
                                 backup_max_age_seconds=14400, log_backup_ref="LOG-01",
                                 restore_capability_ref="RESTORE-01", restore_evidence_kind="RESTORE_REHEARSAL",
                                 recovery_owner="IT-RECOVERY",
                                 recovery_procedure_ref="PROC-01"),
                scope=dict(week_start="2030-01-07", availability_digest="1"*64,
                           competency_digest="2"*64, background_digest="3"*64,
                           preservation_digest="4"*64,
                           expectations=[dict(scenario="A06", tier="T0", status="READY",
                                              expected_digest="5"*64, max_active=1, concurrency_ref=None)]),
                progression=dict(stage="T0", admission_ref="STAGE-01",
                                 prior_evidence={"PILOT": prior_review("6")}, monitoring_ref="MON-01", monitoring_connections=1,
                                 contention_ref=None),
                shared_limits=dict(io_latency_ms=100, prod_latency_ms=200, erp_latency_ms=200),
                probe_permit=None)


STAMP = "2030-01-01T12:00:00Z"
CONTACT_ID = "33333333-3333-4333-8333-333333333333"
USER_ID = "44444444-4444-4444-8444-444444444444"
RESOURCE_ID = "55555555-5555-4555-8555-555555555555"
COMPETENCY_ID = "66666666-6666-4666-8666-666666666666"
REQUIREMENT_ID = "77777777-7777-4777-8777-777777777777"


def managed_row(model, values, references=()):
    return dict(identity=s.derived_identity(model, values), values=values,
                alternate_keys=s.derived_alternate_keys(model, values),
                collision_keys=s.derived_collision_keys(model, values),
                references=list(references),
                expected_row_digest=s.managed_row_digest(model, values))


def ref(column, parent, target_column="id", kind="PHYSICAL"):
    return dict(column=column, target_column=target_column, kind=kind,
                identity=copy.deepcopy(parent["identity"]))


def project_values():
    return dict(id=ROW_ID, erp_external_id=None, number="Q869-project", name="Q869-project",
                client=None, project_manager_external_id=None, project_manager_name=None,
                project_manager_contact_id=None, operational_responsible_override_contact_id=None,
                operational_responsible_override_version=1, co_managers_version=1,
                status="active", created_at=STAMP, updated_at=STAMP)


def plan(a):
    return dict(schema_version=3, ownership_contract=s.OWNERSHIP_CONTRACT, run_id=RUN_ID, source_head=a["source_head"],
                source_tree=a["source_tree"], target=copy.deepcopy(a["target"]),
                tier="T0", scenarios=["A06"], week_start=a["scope"]["week_start"],
                rows=[managed_row("Project", project_values())], resource_multiplicity=[], probe=None)


def contact_values(**overrides):
    return dict(dict(id=CONTACT_ID, display_name="Q869-contact", email=None, phone=None,
                     active=True, source="LOCAL", external_system=None, external_entity=None,
                     external_id=None, version=1, created_at=STAMP, updated_at=STAMP), **overrides)


def user_values(**overrides):
    return dict(dict(id=USER_ID, issuer=None, subject=None, display_name="Q869-user",
                     email=None, employee_external_id=None, erp_user_id=None,
                     business_contact_id=None, roles_json="[]", active=True,
                     created_at=STAMP, updated_at=STAMP), **overrides)


def competency_values(**overrides):
    return dict(dict(id=COMPETENCY_ID, name="Q869-competency", description=None, active=True,
                     sort_order=0, resource_class_code=None, resource_class_version=1,
                     created_at=STAMP, updated_at=STAMP), **overrides)


def requirement_values(**overrides):
    return dict(dict(id=REQUIREMENT_ID, legacy_segment_id=None, project_id=ROW_ID,
                     workforce_request_id=None, source_request_line_id=None, approved_task_catalog_item_id=None,
                     approved_operational_responsible_override_contact_id=None,
                     operational_responsible_override_contact_id=None,
                     captured_operational_responsible_contact_id=None,
                     captured_operational_responsible_source_type=None,
                     captured_operational_responsible_source_entity_id=None,
                     captured_operational_responsible_status=None,
                     captured_operational_responsible_diagnostics=None,
                     operational_responsibility_context_provenance="LEGACY_UNKNOWN",
                     operational_responsibility_context_version=None, approved_request_version=None,
                     approved_contact_context_status="NOT_APPLICABLE", approval_revision_id=None,
                     approved_entry_key=None, approval_reference_status="NOT_APPLICABLE",
                     assigned_resource_id=None, start_date="2030-01-07", end_date="2030-01-07",
                     planned_hours="8.00", desired_active_days=1, load_profile="UNIFORM",
                     status="Planifié", description=None, source_effort_id=None,
                     required_resource_class=None, required_competency=None, required_competency_id=None,
                     planning_type="Flexible", priority="Normale", outside_standard_hours_allowed=False,
                     confirmation="Confirmée", confirmation_overridden=False, origin="AD_HOC",
                     created_by_external_id=None, created_by_name=None, created_at=STAMP,
                     updated_at=STAMP), **overrides)


def reimage(row, values=None, references=None):
    return managed_row(row["identity"]["model"], values if values is not None else row["values"],
                       row["references"] if references is None else references)


def source(a):
    return dict(head=a["source_head"], tree=a["source_tree"], clean=True, protected=dict(s.PROTECTED))


def env():
    return {s.OPT_ENV: s.OPT_IN, s.URL_ENV: "mssql+pyodbc://fixture-host/q869_test"}


def preflight(a):
    return dict(schema_version=3, ownership_contract=s.OWNERSHIP_CONTRACT, approval_digest=s.digest(a), target=copy.deepcopy(a["target"]), version=a["prerequisites"]["version"],
                edition="Standard", compatibility=140, collation="SQL_Latin1_General_CP1_CI_AI",
                snapshot="ON", rcsi=False, recovery="FULL", alembic_revision="revision",
                python="3.12.14", sqlalchemy="2.0.52", pyodbc="5.3.0", alembic="1.19.1",
                driver="driver-build", constraints_verified=True, permissions_verified=True,
                reservation_verified=True, monitoring_verified=True, no_consumers=True,
                environment={key: True for key in s.ENV_FACTS},
                scope=dict({key: a["scope"][key] for key in s.SCOPE_DIGESTS + ("week_start",)},
                           **{key: True for key in s.SCOPE_FACTS},
                           expectations_digest=s.digest(a["scope"]["expectations"])),
                active_probe_count=0, probe_constraints_verified=True, probe_triggers_verified=True,
                probe_workflow_excluded=True, monitoring_connection_count=1)


def telemetry():
    return dict(sql_cpu=30, sql_cpu_baseline=25, app_cpu=20, memory_mib=2048,
                disk_free_percent=60, disk_free_mib=8192, tempdb_free_percent=60,
                tempdb_free_mib=8192, version_store_growth_mib=0, log_percent=20,
                blocking_seconds=0, external_activity=False, available=True,
                io_latency_ms=5, prod_latency_ms=20, erp_latency_ms=20,
                business_impact=False, ownership_uncertain=False, unexpected_consumers=False,
                **{key: approval()["scope"][key] for key in s.SCOPE_DIGESTS})


def configure_grant(a, scenario, tier="T0", *, cap=1):
    a["grants"] = [dict(scenario=scenario, tier=tier)]
    a["fixture_limits"] = {tier: {"Project": 2, "CommunicationBatchRow": 2}}
    a["scope"]["expectations"] = [dict(scenario=scenario, tier=tier, status="READY",
                                        expected_digest="5"*64, max_active=cap,
                                        concurrency_ref="CONC-01" if cap > 1 else None)]
    a["progression"]["stage"] = tier
    a["progression"]["prior_evidence"] = {"PILOT": prior_review("6")}
    if tier != "T0":
        a["progression"]["prior_evidence"]["T0"] = prior_review("7")
    if tier not in {"T0", "T1"}:
        a["progression"]["prior_evidence"]["T1"] = prior_review("8")


def populated():
    a = approval()
    a["target"] = dict(server="fixture-host", database="rplanner_dev", classification="POPULATED_DEV")
    p = plan(a)
    a["manifest_digest"] = s.digest(p)
    e = dict(env(), **{s.URL_ENV: "mssql+pyodbc://fixture-host/rplanner_dev"})
    return a, p, e


def probe_case(mode="COMMITTED_STORAGE_ONLY", scenario="F01"):
    a, p, e = populated()
    configure_grant(a, scenario)
    p["scenarios"] = [scenario]
    values = dict(id=RUN_ID, week_start=p["week_start"], kind=s.PROBE_VALUES["kind"],
                  snapshot_fingerprint="7"*64, status=s.PROBE_VALUES["status"],
                  prepared_by=None, prepared_at=STAMP, approved_by=None, approved_at=None,
                  communicated_by=None, communicated_at=None, cancelled_by=None, cancelled_at=None,
                  drafts_provider=None, drafts_created_count=0, drafts_created_by=None,
                  drafts_created_at=None, model_version=s.PROBE_VALUES["model_version"],
                  project_snapshot_json='{"synthetic":true}')
    row = managed_row("CommunicationBatchRow", values)
    p["rows"].append(row)
    p["probe"] = dict(mode=mode, identity=row["identity"], week_start=values["week_start"],
                      snapshot_fingerprint=values["snapshot_fingerprint"],
                      payload_digest=s.digest(values["project_snapshot_json"]), **s.PROBE_VALUES)
    bind_probe(a, p)
    return a, p, e


def bind_probe(a, p):
    a["manifest_digest"] = s.digest(p)
    a["probe_permit"] = dict(mode=p["probe"]["mode"], po_ref="PO-PROBE", it_ref="IT-PROBE",
                             source_head=a["source_head"], source_tree=a["source_tree"],
                             target=copy.deepcopy(a["target"]), run_id=p["run_id"],
                             manifest_digest=a["manifest_digest"], start="2030-01-01T11:59:00Z",
                             end="2030-01-01T12:05:00Z", scenarios=list(p["scenarios"]))


def catalogue_id(n):
    return f"00000000-0000-4000-8000-{n:012d}"


def catalogue_task_values(**overrides):
    return dict(dict(id=catalogue_id(1), project_number="Q869-project", task_code="216",
        label="Q869-task", status="Actif", active=True, billing_rule=None,
        allocation_rule=None, completion_percent=None, erp_created_at=None, branch=None,
        approver_name=None, operational_responsible_contact_id=None, coordinator_contact_id=None,
        cv_enabled=None, time_entry_enabled=None, expenses_enabled=None, erp_task_id=None,
        account_group=None, cost_code=None, inventory_id=None, budget_amount_cad=None,
        budget_actual_cad=None, erp_budget_last_success_at=None, budget_diagnostic=None,
        workforce_eligible=None, resource_class_code=None, average_hourly_cost_cad=None,
        budget_hours=None, workforce_diagnostics=None, preferred_resource_id=None,
        preferred_resource_version=1, created_at=STAMP, updated_at=STAMP), **overrides)


def catalogue_type_values(**overrides):
    return dict(dict(id=catalogue_id(2), code="Q869-type", label="Q869-type",
        category="EQUIPMENT", occupancy_policy="EXCLUSIVE_DAY",
        qualification_policy="ANY_ASSIGNED_WORKFORCE", active=True, metadata_json=None,
        created_at=STAMP, updated_at=STAMP), **overrides)


def catalogue_asset_values(**overrides):
    return dict(dict(id=catalogue_id(3), code="Q869-asset", label="Q869-asset",
        asset_type_id=catalogue_id(2), active=True, metadata_json=None,
        created_at=STAMP, updated_at=STAMP), **overrides)


def catalogue_resource_values(**overrides):
    return dict(dict(id=RESOURCE_ID, external_id=None, name="Q869-resource", email=None,
        residence_city=None, coordinator_contact_id=None, resource_class=None,
        competencies=None, note=None, active=False, erp_status=None, erp_active=False,
        erp_department_description=None, erp_department_code=None, erp_employee_class=None,
        erp_supervisor_external_id=None, erp_phone=None, erp_branch_code=None,
        erp_contact_id=None, sort_order=0, created_at=STAMP, updated_at=STAMP), **overrides)


def catalogue_plan(rows, scenario="C05"):
    a = approval()
    configure_grant(a, scenario)
    p = plan(a)
    p["scenarios"] = [scenario]
    p["rows"].extend(rows)
    a["fixture_limits"]["T0"] = {row["identity"]["model"]: 20 for row in p["rows"]}
    return a, p


def catalogue_replace(p, row, replacement):
    q = copy.deepcopy(p)
    idx = next(i for i, item in enumerate(q["rows"]) if item["identity"] == row["identity"])
    q["rows"][idx] = copy.deepcopy(replacement)
    return q



def impact_class(code, active=True):
    return managed_row("ResourceClassConfig", dict(code=code, label=code, active=active,
        average_hourly_cost_cad=None, version=1, created_at=STAMP, updated_at=STAMP))


def impact_resource(n, cls=None):
    return managed_row("Resource", catalogue_resource_values(id=catalogue_id(n),
        resource_class=None if cls is None else cls["values"]["code"]),
        [] if cls is None else [ref("resource_class", cls, "code", "LOGICAL")])


def impact_rule(n, resource=None, **changes):
    values = dict(id=catalogue_id(n), legacy_id=None,
        resource_id=None if resource is None else resource["values"]["id"],
        availability_type="Jour férié", start_date="2030-01-07", end_date="2030-01-07",
        weekdays=None, start_time=None, end_time=None, note=None, active=True,
        created_at=STAMP, updated_at=STAMP)
    values.update(changes)
    return managed_row("ResourceAvailabilityRule", values,
        [] if resource is None else [ref("resource_id", resource)])


def impact_membership(rule, cls):
    return managed_row("AvailabilityRuleResourceClass",
        dict(availability_rule_id=rule["values"]["id"], resource_class_code=cls["values"]["code"]),
        [ref("availability_rule_id", rule), ref("resource_class_code", cls, "code")])


def impact_state_path(entries, scenario="C08", tier="T0"):
    """Independent explicit inventory for every rule across the path."""
    universe = {r["values"]["id"]: r["identity"] for _, rows in entries for r in rows
                if r["identity"]["model"] == "ResourceAvailabilityRule"}
    result = []
    for ordinal, (stage, rows) in enumerate(entries):
        present = {r["values"]["id"] for r in rows
                   if r["identity"]["model"] == "ResourceAvailabilityRule"}
        groups = [dict(rule=universe[rid], associations=[r["identity"] for r in rows
                    if r["identity"]["model"] == "AvailabilityRuleResourceClass"
                    and r["values"]["availability_rule_id"] == rid]) for rid in sorted(present)]
        result.append(dict(identity=dict(scenario=scenario, tier=tier, stage=stage, ordinal=ordinal),
            rows=copy.deepcopy(rows), rule_presence=[dict(identity=universe[rid], present=rid in present)
                for rid in sorted(universe)], association_groups=groups, resource_multiplicity=[]))
    return copy.deepcopy(result)


def impact_active_regions(block):
    return {(r["start_date"], r["end_date"], s.canonical(r["selector"])) for r in block["regions"]}


def impact_test_requirements(expected_impact, approval_ref):
    """Test-only separate expected fixture inventory, never a production oracle."""
    return dict(contract=s.AVAILABILITY_SCENARIO_REQUIREMENTS_CONTRACT,
        approval_ref=approval_ref, paths=[dict(scenario="C08", tier="T0",
            disposition="BLOCKED", reason="INDEPENDENT_COMPILER_REQUIREMENTS_UNAVAILABLE",
            case_requirements=dict(batch_boundaries=[899, 900, 901, 1802],
                fixture_shapes=["ACTIVE_GLOBAL_EMPTY_GROUP", "ACTIVE_MULTIPLE_CLASS_MEMBERSHIPS",
                                "ACTIVE_OUT_OF_WEEK_HOLIDAY"],
                assertion_requirements=["SQL_ORDERED_GROUPS", "COMPLETE_MEMBERSHIP_COVERAGE"]),
            required_states=[dict(identity=state["identity"], state_digest=state["state_digest"],
                managed_images=sorted([dict(identity=row["identity"], row_digest=row["expected_row_digest"])
                    for row in state["rows"]], key=s.canonical)) for state in expected_impact["states"]],
            required_transitions=expected_impact["transitions"])])


def impact_binding_case(*, global_rule=False):
    resource = None if global_rule else impact_resource(101)
    rule = impact_rule(111, resource, active=False,
                       start_date="2030-02-01", end_date="2030-02-03")
    active = reimage(rule, dict(rule["values"], active=True))
    context = [] if resource is None else [resource]
    a, p = catalogue_plan(context + [active], "C08")
    parents = [p["rows"][0]] + context
    states = impact_state_path([
        ("BASELINE", parents), ("SETUP", parents + [rule]),
        ("SETUP", parents + [active]), ("CLEANUP", parents + [rule]),
        ("CLEANUP", parents),
    ])
    p["availability_impact"] = s.derive_availability_impact(p["week_start"], states)
    a["availability_impact"] = copy.deepcopy(p["availability_impact"])
    p["scenario_requirements"] = copy.deepcopy(impact_test_requirements(p["availability_impact"], a["approval_ref"]))
    a["scenario_requirements"] = copy.deepcopy(p["scenario_requirements"])
    a["scope"]["expectations"][0].update(status="BLOCKED", expected_digest=None)
    a["manifest_digest"] = s.digest(p)
    return a, p


class QualificationSafetyTests(unittest.TestCase):
    def setUp(self):
        self.a = approval()
        self.p = plan(self.a)
        self.a["manifest_digest"] = s.digest(self.p)
        self.key = s.row_key(self.p["rows"][0]["identity"])
        self.absent = {self.key: dict(exists=False, actual_digest=None, alternate_collision=False,
                                     unexpected_references=False, independent=True, transaction_confirmed=False)}
        self.present = {self.key: dict(self.absent[self.key], exists=True,
                                       actual_digest=self.p["rows"][0]["expected_row_digest"],
                                       transaction_confirmed=True)}

    def committed(self):
        j = s._offline_initial_journal(self.p)
        j = s._offline_transition(self.p, j, "SETUP_PENDING", pending=[self.key], observations=self.absent)
        return s._offline_transition(self.p, j, "COMMITTED", confirmed=[self.key], independent=True,
                            observations=self.present)

    def controller(self):
        c = s._OfflineSafetyController(self.a)
        self.assertTrue(c.sample(telemetry(), NOW))
        return c

    def test_01_dedicated_opt_in(self):
        for e in ({}, {s.URL_ENV: env()[s.URL_ENV]}, dict(env(), **{s.OPT_ENV: "yes"})):
            with self.assertRaises(s.SafetyError):
                s.validate_configuration(e, self.a["target"], self.a["routing"])
        s.validate_configuration(env(), self.a["target"], self.a["routing"])

    def test_02_generic_and_conflicting_config(self):
        for name in ("RESOURCEPLANNER_DATABASE_URL", "RESOURCEPLANNER_SQLSERVER_TEST_URL", "DB_URI"):
            with self.assertRaises(s.SafetyError):
                s.validate_configuration(dict(env(), **{name: env()[s.URL_ENV]}))

    def test_03_routing_and_opaque_options(self):
        for value in ("mssql+pyodbc://wrong-host/q869_test",
                      "mssql+pyodbc://fixture-host:1433/q869_test",
                      "mssql+pyodbc://fixture-host/other",
                      "mssql+pyodbc://fixture-host/q869_test?odbc_connect=opaque",
                      "mssql+pyodbc://fixture-host/q869_test?driver=x%3BDatabase%3Dother"):
            with self.assertRaises(s.SafetyError):
                s.validate_configuration(dict(env(), **{s.URL_ENV: value}), self.a["target"], self.a["routing"])

    def test_04_wrong_source_dirty_and_protected(self):
        s.verify_source(self.a, source(self.a))
        for change in (dict(head="c"*40), dict(tree="d"*40), dict(clean=False), dict(protected={})):
            with self.assertRaises(s.SafetyError):
                s.verify_source(self.a, dict(source(self.a), **change))
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaises(s.SafetyError):
                s.observe_source(root)

    def test_05_strict_approval_and_duplicate_json(self):
        for change in (dict(schema_version=True), dict(extra=True), dict(operator=""),
                       dict(protected={}), dict(recovery_approval_ref=None)):
            with self.assertRaises(s.SafetyError):
                s._offline_validate_approval(dict(self.a, **change))
        with tempfile.TemporaryDirectory() as root:
            f = Path(root)/"approval.json"
            f.write_text('{"schema_version":1,"schema_version":2}', encoding="utf-8")
            with self.assertRaises(s.SafetyError):
                s.read_json(f)

    def test_06_expired_workload_and_recovery(self):
        a = s._offline_validate_approval(self.a)
        s._offline_authorize_window(a, NOW)
        after = NOW + timedelta(minutes=36)
        with self.assertRaises(s.SafetyError):
            s._offline_authorize_window(a, after)
        s._offline_authorize_window(a, after, recovery=True)
        with self.assertRaises(s.SafetyError):
            s._offline_authorize_window(a, NOW+timedelta(minutes=46), recovery=True)
        a["manifest_digest"] = None
        with self.assertRaises(s.SafetyError):
            s._offline_authorize_window(a, after, recovery=True)

    def test_07_prohibited_target(self):
        for name in ("rplanner", "RPLANNER_DEV", "master", "tempdb"):
            with self.assertRaises(s.SafetyError):
                s.validate_target(dict(self.a["target"], database=name))
        with self.assertRaises(s.SafetyError):
            s.validate_target(dict(self.a["target"], classification="POPULATED_DEV"))

    def test_08_actual_identity_and_prerequisites(self):
        s._offline_validate_preflight(self.a, preflight(self.a))
        for change in (dict(target=dict(self.a["target"], server="other")), dict(snapshot="OFF"),
                       dict(rcsi=True), dict(compatibility=150), dict(driver="other"),
                       dict(alembic_revision="other"), dict(pyodbc="5.2.0")):
            with self.assertRaises(s.SafetyError):
                s._offline_validate_preflight(self.a, dict(preflight(self.a), **change))
        p = preflight(self.a)
        del p["constraints_verified"]
        with self.assertRaises(s.SafetyError):
            s._offline_validate_preflight(self.a, p)

    def test_09_monitoring_and_reservation(self):
        for key in ("reserved", "monitoring_available", "recovery_authorized"):
            a = copy.deepcopy(self.a)
            a["monitoring"][key] = False
            with self.assertRaises(s.SafetyError):
                s._offline_validate_approval(a)
        for key in ("monitoring_verified", "reservation_verified", "no_consumers", "permissions_verified"):
            with self.assertRaises(s.SafetyError):
                s._offline_validate_preflight(self.a, dict(preflight(self.a), **{key: False}))
        # An empty entire database is no longer a prerequisite; the reserved
        # weekly scope must independently be clear.
        o = preflight(self.a)
        o["scope"]["week_clear"] = False
        with self.assertRaises(s.SafetyError):
            s._offline_validate_preflight(self.a, o)

    def test_10_manifest_binding(self):
        self.assertEqual(s._offline_validate_plan(self.a, self.p), {self.key})
        p = copy.deepcopy(self.p)
        p["rows"][0]["expected_row_digest"] = "d"*64
        # Contradictory row images fail even in an unbound rehearsal.
        for bound in (True, False):
            with self.assertRaisesRegex(s.SafetyError, "ROW_DIGEST_MISMATCH"):
                s._offline_validate_plan(self.a, p, bound=bound)
        p["rows"][0] = managed_row("Project", dict(project_values(), name="Q869-changed"))
        with self.assertRaisesRegex(s.SafetyError, "PLAN_DIGEST_MISMATCH"):
            s._offline_validate_plan(self.a, p)
        s._offline_validate_plan(self.a, p, bound=False)

    def test_11_model_key_and_fixture_limits(self):
        for identity in (dict(model="Anything", key=dict(id=ROW_ID)),
                         dict(model="Project", key=dict(number="Q869-project")),
                         dict(model="Project", key=dict(id="not-a-uuid"))):
            with self.assertRaises(s.SafetyError):
                s.row_key(identity)
        a = copy.deepcopy(self.a)
        a["fixture_limits"]["T0"] = {"Resource": 1}
        with self.assertRaisesRegex(s.SafetyError, "FIXTURE_LIMIT"):
            s._offline_validate_plan(a, self.p, bound=False)

    def test_12_relationships_and_alternate_keys(self):
        p = copy.deepcopy(self.p)
        p["rows"][0] = managed_row("Project", dict(project_values(), project_manager_contact_id=CONTACT_ID),
                                  [ref("project_manager_contact_id", managed_row("BusinessContact", contact_values()))])
        with self.assertRaisesRegex(s.SafetyError, "UNOWNED_REFERENCE"):
            s._offline_validate_plan(self.a, p, bound=False)
        p = copy.deepcopy(self.p)
        p["rows"][0]["alternate_keys"] = []
        with self.assertRaisesRegex(s.SafetyError, "ALTERNATE_VIEW_MISMATCH"):
            s._offline_validate_plan(self.a, p, bound=False)

    def test_13_collision_before_setup(self):
        j = s._offline_initial_journal(self.p)
        with self.assertRaises(s.SafetyError):
            s._offline_transition(self.p, j, "SETUP_PENDING", pending=[self.key], observations=self.present)
        o = copy.deepcopy(self.absent)
        o[self.key]["alternate_collision"] = True
        with self.assertRaises(s.SafetyError):
            s._offline_reconcile(self.p, j, o)

    def test_14_unconfirmed_ownership(self):
        j = s._offline_initial_journal(self.p)
        j = s._offline_transition(self.p, j, "SETUP_PENDING", pending=[self.key], observations=self.absent)
        for change in (dict(transaction_confirmed=False), dict(independent=False), dict(actual_digest="f"*64)):
            o = {self.key: dict(self.present[self.key], **change)}
            with self.assertRaises(s.SafetyError):
                s._offline_transition(self.p, j, "COMMITTED", confirmed=[self.key], independent=True, observations=o)
        with self.assertRaises(s.SafetyError):
            s._offline_reconcile(self.p, j, self.present)

    def test_15_unexpected_reference_or_changed_row(self):
        j = self.committed()
        for change in (dict(unexpected_references=True), dict(actual_digest="f"*64), dict(independent=False)):
            with self.assertRaises(s.SafetyError):
                s._offline_reconcile(self.p, j, {self.key: dict(self.present[self.key], **change)})
        self.assertEqual(s._offline_reconcile(self.p, j, self.present), {self.key})

    def test_16_journal_transitions_and_non_owned_intent(self):
        j = s._offline_initial_journal(self.p)
        with self.assertRaises(s.SafetyError):
            s._offline_transition(self.p, j, "RUNNING")
        with self.assertRaises(s.SafetyError):
            s._offline_transition(self.p, j, "SETUP_PENDING", pending=["f"*64], observations=self.absent)
        j = self.committed()
        j = s._offline_transition(self.p, j, "RUNNING", confirmed=[self.key])
        j = s._offline_transition(self.p, j, "CLEANUP_PENDING", confirmed=[self.key], pending=[self.key],
                         independent=True, observations=self.present)
        j = s._offline_transition(self.p, j, "VERIFIED_CLEAN", independent=True, observations=self.absent)
        self.assertEqual(j["state"], "VERIFIED_CLEAN")
        s._offline_validate_journal(self.p, j)

    def test_17_atomic_journal_and_stale_revision(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"journal.json"
            j = s._offline_store_journal(path, self.p)
            self.assertEqual(s.read_json(path), j)
            nxt = s._offline_store_journal(path, self.p, previous=j, state="SETUP_PENDING",
                                  pending=[self.key], observations=self.absent)
            self.assertEqual(s.read_json(path), nxt)
            with self.assertRaises(s.SafetyError):
                s._offline_store_journal(path, self.p, previous=j, state="SETUP_PENDING",
                                pending=[self.key], observations=self.absent)
            self.assertEqual(s.read_json(path), nxt)

    def test_18_interrupted_setup_is_terminal_uncertain(self):
        j = s._offline_transition(self.p, s._offline_initial_journal(self.p), "SETUP_PENDING", pending=[self.key],
                         observations=self.absent)
        j = s._offline_transition(self.p, j, "RECOVERY_REQUIRED", pending=[self.key])
        self.assertTrue(j["uncertain"])
        with self.assertRaises(s.SafetyError):
            s._offline_reconcile(self.p, j, self.present)
        with self.assertRaises(s.SafetyError):
            s._offline_transition(self.p, j, "CLEANUP_PENDING", independent=True, observations=self.present)

    def test_19_partial_cleanup_and_uncertain_release(self):
        j = s._offline_transition(self.p, self.committed(), "CLEANUP_PENDING", confirmed=[self.key],
                         pending=[self.key], independent=True, observations=self.present)
        with self.assertRaises(s.SafetyError):
            s._offline_transition(self.p, j, "VERIFIED_CLEAN", independent=True, observations=self.present)
        j = s._offline_transition(self.p, j, "RECOVERY_REQUIRED", confirmed=[self.key], pending=[self.key])
        with self.assertRaises(s.SafetyError):
            s._offline_reconcile(self.p, j, self.absent)

    def test_20_mutation_authorization_and_recovery_window(self):
        args = (self.a, self.p, source(self.a), preflight(self.a), env())
        s._offline_authorize_mutation(*args, NOW)
        after = NOW+timedelta(minutes=36)
        with self.assertRaises(s.SafetyError):
            s._offline_authorize_mutation(*args, after)
        s._offline_authorize_mutation(*args, after, recovery=True)
        a = dict(self.a, mode="RECOVERY_ONLY")
        with self.assertRaises(s.SafetyError):
            s._offline_authorize_mutation(a, self.p, source(a), preflight(a), env(), NOW)

    def test_21_concurrency_and_explicit_grants(self):
        c = self.controller()
        with self.assertRaises(s.SafetyError):
            c.admit("B01", "T0", NOW)
        with self.assertRaises(s.SafetyError):
            c.admit("A06", "T1", NOW)
        ticket = c.admit("A06", "T0", NOW)
        with self.assertRaisesRegex(s.SafetyError, "CONCURRENCY_LIMIT"):
            c.admit("A06", "T0", NOW)
        c.finish(ticket, physical_release_confirmed=True)
        # R1 supersedes three concurrent rollback-pilot readers; exercise the
        # unchanged maximum-three assertion on an expressly approved G10 pair.
        a = copy.deepcopy(self.a)
        configure_grant(a, "G10", "T1", cap=3)
        c = s._OfflineSafetyController(a)
        self.assertTrue(c.sample(telemetry(), NOW))
        tickets = [c.admit("G10", "T1", NOW) for _ in range(3)]
        with self.assertRaisesRegex(s.SafetyError, "CONCURRENCY_LIMIT"):
            c.admit("G10", "T1", NOW)
        for ticket in tickets:
            c.finish(ticket, physical_release_confirmed=True)
        a = copy.deepcopy(self.a)
        a["grants"] = [dict(scenario="E10", tier="T0")]
        with self.assertRaisesRegex(s.SafetyError, "DEADLOCK_NOT_APPROVED"):
            s._offline_validate_approval(a)

    def test_22_monitoring_loss_and_environmental_abort(self):
        c = self.controller()
        self.assertFalse(c.check_deadlines(NOW+timedelta(seconds=6)))
        self.assertEqual(c.reason, "MONITORING_LOST")
        c = self.controller()
        self.assertFalse(c.sample(dict(telemetry(), memory_mib=1), NOW+timedelta(seconds=5)))
        self.assertEqual(c.reason, "ENVIRONMENT_ABORT")
        with self.assertRaises(s.SafetyError):
            c.admit("A06", "T0", NOW+timedelta(seconds=5))

    def test_23_timeout_and_cancellation_bookkeeping(self):
        c = self.controller()
        ticket = c.admit("A06", "T0", NOW)
        c.finish(ticket, physical_release_confirmed=False, timeout=True)
        self.assertTrue(c.cancel_requested.is_set())
        self.assertTrue(c.uncertain)
        self.assertEqual(c.reason, "TIMEOUT")
        with self.assertRaises(s.SafetyError):
            c.admit("A06", "T0", NOW)

    def test_24_performance_and_abort_classification(self):
        rule = dict(metric="median", samples=3, target=8, maximum=12)
        self.assertEqual(s.performance_result(rule, [1, 7, 12]), "PASS")
        self.assertEqual(s.performance_result(rule, [1, 7, 13]), "FAIL")
        self.assertEqual(s.performance_result(rule, [1]), "NOT RUN")
        self.assertEqual(s.performance_result(rule, [1, 2, 3], environmental_abort=True), "ABORTED")
        record = s.performance_evidence(rule, [1, 7, 12])
        self.assertEqual((record["sample_count"], record["observed_metric_seconds"], record["observed_maximum_seconds"]), (3, 7, 12))

    def test_25_evidence_allowlist_and_redaction(self):
        record = s._offline_run_record(self.a, self.p)
        text = json.dumps(record)
        for private in ("fixture-host", "q869_test", "operator-01", "IT-01"):
            self.assertNotIn(private, text)
        self.assertEqual(record["status"], "NOT RUN")
        for metrics in ({"raw_sql": "untrusted"}, {"elapsed_seconds": "untrusted"},
                        {"sample_count": True}):
            with self.assertRaises(s.SafetyError):
                s.evidence_record("A06", "T0", "PASS", metrics)
        self.assertEqual(s.sql_metric_record("CAN", RUN_ID, 900, 0.1)["total_binds"], 900)

    def test_26_cli_disabled_import_and_offline_plan(self):
        with patch.dict(os.environ, env(), clear=True), patch.object(s, "observe_source", side_effect=AssertionError("no source access")):
            for command in ("preflight", "run", "cleanup", "recover", "verify-clean"):
                with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(cli.main([command]), 3)
                self.assertEqual(out.getvalue(), "")
                self.assertIn("LIVE_COMMAND_UNAVAILABLE", err.getvalue())
        with tempfile.TemporaryDirectory() as root:
            ap, mp = Path(root)/"approval.json", Path(root)/"manifest.json"
            ap.write_text(json.dumps(self.a), encoding="utf-8")
            mp.write_text(json.dumps(self.p), encoding="utf-8")
            with patch.dict(os.environ, env(), clear=True), patch.object(s, "observe_source", return_value=source(self.a)), patch.object(cli, "datetime") as clock:
                clock.now.return_value = NOW
                with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(cli.main(["plan", "--approval-file", str(ap), "--manifest", str(mp)]), 2)
                self.assertEqual(out.getvalue(), "")
                self.assertEqual(err.getvalue(), "Q869 OFFLINE_PLAN_REJECTED\n")
                self.assertEqual(s._offline_run_record(self.a, self.p)["status"], "NOT RUN")
        child = subprocess.run([sys.executable, "-c",
                                "import sys; from tools import qualify_869_sqlserver; "
                                "assert 'sqlalchemy' not in sys.modules and 'pyodbc' not in sys.modules and 'app.server' not in sys.modules"],
                               capture_output=True, text=True, check=False,
                               cwd=Path(__file__).resolve().parents[1])
        self.assertEqual(child.returncode, 0, child.stderr)
        self.assertEqual(child.stdout, "")
        self.assertEqual(child.stderr, "")

    def test_r1_01_populated_dev_complete_authorization(self):
        a, p, e = populated()
        s._offline_authorize_mutation(a, p, source(a), preflight(a), e, NOW)
        self.assertEqual(s._offline_run_record(a, p)["status"], "NOT RUN")
        for version in (1, 2):
            with self.assertRaises(s.SafetyError):
                s._offline_validate_approval(dict(a, schema_version=version))
            with self.assertRaises(s.SafetyError):
                s._offline_validate_plan(a, dict(p, schema_version=version), bound=False)
            with self.assertRaises(s.SafetyError):
                s._offline_validate_preflight(a, dict(preflight(a), schema_version=version))

    def test_r1_02_environment_and_backup_fail_closed(self):
        a, p, e = populated()
        for key in s.ENV_FACTS:
            for omit in (True, False):
                o = preflight(a)
                if omit:
                    del o["environment"][key]
                else:
                    o["environment"][key] = False
                with self.subTest(key=key, omit=omit), self.assertRaises(s.SafetyError):
                    s._offline_authorize_mutation(a, p, source(a), o, e, NOW)
        for key in a["environment"]:
            b = copy.deepcopy(a)
            del b["environment"][key]
            with self.subTest(key=key), self.assertRaises(s.SafetyError):
                s._offline_validate_approval(b)
        for change in (dict(backup_at="2029-12-31T00:00:00Z"),
                       dict(reservation_until="2030-01-01T12:40:00Z"),
                       dict(restore_capability_ref=""), dict(restore_evidence_kind="VERIFYONLY")):
            b = dict(a, environment=dict(a["environment"], **change))
            with self.assertRaises(s.SafetyError):
                s._offline_validate_approval(b)

    def test_r1_03_exact_dev_target_and_routing(self):
        a, p, e = populated()
        for db in ("rplanner", "rplanner_prod", "ERP", "acumatica_erp", "master", "model", "msdb", "tempdb", "other", "RPLANNER_DEV"):
            with self.subTest(db=db), self.assertRaises(s.SafetyError):
                s.validate_target(dict(a["target"], database=db))
        for value in ("mssql+pyodbc://other/rplanner_dev",
                      "mssql+pyodbc://fixture-host/rplanner",
                      "mssql+pyodbc://fixture-host/rplanner_dev?odbc_connect=opaque"):
            with self.assertRaises(s.SafetyError):
                s._offline_authorize_mutation(a, p, source(a), preflight(a), dict(e, **{s.URL_ENV: value}), NOW)
        with self.assertRaises(s.SafetyError):
            s._offline_authorize_mutation(a, p, source(a), dict(preflight(a), target=dict(a["target"], server="other")), e, NOW)
        b = dict(a, prerequisites=dict(a["prerequisites"], version="14.0.9999.1"))
        with self.assertRaises(s.SafetyError):
            s._offline_validate_approval(b)

    def test_r1_04_scope_background_and_blocked_expectations(self):
        a, p, e = populated()
        for key in s.SCOPE_FACTS:
            o = preflight(a)
            o["scope"][key] = False
            with self.subTest(key=key), self.assertRaises(s.SafetyError):
                s._offline_authorize_mutation(a, p, source(a), o, e, NOW)
        for key in s.SCOPE_DIGESTS + ("expectations_digest",):
            o = preflight(a)
            o["scope"][key] = "f"*64
            with self.subTest(key=key), self.assertRaisesRegex(s.SafetyError, "BACKGROUND_DRIFT"):
                s._offline_authorize_mutation(a, p, source(a), o, e, NOW)
        a["scope"]["expectations"][0].update(status="BLOCKED", expected_digest=None)
        s._offline_validate_approval(a)
        with self.assertRaisesRegex(s.SafetyError, "SCENARIO_BLOCKED"):
            s._offline_authorize_mutation(a, p, source(a), preflight(a), e, NOW)
        c = s._OfflineSafetyController(a)
        self.assertTrue(c.sample(telemetry(), NOW))
        with self.assertRaisesRegex(s.SafetyError, "SCENARIO_BLOCKED"):
            c.admit("A06", "T0", NOW)
        self.assertEqual(s.evidence_record("A06", "T0", "BLOCKED", {})["status"], "BLOCKED")

    def test_r1_05_approval_scope_and_stage_binding(self):
        a, p, e = populated()
        for change in (dict(week_start="2030-01-08"), dict(expectations=[])):
            b = dict(a, scope=dict(a["scope"], **change))
            with self.assertRaises(s.SafetyError):
                s._offline_validate_approval(b)
        for change in (dict(stage="T1"), dict(prior_evidence={}), dict(prior_evidence={"PILOT": dict(prior_review("6"), status="FAIL")}),
                       dict(monitoring_ref=""), dict(monitoring_connections=2)):
            b = dict(a, progression=dict(a["progression"], **change))
            with self.assertRaises(s.SafetyError):
                s._offline_validate_approval(b)
        b = copy.deepcopy(a)
        configure_grant(b, "E09", cap=2)
        with self.assertRaises(s.SafetyError):
            s._offline_validate_approval(b)
        b["progression"]["contention_ref"] = dict(po_ref="PO-E09", it_ref="IT-E09", max_connections=2,
                                                    lock_seconds=1, mutation_seconds=5)
        s._offline_validate_approval(b)
        c = s._OfflineSafetyController(b)
        self.assertTrue(c.sample(telemetry(), NOW))
        ticket = c.admit("E09", "T0", NOW, kind="mutation")
        self.assertFalse(c.check_operation_deadline(ticket, "lock", NOW, NOW+timedelta(seconds=1)))
        self.assertEqual(c.reason, "TIMEOUT")
        configure_grant(b, "A06", "T3")
        b["progression"]["contention_ref"] = None
        with self.assertRaises(s.SafetyError):
            s._offline_validate_approval(b)
        b["capacity_tiers"] = {"T3": dict(po_ref="PO-T3", it_ref="IT-T3")}
        s._offline_validate_approval(b)
        with self.assertRaises(s.SafetyError):
            s._offline_validate_preflight(a, dict(preflight(a), monitoring_connection_count=2))

    def test_r1_06_rollback_and_committed_probe_separate(self):
        for mode in ("ROLLBACK_ONLY", "COMMITTED_STORAGE_ONLY"):
            a, p, e = probe_case(mode)
            s._offline_authorize_mutation(a, p, source(a), preflight(a), e, NOW)
            self.assertEqual(s._offline_run_record(a, p)["status"], "NOT RUN")
        record = s.evidence_record("F01", "T0", "NOT RUN", {"rollback_check_passed": True}, probe_mode="ROLLBACK_ONLY")
        self.assertFalse(record["committed_acceptance"])
        with self.assertRaisesRegex(s.SafetyError, "COMMITTED_PROBE_REQUIRED"):
            s.evidence_record("F01", "T0", "PASS", {}, probe_mode="ROLLBACK_ONLY")
        with self.assertRaises(s.SafetyError):
            s.evidence_record("F01", "T0", "PASS", {})
        a, p, e = probe_case("ROLLBACK_ONLY", "F05")
        with self.assertRaisesRegex(s.SafetyError, "COMMITTED_PROBE_REQUIRED"):
            s._offline_validate_approval(a)

    def test_r1_07_missing_mismatched_and_expired_probe_permit(self):
        a, p, e = probe_case()
        for change in (None, dict(a["probe_permit"], po_ref=""),
                       dict(a["probe_permit"], it_ref=""),
                       dict(a["probe_permit"], manifest_digest="f"*64),
                       dict(a["probe_permit"], source_tree="f"*40),
                       dict(a["probe_permit"], target=dict(a["target"], server="other")),
                       dict(a["probe_permit"], scenarios=["F05"])):
            with self.assertRaises(s.SafetyError):
                s._offline_validate_approval(dict(a, probe_permit=change))
        b = copy.deepcopy(a)
        b["probe_permit"]["run_id"] = ROW_ID
        with self.assertRaises(s.SafetyError):
            s._offline_authorize_mutation(b, p, source(b), preflight(b), e, NOW)
        after = NOW+timedelta(minutes=6)
        with self.assertRaisesRegex(s.SafetyError, "PROBE_WINDOW_CLOSED"):
            s._offline_authorize_mutation(a, p, source(a), preflight(a), e, after)
        s._offline_authorize_mutation(a, p, source(a), preflight(a), e, after, recovery=True)
        with tempfile.TemporaryDirectory() as root:
            ap, mp = Path(root)/"approval.json", Path(root)/"manifest.json"
            ap.write_text(json.dumps(a), encoding="utf-8")
            mp.write_text(json.dumps(p), encoding="utf-8")
            with patch.dict(os.environ, e, clear=True), patch.object(s, "observe_source", return_value=source(a)), patch.object(cli, "datetime") as clock:
                clock.now.return_value = after
                with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(cli.main(["plan", "--approval-file", str(ap), "--manifest", str(mp)]), 2)
                self.assertEqual(out.getvalue(), "")
                self.assertEqual(err.getvalue(), "Q869 OFFLINE_PLAN_REJECTED\n")

    def test_r1_08_probe_cardinality_and_nonoperational_shape(self):
        a, p, e = probe_case()
        for change in (dict(status="PREPARED"), dict(kind="project"),
                       dict(model_version="project_v2"), dict(column="other"),
                       dict(no_children=False), dict(no_workflow=False),
                       dict(identity=p["rows"][0]["identity"])):
            b, q = copy.deepcopy(a), copy.deepcopy(p)
            q["probe"].update(change)
            bind_probe(b, q)
            with self.assertRaises(s.SafetyError):
                s._offline_authorize_mutation(b, q, source(b), preflight(b), e, NOW)
        b, q = copy.deepcopy(a), copy.deepcopy(p)
        second = reimage(q["rows"][-1], dict(q["rows"][-1]["values"], id=CONTACT_ID))
        q["rows"].append(second)
        bind_probe(b, q)
        with self.assertRaises(s.SafetyError):
            s._offline_validate_plan(b, q)
        for change in (dict(active_probe_count=1), dict(active_probe_count=2),
                       dict(probe_constraints_verified=False), dict(probe_triggers_verified=False),
                       dict(probe_workflow_excluded=False)):
            with self.assertRaises(s.SafetyError):
                s._offline_authorize_mutation(a, p, source(a), dict(preflight(a), **change), e, NOW)
        c = s._OfflineSafetyController(a)
        self.assertTrue(c.sample(telemetry(), NOW))
        ticket = c.admit("F01", "T0", NOW)
        with self.assertRaisesRegex(s.SafetyError, "CONCURRENCY_LIMIT"):
            c.admit("F01", "T0", NOW)
        c.finish(ticket, physical_release_confirmed=True)

    def test_r1_09_shared_metrics_and_immediate_stops(self):
        a, _, _ = populated()
        for key in s.SHARED_LIMITS:
            b = copy.deepcopy(a)
            del b["shared_limits"][key]
            with self.assertRaises(s.SafetyError):
                s._offline_validate_approval(b)
            c = s._OfflineSafetyController(a)
            sample = telemetry()
            del sample[key]
            self.assertFalse(c.sample(sample, NOW))
            self.assertEqual(c.reason, "MONITORING_LOST")
            c = s._OfflineSafetyController(a)
            self.assertFalse(c.sample(dict(telemetry(), **{key: a["shared_limits"][key]}), NOW))
            self.assertEqual(c.reason, "ENVIRONMENT_ABORT")
        for key in ("business_impact", "ownership_uncertain", "unexpected_consumers"):
            c = s._OfflineSafetyController(a)
            self.assertFalse(c.sample(dict(telemetry(), **{key: True}), NOW))
            self.assertTrue(c.cancel_requested.is_set())
            with self.assertRaises(s.SafetyError):
                c.admit("A06", "T0", NOW)
        for key in s.SCOPE_DIGESTS:
            c = s._OfflineSafetyController(a)
            self.assertFalse(c.sample(dict(telemetry(), **{key: "f"*64}), NOW))

    def test_r1_10_operation_deadlines_and_progressive_concurrency(self):
        for op, seconds in (("lock", 2), ("barrier", 5), ("statement", 15)):
            c = self.controller()
            ticket = c.admit("A06", "T0", NOW)
            # Refresh telemetry on schedule for the longer deadline.
            for elapsed in range(5, seconds+1, 5):
                self.assertTrue(c.sample(telemetry(), NOW+timedelta(seconds=elapsed)))
            self.assertFalse(c.check_operation_deadline(ticket, op, NOW, NOW+timedelta(seconds=seconds)))
            self.assertEqual(c.reason, "TIMEOUT")
        a = copy.deepcopy(self.a)
        a["scope"]["expectations"][0].update(max_active=2, concurrency_ref="CONC-01")
        with self.assertRaises(s.SafetyError):
            s._offline_validate_approval(a)

    def test_r1_11_recovery_only_restart_gate(self):
        a = dict(self.a, mode="RECOVERY_ONLY")
        after = NOW+timedelta(minutes=36)
        s._offline_authorize_mutation(a, self.p, source(a), preflight(a), env(), after, recovery=True)
        with self.assertRaises(s.SafetyError):
            s._offline_authorize_mutation(a, self.p, source(a), preflight(a), env(), NOW)
        j = self.committed()
        j = s._offline_transition(self.p, j, "CLEANUP_PENDING", confirmed=[self.key], pending=[self.key],
                         independent=True, observations=self.present)
        clean = s._offline_transition(self.p, j, "VERIFIED_CLEAN", independent=True, observations=self.absent)
        o = dict(approval_digest=s.digest(a), plan_digest=s.digest(self.p), target=a["target"],
                 run_id=self.p["run_id"], source=source(a), independent_absence=True,
                 preserved_digest=a["scope"]["preservation_digest"], no_active_transactions=True,
                 no_active_probe=True, reservation_held=True, operator_checks_passed=True,
                 restart_ref="RESTART-01")
        s._offline_validate_restart(a, self.p, clean, o, after)
        with self.assertRaises(s.SafetyError):
            s._offline_validate_restart(a, self.p, j, o, after)
        for key in ("independent_absence", "no_active_transactions", "no_active_probe",
                    "reservation_held", "operator_checks_passed"):
            with self.assertRaises(s.SafetyError):
                s._offline_validate_restart(a, self.p, clean, dict(o, **{key: False}), after)
        with self.assertRaises(s.SafetyError):
            s._offline_validate_restart(a, self.p, clean, dict(o, preserved_digest="f"*64), after)
        with self.assertRaises(s.SafetyError):
            s._offline_validate_restart(a, self.p, clean, dict(o, source=dict(source(a), clean=False)), after)
        with self.assertRaises(s.SafetyError):
            s._offline_validate_restart(a, self.p, clean, o, NOW+timedelta(minutes=46))

    def test_r1_12_populated_evidence_redaction_and_live_cli(self):
        a, p, e = populated()
        payload = json.dumps(s._offline_run_record(a, p))
        for private in ("rplanner_dev", "fixture-host", "BACKUP-01", "PROC-01", "IT-RECOVERY"):
            self.assertNotIn(private, payload)
        with patch.dict(os.environ, e, clear=True), patch.object(s, "observe_source", side_effect=AssertionError):
            for command in ("preflight", "run", "cleanup", "recover", "verify-clean"):
                with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(cli.main([command]), 3)
                self.assertEqual(out.getvalue(), "")
                self.assertEqual(err.getvalue(), "Q869 LIVE_COMMAND_UNAVAILABLE\n")

    def test_r1a_01_managed_row_exact_fields_and_digest(self):
        row = self.p["rows"][0]
        self.assertEqual(row["expected_row_digest"], s.digest(dict(schema_version=3, model="Project", values=project_values())))
        for change in (dict(co_managers_version=True), dict(number="x"*65),
                       dict(created_at="2030-02-30T00:00:00Z"), dict(id="bad-id"),
                       dict(name=None), dict(extra="not allowed")):
            with self.assertRaises(s.SafetyError):
                s.normalize_managed_values("Project", dict(project_values(), **change))
        values = project_values()
        del values["project_manager_contact_id"]
        with self.assertRaisesRegex(s.SafetyError, "INVALID_FIELDS"):
            s.normalize_managed_values("Project", values)
        for value in ("1", "01.00", "1.001", "-0.00", "10000000000.00", 1.0, True):
            with self.assertRaises(s.SafetyError):
                s.normalize_field("decimal:12,2", value)
        self.assertEqual(s.normalize_field("decimal:12,2", "8.00"), "8.00")

    def test_r1a_02_f01_nullable_and_owned_graph_edges(self):
        project = self.p["rows"][0]
        competency = managed_row("Competency", competency_values())
        requirement = managed_row("ResourceRequirement", requirement_values(), [ref("project_id", project)])
        rows, ordered, _ = s.reconcile_managed_graph([requirement, project])
        self.assertEqual(len(rows), 2)
        self.assertLess(ordered.index(s.row_key(project["identity"])), ordered.index(s.row_key(requirement["identity"])))
        requirement = reimage(requirement, dict(requirement["values"], required_competency_id=COMPETENCY_ID),
                              [ref("project_id", project), ref("required_competency_id", competency)])
        rows, ordered, _ = s.reconcile_managed_graph([requirement, project, competency])
        self.assertLess(ordered.index(s.row_key(competency["identity"])), ordered.index(s.row_key(requirement["identity"])))
        with self.assertRaisesRegex(s.SafetyError, "UNOWNED_REFERENCE"):
            s.reconcile_managed_graph([requirement, project])
        for refs in ([ref("project_id", project)],
                     [ref("project_id", project), ref("required_competency_id", competency, "name")],
                     [ref("project_id", project), ref("required_competency_id", project)]):
            with self.assertRaisesRegex(s.SafetyError, "REFERENCE_VIEW_MISMATCH"):
                s.reconcile_managed_graph([reimage(requirement, references=refs), project, competency])
        contradictory = reimage(requirement, dict(requirement["values"], required_competency_id=None))
        with self.assertRaisesRegex(s.SafetyError, "REFERENCE_VIEW_MISMATCH"):
            s.reconcile_managed_graph([contradictory, project, competency])

    def test_r1a_03_f02_filtered_app_user_views(self):
        contact = managed_row("BusinessContact", contact_values())
        for issuer in (None, "Q869-issuer"):
            for employee in (None, "Q869-employee"):
                for contact_id in (None, CONTACT_ID):
                    values = user_values(issuer=issuer, subject="Q869-subject" if issuer else None,
                                         employee_external_id=employee, business_contact_id=contact_id)
                    row = managed_row("AppUser", values, [ref("business_contact_id", contact)] if contact_id else [])
                    expected = []
                    if issuer:
                        expected.append(dict(issuer=issuer, subject="Q869-subject"))
                    if employee:
                        expected.append(dict(employee_external_id=employee))
                    if contact_id:
                        expected.append(dict(business_contact_id=contact_id))
                    self.assertEqual({s.canonical(x) for x in row["alternate_keys"]},
                                     {s.canonical(x) for x in expected})
                    a, p = copy.deepcopy(self.a), copy.deepcopy(self.p)
                    a["fixture_limits"]["T0"].update(AppUser=2, BusinessContact=1)
                    p["rows"].extend([contact, row])
                    s._offline_validate_plan(a, p, bound=False)
                    for key in expected:
                        bad = copy.deepcopy(p)
                        bad["rows"][-1]["alternate_keys"].remove(key)
                        with self.assertRaisesRegex(s.SafetyError, "ALTERNATE_VIEW_MISMATCH"):
                            s._offline_validate_plan(a, bad, bound=False)
        for values in (user_values(issuer="Q869-issuer"), user_values(roles_json='["Admin"]'),
                       user_values(employee_external_id="real-id"), user_values(email="person" + chr(64) + "example.invalid")):
            with self.assertRaises(s.SafetyError):
                s.validate_model_profile("AppUser", values, None)
        with self.assertRaisesRegex(s.SafetyError, "UNSUPPORTED_RELATION"):
            s.normalize_managed_values("AppUser", user_values(erp_user_id="Q869-erp"))

    def test_r1a_04_f02_duplicate_and_inactive_keys(self):
        contact = managed_row("BusinessContact", contact_values())
        row = managed_row("AppUser", user_values(business_contact_id=CONTACT_ID), [ref("business_contact_id", contact)])
        second = managed_row("AppUser", user_values(id=RESOURCE_ID, business_contact_id=CONTACT_ID), [ref("business_contact_id", contact)])
        with self.assertRaisesRegex(s.SafetyError, "ALTERNATE_COLLISION"):
            s.reconcile_managed_graph([contact, row, second])
        for fake in (dict(issuer=None, subject=None), dict(employee_external_id="Q869-inactive")):
            q = copy.deepcopy(row)
            q["alternate_keys"].append(fake)
            with self.assertRaisesRegex(s.SafetyError, "ALTERNATE_VIEW_MISMATCH"):
                s.reconcile_managed_graph([contact, q])

    def test_r1a_05_probe_row_and_payload_binding(self):
        a, p, _ = probe_case()
        q = copy.deepcopy(p)
        q["rows"][-1] = reimage(q["rows"][-1], dict(q["rows"][-1]["values"], project_snapshot_json='{"changed":true}'))
        with self.assertRaisesRegex(s.SafetyError, "PROBE_ROW_MISMATCH"):
            s._offline_validate_plan(a, q, bound=False)
        q["probe"]["payload_digest"] = s.digest(q["rows"][-1]["values"]["project_snapshot_json"])
        with self.assertRaisesRegex(s.SafetyError, "PROBE_PLAN_BINDING"):
            s._offline_validate_plan(a, q, bound=False)
        for change in (dict(kind="project"), dict(status="PREPARED"), dict(drafts_created_count=1),
                       dict(week_start="2030-01-14"), dict(snapshot_fingerprint="8"*64)):
            q = copy.deepcopy(p)
            q["rows"][-1] = reimage(q["rows"][-1], dict(q["rows"][-1]["values"], **change))
            with self.assertRaises(s.SafetyError):
                s._offline_validate_plan(a, q, bound=False)

    def test_r1a_06_legacy_and_malformed_journal_entry_points(self):
        j = s._offline_initial_journal(self.p)
        for p in (dict(self.p, schema_version=2), dict(self.p, rows=[]),
                  dict(self.p, rows=[dict(self.p["rows"][0], expected_row_digest="f"*64)])):
            matching = dict(j, plan_digest=s.digest(p))
            with self.assertRaises(s.SafetyError):
                s._offline_initial_journal(p)
            with self.assertRaises(s.SafetyError):
                s._offline_validate_journal(p, matching)
            with self.assertRaises(s.SafetyError):
                s._offline_transition(p, matching, "SETUP_PENDING", pending=[self.key], observations=self.absent)
            with self.assertRaises(s.SafetyError):
                s._offline_reconcile(p, matching, self.absent)
            with tempfile.TemporaryDirectory() as root, self.assertRaises(s.SafetyError):
                s._offline_store_journal(Path(root)/"journal.json", p)
        changed = copy.deepcopy(self.p)
        changed["rows"][0] = managed_row("Project", dict(project_values(), name="Q869-changed"))
        with self.assertRaisesRegex(s.SafetyError, "JOURNAL_BINDING"):
            s._offline_validate_journal(changed, j)

    def test_r1a_07_actual_orm_metadata_inventory(self):
        from app.infrastructure.sql import Base
        from sqlalchemy import Boolean, Date, DateTime, Integer, Numeric, String, Text, Time, UniqueConstraint

        def column_spec(col):
            ty = col.type
            if isinstance(ty, DateTime):
                spec = "datetime"
            elif isinstance(ty, Date):
                spec = "date"
            elif isinstance(ty, Time):
                spec = "time"
            elif isinstance(ty, Boolean):
                spec = "bool"
            elif isinstance(ty, Integer):
                spec = "int"
            elif isinstance(ty, Numeric):
                spec = f"decimal:{ty.precision},{ty.scale}"
            elif isinstance(ty, Text):
                spec = "text"
            elif isinstance(ty, String):
                spec = f"str:{ty.length}"
            else:
                self.fail("Unexpected actual ORM column type")
            return spec + ("?" if col.nullable else "")

        self.assertEqual(len(s.MODELS), 21)
        self.assertNotIn("RequestApprovalRevision", s.MODELS)
        self.assertGreater(len(Base.metadata.tables), 21)
        for model, (table_name, primary, unique) in s.MODELS.items():
            with self.subTest(model=model):
                table = Base.metadata.tables[table_name]
                self.assertEqual({c.name: column_spec(c) for c in table.columns}, s.ROW_COLUMNS[model])
                self.assertEqual(tuple(c.name for c in table.primary_key.columns), primary)
                self.assertEqual({fk.parent.name: fk.target_fullname for fk in table.foreign_keys},
                                 s.PHYSICAL_FKS.get(model, {}))
                unique_constraints = {tuple(c.name for c in constraint.columns)
                                      for constraint in table.constraints if isinstance(constraint, UniqueConstraint)}
                unique_indexes = {tuple(c.name for c in index.columns) for index in table.indexes if index.unique}
                self.assertEqual(unique_constraints | unique_indexes, set(unique))
                for dialect in ("sqlite", "mssql"):
                    predicates = {tuple(c.name for c in index.columns):
                                  str(index.dialect_options[dialect]["where"])
                                  for index in table.indexes if index.unique and
                                  index.dialect_options[dialect]["where"] is not None}
                    self.assertEqual(predicates, s.FILTERED_UNIQUE.get(model, {}), dialect)
        inbound = {(table.name, fk.parent.name, fk.target_fullname, fk.ondelete)
                   for table in Base.metadata.tables.values() for fk in table.foreign_keys
                   if fk.target_fullname.split(".")[0] in {entry[0] for entry in s.MODELS.values()}}
        self.assertIn(("communication_messages", "batch_id", "communication_batches.id", "CASCADE"), inbound)
        self.assertIn(("communication_snapshot_lines", "batch_id", "communication_batches.id", "CASCADE"), inbound)
        self.assertIn(("communication_deliveries", "batch_id", "communication_batches.id", None), inbound)
        self.assertTrue(any(table == "auth_sessions" and target == "app_users.id" and action == "CASCADE"
                            for table, _, target, action in inbound))
        self.assertTrue(any(table == "request_approval_revisions" and target == "workforce_requests.id"
                            for table, _, target, _ in inbound))

    def test_r1a_08_f03_origin_and_conditional_keys(self):
        asset_type_id = "88888888-8888-4888-8888-888888888888"
        request_id = "99999999-9999-4999-8999-999999999999"
        line_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
        shift_id = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
        base = dict(project_id=ROW_ID, origin="PROJECT_DIRECT", shift_id=None,
                    resource_requirement_id=None, context_resource_id=None,
                    workforce_request_id=None, source_request_line_id=None,
                    source_period_id=None, approval_revision_id=None,
                    approved_entry_key=None, slot_index=0, asset_type_id=asset_type_id,
                    start_date="2030-01-07", end_date="2030-01-07",
                    resource_period_mode=None, usage_hours="8.00", status="Planifié")
        owned = {
            ("WorkforceRequest", request_id): dict(project_id=ROW_ID),
            ("RequestLine", line_id): dict(workforce_request_id=request_id, kind="ASSET",
                                          asset_type_id=asset_type_id, slot_count=1),
            ("Shift", shift_id): dict(resource_requirement_id=REQUIREMENT_ID),
            ("ResourceRequirement", REQUIREMENT_ID): dict(project_id=ROW_ID),
        }

        def lookup(model, identity):
            return owned[(model, identity)]

        # The actual no-period domain representation; not a captured approval.
        from app.domain.approval_envelope import EnvelopeEntryIdentity
        entry = EnvelopeEntryIdentity(line_id).stable_key
        cases = [
            (dict(base), []),
            (dict(base, origin="SHIFT_AD_HOC", shift_id=shift_id), [dict(shift_id=shift_id)]),
            (dict(base, origin="SEGMENT", resource_requirement_id=REQUIREMENT_ID), []),
            (dict(base, origin="RESOURCE_PERIOD", project_id=None, context_resource_id=RESOURCE_ID,
                  resource_period_mode="CONTINUOUS", end_date=None), []),
            (dict(base, origin="REQUEST", workforce_request_id=request_id, source_request_line_id=line_id,
                  approved_entry_key=entry), [dict(workforce_request_id=request_id,
                                                  approved_entry_key=entry, slot_index=0)]),
        ]
        for values, expected in cases:
            with self.subTest(origin=values["origin"]):
                s.validate_asset_origin(values, lookup)
                self.assertEqual(s.derived_alternate_keys("AssetRequirement", values), expected)
        request = cases[-1][0]
        for change in (dict(slot_index=True), dict(slot_index=-1), dict(slot_index=1),
                       dict(approved_entry_key="Q869-fabricated"),
                       dict(approval_revision_id=ROW_ID), dict(project_id=CONTACT_ID),
                       dict(shift_id=shift_id)):
            with self.assertRaises(s.SafetyError):
                s.validate_asset_origin(dict(request, **change), lookup)
        with self.assertRaises(s.SafetyError):
            s.validate_asset_origin(dict(cases[3][0], resource_period_mode="BOUNDED"), lookup)

    def test_r1a_09_resource_nonunique_collision_and_owned_multiplicity(self):
        r1 = managed_row("Resource", catalogue_resource_values(external_id="Q869-employee"))
        r2 = managed_row("Resource", catalogue_resource_values(id=catalogue_id(2), external_id="Q869-employee"))
        self.assertEqual(r1["alternate_keys"], [dict(external_id="Q869-employee")])
        self.assertEqual(r1["collision_keys"], [])
        a, p = catalogue_plan([r1, r2], "B06")
        with self.assertRaisesRegex(s.SafetyError, "ALTERNATE_COLLISION"):
            s._offline_validate_plan(a, p, bound=False)
        declaration = [dict(external_id="Q869-employee",
            identities=sorted([r1["identity"], r2["identity"]], key=s.row_key))]
        p["resource_multiplicity"] = declaration
        with self.assertRaisesRegex(s.SafetyError, "ALTERNATE_COLLISION"):
            s._offline_validate_plan(a, p, bound=False)

        # Distinct Resource keys, explicit conflicting AppUser/contact bridge.
        r2 = reimage(r2, dict(r2["values"], external_id="Q869-other"))
        contact = managed_row("BusinessContact", contact_values(external_system="RESOURCEPLANNER",
                              external_entity="EMPLOYEE", external_id="Q869-other"))
        user = managed_row("AppUser", user_values(employee_external_id="Q869-employee",
                           business_contact_id=CONTACT_ID), [ref("business_contact_id", contact)])
        a, p = catalogue_plan([r1, r2, contact, user], "B06")
        p["rows"][0] = managed_row("Project", dict(project_values(), project_manager_external_id="Q869-employee"))
        s._offline_validate_plan(a, p, bound=False)
        p["resource_multiplicity"] = declaration
        with self.assertRaisesRegex(s.SafetyError, "MULTIPLICITY_VIEW_MISMATCH"):
            s._offline_validate_plan(a, p, bound=False)
        p["resource_multiplicity"] = []
        j = s._offline_initial_journal(p)
        observations = {s.row_key(row["identity"]): dict(exists=False, actual_digest=None,
                        alternate_collision=False, unexpected_references=False,
                        independent=True, transaction_confirmed=False) for row in p["rows"]}
        observations[s.row_key(r1["identity"])]["alternate_collision"] = True
        with self.assertRaisesRegex(s.SafetyError, "COLLISION_OR_REFERENCE"):
            s._offline_reconcile(p, j, observations)

    def test_r1a_10_composite_and_logical_parent_views(self):
        p = managed_row("Project", project_values())
        c = managed_row("BusinessContact", contact_values())
        u = managed_row("AppUser", user_values())
        co = managed_row("ProjectCoManager", dict(project_id=ROW_ID, business_contact_id=CONTACT_ID,
                         created_at=STAMP, created_by_user_id=USER_ID),
                         [ref("project_id", p), ref("business_contact_id", c), ref("created_by_user_id", u)])
        s.reconcile_managed_graph([co, p, c, u])
        q = copy.deepcopy(co)
        q["identity"]["key"]["business_contact_id"] = USER_ID
        with self.assertRaisesRegex(s.SafetyError, "IDENTITY_MISMATCH"):
            s.reconcile_managed_graph([q, p, c, u])
        cls = managed_row("ResourceClassConfig", dict(code="Q869-class", label="Q869-class",
                          average_hourly_cost_cad=None, active=True, version=1,
                          created_at=STAMP, updated_at=STAMP))
        comp = managed_row("Competency", competency_values(resource_class_code="Q869-class"),
                           [ref("resource_class_code", cls, "code")])
        s.reconcile_managed_graph([comp, cls])
        comp["references"][0]["kind"] = "LOGICAL"
        with self.assertRaisesRegex(s.SafetyError, "REFERENCE_VIEW_MISMATCH"):
            s.reconcile_managed_graph([comp, cls])

    def test_r1a_11_single_scenario_multiplicity_authority(self):
        r1 = managed_row("Resource", catalogue_resource_values(external_id="Q869-employee"))
        r2 = managed_row("Resource", catalogue_resource_values(id=catalogue_id(2), external_id="Q869-employee"))
        for scenarios in (["B06"], ["B11"], ["A06"], ["B06", "A06"],
                          ["B11", "B07"], ["B06", "B11"]):
            p = copy.deepcopy(self.p)
            p["scenarios"] = scenarios
            p["rows"].extend([r1, r2])
            for declaration in ([], [dict(external_id="Q869-employee",
                    identities=sorted([r1["identity"], r2["identity"]], key=s.row_key))]):
                p["resource_multiplicity"] = declaration
                for call in (s._offline_validate_ownership_structure, s._offline_initial_journal):
                    with self.subTest(scenarios=scenarios, declaration=bool(declaration)), \
                            self.assertRaisesRegex(s.SafetyError, "ALTERNATE_COLLISION"):
                        call(p)
            p["rows"][-1] = reimage(r2, dict(r2["values"], external_id="Q869-other"))
            for call in (s._offline_validate_ownership_structure, s._offline_initial_journal):
                with self.assertRaisesRegex(s.SafetyError, "MULTIPLICITY_VIEW_MISMATCH"):
                    call(p)

    def test_v1_r2_resource_physical_key_views_and_nulls(self):
        r1 = managed_row("Resource", catalogue_resource_values(external_id="Q869-employee"))
        r2 = managed_row("Resource", catalogue_resource_values(id=catalogue_id(2), external_id="Q869-EMPLOYEE"))
        with self.assertRaisesRegex(s.SafetyError, "PHYSICAL_KEY_COLLATION_COLLISION"):
            s.reconcile_managed_graph([r1, r2])
        for invalid in ([], [dict(external_id=None)], [dict(external_id="Q869-other")],
                        r1["alternate_keys"] + [dict(id=RESOURCE_ID)]):
            bad = dict(r1, alternate_keys=invalid)
            with self.assertRaisesRegex(s.SafetyError, "ALTERNATE_VIEW_MISMATCH"):
                s.reconcile_managed_graph([bad])
        nulls = [reimage(row, dict(row["values"], external_id=None)) for row in (r1, r2)]
        self.assertTrue(all(row["alternate_keys"] == row["collision_keys"] == [] for row in nulls))
        a, p = catalogue_plan(nulls, "B06")
        self.assertEqual(len(s._offline_validate_plan(a, p, bound=False)), 3)
        with self.assertRaisesRegex(s.SafetyError, "ALTERNATE_VIEW_MISMATCH"):
            s.reconcile_managed_graph([dict(nulls[0], alternate_keys=[dict(external_id=None)])])

    def test_v1_r2_legacy_unfiltered_unique_keys(self):
        # Structural tests only: neither legacy profile is admitted.
        project = managed_row("Project", project_values())
        request_values = dict(id=catalogue_id(3), legacy_demand_number=None, project_id=ROW_ID,
            work_package_id=None, erp_task_code=None, erp_task_label=None, requester_user_id=None,
            requester_external_id=None, requester_name=None, operational_responsible_override_contact_id=None,
            request_type="Q869-type", priority="Normale", confirmation="Confirmée", desired_start=None,
            desired_end=None, description=None, site_client=None, site_contact_name=None,
            site_contact_phone=None, include_project_manager_contact_phone=False,
            project_manager_contact_phone=None, location=None, resource_count=1, required_competencies=None,
            estimated_hours=None, estimated_days=None, proposed_resource_id=None, status="Q869-status",
            cancellation_request_id=None, cancellation_state=None, cancellation_requested_by_user_id=None,
            cancellation_requested_at=None, cancellation_reason=None, cancellation_resolved_by_user_id=None,
            cancellation_resolved_at=None, cancellation_resolution_comment=None, approved_by_external_id=None,
            approved_by_name=None, approved_at=None, approval_comment=None, emergency_override_active=False,
            emergency_override_reason=None, emergency_override_by_name=None, emergency_override_at=None,
            aggregate_version=1, line_mode=False, created_at=STAMP, updated_at=STAMP)
        for model, values, column in (("WorkforceRequest", request_values, "legacy_demand_number"),
                                      ("ResourceRequirement", requirement_values(), "legacy_segment_id")):
            for value in (None, "Q869-run-01"):
                with self.subTest(model=model, value=value):
                    r1 = managed_row(model, dict(values, **{column: value}), [ref("project_id", project)])
                    self.assertEqual(r1["alternate_keys"], [{column: value}])
                    s.reconcile_managed_graph([project, r1])
                    r2 = reimage(r1, dict(r1["values"], id=catalogue_id(4)))
                    with self.assertRaisesRegex(s.SafetyError, "ALTERNATE_COLLISION"):
                        s.reconcile_managed_graph([project, r1, r2])
                    with self.assertRaisesRegex(s.SafetyError, "ALTERNATE_VIEW_MISMATCH"):
                        s.reconcile_managed_graph([project, dict(r1, alternate_keys=[])])

    def test_r1a_12_employee_roots_and_inexact_keys(self):
        p = copy.deepcopy(self.p)
        p["scenarios"] = ["B01"]
        project = dict(project_values(), project_manager_external_id="Q869-employee")
        p["rows"] = [managed_row("Project", project)]
        s._offline_validate_ownership_structure(p)
        p["scenarios"] = ["B07"]
        for value in ("q869-employee", "Q869-employ\u00e9", "Q869-employee "):
            p["rows"] = [managed_row("Project", dict(project, project_manager_external_id=value))]
            rows, _ = s._offline_validate_ownership_structure(p)
            self.assertEqual(rows[s.row_key(p["rows"][0]["identity"])][1]["project_manager_external_id"], value)
        for scenarios in (["A06"], ["B07", "B01"]):
            p["scenarios"] = scenarios
            with self.assertRaisesRegex(s.SafetyError, "INVALID_TOKEN"):
                s._offline_validate_ownership_structure(p)
        p["scenarios"] = ["B07"]
        p["rows"] = [managed_row("Project", dict(project, project_manager_external_id="real-employee"))]
        with self.assertRaisesRegex(s.SafetyError, "INVALID_TOKEN"):
            s._offline_validate_ownership_structure(p)

    def test_r1a_13_draft_profiles_remain_gated(self):
        p = copy.deepcopy(self.p)
        asset_type = managed_row("AssetType", dict(id=RESOURCE_ID, code="Q869-type", label="Q869-type",
            category="EQUIPMENT", occupancy_policy="EXCLUSIVE_DAY",
            qualification_policy="ANY_ASSIGNED_WORKFORCE", active=True, metadata_json=None,
            created_at=STAMP, updated_at=STAMP))
        p["rows"].append(asset_type)
        s._offline_validate_ownership_structure(p)
        self.assertEqual(set(s.MODELS) - s.REVIEWED_PROFILES, {
            "ResourceAvailabilityRule", "AvailabilityRuleResourceClass", "WorkforceRequest",
            "RequestLine", "ResourceRequirement", "Shift", "AssetRequirement", "AssetAllocation",
        })
        p["rows"][-1] = reimage(asset_type, dict(asset_type["values"], occupancy_policy="UNSUPPORTED"))
        with self.assertRaisesRegex(s.SafetyError, "UNSUPPORTED_ASSET_POLICY"):
            s._offline_validate_ownership_structure(p)
        holiday = managed_row("ResourceAvailabilityRule", dict(id=RESOURCE_ID, legacy_id=None,
            resource_id=None, availability_type="Jour f\u00e9ri\u00e9", start_date="2030-01-07",
            end_date="2030-01-07", weekdays=None, start_time=None, end_time=None, note=None,
            active=True, created_at=STAMP, updated_at=STAMP))
        p["rows"][-1] = holiday
        with self.assertRaisesRegex(s.SafetyError, "R1A_PROFILE_REVIEW_REQUIRED"):
            s._offline_validate_ownership_structure(p)
        p["rows"][-1] = reimage(holiday, dict(holiday["values"], end_date="2030-01-14"))
        with self.assertRaisesRegex(s.SafetyError, "GLOBAL_RULE_SCOPE_REQUIRED"):
            s._offline_validate_ownership_structure(p)


    def test_c1a_task_catalogue_full_plan(self):
        project = managed_row("Project", project_values())
        contact = managed_row("BusinessContact", contact_values())
        resource = managed_row("Resource", catalogue_resource_values())
        cls = managed_row("ResourceClassConfig", dict(code="Q869-class", label="Q869-class",
            average_hourly_cost_cad=None, active=True, version=1, created_at=STAMP, updated_at=STAMP))
        refs = [ref("project_number", project, "number", "LOGICAL"),
                ref("operational_responsible_contact_id", contact), ref("coordinator_contact_id", contact),
                ref("preferred_resource_id", resource), ref("resource_class_code", cls, "code", "LOGICAL")]
        task = managed_row("TaskCatalogEntry", catalogue_task_values(
            operational_responsible_contact_id=CONTACT_ID, coordinator_contact_id=CONTACT_ID,
            preferred_resource_id=RESOURCE_ID, resource_class_code="Q869-class",
            workforce_eligible=True, preferred_resource_version=2), refs)
        a, p = catalogue_plan([contact, resource, cls, task], "C03")
        self.assertEqual(len(s._offline_validate_plan(a, p, bound=False)), 5)
        a["manifest_digest"] = s.digest(p)
        self.assertEqual(len(s._offline_validate_plan(a, p)), 5)
        for code, status, active in (("216", "Actif", True), ("T-216", "Open", True),
                                      ("A.2", "Inactif", False), ("Q869-task", "Inactive", False)):
            changed = reimage(task, dict(task["values"], task_code=code, status=status, active=active))
            s._offline_validate_plan(a, catalogue_replace(p, task, changed), bound=False)
        for field, value, error in (
            ("status", "UNKNOWN", "UNSUPPORTED_TASK_STATUS"), ("active", False, "TASK_STATUS_MISMATCH"),
            ("task_code", "bad code", "INVALID_TOKEN"), ("preferred_resource_version", 0, "INVALID_VERSION"),
            ("erp_task_id", "Q869-erp", "UNSUPPORTED_VALUE"), ("budget_hours", "1.000000000000000000", "UNSUPPORTED_VALUE"),
            ("approver_name", "Q869-approver", "UNSUPPORTED_VALUE"),
            ("coordinator_contact_id", catalogue_id(99), "UNOWNED_REFERENCE"),
            ("project_number", "Q869-other", "UNOWNED_REFERENCE"),
        ):
            with self.subTest(field=field), self.assertRaisesRegex(s.SafetyError, error):
                changed = reimage(task, dict(task["values"], **{field: value}))
                s._offline_validate_plan(a, catalogue_replace(p, task, changed), bound=False)
        for field, replacement, error in (
            ("task_code", None, "REQUIRED_VALUE"), ("active", 1, "INVALID_BOOLEAN"),
            ("preferred_resource_version", True, "INVALID_INTEGER"),
        ):
            bad = copy.deepcopy(task); bad["values"][field] = replacement
            with self.assertRaisesRegex(s.SafetyError, error):
                s._offline_validate_plan(a, catalogue_replace(p, task, bad), bound=False)
        for extra in (False, True):
            bad = copy.deepcopy(task)
            if extra:
                bad["values"]["unsupported"] = None
            else:
                del bad["values"]["erp_task_id"]
            with self.assertRaisesRegex(s.SafetyError, "INVALID_FIELDS"):
                s._offline_validate_plan(a, catalogue_replace(p, task, bad), bound=False)
        for key in ("alternate_keys", "references"):
            bad = copy.deepcopy(task); bad[key] = []
            with self.assertRaisesRegex(s.SafetyError, "ALTERNATE_VIEW_MISMATCH|REFERENCE_VIEW_MISMATCH"):
                s._offline_validate_plan(a, catalogue_replace(p, task, bad), bound=False)
        bad = copy.deepcopy(task); bad["references"][0]["target_column"] = "id"
        with self.assertRaisesRegex(s.SafetyError, "REFERENCE_VIEW_MISMATCH"):
            s._offline_validate_plan(a, catalogue_replace(p, task, bad), bound=False)
        for field in ("operational_responsible_contact_id", "preferred_resource_id"):
            bad = copy.deepcopy(task)
            next(x for x in bad["references"] if x["column"] == field)["kind"] = "LOGICAL"
            with self.assertRaisesRegex(s.SafetyError, "REFERENCE_VIEW_MISMATCH"):
                s._offline_validate_plan(a, catalogue_replace(p, task, bad), bound=False)
        # Same local code is valid under another owned project, never a global key.
        other = managed_row("Project", dict(project_values(), id=catalogue_id(4), number="Q869-other"))
        second = managed_row("TaskCatalogEntry", catalogue_task_values(
            id=catalogue_id(5), project_number="Q869-other"), [ref("project_number", other, "number", "LOGICAL")])
        q = copy.deepcopy(p); q["rows"].extend([other, second])
        s._offline_validate_plan(a, q, bound=False)
        duplicate = reimage(task, dict(task["values"], id=catalogue_id(6)))
        q = copy.deepcopy(p); q["rows"].append(duplicate)
        with self.assertRaisesRegex(s.SafetyError, "ALTERNATE_COLLISION"):
            s._offline_validate_plan(a, q, bound=False)
        first = reimage(task, dict(task["values"], task_code="T-216"))
        second = reimage(first, dict(first["values"], id=catalogue_id(6), task_code="t-216"))
        q = catalogue_replace(p, task, first); q["rows"].append(second)
        with self.assertRaisesRegex(s.SafetyError, "CATALOGUE_COLLATION_COLLISION"):
            s._offline_validate_plan(a, q, bound=False)

    def test_c1a_asset_type_full_plan(self):
        typ = managed_row("AssetType", catalogue_type_values())
        a, p = catalogue_plan([typ])
        for category in ("VEHICLE", "EQUIPMENT", "TOOL", "WORKCENTER"):
            for active in (True, False):
                changed = reimage(typ, dict(typ["values"], category=category, active=active, metadata_json="{}"))
                s._offline_validate_plan(a, catalogue_replace(p, typ, changed), bound=False)
        a["manifest_digest"] = s.digest(p)
        s._offline_validate_plan(a, p)
        for field, value, error in (
            ("category", "UNKNOWN", "UNSUPPORTED_ASSET_POLICY"),
            ("occupancy_policy", "HOURLY", "UNSUPPORTED_ASSET_POLICY"),
            ("qualification_policy", "ANY", "UNSUPPORTED_ASSET_POLICY"),
            ("metadata_json", '{"external":true}', "UNSUPPORTED_VALUE"),
            ("code", "real-code", "INVALID_TOKEN"),
        ):
            with self.subTest(field=field), self.assertRaisesRegex(s.SafetyError, error):
                s._offline_validate_plan(a, catalogue_replace(p, typ, reimage(typ, dict(typ["values"], **{field: value}))), bound=False)
        for field, value, error in (("active", "true", "INVALID_BOOLEAN"), ("label", None, "REQUIRED_VALUE")):
            bad = copy.deepcopy(typ); bad["values"][field] = value
            with self.assertRaisesRegex(s.SafetyError, error):
                s._offline_validate_plan(a, catalogue_replace(p, typ, bad), bound=False)
        bad = copy.deepcopy(typ); del bad["values"]["metadata_json"]
        with self.assertRaisesRegex(s.SafetyError, "INVALID_FIELDS"):
            s._offline_validate_plan(a, catalogue_replace(p, typ, bad), bound=False)
        bad = copy.deepcopy(typ); bad["values"]["external_id"] = None
        with self.assertRaisesRegex(s.SafetyError, "INVALID_FIELDS"):
            s._offline_validate_plan(a, catalogue_replace(p, typ, bad), bound=False)
        bad = copy.deepcopy(typ); bad["alternate_keys"] = []
        with self.assertRaisesRegex(s.SafetyError, "ALTERNATE_VIEW_MISMATCH"):
            s._offline_validate_plan(a, catalogue_replace(p, typ, bad), bound=False)
        for code, error in (("Q869-type", "ALTERNATE_COLLISION"), ("q869-TYPE", "CATALOGUE_COLLATION_COLLISION")):
            q = copy.deepcopy(p); q["rows"].append(managed_row("AssetType",
                catalogue_type_values(id=catalogue_id(7), code=code)))
            with self.assertRaisesRegex(s.SafetyError, error):
                s._offline_validate_plan(a, q, bound=False)

    def test_c1a_asset_full_plan(self):
        typ = managed_row("AssetType", catalogue_type_values(active=False))
        asset = managed_row("Asset", catalogue_asset_values(), [ref("asset_type_id", typ)])
        a, p = catalogue_plan([asset, typ])
        for active in (True, False):
            changed = reimage(asset, dict(asset["values"], active=active, metadata_json="{}"))
            s._offline_validate_plan(a, catalogue_replace(p, asset, changed), bound=False)
        a["manifest_digest"] = s.digest(p)
        s._offline_validate_plan(a, p)
        for field, value, error in (("asset_type_id", catalogue_id(99), "UNOWNED_REFERENCE"),
                                      ("metadata_json", '{"operational":true}', "UNSUPPORTED_VALUE"),
                                      ("code", "real-asset", "INVALID_TOKEN")):
            with self.subTest(field=field), self.assertRaisesRegex(s.SafetyError, error):
                s._offline_validate_plan(a, catalogue_replace(p, asset, reimage(asset, dict(asset["values"], **{field: value}))), bound=False)
        for field, value, error in (("asset_type_id", None, "REQUIRED_VALUE"), ("active", 0, "INVALID_BOOLEAN")):
            bad = copy.deepcopy(asset); bad["values"][field] = value
            with self.assertRaisesRegex(s.SafetyError, error):
                s._offline_validate_plan(a, catalogue_replace(p, asset, bad), bound=False)
        bad = copy.deepcopy(asset); del bad["values"]["asset_type_id"]
        with self.assertRaisesRegex(s.SafetyError, "INVALID_FIELDS"):
            s._offline_validate_plan(a, catalogue_replace(p, asset, bad), bound=False)
        bad = copy.deepcopy(asset); bad["values"]["operator_resource_id"] = None
        with self.assertRaisesRegex(s.SafetyError, "INVALID_FIELDS"):
            s._offline_validate_plan(a, catalogue_replace(p, asset, bad), bound=False)
        for key, error in (("alternate_keys", "ALTERNATE_VIEW_MISMATCH"), ("references", "REFERENCE_VIEW_MISMATCH")):
            bad = copy.deepcopy(asset); bad[key] = []
            with self.assertRaisesRegex(s.SafetyError, error):
                s._offline_validate_plan(a, catalogue_replace(p, asset, bad), bound=False)
        bad = copy.deepcopy(asset); bad["references"][0]["kind"] = "LOGICAL"
        with self.assertRaisesRegex(s.SafetyError, "REFERENCE_VIEW_MISMATCH"):
            s._offline_validate_plan(a, catalogue_replace(p, asset, bad), bound=False)
        for code, error in (("Q869-asset", "ALTERNATE_COLLISION"), ("q869-ASSET", "CATALOGUE_COLLATION_COLLISION")):
            q = copy.deepcopy(p); q["rows"].append(reimage(asset, dict(asset["values"], id=catalogue_id(8), code=code)))
            with self.assertRaisesRegex(s.SafetyError, error):
                s._offline_validate_plan(a, q, bound=False)
        q = copy.deepcopy(p); q["rows"].remove(typ)
        with self.assertRaisesRegex(s.SafetyError, "UNOWNED_REFERENCE"):
            s._offline_validate_plan(a, q, bound=False)

    def test_c1a_asset_type_competency_full_plan(self):
        typ = managed_row("AssetType", catalogue_type_values())
        comp = managed_row("Competency", competency_values(active=False))
        comp2 = managed_row("Competency", competency_values(id=catalogue_id(9), name="Q869-comp2"))
        pair = managed_row("AssetTypeCompetency",
            dict(asset_type_id=catalogue_id(2), competency_id=COMPETENCY_ID),
            [ref("asset_type_id", typ), ref("competency_id", comp)])
        pair2 = managed_row("AssetTypeCompetency",
            dict(asset_type_id=catalogue_id(2), competency_id=catalogue_id(9)),
            [ref("asset_type_id", typ), ref("competency_id", comp2)])
        a, p = catalogue_plan([pair2, comp, typ, pair, comp2])
        self.assertEqual(len(s._offline_validate_plan(a, p, bound=False)), 6)
        a["manifest_digest"] = s.digest(p)
        s._offline_validate_plan(a, p)
        _, ordered = s._offline_validate_ownership_structure(p)
        for parent in (typ, comp):
            self.assertLess(ordered.index(s.row_key(parent["identity"])), ordered.index(s.row_key(pair["identity"])))
        # Empty association and multiple associations both legitimate.
        q = copy.deepcopy(p); q["rows"].remove(pair); q["rows"].remove(pair2)
        s._offline_validate_plan(a, q, bound=False)
        for field in ("asset_type_id", "competency_id"):
            bad = copy.deepcopy(pair); bad["identity"]["key"][field] = catalogue_id(98)
            with self.assertRaisesRegex(s.SafetyError, "IDENTITY_MISMATCH"):
                s._offline_validate_plan(a, catalogue_replace(p, pair, bad), bound=False)
            bad = copy.deepcopy(pair); bad["values"][field] = None
            with self.assertRaisesRegex(s.SafetyError, "REQUIRED_VALUE"):
                s._offline_validate_plan(a, catalogue_replace(p, pair, bad), bound=False)
            bad = copy.deepcopy(pair); del bad["values"][field]
            with self.assertRaisesRegex(s.SafetyError, "INVALID_FIELDS"):
                s._offline_validate_plan(a, catalogue_replace(p, pair, bad), bound=False)
            bad = copy.deepcopy(pair); bad["references"] = [x for x in bad["references"] if x["column"] != field]
            with self.assertRaisesRegex(s.SafetyError, "REFERENCE_VIEW_MISMATCH"):
                s._offline_validate_plan(a, catalogue_replace(p, pair, bad), bound=False)
            bad = reimage(pair, dict(pair["values"], **{field: catalogue_id(98)}))
            with self.assertRaisesRegex(s.SafetyError, "UNOWNED_REFERENCE"):
                s._offline_validate_plan(a, catalogue_replace(p, pair, bad), bound=False)
        bad = copy.deepcopy(pair); bad["values"]["active"] = True
        with self.assertRaisesRegex(s.SafetyError, "INVALID_FIELDS"):
            s._offline_validate_plan(a, catalogue_replace(p, pair, bad), bound=False)
        bad = copy.deepcopy(pair); bad["references"][1]["identity"] = comp2["identity"]
        with self.assertRaisesRegex(s.SafetyError, "REFERENCE_VIEW_MISMATCH"):
            s._offline_validate_plan(a, catalogue_replace(p, pair, bad), bound=False)
        q = copy.deepcopy(p); q["rows"].append(pair)
        with self.assertRaisesRegex(s.SafetyError, "DUPLICATE_ROW"):
            s._offline_validate_plan(a, q, bound=False)

    def test_c1a_catalogue_incoming_fk_inventory(self):
        from app.infrastructure.sql import Base
        from sqlalchemy import CheckConstraint

        target_tables = {"task_catalog_items", "asset_types", "assets", "asset_type_competencies"}
        actual = {(table.name, fk.parent.name, fk.target_fullname, fk.ondelete)
                  for table in Base.metadata.tables.values() for fk in table.foreign_keys
                  if fk.target_fullname.split(".")[0] in target_tables}
        self.assertEqual(actual, s.CATALOGUE_INCOMING_FKS)
        checks = {str(check.sqltext) for check in Base.metadata.tables["task_catalog_items"].constraints
                  if isinstance(check, CheckConstraint)}
        self.assertIn("preferred_resource_version >= 1", checks)


    def test_c1b1_individual_class_and_global_regions(self):
        a, b = impact_class("Q869-a"), impact_class("Q869-b", active=False)
        r1, r2 = impact_resource(101, a), impact_resource(102)
        parents = [a, b, r1, r2]
        inside = impact_rule(111, r1)
        outside = impact_rule(112, r2, start_date="2030-02-01", end_date="2030-02-03")
        inactive = impact_rule(113, active=False, start_date="2030-03-01", end_date="2030-03-04",
                               weekdays="Lun")
        global_rule = impact_rule(114, start_date="2030-04-01", end_date="2030-04-02")
        memberships = [impact_membership(inactive, a), impact_membership(inactive, b)]
        active = reimage(inactive, dict(inactive["values"], active=True))
        active_rows = [inside, outside, active, global_rule]
        initial = [inside, outside, inactive, global_rule]
        off = [reimage(rule, dict(rule["values"], active=False)) for rule in active_rows]
        states = impact_state_path([
            ("BASELINE", parents), ("SETUP", parents + initial),
            ("SETUP", parents + initial + memberships), ("SETUP", parents + active_rows + memberships),
            ("CLEANUP", parents + off + memberships), ("CLEANUP", parents + off), ("CLEANUP", parents),
        ])
        block = s.derive_availability_impact("2030-01-07", states)
        self.assertEqual(block["contract"], "Q869_AVAILABILITY_IMPACT_1")
        self.assertEqual(block["week_end"], "2030-01-13")
        self.assertEqual(block["catalogue"], dict(mode="ALL_ACTIVE_RULES", associations="COMPLETE",
            date_filter=None, resource_filter=None, class_filter=None))
        self.assertEqual(block["operational_authority"], "DEFERRED_TO_C1B_2")
        self.assertEqual(s.validate_availability_impact(block), block)
        expected = {
            ("2030-01-07", "2030-01-07", s.canonical(dict(kind="RESOURCE", resource_id=r1["values"]["id"]))),
            ("2030-02-01", "2030-02-03", s.canonical(dict(kind="RESOURCE", resource_id=r2["values"]["id"]))),
            ("2030-03-01", "2030-03-04", s.canonical(dict(kind="RESOURCE_CLASSES", class_codes=["Q869-a", "Q869-b"]))),
            ("2030-04-01", "2030-04-02", s.canonical(dict(kind="ALL_RESOURCES"))),
        }
        self.assertEqual(impact_active_regions(block), expected)
        inactive_views = [v for v in block["rule_applicability"]
                          if v["identity"] == inactive["identity"] and not v["active"]]
        self.assertTrue(any(v["selector"] == dict(kind="ALL_RESOURCES") for v in inactive_views))
        self.assertFalse(any(r["selector"]["kind"] == "ALL_RESOURCES" and
                             r["start_date"] == "2030-03-01" for r in block["regions"]))
        class_view = next(v for v in block["rule_applicability"]
                          if v["identity"] == active["identity"] and v["active"])
        self.assertEqual(len(class_view["associations"]), 2)
        self.assertEqual(class_view["weekdays"], "Lun")
        self.assertEqual(class_view["row_digest"], active["expected_row_digest"])
        self.assertEqual([t["operation"] for t in block["transitions"]],
                         ["ADD_RULE", "ADD_MEMBERSHIP", "ACTIVATE_RULE", "DEACTIVATE_RULE",
                          "REMOVE_MEMBERSHIP", "REMOVE_RULE"])

    def test_c1b1_unbounded_individual_schedule_and_rejections(self):
        resource = impact_resource(101)
        cls = impact_class("Q869-class")
        parents = [resource, cls]
        standard = impact_rule(111, resource, availability_type="Horaire standard",
            start_date=None, end_date=None, weekdays="Lun,Mar", start_time="22:00:00", end_time="06:00:00")
        bounded = reimage(standard, dict(standard["values"], start_date="2030-02-01", end_date=None))
        off = reimage(bounded, dict(bounded["values"], active=False))
        states = impact_state_path([("BASELINE", parents), ("SETUP", parents + [standard]),
            ("WRITER", parents + [bounded]), ("CLEANUP", parents + [off]), ("CLEANUP", parents)], "G10")
        block = s.derive_availability_impact("2030-01-07", states)
        self.assertEqual(impact_active_regions(block), {
            (None, None, s.canonical(dict(kind="RESOURCE", resource_id=resource["values"]["id"]))),
            ("2030-02-01", None, s.canonical(dict(kind="RESOURCE", resource_id=resource["values"]["id"])))})
        for changes, target, error in (
            (dict(start_date=None), None, "INVALID_HOLIDAY_WINDOW"),
            (dict(end_date=None), resource, "INVALID_HOLIDAY_WINDOW"),
            (dict(start_date="2030-03-01", end_date="2030-02-01"), None, "INVALID_DATE_WINDOW"),
            (dict(availability_type="Horaire standard", start_date=None, end_date=None,
                  start_time="08:00:00", end_time="16:00:00"), None, "INVALID_STANDARD_SCHEDULE"),
            (dict(availability_type="Vacances"), resource, "UNSUPPORTED_AVAILABILITY_TYPE"),
        ):
            rule = impact_rule(112, target, **changes)
            bad = impact_state_path([("BASELINE", parents), ("SETUP", parents+[rule]), ("CLEANUP", parents)])
            with self.subTest(changes=changes), self.assertRaisesRegex(s.SafetyError, error):
                s.derive_availability_impact("2030-01-07", bad)
        unbounded = impact_rule(113, start_date=None, active=False)
        membership = impact_membership(unbounded, cls)
        bad = impact_state_path([("BASELINE", parents), ("SETUP", parents+[unbounded]),
            ("SETUP", parents+[unbounded, membership]), ("CLEANUP", parents+[unbounded]),
            ("CLEANUP", parents)])
        with self.assertRaisesRegex(s.SafetyError, "INVALID_HOLIDAY_WINDOW"):
            s.derive_availability_impact("2030-01-07", bad)
        individual = impact_rule(114, resource)
        for rule in (individual, standard):
            membership = impact_membership(rule, cls)
            bad = impact_state_path([("BASELINE", parents), ("SETUP", parents+[rule]),
                ("SETUP", parents+[rule, membership]), ("CLEANUP", parents+[rule]), ("CLEANUP", parents)])
            with self.assertRaisesRegex(s.SafetyError, "UNSUPPORTED_AVAILABILITY_CLASS_SCOPE|INVALID_STANDARD_SCHEDULE"):
                s.derive_availability_impact("2030-01-07", bad)

    def test_c1b1_writer_exact_pairing_overlap_and_class_changes(self):
        a, b = impact_class("Q869-a"), impact_class("Q869-b")
        r1, r2 = impact_resource(101, a), impact_resource(102, b)
        parents = [a, b, r1, r2]
        original = impact_rule(111, r1, start_date="2030-01-07", end_date="2030-01-10")
        overlap = impact_rule(112, r1, start_date="2030-01-09", end_date="2030-01-12")
        dated = reimage(original, dict(original["values"], start_date="2030-02-01", end_date="2030-02-02"))
        moved = reimage(dated, dict(dated["values"], resource_id=r2["values"]["id"]), [ref("resource_id", r2)])
        changed = reimage(r1, dict(r1["values"], resource_class="Q869-b"),
                          [ref("resource_class", b, "code", "LOGICAL")])
        changed_parents = [a, b, changed, r2]
        states = impact_state_path([("BASELINE", parents), ("SETUP", parents+[original, overlap]),
            ("WRITER", parents+[dated, overlap]), ("WRITER", parents+[moved, overlap]),
            ("WRITER", changed_parents+[moved, overlap]), ("WRITER", parents+[moved, overlap]),
            ("CLEANUP", parents)], "G10")
        block = s.derive_availability_impact("2030-01-07", states)
        one = s.canonical(dict(kind="RESOURCE", resource_id=r1["values"]["id"]))
        two = s.canonical(dict(kind="RESOURCE", resource_id=r2["values"]["id"]))
        self.assertEqual(impact_active_regions(block), {
            ("2030-01-07", "2030-01-10", one), ("2030-01-09", "2030-01-12", one),
            ("2030-02-01", "2030-02-02", one), ("2030-02-01", "2030-02-02", two),
            (None, None, one)})
        self.assertNotIn(("2030-01-07", "2030-01-10", two), impact_active_regions(block))
        first = next(r for r in block["regions"] if r["start_date"] == "2030-01-09")
        self.assertEqual(len(first["provenance"]), 5)
        self.assertTrue(all(p["rule"] == overlap["identity"] for p in first["provenance"]))
        self.assertEqual([t["operation"] for t in block["transitions"]][1:5],
                         ["CHANGE_RULE_DATES", "CHANGE_RULE_RESOURCE",
                          "CHANGE_RESOURCE_CLASS", "CHANGE_RESOURCE_CLASS"])
        full_range = next(r for r in block["regions"] if r["start_date"] is None)
        self.assertEqual({p["kind"] for p in full_range["provenance"]}, {"RESOURCE_CLASS_CHANGE"})
        self.assertEqual(len(full_range["provenance"]), 2)
        self.assertEqual(block["transitions"][3]["resource_class_changes"],
                         [dict(resource_id=r1["values"]["id"], before_class="Q869-a", after_class="Q869-b")])

    def test_c1b1_transient_global_and_safe_membership_sequences(self):
        a, b = impact_class("Q869-a"), impact_class("Q869-b")
        parents = [a, b]
        off = impact_rule(111, active=False)
        on = reimage(off, dict(off["values"], active=True))
        ma, mb = impact_membership(off, a), impact_membership(off, b)
        safe = [("BASELINE", parents), ("SETUP", parents+[off]), ("SETUP", parents+[off, ma]),
                ("SETUP", parents+[on, ma]), ("CLEANUP", parents+[off, ma]),
                ("CLEANUP", parents+[off]), ("CLEANUP", parents)]
        block = s.derive_availability_impact("2030-01-07", impact_state_path(safe))
        self.assertEqual({r["selector"]["kind"] for r in block["regions"]}, {"RESOURCE_CLASSES"})
        unsafe = safe[:4]+[("WRITER", parents+[on]), ("WRITER", parents+[on, mb]),
                            ("CLEANUP", parents+[off, mb]), ("CLEANUP", parents+[off]), ("CLEANUP", parents)]
        block = s.derive_availability_impact("2030-01-07", impact_state_path(unsafe, "G10"))
        global_region = next(r for r in block["regions"] if r["selector"] == dict(kind="ALL_RESOURCES"))
        self.assertEqual(len(global_region["provenance"]), 1)
        self.assertEqual(global_region["provenance"][0]["state"]["identity"]["ordinal"], 4)
        self.assertEqual({tuple(r["selector"].get("class_codes", [])) for r in block["regions"]},
                         {(), ("Q869-a",), ("Q869-b",)})
        # Omitting the intermediate empty group produces an unsupported mixed
        # remove/add edge, not a magic atomic replacement.
        with self.assertRaisesRegex(s.SafetyError, "MIXED_OR_EMPTY_IMPACT_TRANSITION"):
            s.derive_availability_impact("2030-01-07", impact_state_path(unsafe[:4]+unsafe[5:], "G10"))
        # A global rule created active then scoped contributes global impact.
        early = [("BASELINE", parents), ("SETUP", parents+[on]), ("SETUP", parents+[on, ma]),
                 ("CLEANUP", parents+[off, ma]), ("CLEANUP", parents+[off]), ("CLEANUP", parents)]
        block = s.derive_availability_impact("2030-01-07", impact_state_path(early))
        self.assertIn("ALL_RESOURCES", {r["selector"]["kind"] for r in block["regions"]})

    def test_c1b1_state_graph_completeness_and_exact_views(self):
        cls = impact_class("Q869-class")
        rule = impact_rule(111, active=False)
        membership = impact_membership(rule, cls)
        on = reimage(rule, dict(rule["values"], active=True))
        parents = [cls]
        states = impact_state_path([("BASELINE", parents), ("SETUP", parents+[rule]),
            ("SETUP", parents+[rule, membership]), ("SETUP", parents+[on, membership]),
            ("CLEANUP", parents+[rule, membership]), ("CLEANUP", parents+[rule]), ("CLEANUP", parents)])
        block = s.derive_availability_impact("2030-01-07", states)
        for change in ("missing_group", "false_empty", "duplicate_group", "missing_presence",
                       "false_presence", "duplicate_presence", "bad_digest", "unowned_class", "missing_row"):
            bad = copy.deepcopy(states)
            state = bad[2]
            if change == "missing_group":
                del state["association_groups"]
            elif change == "false_empty":
                state["association_groups"][0]["associations"] = []
            elif change == "duplicate_group":
                state["association_groups"].append(state["association_groups"][0])
            elif change == "missing_presence":
                state["rule_presence"] = []
            elif change == "false_presence":
                state["rule_presence"][0]["present"] = False
            elif change == "duplicate_presence":
                state["rule_presence"].append(state["rule_presence"][0])
            elif change == "bad_digest":
                state["rows"][-1]["expected_row_digest"] = "f"*64
            elif change == "unowned_class":
                state["rows"].remove(cls)
            else:
                state["rows"].remove(membership)
            with self.subTest(change=change), self.assertRaises(s.SafetyError):
                s.derive_availability_impact("2030-01-07", bad)
        for key in ("rule_applicability", "regions", "transitions"):
            for mode in ("missing", "duplicate", "extra", "contradictory"):
                bad = copy.deepcopy(block)
                if mode == "missing":
                    bad[key].pop()
                elif mode == "duplicate":
                    bad[key].append(copy.deepcopy(bad[key][0]))
                elif mode == "extra":
                    bad[key].append(dict(undeclared=True))
                else:
                    bad[key][0]["extra"] = True
                with self.subTest(key=key, mode=mode), self.assertRaisesRegex(s.SafetyError, "IMPACT_VIEW_MISMATCH"):
                    s.validate_availability_impact(bad)
        bad = copy.deepcopy(block); bad["states"][2]["state_digest"] = "f"*64
        with self.assertRaisesRegex(s.SafetyError, "IMPACT_VIEW_MISMATCH"):
            s.validate_availability_impact(bad)
        bad = copy.deepcopy(block); bad["transitions"][0]["atomic"] = True
        with self.assertRaisesRegex(s.SafetyError, "IMPACT_VIEW_MISMATCH"):
            s.validate_availability_impact(bad)
        for transition in block["transitions"]:
            self.assertEqual(transition["visibility_requirement"], "EXACT_ROW_IMAGES_REQUIRED")
            self.assertEqual(transition["physical_visibility"], "UNVERIFIED")
        bad = copy.deepcopy(block); bad["transitions"][0]["physical_visibility"] = "VERIFIED"
        with self.assertRaisesRegex(s.SafetyError, "IMPACT_VIEW_MISMATCH"):
            s.validate_availability_impact(bad)
        for key, value in (("contract", "other"), ("operational_authority", "APPROVED"),
                           ("week_end", "2030-01-14")):
            with self.assertRaises(s.SafetyError):
                s.validate_availability_impact(dict(block, **{key: value}))

    def test_c1b1_transition_paths_and_canonical_digest(self):
        cls = impact_class("Q869-class")
        resource = impact_resource(101, cls)
        rule = impact_rule(111, resource)
        entries = [("BASELINE", []), ("SETUP", [cls, resource]), ("SETUP", [cls, resource, rule]),
                   ("CLEANUP", [cls, resource]), ("CLEANUP", [])]
        states = impact_state_path(entries)
        block = s.derive_availability_impact("2030-01-07", states)
        self.assertEqual([t["operation"] for t in block["transitions"]],
                         ["ADD_CONTEXT", "ADD_RULE", "REMOVE_RULE", "REMOVE_CONTEXT"])
        reversed_states = copy.deepcopy(list(reversed(states)))
        for state in reversed_states:
            state["rows"].reverse()
            for row in state["rows"]:
                row["references"].reverse()
            state["rule_presence"].reverse()
            state["association_groups"].reverse()
        self.assertEqual(s.derive_availability_impact("2030-01-07", reversed_states), block)
        self.assertEqual(s.digest(s.derive_availability_impact("2030-01-07", reversed_states)), s.digest(block))
        detached = copy.deepcopy(block)
        states[1]["rows"][0]["values"]["label"] = "Q869-mutated"
        self.assertEqual(block, detached)
        states = impact_state_path(entries)
        for state in block["states"]:
            self.assertEqual(state["state_digest"], s.digest({k:v for k,v in state.items() if k!="state_digest"}))
        for bad in (states + [states[1]], states[:2] + states[3:], states[:-1]):
            with self.assertRaises(s.SafetyError):
                s.derive_availability_impact("2030-01-07", bad)
        bad = copy.deepcopy(states); bad[2]["identity"]["stage"] = "WRITER"
        with self.assertRaisesRegex(s.SafetyError, "IMPACT_WRITER_SCENARIO_REQUIRED"):
            s.derive_availability_impact("2030-01-07", bad)
        bad = copy.deepcopy(states); bad[2]["identity"]["stage"] = "CLEANUP"
        with self.assertRaisesRegex(s.SafetyError, "UNSUPPORTED_IMPACT_TRANSITION"):
            s.derive_availability_impact("2030-01-07", bad)
        bad = copy.deepcopy(states); bad[2]["identity"]["ordinal"] = True
        with self.assertRaisesRegex(s.SafetyError, "INVALID_IMPACT_STATE"):
            s.derive_availability_impact("2030-01-07", bad)
        # Exact scenario/tier paths, not a cross-grant authorization shortcut.
        other = impact_state_path(entries, "G10", "T1")
        combined = s.derive_availability_impact("2030-01-07", states+other)
        bad = copy.deepcopy(combined)
        bad["transitions"][0]["after"] = bad["transitions"][-1]["after"]
        with self.assertRaisesRegex(s.SafetyError, "IMPACT_VIEW_MISMATCH"):
            s.validate_availability_impact(bad)
        changed = reimage(rule, dict(rule["values"], note="Q869-different"))
        unsupported = impact_state_path(entries[:3]+[("WRITER", [cls, resource, changed])]+entries[3:], "G10")
        with self.assertRaisesRegex(s.SafetyError, "UNSUPPORTED_IMPACT_TRANSITION"):
            s.derive_availability_impact("2030-01-07", unsupported)
        # Same endpoints but changed row and new association/rule in one edge.
        with self.assertRaisesRegex(s.SafetyError, "MIXED_OR_EMPTY_IMPACT_TRANSITION"):
            s.derive_availability_impact("2030-01-07", impact_state_path([entries[0], entries[2], entries[4]]))
        no_impact = s.derive_availability_impact("2030-01-07", impact_state_path([("BASELINE", [])], "A06"))
        self.assertEqual(no_impact["regions"], [])
        self.assertEqual(no_impact["transitions"], [])

    def test_c1b1_existing_availability_admission_gate_unchanged(self):
        cls = impact_class("Q869-class")
        rule = impact_rule(111)
        membership = impact_membership(rule, cls)
        self.assertEqual(len(s.REVIEWED_PROFILES), 13)
        self.assertEqual(set(s.MODELS)-s.REVIEWED_PROFILES, {
            "ResourceAvailabilityRule", "AvailabilityRuleResourceClass", "WorkforceRequest",
            "RequestLine", "ResourceRequirement", "Shift", "AssetRequirement", "AssetAllocation"})
        for rows in ([rule], [cls, rule, membership]):
            a, p = catalogue_plan(rows, "C08")
            with self.assertRaisesRegex(s.SafetyError, "R1A_PROFILE_REVIEW_REQUIRED"):
                s._offline_validate_plan(a, p, bound=False)
        outside = impact_rule(112, start_date="2030-02-01", end_date="2030-02-03")
        a, p = catalogue_plan([outside], "C08")
        with self.assertRaisesRegex(s.SafetyError, "GLOBAL_RULE_SCOPE_REQUIRED"):
            s._offline_validate_plan(a, p, bound=False)


    def test_c1b2a_partial_explicit_manifest_binding(self):
        a, p = impact_binding_case()
        self.assertIsNone(s.validate_availability_manifest_binding(a, p))
        impact = p["availability_impact"]
        self.assertEqual(impact["catalogue"]["mode"], "ALL_ACTIVE_RULES")
        self.assertEqual(impact["regions"][0]["start_date"], "2030-02-01")
        self.assertEqual(impact["regions"][0]["end_date"], "2030-02-03")
        self.assertEqual(impact["operational_authority"], "DEFERRED_TO_C1B_2")
        self.assertEqual([t["operation"] for t in impact["transitions"]],
                         ["ADD_RULE", "ACTIVATE_RULE", "DEACTIVATE_RULE", "REMOVE_RULE"])
        self.assertEqual(a["manifest_digest"], s.digest(p))
        self.assertEqual(a["availability_impact"], impact)
        self.assertIsNot(a["availability_impact"], impact)

    def test_c1b2a_partial_legacy_and_incomplete_rejected(self):
        a, p = impact_binding_case()
        for document, key in ((a, "availability_impact"), (p, "availability_impact")):
            bad = copy.deepcopy(document); del bad[key]
            with self.subTest(document="approval" if document is a else "plan"):
                with self.assertRaises(s.SafetyError):
                    s.validate_availability_manifest_binding(bad if document is a else a,
                                                             bad if document is p else p)
        for version in (1, 2, True):
            for which in ("approval", "plan"):
                aa, pp = copy.deepcopy(a), copy.deepcopy(p)
                (aa if which == "approval" else pp)["schema_version"] = version
                with self.subTest(version=version, which=which), self.assertRaisesRegex(s.SafetyError, "VERSION"):
                    s.validate_availability_manifest_binding(aa, pp)
        bad = copy.deepcopy(a); bad["manifest_digest"] = None
        with self.assertRaisesRegex(s.SafetyError, "PLAN_DIGEST_MISMATCH"):
            s.validate_availability_manifest_binding(bad, p)

    def test_c1b2a_partial_approval_and_manifest_tamper(self):
        a, p = impact_binding_case()
        bad = copy.deepcopy(p)
        bad["availability_impact"]["regions"][0]["end_date"] = "2030-02-04"
        with self.assertRaisesRegex(s.SafetyError, "PLAN_DIGEST_MISMATCH"):
            s.validate_availability_manifest_binding(a, bad)
        bad = copy.deepcopy(p)
        bad["rows"][0] = reimage(bad["rows"][0], dict(bad["rows"][0]["values"], name="Q869-other"))
        with self.assertRaisesRegex(s.SafetyError, "PLAN_DIGEST_MISMATCH"):
            s.validate_availability_manifest_binding(a, bad)
        bad = copy.deepcopy(a); bad["availability_impact"]["regions"] = []
        with self.assertRaisesRegex(s.SafetyError, "IMPACT_APPROVAL_MISMATCH"):
            s.validate_availability_manifest_binding(bad, p)
        for field, mode in (("states", "duplicate"), ("regions", "missing"),
                            ("transitions", "extra"), ("catalogue", "contradictory")):
            aa, pp = copy.deepcopy(a), copy.deepcopy(p)
            block = pp["availability_impact"]
            if mode == "duplicate":
                block[field].append(copy.deepcopy(block[field][0]))
            elif mode == "missing":
                block[field].pop()
            elif mode == "extra":
                block[field].append(dict(unapproved=True))
            else:
                block[field]["date_filter"] = pp["week_start"]
            aa["availability_impact"] = copy.deepcopy(block)
            aa["manifest_digest"] = s.digest(pp)
            with self.subTest(field=field), self.assertRaises(s.SafetyError):
                s.validate_availability_manifest_binding(aa, pp)

    def test_c1b2a_partial_stage_manifest_identity_and_images(self):
        a, p = impact_binding_case()
        for mode in ("missing", "extra", "wrong_image"):
            aa, pp = copy.deepcopy(a), copy.deepcopy(p)
            rule = next(row for row in pp["rows"] if row["identity"]["model"] == "ResourceAvailabilityRule")
            if mode == "missing":
                pp["rows"].remove(rule)
            elif mode == "extra":
                pp["rows"].append(impact_rule(112))
                aa["fixture_limits"]["T0"]["ResourceAvailabilityRule"] += 1
            else:
                pp["rows"][pp["rows"].index(rule)] = reimage(rule, dict(rule["values"], end_date="2030-02-04"))
            aa["manifest_digest"] = s.digest(pp)
            code = "IMPACT_MANIFEST_IMAGE_MISMATCH" if mode == "wrong_image" else "IMPACT_MANIFEST_IDENTITY_MISMATCH"
            with self.subTest(mode=mode), self.assertRaisesRegex(s.SafetyError, code):
                s.validate_availability_manifest_binding(aa, pp)

    def test_c1b2a_partial_exact_grants_and_paths(self):
        a, p = impact_binding_case()
        aa = copy.deepcopy(a)
        aa["grants"].append(dict(scenario="C07", tier="T0"))
        aa["scope"]["expectations"].append(dict(aa["scope"]["expectations"][0], scenario="C07"))
        with self.assertRaisesRegex(s.SafetyError, "IMPACT_GRANT_MISMATCH"):
            s.validate_availability_manifest_binding(aa, p)
        aa, pp = copy.deepcopy(a), copy.deepcopy(p)
        states = [{k: v for k, v in state.items() if k != "state_digest"}
                  for state in pp["availability_impact"]["states"]]
        for state in states:
            state["identity"]["scenario"] = "C07"
        pp["availability_impact"] = s.derive_availability_impact(pp["week_start"], states)
        aa["availability_impact"] = copy.deepcopy(pp["availability_impact"])
        aa["manifest_digest"] = s.digest(pp)
        with self.assertRaisesRegex(s.SafetyError, "IMPACT_SCENARIO_PATH_MISMATCH"):
            s.validate_availability_manifest_binding(aa, pp)

    def test_c1b2a_partial_global_and_self_authorizing_expectation_blocked(self):
        for global_rule in (False, True):
            a, p = impact_binding_case(global_rule=global_rule)
            self.assertIsNone(s.validate_availability_manifest_binding(a, p))
            if global_rule:
                self.assertEqual(p["availability_impact"]["regions"][0]["selector"], dict(kind="ALL_RESOURCES"))
            a["scope"]["expectations"][0].update(status="READY",
                expected_digest=s.digest(p["availability_impact"]))
            code = "GLOBAL_OPERATIONAL_AUTHORITY_REQUIRED" if global_rule else "C1B2A_INDEPENDENT_EXPECTATIONS_DEFERRED"
            with self.subTest(global_rule=global_rule), self.assertRaisesRegex(s.SafetyError, code):
                s.validate_availability_manifest_binding(a, p)

    def test_c1b2a_partial_unamended_boundaries_fail_closed(self):
        a, p = impact_binding_case()
        self.assertIsNone(s.validate_availability_manifest_binding(a, p))
        calls = [
            lambda: s.validate_approval(a), lambda: s.validate_plan(a, p),
            lambda: s.validate_ownership_structure(p),
            lambda: s.validate_preflight(a, preflight(a)),
            lambda: s.authorize_window(a, NOW), lambda: s.authorize_probe_window(a, NOW),
            lambda: s.scope_expectation(a, "C08", "T0"),
            lambda: s.validate_probe_permit(a, {("C08", "T0")}),
            lambda: s.authorize_mutation(a, p, source(a), preflight(a), env(), NOW),
            lambda: s.initial_journal(p), lambda: s.validate_journal(p, {}),
            lambda: s.validate_restart(a, p, {}, {}, NOW),
            lambda: s.SafetyController(a), lambda: s.run_record(a, p),
        ]
        for index, call in enumerate(calls):
            with self.subTest(index=index), self.assertRaisesRegex(s.SafetyError, "C1B2_AUTHORITY_DEFERRED"):
                call()
        self.assertEqual(len(s.REVIEWED_PROFILES), 13)
        self.assertNotIn("ResourceAvailabilityRule", s.REVIEWED_PROFILES)
        self.assertNotIn("AvailabilityRuleResourceClass", s.REVIEWED_PROFILES)
        self.assertNotIn("RequestApprovalRevision", s.REVIEWED_PROFILES)

    def test_c1b2a_independent_case_requirements_and_blocked_coverage(self):
        a, p = impact_binding_case()
        expected = p["scenario_requirements"]["paths"][0]["case_requirements"]
        self.assertEqual(s.availability_scenario_case_requirements("C08"), expected)
        self.assertIsNone(s.availability_scenario_case_requirements("G10"))
        expected["batch_boundaries"].pop()
        self.assertEqual(s.availability_scenario_case_requirements("C08")["batch_boundaries"],
                         [899, 900, 901, 1802])
        a, p = impact_binding_case()
        report = s.validate_availability_scenario_requirements(
            p["availability_impact"], p["scenario_requirements"], a["approval_ref"])
        self.assertEqual(report, [dict(scenario="C08", tier="T0", disposition="BLOCKED",
            reason="INDEPENDENT_COMPILER_REQUIREMENTS_UNAVAILABLE",
            missing_known_shapes=["ACTIVE_GLOBAL_EMPTY_GROUP", "ACTIVE_MULTIPLE_CLASS_MEMBERSHIPS"])])
        a, p = impact_binding_case(global_rule=True)
        report = s.validate_availability_scenario_requirements(
            p["availability_impact"], p["scenario_requirements"], a["approval_ref"])
        self.assertEqual(report[0]["missing_known_shapes"], ["ACTIVE_MULTIPLE_CLASS_MEMBERSHIPS"])
        self.assertEqual(report[0]["disposition"], "BLOCKED")

    def test_c1b2a_independent_required_states_transitions_and_images(self):
        a, p = impact_binding_case()
        for mode, code in (
            ("missing_state", "REQUIRED_STATE_OR_IMAGE_MISMATCH"),
            ("extra_state", "REQUIRED_STATE_OR_IMAGE_MISMATCH"),
            ("image", "REQUIRED_STATE_OR_IMAGE_MISMATCH"),
            ("unrelated_identity", "REQUIRED_STATE_OR_IMAGE_MISMATCH"),
            ("missing_transition", "REQUIRED_TRANSITION_MISMATCH"),
            ("extra_transition", "REQUIRED_TRANSITION_MISMATCH"),
            ("operation", "REQUIRED_TRANSITION_MISMATCH"),
            ("missing_path", "SCENARIO_REQUIREMENTS_PATHS"),
            ("unrelated_path", "SCENARIO_REQUIREMENTS_PATHS"),
            ("batch_scope", "SCENARIO_CASE_REQUIREMENTS_MISMATCH"),
            ("ready", "SCENARIO_REQUIREMENTS_NOT_AUTHORIZED"),
            ("approval_ref", "SCENARIO_REQUIREMENTS_APPROVAL"),
        ):
            aa, pp = copy.deepcopy(a), copy.deepcopy(p)
            req = pp["scenario_requirements"]
            path = req["paths"][0]
            if mode == "missing_state":
                path["required_states"].pop()
            elif mode == "extra_state":
                path["required_states"].append(copy.deepcopy(path["required_states"][0]))
            elif mode == "image":
                path["required_states"][0]["managed_images"][0]["row_digest"] = "e"*64
            elif mode == "unrelated_identity":
                path["required_states"][0]["managed_images"][0]["identity"] = impact_rule(999)["identity"]
            elif mode == "missing_transition":
                path["required_transitions"].pop()
            elif mode == "extra_transition":
                path["required_transitions"].append(copy.deepcopy(path["required_transitions"][0]))
            elif mode == "operation":
                path["required_transitions"][0]["operation"] = "REMOVE_RULE"
            elif mode == "missing_path":
                req["paths"] = []
            elif mode == "unrelated_path":
                path["scenario"] = "C07"
            elif mode == "batch_scope":
                path["case_requirements"]["batch_boundaries"] = [899, 900, 901]
            elif mode == "ready":
                path["disposition"] = "READY"
            else:
                req["approval_ref"] = "other-approval"
            aa["scenario_requirements"] = copy.deepcopy(req)
            aa["manifest_digest"] = s.digest(pp)
            with self.subTest(mode=mode), self.assertRaisesRegex(s.SafetyError, code):
                s.validate_availability_manifest_binding(aa, pp)

    def test_c1b2a_independent_structurally_complete_but_missing_required_path(self):
        a, p = impact_binding_case()
        states = [{k: v for k, v in state.items() if k != "state_digest"}
                  for state in p["availability_impact"]["states"]]
        # Remove activation and deactivation, leaving a valid inactive-only
        # setup/cleanup graph with the same managed identities.
        shorter = [copy.deepcopy(states[i]) for i in (0, 1, 4)]
        for ordinal, state in enumerate(shorter):
            state["identity"]["ordinal"] = ordinal
        block = s.derive_availability_impact(p["week_start"], shorter)
        self.assertEqual(s.validate_availability_impact(block), block)
        with self.assertRaisesRegex(s.SafetyError, "REQUIRED_STATE_OR_IMAGE_MISMATCH"):
            s.validate_availability_scenario_requirements(
                block, p["scenario_requirements"], a["approval_ref"])

    def test_c1b2a_independent_binding_and_stripping_rejected(self):
        a, p = impact_binding_case()
        aa = copy.deepcopy(a)
        aa["scenario_requirements"]["paths"][0]["reason"] = "other"
        with self.assertRaisesRegex(s.SafetyError, "SCENARIO_REQUIREMENTS_APPROVAL_MISMATCH"):
            s.validate_availability_manifest_binding(aa, p)
        for keys in (("scenario_requirements",), ("availability_impact",),
                     ("scenario_requirements", "availability_impact")):
            aa, pp = copy.deepcopy(a), copy.deepcopy(p)
            for key in keys:
                del aa[key]
                del pp[key]
            aa["manifest_digest"] = s.digest(pp)
            with self.subTest(keys=keys), self.assertRaises(s.SafetyError):
                s.validate_availability_manifest_binding(aa, pp)
            for call in (lambda: s.validate_approval(aa), lambda: s.validate_ownership_structure(pp),
                         lambda: s.authorize_window(aa, NOW), lambda: s.scope_expectation(aa, "C08", "T0"),
                         lambda: s.initial_journal(pp)):
                with self.assertRaisesRegex(s.SafetyError, "C1B2_AUTHORITY_DEFERRED"):
                    call()

    def test_v1_r2a_public_authority_revision_and_stripping(self):
        a, p = impact_binding_case()
        self.assertIsNone(s.validate_availability_manifest_binding(a, p))
        for change in ("complete", "missing", "obsolete", "contradictory", "downgrade", "strip",
                       "strip_impact", "strip_requirements", "strip_and_downgrade"):
            aa, pp = copy.deepcopy(a), copy.deepcopy(p)
            for doc in (aa, pp):
                if change == "missing":
                    del doc["ownership_contract"]
                elif change == "obsolete":
                    doc["ownership_contract"] = "Q869_PHYSICAL_OWNERSHIP_0"
                elif change == "contradictory":
                    doc["ownership_contract"] = True
                if change in ("downgrade", "strip_and_downgrade"):
                    doc["schema_version"] = 2
                if change in ("strip", "strip_impact", "strip_and_downgrade"):
                    del doc["availability_impact"]
                if change in ("strip", "strip_requirements", "strip_and_downgrade"):
                    del doc["scenario_requirements"]
            aa["manifest_digest"] = s.digest(pp)
            if change == "complete":
                self.assertIsNone(s.validate_availability_manifest_binding(aa, pp))
            else:
                with self.subTest(change=change), self.assertRaises(s.SafetyError):
                    s.validate_availability_manifest_binding(aa, pp)
            expected = ("VERSION" if change in ("downgrade", "strip_and_downgrade")
                        else "OWNERSHIP_CONTRACT_REQUIRED" if change in ("missing", "obsolete", "contradictory")
                        else "C1B2_AUTHORITY_DEFERRED")
            calls = (
                lambda: s.validate_approval(aa), lambda: s.validate_plan(aa, pp),
                lambda: s.validate_plan(aa, pp, bound=False),
                lambda: s.validate_ownership_structure(pp),
                lambda: s.validate_preflight(aa, preflight(aa)),
                lambda: s.authorize_window(aa, NOW),
                lambda: s.authorize_window(aa, NOW, recovery=True),
                lambda: s.authorize_probe_window(aa, NOW),
                lambda: s.scope_expectation(aa, "C08", "T0"),
                lambda: s.validate_probe_permit(aa, {("C08", "T0")}),
                lambda: s.authorize_mutation(aa, pp, source(aa), preflight(aa), env(), NOW),
                lambda: s.authorize_mutation(aa, pp, source(aa), preflight(aa), env(), NOW, recovery=True),
                lambda: s.initial_journal(pp), lambda: s.validate_journal(pp, {}),
                lambda: s.transition(pp, {}, "SETUP_PENDING"),
                lambda: s.reconcile(pp, {}, {}), lambda: s.validate_restart(aa, pp, {}, {}, NOW),
                lambda: s.SafetyController(aa), lambda: s.run_record(aa, pp),
            )
            for i, call in enumerate(calls):
                with self.subTest(change=change, route=i), self.assertRaisesRegex(s.SafetyError, "^" + expected + "$"):
                    call()
            with tempfile.TemporaryDirectory() as root:
                path = Path(root)/"journal.json"
                with patch.object(s.os, "open", side_effect=AssertionError("unexpected file open")) as lock, \
                        patch.object(s.tempfile, "NamedTemporaryFile", side_effect=AssertionError("unexpected temp file")) as temp, \
                        patch.object(s.os, "replace", side_effect=AssertionError("unexpected replace")) as replace:
                    for kwargs in ({}, dict(previous={}, state="SETUP_PENDING")):
                        with self.subTest(change=change, journal=bool(kwargs)), \
                                self.assertRaisesRegex(s.SafetyError, "^" + expected + "$"):
                            s.store_journal(path, pp, **kwargs)
                    lock.assert_not_called()
                    temp.assert_not_called()
                    replace.assert_not_called()
                self.assertEqual(list(path.parent.iterdir()), [])

    def test_v1_r2a_stale_bindings_do_not_transfer(self):
        a, p = impact_binding_case()
        stripped = {k: v for k, v in p.items() if k not in
                    {"ownership_contract", "availability_impact", "scenario_requirements"}}
        self.assertEqual(stripped["rows"][0]["expected_row_digest"],
                         p["rows"][0]["expected_row_digest"])
        bad = dict(a, manifest_digest=s.digest(stripped))
        with self.assertRaisesRegex(s.SafetyError, "PLAN_DIGEST_MISMATCH"):
            s.validate_availability_manifest_binding(bad, p)
        a, p, _ = probe_case()
        stale = dict(p); del stale["ownership_contract"]
        a["manifest_digest"] = s.digest(stale)
        a["probe_permit"]["manifest_digest"] = s.digest(stale)
        with self.assertRaisesRegex(s.SafetyError, "PROBE_PLAN_BINDING"):
            s._offline_validate_plan(a, p, bound=False)
        with self.assertRaises(s.SafetyError):
            s.validate_plan(a, p, bound=False)
        j = s._offline_initial_journal(self.p)
        legacy = dict(self.p); del legacy["ownership_contract"]
        stale_journal = dict(j, plan_digest=s.digest(legacy))
        with self.assertRaisesRegex(s.SafetyError, "JOURNAL_BINDING"):
            s._offline_validate_journal(self.p, stale_journal)
        with self.assertRaises(s.SafetyError):
            s.validate_journal(self.p, stale_journal)
        with self.assertRaises(s.SafetyError):
            s._offline_validate_journal(legacy, stale_journal)

    def test_v1_r2a_multiplicity_impact_and_manifest_rejection(self):
        a, p = impact_binding_case()
        bad = copy.deepcopy(p)
        bad["resource_multiplicity"] = [dict(external_id="Q869-employee", identities=[])]
        aa = dict(a, manifest_digest=s.digest(bad))
        with self.assertRaisesRegex(s.SafetyError, "MULTIPLICITY_VIEW_MISMATCH"):
            s.validate_availability_manifest_binding(aa, bad)
        states = [{k: v for k, v in state.items() if k != "state_digest"}
                  for state in p["availability_impact"]["states"]]
        states[0]["resource_multiplicity"] = bad["resource_multiplicity"]
        with self.assertRaisesRegex(s.SafetyError, "MULTIPLICITY_VIEW_MISMATCH"):
            s.derive_availability_impact(p["week_start"], states)
        for scenario in ("B06", "B11", "C08"):
            r1 = managed_row("Resource", catalogue_resource_values(external_id="Q869-employee"))
            r2 = managed_row("Resource", catalogue_resource_values(id=catalogue_id(2), external_id="Q869-employee"))
            states = impact_state_path([("BASELINE", [r1, r2])], scenario=scenario)
            with self.subTest(scenario=scenario), self.assertRaisesRegex(s.SafetyError, "ALTERNATE_COLLISION"):
                s.derive_availability_impact(p["week_start"], states)
    
    def test_v1_r2a_sqlite_null_behavior_is_not_sqlserver_authority(self):
        import sqlite3
        # Minimal SQLite demonstration only; actual ORM inventory is checked separately.
        with sqlite3.connect(":memory:") as db:
            db.execute("CREATE TABLE example (id INTEGER PRIMARY KEY, legacy TEXT UNIQUE)")
            db.execute("INSERT INTO example VALUES (1, NULL)")
            db.execute("INSERT INTO example VALUES (2, NULL)")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM example").fetchone()[0], 2)
            db.execute("INSERT INTO example VALUES (3, 'Q869-run-01')")
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute("INSERT INTO example VALUES (4, 'Q869-run-01')")


class C08ScenarioCompilerTests(unittest.TestCase):
    WEEK = "2030-01-07"
    BOUNDARIES = {"C08-B0899": (899, [899]), "C08-B0900": (900, [900]),
                  "C08-B0901": (901, [900, 1]), "C08-B1802": (1802, [900, 900, 2])}
    SHAPES = {"C08-S-GLOBAL-EMPTY": "ACTIVE_GLOBAL_EMPTY_GROUP",
              "C08-S-MULTI-CLASS": "ACTIVE_MULTIPLE_CLASS_MEMBERSHIPS",
              "C08-S-OUT-OF-WEEK": "ACTIVE_OUT_OF_WEEK_HOLIDAY"}

    @classmethod
    def setUpClass(cls):
        cls.cases = {key: s.compile_c08_scenario_case(key, cls.WEEK)
                     for key in (*cls.BOUNDARIES, *cls.SHAPES)}

    def candidate(self, key):
        return copy.deepcopy(self.cases[key])

    def test_v2a_c08_each_boundary_and_complete_catalogue(self):
        for key, (count, chunks) in self.BOUNDARIES.items():
            with self.subTest(case=key):
                case = self.cases[key]
                ids = case["requested_rule_ids"]
                self.assertEqual(len(ids), count)
                self.assertEqual(len(set(ids)), count)
                self.assertEqual(case["batch_sizes"], chunks)
                groups = case["ordered_groups"]
                self.assertEqual([x["rule_id"] for x in groups], ids)
                self.assertEqual(groups[0]["class_codes"], ["Q869-C08-A", "Q869-C08-B"])
                self.assertTrue(all(x["class_codes"] == ["Q869-C08-A", "Q869-C08-B", "Q869-C08-Z"]
                                    for x in groups[1:]))
                full = case["catalogue_groups"]
                self.assertEqual(full[:-1], groups)
                self.assertEqual(len(full), count + 1)
                self.assertNotIn(full[-1]["rule_id"], ids)
                self.assertEqual(full[-1]["class_codes"], [])
                views = [x for x in case["impact"]["rule_applicability"] if x["active"]]
                self.assertEqual({x["identity"]["key"]["id"] for x in views},
                                 {x["rule_id"] for x in full})
                self.assertEqual(len(views), count + 1)
                self.assertEqual(sum(len(x["associations"]) for x in views), 3 * count - 1)
                self.assertEqual(case["impact"]["catalogue"], dict(mode="ALL_ACTIVE_RULES",
                    associations="COMPLETE", date_filter=None, resource_filter=None, class_filter=None))

    def test_v2a_c08_mandatory_shapes_and_intermediate_images(self):
        global_case = self.cases["C08-S-GLOBAL-EMPTY"]
        multi = self.cases["C08-S-MULTI-CLASS"]
        outside = self.cases["C08-S-OUT-OF-WEEK"]
        for case in (global_case, multi, outside):
            impact = case["impact"]
            active = [v for v in impact["rule_applicability"] if v["active"]]
            self.assertEqual(len(active), 1)
            self.assertTrue(all(not state["resource_multiplicity"] for state in impact["states"]))
            self.assertEqual(impact["states"][0]["rows"], [])
            self.assertEqual(impact["states"][-1]["rows"], [])
            self.assertEqual(impact["states"][0]["rule_presence"], impact["states"][-1]["rule_presence"])
            for state in impact["states"]:
                self.assertEqual(state["state_digest"], s.digest({k: v for k, v in state.items()
                                                               if k != "state_digest"}))
                for row in state["rows"]:
                    self.assertEqual(row["expected_row_digest"],
                                     s.managed_row_digest(row["identity"]["model"], row["values"]))
            self.assertTrue(all(set(state["identity"]) == {"stage", "ordinal"} for state in impact["states"]))
        self.assertEqual(global_case["ordered_groups"][0]["class_codes"], [])
        active = next(v for v in global_case["impact"]["rule_applicability"] if v["active"])
        self.assertEqual(active["selector"], {"kind": "ALL_RESOURCES"})
        self.assertEqual(active["associations"], [])
        self.assertEqual(multi["ordered_groups"][0]["class_codes"],
                         ["Q869-C08-A", "Q869-C08-B", "Q869-C08-Z"])
        self.assertEqual([t["operation"] for t in multi["impact"]["transitions"]],
            ["ADD_CONTEXT", "ADD_RULE", "ADD_MEMBERSHIP", "ACTIVATE_RULE",
             "DEACTIVATE_RULE", "REMOVE_MEMBERSHIP", "REMOVE_RULE", "REMOVE_CONTEXT"])
        self.assertEqual([t["operation"] for t in global_case["impact"]["transitions"]],
                         ["ADD_RULE", "ACTIVATE_RULE", "DEACTIVATE_RULE", "REMOVE_RULE"])
        self.assertEqual([r["start_date"] for r in outside["impact"]["regions"]], ["2030-01-23"])
        self.assertGreater(outside["impact"]["regions"][0]["start_date"], outside["impact"]["week_end"])

    def test_v2a_c08_complete_inventory_and_blocked_results(self):
        specs = s.c08_mandatory_case_specification()
        self.assertEqual({x["case_id"]: x["requested_boundary"] for x in specs if x["fixture_shape"] is None},
                         {key: n for key, (n, _) in self.BOUNDARIES.items()})
        self.assertEqual({x["case_id"]: x["fixture_shape"] for x in specs if x["requested_boundary"] is None},
                         self.SHAPES)
        # Complete validation re-compiles all seven cases; reversed case-list
        # order is harmless, whereas requested rule and group order are exact.
        results = s.validate_c08_scenario_cases(self.WEEK, list(reversed(list(self.cases.values()))))
        self.assertEqual([x["case_id"] for x in results], [x["case_id"] for x in specs])
        self.assertTrue(all(x["disposition"] == "BLOCKED" and x["physical_status"] == "NOT_RUN"
            and x["tier"] is None and x["reason"] == "C08_CASE_TO_TIER_AUTHORITY_UNSPECIFIED" for x in results))

    def test_v2a_c08_missing_duplicate_substituted_unexpected_cases(self):
        complete = list(self.cases.values())
        for key in self.cases:
            with self.subTest(missing=key), self.assertRaisesRegex(s.SafetyError, "C08_CASE_INVENTORY"):
                s.validate_c08_scenario_cases(self.WEEK, [c for c in complete if c["case_id"] != key])
        with self.assertRaisesRegex(s.SafetyError, "C08_CASE_INVENTORY"):
            s.validate_c08_scenario_cases(self.WEEK, complete + [complete[0]])
        unknown = dict(complete[-1], case_id="C08-UNEXPECTED")
        with self.assertRaisesRegex(s.SafetyError, "C08_CASE_INVENTORY"):
            s.validate_c08_scenario_cases(self.WEEK, complete[:-1] + [unknown])
        substitute = self.candidate("C08-S-MULTI-CLASS")
        substitute["case_id"] = "C08-S-OUT-OF-WEEK"
        with self.assertRaisesRegex(s.SafetyError, "C08_REQUEST_SCOPE_MISMATCH"):
            s.validate_c08_scenario_case(self.WEEK, substitute)

    def test_v2a_c08_tier_and_admission_cannot_be_invented(self):
        case = self.cases["C08-S-GLOBAL-EMPTY"]
        for tier in ("T0", "T2", "T4", "UNKNOWN", 899):
            with self.subTest(tier=tier), self.assertRaisesRegex(s.SafetyError, "C08_CASE_TIER_UNAUTHORIZED"):
                s.validate_c08_scenario_case(self.WEEK, dict(case, tier=tier))
        for patch_values in (dict(disposition="READY"), dict(physical_status="PASS"), dict(reason="APPROVED")):
            with self.subTest(patch=patch_values), self.assertRaisesRegex(s.SafetyError, "C08_CASE_NOT_AUTHORIZED"):
                s.validate_c08_scenario_case(self.WEEK, dict(case, **patch_values))
        raw = [{k: v for k, v in state.items() if k != "state_digest"} for state in case["impact"]["states"]]
        raw[0] = dict(raw[0], identity=dict(raw[0]["identity"], tier="T0"))
        with self.assertRaisesRegex(s.SafetyError, "INVALID_FIELDS"):
            s.derive_c08_offline_case_impact(self.WEEK, raw)
        with self.assertRaisesRegex(s.SafetyError, "INVALID_FIELDS"):
            s.validate_availability_impact(case["impact"])

    def test_v2a_c08_exact_order_membership_empty_group_and_catalogue(self):
        key = "C08-S-MULTI-CLASS"
        for members in (["Q869-C08-A", "Q869-C08-B"],
                        ["Q869-C08-A", "Q869-C08-B", "Q869-C08-Z", "Q869-C08-X"],
                        ["Q869-C08-A", "Q869-C08-B", "Q869-C08-X"],
                        ["Q869-C08-Z", "Q869-C08-A", "Q869-C08-B"]):
            bad = self.candidate(key)
            bad["ordered_groups"][0]["class_codes"] = members
            with self.subTest(members=members), self.assertRaisesRegex(s.SafetyError, "C08_ORDERED_GROUPS_MISMATCH"):
                s.validate_c08_scenario_case(self.WEEK, bad)
        bad = self.candidate("C08-S-GLOBAL-EMPTY")
        bad["ordered_groups"] = []
        with self.assertRaisesRegex(s.SafetyError, "C08_ORDERED_GROUPS_MISMATCH"):
            s.validate_c08_scenario_case(self.WEEK, bad)
        bad = self.candidate(key)
        bad["catalogue_groups"] = []
        with self.assertRaisesRegex(s.SafetyError, "C08_CATALOGUE_GROUPS_MISMATCH"):
            s.validate_c08_scenario_case(self.WEEK, bad)
        bad = self.candidate(key)
        bad["impact"]["catalogue"]["date_filter"] = self.WEEK
        with self.assertRaisesRegex(s.SafetyError, "C08_CATALOGUE_MISMATCH"):
            s.validate_c08_scenario_case(self.WEEK, bad)
        bad = self.candidate(key)
        bad["batch_sizes"] = [2]
        with self.assertRaisesRegex(s.SafetyError, "C08_BATCH_BOUNDARY_MISMATCH"):
            s.validate_c08_scenario_case(self.WEEK, bad)
        boundary = self.cases["C08-B0901"]
        # A complete active catalogue cannot substitute for the requested 901 IDs.
        bad = dict(boundary, requested_rule_ids=[g["rule_id"] for g in boundary["catalogue_groups"]])
        with self.assertRaisesRegex(s.SafetyError, "C08_REQUEST_SCOPE_MISMATCH"):
            s.validate_c08_scenario_case(self.WEEK, bad)
        with self.assertRaisesRegex(s.SafetyError, "C08_BATCH_BOUNDARY_MISMATCH"):
            s.validate_c08_scenario_case(self.WEEK, dict(boundary, batch_sizes=[901]))

    def test_v2a_c08_missing_images_row_digests_groups_and_transitions(self):
        key = "C08-S-MULTI-CLASS"
        bad = self.candidate(key)
        del bad["impact"]["states"][3]
        with self.assertRaisesRegex(s.SafetyError, "C08_REQUIRED_STATE_OR_IMAGE_MISMATCH"):
            s.validate_c08_scenario_case(self.WEEK, bad)
        bad = self.candidate(key)
        bad["impact"]["states"][4]["rows"][0]["expected_row_digest"] = "0" * 64
        with self.assertRaisesRegex(s.SafetyError, "C08_REQUIRED_STATE_OR_IMAGE_MISMATCH"):
            s.validate_c08_scenario_case(self.WEEK, bad)
        bad = self.candidate(key)
        bad["impact"]["states"][4]["association_groups"][0]["associations"].pop()
        with self.assertRaisesRegex(s.SafetyError, "C08_REQUIRED_STATE_OR_IMAGE_MISMATCH"):
            s.validate_c08_scenario_case(self.WEEK, bad)
        bad = self.candidate("C08-S-GLOBAL-EMPTY")
        bad["impact"]["states"][2]["association_groups"] = []
        with self.assertRaisesRegex(s.SafetyError, "C08_REQUIRED_STATE_OR_IMAGE_MISMATCH"):
            s.validate_c08_scenario_case(self.WEEK, bad)
        for mutate in (lambda ts: ts.pop(2), lambda ts: ts[2].update(operation="REMOVE_RULE"),
                       lambda ts: ts[2]["changes"][0].update(after_digest="0" * 64)):
            bad = self.candidate(key)
            mutate(bad["impact"]["transitions"])
            with self.assertRaisesRegex(s.SafetyError, "C08_REQUIRED_TRANSITION_MISMATCH"):
                s.validate_c08_scenario_case(self.WEEK, bad)
        bad = self.candidate("C08-S-OUT-OF-WEEK")
        bad["impact"]["regions"] = []
        with self.assertRaisesRegex(s.SafetyError, "C08_REGIONS_MISMATCH"):
            s.validate_c08_scenario_case(self.WEEK, bad)

    def test_v2a_c08_independently_built_candidate_and_self_consistent_omission(self):
        # Construct a candidate without using compiler-provided images or paths.
        rid = "86900000-0000-4000-8000-050000000001"
        identity = dict(model="ResourceAvailabilityRule", key=dict(id=rid))
        values = dict(id=rid, legacy_id=None, resource_id=None, availability_type="Jour férié",
            start_date=self.WEEK, end_date=self.WEEK, weekdays=None, start_time=None, end_time=None,
            note=None, created_at="2030-01-01T00:00:00Z", updated_at="2030-01-01T00:00:00Z")
        def rule(active):
            row_values = dict(values, active=active)
            return dict(identity=identity, values=row_values, alternate_keys=[], collision_keys=[],
                        references=[], expected_row_digest=s.managed_row_digest("ResourceAvailabilityRule", row_values))
        def path(entries):
            return [dict(identity=dict(stage=stage, ordinal=i), rows=rows, resource_multiplicity=[],
                rule_presence=[dict(identity=identity, present=bool(rows))],
                association_groups=[dict(rule=identity, associations=[])] if rows else [])
                for i, (stage, rows) in enumerate(entries)]
        inactive, active = rule(False), rule(True)
        group = dict(rule_id=rid, class_codes=[])
        candidate = dict(case_id="C08-S-GLOBAL-EMPTY", tier=None, disposition="BLOCKED",
            reason="C08_CASE_TO_TIER_AUTHORITY_UNSPECIFIED", physical_status="NOT_RUN",
            requested_rule_ids=[rid], batch_sizes=[1], ordered_groups=[group], catalogue_groups=[group],
            impact=s.derive_c08_offline_case_impact(self.WEEK, path([
                ("BASELINE", []), ("SETUP", [inactive]), ("SETUP", [active]),
                ("CLEANUP", [inactive]), ("CLEANUP", [])])))
        self.assertEqual(s.validate_c08_scenario_case(self.WEEK, candidate)["disposition"], "BLOCKED")
        # This graph has complete canonical presence, associations and edges for
        # its supplied images, but never activates the required global holiday.
        candidate["impact"] = s.derive_c08_offline_case_impact(self.WEEK, path([
            ("BASELINE", []), ("SETUP", [inactive]), ("CLEANUP", [])]))
        self.assertEqual(candidate["impact"]["regions"], [])
        with self.assertRaisesRegex(s.SafetyError, "C08_REQUIRED_STATE_OR_IMAGE_MISMATCH"):
            s.validate_c08_scenario_case(self.WEEK, candidate)
        self.assertEqual(s.derive_c08_offline_case_impact(self.WEEK, path([
            ("BASELINE", []), ("SETUP", [inactive]), ("CLEANUP", [])])), candidate["impact"])

    def test_v2a_c08_existing_binding_cannot_substitute_for_case_inventory(self):
        # Historical self-derived fixture requirements can only return BLOCKED.
        # A matching graph and its old proposed paths are not case completeness.
        a, p = impact_binding_case(global_rule=True)
        s.validate_availability_manifest_binding(a, p)
        results = s.validate_availability_scenario_requirements(p["availability_impact"],
                                                                 p["scenario_requirements"], a["approval_ref"])
        self.assertEqual(results[0]["disposition"], "BLOCKED")
        self.assertIn("ACTIVE_MULTIPLE_CLASS_MEMBERSHIPS", results[0]["missing_known_shapes"])
        with self.assertRaisesRegex(s.SafetyError, "C08_CASE_INVENTORY"):
            s.validate_c08_scenario_cases(self.WEEK, [self.cases["C08-S-GLOBAL-EMPTY"]])
        stale = copy.deepcopy(p)
        stale["scenario_requirements"]["paths"][0]["required_states"].pop()
        with self.assertRaisesRegex(s.SafetyError, "PLAN_DIGEST_MISMATCH"):
            s.validate_availability_manifest_binding(a, stale)
        rebound = dict(a, manifest_digest=s.digest(stale))
        with self.assertRaisesRegex(s.SafetyError, "SCENARIO_REQUIREMENTS_APPROVAL_MISMATCH"):
            s.validate_availability_manifest_binding(rebound, stale)
        rebound["scenario_requirements"] = copy.deepcopy(stale["scenario_requirements"])
        with self.assertRaisesRegex(s.SafetyError, "REQUIRED_STATE_OR_IMAGE_MISMATCH"):
            s.validate_availability_manifest_binding(rebound, stale)
        bad = copy.deepcopy(p)
        bad["availability_impact"] = self.cases["C08-S-GLOBAL-EMPTY"]["impact"]
        rebound = dict(a, manifest_digest=s.digest(bad), availability_impact=bad["availability_impact"])
        with self.assertRaisesRegex(s.SafetyError, "INVALID_FIELDS"):
            s.validate_availability_manifest_binding(rebound, bad)
        with self.assertRaises(s.SafetyError):
            s.validate_plan(a, p)


class B06B11ScenarioCompilerTests(unittest.TestCase):
    MATRIX = {
        "B06_LOCAL_INACTIVE": ["B06-LOCAL-INACTIVE"],
        "B06_ERP_INACTIVE": ["B06-ERP-INACTIVE"],
        "B06_ACTIVE_NONMEMBER": ["B06-ACTIVE-NONMEMBER"],
        "B06_DELIVERY_CONTROLS": ["B06-CONTACT-VALID-RESOURCE-VALID", "B06-CONTACT-MISSING-RESOURCE-VALID",
            "B06-CONTACT-VALID-RESOURCE-MISSING", "B06-CONTACT-MISSING-RESOURCE-MISSING",
            "B06-NONAUTHORITATIVE-NAMESPACE"],
        "B11_ORDINARY_OVERLAP": ["B11-ORDINARY-OVERLAP"],
        "B11_AMBIGUOUS_OVERLAP": ["B11-AMBIGUOUS-OVERLAP"],
        "B11_ORDINARY_DISJOINT": ["B11-ORDINARY-DISJOINT"],
        "B11_AMBIGUOUS_DISJOINT": ["B11-AMBIGUOUS-DISJOINT"],
        "B11_OBSERVATION_FAULTS": ["B11-CONTRADICTORY-OBSERVATION", "B11-INCOMPLETE-OBSERVATION",
                                   "B11-BRIDGING-OBSERVATION"],
        "DOMAIN_DUPLICATE_RESOURCE": ["B-DOMAIN-DUPLICATE-RESOURCE"],
    }

    @classmethod
    def setUpClass(cls):
        cls.cases = {key: s.compile_b06_b11_scenario_case(key) for keys in cls.MATRIX.values() for key in keys}

    def candidate(self, key):
        return copy.deepcopy(self.cases[key])

    def row(self, case, model, slot):
        return next(row for row in case["fixture"]["states"][2]["rows"]
                    if row["identity"]["model"] == model and row["values"]["id"].endswith(f"{slot:010d}"))

    def members(self, case):
        return {row["values"]["resource_id"] for row in case["fixture"]["states"][2]["rows"]
                if row["identity"]["model"] == "ResourceCompetency"}

    def test_v2b1_complete_matrix_and_distinct_variants(self):
        specs = s.b06_b11_mandatory_case_specification()
        actual = {}
        for spec in specs:
            actual.setdefault(spec["matrix_row"], []).append(spec["case_id"])
            self.assertEqual(spec["obligation_source"], "RUNBOOK_B06_B11_MANDATORY_ACCEPTANCE_MATRIX")
            self.assertTrue(spec["obligations"])
        self.assertEqual(actual, self.MATRIX)
        self.assertEqual(len(specs), 16)
        results = s.validate_b06_b11_scenario_cases(list(reversed(list(self.cases.values()))))
        self.assertEqual([x["case_id"] for x in results], list(self.cases))
        self.assertEqual([x["evidence_class"] for x in results].count("SCHEMA_COMPATIBLE_SYNTHETIC"), 12)
        self.assertEqual([x["evidence_class"] for x in results].count("FAULT_INJECTION"), 3)
        self.assertEqual([x["evidence_class"] for x in results].count("DOMAIN_ONLY"), 1)
        self.assertTrue(all(x["tier"] is None and x["disposition"] == "BLOCKED" and
            x["physical_status"] == "NOT_RUN" and x["reason"] == "B06_B11_CASE_TO_TIER_AUTHORITY_UNSPECIFIED"
            for x in results))

    def test_v2b1_missing_duplicate_substituted_and_unexpected_cases(self):
        complete = list(self.cases.values())
        for key in self.cases:
            with self.subTest(missing=key), self.assertRaisesRegex(s.SafetyError, "B_IDENTITY_CASE_INVENTORY"):
                s.validate_b06_b11_scenario_cases([c for c in complete if c["case_id"] != key])
        with self.assertRaisesRegex(s.SafetyError, "B_IDENTITY_CASE_INVENTORY"):
            s.validate_b06_b11_scenario_cases(complete + [complete[0]])
        with self.assertRaisesRegex(s.SafetyError, "B_IDENTITY_CASE_INVENTORY"):
            s.validate_b06_b11_scenario_cases(complete[:-1] + [dict(complete[-1], case_id="B-UNKNOWN")])
        substitute = dict(complete[1], case_id=complete[0]["case_id"])
        with self.assertRaisesRegex(s.SafetyError, "B_IDENTITY_SPECIFICATION_MISMATCH"):
            s.validate_b06_b11_scenario_cases([substitute] + complete[1:])
        with self.assertRaisesRegex(s.SafetyError, "B_IDENTITY_SPECIFICATION_MISMATCH"):
            s.validate_b06_b11_scenario_case(dict(complete[0], obligations=[]))
        bad = dict(complete[0], fixture=complete[1]["fixture"])
        with self.assertRaisesRegex(s.SafetyError, "B_IDENTITY_READ_INPUT_MISMATCH"):
            s.validate_b06_b11_scenario_case(bad)

    def test_v2b1_distinct_physical_bridge_and_competitor_eligibility_inputs(self):
        for key, flags, member in (("B06-LOCAL-INACTIVE", (False, True), True),
            ("B06-ERP-INACTIVE", (True, False), True), ("B06-ACTIVE-NONMEMBER", (True, True), False)):
            with self.subTest(case=key):
                case = self.cases[key]
                a, b = (self.row(case, "Resource", i) for i in (1, 2))
                u, c, p = (self.row(case, model, slot) for model, slot in
                           (("AppUser", 4), ("BusinessContact", 3), ("Project", 5)))
                av, bv, uv, cv, pv = (r["values"] for r in (a, b, u, c, p))
                self.assertNotEqual(av["external_id"], bv["external_id"])
                self.assertEqual((bv["active"], bv["erp_active"]), flags)
                self.assertEqual((av["active"], av["erp_active"]), (True, True))
                self.assertIn(av["id"], self.members(case))
                self.assertEqual(bv["id"] in self.members(case), member)
                self.assertEqual(uv["employee_external_id"], av["external_id"])
                self.assertEqual(uv["business_contact_id"], cv["id"])
                self.assertEqual((cv["external_system"], cv["external_entity"], cv["external_id"]),
                                 ("RESOURCEPLANNER", "EMPLOYEE", bv["external_id"]))
                self.assertEqual(pv["project_manager_external_id"], av["external_id"])
                self.assertEqual(u["references"], [ref("business_contact_id", c)])
                for row in (a, b):
                    self.assertEqual(row["alternate_keys"], [{"external_id": row["values"]["external_id"]}])
                    self.assertEqual(row["collision_keys"], [])
                self.assertEqual(case["fixture"]["read_inputs"]["erp_principals"],
                    [{"project_id": pv["id"], "employee_external_id": av["external_id"]}])
                self.assertTrue({"RETAIN_COMPETITOR_IN_CLOSURE", "AMBIGUITY_RETAINED",
                    "NO_UNSUPPORTED_CROSS_ROOT_EQUIVALENCE", "COMPETITOR_EXCLUDED_FROM_ELIGIBILITY"}
                    <= set(case["obligations"]))

    def test_v2b1_delivery_controls_and_missing_address_obligations(self):
        for manager in ("VALID", "MISSING"):
            for resource in ("VALID", "MISSING"):
                key = f"B06-CONTACT-{manager}-RESOURCE-{resource}"
                with self.subTest(case=key):
                    case = self.cases[key]
                    a, c = (self.row(case, model, slot)["values"] for model, slot in (("Resource", 1), ("BusinessContact", 3)))
                    self.assertEqual(c["email"] is None, manager == "MISSING")
                    self.assertEqual(a["email"] is None, resource == "MISSING")
                    self.assertIn(a["id"], self.members(case))
                    obligations = set(case["obligations"])
                    self.assertTrue({"NO_UNPROVEN_RESOURCE_FALLBACK", "NO_MANDATORY_FULFILLMENT_FROM_AMBIGUITY"} <= obligations)
                    self.assertIn("VALID_INDEPENDENT_MANAGER_CONTACT_USABLE" if manager == "VALID" else
                                  "MANAGER_NOT_DELIVERABLE_WITHOUT_PROVEN_ADDRESS", obligations)
                    self.assertEqual("MANDATORY_MISSING_ADDRESS_BLOCKER" in obligations, resource == "MISSING")
        case = self.cases["B06-NONAUTHORITATIVE-NAMESPACE"]
        c, b = (self.row(case, model, slot)["values"] for model, slot in (("BusinessContact", 3), ("Resource", 2)))
        self.assertEqual((c["external_system"], c["external_entity"], c["external_id"]),
                         ("ACUMATICA", "EMPLOYEE", b["external_id"]))
        self.assertNotIn(b["id"], self.members(case))
        self.assertTrue({"NO_NONAUTHORITATIVE_EMPLOYEE_LINK", "CLOSURE_ONLY_BY_CANONICAL_RULES"} <= set(case["obligations"]))
        self.assertNotIn("AMBIGUITY_RETAINED", case["obligations"])

    def test_v2b1_overlap_disjoint_and_current_preservation_obligations(self):
        for variant in ("ORDINARY-OVERLAP", "AMBIGUOUS-OVERLAP", "ORDINARY-DISJOINT", "AMBIGUOUS-DISJOINT"):
            with self.subTest(variant=variant):
                case = self.cases["B11-" + variant]
                inputs = case["fixture"]["read_inputs"]
                disjoint = variant.endswith("DISJOINT")
                ambiguous = variant.startswith("AMBIGUOUS")
                offset = 10 if disjoint else 0
                u, c, a = (self.row(case, model, offset + slot)["values"] for model, slot in
                           (("AppUser", 4), ("BusinessContact", 3), ("Resource", 1)))
                self.assertEqual(u["business_contact_id"], c["id"])
                self.assertEqual(u["employee_external_id"], a["external_id"])
                self.assertEqual(inputs["generator"]["local_user_id"], u["id"])
                self.assertEqual((inputs["generator"]["issuer"], inputs["generator"]["subject"]), (u["issuer"], u["subject"]))
                self.assertNotEqual(inputs["generator"]["email"], u["email"])
                self.assertEqual(inputs["generator"]["roles"], [])
                current_project = self.row(case, "Project", 5)["values"]
                self.assertEqual(inputs["current_project_ids"], [current_project["id"]])
                self.assertEqual(inputs["erp_principals"], [{"project_id": current_project["id"],
                    "employee_external_id": current_project["project_manager_external_id"]}])
                obligations = set(case["obligations"])
                self.assertTrue({"CURRENT_FACTS_UNCHANGED", "CURRENT_INDEX_UNCHANGED", "P5_UNCHANGED"} <= obligations)
                if disjoint:
                    separate_project = self.row(case, "Project", 15)["values"]
                    self.assertEqual(inputs["excluded_project_ids"], [separate_project["id"]])
                    self.assertEqual(separate_project["project_manager_external_id"], a["external_id"])
                    self.assertNotIn(a["id"], self.members(case))
                    self.assertTrue({"EXACT_DISJOINT_CLOSURE", "COMPOSITION_ONLY_EVIDENCE"} <= obligations)
                else:
                    self.assertEqual(inputs["excluded_project_ids"], [])
                    self.assertTrue({"COMPLETE_COMPONENT_CORROBORATION", "NO_COMPOSITION_EXTENSION"} <= obligations)
                if ambiguous:
                    b = self.row(case, "Resource", offset + 2)["values"]
                    self.assertNotEqual(a["external_id"], b["external_id"])
                    self.assertEqual(c["external_id"], b["external_id"])
                    self.assertIn("NO_UNSUPPORTED_CROSS_ROOT_EQUIVALENCE", obligations)
                    if disjoint:
                        self.assertFalse(b["active"])
                        self.assertNotIn(b["id"], self.members(case))
                        self.assertIn("AUTHENTICATED_ADDRESS_AUTHORITY", obligations)
                else:
                    self.assertEqual(c["external_id"], a["external_id"])
                    self.assertIn("ORDINARY_COMPONENT", obligations)
                    if not disjoint:
                        self.assertTrue({"IDENTITY_DEDUPLICATION", "TO_PRIORITY"} <= obligations)

    def test_v2b1_fault_observations_and_domain_only_duplicate(self):
        for variant in ("CONTRADICTORY", "INCOMPLETE", "BRIDGING"):
            case = self.cases[f"B11-{variant}-OBSERVATION"]
            fault = case["fault"]
            self.assertEqual(case["evidence_class"], "FAULT_INJECTION")
            self.assertEqual(fault["operation"], variant)
            self.assertEqual(fault["boundary"], "communication_generator_capture.read_recipient_identity_evidence")
            self.assertFalse(fault["persisted_mutation"])
            self.assertIsNone(case["domain_input"])
            self.assertTrue({"REJECT_WITHOUT_RESULT", "NO_REPAIR", "NO_WIDENING_CURRENT_AUTHORITY", "VERIFY_RELEASE"} <= set(case["obligations"]))
            self.assertEqual(case["fixture"]["transitions"][3]["operation"], "INJECT_GENERATOR_OBSERVATION")
            self.assertEqual(case["fixture"]["transitions"][3]["changes"], [])
            obs = fault["observation"]
            if variant == "CONTRADICTORY":
                self.assertIsNone(obs["users"][0]["business_contact_id"])
                self.assertIsNotNone(self.row(case, "AppUser", 4)["values"]["business_contact_id"])
            elif variant == "INCOMPLETE":
                self.assertEqual(obs["contacts"], [])
                self.assertIsNotNone(self.row(case, "BusinessContact", 3))
            else:
                self.assertEqual([u["user_id"] for u in obs["users"]],
                                 [self.row(case, "AppUser", slot)["values"]["id"] for slot in (4, 14)])
        domain = self.cases["B-DOMAIN-DUPLICATE-RESOURCE"]
        self.assertEqual(domain["evidence_class"], "DOMAIN_ONLY")
        self.assertIsNone(domain["fixture"])
        self.assertIsNone(domain["fault"])
        self.assertIsNone(domain["scenario"])
        a, b = domain["domain_input"]["resources"]
        self.assertNotEqual(a["resource_id"], b["resource_id"])
        self.assertEqual(a["employee_external_id"], b["employee_external_id"])
        rows = [managed_row("Resource", catalogue_resource_values(id=f["resource_id"],
            external_id=f["employee_external_id"])) for f in (a, b)]
        with self.assertRaisesRegex(s.SafetyError, "ALTERNATE_COLLISION"):
            s.reconcile_managed_graph(rows)
        with self.assertRaisesRegex(s.SafetyError, "B_IDENTITY_EVIDENCE_MISMATCH"):
            s.validate_b06_b11_scenario_case(dict(domain, fixture=self.cases["B06-LOCAL-INACTIVE"]["fixture"]))
        fault = self.candidate("B11-CONTRADICTORY-OBSERVATION")
        fault["fault"] = None
        with self.assertRaisesRegex(s.SafetyError, "B_IDENTITY_EVIDENCE_MISMATCH"):
            s.validate_b06_b11_scenario_case(fault)
        fault = self.candidate("B11-INCOMPLETE-OBSERVATION")
        fault["evidence_class"] = "SCHEMA_COMPATIBLE_SYNTHETIC"
        with self.assertRaisesRegex(s.SafetyError, "B_IDENTITY_SPECIFICATION_MISMATCH"):
            s.validate_b06_b11_scenario_case(fault)

    def test_v2b1_r1_bridging_connects_and_widens_current_component(self):
        # Use the unchanged canonical graph, not the case compiler as an oracle.
        # Components (including ambiguous members), not aliases or root counts,
        # distinguish a connected bridge from unrelated over-return.
        from app.domain.communication_recipient_identity import (
            AuthenticatedPrincipalIdentityFact, ContactIdentityFact, ERPPrincipalIdentityFact,
            RecipientIdentity, ResourceIdentityFact, UserIdentityFact, build_recipient_identity_index,
        )

        case = self.cases["B11-BRIDGING-OBSERVATION"]
        fixture = case["fixture"]

        def root_id(slot):
            return f"86910000-0000-4000-8000-15{slot:010d}"

        current_key, generator_key = "Q869-B15-00-A", "Q869-B15-10-A"
        self.assertNotEqual(current_key, generator_key)
        persisted = dict(resources=[], contacts=[], users=[])
        for offset, employee in ((0, current_key), (10, generator_key)):
            resource, contact, user = (self.row(case, model, offset + slot) for model, slot in
                                       (("Resource", 1), ("BusinessContact", 3), ("AppUser", 4)))
            rv, cv, uv = (row["values"] for row in (resource, contact, user))
            self.assertEqual((rv["id"], rv["external_id"]), (root_id(offset + 1), employee))
            self.assertEqual((cv["id"], cv["external_system"], cv["external_entity"], cv["external_id"]),
                             (root_id(offset + 3), "RESOURCEPLANNER", "EMPLOYEE", employee))
            self.assertEqual((uv["id"], uv["employee_external_id"], uv["business_contact_id"]),
                             (root_id(offset + 4), employee, root_id(offset + 3)))
            self.assertEqual(user["references"], [ref("business_contact_id", contact)])
            persisted["resources"].append(dict(resource_id=root_id(offset + 1), employee_external_id=employee))
            persisted["contacts"].append(dict(contact_id=root_id(offset + 3), external_system="RESOURCEPLANNER",
                                              external_entity="EMPLOYEE", external_id=employee))
            persisted["users"].append(dict(user_id=root_id(offset + 4), employee_external_id=employee,
                                           business_contact_id=root_id(offset + 3)))
        self.assertEqual({(r["identity"]["model"], r["values"]["id"]) for r in fixture["states"][2]["rows"]
                          if r["identity"]["model"] in ("Resource", "BusinessContact", "AppUser")},
                         {(model, root_id(offset + slot)) for offset in (0, 10) for model, slot in
                          (("Resource", 1), ("BusinessContact", 3), ("AppUser", 4))})
        inputs = fixture["read_inputs"]
        self.assertEqual(inputs["current_project_ids"], [root_id(5)])
        self.assertEqual(inputs["excluded_project_ids"], [root_id(15)])
        self.assertEqual(inputs["erp_principals"], [dict(project_id=root_id(5), employee_external_id=current_key)])
        principal = inputs["generator"]
        self.assertEqual((principal["local_user_id"], principal["employee_external_id"],
                          principal["issuer"], principal["subject"]),
                         (root_id(14), generator_key, "Q869-B15-10-issuer", "Q869-B15-10-subject"))
        erp = ERPPrincipalIdentityFact(root_id(5), current_key)
        auth = AuthenticatedPrincipalIdentityFact("Q869-B15-10-issuer", "Q869-B15-10-subject", root_id(14))

        def graph(facts, **authority):
            return build_recipient_identity_index(
                (ResourceIdentityFact(**row) for row in facts["resources"]),
                (ContactIdentityFact(**row) for row in facts["contacts"]),
                (UserIdentityFact(**row) for row in facts["users"]), **authority)

        current = frozenset(RecipientIdentity(kind, root_id(slot)) for kind, slot in
                            (("RESOURCE", 1), ("CONTACT", 3), ("USER", 4)))
        generator = frozenset(RecipientIdentity(kind, root_id(slot)) for kind, slot in
                              (("RESOURCE", 11), ("CONTACT", 13), ("USER", 14)))
        current_root = RecipientIdentity("USER", root_id(4))
        generator_root = RecipientIdentity("USER", root_id(14))
        current_index = graph({kind: rows[:1] for kind, rows in persisted.items()}, erp_principals=(erp,))
        generator_index = graph({kind: rows[1:] for kind, rows in persisted.items()}, authenticated_principals=(auth,))
        current_authority = current | {erp.identity}
        generator_authority = generator | {auth.identity}
        self.assertEqual(current_index.components[current_root], current_authority)
        self.assertEqual(generator_index.components[generator_root], generator_authority)
        self.assertTrue(current_authority.isdisjoint(generator_authority))
        self.assertFalse(current_index.ambiguous | generator_index.ambiguous)

        observed = case["fault"]["observation"]
        expected = copy.deepcopy(persisted)
        expected["contacts"][1]["external_id"] = current_key
        self.assertEqual(observed, expected)
        self.assertEqual(observed["users"][1], persisted["users"][1])  # direct corroboration
        self.assertEqual(observed["contacts"][1]["contact_id"], observed["users"][1]["business_contact_id"])
        self.assertEqual(ContactIdentityFact(**observed["contacts"][1]).employee_external_id, current_key)
        widened = current | generator
        observed_index = graph(observed)
        self.assertEqual(observed_index.components[generator_root], widened)
        self.assertEqual(observed_index.components[current_root], widened)
        self.assertEqual(observed_index.ambiguous, widened)

        def bridges(index):
            return (current_authority < index.components[current_root] and
                    index.components[current_root] == index.components[generator_root] ==
                    current_authority | generator_authority)

        injected = graph(observed, erp_principals=(erp,), authenticated_principals=(auth,))
        self.assertTrue(bridges(injected))
        self.assertEqual(injected.ambiguous, current_authority | generator_authority)
        self.assertFalse(injected.equivalent(current_root, generator_root))
        # Same roots, same user facts, but no connecting edge: the previous
        # faulty mandatory representation is only disconnected over-return.
        disconnected = graph(persisted, erp_principals=(erp,), authenticated_principals=(auth,))
        self.assertEqual(set(disconnected.components), set(injected.components))
        self.assertEqual(disconnected.components[current_root], current_authority)
        self.assertEqual(disconnected.components[generator_root], generator_authority)
        self.assertFalse(disconnected.ambiguous)
        self.assertFalse(bridges(disconnected))
        old_case = self.candidate(case["case_id"])
        old_case["fault"]["observation"] = persisted
        self.assertEqual(old_case["fixture"], fixture)
        with self.assertRaisesRegex(s.SafetyError, "B_IDENTITY_EVIDENCE_MISMATCH"):
            s.validate_b06_b11_scenario_case(old_case)
        # No changed persisted image or physical reference at either read edge.
        for i in (2, 3):
            self.assertEqual(fixture["transitions"][i]["changes"], [])
            self.assertEqual(fixture["states"][i]["rows"], fixture["states"][i + 1]["rows"])
        self.assertEqual(s.validate_b06_b11_scenario_case(case)["physical_status"], "NOT_RUN")

    def test_v2b1_exact_path_images_and_read_only_edges(self):
        for case in self.cases.values():
            if case["fixture"] is None:
                continue
            with self.subTest(case=case["case_id"]):
                states, edges = case["fixture"]["states"], case["fixture"]["transitions"]
                ops = ["ADD_ROOTS", "ADD_DEPENDENTS", "CURRENT_ACQUISITION"]
                if case["scenario"] == "B11":
                    ops.append("INJECT_GENERATOR_OBSERVATION" if case["fault"] else "GENERATOR_CAPTURE")
                self.assertEqual([edge["operation"] for edge in edges], ops + ["REMOVE_DEPENDENTS", "REMOVE_ROOTS"])
                self.assertEqual(states[0]["rows"], [])
                self.assertEqual(states[-1]["rows"], [])
                self.assertEqual(states[1]["rows"], states[-2]["rows"])
                for n, state in enumerate(states):
                    self.assertEqual(state["identity"]["ordinal"], n)
                    self.assertEqual(state["identity"]["case_id"], case["case_id"])
                    self.assertEqual(state["resource_multiplicity"], [])
                    self.assertEqual(state["state_digest"], s.digest({k: v for k, v in state.items() if k != "state_digest"}))
                    if state["rows"]:
                        s.reconcile_managed_graph(state["rows"])
                    for row in state["rows"]:
                        self.assertEqual(row["expected_row_digest"], s.managed_row_digest(row["identity"]["model"], row["values"]))
                for n, edge in enumerate(edges):
                    self.assertEqual((edge["before_digest"], edge["after_digest"]),
                                     (states[n]["state_digest"], states[n+1]["state_digest"]))
                    if edge["operation"] in ("CURRENT_ACQUISITION", "GENERATOR_CAPTURE", "INJECT_GENERATOR_OBSERVATION"):
                        self.assertEqual(edge["changes"], [])
                        self.assertEqual(states[n]["rows"], states[n+1]["rows"])
                    else:
                        self.assertTrue(edge["changes"])
                        self.assertTrue(all((c["before_digest"] is None) != (c["after_digest"] is None) for c in edge["changes"]))

    def test_v2b1_missing_and_altered_images_references_and_transitions(self):
        key = "B06-ACTIVE-NONMEMBER"
        for model in ("Resource", "AppUser", "BusinessContact", "Project", "ResourceCompetency"):
            case = self.candidate(key)
            rows = case["fixture"]["states"][2]["rows"]
            rows.remove(next(r for r in rows if r["identity"]["model"] == model))
            with self.subTest(model=model), self.assertRaisesRegex(s.SafetyError, "B_IDENTITY_REQUIRED_IMAGE_MISMATCH"):
                s.validate_b06_b11_scenario_case(case)
        for model, field in (("Resource", "external_id"), ("AppUser", "business_contact_id"),
                             ("BusinessContact", "external_id"), ("Project", "project_manager_external_id")):
            case = self.candidate(key)
            row = next(r for r in case["fixture"]["states"][2]["rows"] if r["identity"]["model"] == model)
            row["values"][field] = None
            with self.subTest(field=field), self.assertRaisesRegex(s.SafetyError, "B_IDENTITY_REQUIRED_IMAGE_MISMATCH"):
                s.validate_b06_b11_scenario_case(case)
        for change in (lambda f: f["states"].pop(1), lambda f: f["states"][2]["rows"][0].update(expected_row_digest="0"*64),
                       lambda f: f["states"][2].update(resource_multiplicity=[{"external_id": "Q869-duplicate"}]),
                       lambda f: next(r for r in f["states"][2]["rows"] if r["identity"]["model"] == "AppUser")["references"].clear()):
            case = self.candidate(key)
            change(case["fixture"])
            with self.assertRaisesRegex(s.SafetyError, "B_IDENTITY_REQUIRED_IMAGE_MISMATCH"):
                s.validate_b06_b11_scenario_case(case)
        for change in (lambda t: t.pop(0), lambda t: t[2].update(operation="WRITER"),
                       lambda t: t[0]["changes"][0].update(after_digest="0"*64)):
            case = self.candidate(key)
            change(case["fixture"]["transitions"])
            with self.assertRaisesRegex(s.SafetyError, "B_IDENTITY_TRANSITION_MISMATCH"):
                s.validate_b06_b11_scenario_case(case)
        case = self.candidate(key)
        case["fixture"]["read_inputs"]["erp_principals"] = []
        with self.assertRaisesRegex(s.SafetyError, "B_IDENTITY_READ_INPUT_MISMATCH"):
            s.validate_b06_b11_scenario_case(case)

    def test_v2b1_independent_positive_and_self_consistent_missing_competitor(self):
        # Build a complete case independently, using only accepted row/hash helpers.
        # The same path with competitor B omitted remains structurally valid but
        # cannot satisfy independent mandatory closure input completeness.
        stamp = "2030-01-01T00:00:00Z"
        pfx = "Q869-B03-00"
        def uid(slot):
            return f"86910000-0000-4000-8000-03{slot:010d}"
        def resource(slot, key):
            return managed_row("Resource", catalogue_resource_values(id=uid(slot), external_id=key, name=key,
                email=key+"@example.invalid", active=True, erp_active=True, created_at=stamp, updated_at=stamp))
        a, b = resource(1, pfx+"-A"), resource(2, pfx+"-B")
        c = managed_row("BusinessContact", contact_values(id=uid(3), display_name=pfx+"-contact",
            email=pfx+"-manager" + "@example.invalid", external_system="RESOURCEPLANNER", external_entity="EMPLOYEE",
            external_id=pfx+"-B", created_at=stamp, updated_at=stamp))
        u = managed_row("AppUser", user_values(id=uid(4), issuer=pfx+"-issuer", subject=pfx+"-subject",
            display_name=pfx+"-user", email=pfx+"-local" + "@example.invalid", employee_external_id=pfx+"-A",
            business_contact_id=uid(3), created_at=stamp, updated_at=stamp), [ref("business_contact_id", c)])
        p = managed_row("Project", dict(project_values(), id=uid(5), number=pfx+"-project", name=pfx+"-project",
            project_manager_external_id=pfx+"-A", created_at=stamp, updated_at=stamp))
        k = managed_row("Competency", dict(id=uid(90), name="Q869-B03-bound-competency", description=None,
            active=True, sort_order=0, resource_class_code=None, resource_class_version=1, created_at=stamp, updated_at=stamp))
        membership = managed_row("ResourceCompetency", dict(resource_id=uid(1), competency_id=uid(90)),
                                 [ref("resource_id", a), ref("competency_id", k)])
        def build(include_b):
            roots = [a, c, p, k] + ([b] if include_b else [])
            full = roots + [u, membership]
            rows_by_stage = [[], roots, full, full, roots, []]
            stages = ["BASELINE", "SETUP", "SETUP", "READ", "CLEANUP", "CLEANUP"]
            operations = ["ADD_ROOTS", "ADD_DEPENDENTS", "CURRENT_ACQUISITION", "REMOVE_DEPENDENTS", "REMOVE_ROOTS"]
            states, edges = [], []
            for ordinal, rows in enumerate(rows_by_stage):
                if rows:
                    s.reconcile_managed_graph(rows)
                state = dict(identity=dict(case_id="B06-ACTIVE-NONMEMBER", stage=stages[ordinal], ordinal=ordinal),
                    rows=sorted(rows, key=lambda r: s.row_key(r["identity"])), resource_multiplicity=[])
                state["state_digest"] = s.digest(state)
                states.append(state)
            for n, op in enumerate(operations):
                before = {s.row_key(r["identity"]): r for r in states[n]["rows"]}
                after = {s.row_key(r["identity"]): r for r in states[n+1]["rows"]}
                changes = [dict(identity=(before.get(key) or after[key])["identity"],
                    before_digest=before[key]["expected_row_digest"] if key in before else None,
                    after_digest=after[key]["expected_row_digest"] if key in after else None)
                    for key in sorted(before.keys() ^ after.keys())]
                edges.append(dict(operation=op, before_digest=states[n]["state_digest"],
                                  after_digest=states[n+1]["state_digest"], changes=changes))
            return dict(case_id="B06-ACTIVE-NONMEMBER", matrix_row="B06_ACTIVE_NONMEMBER", scenario="B06",
                variant="ACTIVE_NONMEMBER", evidence_class="SCHEMA_COMPATIBLE_SYNTHETIC",
                obligation_source="RUNBOOK_B06_B11_MANDATORY_ACCEPTANCE_MATRIX",
                obligations=["COMPLETE_IDENTITY_CLOSURE", "EXACT_ERP_PRINCIPAL", "RETAIN_COMPETITOR_IN_CLOSURE",
                    "AMBIGUITY_RETAINED", "NO_UNSUPPORTED_CROSS_ROOT_EQUIVALENCE", "NO_UNPROVEN_RESOURCE_FALLBACK",
                    "NO_MANDATORY_FULFILLMENT_FROM_AMBIGUITY", "COMPETITOR_EXCLUDED_FROM_ELIGIBILITY"],
                tier=None, disposition="BLOCKED", physical_status="NOT_RUN", reason="B06_B11_CASE_TO_TIER_AUTHORITY_UNSPECIFIED",
                fault=None, domain_input=None, fixture=dict(states=states, transitions=edges,
                    read_inputs=dict(scope="IDENTITY_SLICE_ONLY", current_project_ids=[uid(5)],
                        erp_principals=[dict(project_id=uid(5), employee_external_id=pfx+"-A")],
                        bound_competency_id=uid(90), generator=None, excluded_project_ids=[])))
        self.assertEqual(s.validate_b06_b11_scenario_case(build(True))["disposition"], "BLOCKED")
        incomplete = build(False)
        with self.assertRaisesRegex(s.SafetyError, "B_IDENTITY_REQUIRED_IMAGE_MISMATCH"):
            s.validate_b06_b11_scenario_case(incomplete)
        # Even self-confirming expectations cannot substitute for omitted cases.
        with self.assertRaisesRegex(s.SafetyError, "B_IDENTITY_CASE_INVENTORY"):
            s.validate_b06_b11_scenario_cases([build(True)])

    def test_v2b1_tier_and_disposition_reject_unauthorized_authority(self):
        case = self.cases["B11-ORDINARY-OVERLAP"]
        for tier in ("T0", "T4", "UNKNOWN", 0):
            with self.subTest(tier=tier), self.assertRaisesRegex(s.SafetyError, "B_IDENTITY_TIER_UNAUTHORIZED"):
                s.validate_b06_b11_scenario_case(dict(case, tier=tier))
        for changed in (dict(disposition="READY"), dict(physical_status="PASS"), dict(reason="APPROVED")):
            with self.assertRaisesRegex(s.SafetyError, "B_IDENTITY_CASE_NOT_AUTHORIZED"):
                s.validate_b06_b11_scenario_case(dict(case, **changed))
        with self.assertRaisesRegex(s.SafetyError, "INVALID_FIELDS"):
            s.validate_b06_b11_scenario_case(dict(case, approval_ref="PO-01"))

    def test_v2b1_c08_and_accepted_manifest_authority_remain_separate(self):
        c08 = s.compile_c08_scenario_case("C08-S-GLOBAL-EMPTY", "2030-01-07")
        self.assertEqual(s.validate_c08_scenario_case("2030-01-07", c08)["disposition"], "BLOCKED")
        b = self.cases["B06-ACTIVE-NONMEMBER"]
        with self.assertRaisesRegex(s.SafetyError, "INVALID_FIELDS"):
            s.validate_b06_b11_scenario_case(c08)
        with self.assertRaisesRegex(s.SafetyError, "INVALID_FIELDS"):
            s.validate_c08_scenario_case("2030-01-07", b)
        a, p = impact_binding_case(global_rule=True)
        self.assertIsNone(s.validate_availability_manifest_binding(a, p))
        for field in ("availability_impact", "scenario_requirements"):
            bad = dict(p, **{field: b})
            rebound = dict(a, manifest_digest=s.digest(bad), **{field: b})
            with self.subTest(field=field), self.assertRaisesRegex(s.SafetyError, "INVALID_FIELDS"):
                s.validate_availability_manifest_binding(rebound, bad)
            with self.assertRaises(s.SafetyError):
                s.validate_plan(rebound, bad)



class ManagerPopulationBindingScenarioTests(unittest.TestCase):
    # Runbook inventory is independent of the compiler's internal case table.
    MATRIX = {
        "B01": ("ERP-ONLY", "HIDDEN-NOMINATION", "DISTINCT-NOMINATION"),
        "B03": ("GLOBAL-MIXED", "LEGACY-TEXT-ONLY"),
        "B04": ("ACTIVE-BINDING", "RENAME-BINDING", "EMPTY-POPULATION", "INACTIVE-BINDING",
                "MISSING-BINDING", "BLANK-BINDING", "UNKNOWN-BINDING", "INEXACT-BINDING",
                "PADDED-BINDING", "OVERLONG-BINDING", "ACTIVITY-TRANSITIONS"),
    }

    @classmethod
    def setUpClass(cls):
        cls.cases = {f"{scenario}-{suffix}": s.compile_b01_b03_b04_scenario_case(f"{scenario}-{suffix}")
                     for scenario, suffixes in cls.MATRIX.items() for suffix in suffixes}

    @staticmethod
    def uid(namespace, slot):
        return f"86910000-0000-4000-8000-{namespace:02d}{slot:010d}"

    @staticmethod
    def cid(namespace, slot=90):
        return f"8692a000-0000-4000-8000-{namespace:02d}{slot:010d}"

    def candidate(self, key):
        return copy.deepcopy(self.cases[key])

    def image(self, fixture, read_index=0):
        return fixture["states"][fixture["reads"][read_index]["ordinal"]]["rows"]

    def row(self, rows, model, key):
        return next(r for r in rows if r["identity"] == dict(model=model, key=key))

    def test_v2b2a_independent_inventory_and_fail_closed_status(self):
        specs = s.b01_b03_b04_mandatory_case_specification()
        expected = [(f"{scenario}-{suffix}", scenario) for scenario, suffixes in self.MATRIX.items()
                    for suffix in suffixes]
        self.assertEqual([(x["case_id"], x["scenario"]) for x in specs], expected)
        results = s.validate_b01_b03_b04_scenario_cases(list(reversed(list(self.cases.values()))))
        self.assertEqual([x["case_id"] for x in results], list(self.cases))
        self.assertEqual([x["evidence_class"] for x in results].count("SCHEMA_COMPATIBLE_SYNTHETIC"), 15)
        self.assertEqual([x["evidence_class"] for x in results].count("NON_MANAGED_BEHAVIORAL"), 1)
        self.assertTrue(all(x["tier"] is None and x["disposition"] == "BLOCKED" and x["physical_status"] == "NOT_RUN"
                            for x in results))
        complete = list(self.cases.values())
        for key in self.cases:
            with self.subTest(missing=key), self.assertRaisesRegex(s.SafetyError, "B_MPB_CASE_INVENTORY"):
                s.validate_b01_b03_b04_scenario_cases([c for c in complete if c["case_id"] != key])
        for invalid in (complete + [complete[0]], complete[:-1] + [dict(complete[-1], case_id="B-OTHER")]):
            with self.assertRaisesRegex(s.SafetyError, "B_MPB_CASE_INVENTORY"):
                s.validate_b01_b03_b04_scenario_cases(invalid)
        substitute = dict(complete[1], case_id=complete[0]["case_id"])
        with self.assertRaisesRegex(s.SafetyError, "B_MPB_CASE_MISMATCH"):
            s.validate_b01_b03_b04_scenario_cases([substitute] + complete[1:])
        for change in (dict(scenario="B02"), dict(tier="T0"), dict(disposition="READY"), dict(physical_status="PASS"),
                       dict(obligations=[]), dict(reason="APPROVED"), dict(blocked_by=[])):
            with self.subTest(change=change), self.assertRaises(s.SafetyError):
                s.validate_b01_b03_b04_scenario_case(dict(complete[0], **change))

    def test_v2b2a_manager_nomination_and_distinct_identity_controls(self):
        for namespace, suffix, nomination_slot, distinct in ((21, "ERP-ONLY", None, False),
                (22, "HIDDEN-NOMINATION", 3, False), (23, "DISTINCT-NOMINATION", 13, True)):
            with self.subTest(case=suffix):
                f = self.cases["B01-" + suffix]["fixture"]
                uid = lambda slot: self.uid(namespace, slot)
                rows = self.image(f)
                expected_roots = {("Resource", uid(1)), ("BusinessContact", uid(3)), ("Project", uid(5)), ("AppUser", uid(4))}
                if distinct:
                    expected_roots |= {("Resource", uid(11)), ("BusinessContact", uid(13)), ("AppUser", uid(14))}
                self.assertEqual({(r["identity"]["model"], r["values"]["id"]) for r in rows if "id" in r["values"]}, expected_roots)
                project = self.row(rows, "Project", {"id": uid(5)})["values"]
                self.assertEqual(project["project_manager_external_id"], f"Q869-B{namespace:02d}-00-A")
                for offset in (0, 10) if distinct else (0,):
                    resource = self.row(rows, "Resource", {"id": uid(offset + 1)})["values"]
                    contact = self.row(rows, "BusinessContact", {"id": uid(offset + 3)})["values"]
                    user = self.row(rows, "AppUser", {"id": uid(offset + 4)})
                    key = f"Q869-B{namespace:02d}-{offset:02d}-A"
                    self.assertEqual((resource["external_id"], contact["external_system"], contact["external_entity"],
                                      contact["external_id"], user["values"]["employee_external_id"], user["values"]["business_contact_id"]),
                                     (key, "RESOURCEPLANNER", "EMPLOYEE", key, key, uid(offset + 3)))
                    self.assertEqual(user["references"], [dict(column="business_contact_id", target_column="id", kind="PHYSICAL",
                                                              identity=dict(model="BusinessContact", key={"id": uid(offset + 3)}))])
                    self.assertNotEqual(resource["email"], contact["email"])
                    self.assertEqual(user["values"]["roles_json"], "[]")
                noms = [r for r in rows if r["identity"]["model"] == "ProjectCoManager"]
                self.assertEqual(len(noms), int(nomination_slot is not None))
                if nomination_slot is not None:
                    nom, = noms
                    self.assertEqual(nom["identity"]["key"], dict(project_id=uid(5), business_contact_id=uid(nomination_slot)))
                    self.assertEqual(nom["values"]["created_by_user_id"], uid(4))
                    self.assertEqual({(r["column"], r["identity"]["model"], r["identity"]["key"]["id"]) for r in nom["references"]},
                        {("project_id", "Project", uid(5)), ("business_contact_id", "BusinessContact", uid(nomination_slot)),
                         ("created_by_user_id", "AppUser", uid(4))})
                if distinct:
                    a, b = (self.row(rows, "BusinessContact", {"id": uid(n)})["values"] for n in (3, 13))
                    self.assertEqual(a["display_name"], b["display_name"])
                    self.assertNotEqual(a["external_id"], b["external_id"])
                    self.assertNotEqual(a["email"], b["email"])
                expected = f["reads"][0]["expected_obligations"]
                self.assertEqual(expected["erp_principal"], dict(project_id=uid(5), employee_external_id=f"Q869-B{namespace:02d}-00-A"))
                self.assertEqual(expected["nomination_contact_ids"], [] if nomination_slot is None else [uid(nomination_slot)])
                self.assertEqual(expected["effective_manager_contact_id"], uid(3))
                self.assertEqual(expected["effective_co_manager_contact_ids"], [uid(13)] if distinct else [])
                expected_groups = [(uid(1), uid(3), ["MANAGER", "CO_MANAGER"] if namespace == 22 else ["MANAGER"])]
                if distinct:
                    expected_groups.append((uid(11), uid(13), ["CO_MANAGER"]))
                self.assertEqual([(g["resource_id"], g["contact_id"], g["roles"]) for g in expected["manager_to_contributions"]], expected_groups)
                self.assertTrue(all(g["channel"] == "TO" and g["address_source"] == "BUSINESS_CONTACT_EMAIL"
                                    for g in expected["manager_to_contributions"]))
                ops = ["ADD_ROOTS", "ADD_USERS"] + (["ADD_LINKS"] if noms else []) + ["READ_CURRENT"]
                ops += (["REMOVE_LINKS"] if noms else []) + ["REMOVE_USERS", "REMOVE_ROOTS"]
                self.assertEqual([e["operation"] for e in f["transitions"]], ops)

    def test_v2b2a_global_population_two_independent_project_inputs_and_profile_gate(self):
        f = self.cases["B03-GLOBAL-MIXED"]["fixture"]
        uid = lambda n: self.uid(24, n)
        rows = self.image(f)
        self.assertEqual({r["identity"]["model"] for r in rows}, {"Resource", "Competency", "ResourceCompetency", "Project"})
        self.assertEqual({r["values"]["id"] for r in rows if r["identity"]["model"] == "Project"}, {uid(5), uid(15)})
        self.assertTrue(all(r["values"]["project_manager_external_id"] is None for r in rows if r["identity"]["model"] == "Project"))
        resources = {r["values"]["id"]: r["values"] for r in rows if r["identity"]["model"] == "Resource"}
        self.assertEqual({k: (v["active"], v["erp_active"]) for k, v in resources.items()},
                         {uid(n): flags for n, flags in ((1, (True, True)), (11, (True, True)), (21, (False, True)),
                             (31, (True, False)), (41, (True, True)), (51, (True, True)))})
        bound, other = self.cid(24), self.cid(24, 91)
        self.assertEqual({(r["values"]["resource_id"], r["values"]["competency_id"]) for r in rows
                          if r["identity"]["model"] == "ResourceCompetency"},
                         {(uid(n), bound) for n in (1, 11, 21, 31)} | {(uid(51), other)})
        self.assertEqual([r["inputs"]["originating_project_ids"] for r in f["reads"]], [[uid(5)], [uid(15)]])
        for read in f["reads"]:
            self.assertEqual(read["inputs"]["synthetic_binding"], bound)
            self.assertEqual(read["expected_obligations"], dict(eligible_resource_ids=[uid(1), uid(11)],
                diagnostic=None, complete=True, address_authority="RESOURCE_EMAIL"))
        self.assertEqual(self.image(f, 0), self.image(f, 1))
        self.assertEqual([e["operation"] for e in f["transitions"]],
                         ["ADD_ROOTS", "ADD_LINKS", "READ_CURRENT", "READ_CURRENT", "REMOVE_LINKS", "REMOVE_ROOTS"])
        self.assertTrue(all(v["competencies"] is None for v in resources.values()))
        for slot in (1, 11):
            self.assertEqual(resources[uid(slot)]["email"], f"Q869-B24-{slot-1:02d}-A" + "@example.invalid")
        gated = self.cases["B03-LEGACY-TEXT-ONLY"]
        self.assertIsNone(gated["fixture"])
        self.assertEqual(gated["evidence_class"], "NON_MANAGED_BEHAVIORAL")
        self.assertEqual(gated["gated_input"], dict(model="Resource", field="competencies",
                                                    required_shape="BOUND_LABEL_TEXT_WITHOUT_CANONICAL_MEMBERSHIP"))
        with self.assertRaisesRegex(s.SafetyError, "UNSUPPORTED_VALUE"):
            s.validate_model_profile("Resource", dict(resources[uid(41)], competencies="Q869-B24-bound"),
                                     lambda *_: self.fail("unexpected reference lookup"), scenarios=("B03",))

    def test_v2b2a_independent_binding_and_writer_paths(self):
        # Fixed expected paths, not operation labels copied from the compiler.
        # Each read's independently expected membership and diagnostic is checked
        # against the actual state image and its independent declared obligations.
        cases = ((26, "ACTIVE-BINDING", [[], [1]], [None, None], ["ADD_MEMBERSHIP"]),
                 (27, "RENAME-BINDING", [[1], [1], [1]], [None]*3, ["RENAME_BOUND_COMPETENCY", "REUSE_OLD_LABEL"]),
                 (28, "EMPTY-POPULATION", [[1], []], [None, None], ["REMOVE_MEMBERSHIP"]),
                 (29, "INACTIVE-BINDING", [[1], []], [None, "INACTIVE"], ["DEACTIVATE_BINDING"]),
                 (36, "ACTIVITY-TRANSITIONS", [[1, 11], [11], []], [None]*3,
                  ["DEACTIVATE_LOCAL_RESOURCE", "DEACTIVATE_ERP_RESOURCE"]))
        stamp, updated = "2030-01-01T00:00:00Z", "2030-01-02T00:00:00Z"
        for ns, suffix, expected_slots, diagnostics, ops in cases:
            with self.subTest(case=suffix):
                f = self.cases["B04-" + suffix]["fixture"]
                uid = lambda n: self.uid(ns, n)
                binding = self.cid(ns)
                other = self.cid(ns, 91)
                expected_ops = ["ADD_ROOTS", "ADD_LINKS", "READ_CURRENT"]
                for op in ops:
                    expected_ops.extend((op, "READ_CURRENT"))
                expected_ops.extend(("REMOVE_LINKS", "REMOVE_ROOTS"))
                self.assertEqual([e["operation"] for e in f["transitions"]], expected_ops)
                for n, (slots, diag) in enumerate(zip(expected_slots, diagnostics)):
                    read = f["reads"][n]
                    self.assertEqual(read["inputs"]["synthetic_binding"], binding)
                    self.assertEqual(read["expected_obligations"], dict(eligible_resource_ids=[uid(slot) for slot in slots],
                        diagnostic=None if diag is None else "SUPERINTENDENT_BINDING_" + diag,
                        complete=diag is None, address_authority="RESOURCE_EMAIL"))
                    rows = self.image(f, n)
                    bound = self.row(rows, "Competency", {"id": binding})["values"]
                    decoy = self.row(rows, "Competency", {"id": other})["values"]
                    label = f"Q869-B{ns:02d}-bound"
                    self.assertEqual(bound["name"], label + "-renamed" if ns == 27 and n else label)
                    self.assertEqual(decoy["name"], label if ns == 27 and n == 2 else label + "-other")
                    self.assertEqual(bound["active"], not (ns == 29 and n == 1))
                    pairs = {(r["values"]["resource_id"], r["values"]["competency_id"]) for r in rows
                             if r["identity"]["model"] == "ResourceCompetency"}
                    required = {(uid(11), binding if ns == 36 else other)}
                    if not (ns == 26 and n == 0 or ns == 28 and n == 1):
                        required.add((uid(1), binding))
                    self.assertEqual(pairs, required)
                    first, second = (self.row(rows, "Resource", {"id": uid(slot)})["values"] for slot in (1, 11))
                    self.assertEqual((first["active"], first["erp_active"], second["active"], second["erp_active"]),
                                     (not (ns == 36 and n >= 1), True, True, not (ns == 36 and n == 2)))
                writers = [e for e in f["transitions"] if e["writer"] is not None]
                self.assertEqual(len(writers), len(ops))
                for n, edge in enumerate(writers):
                    op = ops[n]
                    if op in ("ADD_MEMBERSHIP", "REMOVE_MEMBERSHIP"):
                        key = dict(resource_id=uid(1), competency_id=binding)
                        add = op == "ADD_MEMBERSHIP"
                        expected = dict(identity=dict(model="ResourceCompetency", key=key), kind=op,
                                        fields={k: dict(before=None if add else v, after=v if add else None) for k, v in key.items()})
                    else:
                        model, key, field, before, after = {
                            "RENAME_BOUND_COMPETENCY": ("Competency", binding, "name", label, label + "-renamed"),
                            "REUSE_OLD_LABEL": ("Competency", other, "name", label + "-other", label),
                            "DEACTIVATE_BINDING": ("Competency", binding, "active", True, False),
                            "DEACTIVATE_LOCAL_RESOURCE": ("Resource", uid(1), "active", True, False),
                            "DEACTIVATE_ERP_RESOURCE": ("Resource", uid(11), "erp_active", True, False),
                        }[op]
                        expected = dict(identity=dict(model=model, key={"id": key}), kind="MODIFY_ROW",
                                        fields={field: dict(before=before, after=after), "updated_at": dict(before=stamp, after=updated)})
                    self.assertEqual(edge["writer"], expected)
                    change, = edge["changes"]
                    self.assertEqual({k: change[k] for k in expected}, expected)
        for ns, suffix, configured, diag in (
            (30, "MISSING-BINDING", None, "MISSING"), (31, "BLANK-BINDING", "  ", "MISSING"),
            (32, "UNKNOWN-BINDING", self.uid(32, 99), "INVALID"),
            (33, "INEXACT-BINDING", self.cid(33).upper(), "INVALID"),
            (34, "PADDED-BINDING", self.cid(34) + " ", "INVALID"),
            (35, "OVERLONG-BINDING", self.cid(35) + "x", "INVALID")):
            with self.subTest(case=suffix):
                f = self.cases["B04-" + suffix]["fixture"]
                self.assertEqual([e["operation"] for e in f["transitions"]],
                                 ["ADD_ROOTS", "ADD_LINKS", "READ_CURRENT", "REMOVE_LINKS", "REMOVE_ROOTS"])
                read, = f["reads"]
                self.assertEqual(read["inputs"]["synthetic_binding"], configured)
                self.assertEqual(read["expected_obligations"], dict(eligible_resource_ids=[], diagnostic="SUPERINTENDENT_BINDING_" + diag,
                                                                    complete=False, address_authority="RESOURCE_EMAIL"))
                self.assertTrue(self.row(self.image(f), "Competency", {"id": self.cid(ns)})["values"]["active"])
                self.row(self.image(f), "ResourceCompetency", dict(resource_id=self.uid(ns, 1), competency_id=self.cid(ns)))

    def test_v2b2a_exact_digests_read_edges_and_owned_transitions(self):
        for case in self.cases.values():
            if case["fixture"] is None:
                continue
            f = case["fixture"]
            states, transitions = f["states"], f["transitions"]
            self.assertEqual(states[0]["rows"], [])
            self.assertEqual(states[-1]["rows"], [])
            for n, state in enumerate(states):
                self.assertEqual(state["identity"], dict(case_id=case["case_id"], stage=state["identity"]["stage"], ordinal=n))
                self.assertEqual(state["resource_multiplicity"], [])
                self.assertEqual(state["state_digest"], s.digest({k: v for k, v in state.items() if k != "state_digest"}))
                if state["rows"]:
                    s.reconcile_managed_graph(state["rows"])
                for row in state["rows"]:
                    self.assertEqual(row["expected_row_digest"], s.managed_row_digest(row["identity"]["model"], row["values"]))
            self.assertEqual([r["ordinal"] for r in f["reads"]], [n for n, state in enumerate(states) if state["identity"]["stage"] == "READ"])
            for read in f["reads"]:
                self.assertEqual(read["state_digest"], states[read["ordinal"]]["state_digest"])
            for n, edge in enumerate(transitions):
                old, new = states[n:n+2]
                self.assertEqual((edge["before_digest"], edge["after_digest"]), (old["state_digest"], new["state_digest"]))
                before = {s.row_key(r["identity"]): r for r in old["rows"]}
                after = {s.row_key(r["identity"]): r for r in new["rows"]}
                self.assertEqual({s.row_key(c["identity"]) for c in edge["changes"]},
                                 {k for k in before.keys() | after.keys() if before.get(k) != after.get(k)})
                for change in edge["changes"]:
                    k = s.row_key(change["identity"])
                    self.assertEqual(change["before_digest"], before[k]["expected_row_digest"] if k in before else None)
                    self.assertEqual(change["after_digest"], after[k]["expected_row_digest"] if k in after else None)
                if new["identity"]["stage"] == "READ":
                    self.assertEqual(old["rows"], new["rows"])
                    self.assertEqual(edge["changes"], [])
                    self.assertIsNone(edge["writer"])
                elif new["identity"]["stage"] == "WRITER":
                    self.assertEqual(len(edge["changes"]), 1)
                else:
                    self.assertTrue(all((c["before_digest"] is None) != (c["after_digest"] is None) for c in edge["changes"]))

    def test_v2b2a_missing_participants_binding_and_path_tampering(self):
        for key, model in (("B01-HIDDEN-NOMINATION", "ProjectCoManager"), ("B01-DISTINCT-NOMINATION", "BusinessContact"),
                           ("B03-GLOBAL-MIXED", "ResourceCompetency"), ("B04-RENAME-BINDING", "Competency")):
            bad = self.candidate(key)
            rows = self.image(bad["fixture"])
            rows.remove(next(r for r in rows if r["identity"]["model"] == model))
            with self.subTest(key=key), self.assertRaisesRegex(s.SafetyError, "B_MPB_CASE_MISMATCH"):
                s.validate_b01_b03_b04_scenario_case(bad)
        for mutate in (
            lambda f: f["reads"][1]["inputs"].update(synthetic_binding=self.cid(27, 91)),
            lambda f: f["reads"][1]["expected_obligations"].update(eligible_resource_ids=[]),
            lambda f: f["transitions"].pop(3),
            lambda f: f["transitions"].reverse(),
            lambda f: f["transitions"][3].update(operation="READ_CURRENT"),
            lambda f: f["transitions"][3]["writer"]["fields"].update(active=dict(before=True, after=False)),
            lambda f: f["transitions"][3]["writer"]["fields"]["name"].update(before="Q869-wrong"),
            lambda f: f["states"][3].update(state_digest="0"*64),
            lambda f: f["states"][3].update(resource_multiplicity=[{}]),
            lambda f: f["states"][3]["rows"][0].update(expected_row_digest="0"*64),
        ):
            bad = self.candidate("B04-RENAME-BINDING")
            mutate(bad["fixture"])
            with self.assertRaisesRegex(s.SafetyError, "B_MPB_CASE_MISMATCH"):
                s.validate_b01_b03_b04_scenario_case(bad)
        bad = self.candidate("B04-INACTIVE-BINDING")
        bad["fixture"]["reads"][-1]["expected_obligations"].update(diagnostic=None, complete=True)
        with self.assertRaisesRegex(s.SafetyError, "B_MPB_CASE_MISMATCH"):
            s.validate_b01_b03_b04_scenario_case(bad)
        bad = self.candidate("B01-HIDDEN-NOMINATION")
        nom = next(r for r in self.image(bad["fixture"]) if r["identity"]["model"] == "ProjectCoManager")
        nom["values"]["created_by_user_id"] = self.uid(22, 99)
        nom["expected_row_digest"] = s.managed_row_digest("ProjectCoManager", nom["values"])
        with self.assertRaisesRegex(s.SafetyError, "UNOWNED_REFERENCE"):
            s.reconcile_managed_graph(self.image(bad["fixture"]))
        with self.assertRaisesRegex(s.SafetyError, "B_MPB_CASE_MISMATCH"):
            s.validate_b01_b03_b04_scenario_case(bad)
        bad = self.candidate("B03-GLOBAL-MIXED")
        res = next(r for r in self.image(bad["fixture"]) if r["identity"]["model"] == "Resource")
        res["alternate_keys"] = []
        with self.assertRaisesRegex(s.SafetyError, "ALTERNATE_VIEW_MISMATCH"):
            s.reconcile_managed_graph(self.image(bad["fixture"]))
        with self.assertRaisesRegex(s.SafetyError, "B_MPB_CASE_MISMATCH"):
            s.validate_b01_b03_b04_scenario_case(bad)

    def test_v2b2a_self_consistent_wrong_writer_is_not_independent_authority(self):
        # Build a separate structurally valid state path with the same intended
        # rename, but an additional forbidden change to the bound active flag.
        # Rebind all row and state digests and derive internally consistent edges.
        good = self.cases["B04-RENAME-BINDING"]
        wrong = copy.deepcopy(good)
        f = wrong["fixture"]
        binding = self.cid(27)
        states = f["states"]
        for state in states[4:-1]:
            row = next(r for r in state["rows"] if r["identity"] == dict(model="Competency", key={"id": binding}))
            row["values"]["active"] = False
            row["expected_row_digest"] = s.managed_row_digest("Competency", row["values"])
            s.reconcile_managed_graph(state["rows"])
            state["state_digest"] = s.digest({k: v for k, v in state.items() if k != "state_digest"})
        for n, edge in enumerate(f["transitions"]):
            old, new = states[n:n+2]
            edge.update(before_digest=old["state_digest"], after_digest=new["state_digest"])
            for change in edge["changes"]:
                for label, state in (("before_digest", old), ("after_digest", new)):
                    row = next((r for r in state["rows"] if r["identity"] == change["identity"]), None)
                    change[label] = None if row is None else row["expected_row_digest"]
                if change["identity"] == dict(model="Competency", key={"id": binding}):
                    if edge["operation"] == "RENAME_BOUND_COMPETENCY":
                        change["fields"]["active"] = dict(before=True, after=False)
                        edge["writer"]["fields"]["active"] = dict(before=True, after=False)
                    elif edge["operation"] == "REMOVE_ROOTS":
                        change["fields"]["active"] = dict(before=False, after=None)
        for read in f["reads"]:
            read["state_digest"] = states[read["ordinal"]]["state_digest"]
            if read["ordinal"] >= 4:
                read["expected_obligations"].update(eligible_resource_ids=[], complete=False, diagnostic="SUPERINTENDENT_BINDING_INACTIVE")
        with self.assertRaisesRegex(s.SafetyError, "B_MPB_CASE_MISMATCH"):
            s.validate_b01_b03_b04_scenario_case(wrong)
        self.assertEqual(s.validate_b01_b03_b04_scenario_case(good)["disposition"], "BLOCKED")

    def test_v2b2a_accepted_compiled_records_byte_exact(self):
        # The exact parent module is a trusted, fixed Git blob. The additive
        # boundary permits offline replay even in CI's shallow checkout.
        import hashlib
        source = Path(s.__file__).read_text(encoding="utf-8").encode("utf-8")
        marker = b"# C1b.2a-V2b.2a: standalone manager/population/binding specifications."
        parent, found, _ = source.partition(marker)
        self.assertTrue(found)
        self.assertEqual(hashlib.sha1(b"blob " + str(len(parent)).encode() + b"\0" + parent).hexdigest(),
                         "ced136c3d051d37bc5da3abc6b0bbb621a2240ba")
        # Only the hash-verified local repository source is executed, never a
        # candidate document or external source. No I/O or operational call.
        namespace = {"__name__": "q869_v2b2a_parent", "__file__": s.__file__}
        exec(compile(parent, "q869_v2b2a_parent", "exec"), namespace)
        c08_keys = ("C08-B0899", "C08-B0900", "C08-B0901", "C08-B1802", "C08-S-GLOBAL-EMPTY",
                    "C08-S-MULTI-CLASS", "C08-S-OUT-OF-WEEK")
        self.assertEqual(len(namespace["c08_mandatory_case_specification"]()), 7)
        for key in c08_keys:
            with self.subTest(case=key):
                old = namespace["compile_c08_scenario_case"](key, "2030-01-07")
                self.assertEqual(s.canonical(old), s.canonical(s.compile_c08_scenario_case(key, "2030-01-07")))
        keys = [key for row in B06B11ScenarioCompilerTests.MATRIX.values() for key in row]
        self.assertEqual(len(keys), 16)
        self.assertEqual(len(namespace["b06_b11_mandatory_case_specification"]()), 16)
        for key in keys:
            with self.subTest(case=key):
                self.assertEqual(s.canonical(namespace["compile_b06_b11_scenario_case"](key)),
                                 s.canonical(s.compile_b06_b11_scenario_case(key)))

    def test_v2b2a_r1_independent_legacy_behavior_and_evidence(self):
        import hashlib
        record = self.cases["B03-LEGACY-TEXT-ONLY"]
        self.assertIsNone(record["fixture"])
        self.assertEqual(record["evidence_class"], "NON_MANAGED_BEHAVIORAL")
        self.assertIn("RESOURCE_LEGACY_COMPETENCIES_FIELD_PROFILE_GATED", record["blocked_by"])
        b = record["behavioral_specification"]
        inputs = {"binding": "COMP-869", "competency": {"id": "COMP-869", "name": "Surintendant", "active": True},
                  "resources": [{"id": "R-ELIGIBLE", "active": True, "erp_active": True, "competencies": None,
                                 "email": None, "canonical_competency_ids": ["COMP-869"]},
                                {"id": "R-TEXT", "active": True, "erp_active": True, "competencies": "Surintendant",
                                 "email": None, "canonical_competency_ids": []}]}
        expectation = {"eligible_resource_ids": ["R-ELIGIBLE"], "excluded_resource_ids": ["R-TEXT"],
                       "complete": True, "diagnostic": None, "legacy_text_confers_eligibility": False,
                       "address_authority": "RESOURCE_EMAIL"}
        evidence = {"file": "tests/test_superintendent_population.py",
                    "source_blob": "0656c249c4308c98bf90222d2debabc347518263",
                    "test_class": "SuperintendentPopulationTests",
                    "test_method": "test_canonical_membership_and_independent_active_flags",
                    "historical_execution": {"source_head": "b0075fedf709f379e244a9a3c1cf3b4478e41aa5",
                                             "workflow_number": 3295, "run_id": 46461349199,
                                             "job_id": 141998219800, "attempt": 1, "outcome": "PASS",
                                             "environment": "SQLITE_IN_MEMORY"}}
        def independent_digest(value):
            return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                             ensure_ascii=True, allow_nan=False).encode("ascii")).hexdigest()
        self.assertEqual(b, dict(input_scope="LEGACY_TEXT_CONTROL_SUBSET", inputs=inputs,
                                 input_digest=independent_digest(inputs), expectation=expectation,
                                 expectation_digest=independent_digest(expectation), evidence_reference=evidence))
        self.assertNotEqual(b["input_digest"], b["expectation_digest"])
        source = (Path(s.__file__).resolve().parent.parent / evidence["file"]).read_bytes()
        self.assertEqual(hashlib.sha1(b"blob " + str(len(source)).encode() + b"\0" + source).hexdigest(),
                         evidence["source_blob"])
        self.assertEqual(s.validate_b01_b03_b04_scenario_case(record)["physical_status"], "NOT_RUN")

    def test_v2b2a_r1_legacy_behavior_tampering_and_authority_rejection(self):
        key = "B03-LEGACY-TEXT-ONLY"
        for mutate in (
            lambda b: b.pop("evidence_reference"),
            lambda b: b.update(evidence_reference={}),
            lambda b: b["evidence_reference"].update(file="tests/test_other.py"),
            lambda b: b["evidence_reference"].update(source_blob="0"*40),
            lambda b: b["evidence_reference"].update(test_class="OtherTests"),
            lambda b: b["evidence_reference"].update(test_method="test_other"),
            lambda b: b["evidence_reference"]["historical_execution"].update(attempt=2),
            lambda b: b["evidence_reference"]["historical_execution"].update(environment="SQL_SERVER"),
            lambda b: b["evidence_reference"]["historical_execution"].update(source_head="0"*40),
            lambda b: b.pop("input_digest"),
            lambda b: b.pop("expectation_digest"),
            lambda b: b.update(input_digest="0"*64),
            lambda b: b.update(expectation_digest="0"*64),
        ):
            bad = self.candidate(key)
            mutate(bad["behavioral_specification"])
            with self.assertRaisesRegex(s.SafetyError, "B_MPB_CASE_MISMATCH"):
                s.validate_b01_b03_b04_scenario_case(bad)
        # Even correctly recomputed candidate digests cannot authorize wrong inputs or expectations.
        for field, mutate in (
            ("inputs", lambda x: x.update(binding="COMP-OTHER")),
            ("inputs", lambda x: x["competency"].update(id="COMP-OTHER")),
            ("inputs", lambda x: x["competency"].update(name="Other")),
            ("inputs", lambda x: x["competency"].update(active=False)),
            ("inputs", lambda x: x["resources"][0].update(canonical_competency_ids=[])),
            ("inputs", lambda x: x["resources"][1].update(canonical_competency_ids=["COMP-869"])),
            ("inputs", lambda x: x["resources"][1].update(competencies="Other")),
            ("inputs", lambda x: x["resources"][1].update(active=False)),
            ("inputs", lambda x: x["resources"][1].update(erp_active=False)),
            ("expectation", lambda x: x.update(eligible_resource_ids=["R-ELIGIBLE", "R-TEXT"], excluded_resource_ids=[])),
            ("expectation", lambda x: x.update(complete=False)),
            ("expectation", lambda x: x.update(diagnostic="SUPERINTENDENT_BINDING_INVALID")),
            ("expectation", lambda x: x.update(legacy_text_confers_eligibility=True)),
            ("expectation", lambda x: x.update(address_authority="BUSINESS_CONTACT_EMAIL")),
        ):
            bad = self.candidate(key)
            b = bad["behavioral_specification"]
            mutate(b[field])
            b[{"inputs": "input_digest", "expectation": "expectation_digest"}[field]] = s.digest(b[field])
            with self.assertRaisesRegex(s.SafetyError, "B_MPB_CASE_MISMATCH"):
                s.validate_b01_b03_b04_scenario_case(bad)
        for change in (dict(fixture={}), dict(tier="T0"), dict(physical_status="PASS"),
                       dict(disposition="READY"), dict(grants=[]), dict(ready=True),
                       dict(evidence_class="SCHEMA_COMPATIBLE_SYNTHETIC"), dict(blocked_by=[])):
            with self.subTest(change=change), self.assertRaises(s.SafetyError):
                s.validate_b01_b03_b04_scenario_case(dict(self.candidate(key), **change))
        bad = self.candidate(key)
        bad.pop("behavioral_specification")
        with self.assertRaisesRegex(s.SafetyError, "INVALID_FIELDS"):
            s.validate_b01_b03_b04_scenario_case(bad)
        managed = self.candidate("B03-GLOBAL-MIXED")
        managed["behavioral_specification"] = self.cases[key]["behavioral_specification"]
        with self.assertRaisesRegex(s.SafetyError, "INVALID_FIELDS"):
            s.validate_b01_b03_b04_scenario_case(managed)

    def test_v2b2a_r1_all_fifteen_managed_records_byte_exact(self):
        import hashlib
        source = Path(s.__file__).read_bytes()
        marker = b"# C1b.2a-V2b.2a-R1: non-managed legacy-text behavioral specification."
        parent, found, _ = source.partition(marker)
        self.assertTrue(found)
        self.assertEqual(hashlib.sha1(b"blob " + str(len(parent)).encode() + b"\0" + parent).hexdigest(),
                         "d122fa38ddb549bd2908997dcd3ff98a780ab1d1")
        namespace = {"__name__": "q869_v2b2a_r1_parent", "__file__": s.__file__}
        exec(compile(parent, "q869_v2b2a_r1_parent", "exec"), namespace)
        keys = [f"{scenario}-{suffix}" for scenario, suffixes in self.MATRIX.items() for suffix in suffixes
                if f"{scenario}-{suffix}" != "B03-LEGACY-TEXT-ONLY"]
        self.assertEqual(len(keys), 15)
        self.assertEqual(len(namespace["b01_b03_b04_mandatory_case_specification"]()), 16)
        for key in keys:
            with self.subTest(case=key):
                old = namespace["compile_b01_b03_b04_scenario_case"](key)
                self.assertEqual(s.canonical(old), s.canonical(self.cases[key]))
                self.assertEqual(s.validate_b01_b03_b04_scenario_case(self.cases[key])["evidence_class"],
                                 "SCHEMA_COMPATIBLE_SYNTHETIC")


class B05ScenarioCompilerTests(unittest.TestCase):
    # Independent case/expectation matrix, not read from the compiler.
    # ns, suffix, resource raw kind, contact raw kind, canonical relationship,
    # employee diagnostic, mandatory channel, existing selected source, warning
    MATRIX = (
        (37, "MISSING", "M", None, "NONE", "MISSING", None, None, None),
        (38, "INVALID", "I", None, "NONE", "INVALID", None, None, None),
        (39, "VALID", "V", None, "NONE", None, "CC", None, None),
        (40, "CANONICAL-TO-MISSING", "M", "V", "PROVEN", "MISSING", "TO", "BUSINESS_CONTACT_EMAIL", None),
        (41, "CANONICAL-TO-INVALID", "I", "V", "PROVEN", "INVALID", "TO", "BUSINESS_CONTACT_EMAIL", None),
        (42, "CONTACT-MISSING-FALLBACK", "V", "M", "PROVEN", None, "TO", "RESOURCE_EMAIL", None),
        (43, "CONTACT-INVALID-NO-FALLBACK", "V", "I", "PROVEN", None, "CC", "BUSINESS_CONTACT_EMAIL", "INVALID"),
        (44, "CONTACT-MISSING-BOTH", "M", "M", "PROVEN", "MISSING", None, "RESOURCE_EMAIL", "MISSING"),
        (45, "UNLINKED-MISSING-CONTACT", "V", "M", "UNLINKED", None, "CC", "BUSINESS_CONTACT_EMAIL", "MISSING"),
        (46, "UNLINKED-EQUAL-NAME", "M", "V", "UNLINKED", "MISSING", None, "BUSINESS_CONTACT_EMAIL", None),
        (47, "AMBIGUOUS-IDENTITY", "M", "V", "AMBIGUOUS", "MISSING", None, "BUSINESS_CONTACT_EMAIL", None),
        (48, "AMBIGUOUS-IDENTITY-NO-FALLBACK", "V", "M", "AMBIGUOUS", None, "CC", "BUSINESS_CONTACT_EMAIL", "MISSING"),
    )
    GATED = (
        (49, "AMBIGUOUS-COMMA-LIST", "a" + chr(64) + "example.test,b" + chr(64) + "example.test", "AMBIGUOUS"),
        (50, "AMBIGUOUS-SEMICOLON-LIST", "a" + chr(64) + "example.test;b" + chr(64) + "example.test", "AMBIGUOUS"),
        (51, "AMBIGUOUS-MULTIPLE-AT", "a" + chr(64) + "example.test b" + chr(64) + "example.test", "AMBIGUOUS"),
        (52, "BLANK-ADDRESS", "  ", "MISSING"),
        (53, "HEADER-INJECTION", "a" + chr(64) + "example.test\n", "HEADER_INJECTION"),
    )

    @classmethod
    def setUpClass(cls):
        cls.keys = ["B05-" + row[1] for row in cls.MATRIX + cls.GATED]
        cls.cases = {key: s.compile_b05_scenario_case(key) for key in cls.keys}

    @staticmethod
    def uid(ns, slot):
        return f"86910000-0000-4000-8000-{ns:02d}{slot:010d}"

    def test_v2b2b1_b05_independent_inventory_and_blocked_authority(self):
        self.assertEqual([x["case_id"] for x in s.b05_mandatory_case_specification()], self.keys)
        records = list(self.cases.values())
        accepted = s.validate_b05_scenario_cases(list(reversed(records)))
        self.assertEqual([r["case_id"] for r in accepted], self.keys)
        self.assertEqual([r["evidence_class"] for r in accepted],
                         ["SCHEMA_COMPATIBLE_SYNTHETIC"]*12 + ["NON_MANAGED_BEHAVIORAL"]*5)
        for record in records:
            self.assertEqual((record["tier"], record["disposition"], record["physical_status"]),
                             (None, "BLOCKED", "NOT_RUN"))
            for reason in ("CASE_TO_TIER_AUTHORITY", "ALLOCATION_AUTHORITY_UNVERIFIED", "PHYSICAL_EXECUTION",
                           "INDEPENDENT_OUTCOME", "GLOBAL_POPULATION_BACKGROUND_UNVERIFIED"):
                self.assertIn(reason, record["blocked_by"])
            for mutation in (dict(tier="T0"), dict(disposition="READY"), dict(physical_status="PASS"),
                             dict(grants=[]), dict(blocked_by=[])):
                with self.assertRaises(s.SafetyError):
                    s.validate_b05_scenario_case(dict(record, **mutation))
        for i in range(len(records)):
            with self.assertRaisesRegex(s.SafetyError, "B05_CASE_INVENTORY"):
                s.validate_b05_scenario_cases(records[:i] + records[i+1:])
        for bad in (records + [records[0]], records[:-1] + [dict(records[-1], case_id="B05-UNKNOWN")]):
            with self.assertRaisesRegex(s.SafetyError, "B05_CASE_INVENTORY"):
                s.validate_b05_scenario_cases(bad)
        with self.assertRaisesRegex(s.SafetyError, "B05_CASE_MISMATCH"):
            s.validate_b05_scenario_cases([dict(records[1], case_id=records[0]["case_id"])] + records[1:])

    def test_v2b2b1_b05_managed_inputs_and_independent_domain_obligations(self):
        from app.domain.communication_recipient_identity import (
            RecipientIdentity, ResourceIdentityFact, ContactIdentityFact, UserIdentityFact,
            build_recipient_identity_index_v1,
        )
        from app.domain.communication_recipient_composition import (
            RecipientCandidate, contact_rooted_candidate_v1, compose_mandatory_recipients_v1,
        )
        from app.domain.superintendent_population import SuperintendentEmployee, SuperintendentPopulation

        def raw(kind, stem):
            return {"M": None, "I": stem + "-invalid", "V": stem + "@example.invalid"}[kind]

        def code(failure):
            return failure.value if failure is not None else None

        def view(contribution):
            return (contribution.identity.kind, contribution.identity.id, contribution.display_name,
                    contribution.role, contribution.requested_channel, contribution.address_source,
                    contribution.resolution.address, code(contribution.resolution.failure))

        def expected_view(contribution):
            return (contribution["identity"]["kind"], contribution["identity"]["id"], contribution["display_name"],
                    contribution["role"], contribution["requested_channel"], contribution["address_source"],
                    contribution["resolved_address"], contribution["address_failure"])

        for ns, suffix, rk, ck, relation, failure, channel, source, warning in self.MATRIX:
            with self.subTest(case=suffix):
                record = self.cases["B05-" + suffix]
                f = record["fixture"]
                read, = f["reads"]
                rows = f["states"][read["ordinal"]]["rows"]
                values = {}
                for row in rows:
                    values.setdefault(row["identity"]["model"], []).append(row["values"])
                rid, cid, pid, bid = (self.uid(ns, n) for n in (1, 3, 5, 90))
                name = f"Q869-B{ns:02d}-00-A"
                employee = next(row for row in values["Resource"] if row["id"] == rid)
                self.assertEqual((employee["name"], employee["email"], employee["active"], employee["erp_active"]),
                                 (name, raw(rk, name), True, True))
                self.assertIsNone(employee["competencies"])
                self.assertEqual(values["ResourceCompetency"], [dict(resource_id=rid, competency_id=bid)])
                self.assertEqual([(v["id"], v["active"]) for v in values["Competency"]], [(bid, True)])
                self.assertEqual({r["id"] for r in values["Resource"]},
                                 {rid, self.uid(ns, 2)} if relation == "AMBIGUOUS" else {rid})
                self.assertEqual(read["inputs"]["eligible_employee"], dict(resource_id=rid, display_name=name,
                    active=True, erp_active=True, canonical_competency_ids=[bid], raw_address=raw(rk, name)))
                self.assertEqual(read["inputs"]["synthetic_binding"], bid)
                self.assertEqual(read["inputs"]["bound_competency"], dict(id=bid, active=True))
                index = build_recipient_identity_index_v1(
                    [ResourceIdentityFact(r["id"], r["external_id"]) for r in values["Resource"]],
                    [ContactIdentityFact(r["id"], r["external_system"], r["external_entity"], r["external_id"])
                     for r in values.get("BusinessContact", [])],
                    [UserIdentityFact(r["id"], r["employee_external_id"], r["business_contact_id"])
                     for r in values.get("AppUser", [])])
                resource_identity = RecipientIdentity("RESOURCE", rid)
                contact_identity = RecipientIdentity("CONTACT", cid)
                existing = []
                if ck is not None:
                    contact, = values["BusinessContact"]
                    user, = values["AppUser"]
                    project, = values["Project"]
                    nomination, = values["ProjectCoManager"]
                    contact_name = name if suffix == "UNLINKED-EQUAL-NAME" else f"Q869-B{ns:02d}-00-contact"
                    contact_raw = raw(ck, f"Q869-B{ns:02d}-00-manager")
                    self.assertEqual((contact["id"], contact["display_name"], contact["email"], contact["active"]),
                                     (cid, contact_name, contact_raw, True))
                    self.assertEqual((user["id"], user["business_contact_id"], user["active"], user["roles_json"]),
                                     (self.uid(ns, 4), cid, True, "[]"))
                    self.assertEqual((project["id"], project["project_manager_external_id"]), (pid, None))
                    self.assertEqual((nomination["project_id"], nomination["business_contact_id"],
                                      nomination["created_by_user_id"]), (pid, cid, self.uid(ns, 4)))
                    self.assertEqual(read["inputs"]["originating_project_ids"], [pid])
                    self.assertEqual(read["inputs"]["existing_contact"], dict(contact_id=cid, display_name=contact_name,
                        raw_address=contact_raw, role="CO_MANAGER", requested_channel="TO",
                        address_source="BUSINESS_CONTACT_EMAIL",
                        proven_fallback_resource_id=rid if relation == "PROVEN" else None))
                    self.assertIn("COMPLETE_ORIGINATING_PROJECTION_PROFILE_GATED", record["blocked_by"])
                    self.assertEqual(index.equivalent(resource_identity, contact_identity), relation == "PROVEN")
                    if relation == "AMBIGUOUS":
                        component = frozenset((resource_identity, contact_identity, RecipientIdentity("USER", user["id"]),
                                               RecipientIdentity("RESOURCE", self.uid(ns, 2))))
                        self.assertEqual(index.components[resource_identity], component)
                        self.assertEqual(index.ambiguous, component)
                        self.assertNotEqual(employee["external_id"], contact["external_id"])
                    elif relation == "UNLINKED":
                        self.assertEqual(contact["external_system"], "ACUMATICA")
                        self.assertIsNone(user["employee_external_id"])
                        self.assertFalse(index.ambiguous)
                    primary = RecipientCandidate(contact_identity, contact_name, "CO_MANAGER", "TO",
                                                 contact_raw, "BUSINESS_CONTACT_EMAIL")
                    fallback = RecipientCandidate(resource_identity, name, "CO_MANAGER", "TO",
                                                  employee["email"], "RESOURCE_EMAIL")
                    # Explicit negative probe: even presenting a usable fallback
                    # candidate cannot create equivalence for an unlinked bridge.
                    selected = contact_rooted_candidate_v1(primary, fallback, index)
                    self.assertEqual(selected.address_source, source)
                    self.assertEqual(selected.email, employee["email"] if source == "RESOURCE_EMAIL" else contact_raw)
                    existing.append(selected)
                else:
                    self.assertEqual(set(values), {"Resource", "Competency", "ResourceCompetency"})
                    self.assertEqual(read["inputs"]["originating_project_ids"], [])
                    self.assertIsNone(read["inputs"]["existing_contact"])
                result = compose_mandatory_recipients_v1(
                    SuperintendentPopulation(bid, (SuperintendentEmployee(rid, name, employee["email"]),)),
                    existing, index)
                expected = read["expected_obligations"]
                mandatory, = result.mandatory
                diagnostic = mandatory.employee.diagnostic
                blocker = failure if channel is None else None
                self.assertTrue(result.population.complete)
                self.assertEqual([e.resource_id for e in result.population.employees], [rid])
                self.assertEqual(mandatory.employee.employee.resource_id, rid)
                self.assertEqual(code(mandatory.employee.resolution.failure), failure)
                self.assertEqual(code(diagnostic.reason) if diagnostic else None, failure)
                if diagnostic:
                    self.assertEqual((diagnostic.resource_id, diagnostic.display_name), (rid, name))
                    self.assertIn(rid, diagnostic.message)
                    self.assertIn(name, diagnostic.message)
                self.assertEqual(code(mandatory.blocker.reason) if mandatory.blocker else None, blocker)
                self.assertEqual(mandatory.fulfilled_by_existing, channel == "TO")
                effective = (existing[0].email if channel == "TO" else employee["email"] if channel == "CC" else None)
                self.assertEqual(mandatory.effective_address, effective)
                self.assertEqual(result.mandatory_complete, blocker is None)
                self.assertEqual([code(w.resolution.failure) for w in result.unusable_existing], [] if warning is None else [warning])
                self.assertEqual(expected["population_complete"], True)
                self.assertIsNone(expected["binding_diagnostic"])
                self.assertEqual(expected["eligible_resource_ids"], [rid])
                self.assertEqual(expected["identity_relationship"], relation)
                self.assertEqual(expected["canonical_to_resource_id"], rid if relation == "PROVEN" else None)
                self.assertEqual(expected["mandatory"], dict(resource_id=rid, effective_address=effective,
                    fulfilled_by_existing=channel == "TO", blocker_reason=blocker))
                self.assertEqual(expected["mandatory_complete"], blocker is None)
                self.assertEqual(expected["employee_diagnostic"], None if failure is None else dict(
                    resource_id=rid, display_name=name, reason=failure, action="CORRECT_EMPLOYEE_EMAIL_REGENERATE_PREVIEW"))
                self.assertEqual(expected["employee_address"], dict(identity=dict(kind="RESOURCE", id=rid),
                    display_name=name, role="SUPERINTENDENT", requested_channel="CC", address_source="RESOURCE_EMAIL",
                    raw_address=employee["email"], resolved_address=employee["email"] if failure is None else None,
                    address_failure=failure))
                self.assertEqual([(r.channel, r.address, view(r.selected), [view(c) for c in r.contributions])
                                  for r in result.recipients],
                                 [(r["channel"], r["address"], expected_view(r["selected"]),
                                   [expected_view(c) for c in r["contributions"]]) for r in expected["recipients"]])
                self.assertEqual([view(w) for w in result.unusable_existing],
                                 [expected_view(w) for w in expected["unusable_existing"]])

    def test_v2b2b1_b05_profile_gates_and_exact_behavioral_reference(self):
        import hashlib
        from app.domain.superintendent_recipient_resolution import resolve_address_v1
        reference = dict(file="tests/test_superintendent_recipient_resolution.py",
            source_blob="c1f7f0e2b9c2e2a5ff81f9cd5dd8441815d4c4c7", test_class="SuperintendentAddressTests",
            test_method="test_missing_invalid_ambiguous_and_injection_are_distinct", scope="RAW_ADDRESS_RESOLUTION_ONLY",
            historical_execution=dict(source_head="e277507915c37a1c15578c6a844dbfe36989d1f4",
                workflow_number=3298, run_id=46484605639, job_id=142080806850,
                attempt=1, outcome="PASS", environment="PURE_PYTHON_RESOLVER"))
        source = (Path(s.__file__).resolve().parent.parent / reference["file"]).read_bytes()
        self.assertEqual(hashlib.sha1(b"blob " + str(len(source)).encode() + b"\0" + source).hexdigest(),
                         reference["source_blob"])
        for ns, suffix, raw, failure in self.GATED:
            with self.subTest(case=suffix):
                record = self.cases["B05-" + suffix]
                self.assertIsNone(record["fixture"])
                self.assertEqual(record["evidence_class"], "NON_MANAGED_BEHAVIORAL")
                self.assertNotIn("EVIDENCE_DISPOSITION_REVIEW_REQUIRED", record["blocked_by"])
                self.assertIn("RESOURCE_EMAIL_SHAPE_PROFILE_GATED", record["blocked_by"])
                gated = record["gated_input"]
                self.assertEqual((gated["model"], gated["field"], gated["profile_rejection"]),
                                 ("Resource", "email", "UNSAFE_EMAIL"))
                self.assertEqual(gated["evidence_reference"], reference)
                self.assertEqual(gated["inputs"]["eligible_employee"]["raw_address"], raw)
                self.assertEqual(gated["inputs"]["eligible_employee"]["resource_id"], self.uid(ns, 1))
                self.assertEqual(gated["inputs"]["eligible_employee"]["canonical_competency_ids"], [self.uid(ns, 90)])
                self.assertEqual(gated["input_digest"], s.digest(gated["inputs"]))
                self.assertEqual(gated["expectation_digest"], s.digest(gated["expectation"]))
                with self.assertRaisesRegex(s.SafetyError, "UNSAFE_EMAIL"):
                    s._synthetic_email(raw)
                actual = resolve_address_v1(raw)
                self.assertIsNone(actual.address)
                self.assertEqual(actual.failure.value, failure)
                self.assertTrue(gated["expectation"]["population_complete"])
                self.assertEqual(gated["expectation"]["eligible_resource_ids"], [self.uid(ns, 1)])
                self.assertEqual(gated["expectation"]["mandatory"]["blocker_reason"], failure)
                self.assertFalse(gated["expectation"]["mandatory_complete"])
                self.assertEqual(gated["expectation"]["recipients"], [])
                for replacement in (dict(fixture={}), dict(evidence_class="PROFILE_GATED"),
                                    dict(blocked_by=[x for x in record["blocked_by"]
                                                     if x != "RESOURCE_EMAIL_SHAPE_PROFILE_GATED"])):
                    with self.assertRaises(s.SafetyError):
                        s.validate_b05_scenario_case(dict(record, **replacement))
                for field, value in (("file", "tests/test_other.py"), ("source_blob", "0"*40),
                                     ("test_class", "OtherTests"), ("test_method", "test_other"),
                                     ("scope", "POPULATION_AND_COMPOSITION")):
                    bad = copy.deepcopy(record)
                    bad["gated_input"]["evidence_reference"][field] = value
                    with self.assertRaisesRegex(s.SafetyError, "B05_CASE_MISMATCH"):
                        s.validate_b05_scenario_case(bad)
                for field, value in (("source_head", "0"*40), ("workflow_number", 0), ("run_id", 0),
                                     ("job_id", 0), ("attempt", 2), ("outcome", "FAIL"),
                                     ("environment", "SQLITE_IN_MEMORY")):
                    bad = copy.deepcopy(record)
                    bad["gated_input"]["evidence_reference"]["historical_execution"][field] = value
                    with self.assertRaisesRegex(s.SafetyError, "B05_CASE_MISMATCH"):
                        s.validate_b05_scenario_case(bad)
                for field in ("evidence_reference", "input_digest", "expectation_digest"):
                    bad = copy.deepcopy(record)
                    del bad["gated_input"][field]
                    with self.assertRaisesRegex(s.SafetyError, "B05_CASE_MISMATCH"):
                        s.validate_b05_scenario_case(bad)
                bad = copy.deepcopy(record)
                del bad["gated_input"]["evidence_reference"]["historical_execution"]
                with self.assertRaisesRegex(s.SafetyError, "B05_CASE_MISMATCH"):
                    s.validate_b05_scenario_case(bad)
                for field in ("input_digest", "expectation_digest"):
                    bad = copy.deepcopy(record)
                    bad["gated_input"][field] = "0"*64
                    with self.assertRaisesRegex(s.SafetyError, "B05_CASE_MISMATCH"):
                        s.validate_b05_scenario_case(bad)
                # A different raw value with the same diagnostic is not exact evidence.
                bad = copy.deepcopy(record)
                data = bad["gated_input"]
                wrong_raw = raw + " "
                data["inputs"]["eligible_employee"]["raw_address"] = wrong_raw
                data["expectation"]["employee_address"]["raw_address"] = wrong_raw
                data["input_digest"] = s.digest(data["inputs"])
                data["expectation_digest"] = s.digest(data["expectation"])
                with self.assertRaisesRegex(s.SafetyError, "B05_CASE_MISMATCH"):
                    s.validate_b05_scenario_case(bad)
                bad = copy.deepcopy(record)
                data = bad["gated_input"]
                data["expectation"]["population_complete"] = False
                data["expectation_digest"] = s.digest(data["expectation"])
                with self.assertRaisesRegex(s.SafetyError, "B05_CASE_MISMATCH"):
                    s.validate_b05_scenario_case(bad)

    def test_v2b2b1_b05_owned_setup_read_cleanup_and_digests(self):
        counts = [0, 0, 0]
        for ns, suffix, _, ck, *_ in self.MATRIX:
            f = self.cases["B05-" + suffix]["fixture"]
            states, edges = f["states"], f["transitions"]
            expected_ops = ["ADD_ROOTS"] + (["ADD_USERS"] if ck is not None else [])
            expected_ops += ["ADD_LINKS", "READ_CURRENT", "REMOVE_LINKS"]
            expected_ops += (["REMOVE_USERS"] if ck is not None else []) + ["REMOVE_ROOTS"]
            self.assertEqual([e["operation"] for e in edges], expected_ops)
            self.assertEqual(states[0]["rows"], [])
            self.assertEqual(states[-1]["rows"], [])
            for i, state in enumerate(states):
                self.assertEqual(state["identity"]["ordinal"], i)
                self.assertEqual(state["resource_multiplicity"], [])
                self.assertEqual(state["state_digest"], s.digest({k: v for k, v in state.items() if k != "state_digest"}))
                if state["rows"]:
                    s.reconcile_managed_graph(state["rows"])
                for row in state["rows"]:
                    self.assertEqual(row["expected_row_digest"], s.managed_row_digest(row["identity"]["model"], row["values"]))
            for i, edge in enumerate(edges):
                old, new = states[i:i+2]
                self.assertIsNone(edge["writer"])
                self.assertEqual((edge["before_digest"], edge["after_digest"]), (old["state_digest"], new["state_digest"]))
                if edge["operation"] == "READ_CURRENT":
                    self.assertEqual(old["rows"], new["rows"])
                    self.assertEqual(edge["changes"], [])
                else:
                    self.assertTrue(all((c["before_digest"] is None) != (c["after_digest"] is None) for c in edge["changes"]))
            read, = f["reads"]
            self.assertEqual(read["state_digest"], states[read["ordinal"]]["state_digest"])
            counts[0] += len(states)
            counts[1] += len(edges)
            counts[2] += len(f["reads"])
        self.assertEqual(counts, [90, 78, 12])

    def test_v2b2b1_b05_tampered_and_self_consistent_wrong_paths_rejected(self):
        key = "B05-CANONICAL-TO-MISSING"
        for mutate in (
            lambda f: f["reads"][0]["inputs"]["eligible_employee"].update(resource_id=self.uid(40, 99)),
            lambda f: f["reads"][0]["inputs"]["eligible_employee"].update(canonical_competency_ids=[]),
            lambda f: f["reads"][0]["inputs"]["eligible_employee"].update(raw_address="Q869-wrong"),
            lambda f: f["reads"][0]["expected_obligations"].update(population_complete=False),
            lambda f: f["reads"][0]["expected_obligations"].update(eligible_resource_ids=[]),
            lambda f: f["reads"][0]["expected_obligations"].update(employee_diagnostic=None),
            lambda f: f["reads"][0]["expected_obligations"]["employee_address"].update(resolved_address="Q869-false"),
            lambda f: f["reads"][0]["expected_obligations"]["recipients"][0].update(contributions=[]),
            lambda f: f["reads"][0]["expected_obligations"]["recipients"][0]["selected"].update(address_source="APP_USER_EMAIL"),
            lambda f: f["transitions"].reverse(),
            lambda f: f["transitions"][3].update(writer={}),
            lambda f: f["states"][2].update(state_digest="0"*64),
            lambda f: f["states"][2]["rows"][0].update(expected_row_digest="0"*64),
        ):
            bad = copy.deepcopy(self.cases[key])
            mutate(bad["fixture"])
            with self.assertRaisesRegex(s.SafetyError, "B05_CASE_MISMATCH"):
                s.validate_b05_scenario_case(bad)
        bad = copy.deepcopy(self.cases["B05-AMBIGUOUS-IDENTITY"])
        bad["fixture"]["reads"][0]["expected_obligations"]["mandatory"].update(
            fulfilled_by_existing=True, blocker_reason=None)
        with self.assertRaisesRegex(s.SafetyError, "B05_CASE_MISMATCH"):
            s.validate_b05_scenario_case(bad)
        bad = copy.deepcopy(self.cases["B05-CONTACT-INVALID-NO-FALLBACK"])
        bad["fixture"]["reads"][0]["expected_obligations"]["recipients"][0]["selected"].update(
            address_source="BUSINESS_CONTACT_EMAIL")
        with self.assertRaisesRegex(s.SafetyError, "B05_CASE_MISMATCH"):
            s.validate_b05_scenario_case(bad)
        bad = copy.deepcopy(self.cases[key])
        fixture = bad["fixture"]
        rows = fixture["states"][fixture["reads"][0]["ordinal"]]["rows"]
        nomination = next(r for r in rows if r["identity"]["model"] == "ProjectCoManager")
        nomination["values"]["created_by_user_id"] = self.uid(40, 99)
        nomination["expected_row_digest"] = s.managed_row_digest("ProjectCoManager", nomination["values"])
        with self.assertRaises(s.SafetyError):
            s.reconcile_managed_graph(rows)
        with self.assertRaisesRegex(s.SafetyError, "B05_CASE_MISMATCH"):
            s.validate_b05_scenario_case(bad)

        # Independently incorrect address with every state, edge, read and
        # digest made consistent. A valid owned graph is not the case oracle.
        wrong = copy.deepcopy(self.cases["B05-VALID"])
        old = "Q869-B39-00-A" + chr(64) + "example.invalid"
        new = "Q869-B39-00-replacement" + chr(64) + "example.invalid"
        fixture = wrong["fixture"]
        read = fixture["reads"][0]
        read = json.loads(json.dumps({k: v for k, v in read.items() if k not in ("ordinal", "state_digest")}).replace(old, new))
        stages = []
        for i, state in enumerate(fixture["states"]):
            stage = state["identity"]["stage"]
            rows = [s._bmp_modified(r, email=new) if r["identity"]["model"] == "Resource" else r for r in state["rows"]]
            operation = "NONE" if i == 0 else fixture["transitions"][i-1]["operation"]
            stages.append((stage, operation, rows, None, read if stage == "READ" else None))
        wrong["fixture"] = s._bmp_path("B05-VALID", "B05", stages)
        with self.assertRaisesRegex(s.SafetyError, "B05_CASE_MISMATCH"):
            s.validate_b05_scenario_case(wrong)

    def test_v2b2b1_preserve_all_39_accepted_records_exact_starting_source(self):
        import hashlib
        source = Path(s.__file__).read_bytes()
        marker = b"\n\n# C1b.2a-V2b.2b.1: independent B05 address/identity slice specifications."
        parent, found, _ = source.partition(marker)
        self.assertTrue(found)
        self.assertEqual(hashlib.sha1(b"blob " + str(len(parent)).encode() + b"\0" + parent).hexdigest(),
                         "e5abf8fbe45c7a0e9db9e499f0039e3d373c15d5")
        namespace = {"__name__": "q869_v2b2b1_parent", "__file__": s.__file__}
        exec(compile(parent, "q869_v2b2b1_parent", "exec"), namespace)
        c08 = ("C08-B0899", "C08-B0900", "C08-B0901", "C08-B1802", "C08-S-GLOBAL-EMPTY",
               "C08-S-MULTI-CLASS", "C08-S-OUT-OF-WEEK")
        identity = [key for row in B06B11ScenarioCompilerTests.MATRIX.values() for key in row]
        mpb = [f"{scenario}-{suffix}" for scenario, suffixes in ManagerPopulationBindingScenarioTests.MATRIX.items()
               for suffix in suffixes]
        self.assertEqual((len(c08), len(identity), len(mpb)), (7, 16, 16))
        for name, keys, args in (("compile_c08_scenario_case", c08, ("2030-01-07",)),
                                 ("compile_b06_b11_scenario_case", identity, ()),
                                 ("compile_b01_b03_b04_scenario_case", mpb, ())):
            for key in keys:
                with self.subTest(case=key):
                    self.assertEqual(s.canonical(namespace[name](key, *args)),
                                     s.canonical(getattr(s, name)(key, *args)))


    def test_v2b2b1_r2_preserve_managed_and_exact_raw_address_records(self):
        import hashlib
        source = Path(s.__file__).read_bytes()
        marker = b"\n\n# C1b.2a-V2b.2b.1-R2: approved raw-address-only behavioral disposition."
        parent, found, _ = source.partition(marker)
        self.assertTrue(found)
        self.assertEqual(hashlib.sha1(b"blob " + str(len(parent)).encode() + b"\0" + parent).hexdigest(),
                         "a224b24d71ac407a4fcb6c3901ef555fc127cf7c")
        namespace = {"__name__": "q869_v2b2b1_r2_parent", "__file__": s.__file__}
        exec(compile(parent, "q869_v2b2b1_r2_parent", "exec"), namespace)
        compile_parent = namespace["compile_b05_scenario_case"]
        expected_execution = dict(source_head="e277507915c37a1c15578c6a844dbfe36989d1f4",
            workflow_number=3298, run_id=46484605639, job_id=142080806850, attempt=1,
            outcome="PASS", environment="PURE_PYTHON_RESOLVER")
        self.assertEqual(len(self.MATRIX), 12)
        self.assertEqual(len(self.GATED), 5)
        self.assertEqual([r["case_id"] for r in namespace["b05_mandatory_case_specification"]()], self.keys)
        for key in self.keys:
            with self.subTest(case=key):
                old = compile_parent(key)
                expected = copy.deepcopy(old)
                if key in {"B05-" + row[1] for row in self.GATED}:
                    self.assertEqual(old["evidence_class"], "PROFILE_GATED")
                    self.assertIn("RESOURCE_EMAIL_SHAPE_PROFILE_GATED", old["blocked_by"])
                    expected["evidence_class"] = "NON_MANAGED_BEHAVIORAL"
                    expected["blocked_by"].remove("EVIDENCE_DISPOSITION_REVIEW_REQUIRED")
                    expected["gated_input"]["evidence_reference"]["historical_execution"] = expected_execution
                    for field in ("inputs", "expectation", "input_digest", "expectation_digest"):
                        self.assertEqual(s.canonical(old["gated_input"][field]),
                                         s.canonical(self.cases[key]["gated_input"][field]))
                else:
                    self.assertEqual(old["evidence_class"], "SCHEMA_COMPATIBLE_SYNTHETIC")
                self.assertEqual(s.canonical(expected), s.canonical(self.cases[key]))


class B02PositiveScenarioCompilerTests(unittest.TestCase):
    # Independent fixed matrix: no inventory or oracle imported from compiler.
    CASES = (
        (54, "DIRECT-SOURCE-AUTHORITY", "valid", "valid", 4),
        (55, "NULL-REQUESTER-ADDRESS", "null", "valid", 4),
        (56, "NULL-ASSIGNED-ADDRESS", "valid", "null", 4),
        (57, "RAW-PRESENTATION-DISTINCTION", "padded", "padded", 4),
        (58, "ACTUAL-SHIFT-RESOURCE", "valid", "valid", 4),
        (59, "MULTI-PROJECT", "valid", "valid", 4),
        (60, "REQUESTER-FALLBACK-DUPLICATE", "valid", "valid", 6),
    )

    @staticmethod
    def uid(ns, slot):
        return "86910000-0000-4000-8000-" + str(ns) + str(slot).zfill(10)

    @staticmethod
    def label(ns, slot):
        return "Q869-B%d-label-%02d" % (ns, slot)

    @staticmethod
    def email(ns, slot):
        return "Q869-B%d-mail-%02d" % (ns, slot) + chr(64) + "example.invalid"

    @staticmethod
    def independent_digest(value):
        import hashlib
        return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
            ensure_ascii=True, allow_nan=False).encode("ascii")).hexdigest()

    @classmethod
    def setUpClass(cls):
        cls.keys = ["B02-" + suffix for _, suffix, *_ in cls.CASES]
        cls.records = {key: s.compile_b02_positive_case(key) for key in cls.keys}

    def test_v2b2b2a_inventory_and_profile_disposition(self):
        self.assertEqual([x["case_id"] for x in s.b02_positive_case_specification()], self.keys)
        records = list(self.records.values())
        self.assertEqual([x["case_id"] for x in s.validate_b02_positive_cases(records[::-1])], self.keys)
        for ns, suffix, *_ in self.CASES:
            record = self.records["B02-" + suffix]
            self.assertEqual((record["scenario"], record["namespace"], record["sequence"]),
                             ("B02", ns, ["S", "R"]))
            self.assertEqual((record["evidence_class"], record["tier"], record["disposition"],
                              record["physical_status"], record["fixture"]),
                             ("PROFILE_GATED", None, "BLOCKED", "NOT_RUN", None))
            self.assertEqual(set(record["gated_input"]["unsupported_models"]),
                             {"WorkforceRequest", "ResourceRequirement", "Shift"})
            self.assertTrue({"WorkforceRequest", "ResourceRequirement", "Shift", "RequestLine"}.isdisjoint(
                            s.REVIEWED_PROFILES))
            self.assertEqual(len(s.REVIEWED_PROFILES), 13)
            self.assertTrue({"CASE_TO_TIER_AUTHORITY", "ALLOCATION_AUTHORITY_UNVERIFIED",
                "PHYSICAL_EXECUTION", "INDEPENDENT_OUTCOME", "DEPLOYMENT_BINDING_UNVERIFIED",
                "GLOBAL_POPULATION_BACKGROUND_UNVERIFIED", "EVIDENCE_DISPOSITION_REVIEW_REQUIRED",
                "WORKFORCE_REQUEST_PROFILE_GATED", "RESOURCE_REQUIREMENT_PROFILE_GATED",
                "SHIFT_PROFILE_GATED", "COMPLETE_ORIGINATING_PROJECTION_PROFILE_GATED"}
                <= set(record["blocked_by"]))
            fields_expected = {57: {"AppUser.email": "UNSAFE_EMAIL", "Resource.email": "UNSAFE_EMAIL"},
                               60: {"AppUser.display_name": "INVALID_TOKEN"}}.get(ns, {})
            self.assertEqual(record["gated_input"]["unsupported_fields"], fields_expected)
        for candidates in (records[:-1], records + [records[0]], records[:-1] + [records[0]]):
            with self.assertRaisesRegex(s.SafetyError, "B02_CASE_INVENTORY"):
                s.validate_b02_positive_cases(candidates)
        with self.assertRaisesRegex(s.SafetyError, "B02_CASE_IDENTITY"):
            s.compile_b02_positive_case("B02-MISSING-REQUESTER-ROW")

    def test_v2b2b2a_independent_exact_relationship_and_source_images(self):
        # Fixed expected origin tuples are independently enumerated here.
        normal = [(5, 6, 7, 8, 4, 1, 1, None)]
        origins = {
            54: normal, 55: normal, 56: normal, 57: normal,
            58: [(5, 6, 7, 8, 4, 1, 2, 3)],
            59: normal + [(15, 16, 17, 18, 14, 11, 11, None)],
            60: normal + [(5, 16, 17, 18, 4, 1, 1, None)],
        }
        for ns, suffix, requester_mode, resource_mode, _ in self.CASES:
            with self.subTest(case=suffix):
                g = self.records["B02-" + suffix]["gated_input"]
                inputs, outcome = g["inputs"], g["expectation"]
                uid = lambda slot: self.uid(ns, slot)
                label = lambda slot: self.label(ns, slot)
                raw = lambda slot, mode: (None if mode == "null" else
                    " " + self.email(ns, slot) + " " if mode == "padded" else self.email(ns, slot))
                self.assertEqual(inputs["scope"], "B02_ORIGINATING_SCALAR_OBSERVATIONS")
                self.assertEqual(inputs["week_start"], "2030-01-07")
                self.assertEqual(inputs["competency_memberships"], [])
                self.assertEqual(inputs["resource_multiplicity"], [])
                self.assertEqual(inputs["projects"], [dict(id=uid(p), number=label(p), name=label(p))
                    for p in ([5, 15] if ns == 59 else [5])])
                expected_users = [4, 14] if ns in (54, 59) else [4]
                expected_resources = {54: [1, 2], 58: [1, 2, 3], 59: [1, 11]}.get(ns, [1])
                self.assertEqual(inputs["app_users"], [
                    dict(id=uid(u), business_contact_id=None, employee_external_id=None,
                         display_name="" if ns == 60 else label(4 if ns == 54 else u),
                         email=raw(u, requester_mode), active=True) for u in expected_users])
                self.assertEqual(inputs["resources"], [
                    dict(id=uid(r), external_id=None, name=label(1 if ns == 54 else r),
                         email=raw(r, resource_mode), active=True, erp_active=True) for r in expected_resources])
                self.assertEqual(inputs["workforce_requests"], [dict(id=uid(q), project_id=uid(p),
                    requester_user_id=uid(u), requester_name=label(q),
                    proposed_resource_id=None if proposed is None else uid(proposed))
                    for p,q,req,sh,u,r,assigned,proposed in origins[ns]])
                self.assertEqual(inputs["resource_requirements"], [dict(id=uid(req), project_id=uid(p),
                    workforce_request_id=uid(q), assigned_resource_id=uid(assigned), origin="REQUEST",
                    description=label(req), start_date="2030-01-07", end_date="2030-01-07")
                    for p,q,req,sh,u,r,assigned,proposed in origins[ns]])
                self.assertEqual(inputs["shifts"], [dict(id=uid(sh), resource_requirement_id=uid(req),
                    resource_id=uid(r), work_date="2030-01-07", hours="1.00", allocation_type="Flexible")
                    for p,q,req,sh,u,r,assigned,proposed in origins[ns]])
                self.assertEqual(outcome["originating_relationships"], [dict(project_id=uid(p),
                    workforce_request_id=uid(q), requirement_id=uid(req), shift_id=uid(sh),
                    requester_user_id=uid(u), actual_resource_id=uid(r))
                    for p,q,req,sh,u,r,assigned,proposed in origins[ns]])
                self.assertEqual(g["input_digest"], self.independent_digest(inputs))
                self.assertEqual(g["expectation_digest"], self.independent_digest(outcome))

    def test_v2b2b2a_independent_direct_roles_and_project_isolation(self):
        for ns, suffix, requester_mode, resource_mode, requester_label in self.CASES:
            with self.subTest(case=suffix):
                outcome = self.records["B02-" + suffix]["gated_input"]["expectation"]
                uid = lambda slot: self.uid(ns, slot)
                def fixed_role(p, slot, label_slot, kind, role, channel, authority, relation, mode):
                    email = self.email(ns, slot)
                    return dict(project_id=uid(p), identity=dict(kind=kind, id=uid(slot)),
                        display_name=self.label(ns, label_slot), active=True, role=role,
                        requested_channel=channel, address_source=authority, relationship=relation,
                        source_row_present=True,
                        raw_address={"null": None, "padded": " " + email + " ", "valid": email}[mode],
                        presentation_address=None if mode == "null" else email)
                expected = [
                    fixed_role(5, 4, requester_label, "USER", "REQUESTER", "TO", "APP_USER_EMAIL",
                               "PROJECT_REQUESTER", requester_mode),
                    fixed_role(5, 1, 1, "RESOURCE", "ASSIGNED", "CC", "RESOURCE_EMAIL",
                               "PROJECT_ASSIGNMENT", resource_mode)]
                if ns == 59:
                    expected += [
                        fixed_role(15, 14, 14, "USER", "REQUESTER", "TO", "APP_USER_EMAIL",
                                   "PROJECT_REQUESTER", "valid"),
                        fixed_role(15, 11, 11, "RESOURCE", "ASSIGNED", "CC", "RESOURCE_EMAIL",
                                   "PROJECT_ASSIGNMENT", "valid")]
                self.assertEqual(outcome["direct_roles"], expected)
                self.assertEqual(outcome["project_ids"], [uid(5), uid(15)] if ns == 59 else [uid(5)])
                self.assertEqual(outcome["absent_direct_roots"], {
                    54: [dict(kind="USER", id=uid(14)), dict(kind="RESOURCE", id=uid(2))],
                    58: [dict(kind="RESOURCE", id=uid(2)), dict(kind="RESOURCE", id=uid(3))],
                }.get(ns, []))
                self.assertEqual(outcome["excluded_cross_project_roots"], [
                    dict(project_id=uid(5), identities=[dict(kind="USER", id=uid(14)),
                        dict(kind="RESOURCE", id=uid(11))]),
                    dict(project_id=uid(15), identities=[dict(kind="USER", id=uid(4)),
                        dict(kind="RESOURCE", id=uid(1))])] if ns == 59 else [])
                self.assertIs(outcome["source_observations_complete"], True)
                self.assertEqual(outcome["requester_contributions_per_project"], 1)
                self.assertEqual(outcome["assigned_contributions_per_project"], 1)
                self.assertIs(outcome["assignment_does_not_establish_superintendent_eligibility"], True)
                self.assertIs(outcome["full_composition_evaluated"], False)

    def test_v2b2b2a_managed_source_slice_only_and_gated_values(self):
        counts = {54: 5, 55: 3, 56: 3, 58: 5, 59: 6}
        for ns, suffix, *_ in self.CASES:
            record = self.records["B02-" + suffix]
            path = record["managed_slice"]
            if ns not in counts:
                self.assertIsNone(path)
                continue
            states = path["states"]
            self.assertEqual([x["identity"]["stage"] for x in states],
                             ["BASELINE", "SETUP", "READ", "CLEANUP"])
            self.assertEqual([len(x["rows"]) for x in states], [0, counts[ns], counts[ns], 0])
            self.assertEqual(states[1]["rows"], states[2]["rows"])
            self.assertEqual([x["operation"] for x in path["transitions"]],
                             ["ADD_ROOTS", "READ_SOURCE_ROWS_ONLY", "REMOVE_ROOTS"])
            self.assertEqual(path["transitions"][1]["changes"], [])
            self.assertTrue(all(x["writer"] is None for x in path["transitions"]))
            for i, state in enumerate(states):
                self.assertEqual(state["identity"], dict(case_id=record["case_id"],
                    stage=("BASELINE", "SETUP", "READ", "CLEANUP")[i], ordinal=i))
                self.assertEqual(state["resource_multiplicity"], [])
                payload = {k: v for k, v in state.items() if k != "state_digest"}
                self.assertEqual(state["state_digest"], self.independent_digest(payload))
            for i, edge in enumerate(path["transitions"]):
                self.assertEqual((edge["before_digest"], edge["after_digest"]),
                                 (states[i]["state_digest"], states[i+1]["state_digest"]))
            read, = path["reads"]
            self.assertEqual((read["ordinal"], read["state_digest"]), (2, states[2]["state_digest"]))
            self.assertEqual(read["expected_obligations"], dict(exact_source_rows=True,
                             originating_relationship_proven=False))
            inputs = record["gated_input"]["inputs"]
            for model, field in (("Project", "projects"), ("AppUser", "app_users"), ("Resource", "resources")):
                matching = [r for r in states[2]["rows"] if r["identity"]["model"] == model]
                self.assertEqual({r["values"]["id"] for r in matching}, {r["id"] for r in inputs[field]})
                for row in matching:
                    scalar = next(r for r in inputs[field] if r["id"] == row["values"]["id"])
                    self.assertEqual({k: row["values"][k] for k in scalar}, scalar)
                    self.assertEqual(row["references"], [])
                    self.assertEqual(row["identity"], s.derived_identity(model, row["values"]))
                    self.assertEqual(row["alternate_keys"], s.derived_alternate_keys(model, row["values"]))
                    self.assertEqual(row["collision_keys"], s.derived_collision_keys(model, row["values"]))
                    self.assertEqual(row["expected_row_digest"], s.managed_row_digest(model, row["values"]))
        padded = self.records["B02-RAW-PRESENTATION-DISTINCTION"]["gated_input"]["inputs"]
        for raw in (padded["app_users"][0]["email"], padded["resources"][0]["email"]):
            with self.assertRaisesRegex(s.SafetyError, "UNSAFE_EMAIL"):
                s._synthetic_email(raw)
        with self.assertRaisesRegex(s.SafetyError, "INVALID_TOKEN"):
            s._synthetic(self.records["B02-REQUESTER-FALLBACK-DUPLICATE"]["gated_input"]["inputs"]["app_users"][0]["display_name"])

    def test_v2b2b2a_precise_historical_evidence_scope(self):
        scopes = ("DIRECT_ROOT_RAW_ADDRESS_AND_SOURCE", "ANALOGOUS_REQUESTER_ROOT_ONLY_NULL_NOT_ASSERTED",
            "ANALOGOUS_ASSIGNED_ROOT_ONLY_NULL_NOT_ASSERTED", "PADDED_RAW_BOTH_AND_NORMALIZED_REQUESTER_PRESENTATION",
            "ASSIGNED_ROOT_ONLY_DISTINCT_REQUIREMENT_PROPOSAL_NOT_ASSERTED",
            "MULTI_PROJECT_SCOPE_AND_SHIFT_SET_NOT_DISTINCT_ROOTS_PER_PROJECT",
            "ONE_REQUESTER_ORIGINATING_PROJECTION_LABEL_AND_RAW_EMAIL")
        for i, key in enumerate(self.keys):
            g = self.records[key]["gated_input"]
            reference = g["evidence_reference"]
            self.assertEqual(reference, dict(file="tests/test_sql_communication_canonical_acquisition.py",
                source_blob="0d70a00979a0dae720bbf4af97b845a07f8538cf",
                test_class="SqlCanonicalCommunicationAcquisitionTests",
                test_method="test_requester_duplicate_role_retains_originating_fallback_label" if i == 6
                    else "test_complete_multi_project_raw_authority_and_frozen_round_trip",
                scope=scopes[i], correspondence="ANALOGOUS_BEHAVIOR_ONLY",
                historical_execution=dict(source_head="0d5e86c512ec49882ee3241511048dc67cc6ae2c",
                    tested_commit="89cc7cccf38f8579dabd5575940dd871b431f489",
                    tested_tree="f210de1735b58ebd62b25023554a0f54d621f0b0",
                    workflow_number=3299, run_id=46490818079, job_id=142102677455,
                    attempt=1, outcome="PASS", environment="SQLITE_ACQUISITION")))
            self.assertEqual(g["acquisition_source"]["source_blob"], "69a24bfaeeb7aa4ab8090f6d95e61fe243ecc3a1")

    def test_v2b2b2a_reject_forged_and_self_consistent_incorrect_expectations(self):
        for key, field, change in (
            (self.keys[0], "direct_roles", lambda x: x[0]["identity"].update(id=self.uid(54, 14))),
            (self.keys[0], "originating_relationships", lambda x: x[0].update(requester_user_id=self.uid(54, 14))),
            (self.keys[1], "direct_roles", lambda x: x[0].update(source_row_present=False)),
            (self.keys[2], "direct_roles", lambda x: x[1].update(address_source="APP_USER_EMAIL")),
            (self.keys[3], "direct_roles", lambda x: x[0].update(raw_address=x[0]["presentation_address"])),
            (self.keys[4], "direct_roles", lambda x: x[1]["identity"].update(id=self.uid(58, 2))),
            (self.keys[4], "originating_relationships", lambda x: x[0].update(actual_resource_id=self.uid(58, 3))),
            (self.keys[5], "direct_roles", lambda x: x[2].update(project_id=self.uid(59, 5))),
            (self.keys[6], "direct_roles", lambda x: x[0].update(display_name=self.label(60, 16))),
            (self.keys[6], "direct_roles", lambda x: x.append(copy.deepcopy(x[0]))),
            (self.keys[0], "direct_roles", lambda x: x[1].update(relationship="PROJECT_REQUESTER")),
        ):
            wrong = copy.deepcopy(self.records[key])
            g = wrong["gated_input"]
            change(g["expectation"][field])
            g["expectation_digest"] = self.independent_digest(g["expectation"])
            with self.subTest(case=key, field=field), self.assertRaisesRegex(s.SafetyError, "B02_CASE_MISMATCH"):
                s.validate_b02_positive_case(wrong)
        # Change both relationship input and expected keys, then rehash both.
        wrong = copy.deepcopy(self.records[self.keys[4]])
        g = wrong["gated_input"]
        g["inputs"]["shifts"][0]["resource_id"] = self.uid(58, 2)
        g["expectation"]["originating_relationships"][0]["actual_resource_id"] = self.uid(58, 2)
        g["expectation"]["direct_roles"][1]["identity"]["id"] = self.uid(58, 2)
        g["expectation"]["direct_roles"][1]["raw_address"] = self.email(58, 2)
        g["expectation"]["direct_roles"][1]["presentation_address"] = self.email(58, 2)
        g["expectation"]["direct_roles"][1]["display_name"] = self.label(58, 2)
        for name in ("inputs", "expectation"):
            g["input_digest" if name == "inputs" else "expectation_digest"] = self.independent_digest(g[name])
        with self.assertRaisesRegex(s.SafetyError, "B02_CASE_MISMATCH"):
            s.validate_b02_positive_case(wrong)
        for edits in (dict(tier="T0"), dict(disposition="READY"), dict(physical_status="PASS"),
                      dict(evidence_class="NON_MANAGED_BEHAVIORAL"), dict(fixture={}), dict(grant=True),
                      dict(blocked_by=[])):
            wrong = dict(copy.deepcopy(self.records[self.keys[0]]), **edits)
            with self.assertRaisesRegex(s.SafetyError, "B02_CASE_MISMATCH"):
                s.validate_b02_positive_case(wrong)
        for name in ("input_digest", "expectation_digest"):
            wrong = copy.deepcopy(self.records[self.keys[0]])
            wrong["gated_input"][name] = "0"*64
            with self.assertRaisesRegex(s.SafetyError, "B02_CASE_MISMATCH"):
                s.validate_b02_positive_case(wrong)
        wrong = copy.deepcopy(self.records[self.keys[0]])
        wrong["managed_slice"]["states"][2]["rows"][0]["references"].append({"column": "unknown"})
        with self.assertRaisesRegex(s.SafetyError, "B02_CASE_MISMATCH"):
            s.validate_b02_positive_case(wrong)

    def test_v2b2b2a_preserve_all_56_accepted_records_exact_starting_source(self):
        import hashlib
        source = Path(s.__file__).read_bytes()
        marker = b"\n\n# C1b.2a-V2b.2b.2a: bounded positive B02 standalone specifications."
        parent, found, _ = source.partition(marker)
        self.assertTrue(found)
        self.assertEqual(hashlib.sha1(b"blob " + str(len(parent)).encode() + b"\0" + parent).hexdigest(),
                         "b750248b2dcc42360b089d0ca805930676af7c87")
        namespace = {"__name__": "q869_v2b2b2a_parent", "__file__": s.__file__}
        exec(compile(parent, "q869_v2b2b2a_parent", "exec"), namespace)
        c08 = ("C08-B0899", "C08-B0900", "C08-B0901", "C08-B1802", "C08-S-GLOBAL-EMPTY",
               "C08-S-MULTI-CLASS", "C08-S-OUT-OF-WEEK")
        identity = [key for row in B06B11ScenarioCompilerTests.MATRIX.values() for key in row]
        mpb = [f"{scenario}-{suffix}" for scenario, suffixes in ManagerPopulationBindingScenarioTests.MATRIX.items()
               for suffix in suffixes]
        b05 = ["B05-" + row[1] for row in B05ScenarioCompilerTests.MATRIX + B05ScenarioCompilerTests.GATED]
        self.assertEqual((len(c08), len(identity), len(mpb), len(b05)), (7, 16, 16, 17))
        for name, keys, args in (("compile_c08_scenario_case", c08, ("2030-01-07",)),
                                 ("compile_b06_b11_scenario_case", identity, ()),
                                 ("compile_b01_b03_b04_scenario_case", mpb, ()),
                                 ("compile_b05_scenario_case", b05, ())):
            for key in keys:
                with self.subTest(case=key):
                    self.assertEqual(s.canonical(namespace[name](key, *args)),
                                     s.canonical(getattr(s, name)(key, *args)))


class B02FaultScenarioCompilerTests(unittest.TestCase):
    # Independent table of the authorized omissions and exact comparison gates.
    MATRIX = (
        (61, "MISSING-REQUESTER-ROW", 3, None, 5, "SOURCE_ROW_KEY_COVERAGE",
         "Missing or inexact persisted assignment recipient authority"),
        (62, "MISSING-RESOURCE-ROW", 4, None, 5, "SOURCE_ROW_KEY_COVERAGE",
         "Missing or inexact persisted assignment recipient authority"),
        (63, "MISSING-SHIFT-ROW", 0, None, 2, "ASSIGNMENT_RELATIONSHIP_KEY_COVERAGE",
         "Missing or inexact persisted assignment relationship"),
        (64, "MISSING-REQUIREMENT-ROW", 1, None, 2, "ASSIGNMENT_RELATIONSHIP_KEY_COVERAGE",
         "Missing or inexact persisted assignment relationship"),
        (65, "MISSING-REQUEST-ROW", 2, None, 3, "REQUEST_RELATIONSHIP_KEY_COVERAGE",
         "Missing or inexact persisted requester relationship"),
        (66, "INEXACT-SHIFT-RESOURCE", 0, 2, 2, "ASSIGNMENT_RELATIONSHIP_TUPLE_COMPARISON",
         "Contradictory or inexact persisted assignment relationship"),
        (67, "INEXACT-REQUIREMENT", 1, 2, 2, "ASSIGNMENT_RELATIONSHIP_TUPLE_COMPARISON",
         "Contradictory or inexact persisted assignment relationship"),
        (68, "INEXACT-REQUESTER", 2, 1, 3, "RAW_REQUESTER_CANONICAL_IDENTITY",
         "Invalid canonical recipient identity"),
    )
    READ_COLUMNS = (
        ("Shift", ("id", "resource_requirement_id", "resource_id")),
        ("ResourceRequirement", ("id", "project_id", "workforce_request_id")),
        ("WorkforceRequest", ("id", "requester_user_id", "requester_name")),
        ("AppUser", ("id", "employee_external_id", "business_contact_id", "email", "active", "display_name")),
        ("Resource", ("id", "external_id", "name", "email", "active", "erp_active")),
    )

    @staticmethod
    def uid(ns, slot):
        return "86910000-0000-4000-8000-" + str(ns) + str(slot).zfill(10)

    @staticmethod
    def label(ns, slot):
        return "Q869-B%d-label-%02d" % (ns, slot)

    @staticmethod
    def email(ns, slot):
        return "Q869-B%d-mail-%02d" % (ns, slot) + chr(64) + "example.invalid"

    @staticmethod
    def independent_digest(value):
        import hashlib
        return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
            ensure_ascii=True, allow_nan=False).encode("ascii")).hexdigest()

    @classmethod
    def setUpClass(cls):
        cls.keys = ["B02-" + suffix for _, suffix, *_ in cls.MATRIX]
        cls.records = {key: s.compile_b02_fault_case(key) for key in cls.keys}

    def test_v2b2b2b_inventory_and_unapproved_representation(self):
        records = list(self.records.values())
        self.assertEqual([r["case_id"] for r in s.b02_fault_case_specification()], self.keys)
        self.assertEqual([r["case_id"] for r in s.validate_b02_fault_cases(records[::-1])], self.keys)
        for ns, suffix, *_ in self.MATRIX:
            record = self.records["B02-" + suffix]
            self.assertEqual((record["namespace"], record["scenario"], record["sequence"],
                record["evidence_class"], record["tier"], record["disposition"], record["physical_status"],
                record["fixture"], record["managed_slice"]),
                (ns, "B02", ["S", "R"], "PROFILE_GATED", None, "BLOCKED", "NOT_RUN", None, None))
            self.assertEqual(set(record["blocked_by"]), {
                "CASE_TO_TIER_AUTHORITY", "ALLOCATION_AUTHORITY_UNVERIFIED", "PHYSICAL_EXECUTION",
                "INDEPENDENT_OUTCOME", "DEPLOYMENT_BINDING_UNVERIFIED", "GLOBAL_POPULATION_BACKGROUND_UNVERIFIED",
                "EVIDENCE_DISPOSITION_REVIEW_REQUIRED", "WORKFORCE_REQUEST_PROFILE_GATED",
                "RESOURCE_REQUIREMENT_PROFILE_GATED", "SHIFT_PROFILE_GATED",
                "COMPLETE_ORIGINATING_PROJECTION_PROFILE_GATED"})
            self.assertEqual(record["gated_input"]["unsupported_models"],
                             ["WorkforceRequest", "ResourceRequirement", "Shift"])
            self.assertEqual(record["gated_input"]["observation_representation"], "SYNTHETIC_READ_FAULT_ONLY")
        self.assertEqual(len(s.REVIEWED_PROFILES), 13)
        self.assertTrue({"WorkforceRequest", "ResourceRequirement", "Shift", "RequestLine"}.isdisjoint(s.REVIEWED_PROFILES))
        for invalid in (records[:-1], records + [records[0]], records[:-1] + [records[0]],
                        records[:-1] + [dict(records[-1], case_id="B02-EXACT-RESOURCE-COLLATION")],
                        records[:-1] + [s.compile_b02_positive_case("B02-DIRECT-SOURCE-AUTHORITY")]):
            with self.assertRaisesRegex(s.SafetyError, "B02_FAULT_CASE_INVENTORY"):
                s.validate_b02_fault_cases(invalid)
        for key in ("B02-EXACT-RESOURCE-COLLATION", "B02-CONTRIBUTION-PRESERVATION", "B02-DIRECT-SOURCE-AUTHORITY"):
            with self.assertRaisesRegex(s.SafetyError, "B02_FAULT_CASE_IDENTITY"):
                s.compile_b02_fault_case(key)

    def test_v2b2b2b_fixed_origin_and_complete_scalar_reads(self):
        for ns, suffix, *_ in self.MATRIX:
            with self.subTest(case=suffix):
                data = self.records["B02-" + suffix]["gated_input"]["inputs"]
                u = lambda i: self.uid(ns, i)
                l = lambda i: self.label(ns, i)
                ue = None if ns == 61 else self.email(ns, 4)
                re = None if ns == 62 else self.email(ns, 1)
                self.assertEqual(data["scope"], "B02_POST_ORIGIN_SCALAR_READ_FAULT")
                self.assertEqual(data["week_start"], "2030-01-07")
                self.assertEqual(data["project_ids"], [u(5)])
                self.assertIs(data["persisted_rows_mutated"], False)
                self.assertEqual(data["originating_scalar_rows"], dict(
                    project=dict(id=u(5), number=l(5), name=l(5)),
                    workforce_request=dict(id=u(6), project_id=u(5), requester_user_id=u(4),
                        requester_name=l(6), proposed_resource_id=u(3)),
                    requirement=dict(id=u(7), project_id=u(5), workforce_request_id=u(6),
                        assigned_resource_id=u(2), origin="REQUEST", description=l(7),
                        start_date="2030-01-07", end_date="2030-01-07"),
                    shift=dict(id=u(8), resource_requirement_id=u(7), resource_id=u(1),
                        work_date="2030-01-07", hours="1.00", allocation_type="Flexible"),
                    app_user=dict(id=u(4), employee_external_id=None, business_contact_id=None,
                        email=ue, active=True, display_name=l(4)),
                    resources=[dict(id=u(i), external_id=None, name=l(i),
                        email=re if i == 1 else self.email(ns, i), active=True, erp_active=True)
                        for i in (1, 2, 3)]))
                self.assertEqual(data["originating_assignment"], dict(shift_id=u(8), requirement_id=u(7),
                    project_id=u(5), workforce_request_id=u(6), resource_id=u(1), resource_name=l(1),
                    requester=dict(user_id=u(4), contact_id=None, display_name=l(4), active=True, email=ue),
                    resource_contact=dict(user_id=None, contact_id=None, display_name=l(1), active=True, email=re)))
                expected_rows = ([u(8), u(7), u(1)], [u(7), u(5), u(6)],
                    [u(6), u(4), l(6)], [u(4), None, None, ue, True, l(4)],
                    [u(1), None, l(1), re, True, True])
                self.assertEqual(data["complete_read_plan"], [
                    dict(model=model, match_column="id", columns=list(columns), requested_ids=[row[0]], rows=[row])
                    for (model, columns), row in zip(self.READ_COLUMNS, expected_rows)])

    def test_v2b2b2b_exact_observation_fault_and_rejection_stage(self):
        for ns, suffix, index, field_index, reached, stage, message in self.MATRIX:
            with self.subTest(case=suffix):
                g = self.records["B02-" + suffix]["gated_input"]
                data = g["inputs"]
                expected = copy.deepcopy(data["complete_read_plan"][:reached])
                before = copy.deepcopy(expected[index]["rows"][0])
                model, columns = self.READ_COLUMNS[index]
                after = None if field_index is None else list(before)
                if after is not None:
                    after[field_index] = before[field_index] + " "
                expected[index]["rows"] = [] if after is None else [after]
                self.assertEqual(data["injected_read_prefix"], expected)
                self.assertEqual(data["fault"], dict(model=model, match_column="id", requested_id=before[0],
                    kind="OMIT_ROW" if after is None else "PAD_RELATIONSHIP_VALUE",
                    field=None if after is None else columns[field_index], before_row=before, after_row=after))
                self.assertEqual(g["expectation"]["rejection"], dict(boundary="_capture_assignment_inputs",
                    stage=stage, exception_type="ValueError", message=message,
                    read_models_reached=[m for m, _ in self.READ_COLUMNS[:reached]],
                    recipient_authority_result=None, partial_result_accepted=False,
                    raw_requester_matches_after_trim=True if ns == 68 else None,
                    repair_or_retry_authorized=False))
                if ns in (61, 62):
                    # A NULL email was present in a complete source row.
                    self.assertIsNone(before[3])
                    self.assertEqual(expected[index]["rows"], [])
                    self.assertEqual(len(data["complete_read_plan"][index]["rows"]), 1)
                if ns == 68:
                    self.assertEqual(after[1].strip(), data["originating_assignment"]["requester"]["user_id"])
                    self.assertNotEqual(after[1], before[1])

    def test_v2b2b2b_complete_starting_authority_and_canonical_digests(self):
        for ns, suffix, *_ in self.MATRIX:
            g = self.records["B02-" + suffix]["gated_input"]
            u = lambda i: self.uid(ns, i)
            expected = dict(relationship=dict(project_id=u(5), workforce_request_id=u(6),
                requirement_id=u(7), shift_id=u(8), requester_user_id=u(4), actual_resource_id=u(1),
                requirement_assigned_resource_id=u(2), proposed_resource_id=u(3)),
                roles=[], excluded_direct_resource_ids=[u(2), u(3)])
            for kind, slot, role, channel, source, relationship, absent in (
                    ("USER", 4, "REQUESTER", "TO", "APP_USER_EMAIL", "PROJECT_REQUESTER", ns == 61),
                    ("RESOURCE", 1, "ASSIGNED", "CC", "RESOURCE_EMAIL", "PROJECT_ASSIGNMENT", ns == 62)):
                email = None if absent else self.email(ns, slot)
                expected["roles"].append(dict(identity=dict(kind=kind, id=u(slot)), role=role, channel=channel,
                    relationship=relationship, address_source=source, raw_address=email,
                    presentation_address=email, source_row_present=True, display_name=self.label(ns, slot), active=True))
            self.assertEqual(g["expectation"]["complete_starting_authority"], expected)
            self.assertIs(g["expectation"]["physical_execution_claimed"], False)
            self.assertIs(g["expectation"]["full_composition_evaluated"], False)
            self.assertEqual(g["input_digest"], self.independent_digest(g["inputs"]))
            self.assertEqual(g["expectation_digest"], self.independent_digest(g["expectation"]))

    def test_v2b2b2b_exact_evidence_scope_and_source_identity(self):
        for ns, suffix, *_ in self.MATRIX:
            g = self.records["B02-" + suffix]["gated_input"]
            self.assertEqual(g["acquisition_source"], dict(file="app/infrastructure/sql/communication_canonical_acquisition.py",
                source_blob="69a24bfaeeb7aa4ab8090f6d95e61fe243ecc3a1", method="_capture_assignment_inputs"))
            self.assertEqual(g["read_source"], dict(file="app/infrastructure/sql/communication_recipient_identity.py",
                source_blob="96137af0cd0995976525cd80fe5f58f3bebf1771", method="_read_matches"))
            self.assertEqual(g["identity_source"], dict(file="app/domain/communication_recipient_identity.py",
                source_blob="9c03de71053257cba9bb1d8f8b7c9398edfcdf39", method="RecipientIdentity.__post_init__"))
            self.assertEqual(g["presentation_source"], dict(file="app/infrastructure/sql/project_communication_repository.py",
                source_blob="0f948d4612647eccc8722efbe52c1aa292507b94",
                methods=["list_assignments", "_requester", "_resource_contact"]))
            if ns not in (61, 66):
                self.assertEqual(g["evidence_reference"], dict(scope="SOURCE_DERIVED_OBLIGATION_ONLY",
                    execution_references=[], exact_case_executed=False))
            else:
                self.assertEqual(g["evidence_reference"], dict(
                    scope="OMITTED_APP_USER_OBSERVATION" if ns == 61 else "PADDED_SHIFT_RESOURCE_OBSERVATION",
                    correspondence="ANALOGOUS_FAULT_MECHANISM_ONLY", exact_case_executed=False,
                    file="tests/test_sql_communication_canonical_acquisition.py",
                    source_blob="0d70a00979a0dae720bbf4af97b845a07f8538cf",
                    test_class="SqlCanonicalCommunicationAcquisitionTests",
                    test_method="test_inexact_assignment_relationship_and_missing_raw_address_row_fail_closed",
                    asserted_exception_type="ValueError", asserted_message_regex="persisted assignment",
                    asserted_pool_checkedout=0, execution_references=[
                        dict(source_head="0d5e86c512ec49882ee3241511048dc67cc6ae2c", workflow_number=3299,
                            run_id=46490818079, job_id=142102677455, attempt=1, outcome="PASS", environment="SQLITE_ACQUISITION"),
                        dict(source_head="42b18e6fabffd339f0b04994ead1110c19786bae", workflow_number=3302,
                            run_id=46520768359, job_id=142208697694, attempt=1, outcome="PASS", environment="SQLITE_ACQUISITION")]))

    def test_v2b2b2b_reject_rehashed_coherent_alternative_observations(self):
        # Two spaces instead of one is still the same rejection mechanism;
        # change every duplicated observation field, not the independent oracle.
        for ns, suffix, index, field, *_ in self.MATRIX[-3:]:
            wrong = copy.deepcopy(self.records["B02-" + suffix])
            g = wrong["gated_input"]
            data = g["inputs"]
            data["fault"]["after_row"][field] += " "
            data["injected_read_prefix"][index]["rows"][0][field] += " "
            self.assertEqual(data["fault"]["after_row"], data["injected_read_prefix"][index]["rows"][0])
            g["input_digest"] = self.independent_digest(data)
            with self.assertRaisesRegex(s.SafetyError, "B02_FAULT_CASE_MISMATCH"):
                s.validate_b02_fault_case(wrong)
        # A different starting email is a coherent omitted-row test as well.
        # Update the origin, presentation, complete read, omitted-row metadata
        # and expected starting role consistently; the fault is still omission.
        for ns, key, source, index, role in (
                (61, self.keys[0], "app_user", 3, 0), (62, self.keys[1], "resources", 4, 1)):
            wrong = copy.deepcopy(self.records[key])
            g = wrong["gated_input"]
            data = g["inputs"]
            email = self.email(ns, 4 if ns == 61 else 1)
            row = data["originating_scalar_rows"][source]
            (row if ns == 61 else row[0])["email"] = email
            data["originating_assignment"]["requester" if ns == 61 else "resource_contact"]["email"] = email
            data["complete_read_plan"][index]["rows"][0][3] = email
            data["fault"]["before_row"][3] = email
            self.assertEqual(data["fault"]["before_row"], data["complete_read_plan"][index]["rows"][0])
            self.assertEqual(data["injected_read_prefix"][index]["rows"], [])
            g["expectation"]["complete_starting_authority"]["roles"][role].update(
                raw_address=email, presentation_address=email)
            g["input_digest"] = self.independent_digest(data)
            g["expectation_digest"] = self.independent_digest(g["expectation"])
            with self.assertRaisesRegex(s.SafetyError, "B02_FAULT_CASE_MISMATCH"):
                s.validate_b02_fault_case(wrong)

    def test_v2b2b2b_reject_forged_outcomes_digests_and_authority(self):
        for key in self.keys:
            original = self.records[key]
            for changes in (dict(tier="T0"), dict(disposition="READY"), dict(physical_status="PASS"),
                            dict(evidence_class="NON_MANAGED_BEHAVIORAL"), dict(fixture={}),
                            dict(managed_slice={}), dict(blocked_by=[]), dict(grant=True)):
                with self.assertRaisesRegex(s.SafetyError, "B02_FAULT_CASE_MISMATCH"):
                    s.validate_b02_fault_case(dict(original, **changes))
            for field in ("input_digest", "expectation_digest"):
                wrong = copy.deepcopy(original)
                wrong["gated_input"][field] = "0"*64
                with self.assertRaisesRegex(s.SafetyError, "B02_FAULT_CASE_MISMATCH"):
                    s.validate_b02_fault_case(wrong)
            for changes in (dict(recipient_authority_result={}), dict(partial_result_accepted=True),
                            dict(message="invented exception"), dict(stage="LATER_COMPOSITION"),
                            dict(repair_or_retry_authorized=True)):
                wrong = copy.deepcopy(original)
                g = wrong["gated_input"]
                g["expectation"]["rejection"].update(changes)
                g["expectation_digest"] = self.independent_digest(g["expectation"])
                with self.assertRaisesRegex(s.SafetyError, "B02_FAULT_CASE_MISMATCH"):
                    s.validate_b02_fault_case(wrong)
            wrong = copy.deepcopy(original)
            wrong["gated_input"]["evidence_reference"]["exact_case_executed"] = True
            with self.assertRaisesRegex(s.SafetyError, "B02_FAULT_CASE_MISMATCH"):
                s.validate_b02_fault_case(wrong)

    def test_v2b2b2b_preserve_all_63_accepted_records_exact_starting_source(self):
        import hashlib
        source = Path(s.__file__).read_bytes()
        marker = b"\n\n# C1b.2a-V2b.2b.2b: bounded B02 independent scalar-observation faults."
        parent, found, _ = source.partition(marker)
        self.assertTrue(found)
        self.assertEqual(hashlib.sha1(b"blob " + str(len(parent)).encode() + b"\0" + parent).hexdigest(),
                         "b160fc7b0ee2253e4087287706290609c2201e42")
        namespace = {"__name__": "q869_v2b2b2b_parent", "__file__": s.__file__}
        exec(compile(parent, "q869_v2b2b2b_parent", "exec"), namespace)
        c08 = ("C08-B0899", "C08-B0900", "C08-B0901", "C08-B1802", "C08-S-GLOBAL-EMPTY",
               "C08-S-MULTI-CLASS", "C08-S-OUT-OF-WEEK")
        identity = [key for row in B06B11ScenarioCompilerTests.MATRIX.values() for key in row]
        mpb = [f"{scenario}-{suffix}" for scenario, suffixes in ManagerPopulationBindingScenarioTests.MATRIX.items()
               for suffix in suffixes]
        b05 = ["B05-" + row[1] for row in B05ScenarioCompilerTests.MATRIX + B05ScenarioCompilerTests.GATED]
        positive = ["B02-" + row[1] for row in B02PositiveScenarioCompilerTests.CASES]
        self.assertEqual((len(c08), len(identity), len(mpb), len(b05), len(positive)), (7, 16, 16, 17, 7))
        for name, keys, args in (("compile_c08_scenario_case", c08, ("2030-01-07",)),
                                 ("compile_b06_b11_scenario_case", identity, ()),
                                 ("compile_b01_b03_b04_scenario_case", mpb, ()),
                                 ("compile_b05_scenario_case", b05, ()),
                                 ("compile_b02_positive_case", positive, ())):
            for key in keys:
                with self.subTest(case=key):
                    self.assertEqual(s.canonical(namespace[name](key, *args)),
                                     s.canonical(getattr(s, name)(key, *args)))


class B02FinalScenarioCompilerTests(unittest.TestCase):
    CASES = ("B02-EXACT-RESOURCE-COLLATION", "B02-CONTRIBUTION-PRESERVATION")
    EXACT = "86910000-0000-4000-8000-69ab00000001"
    VARIANT = "86910000-0000-4000-8000-69AB00000001"

    @classmethod
    def setUpClass(cls):
        cls.records = {key: s.compile_b02_final_case(key) for key in cls.CASES}

    @staticmethod
    def uid(ns, slot):
        return "86910000-0000-4000-8000-" + str(ns) + str(slot).zfill(10)

    @staticmethod
    def label(ns, slot):
        return "Q869-B%d-label-%02d" % (ns, slot)

    @staticmethod
    def email(ns, local):
        return "Q869-B%d-%s" % (ns, local) + chr(64) + "example.invalid"

    @staticmethod
    def digest(value):
        import hashlib
        return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
            ensure_ascii=True, allow_nan=False).encode("ascii")).hexdigest()

    @staticmethod
    def root(kind, key):
        return {"kind": kind, "id": key}

    def test_v2b2b2c_fixed_inventory_and_retained_blockers(self):
        records = list(self.records.values())
        self.assertEqual([r["case_id"] for r in s.b02_final_case_specification()], list(self.CASES))
        self.assertEqual([r["case_id"] for r in s.validate_b02_final_cases(records[::-1])], list(self.CASES))
        for ns, key in enumerate(self.CASES, 69):
            row = self.records[key]
            self.assertEqual((row["namespace"], row["scenario"], row["sequence"], row["obligation_source"],
                row["evidence_class"], row["tier"], row["disposition"], row["physical_status"],
                row["fixture"], row["managed_slice"]),
                (ns, "B02", ["S", "R"], "RUNBOOK_B02", "PROFILE_GATED", None, "BLOCKED", "NOT_RUN", None, None))
            self.assertEqual(row["reason"], "B02_CASE_TO_TIER_AUTHORITY_UNSPECIFIED")
            extra = {"RESOURCE_ID_COMPARISON_PHYSICAL_UNVERIFIED"} if ns == 69 else {"APP_USER_EMAIL_SHAPE_PROFILE_GATED"}
            self.assertEqual(set(row["blocked_by"]), {
                "CASE_TO_TIER_AUTHORITY", "ALLOCATION_AUTHORITY_UNVERIFIED", "PHYSICAL_EXECUTION",
                "INDEPENDENT_OUTCOME", "DEPLOYMENT_BINDING_UNVERIFIED", "GLOBAL_POPULATION_BACKGROUND_UNVERIFIED",
                "EVIDENCE_DISPOSITION_REVIEW_REQUIRED", "WORKFORCE_REQUEST_PROFILE_GATED",
                "RESOURCE_REQUIREMENT_PROFILE_GATED", "SHIFT_PROFILE_GATED",
                "COMPLETE_ORIGINATING_PROJECTION_PROFILE_GATED", "RESOURCE_EMAIL_SHAPE_PROFILE_GATED"} | extra)
            g = row["gated_input"]
            self.assertEqual(g["unsupported_models"], ["WorkforceRequest", "ResourceRequirement", "Shift"])
            self.assertEqual(g["unsupported_fields"], {"Resource.email": "UNSAFE_EMAIL"} if ns == 69 else
                {"AppUser.email": "UNSAFE_EMAIL", "Resource.email": "UNSAFE_EMAIL"})
            self.assertEqual(g["input_digest"], self.digest(g["inputs"]))
            self.assertEqual(g["expectation_digest"], self.digest(g["expectation"]))
            self.assertFalse(g["expectation"]["physical_execution_claimed"])
            self.assertFalse(g["expectation"]["integrated_outcome_evaluated"])
        self.assertEqual(len(s.REVIEWED_PROFILES), 13)
        self.assertTrue({"WorkforceRequest", "ResourceRequirement", "Shift", "RequestLine"}.isdisjoint(s.REVIEWED_PROFILES))
        for invalid in ([], records[:1], records + records[:1], records[:1]*2,
                        records[:1] + [s.compile_b02_fault_case("B02-MISSING-SHIFT-ROW")],
                        records[:1] + [dict(records[1], case_id="B07-UNAUTHORIZED")]):
            with self.assertRaisesRegex(s.SafetyError, "B02_FINAL_CASE_INVENTORY"):
                s.validate_b02_final_cases(invalid)
        with self.assertRaisesRegex(s.SafetyError, "B02_FINAL_CASE_IDENTITY"):
            s.compile_b02_final_case("B02-MISSING-SHIFT-ROW")

    def test_v2b2b2c_independent_origin_source_and_actual_shift_authority(self):
        for ns, key in enumerate(self.CASES, 69):
            with self.subTest(case=key):
                g = self.records[key]["gated_input"]
                d = g["inputs"]
                u = lambda slot: self.uid(ns, slot)
                l = lambda slot: self.label(ns, slot)
                exact = self.EXACT if ns == 69 else u(1)
                emp = None if ns == 69 else "Q869-B70-employee"
                shared = self.email(ns, "shared")
                user_raw = self.email(ns, "requester") if ns == 69 else " " + shared + " "
                raw = " " + self.email(ns, "assigned") + " "
                user = dict(id=u(4), employee_external_id=emp, business_contact_id=None,
                            display_name=l(4), email=user_raw, active=True)
                resources = [dict(id=exact, external_id=emp, name=l(1), email=raw, active=True, erp_active=True)]
                keys = [(7, 8, exact)]
                if ns == 70:
                    resources += [dict(id=u(2), external_id=None, name=l(2), email=shared.lower(),
                                       active=True, erp_active=True),
                                  dict(id=u(3), external_id=None, name=l(3), email=None, active=True, erp_active=True)]
                    keys += [(17, 18, u(2)), (27, 28, u(3))]
                self.assertEqual(d["scope"], "B02_STANDALONE_SCALAR_SPECIFICATION")
                self.assertEqual(d["week_start"], "2030-01-07")
                self.assertEqual(d["project_ids"], [u(5)])
                self.assertEqual(d["originating_scalar_rows"], dict(
                    projects=[dict(id=u(5), number=l(5), name=l(5))],
                    workforce_requests=[dict(id=u(6), project_id=u(5), requester_user_id=u(4),
                                             requester_name=l(6), proposed_resource_id=None)],
                    resource_requirements=[dict(id=u(q), project_id=u(5), workforce_request_id=u(6),
                        assigned_resource_id=r, origin="REQUEST", description=l(q),
                        start_date="2030-01-07", end_date="2030-01-07") for q, sh, r in keys],
                    shifts=[dict(id=u(sh), resource_requirement_id=u(q), resource_id=r,
                        work_date="2030-01-07", hours="1.00", allocation_type="Flexible") for q, sh, r in keys],
                    app_users=[user], resources=resources))
                self.assertEqual(d["originating_assignments"], [
                    dict(project_id=u(5), workforce_request_id=u(6), requirement_id=u(q), shift_id=u(sh),
                        resource_id=r, resource_name=res["name"],
                        requester=dict(user_id=u(4), contact_id=None, display_name=l(4), active=True,
                                       email=user_raw.strip()),
                        resource_contact=dict(user_id=None, contact_id=None, display_name=res["name"], active=True,
                                              email=None if res["email"] is None else res["email"].strip()))
                    for (q, sh, r), res in zip(keys, resources)])
                self.assertEqual(d["exact_identity_facts"], dict(
                    users=[dict(user_id=u(4), employee_external_id=emp, business_contact_id=None)],
                    resources=[dict(resource_id=r["id"], employee_external_id=r["external_id"]) for r in resources],
                    contacts=[]))
                self.assertEqual(g["expectation"]["originating_relationships"], [
                    dict(project_id=u(5), workforce_request_id=u(6), requirement_id=u(q), shift_id=u(sh),
                         requester_user_id=u(4), actual_resource_id=r) for q, sh, r in keys])
                self.assertEqual(d["manager_and_nomination_candidates"], [])
                self.assertIsNone(d["generator"])
                self.assertEqual(d["composition_scope"], dict(competency_id=u(90), population_complete=True,
                    employees=[], hypothetical_only=True, actual_population_authority=False))
                self.assertNotIn(self.VARIANT, [r["id"] for r in resources])

    def test_v2b2b2c_exact_match_column_filter_not_permissive_comparison(self):
        g = self.records[self.CASES[0]]["gated_input"]
        d, e = g["inputs"], g["expectation"]
        exact, variant = self.EXACT, self.VARIANT
        raw = " " + self.email(69, "assigned") + " "
        exact_row = [exact, None, self.label(69, 1), raw, True, True]
        variant_row = [variant, None, self.label(69, 11), self.email(69, "variant"), True, True]
        self.assertNotEqual(exact, variant)
        self.assertEqual(exact.casefold(), variant.casefold())
        queries = [
            dict(boundary="DIRECT_ASSIGNED_READ", columns=["id", "external_id", "name", "email", "active", "erp_active"],
                match_column="id", requested_ids=[exact], permissive_returned_rows=[variant_row, exact_row]),
            dict(boundary="IDENTITY_ROOT_READ", columns=["id", "external_id"], match_column="id",
                requested_ids=[exact], permissive_returned_rows=[[variant, None], [exact, None]])]
        self.assertEqual(d["comparison_queries"], queries)
        self.assertEqual(d["comparison_shape"], dict(kind="HYPOTHETICAL_PERMISSIVE_QUERY_RESULTS",
            physical_coexistence_claimed=False, separate_stable_link_to_variant=False,
            actual_sqlserver_collation_verified=False))
        self.assertEqual(e["exact_filtered_rows"], [[exact_row], [[exact, None]]])
        for query, expected in zip(queries, e["exact_filtered_rows"]):
            column = query["columns"].index(query["match_column"])
            exact_keys = set(query["requested_ids"])
            returned = query["permissive_returned_rows"]
            for rows in (returned, returned[::-1], returned[1:]):
                self.assertEqual([r for r in rows if r[column] in exact_keys], expected)
            self.assertEqual([r for r in returned[:1] if r[column] in exact_keys], [])
            self.assertEqual(len([r for r in returned if r[column].casefold() == exact.casefold()]), 2)
        self.assertEqual(e["direct_assigned_ids"], [exact])
        self.assertEqual(e["excluded_resource_ids"], [variant])
        self.assertEqual(e["identity_evidence"], dict(resources=[dict(resource_id=exact, employee_external_id=None)],
            contacts=[], users=[dict(user_id=self.uid(69, 4), employee_external_id=None, business_contact_id=None)]))
        self.assertTrue(e["exclusion_limited_to_no_independent_stable_link"])
        self.assertTrue(e["variant_only_cannot_supply_exact_root"])
        self.assertFalse(e["composition_evaluated"])

    def test_v2b2b2c_independent_raw_roles_observations_and_transport_contributions(self):
        for ns, key in enumerate(self.CASES, 69):
            g = self.records[key]["gated_input"]
            e = g["expectation"]
            u = lambda slot: self.uid(ns, slot)
            p = u(5)
            shared = self.email(ns, "shared")
            first = self.EXACT if ns == 69 else u(1)
            ur, rr = self.root("USER", u(4)), self.root("RESOURCE", first)
            rows = [
                (ur, 4, "REQUESTER", "TO", "APP_USER_EMAIL", "PROJECT_REQUESTER",
                 self.email(ns, "requester") if ns == 69 else " " + shared + " ",
                 self.email(ns, "requester") if ns == 69 else shared, ur if ns == 69 else rr),
                (rr, 1, "ASSIGNED", "CC", "RESOURCE_EMAIL", "PROJECT_ASSIGNMENT",
                 " " + self.email(ns, "assigned") + " ", self.email(ns, "assigned"), rr)]
            if ns == 70:
                second, third = self.root("RESOURCE", u(2)), self.root("RESOURCE", u(3))
                rows += [(second, 2, "ASSIGNED", "CC", "RESOURCE_EMAIL", "PROJECT_ASSIGNMENT",
                          shared.lower(), shared.lower(), second),
                         (third, 3, "ASSIGNED", "CC", "RESOURCE_EMAIL", "PROJECT_ASSIGNMENT", None, None, third)]
            candidates, evidence, contributions = [], [], []
            for identity, slot, role, channel, source, relationship, raw, resolved, canonical_root in rows:
                name = self.label(ns, slot)
                resolution = {"address": resolved, "failure": "MISSING" if resolved is None else None}
                candidates.append(dict(primary=dict(identity=identity, display_name=name, role=role, channel=channel,
                    email=raw, address_source=source, active=True), resource_fallback=None,
                    observations=[dict(source=source, record=identity, scope="CURRENT",
                                       raw_address=raw, resolution=resolution)]))
                evidence.append(dict(project_id=p, identity=identity, role=role, relationship=relationship))
                contributions.append(dict(identity=identity, display_name=name, role=role,
                    requested_channel=channel, address_source=source, resolution=resolution,
                    canonical_identity=canonical_root))
            self.assertEqual(e["message_inputs"], dict(project_id=p, candidates=candidates,
                role_evidence=evidence, nomination_source=dict(project_id=p, source_kind="CANONICAL_PERSISTED", contact_ids=[])))
            if ns == 69:
                continue
            # Independent facts, not common email, authorize USER/first Resource equivalence.
            facts = g["inputs"]["exact_identity_facts"]
            user_key = facts["users"][0]["employee_external_id"]
            self.assertEqual(user_key, facts["resources"][0]["employee_external_id"])
            self.assertTrue(user_key)
            self.assertIsNone(facts["resources"][1]["employee_external_id"])
            self.assertEqual(e["identity_equivalence"], dict(canonical_roots=[rr, rr, second, third],
                requester_and_first_assigned_equivalent=True,
                requester_and_shared_address_resource_equivalent=False, ambiguous=[]))
            self.assertNotEqual(contributions[0]["resolution"]["address"], contributions[1]["resolution"]["address"])
            self.assertNotEqual(contributions[0]["canonical_identity"], contributions[2]["canonical_identity"])
            self.assertEqual(contributions[0]["resolution"]["address"].casefold(),
                             contributions[2]["resolution"]["address"].casefold())
            self.assertEqual(e["deduplication"], dict(identity_suppressed_roots=[rr],
                address_suppressed_roots=[second], unusable_roots=[third]))
            expected_message = dict(project_id=p, recipients=[dict(channel="TO", address=shared,
                selected=contributions[0], contributions=contributions[:3])], mandatory=[],
                unusable_existing=[contributions[3]], mandatory_complete=True)
            self.assertEqual(e["current_resolution"], [expected_message])
            self.assertEqual(e["messages"], [expected_message])
            self.assertEqual(e["frozen_obligations"], dict(request_provenance_version=5,
                request_provenance_complete=True, raw_observations_retained=True, exact_role_evidence_retained=True,
                canonical_contribution_identities_retained=True, unusable_evidence_retained=True,
                reconstruct_from_frozen_inputs=True, full_payload_and_fingerprint_round_trip_required=True,
                actual_full_projection_round_trip_claimed=False))

    def test_v2b2b2c_evidence_source_identity_and_scope(self):
        expected_sources = {
            "acquisition": ("app/infrastructure/sql/communication_canonical_acquisition.py", "69a24bfaeeb7aa4ab8090f6d95e61fe243ecc3a1", ["_capture_assignment_inputs", "acquire_canonical_current_projection"]),
            "read": ("app/infrastructure/sql/communication_recipient_identity.py", "96137af0cd0995976525cd80fe5f58f3bebf1771", ["_read_matches", "read_recipient_identity_evidence"]),
            "presentation": ("app/infrastructure/sql/project_communication_repository.py", "0f948d4612647eccc8722efbe52c1aa292507b94", ["list_assignments", "_requester", "_resource_contact"]),
            "identity": ("app/domain/communication_recipient_identity.py", "9c03de71053257cba9bb1d8f8b7c9398edfcdf39", ["build_recipient_identity_index_v1"]),
            "composition": ("app/domain/communication_recipient_composition.py", "6259e09c7581e393e2fa3d12cfc6f8d9d1648447", ["compose_mandatory_recipients_v1"]),
            "resolution": ("app/domain/superintendent_recipient_resolution.py", "89a60c5eae4d8966e29ee573222ae35fc3847942", ["resolve_address_v1"]),
            "authority": ("app/domain/communication_recipient_authority.py", "371d24ebb5a920eb5e141c1dccd774e372dcc878", ["RecipientAddressObservation"]),
            "provenance": ("app/domain/communication_recipient_provenance.py", "f5aabfef513e9f99bae85fc046d4bdce05750c06", ["RecipientAuthorityInput", "MessageRecipientInputs", "RecipientPolicyContext"]),
            "serialization": ("app/domain/project_communication_messages.py", "99192aaedbe2069558f99ac1d400080220b404c9", ["serialize_project_projection", "deserialize_project_projection", "project_projection_fingerprint"]),
            "physical_model": ("app/infrastructure/sql/models.py", "a0ec48d43d74cce84fa833df58d25e1f326d6dc3", ["Resource"])}
        ac = ("test_sql_communication_canonical_acquisition", "0d70a00979a0dae720bbf4af97b845a07f8538cf",
              "SqlCanonicalCommunicationAcquisitionTests")
        au = ("test_communication_recipient_source_authority", "5462a03a841ee33c4110234a371e7aa3579d10c9",
              "RecipientSourceAuthorityTests")
        pr = ("test_communication_recipient_provenance", "629229f840946e3c64dbaaa4b7ca96bf69f6075a",
              "RecipientPolicyContextTests")
        matrix = (
            [(ac, "test_collation_variant_resource_not_added_to_exact_assigned_authority",
              "SQLITE_NOCASE_EXACT_ASSIGNED_RAW_ADDRESS_AND_VARIANT_ABSENT_FROM_RESOURCE_FACTS",
              142102677455, 142365048236, "SQLITE_ACQUISITION")],
            [(ac, "test_complete_multi_project_raw_authority_and_frozen_round_trip",
              "DIRECT_REQUESTER_ASSIGNED_RAW_ADDRESS_SOURCE_AND_PROJECTION_ROUND_TRIP_NOT_ALL_CONTRIBUTIONS",
              142102677455, 142365048236, "SQLITE_ACQUISITION"),
             (au, "test_combined_valid_assignment_retains_every_role",
              "REQUESTER_AND_VALID_ASSIGNED_ROLES_RETAINED_AMONG_OTHER_LINKED_ROLES",
              142102677431, 142365048259, "PURE_PYTHON_DOMAIN"),
             (au, "test_combined_roles_nomination_and_address_deduplication",
              "REQUESTER_RETAINED_NULL_ASSIGNED_UNUSABLE_ROLE_EVIDENCE_AND_CONTEXT_ROUND_TRIP",
              142102677431, 142365048259, "PURE_PYTHON_DOMAIN"),
             (pr, "test_effective_authority_roles_and_distinct_shared_address",
              "SHARED_ADDRESS_DISTINCT_CANONICAL_IDENTITIES_AND_SERIALIZED_CONTRIBUTIONS_NOT_EXACT_DIRECT_PAIR",
              142102677455, 142365048236, "PURE_PYTHON_DOMAIN")])
        for key, items in zip(self.CASES, matrix):
            g = self.records[key]["gated_input"]
            self.assertEqual(g["source_references"], {k: dict(file=v[0], source_blob=v[1], methods=v[2])
                                                     for k,v in expected_sources.items()})
            expected = []
            for (file, blob, cls), method, scope, old_job, new_job, env in items:
                expected.append(dict(file="tests/" + file + ".py", source_blob=blob, test_class=cls,
                    test_method=method, scope=scope, correspondence="ANALOGOUS_BEHAVIOR_ONLY", exact_case_executed=False,
                    execution_references=[
                        dict(source_head="0d5e86c512ec49882ee3241511048dc67cc6ae2c", workflow_number=3299,
                            run_id=46490818079, job_id=old_job, attempt=1, outcome="PASS", environment=env),
                        dict(source_head="68a1b07b5067fe534e9766a5803bd8fead130a50", workflow_number=3303,
                            run_id=46566003772, job_id=new_job, attempt=1, outcome="PASS", environment=env)]))
            self.assertEqual(g["evidence_references"], expected)

    def test_v2b2b2c_coherent_rehashed_alternatives_rejected(self):
        # Change all instances of the hypothetical variant consistently; it
        # remains a nonexact comparison-equivalent key, not an inconsistent record.
        # Change every raw/normalized shared address spelling in both sides of
        # the second oracle; identity and transport relations remain coherent.
        for key, replacements in (
                (self.CASES[0], [(self.VARIANT, "86910000-0000-4000-8000-69Ab00000001")]),
                (self.CASES[1], [(self.email(70, "shared"), self.email(70, "alternate")),
                                 (self.email(70, "shared").lower(), self.email(70, "alternate").lower())])):
            wrong = copy.deepcopy(self.records[key])
            g = wrong["gated_input"]
            for field in ("inputs", "expectation"):
                original = json.dumps(g[field])
                changed = original
                for old, new in replacements:
                    changed = changed.replace(old, new)
                self.assertNotEqual(original, changed)
                g[field] = json.loads(changed)
                g["input_digest" if field == "inputs" else "expectation_digest"] = self.digest(g[field])
            with self.assertRaisesRegex(s.SafetyError, "B02_FINAL_CASE_MISMATCH"):
                s.validate_b02_final_case(wrong)

    def test_v2b2b2c_reject_forged_authority_and_contribution_loss(self):
        for key in self.CASES:
            original = self.records[key]
            for changes in (dict(tier="T0"), dict(disposition="READY"), dict(physical_status="PASS"),
                            dict(evidence_class="NON_MANAGED_BEHAVIORAL"), dict(fixture={}), dict(managed_slice={}),
                            dict(blocked_by=[]), dict(grant=True)):
                with self.assertRaisesRegex(s.SafetyError, "B02_FINAL_CASE_MISMATCH"):
                    s.validate_b02_final_case(dict(original, **changes))
            for field in ("input_digest", "expectation_digest"):
                wrong = copy.deepcopy(original)
                wrong["gated_input"][field] = "0"*64
                with self.assertRaisesRegex(s.SafetyError, "B02_FINAL_CASE_MISMATCH"):
                    s.validate_b02_final_case(wrong)
            wrong = copy.deepcopy(original)
            wrong["gated_input"]["evidence_references"][0]["exact_case_executed"] = True
            with self.assertRaisesRegex(s.SafetyError, "B02_FINAL_CASE_MISMATCH"):
                s.validate_b02_final_case(wrong)
        for mutation in ("variant", "raw", "role", "contribution", "unusable", "channel", "canonical", "address"):
            wrong = copy.deepcopy(self.records[self.CASES[0] if mutation == "variant" else self.CASES[1]])
            g = wrong["gated_input"]
            e = g["expectation"]
            if mutation == "variant":
                e["identity_evidence"]["resources"].append(dict(resource_id=self.VARIANT, employee_external_id=None))
            elif mutation == "raw":
                e["message_inputs"]["candidates"][0]["observations"][0]["raw_address"] = self.email(70, "forged")
            elif mutation == "role":
                e["message_inputs"]["role_evidence"].pop()
            else:
                for field in ("current_resolution", "messages"):
                    m = e[field][0]
                    r = m["recipients"][0]
                    if mutation == "contribution":
                        r["contributions"].pop(1)
                    elif mutation == "unusable":
                        m["unusable_existing"] = []
                    elif mutation == "channel":
                        r["channel"] = "CC"
                    elif mutation == "canonical":
                        r["contributions"][2]["canonical_identity"] = r["selected"]["canonical_identity"]
                    else:
                        r["address"] = self.email(70, "assigned")
            g["expectation_digest"] = self.digest(e)
            with self.subTest(mutation=mutation), self.assertRaisesRegex(s.SafetyError, "B02_FINAL_CASE_MISMATCH"):
                s.validate_b02_final_case(wrong)

    def test_v2b2b2c_preserve_all_71_accepted_records_exact_starting_source(self):
        import hashlib
        source = Path(s.__file__).read_bytes()
        marker = b"\n\n# C1b.2a-V2b.2b.2c: final bounded B02 specification controls."
        parent, found, _ = source.partition(marker)
        self.assertTrue(found)
        self.assertEqual(hashlib.sha1(b"blob " + str(len(parent)).encode() + b"\0" + parent).hexdigest(),
                         "bf5abf75356ee38d11dc995c18eaed4ddc0a0c1d")
        namespace = {"__name__": "q869_v2b2b2c_parent", "__file__": s.__file__}
        exec(compile(parent, "q869_v2b2b2c_parent", "exec"), namespace)
        c08 = ("C08-B0899", "C08-B0900", "C08-B0901", "C08-B1802", "C08-S-GLOBAL-EMPTY",
               "C08-S-MULTI-CLASS", "C08-S-OUT-OF-WEEK")
        identity = [key for row in B06B11ScenarioCompilerTests.MATRIX.values() for key in row]
        mpb = [f"{scenario}-{suffix}" for scenario, suffixes in ManagerPopulationBindingScenarioTests.MATRIX.items()
               for suffix in suffixes]
        b05 = ["B05-" + row[1] for row in B05ScenarioCompilerTests.MATRIX + B05ScenarioCompilerTests.GATED]
        positive = ["B02-" + row[1] for row in B02PositiveScenarioCompilerTests.CASES]
        faults = ["B02-" + row[1] for row in B02FaultScenarioCompilerTests.MATRIX]
        self.assertEqual((len(c08), len(identity), len(mpb), len(b05), len(positive), len(faults)),
                         (7, 16, 16, 17, 7, 8))
        for name, keys, args in (("compile_c08_scenario_case", c08, ("2030-01-07",)),
                                 ("compile_b06_b11_scenario_case", identity, ()),
                                 ("compile_b01_b03_b04_scenario_case", mpb, ()),
                                 ("compile_b05_scenario_case", b05, ()),
                                 ("compile_b02_positive_case", positive, ()),
                                 ("compile_b02_fault_case", faults, ())):
            for key in keys:
                with self.subTest(case=key):
                    self.assertEqual(s.canonical(namespace[name](key, *args)),
                                     s.canonical(getattr(s, name)(key, *args)))


class B07ComparisonScenarioTests(unittest.TestCase):
    MATRIX = (
        (71, "ID-CASE", "ID", "CASE"),
        (72, "ID-ACCENT", "ID", "ACCENT"),
        (73, "ID-TRAILING-SPACE", "ID", "TRAILING_SPACE"),
    )

    @classmethod
    def setUpClass(cls):
        cls.keys = ["B07-" + suffix for _, suffix, _, _ in cls.MATRIX]
        cls.records = {key: s.compile_b07_case(key) for key in cls.keys}

    @staticmethod
    def uid(ns, slot):
        return "86910000-0000-4000-8000-" + str(ns) + str(slot).zfill(10)

    @staticmethod
    def digest(value):
        import hashlib
        return hashlib.sha256(json.dumps(value, ensure_ascii=True, sort_keys=True,
            separators=(",", ":"), allow_nan=False).encode("ascii")).hexdigest()

    def test_v2b2b3_fixed_inventory_and_no_admission(self):
        records = list(self.records.values())
        self.assertEqual([r["case_id"] for r in s.b07_case_specification()], self.keys)
        self.assertEqual([r["case_id"] for r in s.validate_b07_cases(records[::-1])], self.keys)
        for ns, suffix, boundary, variant in self.MATRIX:
            row = self.records["B07-" + suffix]
            self.assertEqual((row["namespace"], row["scenario"], row["sequence"], row["boundary"], row["variant"],
                row["obligation_source"], row["tier"], row["disposition"], row["physical_status"]),
                (ns, "B07", ["S", "R"], boundary, variant, "RUNBOOK_B07", None, "BLOCKED", "NOT_RUN"))
            self.assertEqual(row["evidence_class"], "PROFILE_GATED")
            self.assertIsNone(row["fixture"])
            self.assertIsNotNone(row["managed_slice"])
            self.assertEqual(row["reason"], "B07_CASE_TO_TIER_AUTHORITY_UNSPECIFIED")
            extra = {"HYPOTHETICAL_COMPARISON_ROWS_NOT_ADMITTED", "RAW_TEXTUAL_ID_PROFILE_GATED"}
            self.assertEqual(set(row["blocked_by"]), {
                "CASE_TO_TIER_AUTHORITY", "ALLOCATION_AUTHORITY_UNVERIFIED", "PHYSICAL_EXECUTION",
                "INDEPENDENT_OUTCOME", "DEPLOYMENT_BINDING_UNVERIFIED", "GLOBAL_POPULATION_BACKGROUND_UNVERIFIED",
                "EVIDENCE_DISPOSITION_REVIEW_REQUIRED", "DEPLOYED_COMPARISON_UNVERIFIED",
                "PHYSICAL_COLLISION_AND_FK_AUTHORITY_UNVERIFIED"} | extra)
            o = row["observations"]
            self.assertEqual(o["input_digest"], self.digest(o["inputs"]))
            self.assertEqual(o["expectation_digest"], self.digest(o["expectation"]))
            self.assertEqual(o["expectation"]["resource_multiplicity"], [])
        for invalid in ([], records[:-1], records+records[:1], records[:-1]+records[:1],
                        records[:-1]+[dict(records[-1], case_id="B08-UNAUTHORIZED")]):
            with self.assertRaisesRegex(s.SafetyError, "B07_CASE_INVENTORY"):
                s.validate_b07_cases(invalid)
        with self.assertRaisesRegex(s.SafetyError, "B07_CASE_IDENTITY"):
            s.compile_b07_case("B08-UNAUTHORIZED")

    def test_v2b2b3_independent_exact_identity_query_matrix(self):
        from app.infrastructure.sql import communication_recipient_identity as reader
        from unittest.mock import Mock
        for ns, suffix, _, _ in self.MATRIX:
            o = self.records["B07-" + suffix]["observations"]
            d, e = o["inputs"], o["expectation"]
            p = "Q869-B%d" % ns
            u = lambda slot: self.uid(ns, slot)
            exact = p+"-employee"
            other = {71:p+"-EMPLOYEE",72:p+"-employ\u00e9e",73:p+"-employee "}[ns]
            raw = "86910000-0000-4000-8000-71ab00000001" if ns == 71 else p+"-id-e"
            raw_other = {71:"86910000-0000-4000-8000-71AB00000001",72:p+"-id-\u00e9",73:raw+" "}[ns]
            self.assertEqual((d["employee_exact"],d["employee_variant"]), (exact,other))
            self.assertEqual(d["raw_textual_id_control"],dict(exact=raw,variant=raw_other,managed_admission_claimed=False))
            self.assertTrue(d["hypothetical_comparison"])
            self.assertFalse(d["physical_coexistence_of_candidate_rows_claimed"])
            self.assertFalse(e["physical_comparison_claimed"])
            fixed = (
                ("Resource","id external_id","external_id",exact,[u(1),exact],[u(11),other]),
                ("BusinessContact","id external_system external_entity external_id","external_id",exact,
                 [u(3),"RESOURCEPLANNER","EMPLOYEE",exact],[u(13),"RESOURCEPLANNER","EMPLOYEE",other]),
                ("AppUser","id employee_external_id business_contact_id","employee_external_id",exact,
                 [u(4),exact,None],[u(14),other,None]),
                ("Resource","id external_id","id",raw,[raw,None],[raw_other,None]),
                ("BusinessContact","id external_system external_entity external_id","id",raw,
                 [raw,None,None,None],[raw_other,None,None,None]),
                ("AppUser","id employee_external_id business_contact_id","id",raw,
                 [raw,None,None],[raw_other,None,None]),
                ("AppUser","id employee_external_id business_contact_id","business_contact_id",raw,
                 [u(4),None,raw],[u(14),None,raw_other]),
            )
            self.assertEqual(d["comparison_queries"], [dict(model=model,columns=columns.split(),
                match_column=match,requested_keys=[key],hypothetical_returned_rows=[bad,good])
                for model,columns,match,key,good,bad in fixed])
            self.assertEqual(e["exact_filtered_rows"],[[row[4]] for row in fixed])
            for model, cols, match, key, good, bad in fixed:
                columns=tuple(getattr(getattr(reader,model),c) for c in cols.split())
                selected=columns[cols.split().index(match)]
                for returned, expected in (([bad,good],[good]),([good,bad],[good]),([good],[good]),([bad],[]),([],[])):
                    session=Mock()
                    session.execute.return_value=returned
                    self.assertEqual(list(reader._read_matches(session,columns,selected,{key})),expected)
                    session.execute.assert_called_once()
                    stmt=session.execute.call_args.args[0]
                    self.assertEqual([c.name for c in stmt.selected_columns],cols.split())
                    self.assertEqual(list(stmt.compile().params.values()),[[key]])

    def test_v2b2b3_actual_closure_and_domain_stable_link_controls(self):
        from app.infrastructure.sql import communication_recipient_identity as reader
        from app.domain.communication_recipient_identity import RecipientIdentity
        from dataclasses import asdict
        from unittest.mock import Mock
        for ns,suffix,_,_ in self.MATRIX:
            o=self.records["B07-"+suffix]["observations"]
            d,e=o["inputs"],o["expectation"]
            u=lambda slot:self.uid(ns,slot)
            p="Q869-B%d" % ns
            exact=p+"-employee"
            variant={71:p+"-EMPLOYEE",72:p+"-employ\u00e9e",73:p+"-employee "}[ns]
            rr,cr,ur=[dict(kind=k,id=u(i)) for k,i in (("RESOURCE",1),("CONTACT",3),("USER",4))]
            initial=dict(resources=[dict(resource_id=u(1),employee_external_id=exact)],
                contacts=[dict(contact_id=u(3),external_system="RESOURCEPLANNER",external_entity="EMPLOYEE",external_id=variant)],
                users=[dict(user_id=u(4),employee_external_id=variant,business_contact_id=u(3))])
            linked=copy.deepcopy(initial)
            linked["users"][0]["employee_external_id"]=exact
            self.assertEqual(d["roots"],[rr,cr,ur])
            self.assertEqual(d["identity_facts"],initial)
            self.assertEqual(d["independently_linked_facts"],linked)
            self.assertEqual(e["canonical_roots"],[rr,cr,cr])
            self.assertEqual(e["independently_requested_identity_roots"],[rr,cr,ur])
            self.assertEqual(e["resource_only_closure"],dict(roots=[rr],canonical_roots=[rr],excluded_unlinked_roots=[cr,ur]))
            self.assertEqual(e["independently_linked"],dict(closure_roots=[rr,cr,ur],
                ambiguous=[rr,cr,ur] if ns!=73 else [],canonical_roots=[rr,cr,ur] if ns!=73 else [rr,rr,rr]))
            self.assertEqual((e["resource_equivalent_to_variant_contact"],e["resource_equivalent_to_variant_user"],
                e["explicit_contact_user_equivalent"],e["variant_employee_key_usable"]),(False,False,True,ns!=73))
            self.assertEqual(e["ambiguous"],[])
            def acquire(facts, roots):
                # Return all hypothetical scalar rows of the selected table.
                # The production exact-match helper, not this double, filters.
                rows={"resources":[tuple(r.values()) for r in facts["resources"]],
                      "business_contacts":[tuple(r.values()) for r in facts["contacts"]],
                      "app_users":[tuple(r.values()) for r in facts["users"]]}
                session=Mock()
                session.execute.side_effect=lambda statement: rows[list(statement.selected_columns)[0].table.name]
                evidence=reader.read_recipient_identity_evidence(session,[RecipientIdentity(**r) for r in roots])
                return evidence,evidence.index()
            evidence,index=acquire(initial,[rr])
            self.assertEqual(json.loads(json.dumps(asdict(evidence))),dict(resources=initial["resources"],contacts=[],users=[]))
            for facts, roots, expected, ambiguous in ((initial,[rr,cr,ur],[rr,cr,cr],[]),
                    (linked,[rr],[rr,cr,ur] if ns!=73 else [rr,rr,rr],[rr,cr,ur] if ns!=73 else [])):
                evidence,index=acquire(facts,roots)
                self.assertEqual(json.loads(json.dumps(asdict(evidence))),facts)
                self.assertEqual([asdict(index.canonical(RecipientIdentity(**r))) for r in (rr,cr,ur)],expected)
                self.assertEqual(set(index.ambiguous),{RecipientIdentity(**r) for r in ambiguous})
            namespace=dict(contact_id=u(13),external_system="resourceplanner",external_entity="EMPLOYEE",external_id=exact)
            self.assertEqual(d["noncanonical_namespace"],namespace)
            self.assertIsNone(reader.ContactIdentityFact(**namespace).employee_external_id)
            self.assertIsNone(e["noncanonical_namespace_employee_key"])
            self.assertTrue(e["no_name_or_address_inferred_equivalence"])
            self.assertEqual(reader.ContactIdentityFact(**initial["contacts"][0]).employee_external_id,variant)
            from app.domain.communication_recipient_identity import _employee_key
            self.assertEqual(_employee_key(exact),exact)
            self.assertEqual(_employee_key(variant),variant if ns!=73 else None)
            self.assertNotEqual(_employee_key(exact),_employee_key(variant))
            competitor=p+"-competitor"
            ir=dict(kind="RESOURCE",id=u(2))
            competing=dict(resources=[dict(resource_id=u(1),employee_external_id=exact),
                                       dict(resource_id=u(2),employee_external_id=competitor)],
                contacts=[dict(contact_id=u(3),external_system="RESOURCEPLANNER",
                               external_entity="EMPLOYEE",external_id=competitor)],
                users=[dict(user_id=u(4),employee_external_id=exact,business_contact_id=u(3))])
            roots=[rr,ir,cr,ur]
            self.assertEqual(d["competitor_control"],dict(
                resource_activity=[dict(resource_id=u(1),active=True,erp_active=True),
                                   dict(resource_id=u(2),active=False,erp_active=True)],
                facts=competing,requested_roots=[rr],hypothetical_comparison=True))
            self.assertEqual(e["competitor_control"],dict(closure_roots=roots,canonical_roots=roots,
                ambiguous=roots,active_and_inactive_retained=True,fallback_authority_inferred=False))
            evidence,index=acquire(competing,[rr])
            self.assertEqual(json.loads(json.dumps(asdict(evidence))),competing)
            ids=[RecipientIdentity(**r) for r in roots]
            self.assertEqual(set(index.ambiguous),set(ids))
            self.assertEqual([index.canonical(r) for r in ids],ids)
            self.assertEqual(set(index.components[ids[0]]),set(ids))

    def test_v2b2b3_schema_slices_preserve_exact_raw_keys_and_dependencies(self):
        for ns,suffix,_,_ in self.MATRIX:
            r=self.records["B07-"+suffix]
            self.assertIsNone(r["fixture"])
            path=r["managed_slice"]
            states=path["states"]
            self.assertEqual([st["identity"]["stage"] for st in states],["BASELINE","SETUP","SETUP","READ","CLEANUP","CLEANUP"])
            self.assertEqual([len(st["rows"]) for st in states],[0,2,3,3,2,0])
            self.assertEqual(states[2]["rows"],states[3]["rows"])
            self.assertEqual(states[1]["rows"],states[4]["rows"])
            self.assertEqual([x["operation"] for x in path["transitions"]],
                             ["ADD_ROOTS","ADD_DEPENDENTS","READ_CONTROLLED_SLICE","REMOVE_DEPENDENTS","REMOVE_ROOTS"])
            for i,st in enumerate(states):
                self.assertEqual(st["identity"]["ordinal"],i)
                self.assertEqual(st["resource_multiplicity"],[])
                self.assertEqual(st["state_digest"],self.digest({k:v for k,v in st.items() if k!="state_digest"}))
                if st["rows"]:
                    graph,ordered,_=s.reconcile_managed_graph(st["rows"])
                    self.assertEqual(len(graph),len(st["rows"]))
                    self.assertEqual(len(ordered),len(st["rows"]))
                    for row in st["rows"]:
                        model=row["identity"]["model"]; values=row["values"]
                        self.assertEqual(set(values),set(s.ROW_COLUMNS[model]))
                        self.assertEqual(row["identity"],s.derived_identity(model,values))
                        self.assertEqual(row["alternate_keys"],s.derived_alternate_keys(model,values))
                        self.assertEqual(row["collision_keys"],s.derived_collision_keys(model,values))
                        self.assertEqual(row["expected_row_digest"],s.managed_row_digest(model,values))
            for i,edge in enumerate(path["transitions"]):
                self.assertIsNone(edge["writer"])
                self.assertEqual((edge["before_digest"],edge["after_digest"]),
                                 (states[i]["state_digest"],states[i+1]["state_digest"]))
            self.assertEqual(path["transitions"][2]["changes"],[])
            rows=states[3]["rows"]
            by_model={row["identity"]["model"]:row for row in rows}
            self.assertEqual(set(by_model),{"Resource","BusinessContact","AppUser"})
            p="Q869-B%d"%ns
            prefix=p+"-00"
            variant={71:p+"-EMPLOYEE",72:p+"-employ\u00e9e",73:p+"-employee "}[ns]
            u=lambda slot:self.uid(ns,slot)
            mail=lambda label:label+chr(64)+"example.invalid"
            stamp=dict(created_at="2030-01-01T00:00:00Z",updated_at="2030-01-01T00:00:00Z")
            values={
                "Resource":dict(id=u(1),external_id=p+"-employee",name=prefix+"-A",email=mail(prefix+"-A"),
                    residence_city=None,coordinator_contact_id=None,resource_class=None,competencies=None,note=None,
                    active=True,erp_status=None,erp_active=True,erp_department_description=None,
                    erp_department_code=None,erp_employee_class=None,erp_supervisor_external_id=None,
                    erp_phone=None,erp_branch_code=None,erp_contact_id=None,sort_order=0,**stamp),
                "BusinessContact":dict(id=u(3),display_name=prefix+"-contact",email=mail(prefix+"-manager"),
                    phone=None,active=True,source="LOCAL",external_system="RESOURCEPLANNER",
                    external_entity="EMPLOYEE",external_id=variant,version=1,**stamp),
                "AppUser":dict(id=u(4),issuer=prefix+"-issuer",subject=prefix+"-subject",
                    display_name=prefix+"-user",email=mail(prefix+"-local"),employee_external_id=variant,
                    erp_user_id=None,business_contact_id=u(3),roles_json="[]",active=True,**stamp)}
            alternatives={
                "Resource":[dict(external_id=p+"-employee")],
                "BusinessContact":[dict(external_system="RESOURCEPLANNER",external_entity="EMPLOYEE",external_id=variant)],
                "AppUser":[dict(issuer=prefix+"-issuer",subject=prefix+"-subject"),dict(business_contact_id=u(3)),
                           dict(employee_external_id=variant)]}
            for model, v in values.items():
                row=by_model[model]
                self.assertEqual(row["values"],v)
                self.assertEqual(row["identity"],dict(model=model,key=dict(id=v["id"])))
                self.assertEqual(row["alternate_keys"],alternatives[model])
                self.assertEqual(row["collision_keys"],[])
                self.assertEqual(row["expected_row_digest"],self.digest(dict(schema_version=3,model=model,values=v)))
                refs=[dict(column="business_contact_id",target_column="id",kind="PHYSICAL",
                           identity=dict(model="BusinessContact",key=dict(id=u(3))))] if model=="AppUser" else []
                self.assertEqual(row["references"],refs)
            roots={by_model["Resource"]["identity"]["model"],by_model["BusinessContact"]["identity"]["model"]}
            self.assertEqual({r["identity"]["model"] for r in states[1]["rows"]},roots)
            self.assertEqual(path["reads"],[dict(state_digest=states[3]["state_digest"],ordinal=3,
                inputs=dict(scope="CONTROLLED_SCHEMA_SLICE",scenario="B07"),
                expected_obligations=dict(physical_execution=False,actual_comparison=False))])
            s._employee_scope(variant,("B07",))
            if ns!=71:
                for scenarios in ((),("B07","B01"),("B01",)):
                    with self.assertRaisesRegex(s.SafetyError,"INVALID_TOKEN"):
                        s._employee_scope(variant,scenarios)
            raw=r["observations"]["inputs"]["raw_textual_id_control"]
            for model in values:
                with self.assertRaisesRegex(s.SafetyError,"INVALID_UUID"):
                    s.row_key(dict(model=model,key=dict(id=raw["variant"])))
            if ns!=71:
                with self.assertRaisesRegex(s.SafetyError,"INVALID_UUID"):
                    s.row_key(dict(model="Resource",key=dict(id=raw["exact"])))

    def test_v2b2b3_adapter_specific_exact_authority_controls(self):
        from types import SimpleNamespace as N
        from unittest.mock import Mock
        from app.infrastructure.sql import communication_erp_manager_capture as erp
        from app.infrastructure.sql import communication_rp_co_manager_capture as rp
        from app.infrastructure.sql import communication_canonical_acquisition as direct
        from app.infrastructure.sql import communication_manager_presentation_capture as presentation
        from app.infrastructure.sql import communication_recipient_identity as reader
        for ns,suffix,_,_ in self.MATRIX:
            with self.subTest(case=suffix):
                u=lambda slot:self.uid(ns,slot)
                p="Q869-B%d"%ns
                employee=p+"-employee"
                variant={71:p+"-EMPLOYEE",72:p+"-employ\u00e9e",73:p+"-employee "}[ns]
                raw="86910000-0000-4000-8000-71ab00000001" if ns==71 else p+"-id-e"
                alt={71:"86910000-0000-4000-8000-71AB00000001",72:p+"-id-\u00e9",73:raw+" "}[ns]
                label=p+"-assigned"
                address=" "+label+chr(64)+"example.invalid "
                other=p+"-other"+chr(64)+"example.invalid"
                good=[raw,employee,label,address,True,True]
                bad=[alt,variant,p+"-other",other,False,True]
                pres=[u(11),variant,other,True,True]
                o=self.records["B07-"+suffix]["observations"]
                d=o["inputs"]["adapter_controls"]
                e=o["expectation"]["adapter_controls"]
                self.assertEqual(d,dict(
                    erp_principal=dict(project_id=u(5),selected_columns=["id","project_manager_external_id"],
                        raw_project_row=[u(5),employee],resolved_employee=variant),
                    rp_nomination=dict(project_id=raw,selected_columns=["id"],raw_project_row=[raw],
                        returned_nomination=dict(project_id=alt,business_contact_id=u(3))),
                    direct_assignment=dict(project_id=u(5),shift_id=u(6),requirement_id=u(7),resource_id=raw,
                        raw_shift_row=[u(6),u(7),raw],inexact_shift_row=[u(6),u(7),alt],
                        raw_requirement_row=[u(7),u(5),None],
                        resource_columns=["id","external_id","name","email","active","erp_active"],
                        hypothetical_returned_rows=[bad,good],displayed_email=address.strip()),
                    manager_presentation=dict(project_id=u(5),employee_key=employee,
                        selected_columns=["id","external_id","email","active","erp_active"],
                        hypothetical_returned_rows=[pres],contact_status="ABSENT",resolution_status="UNRESOLVED_USER"),
                    physical_sql_executed=False))
                self.assertEqual(e,dict(
                    erp_principal=dict(error="Contradictory or inexact ERP principal resolution"),
                    rp_nomination=dict(error="Inexact persisted RP nomination project key"),
                    direct_assignment=dict(exact_rows=[good],resource_root=dict(kind="RESOURCE",id=raw),
                        raw_address=address,role="ASSIGNED",channel="CC",address_source="RESOURCE_EMAIL",active=True,
                        inexact_only_error="Missing or inexact persisted assignment recipient authority",
                        relationship_error="Contradictory or inexact persisted assignment relationship"),
                    manager_presentation=dict(employee_keys=[employee],raw_retained_rows=[pres] if ns==73 else [],
                        partition_results=[[u(11)]] if ns==73 else [[]],derived_email=other if ns==73 else None,
                        derived_active=ns==73,canonical_resource_rows=[],effective_delivery_authority_inferred=False),
                    physical_comparison_claimed=False))

                session=Mock()
                session.execute.return_value=[(u(5),employee)]
                primary=N(sources=(erp.PROJECT_MANAGER_SOURCE_ERP,),employee_external_id=variant)
                with patch.object(erp,"SqlProjectManagerResolutionRepository"), \
                     patch.object(erp,"ProjectManagerResolutionService") as resolver, \
                     patch.object(erp,"read_recipient_identity_evidence") as closure:
                    resolver.return_value.resolve_projects.return_value={u(5):N(primary=primary)}
                    with self.assertRaisesRegex(ValueError,"Contradictory or inexact ERP principal resolution"):
                        erp.capture_erp_manager_authorities(session,[u(5)])
                    closure.assert_not_called()

                session=Mock()
                session.execute.return_value=[(raw,)]
                with patch.object(rp,"SqlProjectManagerResolutionRepository") as repo, \
                     patch.object(rp,"read_recipient_identity_evidence") as closure:
                    repo.return_value.list_co_managers.return_value=[N(project_id=alt,business_contact_id=u(3))]
                    with self.assertRaisesRegex(ValueError,"Inexact persisted RP nomination project key"):
                        rp.capture_rp_co_manager_authorities(session,[raw])
                    closure.assert_not_called()

                participant=N(contact_id=None,user_id=None,display_name=label,active=True,email=address.strip())
                assignment=N(shift_id=u(6),requirement_id=u(7),resource_id=raw,project_id=u(5),
                    workforce_request_id=None,requester=None,resource_contact=participant,resource_name=label)
                for rows,shift_key,error in (([bad,good],raw,None),([good,bad],raw,None),
                        ([bad],raw,"Missing or inexact persisted assignment recipient authority"),
                        ([good],alt,"Contradictory or inexact persisted assignment relationship")):
                    session=Mock()
                    session.execute.side_effect=[
                        [(u(6),u(7),shift_key)],[(u(7),u(5),None)], [tuple(row) for row in rows]]
                    if error:
                        with self.assertRaisesRegex(ValueError,error):
                            direct._capture_assignment_inputs(session,(assignment,),(u(5),))
                    else:
                        by_project,users,resources=direct._capture_assignment_inputs(session,(assignment,),(u(5),))
                        self.assertEqual(users,set())
                        self.assertEqual(resources,{reader.ResourceIdentityFact(raw,employee)})
                        self.assertEqual(len(by_project[u(5)]),1)
                        item=next(iter(by_project[u(5)].values()))
                        candidate=item.primary
                        self.assertEqual((candidate.identity.kind,candidate.identity.id,candidate.display_name,
                            candidate.email,candidate.role,candidate.channel,candidate.address_source,candidate.active),
                            ("RESOURCE",raw,label,address,"ASSIGNED","CC","RESOURCE_EMAIL",True))

                session=Mock()
                session.execute.side_effect=[[(u(5),)],[tuple(pres)]]
                primary=N(employee_external_id=employee,app_user_id=None,business_contact_id=None,
                    contact_active=None,resolution_status="UNRESOLVED_USER",display_name=p)
                with patch.object(presentation,"SqlProjectManagerResolutionRepository"), \
                     patch.object(presentation,"ProjectManagerResolutionService") as resolver:
                    resolver.return_value.resolve_projects.return_value={u(5):N(primary=primary,co_managers=())}
                    lookup=presentation.capture_manager_presentation(session,[u(5)])
                self.assertEqual(lookup.employee_keys,(employee,))
                self.assertEqual(lookup.partition_results,((u(11),),) if ns==73 else ((),))
                self.assertEqual(lookup.derive(lookup.roles[0]),(other,True) if ns==73 else (None,False))
                self.assertEqual([(r.resource_id,r.employee_external_id,r.raw_email,r.active,r.erp_active)
                    for r in lookup.resources],[tuple(pres)] if ns==73 else [])
                session=Mock()
                session.execute.return_value=[(u(11),variant)]
                self.assertEqual(list(reader._read_matches(session,(reader.Resource.id,reader.Resource.external_id),
                    reader.Resource.external_id,{employee})),[])

    def test_v2b2b3_immutable_source_and_historical_execution_references(self):
        import hashlib
        entries=(
            ("test_sql_communication_erp_manager_capture","390a0659bc4603b95f6d0132aa784b32b79e0d61",
             "SqlERPManagerCaptureTests","test_exact_key_filter_rejects_sqlite_collation_equivalent_match",142686195387,
             "RESOURCE_EXTERNAL_ID_SQLITE_NOCASE_EXACT_FILTER"),
            ("test_sql_communication_canonical_acquisition","0d70a00979a0dae720bbf4af97b845a07f8538cf",
             "SqlCanonicalCommunicationAcquisitionTests","test_collation_variant_resource_not_added_to_exact_assigned_authority",142686195387,
             "RESOURCE_ID_SQLITE_NOCASE_DIRECT_RAW_ADDRESS_AND_CLOSURE"),
            ("test_sql_communication_rp_co_manager_capture","4ad50c5f37d6cb282d2332cded64602364c6f962",
             "SqlRPCoManagerCaptureTests","test_exact_contact_key_filters_collation_equivalent_contact",142686195387,
             "CONTACT_ID_SQLITE_NOCASE_EXACT_NOMINATION_AND_ADDRESS"),
            ("test_sql_communication_rp_co_manager_capture","4ad50c5f37d6cb282d2332cded64602364c6f962",
             "SqlRPCoManagerCaptureTests","test_exact_project_and_nomination_keys_under_sqlite_nocase",142686195387,
             "PROJECT_ROOT_AND_NOMINATION_RELATIONSHIP_REJECTION_SQLITE_NOCASE"),
            ("test_sql_communication_canonical_acquisition","0d70a00979a0dae720bbf4af97b845a07f8538cf",
             "SqlCanonicalCommunicationAcquisitionTests","test_padded_presentation_only_resource_never_becomes_delivery_root",142686195387,
             "SQLITE_RTRIM_PRESENTATION_ONLY_PADDED_RESOURCE_NOT_CANONICAL_ROOT"),
            ("test_superintendent_recipient_sql","3947863043798a2e5381372621419d47c73ef6e4",
             "SuperintendentRecipientSqlTests","test_identity_read_follows_stable_links_and_includes_inactive_competitors",142686195398,
             "EXACT_LINKS_AND_INACTIVE_COMPETITOR_AMBIGUITY"),
            ("test_sql_communication_manager_presentation","93ba32a315e4ba359667cfd28ee86c115c1c016e",
             "SqlManagerPresentationTests","test_collation_equivalent_nonidentical_key_not_in_complete_scope",142686195398,
             "SQLITE_NOCASE_NONIDENTICAL_EMPLOYEE_NOT_IN_PRESENTATION_SCOPE"),
            ("test_sql_communication_manager_presentation","93ba32a315e4ba359667cfd28ee86c115c1c016e",
             "SqlManagerPresentationTests","test_padded_raw_resource_identifier_retained",142686195398,
             "SQLITE_RTRIM_RAW_PADDED_EMPLOYEE_RETAINED_BY_PRESENTATION"),
            ("test_869_sqlserver_qualification_safety","5e3a176b9b11a52857b34a5002ff7b7f659faea2",
             "QualificationSafetyTests","test_r1a_12_employee_roots_and_inexact_keys",142686195387,
             "OFFLINE_B07_ONLY_PROJECT_EMPLOYEE_SCOPE_RAW_PRESERVATION_NOT_SQL"))
        sources={
            "identity_reader":["app/infrastructure/sql/communication_recipient_identity.py","96137af0cd0995976525cd80fe5f58f3bebf1771"],
            "domain_identity":["app/domain/communication_recipient_identity.py","9c03de71053257cba9bb1d8f8b7c9398edfcdf39"],
            "identity_evidence":["app/domain/communication_recipient_provenance.py","f5aabfef513e9f99bae85fc046d4bdce05750c06"],
            "manager_presentation_domain":["app/domain/communication_recipient_authority.py","371d24ebb5a920eb5e141c1dccd774e372dcc878"],
            "canonical_acquisition":["app/infrastructure/sql/communication_canonical_acquisition.py","69a24bfaeeb7aa4ab8090f6d95e61fe243ecc3a1"],
            "erp_manager":["app/infrastructure/sql/communication_erp_manager_capture.py","d6c1a1b32c7a81bf6d3139ff2b9279fd51f49a09"],
            "rp_nomination":["app/infrastructure/sql/communication_rp_co_manager_capture.py","6e4bd238e2fb672f0dff86bed3685bd47ee355c6"],
            "manager_presentation":["app/infrastructure/sql/communication_manager_presentation_capture.py","352cca01743b8ceeb8e939640a81e7eb6162d3ab"]}
        root=Path(s.__file__).resolve().parents[1]
        def blob(data):
            return hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()
        for path,sha in sources.values():
            self.assertEqual(blob((root/path).read_bytes()),sha)
        for i,(file,sha,cls,method,job,scope) in enumerate(entries):
            data=(root/"tests"/(file+".py")).read_bytes()
            if i==8:
                prior,found,_=data.partition(b"\n\nclass B07ComparisonScenarioTests(")
                self.assertTrue(found)
                data=prior+b'\n\nif __name__ == "__main__":\n    unittest.main()\n'
            self.assertEqual(blob(data),sha)
            self.assertIn(("class "+cls+"(").encode(),data)
            self.assertIn(("def "+method+"(").encode(),data)
        selected={71:(0,1,2,3,5,6,8),72:(5,8),73:(4,5,7,8)}
        for ns,suffix,_,_ in self.MATRIX:
            o=self.records["B07-"+suffix]["observations"]
            self.assertEqual(o["source_references"],sources)
            fixed=[]
            for i in selected[ns]:
                file,sha,cls,method,job,scope=entries[i]
                fixed.append(dict(file="tests/"+file+".py",source_blob=sha,test_class=cls,test_method=method,
                    scope=scope,correspondence="ANALOGOUS_BEHAVIOR_ONLY",exact_case_executed=False,
                    execution=dict(source_head="1b1803fa90a9d2c0603cb7335bb77c289207994c",
                        workflow_number=3304,run_id=46659839070,job_id=job,attempt=1,outcome="PASS",
                        environment="OFFLINE_PROFILE" if i==8 else "SQLITE")))
            self.assertEqual(o["evidence_references"],fixed)
            wrong=copy.deepcopy(self.records["B07-"+suffix])
            wrong["observations"]["evidence_references"][0]["exact_case_executed"]=True
            with self.assertRaisesRegex(s.SafetyError,"B07_CASE_MISMATCH"):
                s.validate_b07_case(wrong)

    def test_v2b2b3_reject_coherent_rehashed_and_forged_authority(self):
        for key in self.keys:
            original=self.records[key]
            for change in (dict(tier="T0"),dict(disposition="READY"),dict(physical_status="PASS"),
                           dict(evidence_class="NON_MANAGED_BEHAVIORAL"),dict(grant=True),dict(blocked_by=[])):
                with self.assertRaisesRegex(s.SafetyError,"B07_CASE_MISMATCH"):
                    s.validate_b07_case(dict(original,**change))
            for field in ("input_digest","expectation_digest"):
                wrong=copy.deepcopy(original);wrong["observations"][field]="0"*64
                with self.assertRaisesRegex(s.SafetyError,"B07_CASE_MISMATCH"):
                    s.validate_b07_case(wrong)
        # A different comparison-equivalent result-key spelling is internally
        # consistent across the query inputs and fixed expected rejection.
        for ns,key in ((71,self.keys[0]),(72,self.keys[1]),(73,self.keys[2])):
            wrong=copy.deepcopy(self.records[key]);o=wrong["observations"]
            d=o["inputs"]; old=d["raw_textual_id_control"]["variant"]
            replacement={71:"86910000-0000-4000-8000-71Ab00000001",72:"Q869-B72-id-\u00e8",73:old+" "}[ns]
            d=json.loads(json.dumps(d,ensure_ascii=False).replace(old,replacement))
            o["inputs"]=d;o["input_digest"]=self.digest(d)
            with self.assertRaisesRegex(s.SafetyError,"B07_CASE_MISMATCH"):
                s.validate_b07_case(wrong)
        for key,change in ((self.keys[0],lambda e:e.update(resource_equivalent_to_variant_user=True)),
                           (self.keys[2],lambda e:e.update(variant_employee_key_usable=True)),
                           (self.keys[1],lambda e:e["competitor_control"].update(ambiguous=[])),
                           (self.keys[2],lambda e:e["adapter_controls"]["manager_presentation"].update(effective_delivery_authority_inferred=True))):
            wrong=copy.deepcopy(self.records[key]);o=wrong["observations"]
            change(o["expectation"]);o["expectation_digest"]=self.digest(o["expectation"])
            with self.assertRaisesRegex(s.SafetyError,"B07_CASE_MISMATCH"):
                s.validate_b07_case(wrong)

    def test_v2b2b3_preserve_all_73_accepted_records_exact_starting_source(self):
        import hashlib
        source=Path(s.__file__).read_bytes()
        marker=b"\n\n# C1b.2a-V2b.2b.3: independent B07 identity comparison specifications."
        parent,found,_=source.partition(marker)
        self.assertTrue(found)
        self.assertEqual(hashlib.sha1(b"blob "+str(len(parent)).encode()+b"\0"+parent).hexdigest(),
                         "f9af6afe55f6f6021a8a287b2bfc9f41b1411f5a")
        namespace={"__name__":"q869_v2b2b3_parent","__file__":s.__file__}
        exec(compile(parent,"q869_v2b2b3_parent","exec"),namespace)
        c08=("C08-B0899","C08-B0900","C08-B0901","C08-B1802","C08-S-GLOBAL-EMPTY","C08-S-MULTI-CLASS","C08-S-OUT-OF-WEEK")
        identity=[key for row in B06B11ScenarioCompilerTests.MATRIX.values() for key in row]
        mpb=[f"{scenario}-{suffix}" for scenario,suffixes in ManagerPopulationBindingScenarioTests.MATRIX.items() for suffix in suffixes]
        b05=["B05-"+row[1] for row in B05ScenarioCompilerTests.MATRIX+B05ScenarioCompilerTests.GATED]
        positive=["B02-"+row[1] for row in B02PositiveScenarioCompilerTests.CASES]
        faults=["B02-"+row[1] for row in B02FaultScenarioCompilerTests.MATRIX]
        final=list(B02FinalScenarioCompilerTests.CASES)
        self.assertEqual(tuple(map(len,(c08,identity,mpb,b05,positive,faults,final))),(7,16,16,17,7,8,2))
        for name,keys,args in (("compile_c08_scenario_case",c08,("2030-01-07",)),
            ("compile_b06_b11_scenario_case",identity,()),("compile_b01_b03_b04_scenario_case",mpb,()),
            ("compile_b05_scenario_case",b05,()),("compile_b02_positive_case",positive,()),
            ("compile_b02_fault_case",faults,()),("compile_b02_final_case",final,())):
            for key in keys:
                with self.subTest(case=key):
                    self.assertEqual(s.canonical(namespace[name](key,*args)),s.canonical(getattr(s,name)(key,*args)))


class B07PopulationScenarioTests(unittest.TestCase):
    MATRIX = (
        (74, "POP-BINDING-CASE", "POP", "CASE"),
        (75, "POP-BINDING-ACCENT", "POP", "ACCENT"),
        (76, "POP-BINDING-TRAILING-SPACE", "POP", "TRAILING_SPACE"),
        (77, "POP-EXACT-MEMBERSHIP", "POP", "EXACT"),
        (78, "POP-JOIN-COMPARISON", "POP", "JOIN"),
    )

    @classmethod
    def setUpClass(cls):
        cls.keys = ["B07-" + suffix for _, suffix, _, _ in cls.MATRIX]
        cls.records = {key: s.compile_b07_population_case(key) for key in cls.keys}

    @staticmethod
    def uid(ns, slot):
        return "86910000-0000-4000-8000-" + str(ns) + str(slot).zfill(10)

    @staticmethod
    def digest(value):
        import hashlib
        return hashlib.sha256(json.dumps(value, ensure_ascii=True, sort_keys=True,
            separators=(",", ":"), allow_nan=False).encode("ascii")).hexdigest()

    def test_v2b2b3b_fixed_inventory_and_no_admission(self):
        records = list(self.records.values())
        self.assertEqual([r["case_id"] for r in s.b07_population_case_specification()], self.keys)
        self.assertEqual([r["case_id"] for r in s.validate_b07_population_cases(records[::-1])], self.keys)
        for ns, suffix, boundary, variant in self.MATRIX:
            row = self.records["B07-" + suffix]
            self.assertEqual((row["namespace"], row["scenario"], row["sequence"], row["boundary"], row["variant"],
                row["obligation_source"], row["tier"], row["disposition"], row["physical_status"]),
                (ns, "B07", ["S", "R"], boundary, variant, "RUNBOOK_B07", None, "BLOCKED", "NOT_RUN"))
            self.assertEqual(row["evidence_class"], "PROFILE_GATED")
            self.assertIsNone(row["fixture"])
            self.assertEqual(row["managed_slice"] is not None, ns in (74,76,77))
            self.assertEqual(row["reason"], "B07_CASE_TO_TIER_AUTHORITY_UNSPECIFIED")
            extra = {"HYPOTHETICAL_COMPARISON_ROWS_NOT_ADMITTED", "RAW_MEMBERSHIP_KEYS_NOT_PROJECTED",
                     "PHYSICAL_JOIN_OBLIGATION_UNRESOLVED"}
            if ns == 75:
                extra.add("HYPOTHETICAL_NON_UUID_BINDING_PROFILE_GATED")
            self.assertEqual(set(row["blocked_by"]), {
                "CASE_TO_TIER_AUTHORITY", "ALLOCATION_AUTHORITY_UNVERIFIED", "PHYSICAL_EXECUTION",
                "INDEPENDENT_OUTCOME", "DEPLOYMENT_BINDING_UNVERIFIED", "GLOBAL_POPULATION_BACKGROUND_UNVERIFIED",
                "EVIDENCE_DISPOSITION_REVIEW_REQUIRED", "DEPLOYED_COMPARISON_UNVERIFIED",
                "PHYSICAL_COLLISION_AND_FK_AUTHORITY_UNVERIFIED"} | extra)
            o = row["observations"]
            self.assertEqual(o["input_digest"], self.digest(o["inputs"]))
            self.assertEqual(o["expectation_digest"], self.digest(o["expectation"]))
            self.assertEqual(o["expectation"]["resource_multiplicity"], [])
        for invalid in ([], records[:-1], records+records[:1], records[:-1]+records[:1],
                        records[:-1]+[dict(records[-1], case_id="B08-UNAUTHORIZED")]):
            with self.assertRaisesRegex(s.SafetyError, "B07_POP_CASE_INVENTORY"):
                s.validate_b07_population_cases(invalid)
        with self.assertRaisesRegex(s.SafetyError, "B07_POP_CASE_IDENTITY"):
            s.compile_b07_population_case("B08-UNAUTHORIZED")

    @staticmethod
    def expected_binding(ns):
        p="Q869-B%d"%ns
        bound=p+"-comp-e" if ns==75 else "8692a000-0000-4000-8000-"+str(ns)+"0000000090"
        configured={74:bound.upper(),75:p+"-comp-\u00e9",76:bound+" "}.get(ns,bound)
        return p,bound,configured

    def observe(self, configured, rows):
        from app.infrastructure.sql.project_communication_repository import SqlProjectCommunicationRepository
        from app.infrastructure.sql.models import Competency, Resource, ResourceCompetency
        from sqlalchemy import select, true
        from dataclasses import asdict
        from unittest.mock import Mock
        repository=object.__new__(SqlProjectCommunicationRepository)
        repository._superintendent_competency_id=configured
        repository._session=Mock()
        repository._session.execute.return_value.all.return_value=rows
        result=repository.read_superintendent_population()
        calls=repository._session.execute.call_count
        if calls:
            self.assertEqual(calls,1)
            stmt=repository._session.execute.call_args.args[0]
            self.assertEqual([(c.table.name,c.name) for c in stmt.selected_columns],
                [("competencies","id"),("competencies","active"),("resources","id"),("resources","name"),("resources","email")])
            fixed=(select(Competency.id,Competency.active,Resource.id,Resource.name,Resource.email)
                .select_from(Competency)
                .outerjoin(ResourceCompetency,ResourceCompetency.competency_id==Competency.id)
                .outerjoin(Resource,(Resource.id==ResourceCompetency.resource_id) &
                    (Resource.active==true()) & (Resource.erp_active==true()))
                .where(Competency.id==configured))
            self.assertEqual(str(stmt.compile()),str(fixed.compile()))
            self.assertEqual(list(stmt.compile().params.values()),[configured])
            repository._session.execute.return_value.all.assert_called_once_with()
        return dict(competency_id=result.competency_id,complete=result.complete,diagnostic=result.diagnostic,
                    employees=[asdict(x) for x in result.employees]),calls

    def test_v2b2b3b_binding_matrix_and_actual_reader(self):
        for ns,suffix,_,_ in self.MATRIX:
            with self.subTest(case=suffix):
                o=self.records["B07-"+suffix]["observations"]
                d,e=o["inputs"],o["expectation"]
                p,bound,configured=self.expected_binding(ns)
                u=lambda slot:self.uid(ns,slot)
                offsets=(0,10,20,30,40,50) if ns==77 else (0,10,20,30)
                resources=[dict(id=u(off+1),active=off!=10,erp_active=off!=20,name=p+"-%02d-A"%off,
                    email=None if off==40 else p+"-%02d-A"%off+chr(64)+"example.invalid") for off in offsets]
                slots=(1,11,21,41) if ns==77 else (1,11,21)
                memberships=[dict(competency_id=bound,resource_id=u(i)) for i in slots]
                if ns==77:
                    memberships.append(dict(competency_id="8692a000-0000-4000-8000-770000000091",resource_id=u(31)))
                    self.assertEqual(d["unrelated_competency"],dict(id=memberships[-1]["competency_id"],active=True))
                self.assertEqual(d["scope"],"INDEPENDENT_POP_COMPARISON")
                self.assertEqual(d["bound_competency"],dict(id=bound,active=True))
                self.assertEqual(d["configured_binding"],configured)
                self.assertEqual(d["resources"],resources)
                self.assertEqual(d["memberships"],memberships)
                self.assertEqual(d["selected_columns"],["Competency.id","Competency.active","Resource.id","Resource.name","Resource.email"])
                self.assertFalse(d["raw_membership_keys_projected"])
                self.assertFalse(d["comparison_behavior_verified"])
                row=[bound,True,u(1),resources[0]["name"],resources[0]["email"]]
                empty=[bound,True,None,None,None]
                first=dict(resource_id=u(1),display_name=resources[0]["name"],email=resources[0]["email"])
                employees=[first]
                rows=[row,empty,empty]
                if ns==77:
                    employees.append(dict(resource_id=u(41),display_name=p+"-40-A",email=None))
                    rows=[[bound,True,u(41),p+"-40-A",None],empty,row,empty]
                self.assertEqual(d["hypothetical_returned_rows"],[] if ns==76 else rows)
                fixed=dict(competency_id=configured,complete=ns in (77,78),
                    diagnostic=None if ns in (77,78) else "SUPERINTENDENT_BINDING_INVALID",
                    employees=employees if ns in (77,78) else [])
                self.assertEqual({k:e[k] for k in fixed},fixed)
                self.assertEqual(self.observe(configured,d["hypothetical_returned_rows"]),(fixed,0 if ns==76 else 1))
                self.assertEqual(self.observe(bound,rows),(dict(competency_id=bound,complete=True,diagnostic=None,employees=employees),1))
                self.assertEqual(e["exact_binding_control"],dict(configured=bound,complete=True,eligible_resource_ids=[x["resource_id"] for x in employees]))
                self.assertEqual(e["independent_identity_roots"],[dict(kind="RESOURCE",id=u(off+1)) for off in offsets])
                self.assertTrue(e["noneligible_not_globally_excluded_from_identity"])
                self.assertFalse(e["actual_sql_predicate_executed"])
                self.assertFalse(e["physical_comparison_claimed"])
                self.assertFalse(e["delivery_authority_inferred"])
                self.assertEqual(e["query_executed"],ns!=76)
                compare=configured if ns<=76 else bound.upper()
                other=[compare,True,u(1),first["display_name"],first["email"]]
                # Fixed independent input/result table; not derived by calling the compiler or reader.
                controls=[
                    ("MISSING",None,[row],None,"MISSING",[],0),
                    ("BLANK","  ",[row],None,"MISSING",[],0),
                    ("PADDED_CONFIG",bound+" ",[row],bound+" ","INVALID",[],0),
                    ("OVERLENGTH","x"*37,[row],"x"*37,"INVALID",[],0),
                    ("NO_ROWS",bound,[],bound,"INVALID",[],1),
                    ("EXACT_ACTIVE",bound,[row],bound,None,[first],1),
                    ("VALID_EMPTY",bound,[empty],bound,None,[],1),
                    ("INACTIVE",bound,[[bound,False,None,None,None]],bound,"INACTIVE",[],1),
                    ("INEXACT_RETURN",bound,[other],bound,"INVALID",[],1),
                    ("MIXED_EXACT_FIRST",bound,[row,other],bound,"INVALID",[],1),
                    ("MIXED_VARIANT_FIRST",bound,[other,row],bound,"INVALID",[],1),
                    ("VARIANT_CONFIG",compare,[row],compare,"INVALID",[],0 if ns==76 else 1),
                    ("EXACT_VARIANT_RETURN",compare,[other],compare,"INVALID" if ns==76 else None,
                     [] if ns==76 else [first],0 if ns==76 else 1)]
                if ns==77:
                    raw=dict(resource_id=u(1),display_name=" "+p+"-00-A ",email=" "+first["email"]+" ")
                    controls.extend([
                        ("MEMBERSHIP_ORDER",bound,rows,bound,None,employees,1),
                        ("RAW_SELECTED_VALUES",bound,[[bound,True,u(1),raw["display_name"],raw["email"]]],bound,None,[raw],1)])
                    self.assertEqual(e["membership_control"],dict(eligible=[u(1),u(41)],local_inactive=[u(11)],
                        erp_inactive=[u(21)],unrelated=[u(31)],absent=[u(51)],
                        raw_padded_selected_values_hypothetical=True,delivery_authority_inferred=False))
                self.assertEqual(d["binding_controls"],[dict(control=k,configured=c,returned_rows=r) for k,c,r,*_ in controls])
                expected=[]
                for key,c,returned,observed,diagnostic,people,calls in controls:
                    fixed=dict(competency_id=observed,complete=diagnostic is None,
                        diagnostic="SUPERINTENDENT_BINDING_"+diagnostic if diagnostic else None,employees=people)
                    expected.append(dict(control=key,query_calls=calls,**fixed))
                    self.assertEqual(self.observe(c,returned),(fixed,calls))
                self.assertEqual(e["binding_controls"],expected)

    def test_v2b2b3b_conditional_join_is_not_raw_fk_authority(self):
        o=self.records["B07-POP-JOIN-COMPARISON"]["observations"]
        d,e=o["inputs"],o["expectation"]
        ns=78
        p,bound,_=self.expected_binding(ns)
        r=self.uid(ns,1)
        name=p+"-00-A"
        mail=name+chr(64)+"example.invalid"
        self.assertEqual(d["hypothetical_join_control_note"],"CONDITIONAL_ON_SQL_RETURNING_EXACT_COMPETENCY_AND_ELIGIBLE_RESOURCE")
        self.assertTrue(e["conditional_join_result_only"])
        self.assertFalse(e["raw_fk_exact_recheck_available"])
        self.assertFalse(e["physical_membership_authority_established"])
        self.assertEqual(len(d["hypothetical_join_controls"]),6)
        self.assertEqual(len(e["conditional_join_controls"]),6)
        index=0
        for col in ("competency_id","resource_id"):
            for mode,raw_fk in (("CASE",p+"-join-E"),("ACCENT",p+"-join-\u00e9"),("TRAILING_SPACE",p+"-join-e ")):
                key=p+"-join-e"
                comp=key if col=="competency_id" else bound
                rid=key if col=="resource_id" else r
                selected=[comp,True,rid,name,mail]
                self.assertEqual(d["hypothetical_join_controls"][index],dict(column=col,comparison=mode,
                    parent_key=key,raw_fk=raw_fk,selected_row=selected,configured_binding=comp,
                    physical_fk_acceptance_claimed=False))
                expected=dict(competency_id=comp,complete=True,diagnostic=None,
                              employees=[dict(resource_id=rid,display_name=name,email=mail)])
                self.assertEqual(e["conditional_join_controls"][index],dict(expected,column=col,comparison=mode))
                self.assertEqual(self.observe(comp,[selected]),(expected,1))
                index+=1
        self.assertIsNone(self.records["B07-POP-JOIN-COMPARISON"]["managed_slice"])

    def test_v2b2b3b_managed_population_images_and_dependencies(self):
        for ns,suffix,_,_ in self.MATRIX:
            record=self.records["B07-"+suffix]
            self.assertIsNone(record["fixture"])
            path=record["managed_slice"]
            if ns in (75,78):
                self.assertIsNone(path)
                if ns==75:
                    for key in self.expected_binding(ns)[1:]:
                        with self.assertRaisesRegex(s.SafetyError,"INVALID_UUID"):
                            s.row_key(dict(model="Competency",key=dict(id=key)))
                else:
                    for control in record["observations"]["inputs"]["hypothetical_join_controls"]:
                        model="Competency" if control["column"]=="competency_id" else "Resource"
                        for key in (control["parent_key"],control["raw_fk"]):
                            with self.assertRaisesRegex(s.SafetyError,"INVALID_UUID"):
                                s.row_key(dict(model=model,key=dict(id=key)))
                continue
            p,bound,_=self.expected_binding(ns)
            u=lambda slot:self.uid(ns,slot)
            stamp=dict(created_at="2030-01-01T00:00:00Z",updated_at="2030-01-01T00:00:00Z")
            offsets=(0,10,20,30,40,50) if ns==77 else (0,10,20,30)
            other="8692a000-0000-4000-8000-770000000091"
            roots=[("Competency",dict(id=bound,name=p+"-bound",description=None,active=True,sort_order=0,
                resource_class_code=None,resource_class_version=1,**stamp),[])]
            if ns==77:
                roots.append(("Competency",dict(id=other,name=p+"-other",description=None,active=True,sort_order=0,
                    resource_class_code=None,resource_class_version=1,**stamp),[]))
            for off in offsets:
                label=p+"-%02d-A"%off
                roots.append(("Resource",dict(id=u(off+1),external_id=label,name=label,
                    email=None if off==40 else label+chr(64)+"example.invalid",residence_city=None,
                    coordinator_contact_id=None,resource_class=None,competencies=None,note=None,
                    active=off!=10,erp_status=None,erp_active=off!=20,erp_department_description=None,
                    erp_department_code=None,erp_employee_class=None,erp_supervisor_external_id=None,
                    erp_phone=None,erp_branch_code=None,erp_contact_id=None,sort_order=0,**stamp),[]))
            pairs=[(u(i),bound) for i in ((1,11,21,41) if ns==77 else (1,11,21))]
            if ns==77:
                pairs.append((u(31),other))
            dependents=[("ResourceCompetency",dict(resource_id=r,competency_id=c),
                [dict(column="resource_id",target_column="id",kind="PHYSICAL",identity=dict(model="Resource",key=dict(id=r))),
                 dict(column="competency_id",target_column="id",kind="PHYSICAL",identity=dict(model="Competency",key=dict(id=c)))])
                for r,c in pairs]
            def image(entry):
                model,v,refs=entry
                key={k:v[k] for k in ("resource_id","competency_id")} if model=="ResourceCompetency" else dict(id=v["id"])
                alt=[dict(name=v["name"])] if model=="Competency" else [dict(external_id=v["external_id"])] if model=="Resource" else []
                return dict(identity=dict(model=model,key=key),values=v,alternate_keys=alt,collision_keys=[],
                    references=refs,expected_row_digest=self.digest(dict(schema_version=3,model=model,values=v)))
            root_images=[image(entry) for entry in roots]
            all_images=root_images+[image(entry) for entry in dependents]
            stages=("BASELINE","SETUP","SETUP","READ","CLEANUP","CLEANUP")
            expected=([],root_images,all_images,all_images,root_images,[])
            self.assertEqual(len(path["states"]),6)
            for ordinal,(state,stage,rows) in enumerate(zip(path["states"],stages,expected)):
                rows=sorted(rows,key=lambda row:self.digest(row["identity"]))
                fixed=dict(identity=dict(case_id=record["case_id"],stage=stage,ordinal=ordinal),rows=rows,resource_multiplicity=[])
                self.assertEqual(state,dict(fixed,state_digest=self.digest(fixed)))
                if rows:
                    graph,ordered,_=s.reconcile_managed_graph(state["rows"])
                    self.assertEqual(len(graph),len(rows))
                    self.assertEqual(len(ordered),len(rows))
                    for row in rows:
                        model=row["identity"]["model"]
                        self.assertEqual(set(row["values"]),set(s.ROW_COLUMNS[model]))
                        for ref in row["references"]:
                            self.assertLess(ordered.index(s.row_key(ref["identity"])),ordered.index(s.row_key(row["identity"])))
            self.assertEqual([x["operation"] for x in path["transitions"]],
                             ["ADD_ROOTS","ADD_DEPENDENTS","READ_CONTROLLED_SLICE","REMOVE_DEPENDENTS","REMOVE_ROOTS"])
            for i,edge in enumerate(path["transitions"]):
                self.assertIsNone(edge["writer"])
                self.assertEqual((edge["before_digest"],edge["after_digest"]),
                    (path["states"][i]["state_digest"],path["states"][i+1]["state_digest"]))
                changed=root_images if i in (0,4) else all_images[len(root_images):] if i in (1,3) else []
                self.assertEqual(len(edge["changes"]),len(changed))
                by_id={self.digest(r["identity"]):r for r in changed}
                for change in edge["changes"]:
                    row=by_id.pop(self.digest(change["identity"]))
                    add=i<2
                    kind=("ADD_" if add else "REMOVE_")+("MEMBERSHIP" if row["identity"]["model"]=="ResourceCompetency" else "ROW")
                    self.assertEqual(change,dict(identity=row["identity"],kind=kind,
                        fields={k:dict(before=None if add else v,after=v if add else None) for k,v in row["values"].items()},
                        before_digest=None if add else row["expected_row_digest"],after_digest=row["expected_row_digest"] if add else None))
                self.assertEqual(by_id,{})
            self.assertEqual(path["reads"],[dict(state_digest=path["states"][3]["state_digest"],ordinal=3,
                inputs=dict(scope="CONTROLLED_SCHEMA_SLICE",scenario="B07"),
                expected_obligations=dict(physical_execution=False,actual_comparison=False))])
            # Binding variants do not acquire a managed noncanonical UUID.
            if ns in (74,76):
                with self.assertRaisesRegex(s.SafetyError,"INVALID_UUID"):
                    s.row_key(dict(model="Competency",key=dict(id=self.expected_binding(ns)[2])))

    def test_v2b2b3b_immutable_population_source_and_execution_references(self):
        import hashlib
        root=Path(s.__file__).resolve().parents[1]
        def blob(data):
            return hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()
        sources=dict(population_reader=["app/infrastructure/sql/project_communication_repository.py",
                "0f948d4612647eccc8722efbe52c1aa292507b94"],
            population_domain=["app/domain/superintendent_population.py","dbc6b6972ab76cf441287eb8d878030518d6c91a"],
            population_fragment="f2febe3b9bccf4e065483942861c5a6faef059f5")
        for path,sha in (sources["population_reader"],sources["population_domain"]):
            self.assertEqual(blob((root/path).read_bytes()),sha)
        reader=(root/sources["population_reader"][0]).read_bytes()
        start=reader.index(b"    def read_superintendent_population(")
        # Verify exact retained fragment (includes the return line's newline).
        end=reader.index(b"        return SuperintendentPopulation(configured, employees=employees)\n",start)
        end+=len(b"        return SuperintendentPopulation(configured, employees=employees)\n")
        self.assertEqual(blob(reader[start:end]),sources["population_fragment"])
        history=(root/"tests/test_superintendent_population.py").read_bytes()
        self.assertEqual(blob(history),"0656c249c4308c98bf90222d2debabc347518263")
        self.assertIn(b"class SuperintendentPopulationTests(",history)
        methods=(("test_binding_diagnostics_and_valid_empty","SQLITE_BINDING_DIAGNOSTICS_AND_VALID_EMPTY"),
                 ("test_canonical_membership_and_independent_active_flags","SQLITE_EXACT_MEMBERSHIP_AND_INDEPENDENT_ACTIVITY"))
        for method,_ in methods:
            self.assertIn(("def "+method+"(").encode(),history)
        runs=(("1b1803fa90a9d2c0603cb7335bb77c289207994c",3304,46659839070,142686195387),
              ("1f1d64c4e0a30e89da50559cbbc3604bd5f42705",3305,46698514802,142825262937))
        for ns,suffix,_,_ in self.MATRIX:
            o=self.records["B07-"+suffix]["observations"]
            self.assertEqual(o["source_references"],sources)
            selected=(0,1) if ns==77 else (1,) if ns==78 else (0,)
            fixed=[dict(file="tests/test_superintendent_population.py",source_blob="0656c249c4308c98bf90222d2debabc347518263",
                test_class="SuperintendentPopulationTests",test_method=methods[i][0],scope=methods[i][1],
                correspondence="ANALOGOUS_BEHAVIOR_ONLY",exact_case_executed=False,
                execution=dict(source_head=head,workflow_number=number,run_id=run,job_id=job,
                    attempt=1,outcome="PASS",environment="SQLITE"))
                for i in selected for head,number,run,job in runs]
            self.assertEqual(o["evidence_references"],fixed)

    def test_v2b2b3b_coherent_mutations_and_forged_authority(self):
        for key in self.keys:
            original=self.records[key]
            for change in (dict(tier="T0"),dict(disposition="READY"),dict(physical_status="PASS"),
                           dict(evidence_class="SCHEMA_COMPATIBLE_SYNTHETIC"),dict(grant=True),
                           dict(blocked_by=[]),dict(fixture=original["managed_slice"] or {})):
                with self.assertRaisesRegex(s.SafetyError,"B07_POP_CASE_MISMATCH"):
                    s.validate_b07_population_case(dict(original,**change))
            for field in ("input_digest","expectation_digest"):
                wrong=copy.deepcopy(original);wrong["observations"][field]="0"*64
                with self.assertRaisesRegex(s.SafetyError,"B07_POP_CASE_MISMATCH"):
                    s.validate_b07_population_case(wrong)
            wrong=copy.deepcopy(original);o=wrong["observations"]
            o["evidence_references"][0]["exact_case_executed"]=True
            with self.assertRaisesRegex(s.SafetyError,"B07_POP_CASE_MISMATCH"):
                s.validate_b07_population_case(wrong)
        # Coherent replacement of a configured/returned comparison spelling,
        # preserving outcome logic and both digests rather than corrupting a hash.
        for ns,key in zip((74,75,76),self.keys[:3]):
            wrong=copy.deepcopy(self.records[key]);o=wrong["observations"]
            old=o["inputs"]["configured_binding"]
            replacement={74:old.replace("8692A","8692B"),75:"Q869-B75-comp-\u00e8",76:old+" "}[ns]
            self.assertNotIn(replacement,(old,o["inputs"]["bound_competency"]["id"]))
            for field in ("inputs","expectation"):
                serialized=json.dumps(o[field],ensure_ascii=False).replace(old,replacement)
                if ns==74:
                    serialized=serialized.replace("8692a000-0000-4000-8000-740000000090","8692b000-0000-4000-8000-740000000090")
                o[field]=json.loads(serialized)
            o["input_digest"]=self.digest(o["inputs"]);o["expectation_digest"]=self.digest(o["expectation"])
            with self.assertRaisesRegex(s.SafetyError,"B07_POP_CASE_MISMATCH"):
                s.validate_b07_population_case(wrong)
        for key,change in ((self.keys[3],lambda e:e.update(delivery_authority_inferred=True)),
                (self.keys[4],lambda e:e.update(raw_fk_exact_recheck_available=True)),
                (self.keys[4],lambda e:e.update(physical_membership_authority_established=True)),
                (self.keys[0],lambda e:e["binding_controls"][6].update(complete=False,diagnostic="SUPERINTENDENT_BINDING_INVALID"))):
            wrong=copy.deepcopy(self.records[key]);o=wrong["observations"]
            change(o["expectation"]);o["expectation_digest"]=self.digest(o["expectation"])
            with self.assertRaisesRegex(s.SafetyError,"B07_POP_CASE_MISMATCH"):
                s.validate_b07_population_case(wrong)
        wrong=copy.deepcopy(self.records[self.keys[3]]);o=wrong["observations"]
        d,e=o["inputs"]["binding_controls"][-1],o["expectation"]["binding_controls"][-1]
        self.assertEqual((d["control"],e["control"]),("RAW_SELECTED_VALUES","RAW_SELECTED_VALUES"))
        d["returned_rows"][0][3]=" Q869-B77-alternative "
        e["employees"][0]["display_name"]=" Q869-B77-alternative "
        o["input_digest"]=self.digest(o["inputs"]);o["expectation_digest"]=self.digest(o["expectation"])
        with self.assertRaisesRegex(s.SafetyError,"B07_POP_CASE_MISMATCH"):
            s.validate_b07_population_case(wrong)
        wrong=copy.deepcopy(self.records[self.keys[4]]);o=wrong["observations"]
        o["inputs"]["hypothetical_join_controls"][0]["raw_fk"]="Q869-B78-join-e "
        o["input_digest"]=self.digest(o["inputs"])
        with self.assertRaisesRegex(s.SafetyError,"B07_POP_CASE_MISMATCH"):
            s.validate_b07_population_case(wrong)

    def test_v2b2b3b_preserve_all_76_accepted_records_exact_starting_source(self):
        import hashlib
        source=Path(s.__file__).read_bytes()
        marker=b"\n\n# C1b.2a-V2b.2b.3: independent B07 population comparison specifications."
        parent,found,_=source.partition(marker)
        self.assertTrue(found)
        self.assertEqual(hashlib.sha1(b"blob "+str(len(parent)).encode()+b"\0"+parent).hexdigest(),
                         "e2dfb20906fe2deeb58faa52ab3bf844e5ef6535")
        namespace={"__name__":"q869_v2b2b3_parent","__file__":s.__file__}
        exec(compile(parent,"q869_v2b2b3_parent","exec"),namespace)
        c08=("C08-B0899","C08-B0900","C08-B0901","C08-B1802","C08-S-GLOBAL-EMPTY","C08-S-MULTI-CLASS","C08-S-OUT-OF-WEEK")
        identity=[key for row in B06B11ScenarioCompilerTests.MATRIX.values() for key in row]
        mpb=[f"{scenario}-{suffix}" for scenario,suffixes in ManagerPopulationBindingScenarioTests.MATRIX.items() for suffix in suffixes]
        b05=["B05-"+row[1] for row in B05ScenarioCompilerTests.MATRIX+B05ScenarioCompilerTests.GATED]
        positive=["B02-"+row[1] for row in B02PositiveScenarioCompilerTests.CASES]
        faults=["B02-"+row[1] for row in B02FaultScenarioCompilerTests.MATRIX]
        final=list(B02FinalScenarioCompilerTests.CASES)
        b07=["B07-"+row[1] for row in B07ComparisonScenarioTests.MATRIX]
        self.assertEqual(tuple(map(len,(c08,identity,mpb,b05,positive,faults,final,b07))),(7,16,16,17,7,8,2,3))
        self.assertEqual(namespace["b07_case_specification"](),s.b07_case_specification())
        for name,keys,args in (("compile_c08_scenario_case",c08,("2030-01-07",)),
            ("compile_b06_b11_scenario_case",identity,()),("compile_b01_b03_b04_scenario_case",mpb,()),
            ("compile_b05_scenario_case",b05,()),("compile_b02_positive_case",positive,()),
            ("compile_b02_fault_case",faults,()),("compile_b02_final_case",final,()),("compile_b07_case",b07,())):
            for key in keys:
                with self.subTest(case=key):
                    self.assertEqual(s.canonical(namespace[name](key,*args)),s.canonical(getattr(s,name)(key,*args)))

    def test_v2b2b3b_combined_b07_inventory_preservation(self):
        identity=s.b07_case_specification()
        population=s.b07_population_case_specification()
        expected=["B07-ID-CASE","B07-ID-ACCENT","B07-ID-TRAILING-SPACE"]+self.keys
        self.assertEqual([r["case_id"] for r in identity+population],expected)
        self.assertEqual([r["namespace"] for r in identity+population],list(range(71,79)))
        self.assertEqual(len(set(expected)),8)
        accepted=[s.compile_b07_case(r["case_id"]) for r in identity]
        self.assertEqual([r["case_id"] for r in s.validate_b07_cases(accepted)],expected[:3])
        self.assertEqual([r["case_id"] for r in s.validate_b07_population_cases(list(self.records.values()))],expected[3:])
        with self.assertRaisesRegex(s.SafetyError,"B07_POP_CASE_INVENTORY"):
            s.validate_b07_population_cases(accepted+list(self.records.values()))
        with self.assertRaisesRegex(s.SafetyError,"B07_CASE_INVENTORY"):
            s.validate_b07_cases(accepted+list(self.records.values()))


# C1b.2a-V2b.2b.4a: independent B08 uniqueness rejection specifications.
class B08UniqueScenarioTests(unittest.TestCase):
    # Fixed case, model, physical index and source-line authority; not obtained
    # from the compiler's matrix or from its generated observations.
    MATRIX = (
        (79, "RESOURCE-EXTERNAL-ID", "Resource", "resources", "ux_resources_external_id_not_null", ("external_id",), "external_id IS NOT NULL", "resource_identity_constraints.py", 8, 435, 6),
        (80, "USER-OIDC", "AppUser", "app_users", "ux_app_users_oidc_identity_not_null", ("issuer", "subject"), "issuer IS NOT NULL AND subject IS NOT NULL", "identity_models.py", 32, 304, 4),
        (81, "USER-EMPLOYEE", "AppUser", "app_users", "ux_app_users_employee_external_id_not_null", ("employee_external_id",), "employee_external_id IS NOT NULL", "identity_models.py", 41, 302, 4),
        (82, "USER-CONTACT", "AppUser", "app_users", "ux_app_users_business_contact_id_not_null", ("business_contact_id",), "business_contact_id IS NOT NULL", "identity_models.py", 56, 301, 6),
        (83, "USER-ERP", "AppUser", "app_users", "ux_app_users_erp_user_id_not_null", ("erp_user_id",), "erp_user_id IS NOT NULL", "identity_models.py", 48, 303, 0),
        (84, "CONTACT-EXTERNAL-IDENTITY", "BusinessContact", "business_contacts", "ux_business_contacts_ext_identity", ("external_system", "external_entity", "external_id"), "external_id IS NOT NULL", "business_contact_models.py", 34, 90, 4),
        (85, "DEMAND-NONNULL", "WorkforceRequest", "workforce_requests", "ux_workforce_requests_demand_number", ("legacy_demand_number",), None, "identity_constraints.py", 10, 828, 0),
        (86, "DEMAND-SECOND-NULL", "WorkforceRequest", "workforce_requests", "ux_workforce_requests_demand_number", ("legacy_demand_number",), None, "identity_constraints.py", 10, 828, 0),
        (87, "SEGMENT-NONNULL", "ResourceRequirement", "resource_requirements", "ux_resource_requirements_segment_id", ("legacy_segment_id",), None, "identity_constraints.py", 15, 1134, 0),
        (88, "SEGMENT-SECOND-NULL", "ResourceRequirement", "resource_requirements", "ux_resource_requirements_segment_id", ("legacy_segment_id",), None, "identity_constraints.py", 15, 1134, 0),
    )
    SOURCES = {
        "resource_identity_constraints.py": "3624f27269c409de472eb309974e9a747d7e3127",
        "identity_constraints.py": "837248169a71280c30a61452675eb9b35da347c1",
        "identity_models.py": "cfc18df8ea121e832e7156351b2bf423ca3d0c33",
        "business_contact_models.py": "f9850b9dd6a9611d391c8a0fcf8ded72304fbe95",
        "models.py": "a0ec48d43d74cce84fa833df58d25e1f326d6dc3",
        "erp_user_models.py": "5ea8d35464e39265c5c92a54e52ccb41879af386",
    }
    MIGRATION = "migrations/versions/0001_v2_production_baseline.py"
    MIGRATION_BLOB = "3c025e52863cb28c0a3f232f39f4ede4c12f0953"
    BASE_BLOCKERS = {
        "CASE_TO_TIER_AUTHORITY", "ALLOCATION_AUTHORITY_UNVERIFIED",
        "PHYSICAL_EXECUTION", "INDEPENDENT_OUTCOME", "DEPLOYMENT_BINDING_UNVERIFIED",
        "GLOBAL_POPULATION_BACKGROUND_UNVERIFIED", "EVIDENCE_DISPOSITION_REVIEW_REQUIRED",
        "DEPLOYED_COMPARISON_UNVERIFIED", "PHYSICAL_COLLISION_AND_FK_AUTHORITY_UNVERIFIED",
        "TRANSACTION_DISPOSITION_UNVERIFIED", "NONFIXTURE_PRESERVATION_UNVERIFIED",
        "ACTUAL_ENGINE_CONSTRAINT_EVIDENCE_REQUIRED",
    }

    @classmethod
    def setUpClass(cls):
        cls.keys = ["B08-" + row[1] for row in cls.MATRIX]
        cls.records = {key: s.compile_b08_unique_case(key) for key in cls.keys}

    @staticmethod
    def uid(ns, slot):
        return "86910000-0000-4000-8000-" + str(ns) + str(slot).zfill(10)

    @staticmethod
    def digest(value):
        import hashlib
        return hashlib.sha256(json.dumps(value, ensure_ascii=True, sort_keys=True,
            separators=(",", ":"), allow_nan=False).encode("ascii")).hexdigest()

    @staticmethod
    def blob(data):
        import hashlib
        return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()

    def fixed_keys(self, ns):
        prefix = "Q869-B" + str(ns)
        if ns == 79:
            return {"external_id": prefix + "-A"}, {"external_id": prefix + "-B"}
        if ns == 80:
            return ({"issuer": prefix + "-issuer", "subject": prefix + "-A"},
                    {"issuer": prefix + "-issuer", "subject": prefix + "-B"})
        if ns == 81:
            return {"employee_external_id": prefix + "-A"}, {"employee_external_id": prefix + "-B"}
        if ns == 82:
            return {"business_contact_id": self.uid(ns, 11)}, {"business_contact_id": self.uid(ns, 12)}
        if ns == 83:
            return {"erp_user_id": prefix + "-A"}, {"erp_user_id": prefix + "-B"}
        if ns == 84:
            return ({"external_system": "RESOURCEPLANNER", "external_entity": "EMPLOYEE", "external_id": prefix + "-A"},
                    {"external_system": "ACUMATICA", "external_entity": "EMPLOYEE", "external_id": prefix + "-A"})
        column = "legacy_demand_number" if ns in (85, 86) else "legacy_segment_id"
        return {column: None if ns in (86, 88) else prefix + "-A"}, {column: prefix + "-B"}

    def fixed_values(self, ns, model, slot, changes):
        prefix = "Q869-B" + str(ns)
        stamp = "2030-01-01T00:00:00Z"
        values = dict(id=self.uid(ns, slot), active=True, email=None, created_at=stamp, updated_at=stamp)
        if model == "Resource":
            values.update(name=prefix + "-R" + str(slot), external_id=None, residence_city=None,
                coordinator_contact_id=None, resource_class=None, competencies=None, note=None,
                erp_status=None, erp_active=True, erp_department_description=None, erp_department_code=None,
                erp_employee_class=None, erp_supervisor_external_id=None, erp_phone=None,
                erp_branch_code=None, erp_contact_id=None, sort_order=0)
        elif model == "AppUser":
            values.update(display_name=prefix + "-U" + str(slot), issuer=None, subject=None,
                employee_external_id=None, erp_user_id=None, business_contact_id=None, roles_json="[]")
        else:
            self.assertEqual(model, "BusinessContact")
            values.update(display_name=prefix + "-C" + str(slot), phone=None, source="LOCAL",
                external_system=None, external_entity=None, external_id=None, version=1)
        values.update(changes)
        return values

    def fixed_image(self, ns, model, slot, changes, alternate=(), parent_slot=None):
        values = self.fixed_values(ns, model, slot, changes)
        references = [] if parent_slot is None else [
            dict(column="business_contact_id", target_column="id", kind="PHYSICAL",
                 identity=dict(model="BusinessContact", key=dict(id=self.uid(ns, parent_slot))))]
        return dict(identity=dict(model=model, key=dict(id=self.uid(ns, slot))),
            values=values, alternate_keys=list(alternate), collision_keys=[], references=references,
            expected_row_digest=self.digest(dict(schema_version=3, model=model, values=values)))

    def fixed_images(self, ns, model):
        first, distinct = self.fixed_keys(ns)
        rows = [self.fixed_image(ns, model, slot, key, [key], 10 + slot if ns == 82 else None)
                for slot, key in ((1, first), (2, distinct))]
        rows += [self.fixed_image(ns, model, slot, {}) for slot in (3, 4)]
        if ns == 82:
            rows += [self.fixed_image(ns, "BusinessContact", slot, {}) for slot in (11, 12)]
        if ns == 79:
            employee = first["external_id"]
            contact = dict(external_system="RESOURCEPLANNER", external_entity="EMPLOYEE", external_id=employee)
            user = dict(employee_external_id=employee, business_contact_id=self.uid(ns, 11))
            rows.append(self.fixed_image(ns, "BusinessContact", 11, contact, [contact]))
            # AppUser has two separately applicable filtered unique keys.
            rows.append(self.fixed_image(ns, "AppUser", 12, user,
                [{"business_contact_id": self.uid(ns, 11)}, {"employee_external_id": employee}], 11))
        return rows

    def test_v2b2b4a_inventory_and_exact_constraint_source(self):
        specs = s.b08_unique_case_specification()
        self.assertEqual([r["case_id"] for r in specs], self.keys)
        self.assertEqual([r["namespace"] for r in specs], list(range(79, 89)))
        older_namespaces = {r[1] for matrix in (
            s._C08_CASE_SPECS, s._B_IDENTITY_CASES, s._B_MPB_CASES, s._B05_CASES,
            s._B02_POSITIVE, s._B02_FAULTS, s._B02_FINAL, s._B07_CASES, s._B07_POP_CASES)
            for r in matrix}
        self.assertTrue(older_namespaces.isdisjoint(range(79, 89)))
        self.assertEqual(len({row[4] for row in self.MATRIX}), 8)
        self.assertEqual([r["case_id"] for r in s.validate_b08_unique_cases(list(self.records.values())[::-1])], self.keys)
        for ns, suffix, model, table, index, columns, where, source, line, migration_line, count in self.MATRIX:
            row = self.records["B08-" + suffix]
            self.assertEqual((row["namespace"], row["scenario"], row["sequence"], row["obligation_source"],
                row["fixture"], row["tier"], row["disposition"], row["physical_status"], row["reason"]),
                (ns, "B08", ["S", "REJECT", "ROLLBACK", "V"], "RUNBOOK_B08", None, None,
                 "BLOCKED", "NOT_RUN", "B08_CASE_TO_TIER_AUTHORITY_UNSPECIFIED"))
            self.assertEqual(row["evidence_class"], "SCHEMA_COMPATIBLE_SYNTHETIC" if count else "PROFILE_GATED")
            self.assertEqual(row["managed_slice"] is not None, bool(count))
            extra = set()
            if ns == 83:
                extra.update(("APPUSER_ERP_USER_ID_RESTRICTED", "ERP_TARGET_PROFILE_UNSUPPORTED"))
            if ns >= 85:
                extra.update(("LEGACY_PROFILE_GATED", "COMPLETE_ORIGINATING_RELATIONSHIPS_UNVERIFIED"))
            if ns in (86, 88):
                extra.update(("TABLE_WIDE_NULL_SLOT_AUTHORITY_UNVERIFIED", "SEPARATE_NULL_CASE_AUTHORIZATION_REQUIRED"))
            self.assertEqual(set(row["blocked_by"]), self.BASE_BLOCKERS | extra)
            model_file = source if model in ("AppUser", "BusinessContact") else "models.py"
            model_line = {"Resource": 265, "AppUser": 23, "BusinessContact": 20,
                          "WorkforceRequest": 492, "ResourceRequirement": 817}[model]
            self.assertEqual(row["constraint"], dict(model=model, table=table, index=index, columns=list(columns),
                unique=True, sqlite_where=where, mssql_where=where,
                source=dict(orm=dict(file="app/infrastructure/sql/" + source, blob=self.SOURCES[source], line=line),
                    model=dict(file="app/infrastructure/sql/" + model_file, blob=self.SOURCES[model_file], line=model_line),
                    migration=dict(file=self.MIGRATION, blob=self.MIGRATION_BLOB, line=migration_line))))
            self.assertEqual(row["dialect_expectation"], dict(mssql="REJECT",
                sqlite="ALLOW" if ns in (86, 88) else "REJECT",
                null_rule="FILTERED_MULTIPLE_NULLS" if where else "MSSQL_ONE_NULL_SQLITE_MULTIPLE_NULLS",
                comparison_verified=False, engine_observed=False))

    def test_v2b2b4a_actual_orm_metadata_and_baseline_index_declarations(self):
        import ast
        from app.infrastructure.sql import Base
        root = Path(s.__file__).resolve().parents[1]
        for filename, expected in self.SOURCES.items():
            self.assertEqual(self.blob((root / "app/infrastructure/sql" / filename).read_bytes()), expected)
        migration = (root / self.MIGRATION).read_bytes()
        self.assertEqual(self.blob(migration), self.MIGRATION_BLOB)
        migration_lines = migration.decode("utf-8").splitlines()
        tree = ast.parse(migration)
        for ns, suffix, model, table, index, columns, where, source, line, migration_line, count in self.MATRIX:
            actual_table = Base.metadata.tables[table]
            matches = [i for i in actual_table.indexes if i.name == index]
            self.assertEqual(len(matches), 1)
            actual = matches[0]
            self.assertTrue(actual.unique)
            self.assertEqual(tuple(c.name for c in actual.columns), columns)
            for dialect in ("sqlite", "mssql"):
                predicate = actual.dialect_options[dialect]["where"]
                self.assertEqual(None if predicate is None else str(predicate), where)
            orm_lines = (root / "app/infrastructure/sql" / source).read_text(encoding="utf-8").splitlines()
            self.assertIn(index, orm_lines[line])
            call = ast.parse(migration_lines[migration_line - 1].strip()).body[0].value
            self.assertEqual(call.func.attr, "create_index")
            self.assertEqual(ast.literal_eval(call.args[0]), index)
            self.assertEqual(tuple(ast.literal_eval(call.args[1])), columns)
            keywords = {kw.arg: kw.value for kw in call.keywords}
            self.assertIs(ast.literal_eval(keywords["unique"]), True)
            for dialect in ("sqlite", "mssql"):
                pred = keywords.get(dialect + "_where")
                self.assertEqual(None if pred is None else ast.literal_eval(pred.args[0]), where)
            owners = [node for node in ast.walk(tree) if isinstance(node, ast.With)
                and node.lineno <= migration_line <= node.end_lineno
                and any(isinstance(item.context_expr, ast.Call)
                    and isinstance(item.context_expr.func, ast.Attribute)
                    and item.context_expr.func.attr == "batch_alter_table"
                    and ast.literal_eval(item.context_expr.args[0]) == table for item in node.items)]
            self.assertEqual(len(owners), 1)
        users = Base.metadata.tables["app_users"]
        self.assertEqual({fk.parent.name: fk.target_fullname for fk in users.foreign_keys},
            {"business_contact_id": "business_contacts.id", "erp_user_id": "erp_user_directory.user_id"})
        for table in ("workforce_requests", "resource_requirements"):
            self.assertIn("projects.id", {fk.target_fullname for fk in Base.metadata.tables[table].foreign_keys})

    def test_v2b2b4a_independent_complete_valid_starting_images(self):
        total = 0
        for ns, suffix, model, _, _, _, _, _, _, _, count in self.MATRIX:
            actual = self.records["B08-" + suffix]["managed_slice"]
            if not count:
                self.assertIsNone(actual)
                continue
            fixed = self.fixed_images(ns, model)
            by_key = {self.digest(row["identity"]): row for row in fixed}
            self.assertEqual(len(by_key), count)
            # Independent topological ordering, not the compiler graph order.
            remaining = set(by_key)
            ordered = []
            while remaining:
                ready = sorted(k for k in remaining if all(self.digest(ref["identity"]) in ordered
                    for ref in by_key[k]["references"]))
                self.assertTrue(ready)
                ordered.extend(ready)
                remaining.difference_update(ready)
            expected_rows = [by_key[k] for k in ordered]
            self.assertEqual(actual["rows"], expected_rows)
            expected = dict(rows=expected_rows, resource_multiplicity=[],
                setup_order=[r["identity"] for r in expected_rows],
                cleanup_order=[r["identity"] for r in reversed(expected_rows)])
            self.assertEqual(actual, dict(expected, state_digest=self.digest(expected)))
            graph, order, collisions = s.reconcile_managed_graph(actual["rows"])
            self.assertEqual((len(graph), list(order), collisions), (count, ordered, {}))
            for row in actual["rows"]:
                kind, values = row["identity"]["model"], row["values"]
                self.assertEqual(set(values), set(s.ROW_COLUMNS[kind]))
                self.assertEqual(s.normalize_managed_values(kind, values), values)
                s.validate_model_profile(kind, values,
                    lambda parent, identity: by_key[self.digest(dict(model=parent, key=dict(id=identity)))]["values"],
                    scenarios=("B08",))
            total += count
        self.assertEqual(total, 24)

    def test_v2b2b4a_filtered_controls_and_isolated_attempts(self):
        for ns, suffix, model, _, index, columns, where, _, _, _, count in self.MATRIX:
            row = self.records["B08-" + suffix]
            controls = row["observations"]["inputs"]["controls"]
            mutation = row["observations"]["inputs"]["hypothetical_mutation"]
            first, distinct = self.fixed_keys(ns)
            self.assertEqual(controls["anchor"], dict(id=self.uid(ns, 1), **first))
            self.assertEqual(controls["distinct"], dict(id=self.uid(ns, 2), **distinct))
            self.assertNotEqual(first, distinct)
            self.assertEqual(controls["null_pair"], [dict(id=self.uid(ns, slot), **dict.fromkeys(columns))
                for slot in (3, 4)])
            self.assertEqual(controls["null_pair_expected"], dict(mssql="ALLOW" if where else "REJECT_SECOND_NULL", sqlite="ALLOW"))
            self.assertIs(controls["null_pair_separate_from_rejected_transaction"], True)
            self.assertIs(controls["complete_valid_images"], bool(count))
            self.assertEqual(mutation["attempted_primary_key"], {"id": self.uid(ns, 9)})
            self.assertEqual(mutation["conflicting_primary_key"], {"id": self.uid(ns, 1)})
            self.assertEqual(mutation["conflicting_key"], first)
            self.assertEqual(mutation["intended_index"], index)
            if count:
                self.assertEqual(mutation["values"], self.fixed_values(ns, model, 9, first))
                start = row["managed_slice"]["rows"]
                self.assertNotIn(self.uid(ns, 9), [r["values"]["id"] for r in start])
                self.assertEqual(s.derived_alternate_keys(model, mutation["values"]), [first])
                self.assertEqual([r["identity"]["key"]["id"] for r in start
                    if r["identity"]["model"] == model and first in r["alternate_keys"]], [self.uid(ns, 1)])
                if model == "AppUser":
                    self.assertIsNone(mutation["values"]["erp_user_id"])
                if ns == 82:
                    self.assertEqual(controls["required_references"],
                        [dict(column="business_contact_id", target="business_contacts.id", value=self.uid(ns, 11))])
                    self.assertEqual(controls["control_reference_obligations"],
                        [dict(control_primary_key={"id": self.uid(ns, slot)}, column="business_contact_id",
                              target="business_contacts.id", value=self.uid(ns, slot + 10), target_valid_required=True)
                         for slot in (1, 2)])
            if ns == 79:
                self.assertEqual(controls["cross_table_employee_link_control"], dict(resource_id=self.uid(ns, 1),
                    contact_id=self.uid(ns, 11), user_id=self.uid(ns, 12), employee_external_id="Q869-B79-A"))
                self.assertEqual(row["managed_slice"]["resource_multiplicity"], [])
            else:
                self.assertIsNone(controls["cross_table_employee_link_control"])

    def test_v2b2b4a_restricted_erp_and_legacy_null_slot_obligations(self):
        for ns, suffix, model, _, _, columns, _, _, _, _, count in self.MATRIX:
            row = self.records["B08-" + suffix]
            c = row["observations"]["inputs"]["controls"]
            m = row["observations"]["inputs"]["hypothetical_mutation"]
            self.assertIs(c["ordinary_legacy_null_controls_require_separate_authorization"], ns >= 85)
            if count:
                self.assertEqual(c["prerequisites"], [])
                self.assertIsNone(c["null_slot"])
                continue
            self.assertIsNone(row["managed_slice"])
            self.assertIs(m["complete_values"], False)
            self.assertIs(c["complete_valid_images"], False)
            first, distinct = self.fixed_keys(ns)
            if ns == 83:
                self.assertEqual(m["values"], dict(id=self.uid(ns, 9), erp_user_id="Q869-B83-A",
                    issuer=None, subject=None, employee_external_id=None, business_contact_id=None))
                self.assertEqual(c["completeness"], "VALID_COMPLETE_APPUSER_AND_ERP_FK_REQUIRED_NOT_ADMITTED")
                self.assertEqual(c["prerequisites"], ["VALID_ERP_DIRECTORY_TARGET_AND_DISTINCT_CONTROL_TARGET",
                    "APPUSER_ERP_USER_ID_MUST_REMAIN_NULL_IN_REVIEWED_PROFILE"])
                self.assertEqual(c["required_references"], [dict(column="erp_user_id",
                    target="erp_user_directory.user_id", value="Q869-B83-A")])
                self.assertEqual(c["control_reference_obligations"],
                    [dict(control_primary_key={"id": self.uid(ns, slot)}, column="erp_user_id",
                          target="erp_user_directory.user_id", value=key["erp_user_id"], target_valid_required=True)
                     for slot, key in ((1, first), (2, distinct))])
                self.assertIsNone(c["null_slot"])
                # Profile rejection is offline; never attempt an actual FK write.
                with self.assertRaises(s.SafetyError):
                    s.normalize_managed_values("AppUser", self.fixed_values(ns, "AppUser", 9, first))
            else:
                self.assertNotIn(model, s.REVIEWED_PROFILES)
                expected = dict(id=self.uid(ns, 9), project_id=self.uid(ns, 11), **first)
                if model == "ResourceRequirement":
                    expected.update(origin="AD_HOC", workforce_request_id=None)
                self.assertEqual(m["values"], expected)
                self.assertEqual(c["completeness"], "COMPLETE_LEGACY_ROW_AND_RELATIONSHIPS_NOT_ADMITTED")
                self.assertEqual(c["required_references"], [dict(column="project_id",
                    target="projects.id", value=self.uid(ns, 11))])
                self.assertEqual(c["control_reference_obligations"],
                    [dict(control_primary_key={"id": self.uid(ns, slot)}, column="project_id",
                          target="projects.id", value=self.uid(ns, 11), target_valid_required=True)
                     for slot in (1, 2, 3, 4)])
                base = ["VALID_OWNED_PROJECT_AND_COMPLETE_ORIGINATING_ROW", "ALL_OTHER_REQUIRED_COLUMNS_AND_CONSTRAINTS_VERIFIED",
                    "EXPLICIT_NONNULL_RUN_SCOPED_LEGACY_IDS_FOR_ORDINARY_FIXTURES"]
                if ns in (86, 88):
                    base += ["TABLE_WIDE_NULL_SLOT_INSPECTION", "STOP_IF_NULL_SLOT_NOT_AVAILABLE_FOR_OWNED_SETUP",
                        "DISTINGUISH_FIXTURE_AND_NONFIXTURE_OCCUPANCY", "NO_MODIFY_DELETE_RENAME_OR_CLAIM_NONFIXTURE_OCCUPANT",
                        "SEPARATE_FUTURE_NULL_CASE_AUTHORIZATION"]
                    self.assertEqual(c["null_slot"], dict(entire_table_verification_required=True, pre_setup_null_count=0,
                        post_setup_null_count=1, owned_anchor_primary_key={"id": self.uid(ns, 1)},
                        no_namespace_inference=True, distinguish_fixture_nonfixture=True,
                        if_occupied_or_uncertain="STOP_RETAIN_RECOVERY_OBLIGATIONS",
                        modify_delete_rename_claim_nonfixture=False, separate_authorization_required=True,
                        post_rollback_anchor_unchanged_required=True))
                    self.assertIsNone(first[columns[0]])
                else:
                    self.assertIsNone(c["null_slot"])
                    self.assertIsNotNone(first[columns[0]])
                self.assertEqual(c["prerequisites"], base)

    def test_v2b2b4a_expected_rejection_rollback_preservation_and_history(self):
        history = (
            ("test_r1a_07_actual_orm_metadata_inventory", "ORM_METADATA_PK_FK_UNIQUE_FILTERS", "ORM_METADATA"),
            ("test_r1a_09_resource_nonunique_collision_and_owned_multiplicity", "OFFLINE_RESOURCE_COLLISION_AND_MULTIPLICITY", "OFFLINE"),
            ("test_v1_r2_resource_physical_key_views_and_nulls", "OFFLINE_RESOURCE_KEY_VIEWS_NULLS_AND_COLLISIONS", "OFFLINE"),
            ("test_v1_r2_legacy_unfiltered_unique_keys", "OFFLINE_LEGACY_KEY_VIEWS_AND_COLLISIONS", "OFFLINE"),
            ("test_v1_r2a_sqlite_null_behavior_is_not_sqlserver_authority", "MINIMAL_SQLITE_UNIQUE_NULL_AND_DUPLICATE_CONTROL", "SQLITE_MINIMAL"),
            ("test_r1a_13_draft_profiles_remain_gated", "OFFLINE_PROFILE_GATES", "OFFLINE"),
        )
        for method, _, _ in history:
            self.assertTrue(callable(getattr(QualificationSafetyTests, method)))
        for ns, suffix, model, table, index, _, _, _, _, _, count in self.MATRIX:
            row = self.records["B08-" + suffix]
            o = row["observations"]
            m = o["inputs"]["hypothetical_mutation"]
            self.assertEqual((m["kind"], m["model"], m["attempts_per_transaction"], m["owned"],
                m["executable"], m["grant"], m["actual_execution"]),
                ("HYPOTHETICAL_INSERT_DESCRIPTION_ONLY", model, 1, False, False, None, False))
            expected = dict(expected_constraint_category="UNIQUE_INDEX", intended_index=index,
                isolation_required=True, independently_isolated_in_reviewed_slice=bool(count),
                mssql_rejection_required=True, sqlite_rejection_required=ns not in (86, 88),
                actual_engine_index_identity_required=True, wrong_constraint_or_unexpected_success="STOP_AND_ROLLBACK",
                engine_result=None, error_number=None, error_message=None, transaction_result=None,
                commit_allowed=False, rollback_required=True, actual_rollback_verified=False,
                independent_absence_required=True, absent_attempted_primary_key={"id": self.uid(ns, 9)},
                independent_starting_rows_unchanged_required=True,
                preserved_starting_row_digests=None if not count else
                    [r["expected_row_digest"] for r in row["managed_slice"]["rows"]],
                independent_nonfixture_preservation_required=True, nonfixture_scope="ALL_AFFECTED_ROWS_AND_REFERENCES",
                independent_verification=dict(after_transaction_rollback=True, separate_observation=True,
                    target_table=table, attempted_primary_key_absent=True, intended_index_anchor_unchanged=True,
                    complete_conflict_and_incoming_reference_scope_required=True, nonfixture_primary_keys_and_row_digests_unchanged=True,
                    no_nonfixture_mutation_or_claim=True, verify_before_owned_cleanup=True,
                    cleanup_and_recovery_disposition_must_be_verified=True),
                actual_preservation_verified=False, automatic_retry=False, fallback=False, destructive_recovery=False,
                uncertain_disposition="STOP_RETAIN_RECOVERY_OBLIGATIONS", physical_ownership=False,
                deployed_constraint_binding_verified=False, operational_authority=False, resource_multiplicity=[])
            self.assertEqual(o["expectation"], expected)
            self.assertEqual(o["input_digest"], self.digest(o["inputs"]))
            self.assertEqual(o["expectation_digest"], self.digest(expected))
            selected = (0, 1, 2) if ns == 79 else (0, 3, 4, 5) if ns >= 85 else (0,)
            self.assertEqual(o["evidence_references"], [dict(file="tests/test_869_sqlserver_qualification_safety.py",
                source_blob="3534ee534af823f99075a869ed0a78bbc44f017e", test_class="QualificationSafetyTests",
                test_method=history[i][0], scope=history[i][1], correspondence="ANALOGOUS_BEHAVIOR_ONLY",
                exact_case_executed=False, execution=dict(source_head="e04f7f1450a64e713695779da21db32a8fa3d168",
                    workflow_number=3307, run_id=46727092379, job_id=142928062441, attempt=1,
                    outcome="PASS", environment=history[i][2])) for i in selected])

    def test_v2b2b4a_inventory_negative_and_rehashed_alternatives(self):
        records = list(self.records.values())
        for bad in (None, {}, records[:-1], records + records[:1], records[:-1] + [dict(records[-1], case_id="B08-EXTRA")],
                    records[:-1] + [None]):
            with self.assertRaisesRegex(s.SafetyError, "B08_UNIQUE_CASE_INVENTORY"):
                s.validate_b08_unique_cases(bad)
        for bad in (None, {}, {"case_id": 79}, {"case_id": "B08-EXTRA"}):
            with self.assertRaisesRegex(s.SafetyError, "B08_UNIQUE_CASE_IDENTITY"):
                s.validate_b08_unique_case(bad)
        for row in records:
            for change in (dict(physical_status="PASS"), dict(tier="T0"), dict(disposition="READY"),
                    dict(fixture={}), dict(grant=True), dict(blocked_by=[])):
                with self.assertRaisesRegex(s.SafetyError, "B08_UNIQUE_CASE_MISMATCH"):
                    s.validate_b08_unique_case(dict(row, **change))
            for field, changes in (("hypothetical_mutation", dict(executable=True, grant="T0")),
                ("hypothetical_mutation", dict(owned=True)), ("hypothetical_mutation", dict(attempts_per_transaction=2)),
                ("controls", dict(complete_valid_images=False))):
                wrong = copy.deepcopy(row)
                o = wrong["observations"]
                if all(o["inputs"][field].get(k) == v for k, v in changes.items()):
                    continue
                o["inputs"][field].update(changes)
                o["input_digest"] = self.digest(o["inputs"])
                with self.assertRaisesRegex(s.SafetyError, "B08_UNIQUE_CASE_MISMATCH"):
                    s.validate_b08_unique_case(wrong)
            for changes in (dict(engine_result="REJECTED", actual_rollback_verified=True, actual_preservation_verified=True),
                    dict(rollback_required=False, commit_allowed=True), dict(independent_nonfixture_preservation_required=False),
                    dict(operational_authority=True, physical_ownership=True), dict(automatic_retry=True, fallback=True),
                    dict(destructive_recovery=True), dict(independent_absence_required=False)):
                wrong = copy.deepcopy(row)
                o = wrong["observations"]
                o["expectation"].update(changes)
                o["expectation_digest"] = self.digest(o["expectation"])
                with self.assertRaisesRegex(s.SafetyError, "B08_UNIQUE_CASE_MISMATCH"):
                    s.validate_b08_unique_case(wrong)
            wrong = copy.deepcopy(row)
            wrong["observations"]["evidence_references"][0]["exact_case_executed"] = True
            with self.assertRaisesRegex(s.SafetyError, "B08_UNIQUE_CASE_MISMATCH"):
                s.validate_b08_unique_case(wrong)
        # Coherently rehash a distinct non-conflicting insert substituted for
        # the specified rejected attempt. Also reject a forged owned invalid row.
        wrong = copy.deepcopy(records[0])
        o = wrong["observations"]
        m = o["inputs"]["hypothetical_mutation"]
        m["values"]["external_id"] = "Q869-B79-C"
        m["conflicting_key"]["external_id"] = "Q869-B79-C"
        o["input_digest"] = self.digest(o["inputs"])
        with self.assertRaisesRegex(s.SafetyError, "B08_UNIQUE_CASE_MISMATCH"):
            s.validate_b08_unique_case(wrong)
        wrong = copy.deepcopy(records[0])
        starting = wrong["managed_slice"]
        invalid = self.fixed_image(79, "Resource", 9, {"external_id": "Q869-B79-A"},
            [{"external_id": "Q869-B79-A"}])
        starting["rows"].append(invalid)
        starting["setup_order"].append(invalid["identity"])
        starting["cleanup_order"].insert(0, invalid["identity"])
        starting["state_digest"] = self.digest({k: v for k, v in starting.items() if k != "state_digest"})
        with self.assertRaisesRegex(s.SafetyError, "ALTERNATE_COLLISION"):
            s.reconcile_managed_graph(starting["rows"])
        with self.assertRaisesRegex(s.SafetyError, "B08_UNIQUE_CASE_MISMATCH"):
            s.validate_b08_unique_case(wrong)
        for ns in (86, 88):
            wrong = copy.deepcopy(records[ns - 79])
            o = wrong["observations"]
            o["inputs"]["controls"]["null_slot"].update(pre_setup_null_count=1, modify_delete_rename_claim_nonfixture=True)
            o["input_digest"] = self.digest(o["inputs"])
            with self.assertRaisesRegex(s.SafetyError, "B08_UNIQUE_CASE_MISMATCH"):
                s.validate_b08_unique_case(wrong)

    def test_v2b2b4a_preserve_all_81_accepted_records_exact_starting_source(self):
        source = Path(s.__file__).read_bytes()
        marker = b"\n\n# C1b.2a-V2b.2b.4a: independent offline uniqueness rejection obligations."
        parent, found, _ = source.partition(marker)
        self.assertTrue(found)
        self.assertEqual(self.blob(parent), "6b2ae32119dbb75d4e95ac184be032641cacf614")
        test_source = Path(__file__).read_bytes()
        before, found, _ = test_source.partition(b"\n\n# C1b.2a-V2b.2b.4a: independent B08 uniqueness rejection specifications.")
        self.assertTrue(found)
        self.assertEqual(self.blob(before + b'\n\nif __name__ == "__main__":\n    unittest.main()\n'),
            "3534ee534af823f99075a869ed0a78bbc44f017e")
        namespace = {"__name__": "q869_v2b2b4a_parent", "__file__": s.__file__}
        exec(compile(parent, "q869_v2b2b4a_parent", "exec"), namespace)
        c08 = ("C08-B0899", "C08-B0900", "C08-B0901", "C08-B1802", "C08-S-GLOBAL-EMPTY", "C08-S-MULTI-CLASS", "C08-S-OUT-OF-WEEK")
        identity = [key for row in B06B11ScenarioCompilerTests.MATRIX.values() for key in row]
        mpb = [f"{scenario}-{suffix}" for scenario, suffixes in ManagerPopulationBindingScenarioTests.MATRIX.items() for suffix in suffixes]
        b05 = ["B05-" + row[1] for row in B05ScenarioCompilerTests.MATRIX + B05ScenarioCompilerTests.GATED]
        positive = ["B02-" + row[1] for row in B02PositiveScenarioCompilerTests.CASES]
        faults = ["B02-" + row[1] for row in B02FaultScenarioCompilerTests.MATRIX]
        final = list(B02FinalScenarioCompilerTests.CASES)
        b07 = ["B07-" + row[1] for row in B07ComparisonScenarioTests.MATRIX]
        population = ["B07-" + row[1] for row in B07PopulationScenarioTests.MATRIX]
        self.assertEqual(tuple(map(len, (c08, identity, mpb, b05, positive, faults, final, b07, population))),
            (7, 16, 16, 17, 7, 8, 2, 3, 5))
        self.assertTrue(set(self.keys).isdisjoint(c08 + tuple(identity + mpb + b05 + positive + faults + final + b07 + population)))
        for name, keys, args in (("compile_c08_scenario_case", c08, ("2030-01-07",)),
                ("compile_b06_b11_scenario_case", identity, ()), ("compile_b01_b03_b04_scenario_case", mpb, ()),
                ("compile_b05_scenario_case", b05, ()), ("compile_b02_positive_case", positive, ()),
                ("compile_b02_fault_case", faults, ()), ("compile_b02_final_case", final, ()),
                ("compile_b07_case", b07, ()), ("compile_b07_population_case", population, ())):
            for key in keys:
                with self.subTest(case=key):
                    self.assertEqual(s.canonical(namespace[name](key, *args)), s.canonical(getattr(s, name)(key, *args)))


# C1b.2a-V2b.2b.4b.1: independently fixed core rejection expectations.
class B08CoreScenarioTests(unittest.TestCase):
    MATRIX = (
        (89, "RESOURCE-PK", "Resource", "PRIMARY_KEY", "pk_resources", ("id",), None, 426, 1),
        (90, "RESOURCE-COORDINATOR-FK", "Resource", "FOREIGN_KEY", "fk_resources_coordinator_contact_id_business_contacts", ("coordinator_contact_id",), "business_contacts.id", 425, 3),
        (91, "USER-PK", "AppUser", "PRIMARY_KEY", "pk_app_users", ("id",), None, 295, 1),
        (92, "USER-CONTACT-FK", "AppUser", "FOREIGN_KEY", "fk_app_users_business_contact_id_business_contacts", ("business_contact_id",), "business_contacts.id", 293, 3),
        (93, "USER-ERP-FK", "AppUser", "FOREIGN_KEY", "fk_app_users_erp_user_id_erp_user_directory", ("erp_user_id",), "erp_user_directory.user_id", 294, 0),
        (94, "USER-OIDC-MISSING-ISSUER", "AppUser", "CHECK", "ck_app_users_oidc_identity_complete", ("issuer", "subject"), None, 292, 2),
        (95, "USER-OIDC-MISSING-SUBJECT", "AppUser", "CHECK", "ck_app_users_oidc_identity_complete", ("issuer", "subject"), None, 292, 2),
        (96, "USER-OIDC-EMPTY-ISSUER", "AppUser", "CHECK", "ck_app_users_oidc_identity_complete", ("issuer", "subject"), None, 292, 2),
        (97, "USER-OIDC-EMPTY-SUBJECT", "AppUser", "CHECK", "ck_app_users_oidc_identity_complete", ("issuer", "subject"), None, 292, 2),
    )
    PREDICATE = "(issuer IS NULL AND subject IS NULL) OR (issuer IS NOT NULL AND subject IS NOT NULL AND issuer <> '' AND subject <> '')"
    digest = staticmethod(B08UniqueScenarioTests.digest)
    blob = staticmethod(B08UniqueScenarioTests.blob)

    @staticmethod
    def uid(ns, slot):
        return "8694b000-0000-4000-8000-" + str(ns).zfill(3) + str(slot).zfill(9)

    @classmethod
    def setUpClass(cls):
        cls.keys = ["B08-" + row[1] for row in cls.MATRIX]
        cls.records = [s.compile_b08_core_case(key) for key in cls.keys]

    def test_v2b2b4b1_inventory(self):
        self.assertEqual([r["case_id"] for r in self.records], self.keys)
        for record, (ns, suffix, model, category, name, columns, target, line, count) in zip(self.records, self.MATRIX):
            c = record["constraint"]
            self.assertEqual((record["namespace"], c["model"], c["category"], c["name"], tuple(c["columns"]), c["target"], c["source"]["migration"]["line"]),
                             (ns, model, category, name, columns, target, line))
            self.assertEqual(c["predicate"], self.PREDICATE if ns >= 94 else None)
            self.assertEqual(c["table"], "resources" if ns in (89, 90) else "app_users")
            orm = "models.py" if ns in (89, 90) else "identity_models.py"
            self.assertEqual(c["source"]["orm"], dict(file="app/infrastructure/sql/"+orm,
                blob=B08UniqueScenarioTests.SOURCES[orm], line={89:268,90:273,91:66,92:77,93:72}.get(ns,26)))
            self.assertEqual(c["source"]["migration"], dict(file=B08UniqueScenarioTests.MIGRATION,
                blob=B08UniqueScenarioTests.MIGRATION_BLOB, line=line))
            self.assertEqual(c["source"]["naming"], dict(file="app/infrastructure/sql/base.py",
                blob="ca47b1c1702451b7518129860f41aaabd086f772", line=10))
            if target:
                source = "erp_user_models.py" if ns == 93 else "business_contact_models.py"
                self.assertEqual(c["source"]["target"], dict(file="app/infrastructure/sql/"+source,
                    blob=B08UniqueScenarioTests.SOURCES[source], line=13 if ns == 93 else 46))
            else:
                self.assertNotIn("target", c["source"])
            self.assertEqual(record["evidence_class"], "PROFILE_GATED" if ns == 93 else "SCHEMA_COMPATIBLE_SYNTHETIC")
            self.assertEqual((record["fixture"], record["tier"], record["disposition"], record["physical_status"]), (None, None, "BLOCKED", "NOT_RUN"))
            self.assertEqual(len(record["managed_slice"]["rows"]) if record["managed_slice"] else 0, count)
            self.assertTrue(B08UniqueScenarioTests.BASE_BLOCKERS <= set(record["blocked_by"]))
        self.assertEqual(len(s.validate_b08_core_cases(list(reversed(self.records)))), 9)

    def test_v2b2b4b1_metadata_and_migration(self):
        import ast
        from app.infrastructure.sql import Base
        from sqlalchemy import CheckConstraint
        root = Path(s.__file__).resolve().parents[1]
        sources = dict(B08UniqueScenarioTests.SOURCES)
        sources["base.py"] = "ca47b1c1702451b7518129860f41aaabd086f772"
        for file in ("models.py", "identity_models.py", "business_contact_models.py", "erp_user_models.py", "base.py"):
            self.assertEqual(self.blob((root / "app/infrastructure/sql" / file).read_bytes()), sources[file])
        migration = (root / B08UniqueScenarioTests.MIGRATION).read_bytes()
        self.assertEqual(self.blob(migration), B08UniqueScenarioTests.MIGRATION_BLOB)
        lines = migration.decode().splitlines()
        for ns, _, model, category, name, columns, target, line, _ in self.MATRIX:
            table = Base.metadata.tables["resources" if model == "Resource" else "app_users"]
            matches = [c for c in table.constraints if c.name == name]
            self.assertEqual(len(matches), 1)
            c = matches[0]
            call = ast.parse(lines[line-1].strip().rstrip(",")).body[0].value
            self.assertEqual(ast.literal_eval(next(k.value for k in call.keywords if k.arg == "name").args[0]), name)
            if category == "CHECK":
                self.assertIsInstance(c, CheckConstraint)
                self.assertEqual(str(c.sqltext), self.PREDICATE)
                self.assertEqual(ast.literal_eval(call.args[0]), self.PREDICATE)
            elif category == "PRIMARY_KEY":
                self.assertIs(c, table.primary_key)
                self.assertEqual(tuple(col.name for col in c.columns), columns)
                self.assertEqual(tuple(ast.literal_eval(arg) for arg in call.args), columns)
            else:
                self.assertEqual(tuple(col.name for col in c.columns), columns)
                self.assertEqual(tuple(e.target_fullname for e in c.elements), (target,))
                self.assertEqual(ast.literal_eval(call.args[0]), list(columns))
                self.assertEqual(ast.literal_eval(call.args[1]), [target])
        self.assertEqual(s.relationship_targets("Resource")["resource_class"], ("ResourceClassConfig", "code", "LOGICAL"))
        self.assertNotIn("resource_class", {fk.parent.name for fk in Base.metadata.tables["resources"].foreign_keys})
        self.assertEqual({fk.parent.name: fk.target_fullname for fk in Base.metadata.tables["resources"].foreign_keys}, {"coordinator_contact_id": "business_contacts.id"})

    def test_v2b2b4b1_namespace(self):
        from uuid import UUID
        ids = [s._b08_core_uuid(ns, slot) for ns in range(89, 121) for slot in range(1, 100)]
        self.assertEqual(ids, [self.uid(ns, slot) for ns in range(89, 121) for slot in range(1, 100)])
        self.assertEqual(len(set(ids)), 3168)
        self.assertTrue(all(len(v) == 36 and str(UUID(v)) == v for v in ids))
        self.assertTrue(set(ids).isdisjoint(s._b_identity_uuid(ns, slot) for ns in range(1, 89) for slot in range(1, 100)))
        self.assertEqual(s._b08_core_uuid(120, 999999999), self.uid(120, 999999999))
        for ns, slot in ((88, 1), (121, 1), (89, 0), (89, 1000000000), (True, 1), (89, True), ("89", 1), (89, 1.0)):
            with self.assertRaisesRegex(s.SafetyError, "B08_CORE_NAMESPACE"):
                s._b08_core_uuid(ns, slot)

    def fixed_values(self, ns, model, slot):
        common = dict(id=self.uid(ns, slot), active=True, email=None, created_at="2030-01-01T00:00:00Z", updated_at="2030-01-01T00:00:00Z")
        prefix = "Q869-B" + str(ns).zfill(3)
        if model == "Resource":
            return dict(common, name=prefix+"-R"+str(slot), external_id=None, residence_city=None, coordinator_contact_id=None,
                resource_class=None, competencies=None, note=None, erp_status=None, erp_active=True, erp_department_description=None,
                erp_department_code=None, erp_employee_class=None, erp_supervisor_external_id=None, erp_phone=None, erp_branch_code=None, erp_contact_id=None, sort_order=0)
        if model == "AppUser":
            return dict(common, display_name=prefix+"-U"+str(slot), issuer=None, subject=None, employee_external_id=None, erp_user_id=None, business_contact_id=None, roles_json="[]")
        return dict(common, display_name=prefix+"-C"+str(slot), phone=None, source="LOCAL", external_system=None, external_entity=None, external_id=None, version=1)

    def test_v2b2b4b1_images_and_dependencies(self):
        for record, (ns, _, model, _, _, _, _, _, count) in zip(self.records, self.MATRIX):
            if not count:
                self.assertIsNone(record["managed_slice"])
                continue
            start = record["managed_slice"]
            expected = [(model, 1)] if ns in (89, 91) else [(model, 1), (model, 2)]
            if ns in (90, 92):
                expected.append(("BusinessContact", 11))
            images = {r["values"]["id"]: r for r in start["rows"]}
            self.assertEqual(set(images), {self.uid(ns, slot) for _, slot in expected})
            for kind, slot in expected:
                raw = self.fixed_values(ns, kind, slot)
                references, alternate = [], []
                if slot == 1 and ns in (90, 92):
                    col = "coordinator_contact_id" if ns == 90 else "business_contact_id"
                    raw[col] = self.uid(ns, 11)
                    references = [dict(column=col, target_column="id", kind="PHYSICAL", identity=dict(model="BusinessContact", key=dict(id=raw[col])))]
                    if ns == 92:
                        alternate = [{col: raw[col]}]
                if slot == 1 and ns >= 94:
                    raw.update(issuer="Q869-B"+str(ns).zfill(3)+"-issuer", subject="Q869-B"+str(ns).zfill(3)+"-subject")
                    alternate = [dict(issuer=raw["issuer"], subject=raw["subject"])]
                row = images[raw["id"]]
                self.assertEqual(row, dict(identity=dict(model=kind, key=dict(id=raw["id"])), values=raw,
                    alternate_keys=alternate, collision_keys=[], references=references,
                    expected_row_digest=self.digest(dict(schema_version=3, model=kind, values=raw))))
            self.assertEqual(start["setup_order"], [r["identity"] for r in start["rows"]])
            self.assertEqual(start["cleanup_order"], list(reversed(start["setup_order"])))
            self.assertEqual(start["resource_multiplicity"], [])
            if ns in (90, 92):
                self.assertLess(start["setup_order"].index(images[self.uid(ns,11)]["identity"]),
                                start["setup_order"].index(images[self.uid(ns,1)]["identity"]))
            self.assertEqual(start["state_digest"], self.digest({k:v for k,v in start.items() if k != "state_digest"}))
            s.reconcile_managed_graph(start["rows"])

    def test_v2b2b4b1_rejected_attempts_and_controls(self):
        for record, (ns, _, model, category, name, _, target, _, _) in zip(self.records, self.MATRIX):
            o = record["observations"]
            m, controls, e = o["inputs"]["hypothetical_mutation"], o["inputs"]["controls"], o["expectation"]
            pk = ns in (89, 91)
            expected = self.fixed_values(ns, model, 1 if pk else 9)
            prefix = "Q869-B"+str(ns).zfill(3)
            if pk:
                expected["name" if ns == 89 else "display_name"] = prefix+"-attempt"
            elif ns in (90, 92, 93):
                col = {90:"coordinator_contact_id",92:"business_contact_id",93:"erp_user_id"}[ns]
                expected[col] = prefix+"-missing" if ns == 93 else self.uid(ns, 19)
                self.assertEqual(m["missing_target"], dict(column=col, target=target, value=expected[col],
                    absence_required=True, independent_before_attempt=True, independent_after_rollback=True, no_namespace_inference=True))
                self.assertEqual(controls["permitted_null"], {col:None})
                self.assertEqual(controls["required_references"], [dict(column=col, target=target, value=prefix+"-existing" if ns==93 else self.uid(ns,11), target_valid_required=True)])
            else:
                pair = {94:(None,prefix+"-subject"),95:(prefix+"-issuer",None),96:("",prefix+"-subject"),97:(prefix+"-issuer","")}[ns]
                expected.update(issuer=pair[0], subject=pair[1])
                self.assertEqual(controls["oidc"]["invalid"], dict(issuer=pair[0], subject=pair[1]))
                self.assertEqual(controls["oidc"]["complete"], dict(issuer=prefix+"-issuer", subject=prefix+"-subject"))
                self.assertEqual(controls["oidc"]["both_null"], dict(issuer=None, subject=None))
            self.assertEqual(m["values"], expected)
            self.assertEqual(m["intended_constraint"], name)
            self.assertEqual(m["attempts_per_transaction"], 1)
            self.assertEqual((m["owned"],m["executable"],m["grant"],m["actual_execution"]), (False,False,None,False))
            self.assertEqual(e["independent_absence_required"], not pk)
            self.assertEqual(e["absent_attempted_primary_key"], None if pk else {"id":expected["id"]})
            self.assertEqual(e["independent_anchor_unchanged_required"], pk)
            self.assertEqual(e["conflicting_primary_key"], {"id":expected["id"]} if pk else None)
            self.assertEqual(e["pre_attempt_verification"], dict(deployed_comparison_and_constraint_binding_required=True,
                competing_constraints_valid_required=True, fixture_anchor_ownership_required=pk,
                attempted_primary_key_absence_required=not pk, missing_target_absence_required=category=="FOREIGN_KEY",
                no_namespace_inference=True))
            self.assertEqual(e["independent_verification"], dict(after_transaction_rollback=True, separate_observation=True,
                target_table="resources" if ns in (89,90) else "app_users", attempted_primary_key_absent=not pk,
                conflicting_anchor_present_and_unchanged=pk, no_additional_attempted_effects=True,
                complete_conflict_and_incoming_reference_scope_required=True,
                nonfixture_primary_keys_and_row_digests_unchanged=True, no_nonfixture_mutation_or_claim=True,
                verify_before_owned_cleanup=True, cleanup_and_recovery_disposition_must_be_verified=True))
            start = record["managed_slice"]
            self.assertEqual(e["preserved_starting_row_digests"], None if start is None else [row["expected_row_digest"] for row in start["rows"]])
            self.assertEqual(e["wrong_constraint_or_unexpected_success"], "STOP_AND_ROLLBACK")
            self.assertEqual(e["uncertain_disposition"], "STOP_RETAIN_RECOVERY_OBLIGATIONS")
            self.assertEqual(e["resource_multiplicity"], [])
            for field in ("engine_result","error_number","error_message","transaction_result"):
                self.assertIsNone(e[field])
            for field in ("actual_rollback_verified","actual_preservation_verified","deployed_constraint_binding_verified","physical_ownership","fallback","destructive_recovery"):
                self.assertIs(e[field], False)
            if ns >= 94:
                self.assertEqual(controls["oidc"]["equivalent_false_controls"], [dict(issuer="",subject=""),dict(issuer=None,subject=""),dict(issuer="",subject=None)])
                self.assertTrue(controls["oidc"]["managed_profile_stricter"])
                self.assertFalse(controls["oidc"]["physical_comparison_verified"])
                for row in start["rows"]:
                    if row["values"]["issuer"] is not None:
                        self.assertNotEqual((row["values"]["issuer"],row["values"]["subject"]), (expected["issuer"],expected["subject"]))
            history = o["evidence_references"]
            expected_methods = ["test_r1a_07_actual_orm_metadata_inventory"]
            if ns in (90,92):
                expected_methods.append("test_r1a_02_f01_nullable_and_owned_graph_edges")
            if ns == 90:
                expected_methods.append("test_r1a_10_composite_and_logical_parent_views")
            if ns >= 91:
                expected_methods.append("test_r1a_03_f02_filtered_app_user_views")
            self.assertEqual([ref["test_method"] for ref in history], expected_methods)
            for i, ref in enumerate(history):
                self.assertEqual(ref["source_blob"], "7b807250cdcf8aec775e9f678da870b9536c05ae")
                self.assertEqual(ref["test_class"], "QualificationSafetyTests")
                self.assertEqual(ref["correspondence"], "ANALOGOUS_BEHAVIOR_ONLY")
                self.assertFalse(ref["exact_case_executed"])
                self.assertEqual(ref["execution"], dict(source_head="73d9aacca475579581c1ae93fd0308d55c02c060",workflow_number=3308,run_id=46798223790,job_id=143177645298,attempt=1,outcome="PASS",environment="ORM_METADATA" if i==0 else "OFFLINE"))
            self.assertTrue(e["rollback_required"] and e["independent_nonfixture_preservation_required"])
            self.assertFalse(e["commit_allowed"] or e["automatic_retry"] or e["operational_authority"])
            self.assertEqual(o["input_digest"], self.digest(o["inputs"]))
            self.assertEqual(o["expectation_digest"], self.digest(e))

    def test_v2b2b4b1_erp_gate_and_negative_alternatives(self):
        gated = self.records[4]
        self.assertIsNone(gated["managed_slice"])
        self.assertTrue({"APPUSER_ERP_USER_ID_RESTRICTED","ERP_TARGET_PROFILE_UNSUPPORTED"} <= set(gated["blocked_by"]))
        controls = gated["observations"]["inputs"]["controls"]["gated_controls"]
        self.assertFalse(controls["managed"])
        self.assertIsNone(controls["null_user"]["erp_user_id"])
        self.assertEqual(controls["linked_user"]["erp_user_id"], "Q869-B093-existing")
        with self.assertRaisesRegex(s.SafetyError, "UNSUPPORTED_RELATION"):
            s.normalize_managed_values("AppUser", controls["linked_user"])
        for record in self.records:
            for field, changes in (("inputs", {"hypothetical_mutation":dict(record["observations"]["inputs"]["hypothetical_mutation"], owned=True)}),
                                   ("expectation", {"engine_result":"REJECTED","actual_rollback_verified":True}),
                                   ("expectation", {"rollback_required":False,"commit_allowed":True}),
                                   ("expectation", {"operational_authority":True,"physical_ownership":True}),
                                   ("expectation", {"automatic_retry":True,"fallback":True}),
                                   ("expectation", {"independent_nonfixture_preservation_required":False}),
                                   ("inputs", {"hypothetical_mutation":dict(record["observations"]["inputs"]["hypothetical_mutation"], executable=True,grant="T0")}),
                                   ("expectation", {"independent_absence_required":not record["observations"]["expectation"]["independent_absence_required"]})):
                wrong = copy.deepcopy(record)
                o = wrong["observations"]
                o[field].update(changes)
                o[{"inputs":"input_digest","expectation":"expectation_digest"}[field]] = self.digest(o[field])
                with self.assertRaisesRegex(s.SafetyError, "B08_CORE_CASE_MISMATCH"):
                    s.validate_b08_core_case(wrong)
            wrong = copy.deepcopy(record)
            wrong["tier"] = "T0"
            with self.assertRaisesRegex(s.SafetyError, "B08_CORE_CASE_MISMATCH"):
                s.validate_b08_core_case(wrong)
        for ns in (89,90,91,92,94,95,96,97):
            wrong = copy.deepcopy(self.records[ns-89])
            start = wrong["managed_slice"]
            m = wrong["observations"]["inputs"]["hypothetical_mutation"]
            # Coherently reimage an invalid attempted row; even when structural
            # normalization accepts its shape, it must not enter an owned slice.
            bad = dict(identity=dict(model=m["model"],key=m["attempted_primary_key"]),
                values=m["values"], alternate_keys=s.derived_alternate_keys(m["model"],m["values"]),
                collision_keys=[], references=[], expected_row_digest=s.managed_row_digest(m["model"],m["values"]))
            start["rows"].append(bad)
            start["setup_order"].append(bad["identity"])
            start["cleanup_order"].insert(0,bad["identity"])
            start["state_digest"] = self.digest({k:v for k,v in start.items() if k!="state_digest"})
            with self.assertRaisesRegex(s.SafetyError, "B08_CORE_CASE_MISMATCH"):
                s.validate_b08_core_case(wrong)
        for ns in (90,92,93,94,95,96,97):
            wrong = copy.deepcopy(self.records[ns-89])
            o = wrong["observations"]
            m = o["inputs"]["hypothetical_mutation"]
            if ns in (90,92,93):
                column = m["missing_target"]["column"]
                m["values"][column] = None
                m["missing_target"]["value"] = None
            else:
                m["values"].update(issuer=None,subject=None)
                o["inputs"]["controls"]["oidc"]["invalid"] = dict(issuer=None,subject=None)
            o["input_digest"] = self.digest(o["inputs"])
            with self.assertRaisesRegex(s.SafetyError, "B08_CORE_CASE_MISMATCH"):
                s.validate_b08_core_case(wrong)
        for wrong in (self.records[:-1], self.records+[self.records[0]], self.records[:-1]+[self.records[0]]):
            with self.assertRaisesRegex(s.SafetyError, "B08_CORE_CASE_INVENTORY"):
                s.validate_b08_core_cases(wrong)

    def test_v2b2b4b1_preserve_91_predecessor_records(self):
        source = Path(s.__file__).read_bytes()
        parent, marker, _ = source.partition(b"\n\n# C1b.2a-V2b.2b.4b.1: core Resource/AppUser rejection specifications.")
        self.assertTrue(marker)
        self.assertEqual(self.blob(parent), "ce32b8b13eafbde815b158bb235d06e89568a596")
        test_parent, marker, tail = Path(__file__).read_bytes().partition(b"\n\n# C1b.2a-V2b.2b.4b.1: independently fixed core rejection expectations.")
        self.assertTrue(marker)
        self.assertEqual(self.blob(test_parent+b'\n\nif __name__ == "__main__":\n    unittest.main()\n'), "7b807250cdcf8aec775e9f678da870b9536c05ae")
        namespace = {"__name__":"q869_4b1_parent","__file__":s.__file__}
        exec(compile(parent,"q869_4b1_parent","exec"),namespace)
        groups = (
            ("compile_c08_scenario_case", ("C08-B0899","C08-B0900","C08-B0901","C08-B1802","C08-S-GLOBAL-EMPTY","C08-S-MULTI-CLASS","C08-S-OUT-OF-WEEK"), ("2030-01-07",)),
            ("compile_b06_b11_scenario_case", [key for row in B06B11ScenarioCompilerTests.MATRIX.values() for key in row], ()),
            ("compile_b01_b03_b04_scenario_case", [f"{scenario}-{suffix}" for scenario,suffixes in ManagerPopulationBindingScenarioTests.MATRIX.items() for suffix in suffixes], ()),
            ("compile_b05_scenario_case", ["B05-"+row[1] for row in B05ScenarioCompilerTests.MATRIX+B05ScenarioCompilerTests.GATED], ()),
            ("compile_b02_positive_case", ["B02-"+row[1] for row in B02PositiveScenarioCompilerTests.CASES], ()),
            ("compile_b02_fault_case", ["B02-"+row[1] for row in B02FaultScenarioCompilerTests.MATRIX], ()),
            ("compile_b02_final_case", list(B02FinalScenarioCompilerTests.CASES), ()),
            ("compile_b07_case", ["B07-"+row[1] for row in B07ComparisonScenarioTests.MATRIX], ()),
            ("compile_b07_population_case", ["B07-"+row[1] for row in B07PopulationScenarioTests.MATRIX], ()),
            ("compile_b08_unique_case", ["B08-"+row[1] for row in B08UniqueScenarioTests.MATRIX], ()))
        self.assertEqual(sum(len(keys) for _,keys,_ in groups),91)
        for name,keys,args in groups:
            for key in keys:
                previous = s.canonical(namespace[name](key,*args))
                self.assertEqual(previous,s.canonical(getattr(s,name)(key,*args)))
                self.assertNotIn(b"8694b000-0000-4000-8000-",previous)


# C1b.2a-V2b.2b.4b.2: independently fixed catalogue core expectations.
class B08CatalogueCoreScenarioTests(unittest.TestCase):
    COMPLETENESS = "external_id IS NULL OR (external_system IS NOT NULL AND external_entity IS NOT NULL)"
    MATRIX = (
        (98, "CONTACT-PK", "BusinessContact", "PRIMARY_KEY", "pk_business_contacts", ("id",), None, 46, 84, 1),
        (99, "CONTACT-EXTERNAL-MISSING-SYSTEM", "BusinessContact", "CHECK", "ck_business_contacts_business_contact_external_identity_complete", ("external_system", "external_entity", "external_id"), COMPLETENESS, 25, 82, 2),
        (100, "CONTACT-EXTERNAL-MISSING-ENTITY", "BusinessContact", "CHECK", "ck_business_contacts_business_contact_external_identity_complete", ("external_system", "external_entity", "external_id"), COMPLETENESS, 25, 82, 2),
        (101, "CONTACT-VERSION", "BusinessContact", "CHECK", "ck_business_contacts_business_contact_version_positive", ("version",), "version >= 1", 30, 83, 1),
        (102, "RESOURCE-CLASS-PK", "ResourceClassConfig", "PRIMARY_KEY", "pk_resource_class_configs", ("code",), None, 34, 219, 1),
        (103, "RESOURCE-CLASS-VERSION", "ResourceClassConfig", "CHECK", "ck_resource_class_configs_resource_class_config_version_positive", ("version",), "version >= 1", 28, 218, 1),
    )
    SOURCES = {"business_contact_models.py": "f9850b9dd6a9611d391c8a0fcf8ded72304fbe95",
               "resource_class_models.py": "17c94f458f3e8a3e8722de41f1ba500789e0b86b",
               "base.py": "ca47b1c1702451b7518129860f41aaabd086f772"}
    MIGRATION = "migrations/versions/0001_v2_production_baseline.py"
    MIGRATION_BLOB = "3c025e52863cb28c0a3f232f39f4ede4c12f0953"
    digest = staticmethod(B08UniqueScenarioTests.digest)
    blob = staticmethod(B08UniqueScenarioTests.blob)

    @classmethod
    def setUpClass(cls):
        cls.keys = ["B08-"+row[1] for row in cls.MATRIX]
        cls.records = [s.compile_b08_catalogue_core_case(key) for key in cls.keys]

    @staticmethod
    def fixed_values(ns, slot):
        prefix = "Q869-B"+str(ns).zfill(3)
        common = dict(active=True, version=1, created_at="2030-01-01T00:00:00Z",
                      updated_at="2030-01-01T00:00:00Z")
        if ns <= 101:
            return dict(common, id="8694b000-0000-4000-8000-"+str(ns).zfill(3)+str(slot).zfill(9),
                        display_name=prefix+"-C"+str(slot), email=None, phone=None, source="LOCAL",
                        external_system=None, external_entity=None, external_id=None)
        return dict(common, code=prefix+"-C"+str(slot), label=prefix+"-class"+str(slot),
                    average_hourly_cost_cad="25.0000")

    def test_v2b2b4b2_inventory_and_source_authority(self):
        specs = s.b08_catalogue_core_case_specification()
        self.assertEqual([r["case_id"] for r in specs], self.keys)
        self.assertEqual([r["case_id"] for r in self.records], self.keys)
        self.assertEqual([r["namespace"] for r in specs], list(range(98,104)))
        self.assertEqual(sum(row[-1] for row in self.MATRIX), 8)
        for record, (ns, _, model, category, name, columns, predicate, line, migration_line, count) in zip(self.records,self.MATRIX):
            contact = ns <= 101
            file = "business_contact_models.py" if contact else "resource_class_models.py"
            self.assertEqual(record["constraint"], dict(model=model,
                table="business_contacts" if contact else "resource_class_configs", category=category,
                name=name, columns=list(columns), target=None, predicate=predicate,
                source=dict(orm=dict(file="app/infrastructure/sql/"+file,blob=self.SOURCES[file],line=line),
                    naming=dict(file="app/infrastructure/sql/base.py",blob=self.SOURCES["base.py"],line=10),
                    migration=dict(file=self.MIGRATION,blob=self.MIGRATION_BLOB,line=migration_line))))
            self.assertEqual((record["namespace"],record["evidence_class"],record["fixture"],record["tier"],
                              record["disposition"],record["physical_status"],record["sequence"]),
                             (ns,"SCHEMA_COMPATIBLE_SYNTHETIC",None,None,"BLOCKED","NOT_RUN",["S","REJECT","ROLLBACK","V"]))
            self.assertEqual(set(record["blocked_by"]), B08UniqueScenarioTests.BASE_BLOCKERS)
            self.assertEqual(len(record["managed_slice"]["rows"]),count)
            refs = record["observations"]["evidence_references"]
            expected = [("QualificationSafetyTests","test_r1a_07_actual_orm_metadata_inventory","ORM_METADATA_PK_FK_UNIQUE_FILTERS")]
            if contact:
                expected.append(("B08UniqueScenarioTests","test_v2b2b4a_actual_orm_metadata_and_baseline_index_declarations",
                                 "ORM_METADATA_FILTERED_EXTERNAL_IDENTITY_INDEX"))
            self.assertEqual(refs,[dict(file="tests/test_869_sqlserver_qualification_safety.py",
                source_blob="1b631af04af0b193b29c0666208e7205f98b1aae", test_class=cls,
                test_method=method,scope=scope,correspondence="ANALOGOUS_BEHAVIOR_ONLY",exact_case_executed=False,
                execution=dict(source_head="fd4146bcb6e3c413ebccf5711245808f08bc0154",workflow_number=3309,
                    run_id=46906009721,job_id=143548345350,attempt=1,outcome="PASS",environment="ORM_METADATA"))
                for cls,method,scope in expected])
        self.assertEqual(len(s.validate_b08_catalogue_core_cases(list(reversed(self.records)))),6)
        self.assertEqual(len({r["constraint"]["name"] for r in self.records}),5)

    def test_v2b2b4b2_actual_metadata_and_migration_declarations(self):
        import ast
        from app.infrastructure.sql import Base
        from sqlalchemy import CheckConstraint
        root = Path(s.__file__).resolve().parents[1]
        for file, blob in self.SOURCES.items():
            self.assertEqual(self.blob((root/"app/infrastructure/sql"/file).read_bytes()),blob)
        migration = (root/self.MIGRATION).read_bytes()
        self.assertEqual(self.blob(migration),self.MIGRATION_BLOB)
        lines = migration.decode().splitlines()
        tree = ast.parse(migration)
        for ns, _, _, category, name, columns, predicate, _, line, _ in self.MATRIX:
            table_name = "business_contacts" if ns <= 101 else "resource_class_configs"
            table = Base.metadata.tables[table_name]
            matches = [c for c in table.constraints if c.name == name]
            self.assertEqual(len(matches),1)
            constraint = matches[0]
            call = ast.parse(lines[line-1].strip().rstrip(",")).body[0].value
            owner = [node for node in ast.walk(tree) if isinstance(node,ast.Call)
                and isinstance(node.func,ast.Attribute) and node.func.attr=="create_table"
                and node.lineno <= line <= node.end_lineno and ast.literal_eval(node.args[0])==table_name]
            self.assertEqual(len(owner),1)
            self.assertEqual(ast.literal_eval(next(kw.value for kw in call.keywords if kw.arg=="name").args[0]),name)
            if category=="PRIMARY_KEY":
                self.assertIs(constraint,table.primary_key)
                self.assertEqual(tuple(col.name for col in constraint.columns),columns)
                self.assertEqual(tuple(ast.literal_eval(arg) for arg in call.args),columns)
            else:
                self.assertIsInstance(constraint,CheckConstraint)
                self.assertEqual(str(constraint.sqltext),predicate)
                self.assertEqual(ast.literal_eval(call.args[0]),predicate)
            self.assertFalse(table.c.version.nullable)
            self.assertFalse(table.foreign_keys)
        contact = Base.metadata.tables["business_contacts"]
        self.assertTrue(all(contact.c[col].nullable for col in ("external_system","external_entity","external_id")))
        index, = [i for i in contact.indexes if i.name=="ux_business_contacts_ext_identity"]
        self.assertTrue(index.unique)
        self.assertEqual(tuple(c.name for c in index.columns),("external_system","external_entity","external_id"))
        self.assertEqual(str(index.dialect_options["mssql"]["where"]),"external_id IS NOT NULL")
        self.assertEqual(str(index.dialect_options["sqlite"]["where"]),"external_id IS NOT NULL")
        call = ast.parse(lines[89].strip()).body[0].value
        self.assertEqual(ast.literal_eval(call.args[0]),index.name)
        self.assertEqual(ast.literal_eval(call.args[1]),["external_system","external_entity","external_id"])
        kw = {k.arg:k.value for k in call.keywords}
        self.assertIs(ast.literal_eval(kw["unique"]),True)
        for dialect in ("mssql","sqlite"):
            self.assertEqual(ast.literal_eval(kw[dialect+"_where"].args[0]),"external_id IS NOT NULL")

    def test_v2b2b4b2_complete_images_and_exact_identity_shapes(self):
        from uuid import UUID
        for record,(ns,_,model,_,_,_,_,_,_,count) in zip(self.records,self.MATRIX):
            start = record["managed_slice"]
            key = "id" if ns<=101 else "code"
            rows = {r["values"][key]:r for r in start["rows"]}
            expected = {}
            for slot in range(1,count+1):
                raw = self.fixed_values(ns,slot)
                alternate = []
                if ns in (99,100) and slot==1:
                    external = dict(external_system="RESOURCEPLANNER",external_entity="EMPLOYEE",
                                    external_id="Q869-B"+str(ns).zfill(3)+"-valid")
                    raw.update(external)
                    alternate = [external]
                identity = dict(model=model,key={key:raw[key]})
                expected[raw[key]] = dict(identity=identity,values=raw,alternate_keys=alternate,
                    collision_keys=[],references=[],expected_row_digest=self.digest(dict(schema_version=3,model=model,values=raw)))
                if key=="id":
                    self.assertEqual(str(UUID(raw[key])),raw[key])
                    self.assertEqual(len(raw[key]),36)
                else:
                    self.assertNotIn("id",raw)
                    self.assertEqual(raw["code"],"Q869-B"+str(ns)+"-C"+str(slot))
            self.assertEqual(rows,expected)
            self.assertEqual(start["resource_multiplicity"],[])
            self.assertEqual(start["setup_order"],[r["identity"] for r in start["rows"]])
            self.assertEqual(start["cleanup_order"],list(reversed(start["setup_order"])))
            self.assertEqual(start["state_digest"],self.digest({k:v for k,v in start.items() if k!="state_digest"}))
            s.reconcile_managed_graph(start["rows"])
            for r in start["rows"]:
                s.validate_model_profile(model,r["values"],lambda *_:self.fail("Unexpected reference"),scenarios=("B08",))
        self.assertEqual(self.records[1]["managed_slice"]["rows"][0]["values"]["id"][24:27],"099")
        self.assertEqual(self.records[2]["managed_slice"]["rows"][0]["values"]["id"][24:27],"100")

    def test_v2b2b4b2_external_identity_predicate_and_profile_boundaries(self):
        for ns in (99,100):
            record = self.records[ns-98]
            controls = record["observations"]["inputs"]["controls"]
            prefix = "Q869-B"+str(ns).zfill(3)
            ext = controls["external_identity"]
            self.assertEqual(ext["complete"],dict(external_system="RESOURCEPLANNER",external_entity="EMPLOYEE",external_id=prefix+"-valid"))
            self.assertEqual(ext["all_null"],dict(external_system=None,external_entity=None,external_id=None))
            self.assertEqual(ext["invalid"],dict(external_system=None if ns==99 else "RESOURCEPLANNER",
                external_entity="EMPLOYEE" if ns==99 else None,external_id=prefix+"-attempt"))
            self.assertTrue(ext["managed_profile_stricter"])
            self.assertFalse(ext["physical_comparison_verified"])
            expected = (
                ("","EMPLOYEE",prefix+"-empty-system",True),
                ("RESOURCEPLANNER","",prefix+"-empty-entity",True),
                ("Q869-OTHER","EMPLOYEE",prefix+"-other-system",True),
                ("RESOURCEPLANNER","Q869-OTHER",prefix+"-other-entity",True),
                ("RESOURCEPLANNER",None,None,True),
                (None,"EMPLOYEE",None,True),
                ("RESOURCEPLANNER","EMPLOYEE",None,True),
                (None,None,prefix+"-both-missing",False),
            )
            self.assertEqual(ext["boundary_controls"],[dict(values=dict(external_system=system,
                external_entity=entity,external_id=external),predicate_expected=truth,
                managed_profile_admissible=False,owned=False,executable=False,actual_execution=False)
                for system,entity,external,truth in expected])
            for boundary in ext["boundary_controls"]:
                raw = dict(self.fixed_values(ns,9),**boundary["values"])
                s.normalize_managed_values("BusinessContact",raw)
                with self.assertRaises(s.SafetyError):
                    s.validate_model_profile("BusinessContact",raw,lambda *_:self.fail("Unexpected reference"),scenarios=("B08",))
            index = controls["competing_index"]
            self.assertEqual((index["name"],index["columns"],index["predicate"]),("ux_business_contacts_ext_identity",
                ["external_system","external_entity","external_id"],"external_id IS NOT NULL"))
            self.assertFalse(index["deployed_comparison_verified"])
            self.assertTrue(index["independent_nonconflict_required"])
            self.assertEqual(index["source"],dict(orm=dict(file="app/infrastructure/sql/business_contact_models.py",
                blob=self.SOURCES["business_contact_models.py"],line=34),
                migration=dict(file=self.MIGRATION,blob=self.MIGRATION_BLOB,line=90)))
            invalid = record["observations"]["inputs"]["hypothetical_mutation"]["values"]
            self.assertEqual({k:invalid[k] for k in ext["invalid"]},ext["invalid"])
            self.assertNotEqual(invalid["external_id"],ext["complete"]["external_id"])
            self.assertEqual(index["hypothetical_key"],ext["invalid"])
            # The owned-row helper must still reject this partial alternate key.
            with self.assertRaisesRegex(s.SafetyError,"MISSING_ALTERNATE_KEY"):
                s.derived_alternate_keys("BusinessContact",invalid)

    def test_v2b2b4b2_version_boundaries_and_nullability(self):
        for ns,model in ((101,"BusinessContact"),(103,"ResourceClassConfig")):
            record = self.records[ns-98]
            controls = record["observations"]["inputs"]["controls"]
            self.assertEqual(controls["version"],dict(valid=1,invalid=0,equivalent_false=[-1],
                null=dict(value=None,predicate_expected="UNKNOWN",column_nullable=False,
                          obligation="DISTINCT_NOT_NULL",standalone_case=False),actual_execution=False))
            self.assertEqual(record["managed_slice"]["rows"][0]["values"]["version"],1)
            raw = record["observations"]["inputs"]["hypothetical_mutation"]["values"]
            self.assertEqual(raw["version"],0)
            with self.assertRaisesRegex(s.SafetyError,"INVALID_VERSION"):
                s.validate_model_profile(model,raw,lambda *_:self.fail("Unexpected reference"),scenarios=("B08",))
            with self.assertRaisesRegex(s.SafetyError,"REQUIRED_VALUE"):
                s.normalize_managed_values(model,dict(raw,version=None))

    def test_v2b2b4b2_isolated_attempts_and_recovery_obligations(self):
        for record,(ns,_,model,category,name,_,_,_,_,_) in zip(self.records,self.MATRIX):
            o = record["observations"]
            m,e = o["inputs"]["hypothetical_mutation"],o["expectation"]
            pk = ns in (98,102)
            raw = self.fixed_values(ns,1 if pk else 9)
            prefix = "Q869-B"+str(ns).zfill(3)
            if pk:
                raw["display_name" if ns==98 else "label"] = prefix+"-attempt"
            elif ns in (99,100):
                raw.update(external_system=None if ns==99 else "RESOURCEPLANNER",
                    external_entity="EMPLOYEE" if ns==99 else None,external_id=prefix+"-attempt")
            else:
                raw["version"]=0
            key = "id" if ns<=101 else "code"
            primary = {key:raw[key]}
            table = "business_contacts" if ns<=101 else "resource_class_configs"
            self.assertEqual(m,dict(kind="HYPOTHETICAL_INSERT_DESCRIPTION_ONLY",model=model,values=raw,
                complete_values=True,intended_constraint=name,attempted_primary_key=primary,
                conflicting_primary_key=primary if pk else None,missing_target=None,
                attempts_per_transaction=1,owned=False,executable=False,grant=None,actual_execution=False))
            self.assertEqual(e["expected_constraint_category"],category)
            self.assertEqual(e["intended_constraint"],name)
            self.assertEqual(e["pre_attempt_verification"],dict(deployed_comparison_and_constraint_binding_required=True,
                competing_constraints_valid_required=True,fixture_anchor_ownership_required=pk,
                attempted_primary_key_absence_required=not pk,missing_target_absence_required=False,no_namespace_inference=True))
            self.assertEqual(e["independent_verification"],dict(after_transaction_rollback=True,separate_observation=True,
                target_table=table,attempted_primary_key_absent=not pk,conflicting_anchor_present_and_unchanged=pk,
                no_additional_attempted_effects=True,complete_conflict_and_incoming_reference_scope_required=True,
                nonfixture_primary_keys_and_row_digests_unchanged=True,no_nonfixture_mutation_or_claim=True,
                verify_before_owned_cleanup=True,cleanup_and_recovery_disposition_must_be_verified=True))
            self.assertEqual(e["absent_attempted_primary_key"],None if pk else primary)
            self.assertEqual(e["conflicting_primary_key"],primary if pk else None)
            self.assertEqual(e["independent_absence_required"],not pk)
            self.assertEqual(e["independent_anchor_unchanged_required"],pk)
            rows = record["managed_slice"]["rows"]
            self.assertEqual(primary in [r["identity"]["key"] for r in rows],pk)
            self.assertEqual(e["preserved_starting_row_digests"],[r["expected_row_digest"] for r in rows])
            self.assertEqual(o["inputs"]["controls"]["valid_primary_keys"],[r["identity"] for r in rows])
            if ns in (98,101):
                self.assertIsNone(o["inputs"]["controls"]["competing_index"]["hypothetical_key"])
            for field in ("rollback_required","isolation_required","mssql_rejection_required",
                          "actual_engine_constraint_identity_required","independent_starting_rows_unchanged_required",
                          "independent_nonfixture_preservation_required"):
                self.assertIs(e[field],True)
            for field in ("commit_allowed","automatic_retry","fallback","destructive_recovery","constraint_disabling_allowed",
                          "operational_authority","physical_ownership","actual_rollback_verified",
                          "actual_preservation_verified","deployed_constraint_binding_verified"):
                self.assertIs(e[field],False)
            for field in ("engine_result","error_number","error_message","transaction_result"):
                self.assertIsNone(e[field])
            self.assertEqual(e["resource_multiplicity"],[])
            self.assertEqual(e["wrong_constraint_or_unexpected_success"],"STOP_AND_ROLLBACK")
            self.assertEqual(e["uncertain_disposition"],"STOP_RETAIN_RECOVERY_OBLIGATIONS")
            self.assertEqual(o["input_digest"],self.digest(o["inputs"]))
            self.assertEqual(o["expectation_digest"],self.digest(e))

    def test_v2b2b4b2_rehashed_alternatives_and_no_admission(self):
        for record in self.records:
            for patch in (dict(fixture={"admitted":True}),dict(tier="T0"),dict(physical_status="PASS"),
                          dict(evidence_class="PROFILE_GATED"),dict(disposition="ACCEPTED")):
                with self.assertRaisesRegex(s.SafetyError,"B08_CATALOGUE_CORE_CASE_MISMATCH"):
                    s.validate_b08_catalogue_core_case(dict(record,**patch))
            for patch in (dict(engine_result="REJECTED",actual_rollback_verified=True),
                          dict(commit_allowed=True,rollback_required=False),dict(physical_ownership=True),
                          dict(independent_nonfixture_preservation_required=False),dict(automatic_retry=True),
                          dict(constraint_disabling_allowed=True),dict(operational_authority=True),
                          dict(independent_absence_required=not record["observations"]["expectation"]["independent_absence_required"])):
                wrong = copy.deepcopy(record)
                o = wrong["observations"]
                o["expectation"].update(patch)
                o["expectation_digest"]=self.digest(o["expectation"])
                with self.assertRaisesRegex(s.SafetyError,"B08_CATALOGUE_CORE_CASE_MISMATCH"):
                    s.validate_b08_catalogue_core_case(wrong)
            wrong = copy.deepcopy(record)
            o = wrong["observations"]
            m = o["inputs"]["hypothetical_mutation"]
            m.update(owned=True,executable=True,grant="T0")
            o["input_digest"]=self.digest(o["inputs"])
            with self.assertRaisesRegex(s.SafetyError,"B08_CATALOGUE_CORE_CASE_MISMATCH"):
                s.validate_b08_catalogue_core_case(wrong)
            wrong = copy.deepcopy(record)
            o = wrong["observations"]
            m = o["inputs"]["hypothetical_mutation"]
            start = wrong["managed_slice"]
            if record["namespace"] in (99,100):
                alternate_keys=[{col:m["values"][col] for col in ("external_system","external_entity","external_id")}]
            else:
                alternate_keys=s.derived_alternate_keys(m["model"],m["values"])
            bad = dict(identity=dict(model=m["model"],key=m["attempted_primary_key"]),values=m["values"],
                alternate_keys=alternate_keys,collision_keys=[],references=[],
                expected_row_digest=s.managed_row_digest(m["model"],m["values"]))
            start["rows"].append(bad)
            start["setup_order"].append(bad["identity"])
            start["cleanup_order"].insert(0,bad["identity"])
            start["state_digest"]=self.digest({k:v for k,v in start.items() if k!="state_digest"})
            with self.assertRaisesRegex(s.SafetyError,"B08_CATALOGUE_CORE_CASE_MISMATCH"):
                s.validate_b08_catalogue_core_case(wrong)
        for ns in (99,100,101,103):
            wrong = copy.deepcopy(self.records[ns-98])
            o = wrong["observations"]
            m = o["inputs"]["hypothetical_mutation"]
            if ns in (99,100):
                m["values"].update(external_system=None,external_entity=None,external_id=None)
                o["inputs"]["controls"]["external_identity"]["invalid"]=dict(external_system=None,external_entity=None,external_id=None)
            else:
                m["values"]["version"]=1
                o["inputs"]["controls"]["version"]["invalid"]=1
            o["input_digest"]=self.digest(o["inputs"])
            with self.assertRaisesRegex(s.SafetyError,"B08_CATALOGUE_CORE_CASE_MISMATCH"):
                s.validate_b08_catalogue_core_case(wrong)
        for wrong in (self.records[:-1],self.records+[self.records[0]],self.records[:-1]+[self.records[0]]):
            with self.assertRaisesRegex(s.SafetyError,"B08_CATALOGUE_CORE_CASE_INVENTORY"):
                s.validate_b08_catalogue_core_cases(wrong)

    def test_v2b2b4b2_preserve_100_records_and_actual_namespace_disjointness(self):
        source = Path(s.__file__).read_bytes()
        parent, marker, _ = source.partition(b"\n\n# C1b.2a-V2b.2b.4b.2: BusinessContact and ResourceClassConfig constraints.")
        self.assertTrue(marker)
        self.assertEqual(self.blob(parent),"a2c8f794aafbc417d63f9dbe6f3f82b8d6617a94")
        test_parent, marker, _ = Path(__file__).read_bytes().partition(b"\n\n# C1b.2a-V2b.2b.4b.2: independently fixed catalogue core expectations.")
        self.assertTrue(marker)
        self.assertEqual(self.blob(test_parent+b'\n\nif __name__ == "__main__":\n    unittest.main()\n'),"1b631af04af0b193b29c0666208e7205f98b1aae")
        namespace = {"__name__":"q869_4b2_parent","__file__":s.__file__}
        exec(compile(parent,"q869_4b2_parent","exec"),namespace)
        groups = (
            ("compile_c08_scenario_case", ("C08-B0899","C08-B0900","C08-B0901","C08-B1802","C08-S-GLOBAL-EMPTY","C08-S-MULTI-CLASS","C08-S-OUT-OF-WEEK"), ("2030-01-07",)),
            ("compile_b06_b11_scenario_case", [key for row in B06B11ScenarioCompilerTests.MATRIX.values() for key in row], ()),
            ("compile_b01_b03_b04_scenario_case", [f"{scenario}-{suffix}" for scenario,suffixes in ManagerPopulationBindingScenarioTests.MATRIX.items() for suffix in suffixes], ()),
            ("compile_b05_scenario_case", ["B05-"+row[1] for row in B05ScenarioCompilerTests.MATRIX+B05ScenarioCompilerTests.GATED], ()),
            ("compile_b02_positive_case", ["B02-"+row[1] for row in B02PositiveScenarioCompilerTests.CASES], ()),
            ("compile_b02_fault_case", ["B02-"+row[1] for row in B02FaultScenarioCompilerTests.MATRIX], ()),
            ("compile_b02_final_case", list(B02FinalScenarioCompilerTests.CASES), ()),
            ("compile_b07_case", ["B07-"+row[1] for row in B07ComparisonScenarioTests.MATRIX], ()),
            ("compile_b07_population_case", ["B07-"+row[1] for row in B07PopulationScenarioTests.MATRIX], ()),
            ("compile_b08_unique_case", ["B08-"+row[1] for row in B08UniqueScenarioTests.MATRIX], ()),
            ("compile_b08_core_case", ["B08-"+row[1] for row in B08CoreScenarioTests.MATRIX], ()))
        self.assertEqual(sum(len(keys) for _,keys,_ in groups),100)
        new_keys=set()
        for record in self.records:
            for row in record["managed_slice"]["rows"]:
                new_keys.update(row["identity"]["key"].values())
            new_keys.update(record["observations"]["inputs"]["hypothetical_mutation"]["attempted_primary_key"].values())
        self.assertEqual(len(new_keys),12)
        for name,keys,args in groups:
            for key in keys:
                previous = s.canonical(namespace[name](key,*args))
                self.assertEqual(previous,s.canonical(getattr(s,name)(key,*args)))
                for value in new_keys:
                    self.assertNotIn(json.dumps(value).encode("ascii"),previous)


# C1b.2a-V2b.2b.4b.3: independently fixed competency/membership expectations.
class B08MembershipScenarioTests(unittest.TestCase):
    MATRIX = (
        (104,"COMPETENCY-PK","Competency","PRIMARY_KEY","pk_competencies",("id",),None,None,222,153,1),
        (105,"COMPETENCY-NAME-UNIQUE","Competency","UNIQUE_CONSTRAINT","uq_competencies_name",("name",),None,None,217,154,1),
        (106,"COMPETENCY-CLASS-FK","Competency","FOREIGN_KEY","fk_competencies_resource_class_code_resource_class_configs",("resource_class_code",),"resource_class_configs.code",None,227,65,2),
        (107,"COMPETENCY-CLASS-VERSION","Competency","CHECK","ck_competencies_resource_class_version_positive",("resource_class_version",),None,"resource_class_version >= 1",213,72,1),
        (108,"MEMBERSHIP-RESOURCE-FK","ResourceCompetency","FOREIGN_KEY","fk_resource_competencies_resource_id_resources",("resource_id",),"resources.id",None,326,646,3),
        (109,"MEMBERSHIP-COMPETENCY-FK","ResourceCompetency","FOREIGN_KEY","fk_resource_competencies_competency_id_competencies",("competency_id",),"competencies.id",None,331,645,3),
        (110,"MEMBERSHIP-COMPOSITE-PK","ResourceCompetency","PRIMARY_KEY","pk_resource_competencies",("resource_id","competency_id"),None,None,326,647,3),
    )
    SOURCES = {"models.py":"a0ec48d43d74cce84fa833df58d25e1f326d6dc3",
               "resource_class_models.py":"17c94f458f3e8a3e8722de41f1ba500789e0b86b",
               "base.py":"ca47b1c1702451b7518129860f41aaabd086f772"}
    MIGRATIONS = {"0001_v2_production_baseline.py":"3c025e52863cb28c0a3f232f39f4ede4c12f0953",
                  "0018_competency_resource_class.py":"5cfa7b419337a0af35a26cbdc9a5a19204b358e6"}
    digest = staticmethod(B08UniqueScenarioTests.digest)
    blob = staticmethod(B08UniqueScenarioTests.blob)
    uid = staticmethod(B08CoreScenarioTests.uid)

    @classmethod
    def setUpClass(cls):
        cls.keys = ["B08-"+r[1] for r in cls.MATRIX]
        cls.records = [s.compile_b08_membership_case(key) for key in cls.keys]

    def fixed_values(self, ns, model, slot):
        prefix = "Q869-B"+str(ns)
        stamp = "2030-01-01T00:00:00Z"
        if model=="Resource":
            return B08CoreScenarioTests.fixed_values(self,ns,model,slot)
        if model=="Competency":
            return dict(id=self.uid(ns,slot),name=prefix+"-competency"+str(slot),description=None,
                active=True,sort_order=0,resource_class_code=None,resource_class_version=1,
                created_at=stamp,updated_at=stamp)
        if model=="ResourceClassConfig":
            return dict(code=prefix+"-C"+str(slot),label=prefix+"-class"+str(slot),
                average_hourly_cost_cad="25.0000",active=True,version=1,created_at=stamp,updated_at=stamp)
        self.assertEqual(model,"ResourceCompetency")
        return dict(resource_id=self.uid(ns,11),competency_id=self.uid(ns,12))

    def fixed_image(self, ns, model, slot, **changes):
        raw = dict(self.fixed_values(ns,model,slot),**changes)
        columns = ("resource_id","competency_id") if model=="ResourceCompetency" else (("code",) if model=="ResourceClassConfig" else ("id",))
        refs = []
        if model=="Competency" and raw["resource_class_code"] is not None:
            refs=[dict(column="resource_class_code",target_column="code",kind="PHYSICAL",
                identity=dict(model="ResourceClassConfig",key=dict(code=raw["resource_class_code"])))]
        if model=="ResourceCompetency":
            refs=[dict(column=col,target_column="id",kind="PHYSICAL",identity=dict(model=parent,key=dict(id=raw[col])))
                for col,parent in (("resource_id","Resource"),("competency_id","Competency"))]
        return dict(identity=dict(model=model,key={col:raw[col] for col in columns}),values=raw,
            alternate_keys=[dict(name=raw["name"])] if model=="Competency" else [],
            collision_keys=[],references=refs,expected_row_digest=self.digest(dict(schema_version=3,model=model,values=raw)))

    def test_v2b2b4b3_inventory_source_and_historical_evidence(self):
        specs = s.b08_membership_case_specification()
        self.assertEqual([r["case_id"] for r in specs],self.keys)
        self.assertEqual([r["namespace"] for r in specs],list(range(104,111)))
        self.assertEqual([r["case_id"] for r in self.records],self.keys)
        self.assertEqual(len(s.validate_b08_membership_cases(list(reversed(self.records)))),7)
        self.assertEqual(sum(len(r["managed_slice"]["rows"]) for r in self.records),14)
        for record,(ns,_,model,category,name,columns,target,predicate,orm_line,migration_line,count) in zip(self.records,self.MATRIX):
            later=ns in (106,107)
            file="0018_competency_resource_class.py" if later else "0001_v2_production_baseline.py"
            source=dict(orm=dict(file="app/infrastructure/sql/models.py",blob=self.SOURCES["models.py"],line=orm_line),
                naming=dict(file="app/infrastructure/sql/base.py",blob=self.SOURCES["base.py"],line=10),
                migration=dict(file="migrations/versions/"+file,blob=self.MIGRATIONS[file],line=migration_line))
            if later:
                source["migration"]["sqlite_line"]=35 if ns==106 else 41
            if ns==106:
                source["target"]=dict(file="app/infrastructure/sql/resource_class_models.py",blob=self.SOURCES["resource_class_models.py"],line=34)
            elif ns in (108,109):
                source["target"]=dict(file="app/infrastructure/sql/models.py",blob=self.SOURCES["models.py"],line=268 if ns==108 else 222)
            self.assertEqual(record["constraint"],dict(model=model,table="competencies" if ns<=107 else "resource_competencies",
                category=category,name=name,columns=list(columns),target=target,predicate=predicate,source=source))
            self.assertEqual((record["namespace"],record["evidence_class"],record["fixture"],record["tier"],
                record["disposition"],record["physical_status"],record["sequence"]),
                (ns,"SCHEMA_COMPATIBLE_SYNTHETIC",None,None,"BLOCKED","NOT_RUN",["S","REJECT","ROLLBACK","V"]))
            self.assertEqual(set(record["blocked_by"]),B08UniqueScenarioTests.BASE_BLOCKERS)
            self.assertEqual(len(record["managed_slice"]["rows"]),count)
            methods=[("test_r1a_07_actual_orm_metadata_inventory","ORM_METADATA_PK_FK_UNIQUE_FILTERS","ORM_METADATA")]
            if ns in (106,108,109,110):
                methods.extend([("test_r1a_02_f01_nullable_and_owned_graph_edges","OFFLINE_NULLABLE_OWNERSHIP","OFFLINE"),
                    ("test_r1a_10_composite_and_logical_parent_views","OFFLINE_COMPOSITE_PHYSICAL_LOGICAL_REFERENCE_VIEWS","OFFLINE")])
            self.assertEqual(record["observations"]["evidence_references"],[dict(
                file="tests/test_869_sqlserver_qualification_safety.py",source_blob="0e1e2a5d3f2e7d77f29c2f727c8afba0c8bd6cd0",
                test_class="QualificationSafetyTests",test_method=method,scope=scope,correspondence="ANALOGOUS_BEHAVIOR_ONLY",
                exact_case_executed=False,execution=dict(source_head="d73d98910c35494f64c938f852b1c06a8799b2db",
                    workflow_number=3310,run_id=46928378604,job_id=143629730477,attempt=1,outcome="PASS",environment=environment))
                for method,scope,environment in methods])

    def test_v2b2b4b3_actual_metadata_and_both_migrations(self):
        import ast
        from app.infrastructure.sql import Base
        from sqlalchemy import CheckConstraint, ForeignKeyConstraint, UniqueConstraint
        root=Path(s.__file__).resolve().parents[1]
        for file,sha in self.SOURCES.items():
            self.assertEqual(self.blob((root/"app/infrastructure/sql"/file).read_bytes()),sha)
        sources={}
        for file,sha in self.MIGRATIONS.items():
            data=(root/"migrations/versions"/file).read_bytes()
            self.assertEqual(self.blob(data),sha)
            sources[file]=data.decode()
        baseline=sources["0001_v2_production_baseline.py"].splitlines()
        later=ast.parse(sources["0018_competency_resource_class.py"])
        for ns,_,_,category,name,columns,target,predicate,_,line,_ in self.MATRIX:
            table=Base.metadata.tables["competencies" if ns<=107 else "resource_competencies"]
            c,=[c for c in table.constraints if c.name==name]
            if category=="PRIMARY_KEY":
                self.assertIs(c,table.primary_key)
                self.assertEqual(tuple(col.name for col in c.columns),columns)
            elif category=="UNIQUE_CONSTRAINT":
                self.assertIsInstance(c,UniqueConstraint)
                self.assertEqual(tuple(col.name for col in c.columns),columns)
            elif category=="FOREIGN_KEY":
                self.assertIsInstance(c,ForeignKeyConstraint)
                self.assertEqual(tuple(col.name for col in c.columns),columns)
                self.assertEqual(tuple(e.target_fullname for e in c.elements),(target,))
            else:
                self.assertIsInstance(c,CheckConstraint)
                self.assertEqual(str(c.sqltext),predicate)
            if ns in (106,107):
                for start in (line,35 if ns==106 else 41):
                    call,=[node for node in ast.walk(later) if isinstance(node,ast.Call) and node.lineno==start and
                           isinstance(node.func,ast.Attribute) and node.func.attr in ("create_foreign_key","create_check_constraint")]
                    self.assertEqual(ast.literal_eval(call.args[0].args[0]),name)
                    args=[ast.literal_eval(arg) for arg in call.args[1:]]
                    expected=(["resource_class_configs",["resource_class_code"],["code"]] if ns==106 else [predicate])
                    self.assertEqual(args,expected if start!=line else ["competencies"]+expected)
            else:
                call=ast.parse(baseline[line-1].strip().rstrip(",")).body[0].value
                n=next(k.value for k in call.keywords if k.arg=="name")
                self.assertEqual(ast.literal_eval(n.args[0] if isinstance(n,ast.Call) else n),name)
                args=[ast.literal_eval(arg) for arg in call.args]
                self.assertEqual(args,[list(columns),[target]] if category=="FOREIGN_KEY" else list(columns))
        comp=Base.metadata.tables["competencies"]
        member=Base.metadata.tables["resource_competencies"]
        self.assertEqual({c.name for c in comp.constraints},{"pk_competencies","uq_competencies_name",
            "fk_competencies_resource_class_code_resource_class_configs","ck_competencies_resource_class_version_positive"})
        self.assertEqual({c.name for c in member.constraints},{"pk_resource_competencies",
            "fk_resource_competencies_resource_id_resources","fk_resource_competencies_competency_id_competencies"})
        index,=[i for i in comp.indexes if i.name=="ix_competencies_name"]
        self.assertFalse(index.unique)
        self.assertEqual(tuple(c.name for c in index.columns),("name",))
        self.assertFalse(any(i.unique for i in comp.indexes))
        lookup=ast.parse(baseline[158].strip()).body[0].value
        self.assertEqual(ast.literal_eval(lookup.args[0].args[0]),"ix_competencies_name")
        self.assertEqual(ast.literal_eval(lookup.args[1]),["name"])
        self.assertIs(ast.literal_eval(next(k.value for k in lookup.keywords if k.arg=="unique")),False)
        self.assertEqual(comp.c.resource_class_code.type.length,64)
        self.assertTrue(comp.c.resource_class_code.nullable)
        self.assertFalse(comp.c.resource_class_version.nullable)
        self.assertFalse(comp.c.name.nullable)
        self.assertEqual(tuple(member.c.keys()),("resource_id","competency_id"))
        self.assertTrue(all(not col.nullable for col in member.c))
        self.assertEqual(s.relationship_targets("Competency")["resource_class_code"],("ResourceClassConfig","code","PHYSICAL"))
        self.assertEqual(s.relationship_targets("Resource")["resource_class"],("ResourceClassConfig","code","LOGICAL"))
        self.assertNotIn("resource_class",{fk.parent.name for fk in Base.metadata.tables["resources"].foreign_keys})

    def test_v2b2b4b3_complete_independent_images_and_graph(self):
        for r,(ns,_,model,_,_,_,_,_,_,_,_) in zip(self.records,self.MATRIX):
            start=r["managed_slice"]
            if ns==106:
                expected=[self.fixed_image(ns,"ResourceClassConfig",11),
                          self.fixed_image(ns,"Competency",1,resource_class_code="Q869-B106-C11")]
            elif ns>=108:
                expected=[self.fixed_image(ns,"Resource",11),self.fixed_image(ns,"Competency",12),
                          self.fixed_image(ns,"ResourceCompetency",1)]
            else:
                expected=[self.fixed_image(ns,"Competency",1)]
            actual={self.digest(row["identity"]):row for row in start["rows"]}
            self.assertEqual(actual,{self.digest(row["identity"]):row for row in expected})
            self.assertEqual(start["setup_order"],[row["identity"] for row in start["rows"]])
            self.assertEqual(start["cleanup_order"],list(reversed(start["setup_order"])))
            for row in expected:
                for ref in row["references"]:
                    self.assertLess(start["setup_order"].index(ref["identity"]),start["setup_order"].index(row["identity"]))
            self.assertEqual(start["state_digest"],self.digest({k:v for k,v in start.items() if k!="state_digest"}))
            self.assertEqual(start["resource_multiplicity"],[])
            graph,order,collisions=s.reconcile_managed_graph(start["rows"])
            self.assertEqual(collisions,{})
            self.assertEqual([graph[k][2]["identity"] for k in order],start["setup_order"])

    def test_v2b2b4b3_scalar_unique_fk_and_check_attempts(self):
        for r in self.records[:4]:
            ns=r["namespace"]
            o=r["observations"]
            m,c=o["inputs"]["hypothetical_mutation"],o["inputs"]["controls"]
            expected=self.fixed_values(ns,"Competency",1 if ns==104 else 9)
            if ns==104:
                expected["name"]="Q869-B104-attempt"
            elif ns==105:
                expected["name"]="Q869-B105-competency1"
            elif ns==106:
                expected["resource_class_code"]="Q869-B106-C19"
                self.assertEqual(c["permitted_null"],{"resource_class_code":None})
                nullable=dict(expected,resource_class_code=None)
                s.normalize_managed_values("Competency",nullable)
                s.validate_model_profile("Competency",nullable,lambda *_:self.fail("unexpected lookup"),scenarios=("B08",))
                self.assertEqual(c["required_references"],[dict(column="resource_class_code",
                    target="resource_class_configs.code",value="Q869-B106-C11",target_valid_required=True)])
                self.assertEqual(m["missing_target"],dict(column="resource_class_code",target="resource_class_configs.code",
                    value="Q869-B106-C19",absence_required=True,independent_before_attempt=True,
                    independent_after_rollback=True,no_namespace_inference=True))
            else:
                expected["resource_class_version"]=0
                self.assertEqual(c["version"],dict(valid=1,invalid=0,equivalent_false=[-1],
                    null=dict(value=None,predicate_expected="UNKNOWN",column_nullable=False,
                              obligation="DISTINCT_NOT_NULL",standalone_case=False),
                    sort_order_profile_only=True,actual_execution=False))
                with self.assertRaisesRegex(s.SafetyError,"INVALID_RANGE"):
                    s.validate_model_profile("Competency",expected,lambda *_:self.fail("unexpected lookup"),scenarios=("B08",))
                with self.assertRaisesRegex(s.SafetyError,"REQUIRED_VALUE"):
                    s.normalize_managed_values("Competency",dict(expected,resource_class_version=None))
                with self.assertRaisesRegex(s.SafetyError,"INVALID_RANGE"):
                    s.validate_model_profile("Competency",dict(expected,resource_class_version=1,sort_order=-1),
                        lambda *_:self.fail("unexpected lookup"),scenarios=("B08",))
            self.assertEqual(m["values"],expected)
            self.assertEqual(m["primary_key_columns"],["id"])
            self.assertEqual(m["attempted_primary_key"],dict(id=expected["id"]))
            anchor=dict(model="Competency",key=dict(id=self.uid(ns,1))) if ns==105 else None
            self.assertEqual(c["name_uniqueness"],dict(name="uq_competencies_name",category="UNIQUE_CONSTRAINT",
                columns=["name"],predicate=None,lookup_index=dict(name="ix_competencies_name",unique=False),
                deployed_comparison_verified=False,hypothetical_key=dict(name=expected["name"]),
                conflicting_anchor=anchor,independent_comparison_required=True))
            self.assertEqual(m["conflicting_unique_anchor"],anchor)
            self.assertEqual(m["valid_attempt_references"],[])

    def test_v2b2b4b3_membership_two_parent_isolation_and_exact_duplicate(self):
        for ns in (108,109,110):
            r=self.records[ns-104]
            m=r["observations"]["inputs"]["hypothetical_mutation"]
            existing=dict(resource_id=self.uid(ns,11),competency_id=self.uid(ns,12))
            expected=dict(existing)
            col={108:"resource_id",109:"competency_id",110:None}[ns]
            if col:
                expected[col]=self.uid(ns,19)
                target="resources.id" if ns==108 else "competencies.id"
                self.assertEqual(m["missing_target"],dict(column=col,target=target,value=self.uid(ns,19),
                    absence_required=True,independent_before_attempt=True,independent_after_rollback=True,no_namespace_inference=True))
            else:
                self.assertIsNone(m["missing_target"])
            self.assertEqual(m["values"],expected)
            self.assertEqual(m["primary_key_columns"],["resource_id","competency_id"])
            self.assertEqual(m["attempted_primary_key"],expected)
            self.assertEqual(m["conflicting_primary_key"],existing if ns==110 else None)
            self.assertEqual(m["valid_attempt_references"],[dict(column=c,target_column="id",kind="PHYSICAL",
                identity=dict(model=parent,key=dict(id=existing[c])),independent_validity_required=True)
                for c,parent in (("resource_id","Resource"),("competency_id","Competency")) if c!=col])
            member,=[row for row in r["managed_slice"]["rows"] if row["identity"]["model"]=="ResourceCompetency"]
            self.assertEqual(member["values"],existing)
            self.assertEqual(member["values"]==m["values"],ns==110)
            self.assertEqual(set(member["values"]),{"resource_id","competency_id"})

    def test_v2b2b4b3_rejection_rollback_preservation_and_recovery(self):
        for r in self.records:
            ns=r["namespace"]
            o=r["observations"]
            m,e=o["inputs"]["hypothetical_mutation"],o["expectation"]
            pk=ns in (104,110)
            unique=ns==105
            primary=m["attempted_primary_key"]
            anchor=dict(model="Competency",key=dict(id=self.uid(ns,1))) if unique else None
            self.assertEqual(e["pre_attempt_verification"],dict(deployed_comparison_and_constraint_binding_required=True,
                competing_constraints_valid_required=True,fixture_anchor_ownership_required=pk,
                unique_anchor_ownership_required=unique,attempted_primary_key_absence_required=not pk,
                missing_target_absence_required=ns in (106,108,109),
                valid_attempt_references_independently_verified_required=ns>=108,no_namespace_inference=True))
            self.assertEqual(e["independent_verification"],dict(after_transaction_rollback=True,separate_observation=True,
                target_table="competencies" if ns<=107 else "resource_competencies",attempted_primary_key_absent=not pk,
                conflicting_anchor_present_and_unchanged=pk,unique_anchor_present_and_unchanged=unique,
                valid_attempt_references_unchanged_required=ns>=108,no_additional_attempted_effects=True,
                complete_conflict_and_incoming_reference_scope_required=True,nonfixture_primary_keys_and_row_digests_unchanged=True,
                no_nonfixture_mutation_or_claim=True,verify_before_owned_cleanup=True,cleanup_and_recovery_disposition_must_be_verified=True))
            self.assertEqual(e["absent_attempted_primary_key"],None if pk else primary)
            self.assertEqual(e["conflicting_primary_key"],primary if pk else None)
            self.assertEqual(e["conflicting_unique_anchor"],anchor)
            self.assertEqual(e["independent_absence_required"],not pk)
            self.assertEqual(e["independent_anchor_unchanged_required"],pk)
            self.assertEqual(e["independent_unique_anchor_unchanged_required"],unique)
            self.assertEqual(e["preserved_starting_row_digests"],[row["expected_row_digest"] for row in r["managed_slice"]["rows"]])
            self.assertEqual(o["inputs"]["controls"]["valid_primary_keys"],[row["identity"] for row in r["managed_slice"]["rows"]])
            self.assertEqual((m["attempts_per_transaction"],m["owned"],m["executable"],m["grant"],m["actual_execution"]),(1,False,False,None,False))
            self.assertEqual((e["intended_constraint"],e["expected_constraint_category"]),(r["constraint"]["name"],r["constraint"]["category"]))
            for field in ("rollback_required","isolation_required","mssql_rejection_required",
                          "actual_engine_constraint_identity_required","independent_starting_rows_unchanged_required",
                          "independent_nonfixture_preservation_required"):
                self.assertIs(e[field],True)
            for field in ("commit_allowed","automatic_retry","fallback","destructive_recovery","constraint_disabling_allowed",
                          "operational_authority","physical_ownership","actual_rollback_verified",
                          "actual_preservation_verified","deployed_constraint_binding_verified"):
                self.assertIs(e[field],False)
            for field in ("engine_result","error_number","error_message","transaction_result"):
                self.assertIsNone(e[field])
            self.assertEqual(e["resource_multiplicity"],[])
            self.assertEqual(e["wrong_constraint_or_unexpected_success"],"STOP_AND_ROLLBACK")
            self.assertEqual(e["uncertain_disposition"],"STOP_RETAIN_RECOVERY_OBLIGATIONS")
            self.assertEqual(o["input_digest"],self.digest(o["inputs"]))
            self.assertEqual(o["expectation_digest"],self.digest(e))

    def reject(self, wrong):
        o=wrong["observations"]
        o["input_digest"]=self.digest(o["inputs"])
        o["expectation_digest"]=self.digest(o["expectation"])
        start=wrong["managed_slice"]
        start["state_digest"]=self.digest({k:v for k,v in start.items() if k!="state_digest"})
        with self.assertRaisesRegex(s.SafetyError,"B08_MEMBERSHIP_CASE_MISMATCH"):
            s.validate_b08_membership_case(wrong)

    def test_v2b2b4b3_rehashed_negative_alternatives_and_no_admission(self):
        for r in self.records:
            for field,value in (("fixture",{"admitted":True}),("tier","T0"),("physical_status","PASS")):
                self.reject(dict(copy.deepcopy(r),**{field:value}))
            for patch in (dict(engine_result="REJECTED",actual_rollback_verified=True),dict(physical_ownership=True),
                          dict(independent_nonfixture_preservation_required=False),dict(operational_authority=True),
                          dict(independent_absence_required=not r["observations"]["expectation"]["independent_absence_required"])):
                wrong=copy.deepcopy(r)
                wrong["observations"]["expectation"].update(patch)
                self.reject(wrong)
            wrong=copy.deepcopy(r)
            wrong["observations"]["inputs"]["hypothetical_mutation"].update(owned=True,executable=True,grant="T0")
            self.reject(wrong)
        wrong=copy.deepcopy(self.records[1])
        wrong["constraint"].update(category="UNIQUE_INDEX",name="ix_competencies_name")
        self.reject(wrong)
        for idx in (2,3):
            wrong=copy.deepcopy(self.records[idx])
            wrong["constraint"]["source"]["migration"]=dict(file="migrations/versions/0001_v2_production_baseline.py",
                blob=self.MIGRATIONS["0001_v2_production_baseline.py"],line=153)
            self.reject(wrong)
        wrong=copy.deepcopy(self.records[3])
        wrong["constraint"].update(name="ck_competencies_sort_order",predicate="sort_order >= 0",columns=["sort_order"])
        self.reject(wrong)
        for value in (None,self.uid(106,19)):
            wrong=copy.deepcopy(self.records[2])
            m=wrong["observations"]["inputs"]["hypothetical_mutation"]
            m["values"]["resource_class_code"]=value
            m["missing_target"]["value"]=value
            self.reject(wrong)
        for idx in (2,4,5):
            wrong=copy.deepcopy(self.records[idx])
            m=wrong["observations"]["inputs"]["hypothetical_mutation"]
            bad=dict(identity=dict(model=m["model"],key=m["attempted_primary_key"]),values=m["values"],
                alternate_keys=s.derived_alternate_keys(m["model"],m["values"]),collision_keys=[],references=[],
                expected_row_digest=s.managed_row_digest(m["model"],m["values"]))
            start=wrong["managed_slice"]
            start["rows"].append(bad)
            start["setup_order"].append(bad["identity"])
            start["cleanup_order"].insert(0,bad["identity"])
            wrong["observations"]["expectation"]["preserved_starting_row_digests"].append(bad["expected_row_digest"])
            self.reject(wrong)
        for idx in (4,5,6):
            for change in ({"primary_key_columns":["competency_id","resource_id"]},
                           {"attempted_primary_key":{"id":self.uid(110,11)}},
                           {"valid_attempt_references":[]}):
                wrong=copy.deepcopy(self.records[idx])
                wrong["observations"]["inputs"]["hypothetical_mutation"].update(change)
                self.reject(wrong)
            wrong=copy.deepcopy(self.records[idx])
            m=wrong["observations"]["inputs"]["hypothetical_mutation"]
            m["values"]["description"]="Q869-extra"
            self.reject(wrong)
            wrong=copy.deepcopy(self.records[idx])
            start=wrong["managed_slice"]
            parent=next(row for row in start["rows"] if row["identity"]==wrong["observations"]["inputs"]["hypothetical_mutation"]["valid_attempt_references"][0]["identity"])
            start["rows"].remove(parent)
            start["setup_order"].remove(parent["identity"])
            start["cleanup_order"].remove(parent["identity"])
            wrong["observations"]["expectation"]["preserved_starting_row_digests"].remove(parent["expected_row_digest"])
            self.reject(wrong)
        for wrong in (self.records[:-1],self.records+[self.records[0]],self.records[:-1]+[self.records[0]]):
            with self.assertRaisesRegex(s.SafetyError,"B08_MEMBERSHIP_CASE_INVENTORY"):
                s.validate_b08_membership_cases(wrong)

    def test_v2b2b4b3_preserve_106_records_and_namespace_disjointness(self):
        source=Path(s.__file__).read_bytes()
        parent,marker,_=source.partition(b"\n\n# C1b.2a-V2b.2b.4b.3: Competency and ResourceCompetency constraints.")
        self.assertTrue(marker)
        self.assertEqual(self.blob(parent),"29541865c7042be49076c099a95cc1f7268db1ab")
        test_parent,marker,_=Path(__file__).read_bytes().partition(b"\n\n# C1b.2a-V2b.2b.4b.3: independently fixed competency/membership expectations.")
        self.assertTrue(marker)
        self.assertEqual(self.blob(test_parent+b'\n\nif __name__ == "__main__":\n    unittest.main()\n'),"0e1e2a5d3f2e7d77f29c2f727c8afba0c8bd6cd0")
        namespace={"__name__":"q869_4b3_parent","__file__":s.__file__}
        exec(compile(parent,"q869_4b3_parent","exec"),namespace)
        groups = (
            ("compile_c08_scenario_case", ("C08-B0899","C08-B0900","C08-B0901","C08-B1802","C08-S-GLOBAL-EMPTY","C08-S-MULTI-CLASS","C08-S-OUT-OF-WEEK"), ("2030-01-07",)),
            ("compile_b06_b11_scenario_case", [key for row in B06B11ScenarioCompilerTests.MATRIX.values() for key in row], ()),
            ("compile_b01_b03_b04_scenario_case", [f"{scenario}-{suffix}" for scenario,suffixes in ManagerPopulationBindingScenarioTests.MATRIX.items() for suffix in suffixes], ()),
            ("compile_b05_scenario_case", ["B05-"+row[1] for row in B05ScenarioCompilerTests.MATRIX+B05ScenarioCompilerTests.GATED], ()),
            ("compile_b02_positive_case", ["B02-"+row[1] for row in B02PositiveScenarioCompilerTests.CASES], ()),
            ("compile_b02_fault_case", ["B02-"+row[1] for row in B02FaultScenarioCompilerTests.MATRIX], ()),
            ("compile_b02_final_case", list(B02FinalScenarioCompilerTests.CASES), ()),
            ("compile_b07_case", ["B07-"+row[1] for row in B07ComparisonScenarioTests.MATRIX], ()),
            ("compile_b07_population_case", ["B07-"+row[1] for row in B07PopulationScenarioTests.MATRIX], ()),
            ("compile_b08_unique_case", ["B08-"+row[1] for row in B08UniqueScenarioTests.MATRIX], ()),
            ("compile_b08_core_case", ["B08-"+row[1] for row in B08CoreScenarioTests.MATRIX], ()),
            ("compile_b08_catalogue_core_case", ["B08-"+row[1] for row in B08CatalogueCoreScenarioTests.MATRIX], ()))
        self.assertEqual(sum(len(keys) for _,keys,_ in groups),106)
        new_keys=set()
        for record in self.records:
            for row in record["managed_slice"]["rows"]:
                new_keys.update(row["identity"]["key"].values())
            mutation=record["observations"]["inputs"]["hypothetical_mutation"]
            new_keys.update(mutation["attempted_primary_key"].values())
            if mutation["missing_target"]:
                new_keys.add(mutation["missing_target"]["value"])
        self.assertEqual(len(new_keys),17)
        for name,keys,args in groups:
            for key in keys:
                previous=s.canonical(namespace[name](key,*args))
                self.assertEqual(previous,s.canonical(getattr(s,name)(key,*args)))
                for value in new_keys:
                    self.assertNotIn(json.dumps(value).encode("ascii"),previous)


# C1b.2a-V2b.2b.4b.4: independently fixed Project expectations.
class B08ProjectScenarioTests(unittest.TestCase):
    MATRIX = (
        (111,"PROJECT-PK","PRIMARY_KEY","pk_projects","id",None,None,51,384,"0001_v2_production_baseline.py",None,1),
        (112,"PROJECT-NUMBER-UNIQUE","UNIQUE_CONSTRAINT","uq_projects_number","number",None,None,53,385,"0001_v2_production_baseline.py",None,1),
        (113,"PROJECT-MANAGER-CONTACT-FK","FOREIGN_KEY","fk_projects_project_manager_contact_id_business_contacts","project_manager_contact_id","business_contacts.id",None,58,383,"0001_v2_production_baseline.py",None,3),
        (114,"PROJECT-OVERRIDE-CONTACT-FK","FOREIGN_KEY","fk_projects_operational_responsible_override_contact_id_business_contacts","operational_responsible_override_contact_id","business_contacts.id",None,61,340,"0010_operational_responsibility_context.py",73,3),
        (115,"PROJECT-CO-MANAGERS-VERSION","CHECK","ck_projects_co_managers_version_positive","co_managers_version",None,"co_managers_version >= 1",41,43,"0007_project_co_managers.py",36,1),
        (116,"PROJECT-OVERRIDE-VERSION","CHECK","ck_projects_ck_projects_operational_responsible_override_version_positive","operational_responsible_override_version",None,"operational_responsible_override_version >= 1",45,112,"0010_operational_responsibility_context.py",95,1),
    )
    SOURCES = {"models.py":"a0ec48d43d74cce84fa833df58d25e1f326d6dc3",
               "base.py":"ca47b1c1702451b7518129860f41aaabd086f772",
               "business_contact_models.py":"f9850b9dd6a9611d391c8a0fcf8ded72304fbe95"}
    MIGRATIONS = {"0001_v2_production_baseline.py":"3c025e52863cb28c0a3f232f39f4ede4c12f0953",
                  "0007_project_co_managers.py":"11c390d673f063da1217e6ee3aeca1dde7b7c7da",
                  "0010_operational_responsibility_context.py":"f581840a9f85a06d89b690f5ccc431640bbf4b1e"}
    digest = staticmethod(B08UniqueScenarioTests.digest)
    blob = staticmethod(B08UniqueScenarioTests.blob)
    uid = staticmethod(B08CoreScenarioTests.uid)
    FK_COLUMNS = ("project_manager_contact_id","operational_responsible_override_contact_id")
    VERSIONS = ("co_managers_version","operational_responsible_override_version")

    @classmethod
    def setUpClass(cls):
        cls.keys = ["B08-"+r[1] for r in cls.MATRIX]
        cls.records = [s.compile_b08_project_case(key) for key in cls.keys]

    def fixed_values(self, ns, slot, **changes):
        prefix = "Q869-B"+str(ns)
        stamp = "2030-01-01T00:00:00Z"
        return dict(dict(id=self.uid(ns,slot),erp_external_id=None,number=prefix+"-P"+str(slot),
            name=prefix+"-project"+str(slot),client=None,project_manager_external_id=None,
            project_manager_name=None,project_manager_contact_id=None,operational_responsible_override_contact_id=None,
            operational_responsible_override_version=1,co_managers_version=1,status="active",
            created_at=stamp,updated_at=stamp),**changes)

    def fixed_image(self, model, raw):
        refs = [dict(column=col,target_column="id",kind="PHYSICAL",
            identity=dict(model="BusinessContact",key=dict(id=raw[col])))
            for col in self.FK_COLUMNS if model=="Project" and raw[col] is not None]
        return dict(identity=dict(model=model,key=dict(id=raw["id"])),values=raw,
            alternate_keys=[dict(number=raw["number"])] if model=="Project" else [],
            collision_keys=[],references=refs,expected_row_digest=self.digest(dict(schema_version=3,model=model,values=raw)))

    def test_v2b2b4b4_inventory_source_and_historical_evidence(self):
        specs=s.b08_project_case_specification()
        self.assertEqual([r["case_id"] for r in specs],self.keys)
        self.assertEqual([r["namespace"] for r in specs],list(range(111,117)))
        self.assertEqual([r["case_id"] for r in self.records],self.keys)
        self.assertEqual(len(s.validate_b08_project_cases(list(reversed(self.records)))),6)
        self.assertEqual(sum(len(r["managed_slice"]["rows"]) for r in self.records),10)
        for r,(ns,_,category,name,col,target,predicate,line,ml,migration,sl,count) in zip(self.records,self.MATRIX):
            source=dict(orm=dict(file="app/infrastructure/sql/models.py",blob=self.SOURCES["models.py"],line=line),
                naming=dict(file="app/infrastructure/sql/base.py",blob=self.SOURCES["base.py"],line=10),
                migration=dict(file="migrations/versions/"+migration,blob=self.MIGRATIONS[migration],line=ml))
            if sl is not None:
                source["migration"]["sqlite_line"]=sl
            if ns==114:
                source["migration"].update(mssql_helper_line=83,sqlite_inline_reference=True,sqlite_declares_constraint_name=False)
            if target:
                source["target"]=dict(file="app/infrastructure/sql/business_contact_models.py",
                    blob=self.SOURCES["business_contact_models.py"],line=46)
            if ns==116:
                orm_name="ck_projects_operational_responsible_override_version_positive"
                source["orm"]["constraint_name"]=orm_name
                source["naming"]["convention_line"]=13
                source["migration"].update(source_constant_name=orm_name,sqlite_inline_constraint_name=orm_name,
                    mssql_rendered_constraint_name="ck_projects_ck_projects_operational_responsible_override_version_positive",
                    mssql_name_finalized=False,mssql_rendering_authority="OFFLINE_MIGRATION_DDL",
                    environment=dict(file="migrations/env.py",blob="a06a207535a58bf0fbc990e3b6157562685017aa",line=23))
            self.assertEqual(r["constraint"],dict(model="Project",table="projects",category=category,name=name,
                columns=[col],target=target,predicate=predicate,source=source))
            self.assertEqual((r["namespace"],r["evidence_class"],r["fixture"],r["tier"],r["disposition"],
                r["physical_status"],r["sequence"]),(ns,"SCHEMA_COMPATIBLE_SYNTHETIC",None,None,"BLOCKED","NOT_RUN",["S","REJECT","ROLLBACK","V"]))
            self.assertEqual(set(r["blocked_by"]),B08UniqueScenarioTests.BASE_BLOCKERS)
            self.assertEqual(len(r["managed_slice"]["rows"]),count)
            methods=[("test_r1a_07_actual_orm_metadata_inventory","ORM_METADATA_PK_FK_UNIQUE_FILTERS","ORM_METADATA")]
            if target:
                methods.extend([("test_r1a_02_f01_nullable_and_owned_graph_edges","OFFLINE_NULLABLE_OWNERSHIP","OFFLINE"),
                    ("test_r1a_10_composite_and_logical_parent_views","OFFLINE_COMPOSITE_PHYSICAL_LOGICAL_REFERENCE_VIEWS","OFFLINE")])
            self.assertEqual(r["observations"]["evidence_references"],[dict(
                file="tests/test_869_sqlserver_qualification_safety.py",source_blob="c0395cbdb18a5d3482bd8cf0ae1eb09960fd09ad",
                test_class="QualificationSafetyTests",test_method=method,scope=scope,correspondence="ANALOGOUS_BEHAVIOR_ONLY",
                exact_case_executed=False,execution=dict(source_head="d4d56110197560ec43e83a346c742a1b8023a0d3",
                workflow_number=3315,run_id=46962821284,job_id=143755474855,attempt=1,outcome="PASS",environment=environment))
                for method,scope,environment in methods])

    def test_v2b2b4b4_actual_metadata_and_migrations(self):
        import ast
        from app.infrastructure.sql import Base
        from sqlalchemy import CheckConstraint, ForeignKeyConstraint, UniqueConstraint
        root=Path(s.__file__).resolve().parents[1]
        for file,sha in self.SOURCES.items():
            self.assertEqual(self.blob((root/"app/infrastructure/sql"/file).read_bytes()),sha)
        sources={}
        for file,sha in self.MIGRATIONS.items():
            data=(root/"migrations/versions"/file).read_bytes()
            self.assertEqual(self.blob(data),sha)
            sources[file]=data.decode()
        table=Base.metadata.tables["projects"]
        self.assertEqual({c.name for c in table.constraints},{
            "ck_projects_operational_responsible_override_version_positive" if row[0]==116 else row[3]
            for row in self.MATRIX})
        self.assertFalse(any(i.unique for i in table.indexes))
        self.assertEqual(tuple(c.name for c in table.primary_key.columns),("id",))
        self.assertFalse(table.c.number.nullable)
        self.assertTrue(all(table.c[col].nullable for col in self.FK_COLUMNS))
        self.assertTrue(all(not table.c[col].nullable for col in self.VERSIONS))
        self.assertEqual(s.relationship_targets("Project"),{col:("BusinessContact","id","PHYSICAL") for col in self.FK_COLUMNS})
        self.assertFalse(table.c.project_manager_external_id.foreign_keys)
        self.assertEqual(tuple(c.name for c in Base.metadata.tables["business_contacts"].primary_key.columns),("id",))
        for ns,_,category,name,col,target,predicate,_,line,file,sl,_ in self.MATRIX:
            orm_name="ck_projects_operational_responsible_override_version_positive" if ns==116 else name
            c,=[c for c in table.constraints if c.name==orm_name]
            if category=="PRIMARY_KEY":
                self.assertIs(c,table.primary_key)
            elif category=="UNIQUE_CONSTRAINT":
                self.assertIsInstance(c,UniqueConstraint)
            elif category=="FOREIGN_KEY":
                self.assertIsInstance(c,ForeignKeyConstraint)
                self.assertEqual(tuple(e.target_fullname for e in c.elements),(target,))
            else:
                self.assertIsInstance(c,CheckConstraint)
                self.assertEqual(str(c.sqltext),predicate)
            if category!="CHECK":
                self.assertEqual(tuple(x.name for x in c.columns),(col,))
            if ns<=113:
                call=ast.parse(sources[file].splitlines()[line-1].strip().rstrip(",")).body[0].value
                n=next(k.value for k in call.keywords if k.arg=="name")
                self.assertEqual(ast.literal_eval(n.args[0] if isinstance(n,ast.Call) else n),name)
                self.assertEqual([ast.literal_eval(a) for a in call.args],[[col],[target]] if target else [col])
            else:
                src=sources[file]
                tree=ast.parse(src)
                constants={n.targets[0].id:ast.literal_eval(n.value) for n in tree.body
                    if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name) and
                    n.targets[0].id in ("PROJECT_VERSION_CHECK","PROJECT_OVERRIDE_FK")}
                def call_at(num):
                    return next(n for n in ast.walk(tree) if isinstance(n,ast.Call) and n.lineno==num)
                if ns==114:
                    self.assertEqual(constants["PROJECT_OVERRIDE_FK"],name)
                    call=call_at(line)
                    self.assertEqual(call.func.id,"_add_contact_column")
                    self.assertEqual([ast.literal_eval(a) for a in call.args[:2]],["projects",col])
                    self.assertEqual(call.args[2].id,"PROJECT_OVERRIDE_FK")
                    self.assertEqual([ast.literal_eval(a) for a in call_at(83).args[2:3]],["business_contacts"])
                    self.assertEqual(ast.unparse(call_at(83).args[3]),"[column_name]")
                    self.assertEqual(ast.literal_eval(call_at(83).args[4]),["id"])
                    self.assertIn("VARCHAR(36) REFERENCES business_contacts(id)",ast.unparse(call_at(sl).args[0]))
                    self.assertNotIn("CONSTRAINT",ast.unparse(call_at(sl).args[0]))
                else:
                    self.assertEqual(constants["PROJECT_VERSION_CHECK"],orm_name)
                    call=call_at(line)
                    self.assertEqual([ast.literal_eval(a) for a in call.args[1:]],["projects",predicate])
                    if ns==115:
                        self.assertEqual(ast.literal_eval(call_at(sl).args[1]),predicate)
                        self.assertEqual(call_at(sl).args[0].args[0].id,"PROJECT_VERSION_CHECK")
                    else:
                        self.assertEqual(call.args[0].id,"PROJECT_VERSION_CHECK")
                        self.assertIn("INTEGER NOT NULL DEFAULT 1",ast.unparse(call_at(sl).args[0]))
                        self.assertIn("CHECK ("+predicate+")",ast.unparse(call_at(sl).args[0]))
                        self.assertIn("PROJECT_VERSION_CHECK",ast.unparse(call_at(sl).args[0]))

    def test_v2b2b4b4_complete_independent_images_and_graph(self):
        for r in self.records:
            ns=r["namespace"]
            raw=self.fixed_values(ns,1)
            expected=[]
            if ns in (113,114):
                for col,slot in zip(self.FK_COLUMNS,(11,12)):
                    contact=B08CoreScenarioTests.fixed_values(self,ns,"BusinessContact",slot)
                    expected.append(self.fixed_image("BusinessContact",contact))
                    raw[col]=self.uid(ns,slot)
            expected.append(self.fixed_image("Project",raw))
            start=r["managed_slice"]
            self.assertEqual({self.digest(row["identity"]):row for row in start["rows"]},
                             {self.digest(row["identity"]):row for row in expected})
            self.assertEqual(start["setup_order"],[row["identity"] for row in start["rows"]])
            self.assertEqual(start["cleanup_order"],list(reversed(start["setup_order"])))
            for row in expected:
                for ref in row["references"]:
                    self.assertLess(start["setup_order"].index(ref["identity"]),start["setup_order"].index(row["identity"]))
            self.assertEqual(start["state_digest"],self.digest({k:v for k,v in start.items() if k!="state_digest"}))
            self.assertEqual(start["resource_multiplicity"],[])
            graph,order,collisions=s.reconcile_managed_graph(start["rows"])
            self.assertEqual(collisions,{})
            self.assertEqual([graph[k][2]["identity"] for k in order],start["setup_order"])

    def test_v2b2b4b4_isolated_attempts_and_competing_controls(self):
        for r in self.records:
            ns=r["namespace"]
            o=r["observations"]
            m,c=o["inputs"]["hypothetical_mutation"],o["inputs"]["controls"]
            expected=self.fixed_values(ns,1 if ns==111 else 9)
            col=r["constraint"]["columns"][0]
            valid_refs=[]
            if ns==111:
                expected.update(number="Q869-B111-attempt",name="Q869-B111-attempt")
            elif ns==112:
                expected["number"]="Q869-B112-P1"
            elif ns in (113,114):
                expected.update({key:self.uid(ns,19 if key==col else slot) for key,slot in zip(self.FK_COLUMNS,(11,12))})
                self.assertEqual(m["missing_target"],dict(column=col,target="business_contacts.id",value=self.uid(ns,19),
                    absence_required=True,independent_before_attempt=True,independent_after_rollback=True,no_namespace_inference=True))
                valid_refs=[dict(column=key,target_column="id",kind="PHYSICAL",
                    identity=dict(model="BusinessContact",key=dict(id=expected[key])),independent_validity_required=True)
                    for key in self.FK_COLUMNS if key!=col]
                self.assertEqual(c["required_references"],[dict(column=key,target="business_contacts.id",
                    value=self.uid(ns,slot),target_valid_required=True) for key,slot in zip(self.FK_COLUMNS,(11,12))])
            else:
                expected[col]=0
                self.assertEqual(c["version"],dict(column=col,valid=1,invalid=0,equivalent_false=[-1],
                    null=dict(value=None,predicate_expected="UNKNOWN",column_nullable=False,
                        obligation="DISTINCT_NOT_NULL",standalone_case=False),actual_execution=False))
                for value in (0,-1):
                    with self.assertRaisesRegex(s.SafetyError,"INVALID_VERSION"):
                        s.validate_model_profile("Project",dict(expected,**{col:value}),lambda *_:self.fail("lookup"),scenarios=("B08",))
                with self.assertRaisesRegex(s.SafetyError,"REQUIRED_VALUE"):
                    s.normalize_managed_values("Project",dict(expected,**{col:None}))
                self.assertEqual(expected[next(key for key in self.VERSIONS if key!=col)],1)
            nullable=self.fixed_values(ns,9)
            s.normalize_managed_values("Project",nullable)
            s.validate_model_profile("Project",nullable,lambda *_:self.fail("lookup"),scenarios=("B08",))
            self.assertEqual(c["permitted_null"],{key:None for key in self.FK_COLUMNS})
            self.assertEqual(c["competing_versions"],{key:1 for key in self.VERSIONS if ns not in (115,116) or key!=col})
            self.assertTrue(c["logical_manager_identity_is_not_fk"])
            self.assertEqual(m["values"],expected)
            self.assertEqual(m["primary_key_columns"],["id"])
            self.assertEqual(m["attempted_primary_key"],dict(id=expected["id"]))
            unique_anchor=dict(model="Project",key=dict(id=self.uid(ns,1))) if ns==112 else None
            self.assertEqual(c["number_uniqueness"],dict(name="uq_projects_number",category="UNIQUE_CONSTRAINT",
                columns=["number"],predicate=None,deployed_comparison_verified=False,hypothetical_key=dict(number=expected["number"]),
                conflicting_anchor=unique_anchor,independent_comparison_required=True))
            self.assertEqual(m["conflicting_unique_anchor"],unique_anchor)
            self.assertEqual(m["valid_attempt_references"],valid_refs)
            if ns not in (113,114):
                self.assertIsNone(m["missing_target"])
                self.assertEqual(c["required_references"],[])

    def test_v2b2b4b4_rejection_rollback_preservation_and_recovery(self):
        for r in self.records:
            ns=r["namespace"]
            o=r["observations"]
            m,e=o["inputs"]["hypothetical_mutation"],o["expectation"]
            pk=ns==111
            unique=ns==112
            primary=m["attempted_primary_key"]
            anchor=dict(model="Project",key=dict(id=self.uid(ns,1))) if unique else None
            pre_attempt=dict(deployed_comparison_and_constraint_binding_required=True,
                competing_constraints_valid_required=True,fixture_anchor_ownership_required=pk,
                unique_anchor_ownership_required=unique,attempted_primary_key_absence_required=not pk,
                missing_target_absence_required=ns in (113,114),
                valid_attempt_references_independently_verified_required=ns in (113,114),no_namespace_inference=True)
            if ns==116:
                pre_attempt["exact_deployed_constraint"]=dict(dialect="mssql",table="projects",
                    name="ck_projects_ck_projects_operational_responsible_override_version_positive",
                    columns=["operational_responsible_override_version"],
                    predicate="operational_responsible_override_version >= 1",
                    independent_verification_required=True,verified=False,
                    mismatch_or_unknown="STOP_RETAIN_RECOVERY_OBLIGATIONS")
            self.assertEqual(e["pre_attempt_verification"],pre_attempt)
            self.assertEqual(e["independent_verification"],dict(after_transaction_rollback=True,separate_observation=True,
                target_table="projects",attempted_primary_key_absent=not pk,
                conflicting_anchor_present_and_unchanged=pk,unique_anchor_present_and_unchanged=unique,
                valid_attempt_references_unchanged_required=ns in (113,114),no_additional_attempted_effects=True,
                complete_conflict_and_incoming_reference_scope_required=True,nonfixture_primary_keys_and_row_digests_unchanged=True,
                no_nonfixture_mutation_or_claim=True,verify_before_owned_cleanup=True,cleanup_and_recovery_disposition_must_be_verified=True))
            self.assertEqual(e["absent_attempted_primary_key"],None if pk else primary)
            self.assertEqual(e["conflicting_primary_key"],primary if pk else None)
            self.assertEqual(e["conflicting_unique_anchor"],anchor)
            self.assertEqual(e["independent_absence_required"],not pk)
            self.assertEqual(e["independent_anchor_unchanged_required"],pk)
            self.assertEqual(e["independent_unique_anchor_unchanged_required"],unique)
            self.assertEqual(e["preserved_starting_row_digests"],[row["expected_row_digest"] for row in r["managed_slice"]["rows"]])
            self.assertEqual(o["inputs"]["controls"]["valid_primary_keys"],[row["identity"] for row in r["managed_slice"]["rows"]])
            self.assertEqual((m["attempts_per_transaction"],m["owned"],m["executable"],m["grant"],m["actual_execution"]),(1,False,False,None,False))
            self.assertEqual((e["intended_constraint"],e["expected_constraint_category"]),(r["constraint"]["name"],r["constraint"]["category"]))
            for field in ("rollback_required","isolation_required","mssql_rejection_required",
                          "actual_engine_constraint_identity_required","independent_starting_rows_unchanged_required",
                          "independent_nonfixture_preservation_required"):
                self.assertIs(e[field],True)
            for field in ("commit_allowed","automatic_retry","fallback","destructive_recovery","constraint_disabling_allowed",
                          "operational_authority","physical_ownership","actual_rollback_verified",
                          "actual_preservation_verified","deployed_constraint_binding_verified"):
                self.assertIs(e[field],False)
            for field in ("engine_result","error_number","error_message","transaction_result"):
                self.assertIsNone(e[field])
            self.assertEqual(e["resource_multiplicity"],[])
            self.assertEqual(e["wrong_constraint_or_unexpected_success"],"STOP_AND_ROLLBACK")
            self.assertEqual(e["uncertain_disposition"],"STOP_RETAIN_RECOVERY_OBLIGATIONS")
            self.assertEqual(o["input_digest"],self.digest(o["inputs"]))
            self.assertEqual(o["expectation_digest"],self.digest(e))

    def reject(self, wrong):
        o=wrong["observations"]
        o["input_digest"]=self.digest(o["inputs"])
        o["expectation_digest"]=self.digest(o["expectation"])
        start=wrong["managed_slice"]
        start["state_digest"]=self.digest({k:v for k,v in start.items() if k!="state_digest"})
        with self.assertRaisesRegex(s.SafetyError,"B08_PROJECT_CASE_MISMATCH"):
            s.validate_b08_project_case(wrong)

    def test_v2b2b4b4_rehashed_negative_alternatives_and_no_admission(self):
        for r in self.records:
            for field,value in (("fixture",{"admitted":True}),("tier","T0"),("physical_status","PASS")):
                self.reject(dict(copy.deepcopy(r),**{field:value}))
            for patch in (dict(engine_result="REJECTED",actual_rollback_verified=True),dict(physical_ownership=True),
                          dict(independent_nonfixture_preservation_required=False),dict(operational_authority=True),
                          dict(independent_absence_required=not r["observations"]["expectation"]["independent_absence_required"])):
                wrong=copy.deepcopy(r)
                wrong["observations"]["expectation"].update(patch)
                self.reject(wrong)
            wrong=copy.deepcopy(r)
            wrong["observations"]["inputs"]["hypothetical_mutation"].update(owned=True,executable=True,grant="T0")
            self.reject(wrong)
            wrong=copy.deepcopy(r)
            wrong["observations"]["expectation"]["pre_attempt_verification"]["competing_constraints_valid_required"]=False
            self.reject(wrong)
        for idx in (2,3):
            for value in (None,self.uid(113+idx-2,11),self.uid(113+idx-2,12)):
                wrong=copy.deepcopy(self.records[idx])
                m=wrong["observations"]["inputs"]["hypothetical_mutation"]
                m["values"][m["missing_target"]["column"]]=value
                m["missing_target"]["value"]=value
                self.reject(wrong)
            wrong=copy.deepcopy(self.records[idx])
            m=wrong["observations"]["inputs"]["hypothetical_mutation"]
            m["valid_attempt_references"]=[]
            self.reject(wrong)
            wrong=copy.deepcopy(self.records[idx])
            start=wrong["managed_slice"]
            parent=next(row for row in start["rows"] if row["identity"]==wrong["observations"]["inputs"]["hypothetical_mutation"]["valid_attempt_references"][0]["identity"])
            start["rows"].remove(parent)
            start["setup_order"].remove(parent["identity"])
            start["cleanup_order"].remove(parent["identity"])
            wrong["observations"]["expectation"]["preserved_starting_row_digests"].remove(parent["expected_row_digest"])
            self.reject(wrong)
        for idx in (4,5):
            wrong=copy.deepcopy(self.records[idx])
            m=wrong["observations"]["inputs"]["hypothetical_mutation"]
            col=wrong["constraint"]["columns"][0]
            m["values"][next(key for key in self.VERSIONS if key!=col)]=0
            self.reject(wrong)
            wrong=copy.deepcopy(self.records[idx])
            wrong["constraint"]["source"]["migration"]=dict(file="migrations/versions/0001_v2_production_baseline.py",
                blob=self.MIGRATIONS["0001_v2_production_baseline.py"],line=384)
            self.reject(wrong)
        wrong=copy.deepcopy(self.records[1])
        wrong["constraint"].update(category="UNIQUE_INDEX",name="ix_projects_erp_external_id")
        self.reject(wrong)
        wrong=copy.deepcopy(self.records[0])
        wrong["observations"]["inputs"]["hypothetical_mutation"]["values"]["number"]="Q869-B111-P1"
        self.reject(wrong)
        for idx in (2,3,4,5):
            wrong=copy.deepcopy(self.records[idx])
            start=wrong["managed_slice"]
            m=wrong["observations"]["inputs"]["hypothetical_mutation"]
            invalid=self.fixed_image("Project",m["values"])
            start["rows"].append(invalid)
            start["setup_order"].append(invalid["identity"])
            start["cleanup_order"].insert(0,invalid["identity"])
            wrong["observations"]["expectation"]["preserved_starting_row_digests"].append(invalid["expected_row_digest"])
            self.reject(wrong)
        wrong=copy.deepcopy(self.records[3])
        wrong["constraint"]["source"]["migration"]["sqlite_declares_constraint_name"]=True
        self.reject(wrong)
        for wrong in (self.records[:-1],self.records+[self.records[0]],self.records[:-1]+[self.records[0]]):
            with self.assertRaisesRegex(s.SafetyError,"B08_PROJECT_CASE_INVENTORY"):
                s.validate_b08_project_cases(wrong)

    def test_v2b2b4b4_preserve_113_records_and_namespace_disjointness(self):
        source=Path(s.__file__).read_bytes()
        parent,marker,_=source.partition(b"\n\n# C1b.2a-V2b.2b.4b.4: Project constraint rejection specifications.")
        self.assertTrue(marker)
        self.assertEqual(self.blob(parent),"afe1ce583ec5659b234f275eaffb0573f50eb18e")
        test_parent,marker,_=Path(__file__).read_bytes().partition(b"\n\n# C1b.2a-V2b.2b.4b.4: independently fixed Project expectations.")
        self.assertTrue(marker)
        self.assertEqual(self.blob(test_parent+b'\n\nif __name__ == "__main__":\n    unittest.main()\n'),"c0395cbdb18a5d3482bd8cf0ae1eb09960fd09ad")
        namespace={"__name__":"q869_4b4_parent","__file__":s.__file__}
        exec(compile(parent,"q869_4b4_parent","exec"),namespace)
        groups = (
            ("compile_c08_scenario_case", ("C08-B0899","C08-B0900","C08-B0901","C08-B1802","C08-S-GLOBAL-EMPTY","C08-S-MULTI-CLASS","C08-S-OUT-OF-WEEK"), ("2030-01-07",)),
            ("compile_b06_b11_scenario_case", [key for row in B06B11ScenarioCompilerTests.MATRIX.values() for key in row], ()),
            ("compile_b01_b03_b04_scenario_case", [f"{scenario}-{suffix}" for scenario,suffixes in ManagerPopulationBindingScenarioTests.MATRIX.items() for suffix in suffixes], ()),
            ("compile_b05_scenario_case", ["B05-"+row[1] for row in B05ScenarioCompilerTests.MATRIX+B05ScenarioCompilerTests.GATED], ()),
            ("compile_b02_positive_case", ["B02-"+row[1] for row in B02PositiveScenarioCompilerTests.CASES], ()),
            ("compile_b02_fault_case", ["B02-"+row[1] for row in B02FaultScenarioCompilerTests.MATRIX], ()),
            ("compile_b02_final_case", list(B02FinalScenarioCompilerTests.CASES), ()),
            ("compile_b07_case", ["B07-"+row[1] for row in B07ComparisonScenarioTests.MATRIX], ()),
            ("compile_b07_population_case", ["B07-"+row[1] for row in B07PopulationScenarioTests.MATRIX], ()),
            ("compile_b08_unique_case", ["B08-"+row[1] for row in B08UniqueScenarioTests.MATRIX], ()),
            ("compile_b08_core_case", ["B08-"+row[1] for row in B08CoreScenarioTests.MATRIX], ()),
            ("compile_b08_catalogue_core_case", ["B08-"+row[1] for row in B08CatalogueCoreScenarioTests.MATRIX], ()),
            ("compile_b08_membership_case", ["B08-"+row[1] for row in B08MembershipScenarioTests.MATRIX], ()))
        self.assertEqual(sum(len(keys) for _,keys,_ in groups),113)
        new_keys=set()
        for record in self.records:
            for row in record["managed_slice"]["rows"]:
                new_keys.update(row["identity"]["key"].values())
            mutation=record["observations"]["inputs"]["hypothetical_mutation"]
            new_keys.update(mutation["attempted_primary_key"].values())
            if mutation["missing_target"]:
                new_keys.add(mutation["missing_target"]["value"])
        self.assertEqual(len(new_keys),17)
        for name,keys,args in groups:
            for key in keys:
                previous=s.canonical(namespace[name](key,*args))
                self.assertEqual(previous,s.canonical(getattr(s,name)(key,*args)))
                for value in new_keys:
                    self.assertNotIn(json.dumps(value).encode("ascii"),previous)


    def test_v2b2b4b4_r1_actual_offline_migration_rendering(self):
        import runpy
        from alembic.migration import MigrationContext
        from alembic.operations import Operations
        from app.infrastructure.sql import Base
        from sqlalchemy import CheckConstraint
        root=Path(s.__file__).resolve().parents[1]
        self.assertEqual(self.blob((root/"migrations/env.py").read_bytes()),"a06a207535a58bf0fbc990e3b6157562685017aa")
        self.assertEqual(self.blob((root/"app/infrastructure/sql/base.py").read_bytes()),self.SOURCES["base.py"])
        self.assertEqual(Base.metadata.naming_convention["ck"],"ck_%(table_name)s_%(constraint_name)s")
        cases=(
            (115,"0006_asset_requirement_origins:0007_project_co_managers","0007_project_co_managers.py",
             "ck_projects_co_managers_version_positive","ck_projects_co_managers_version_positive",
             "co_managers_version >= 1"),
            (116,"0009_work_package_load_intervals:0010_operational_responsibility_context","0010_operational_responsibility_context.py",
             "ck_projects_operational_responsible_override_version_positive",
             "ck_projects_ck_projects_operational_responsible_override_version_positive",
             "operational_responsible_override_version >= 1"),
        )
        for ns,revision,file,orm_name,rendered_name,predicate in cases:
            path=root/"migrations/versions"/file
            self.assertEqual(self.blob(path.read_bytes()),self.MIGRATIONS[file])
            self.assertEqual(runpy.run_path(str(path))["PROJECT_VERSION_CHECK"],orm_name)
            table=Base.metadata.tables["projects"]
            constraint,=[c for c in table.constraints if c.name==orm_name]
            self.assertIsInstance(constraint,CheckConstraint)
            self.assertEqual(str(constraint.sqltext),predicate)
            # Execute the real repository Alembic environment, in offline mode only.
            # Override any configured runtime URL with a hostless dialect URL.
            result=subprocess.run([sys.executable,"-m","alembic","upgrade",revision,"--sql"],
                cwd=root,env=dict(os.environ,RESOURCEPLANNER_DATABASE_URL="mssql+pyodbc://"),
                capture_output=True,text=True,timeout=90,check=True)
            statements=[line.strip() for line in result.stdout.splitlines()
                if line.strip().startswith("ALTER TABLE projects ADD CONSTRAINT ") and " CHECK (" in line]
            self.assertEqual(statements,["ALTER TABLE projects ADD CONSTRAINT "+rendered_name+" CHECK ("+predicate+");"])
            record=self.records[ns-111]
            self.assertEqual(record["constraint"]["name"],rendered_name)
            self.assertEqual(record["constraint"]["predicate"],predicate)
            self.assertEqual(record["observations"]["inputs"]["hypothetical_mutation"]["intended_constraint"],rendered_name)
            self.assertEqual(record["observations"]["expectation"]["intended_constraint"],rendered_name)
            if ns==116:
                self.assertNotEqual(orm_name,rendered_name)
                self.assertNotIn("ALTER TABLE projects ADD CONSTRAINT "+orm_name+" CHECK ("+predicate+");",statements)
                source=record["constraint"]["source"]
                self.assertEqual(source["orm"]["constraint_name"],orm_name)
                self.assertEqual(source["migration"]["source_constant_name"],orm_name)
                self.assertEqual(source["migration"]["mssql_rendered_constraint_name"],rendered_name)
                # Execute the actual SQLite inline helper without any engine/connection.
                output=io.StringIO()
                context=MigrationContext.configure(dialect_name="sqlite",
                    opts=dict(as_sql=True,output_buffer=output,target_metadata=Base.metadata,literal_binds=True))
                with Operations.context(context):
                    runpy.run_path(str(path))["_add_project_version"]()
                sqlite_statement="ALTER TABLE projects ADD COLUMN operational_responsible_override_version INTEGER NOT NULL DEFAULT 1 CONSTRAINT "+orm_name+" CHECK ("+predicate+");"
                self.assertEqual(output.getvalue().strip(),sqlite_statement)
                self.assertEqual(source["migration"]["sqlite_inline_constraint_name"],orm_name)

    def test_v2b2b4b4_r1_exact_rejected_replay_and_wrong_authorities(self):
        # Reverse only the three bounded compiler edits; prove exact rejected blob
        # identity before executing the old compiler. No Git history/network needed.
        def verified_historical_prefix(raw):
            prefix=raw[:365928]
            self.assertEqual(len(prefix),365928)
            self.assertEqual(self.blob(prefix),"6dcfd9c9b8f7bc3e34bdfcb4b47c6ac1cbc74ed0")
            return prefix

        complete_source=Path(s.__file__).read_bytes()
        source=verified_historical_prefix(complete_source)
        self.assertEqual(verified_historical_prefix(complete_source+b"\n# legitimate later additive source\n"),source)
        with self.assertRaises(AssertionError):
            verified_historical_prefix(bytes([source[0]^1])+source[1:]+complete_source[len(source):])
        with self.assertRaises(AssertionError):
            verified_historical_prefix(source[:-1])
        old_name=b"ck_projects_operational_responsible_override_version_positive"
        new_name=b"ck_projects_ck_projects_operational_responsible_override_version_positive"
        self.assertEqual(source.count(new_name),1)
        rejected=source.replace(new_name,old_name,1)
        for indent,section in ((b"        ",b"source authority"),(b"    ",b"deployed binding")):
            begin=indent+b"# F01 NS116 "+section+b" begin\n"
            end=indent+b"# F01 NS116 "+section+b" end\n"
            before,found,tail=rejected.partition(begin)
            self.assertTrue(found)
            _,found,after=tail.partition(end)
            self.assertTrue(found)
            rejected=before+after
        self.assertEqual(self.blob(rejected),"2d7f30b17d40ad20c48bf0a7856ab717fe1921a3")
        namespace={"__name__":"q869_4b4_rejected","__file__":s.__file__}
        exec(compile(rejected,"q869_4b4_rejected","exec"),namespace)
        old_records=[namespace["compile_b08_project_case"](key) for key in self.keys]
        for old,current in zip(old_records[:5],self.records[:5]):
            self.assertEqual(s.canonical(old),s.canonical(current))
        corrected=copy.deepcopy(self.records[-1])
        old=old_records[-1]
        # Removing only corrected authority fields and recomputing the affected
        # digests must restore every byte of the formerly rejected NS116 record.
        constraint=corrected["constraint"]
        self.assertEqual(constraint["name"],new_name.decode())
        constraint["name"]=old_name.decode()
        del constraint["source"]["orm"]["constraint_name"]
        del constraint["source"]["naming"]["convention_line"]
        for field in ("source_constant_name","sqlite_inline_constraint_name","mssql_rendered_constraint_name",
                      "mssql_name_finalized","mssql_rendering_authority","environment"):
            del constraint["source"]["migration"][field]
        obs=corrected["observations"]
        obs["inputs"]["hypothetical_mutation"]["intended_constraint"]=old_name.decode()
        obs["expectation"]["intended_constraint"]=old_name.decode()
        del obs["expectation"]["pre_attempt_verification"]["exact_deployed_constraint"]
        obs["input_digest"]=self.digest(obs["inputs"])
        obs["expectation_digest"]=self.digest(obs["expectation"])
        self.assertEqual(s.canonical(corrected),s.canonical(old))
        self.reject(copy.deepcopy(old))
        for invalid in (old_name.decode(),"operational_responsible_override_version_positive",None):
            wrong=copy.deepcopy(self.records[-1])
            wrong["constraint"]["name"]=invalid
            wrong["constraint"]["source"]["migration"]["mssql_rendered_constraint_name"]=invalid
            o=wrong["observations"]
            o["inputs"]["hypothetical_mutation"]["intended_constraint"]=invalid
            o["expectation"]["intended_constraint"]=invalid
            o["expectation"]["pre_attempt_verification"]["exact_deployed_constraint"]["name"]=invalid
            self.reject(wrong)
        for patch in (dict(verified=True),dict(independent_verification_required=False),
                      dict(mismatch_or_unknown="CONTINUE"),dict(predicate="operational_responsible_override_version > 0")):
            wrong=copy.deepcopy(self.records[-1])
            wrong["observations"]["expectation"]["pre_attempt_verification"]["exact_deployed_constraint"].update(patch)
            self.reject(wrong)
        wrong=copy.deepcopy(self.records[-1])
        del wrong["observations"]["expectation"]["pre_attempt_verification"]["exact_deployed_constraint"]
        self.reject(wrong)
        identities={(row["identity"]["model"],self.digest(row["identity"]["key"]))
            for record in self.records for row in record["managed_slice"]["rows"]}
        self.assertEqual(len(identities),10)
        for record in self.records:
            mutation=record["observations"]["inputs"]["hypothetical_mutation"]
            identities.add((mutation["model"],self.digest(mutation["attempted_primary_key"])))
        self.assertEqual(len(identities),15)


# C1b.2a-V2b.2b.4b.5: independently fixed ProjectCoManager expectations.
class B08CoManagerScenarioTests(unittest.TestCase):
    MATRIX = (
        (117,"CO-MANAGER-COMPOSITE-PK","PRIMARY_KEY","pk_project_co_managers",("project_id","business_contact_id"),None,34,81,8),
        (118,"CO-MANAGER-PROJECT-FK","FOREIGN_KEY","fk_project_co_managers_project_id_projects",("project_id",),"projects.id",34,64,4),
        (119,"CO-MANAGER-CONTACT-FK","FOREIGN_KEY","fk_project_co_managers_business_contact_id_business_contacts",("business_contact_id",),"business_contacts.id",39,69,4),
        (120,"CO-MANAGER-CREATOR-FK","FOREIGN_KEY","fk_project_co_managers_created_by_user_id_app_users",("created_by_user_id",),"app_users.id",49,76,5),
    )
    PK = ("project_id","business_contact_id")
    FK = {"project_id":("Project","projects.id"),"business_contact_id":("BusinessContact","business_contacts.id"),
          "created_by_user_id":("AppUser","app_users.id")}
    SOURCES = {"project_manager_models.py":"09b1cbc9ba2a7ef4062c53800e43649591b643e3",
               "base.py":"ca47b1c1702451b7518129860f41aaabd086f772",
               "models.py":"a0ec48d43d74cce84fa833df58d25e1f326d6dc3",
               "business_contact_models.py":"f9850b9dd6a9611d391c8a0fcf8ded72304fbe95",
               "identity_models.py":"cfc18df8ea121e832e7156351b2bf423ca3d0c33"}
    TARGETS = {"projects.id":("models.py",51),"business_contacts.id":("business_contact_models.py",46),
               "app_users.id":("identity_models.py",66)}
    MIGRATION = "migrations/versions/0007_project_co_managers.py"
    MIGRATION_BLOB = "11c390d673f063da1217e6ee3aeca1dde7b7c7da"
    ENV_BLOB = "a06a207535a58bf0fbc990e3b6157562685017aa"
    digest = staticmethod(B08UniqueScenarioTests.digest)
    blob = staticmethod(B08UniqueScenarioTests.blob)
    uid = staticmethod(B08CoreScenarioTests.uid)

    @classmethod
    def setUpClass(cls):
        cls.keys = ["B08-"+r[1] for r in cls.MATRIX]
        cls.records = [s.compile_b08_co_manager_case(key) for key in cls.keys]

    def test_v2b2b4b5_inventory_sources_and_history(self):
        specs=s.b08_co_manager_case_specification()
        self.assertEqual([r["case_id"] for r in specs],self.keys)
        self.assertEqual([r["namespace"] for r in specs],list(range(117,121)))
        self.assertEqual(len(s.validate_b08_co_manager_cases(list(reversed(self.records)))),4)
        inventory=(s.b08_core_case_specification()+s.b08_catalogue_core_case_specification()+
            s.b08_membership_case_specification()+s.b08_project_case_specification()+specs)
        self.assertEqual(len(inventory),32)
        self.assertEqual(len({r["constraint"]["name"] for r in inventory}),28)
        self.assertEqual({category:sum(r["constraint"]["category"]==category for r in inventory)
            for category in ("PRIMARY_KEY","FOREIGN_KEY","CHECK","UNIQUE_CONSTRAINT")},
            dict(PRIMARY_KEY=8,FOREIGN_KEY=11,CHECK=11,UNIQUE_CONSTRAINT=2))
        for record,(ns,_,category,name,columns,target,line,ml,count) in zip(self.records,self.MATRIX):
            source=dict(orm=dict(file="app/infrastructure/sql/project_manager_models.py",
                blob=self.SOURCES["project_manager_models.py"],line=line),
                naming=dict(file="app/infrastructure/sql/base.py",blob=self.SOURCES["base.py"],line=10),
                migration=dict(file=self.MIGRATION,blob=self.MIGRATION_BLOB,line=ml,mssql_name_finalized=True,
                    mssql_rendered_constraint_name=name,mssql_rendering_authority="OFFLINE_MIGRATION_DDL",
                    environment=dict(file="migrations/env.py",blob=self.ENV_BLOB,line=23)))
            if target:
                file,target_line=self.TARGETS[target]
                source["target"]=dict(file="app/infrastructure/sql/"+file,blob=self.SOURCES[file],line=target_line)
            self.assertEqual(record["constraint"],dict(model="ProjectCoManager",table="project_co_managers",
                category=category,name=name,columns=list(columns),target=target,predicate=None,source=source))
            self.assertEqual(record["namespace"],ns)
            self.assertEqual(len(record["managed_slice"]["rows"]),count)
            self.assertEqual((record["fixture"],record["tier"],record["disposition"],record["physical_status"]),
                (None,None,"BLOCKED","NOT_RUN"))
            evidence=record["observations"]["evidence_references"]
            self.assertEqual([e["test_method"] for e in evidence],["test_r1a_07_actual_orm_metadata_inventory",
                "test_r1a_02_f01_nullable_and_owned_graph_edges","test_r1a_10_composite_and_logical_parent_views"])
            for e in evidence:
                self.assertEqual(e["source_blob"],"874c955132c90b3a8e19e466d40257000ae0ed47")
                self.assertEqual(e["correspondence"],"ANALOGOUS_BEHAVIOR_ONLY")
                self.assertIs(e["exact_case_executed"],False)
                self.assertEqual(e["execution"],dict(source_head="52f2c15cc93729e73ce4cb6fbfe4097e1d7f7025",
                    workflow_number=3319,run_id=46978489354,job_id=143812740273,attempt=1,outcome="PASS",
                    environment="ORM_METADATA" if e is evidence[0] else "OFFLINE"))
            self.assertEqual(s.canonical(record),s.canonical(s.compile_b08_co_manager_case(record["case_id"])))
        for bad in (self.records[:-1],self.records+[self.records[0]],self.records[:-1]+[self.records[0]]):
            with self.assertRaisesRegex(s.SafetyError,"B08_CO_MANAGER_CASE_INVENTORY"):
                s.validate_b08_co_manager_cases(bad)

    def test_v2b2b4b5_namespace_and_key_accounting(self):
        samples=set()
        for ns in range(117,121):
            for slot in list(range(1,100))+[999999999]:
                value=s._b08_core_uuid(ns,slot)
                self.assertEqual(value,self.uid(ns,slot))
                self.assertNotIn(value,samples)
                samples.add(value)
        self.assertEqual(len(samples),400)
        for ns,slot in ((True,1),(88,1),(121,1),(117.0,1),(117,True),(117,0),(117,1000000000),(117,1.0)):
            with self.assertRaisesRegex(s.SafetyError,"B08_CORE_NAMESPACE"):
                s._b08_core_uuid(ns,slot)
        starting=set(); combined=set(); scalars=set()
        for record in self.records:
            for row in record["managed_slice"]["rows"]:
                identity=row["identity"]
                key=(identity["model"],self.digest(identity["key"]))
                self.assertNotIn(key,starting)
                starting.add(key); combined.add(key)
                scalars.update(identity["key"].values())
            m=record["observations"]["inputs"]["hypothetical_mutation"]
            combined.add((m["model"],self.digest(m["attempted_primary_key"])))
            scalars.update(m["attempted_primary_key"].values())
            if m["missing_target"]:
                scalars.add(m["missing_target"]["value"])
        self.assertEqual((len(starting),len(combined),len(scalars)),(21,24,18))

    def test_v2b2b4b5_complete_images_and_graph(self):
        stamp="2030-01-01T00:00:00Z"
        for r in self.records:
            ns=r["namespace"]; uid=lambda slot:self.uid(ns,slot)
            prefix="Q869-B"+str(ns)
            expected={}
            def add(model,values,keys):
                identity=dict(model=model,key={c:values[c] for c in keys})
                refs=[dict(column=c,target_column="id",kind="PHYSICAL",identity=dict(model=parent,key=dict(id=values[c])))
                    for c,(parent,_) in self.FK.items()] if model=="ProjectCoManager" else []
                expected[self.digest(identity)]=dict(identity=identity,values=values,
                    alternate_keys=[dict(number=values["number"])] if model=="Project" else [],collision_keys=[],
                    references=refs,expected_row_digest=self.digest(dict(schema_version=3,model=model,values=values)))
            for slot in ([1,4] if ns in (117,120) else [1]):
                add("Project",dict(id=uid(slot),erp_external_id=None,number=prefix+"-P"+str(slot),
                    name=prefix+"-project"+str(slot),client=None,project_manager_external_id=None,
                    project_manager_name=None,project_manager_contact_id=None,operational_responsible_override_contact_id=None,
                    operational_responsible_override_version=1,co_managers_version=1,status="active",created_at=stamp,updated_at=stamp),["id"])
            for slot in ([2,5] if ns==117 else [2]):
                add("BusinessContact",dict(id=uid(slot),display_name=prefix+"-C"+str(slot),email=None,phone=None,
                    active=True,source="LOCAL",external_system=None,external_entity=None,external_id=None,version=1,
                    created_at=stamp,updated_at=stamp),["id"])
            add("AppUser",dict(id=uid(3),display_name=prefix+"-U3",email=None,active=True,issuer=None,subject=None,
                employee_external_id=None,erp_user_id=None,business_contact_id=None,roles_json="[]",created_at=stamp,updated_at=stamp),["id"])
            for p,c in ([(1,2),(4,2),(1,5)] if ns==117 else [(1,2)]):
                add("ProjectCoManager",dict(project_id=uid(p),business_contact_id=uid(c),created_at=stamp,
                    created_by_user_id=uid(3)),self.PK)
            start=r["managed_slice"]
            self.assertEqual({self.digest(row["identity"]):row for row in start["rows"]},expected)
            order=start["setup_order"]
            self.assertEqual(order,[row["identity"] for row in start["rows"]])
            self.assertEqual(start["cleanup_order"],list(reversed(order)))
            for row in start["rows"]:
                for ref in row["references"]:
                    self.assertLess(order.index(ref["identity"]),order.index(row["identity"]))
            self.assertEqual(start["resource_multiplicity"],[])
            self.assertEqual(start["state_digest"],self.digest({k:v for k,v in start.items() if k!="state_digest"}))

    def test_v2b2b4b5_attempt_isolation_and_recovery(self):
        for r in self.records:
            ns=r["namespace"]; uid=lambda slot:self.uid(ns,slot); pk=ns==117
            obs=r["observations"]; m=obs["inputs"]["hypothetical_mutation"]; controls=obs["inputs"]["controls"]; e=obs["expectation"]
            missing_col={117:None,118:"project_id",119:"business_contact_id",120:"created_by_user_id"}[ns]
            expected=dict(project_id=uid(4 if ns==120 else 1),business_contact_id=uid(2),
                created_by_user_id=uid(3),created_at="2030-01-01T00:00:00Z")
            if missing_col:
                expected[missing_col]=uid(9)
            self.assertEqual(m["values"],expected)
            primary={c:expected[c] for c in self.PK}
            self.assertEqual(m["attempted_primary_key"],primary)
            self.assertEqual(m["primary_key_columns"],list(self.PK))
            self.assertEqual(m["ordered_primary_key_values"],[primary[c] for c in self.PK])
            identities=r["managed_slice"]["setup_order"]
            self.assertEqual(dict(model="ProjectCoManager",key=primary) in identities,pk)
            refs=[]
            for col,(model,target) in self.FK.items():
                identity=dict(model=model,key=dict(id=expected[col]))
                self.assertEqual(identity in identities,col!=missing_col)
                if col!=missing_col:
                    refs.append(dict(column=col,target_column="id",kind="PHYSICAL",identity=identity,independent_validity_required=True))
            self.assertEqual(m["valid_attempt_references"],refs)
            self.assertEqual(m["missing_target"],None if pk else dict(column=missing_col,target=self.FK[missing_col][1],value=uid(9),
                absence_required=True,independent_before_attempt=True,independent_after_rollback=True,no_namespace_inference=True))
            self.assertEqual(controls["sharing_one_component_valid_keys"],[dict(project_id=uid(4),business_contact_id=uid(2)),
                dict(project_id=uid(1),business_contact_id=uid(5))] if pk else [])
            self.assertIs(controls["individual_component_unique"],False)
            self.assertEqual(controls["contact_project_index"],dict(name="ix_project_co_managers_contact_project",
                columns=["business_contact_id","project_id"],unique=False,constraint_authority=False))
            self.assertEqual(m["conflicting_primary_key"],primary if pk else None)
            self.assertEqual(e["conflicting_primary_key"],primary if pk else None)
            self.assertEqual(e["absent_attempted_primary_key"],None if pk else primary)
            self.assertEqual((e["independent_anchor_unchanged_required"],e["independent_absence_required"]),(pk,not pk))
            self.assertEqual(e["preserved_starting_row_digests"],[row["expected_row_digest"] for row in r["managed_slice"]["rows"]])
            self.assertEqual(e["pre_attempt_verification"]["exact_deployed_constraint"],dict(dialect="mssql",
                table="project_co_managers",name=r["constraint"]["name"],columns=r["constraint"]["columns"],target=r["constraint"]["target"],
                predicate=None,independent_verification_required=True,verified=False,mismatch_or_unknown="STOP_RETAIN_RECOVERY_OBLIGATIONS"))
            self.assertEqual(m["attempts_per_transaction"],1)
            self.assertIsNone(m["grant"])
            for key in ("owned","executable","actual_execution"):
                self.assertIs(m[key],False)
            for key in ("commit_allowed","actual_rollback_verified","actual_preservation_verified","automatic_retry","fallback",
                        "destructive_recovery","constraint_disabling_allowed","physical_ownership","deployed_constraint_binding_verified","operational_authority"):
                self.assertIs(e[key],False)
            for key in ("rollback_required","mssql_rejection_required","actual_engine_constraint_identity_required",
                        "independent_starting_rows_unchanged_required","independent_nonfixture_preservation_required"):
                self.assertIs(e[key],True)
            self.assertEqual(e["wrong_constraint_or_unexpected_success"],"STOP_AND_ROLLBACK")
            self.assertEqual(e["uncertain_disposition"],"STOP_RETAIN_RECOVERY_OBLIGATIONS")
            self.assertEqual(obs["input_digest"],self.digest(obs["inputs"]))
            self.assertEqual(obs["expectation_digest"],self.digest(e))

    def test_v2b2b4b5_rehashed_semantic_negatives(self):
        def reject(record,change):
            wrong=copy.deepcopy(record); change(wrong)
            start=wrong["managed_slice"]
            start["state_digest"]=self.digest({k:v for k,v in start.items() if k!="state_digest"})
            obs=wrong["observations"]
            obs["input_digest"]=self.digest(obs["inputs"]); obs["expectation_digest"]=self.digest(obs["expectation"])
            with self.assertRaisesRegex(s.SafetyError,"B08_CO_MANAGER_CASE_MISMATCH"):
                s.validate_b08_co_manager_case(wrong)
        def m(r): return r["observations"]["inputs"]["hypothetical_mutation"]
        def c(r): return r["observations"]["inputs"]["controls"]
        def e(r): return r["observations"]["expectation"]
        for record in self.records:
            for change in (lambda r:m(r)["primary_key_columns"].reverse(),lambda r:m(r)["ordered_primary_key_values"].reverse(),
                lambda r:m(r)["attempted_primary_key"].pop("business_contact_id"),lambda r:c(r).update(individual_component_unique=True),
                lambda r:c(r)["contact_project_index"].update(unique=True,constraint_authority=True),
                lambda r:m(r)["values"].update(created_by_user_id=m(r)["values"]["business_contact_id"]),
                lambda r:m(r)["valid_attempt_references"][0]["identity"]["key"].update(id=self.uid(r["namespace"],99)),
                lambda r:e(r)["pre_attempt_verification"]["exact_deployed_constraint"].update(verified=True),
                lambda r:e(r)["pre_attempt_verification"]["exact_deployed_constraint"].update(name="ix_project_co_managers_contact_project"),
                lambda r:e(r).update(rollback_required=False),lambda r:e(r).update(commit_allowed=True),
                lambda r:e(r).update(wrong_constraint_or_unexpected_success="CONTINUE"),
                lambda r:e(r).update(uncertain_disposition="CONTINUE"),lambda r:e(r).update(automatic_retry=True),
                lambda r:e(r).update(independent_nonfixture_preservation_required=False),
                lambda r:e(r)["independent_verification"].update(cleanup_and_recovery_disposition_must_be_verified=False),
                lambda r:m(r).update(executable=True),lambda r:r.update(tier="T1"),lambda r:r.update(fixture={})):
                reject(record,change)
        reject(self.records[0],lambda r:r["constraint"]["columns"].reverse())
        reject(self.records[0],lambda r:c(r).update(sharing_one_component_valid_keys=[]))
        reject(self.records[0],lambda r:e(r).update(independent_absence_required=True,independent_anchor_unchanged_required=False))
        for record in self.records[1:]:
            reject(record,lambda r:r["constraint"].update(target="resources.id"))
            reject(record,lambda r:m(r)["missing_target"].update(column="created_at"))
            reject(record,lambda r:m(r)["missing_target"].update(value=self.uid(r["namespace"],3)))
            reject(record,lambda r:e(r).update(independent_absence_required=False,independent_anchor_unchanged_required=True))

    def test_v2b2b4b5_actual_orm_and_offline_migration(self):
        from app.infrastructure.sql import Base
        from sqlalchemy import ForeignKeyConstraint, PrimaryKeyConstraint, UniqueConstraint
        root=Path(s.__file__).resolve().parents[1]
        for file,sha in self.SOURCES.items():
            self.assertEqual(self.blob((root/"app/infrastructure/sql"/file).read_bytes()),sha)
        self.assertEqual(self.blob((root/self.MIGRATION).read_bytes()),self.MIGRATION_BLOB)
        self.assertEqual(self.blob((root/"migrations/env.py").read_bytes()),self.ENV_BLOB)
        self.assertEqual(Base.metadata.naming_convention["pk"],"pk_%(table_name)s")
        self.assertEqual(Base.metadata.naming_convention["fk"],"fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s")
        table=Base.metadata.tables["project_co_managers"]
        self.assertEqual(list(table.columns.keys()),["project_id","business_contact_id","created_at","created_by_user_id"])
        self.assertTrue(all(not col.nullable for col in table.columns))
        self.assertIsNotNone(table.c.created_at.server_default)
        self.assertIsInstance(table.primary_key,PrimaryKeyConstraint)
        self.assertEqual((table.primary_key.name,tuple(table.primary_key.columns.keys())),(self.MATRIX[0][3],self.PK))
        self.assertEqual({(con.name,tuple(con.columns.keys()),tuple(f.target_fullname for f in con.elements))
            for con in table.constraints if isinstance(con,ForeignKeyConstraint)},
            {(name,columns,(target,)) for _,_,_,name,columns,target,_,_,_ in self.MATRIX[1:]})
        self.assertEqual(len(table.constraints),4)
        self.assertFalse(any(isinstance(con,UniqueConstraint) for con in table.constraints))
        index,=table.indexes
        self.assertEqual((index.name,tuple(index.columns.keys()),index.unique),("ix_project_co_managers_contact_project",
            ("business_contact_id","project_id"),False))
        result=subprocess.run([sys.executable,"-m","alembic","upgrade","0006_asset_requirement_origins:0007_project_co_managers","--sql"],
            cwd=root,env=dict(os.environ,RESOURCEPLANNER_DATABASE_URL="mssql+pyodbc://"),
            capture_output=True,text=True,timeout=90,check=True)
        sql=result.stdout
        table_sql=sql.split("CREATE TABLE project_co_managers (",1)[1].split(");",1)[0]
        normalized=" ".join(table_sql.split())
        for line in ("project_id VARCHAR(36) NOT NULL","business_contact_id VARCHAR(36) NOT NULL",
                     "created_at DATETIMEOFFSET NOT NULL DEFAULT CURRENT_TIMESTAMP","created_by_user_id VARCHAR(36) NOT NULL"):
            self.assertIn(line,normalized)
        self.assertEqual(normalized.count("CONSTRAINT "),4)
        self.assertIn("CONSTRAINT pk_project_co_managers PRIMARY KEY (project_id, business_contact_id)",normalized)
        for _,_,_,name,columns,target,_,_,_ in self.MATRIX[1:]:
            dest,col=target.split(".")
            self.assertIn("CONSTRAINT "+name+" FOREIGN KEY("+columns[0]+") REFERENCES "+dest+" ("+col+")",normalized)
        self.assertNotIn("UNIQUE",normalized)
        self.assertIn("CREATE INDEX ix_project_co_managers_contact_project ON project_co_managers (business_contact_id, project_id);",sql)
        for record in self.records:
            name=record["constraint"]["name"]
            self.assertIn("CONSTRAINT "+name+" ",normalized)
            self.assertEqual(record["constraint"]["source"]["migration"]["mssql_rendered_constraint_name"],name)

    def test_v2b2b4b5_preserve_119_records_and_predecessor_source(self):
        source=Path(s.__file__).read_bytes()
        parent=source[:365928]
        self.assertEqual(len(parent),365928)
        self.assertEqual(self.blob(parent),"6dcfd9c9b8f7bc3e34bdfcb4b47c6ac1cbc74ed0")
        test_parent,marker,_=Path(__file__).read_bytes().partition(b"\n\n# C1b.2a-V2b.2b.4b.5: independently fixed ProjectCoManager expectations.")
        self.assertTrue(marker)
        correction=(
            b'        def verified_historical_prefix(raw):\n'
            b'            prefix=raw[:365928]\n'
            b'            self.assertEqual(len(prefix),365928)\n'
            b'            self.assertEqual(self.blob(prefix),"6dcfd9c9b8f7bc3e34bdfcb4b47c6ac1cbc74ed0")\n'
            b'            return prefix\n'
            b'\n'
            b'        complete_source=Path(s.__file__).read_bytes()\n'
            b'        source=verified_historical_prefix(complete_source)\n'
            b'        self.assertEqual(verified_historical_prefix(complete_source+'
            br'b"\n# legitimate later additive source\n"'
            b'),source)\n'
            b'        with self.assertRaises(AssertionError):\n'
            b'            verified_historical_prefix(bytes([source[0]^1])+source[1:]+complete_source[len(source):])\n'
            b'        with self.assertRaises(AssertionError):\n'
            b'            verified_historical_prefix(source[:-1])\n'
        )
        original=b'        source=Path(s.__file__).read_bytes()\n'
        self.assertEqual(test_parent.count(correction),1)
        reconstructed=test_parent.replace(correction,original,1)+b'\n\nif __name__ == "__main__":\n    unittest.main()\n'
        self.assertEqual(self.blob(reconstructed),"874c955132c90b3a8e19e466d40257000ae0ed47")
        namespace={"__name__":"q869_4b5_parent","__file__":s.__file__}
        exec(compile(parent,"q869_4b5_parent","exec"),namespace)
        groups = (
            ("compile_c08_scenario_case", ("C08-B0899","C08-B0900","C08-B0901","C08-B1802","C08-S-GLOBAL-EMPTY","C08-S-MULTI-CLASS","C08-S-OUT-OF-WEEK"), ("2030-01-07",)),
            ("compile_b06_b11_scenario_case", [key for row in B06B11ScenarioCompilerTests.MATRIX.values() for key in row], ()),
            ("compile_b01_b03_b04_scenario_case", [f"{scenario}-{suffix}" for scenario,suffixes in ManagerPopulationBindingScenarioTests.MATRIX.items() for suffix in suffixes], ()),
            ("compile_b05_scenario_case", ["B05-"+row[1] for row in B05ScenarioCompilerTests.MATRIX+B05ScenarioCompilerTests.GATED], ()),
            ("compile_b02_positive_case", ["B02-"+row[1] for row in B02PositiveScenarioCompilerTests.CASES], ()),
            ("compile_b02_fault_case", ["B02-"+row[1] for row in B02FaultScenarioCompilerTests.MATRIX], ()),
            ("compile_b02_final_case", list(B02FinalScenarioCompilerTests.CASES), ()),
            ("compile_b07_case", ["B07-"+row[1] for row in B07ComparisonScenarioTests.MATRIX], ()),
            ("compile_b07_population_case", ["B07-"+row[1] for row in B07PopulationScenarioTests.MATRIX], ()),
            ("compile_b08_unique_case", ["B08-"+row[1] for row in B08UniqueScenarioTests.MATRIX], ()),
            ("compile_b08_core_case", ["B08-"+row[1] for row in B08CoreScenarioTests.MATRIX], ()),
            ("compile_b08_catalogue_core_case", ["B08-"+row[1] for row in B08CatalogueCoreScenarioTests.MATRIX], ()),
            ("compile_b08_membership_case", ["B08-"+row[1] for row in B08MembershipScenarioTests.MATRIX], ()),
            ("compile_b08_project_case", ["B08-"+row[1] for row in B08ProjectScenarioTests.MATRIX], ()))
        self.assertEqual(sum(len(keys) for _,keys,_ in groups),119)
        self.assertEqual(sum(len(keys) for _,keys,_ in groups)+len(self.records),123)
        new_keys=set()
        for record in self.records:
            for row in record["managed_slice"]["rows"]:
                new_keys.update(row["identity"]["key"].values())
            m=record["observations"]["inputs"]["hypothetical_mutation"]
            new_keys.update(m["attempted_primary_key"].values())
            if m["missing_target"]:
                new_keys.add(m["missing_target"]["value"])
        self.assertEqual(len(new_keys),18)
        for name,keys,args in groups:
            for key in keys:
                previous=s.canonical(namespace[name](key,*args))
                self.assertEqual(previous,s.canonical(getattr(s,name)(key,*args)))
                for value in new_keys:
                    self.assertNotIn(json.dumps(value).encode("ascii"),previous)

# C1b.2a-V2b.2b.4c.1: independently fixed TaskCatalogEntry expectations.
class B08TaskScenarioTests(unittest.TestCase):
    MATRIX = (
        (121,"TASK-CATALOG-PK","PRIMARY_KEY","pk_task_catalog_items",("id",),None,None,101,471,6,6,6),
        (122,"TASK-CATALOG-PROJECT-CODE","UNIQUE_CONSTRAINT","uq_task_catalog_items_project_code",("project_number","task_code"),None,None,80,472,9,10,10),
        (123,"TASK-CATALOG-ERP-TASK-ID","UNIQUE_INDEX","ux_task_catalog_items_erp_task_id_not_null",("erp_task_id",),None,"erp_task_id IS NOT NULL",92,487,0,0,0),
        (124,"TASK-CATALOG-OPERATIONAL-CONTACT-FK","FOREIGN_KEY","fk_task_catalog_items_operational_responsible_contact_id_business_contacts",("operational_responsible_contact_id",),"business_contacts.id",None,117,470,7,8,9),
        (125,"TASK-CATALOG-COORDINATOR-CONTACT-FK","FOREIGN_KEY","fk_task_catalog_items_coordinator_contact_id_business_contacts",("coordinator_contact_id",),"business_contacts.id",None,120,469,7,8,9),
        (126,"TASK-CATALOG-PREFERRED-RESOURCE-FK","FOREIGN_KEY","fk_task_catalog_items_preferred_resource_id_resources",("preferred_resource_id",),"resources.id",None,149,71,7,8,9),
        (127,"TASK-CATALOG-PREFERRED-RESOURCE-VERSION","CHECK","ck_task_catalog_items_preferred_resource_version_positive",("preferred_resource_version",),None,"preferred_resource_version >= 1",76,78,7,8,8),
    )
    FKS = {"operational_responsible_contact_id":("BusinessContact","id","PHYSICAL"),
           "coordinator_contact_id":("BusinessContact","id","PHYSICAL"),
           "preferred_resource_id":("Resource","id","PHYSICAL")}
    LOGICAL = {"project_number":("Project","number","LOGICAL"),
               "resource_class_code":("ResourceClassConfig","code","LOGICAL")}
    NONNULL = {"id","project_number","task_code","label","status","active","preferred_resource_version","created_at","updated_at"}
    NULLABLE = set("billing_rule allocation_rule completion_percent erp_created_at branch approver_name operational_responsible_contact_id coordinator_contact_id cv_enabled time_entry_enabled expenses_enabled erp_task_id account_group cost_code inventory_id budget_amount_cad budget_actual_cad erp_budget_last_success_at budget_diagnostic workforce_eligible resource_class_code average_hourly_cost_cad budget_hours workforce_diagnostics preferred_resource_id".split())
    BASELINE="migrations/versions/0001_v2_production_baseline.py"
    PREFERRED="migrations/versions/0017_task_preferred_resource.py"
    FRESHNESS="migrations/versions/0016_task_erp_budget_freshness.py"
    SOURCES={"app/infrastructure/sql/models.py":"a0ec48d43d74cce84fa833df58d25e1f326d6dc3",
        "app/infrastructure/sql/base.py":"ca47b1c1702451b7518129860f41aaabd086f772",
        "app/infrastructure/sql/business_contact_models.py":"f9850b9dd6a9611d391c8a0fcf8ded72304fbe95",
        "app/infrastructure/sql/resource_class_models.py":"17c94f458f3e8a3e8722de41f1ba500789e0b86b",
        "migrations/env.py":"a06a207535a58bf0fbc990e3b6157562685017aa",
        BASELINE:"3c025e52863cb28c0a3f232f39f4ede4c12f0953",
        PREFERRED:"e0a994d7905dc0a8bbadf61a6b54eee423bb1e7b",
        FRESHNESS:"9a4e279e84bb0055e04befb5fc75e7dd9b93973f"}

    @staticmethod
    def uid(ns, slot):
        return f"8694b000-0000-4000-8000-{ns:03d}{slot:09d}"

    @staticmethod
    def blob(raw):
        import hashlib
        return hashlib.sha1(f"blob {len(raw)}\0".encode("ascii")+raw).hexdigest()

    @staticmethod
    def digest(value):
        import hashlib
        return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=True,allow_nan=False).encode("ascii")).hexdigest()

    @classmethod
    def setUpClass(cls):
        cls.keys=["B08-"+row[1] for row in cls.MATRIX]
        cls.records=[s.compile_b08_task_case(key) for key in cls.keys]
        cls.by_ns={r["namespace"]:r for r in cls.records}

    def test_v2b2b4c1_inventory_sources_and_history(self):
        self.assertEqual([r["case_id"] for r in s.b08_task_case_specification()],self.keys)
        self.assertEqual([r["case_id"] for r in s.validate_b08_task_cases(list(reversed(self.records)))],self.keys)
        for r,(ns,_,cat,name,cols,target,pred,line,ml,*_) in zip(self.records,self.MATRIX):
            c=r["constraint"]; source=c["source"]; mig=self.PREFERRED if ns>=126 else self.BASELINE
            self.assertEqual((r["namespace"],r["scenario"],r["sequence"],r["obligation_source"]),(ns,"B08",["S","REJECT","ROLLBACK","V"],"RUNBOOK_B08"))
            self.assertEqual((c["model"],c["table"],c["category"],c["name"],c["columns"],c["target"],c["predicate"]),("TaskCatalogEntry","task_catalog_items",cat,name,list(cols),target,pred))
            self.assertEqual(source["orm"],dict(file="app/infrastructure/sql/models.py",blob=self.SOURCES["app/infrastructure/sql/models.py"],line=line))
            self.assertEqual(source["migration"],dict(file=mig,blob=self.SOURCES[mig],line=ml,mssql_name_finalized=ns not in (122,123),mssql_rendered_constraint_name=name,mssql_rendering_authority="OFFLINE_MIGRATION_DDL",environment=dict(file="migrations/env.py",blob=self.SOURCES["migrations/env.py"],line=23)))
            self.assertEqual([(x["file"],x["blob"],x["line"]) for x in source["row_shape"]],[(self.BASELINE,self.SOURCES[self.BASELINE],437),(self.FRESHNESS,self.SOURCES[self.FRESHNESS],19),(self.PREFERRED,self.SOURCES[self.PREFERRED],57)])
            self.assertEqual({k:(v["model"],v["target_column"],v["kind"]) for k,v in source["logical_targets"].items()},self.LOGICAL)
            if target:
                file="app/infrastructure/sql/business_contact_models.py" if ns<126 else "app/infrastructure/sql/models.py"
                self.assertEqual(source["target"],dict(file=file,blob=self.SOURCES[file],line=46 if ns<126 else 268))
            else:
                self.assertNotIn("target",source)
            self.assertEqual(r["evidence_class"],"PROFILE_GATED" if ns==123 else "SCHEMA_COMPATIBLE_SYNTHETIC")
            self.assertEqual((r["fixture"],r["tier"],r["disposition"],r["physical_status"]),(None,None,"BLOCKED","NOT_RUN"))
            hist=r["observations"]["evidence_references"]
            self.assertEqual([h["test_method"] for h in hist],["test_r1a_07_actual_orm_metadata_inventory","test_c1a_task_catalogue_full_plan","test_r1a_10_composite_and_logical_parent_views"])
            for h in hist:
                self.assertEqual((h["test_class"],h["source_blob"],h["correspondence"],h["exact_case_executed"]),("QualificationSafetyTests","ef82ffe18573c26c52859eda39c11152c393d022","ANALOGOUS_BEHAVIOR_ONLY",False))
                self.assertEqual({k:v for k,v in h["execution"].items() if k!="environment"},dict(source_head="47f5b3e6f7d30be49645c5bf3453eb063908f860",workflow_number=3322,run_id=47137948977,job_id=144365272515,attempt=1,outcome="PASS"))

    def test_v2b2b4c1_namespace_and_key_accounting(self):
        seen=set()
        for ns in range(121,128):
            for slot in range(1,101):
                value=s._b08_task_uuid(ns,slot)
                self.assertEqual(value,self.uid(ns,slot)); self.assertNotIn(value,seen); seen.add(value)
            self.assertEqual(s._b08_task_uuid(ns,999999999),self.uid(ns,999999999))
        for ns,slot in ((120,1),(128,1),(True,1),(121.0,1),("121",1),(121,0),(121,-1),(121,1000000000),(121,True),(121,1.0),(121,"1")):
            with self.assertRaises(s.SafetyError): s._b08_task_uuid(ns,slot)
        all_rows,all_scalars,all_text=set(),set(),set(); total=attempts=0
        for r,(*_,count,identities,scalars) in zip(self.records,self.MATRIX):
            sl=r["managed_slice"]; m=r["observations"]["inputs"]["hypothetical_mutation"]
            if count==0:
                self.assertIsNone(sl); self.assertFalse(m["complete_values"]); continue
            self.assertEqual(len(sl["rows"]),count); total+=count; attempts+=1
            keys={self.digest(row["identity"]) for row in sl["rows"]}
            keys.add(self.digest(dict(model="TaskCatalogEntry",key=m["attempted_primary_key"])))
            scalar={v for row in sl["rows"] for v in row["identity"]["key"].values()}
            scalar.update(m["attempted_primary_key"].values())
            if m["missing_target"]: scalar.add(m["missing_target"]["value"])
            self.assertEqual((len(keys),len(scalar)),(identities,scalars))
            self.assertTrue(all_rows.isdisjoint(keys)); self.assertTrue(all_scalars.isdisjoint(scalar))
            text_keys={v for row in sl["rows"] for k,v in row["values"].items() if k in ("number","project_number","task_code")}
            text_keys.update(m["values"][k] for k in ("project_number","task_code"))
            self.assertTrue(all(v.startswith(f'Q869-B{r["namespace"]:03d}-') for v in text_keys))
            self.assertTrue(all_text.isdisjoint(text_keys)); all_text.update(text_keys)
            all_rows.update(keys); all_scalars.update(scalar)
        self.assertEqual(len(all_text),23)
        self.assertEqual((total,attempts,len(all_rows),len(all_scalars)),(43,6,48,51))
        gated=self.by_ns[123]["observations"]["inputs"]
        g=gated["controls"]["gated_controls"]
        self.assertEqual({g["anchor"]["id"],g["distinct"]["id"],*(x["id"] for x in g["null_pair"]),gated["hypothetical_mutation"]["values"]["id"]},{self.uid(123,k) for k in (6,7,8,9,10)})
        self.assertTrue(all_scalars.isdisjoint({self.uid(123,k) for k in (6,7,8,9,10)}))
        gated_text={v for row in [g["anchor"],g["distinct"],*g["null_pair"],gated["hypothetical_mutation"]["values"]] for k,v in row.items() if k in ("project_number","task_code","erp_task_id") and v is not None}
        self.assertEqual(len(gated_text),8); self.assertTrue(all_text.isdisjoint(gated_text))

    def test_v2b2b4c1_complete_images_and_graph(self):
        self.assertEqual(s.relationship_targets("TaskCatalogEntry"),dict(self.FKS,**self.LOGICAL))
        for r in self.records:
            sl=r["managed_slice"]
            if sl is None: continue
            o=r["observations"]; rows=sl["rows"]; graph,order,collisions=s.reconcile_managed_graph(rows)
            self.assertFalse(collisions); self.assertEqual([graph[k][2]["identity"] for k in order],sl["setup_order"])
            self.assertEqual(sl["cleanup_order"],list(reversed(sl["setup_order"])))
            self.assertEqual(sl["state_digest"],self.digest({k:v for k,v in sl.items() if k!="state_digest"}))
            self.assertEqual(o["input_digest"],self.digest(o["inputs"])); self.assertEqual(o["expectation_digest"],self.digest(o["expectation"]))
            by_id={self.digest(row["identity"]):row for row in rows}
            positions={self.digest(key):i for i,key in enumerate(sl["setup_order"])}
            for row in rows:
                model=row["identity"]["model"]; values=row["values"]
                self.assertEqual(s.normalize_managed_values(model,values),values)
                self.assertEqual(row["expected_row_digest"],self.digest(dict(schema_version=3,model=model,values=values)))
                s.validate_model_profile(model,values,lambda *_:self.fail("unexpected profile lookup"),scenarios=("B08",))
                if model=="TaskCatalogEntry":
                    self.assertEqual(set(values),self.NONNULL|self.NULLABLE)
                    self.assertTrue(all(values[k] is not None for k in self.NONNULL)); self.assertIsNone(values["erp_task_id"]); self.assertIsNone(values["erp_budget_last_success_at"])
                    self.assertEqual(row["alternate_keys"],[dict(project_number=values["project_number"],task_code=values["task_code"])])
                    self.assertEqual({ref["column"] for ref in row["references"]},{k for k in self.FKS|self.LOGICAL if values[k] is not None})
                    for ref in row["references"]:
                        self.assertEqual((ref["identity"]["model"],ref["target_column"],ref["kind"]),(self.FKS|self.LOGICAL)[ref["column"]])
                for ref in row["references"]:
                    parent=by_id[self.digest(ref["identity"])]; self.assertEqual(values[ref["column"]],parent["values"][ref["target_column"]]); self.assertLess(positions[self.digest(ref["identity"])],positions[self.digest(row["identity"])])
            self.assertEqual(o["expectation"]["preserved_starting_row_digests"],[row["expected_row_digest"] for row in rows])

    def test_v2b2b4c1_primary_and_composite_alternate_key(self):
        for ns in (121,122):
            r=self.by_ns[ns]; sl=r["managed_slice"]; m=r["observations"]["inputs"]["hypothetical_mutation"]; e=r["observations"]["expectation"]
            tasks=[row["values"] for row in sl["rows"] if row["identity"]["model"]=="TaskCatalogEntry"]
            v=m["values"]; anchor=next(x for x in tasks if x["id"]==self.uid(ns,6))
            self.assertEqual(v["id"]==anchor["id"],ns==121)
            pair=lambda x:(x["project_number"],x["task_code"])
            self.assertEqual(sum(pair(x)==pair(v) for x in tasks),0 if ns==121 else 1)
            self.assertTrue(all(x["erp_task_id"] is None for x in tasks+[v]))
            if ns==121:
                self.assertEqual(m["conflicting_primary_key"],{"id":anchor["id"]}); self.assertIsNone(e["absent_attempted_primary_key"]); self.assertTrue(e["independent_anchor_unchanged_required"])
            else:
                self.assertEqual(len(tasks),3); self.assertEqual(sum(x["task_code"]==anchor["task_code"] for x in tasks),2); self.assertEqual(sum(x["project_number"]==anchor["project_number"] for x in tasks),2)
                self.assertEqual(m["conflicting_unique_key"],dict(project_number=anchor["project_number"],task_code=anchor["task_code"])); self.assertEqual(m["conflicting_unique_anchor"],dict(model="TaskCatalogEntry",key={"id":anchor["id"]})); self.assertTrue(e["independent_unique_anchor_unchanged_required"]); self.assertEqual(e["absent_attempted_primary_key"],{"id":v["id"]})
            self.assertFalse(r["observations"]["inputs"]["controls"]["alternate_key"]["individual_component_unique"])

    def test_v2b2b4c1_independent_nullable_foreign_keys(self):
        for ns,col in ((124,"operational_responsible_contact_id"),(125,"coordinator_contact_id"),(126,"preferred_resource_id")):
            r=self.by_ns[ns]; rows=r["managed_slice"]["rows"]; o=r["observations"]; m=o["inputs"]["hypothetical_mutation"]; v=m["values"]; missing=m["missing_target"]
            self.assertEqual(missing,dict(column=col,target=r["constraint"]["target"],value=self.uid(ns,19),absence_required=True,independent_before_attempt=True,independent_after_rollback=True,no_namespace_inference=True))
            self.assertEqual(v[col],self.uid(ns,19)); self.assertFalse(any(self.uid(ns,19) in row["identity"]["key"].values() for row in rows))
            self.assertEqual({x["column"] for x in m["valid_attempt_references"]},set(self.FKS|self.LOGICAL)-{col})
            self.assertEqual({x["column"]:x["kind"] for x in m["valid_attempt_references"]},{k:t[2] for k,t in (self.FKS|self.LOGICAL).items() if k!=col})
            self.assertTrue(all(x["independent_validity_required"] for x in m["valid_attempt_references"]))
            tasks=[row["values"] for row in rows if row["identity"]["model"]=="TaskCatalogEntry"]
            self.assertEqual(sum(x[col] is None for x in tasks),1)
            self.assertTrue(all(x[k] is not None for x in tasks for k in self.FKS if k!=col)); self.assertEqual(v["preferred_resource_version"],1)
            self.assertNotIn(v["id"],{x["id"] for x in tasks}); self.assertNotIn((v["project_number"],v["task_code"]),{(x["project_number"],x["task_code"]) for x in tasks})
            self.assertEqual(o["inputs"]["controls"]["permitted_null"],{col:None}); self.assertTrue(o["expectation"]["independent_verification"]["missing_target_still_absent_required"])

    def test_v2b2b4c1_check_and_filtered_profile_gate(self):
        r=self.by_ns[127]; o=r["observations"]; m=o["inputs"]["hypothetical_mutation"]; v=m["values"]
        self.assertEqual(v["preferred_resource_version"],0); self.assertEqual(r["constraint"]["predicate"],"preferred_resource_version >= 1")
        self.assertEqual({row["values"]["preferred_resource_version"] for row in r["managed_slice"]["rows"] if row["identity"]["model"]=="TaskCatalogEntry"},{1,2})
        self.assertEqual(o["inputs"]["controls"]["version"],dict(valid=1,invalid=0,equivalent_false=[-1],null=dict(value=None,predicate_expected="UNKNOWN",column_nullable=False,obligation="DISTINCT_NOT_NULL",standalone_case=False),actual_execution=False))
        s.normalize_managed_values("TaskCatalogEntry",v)
        with self.assertRaisesRegex(s.SafetyError,"INVALID_VERSION"): s.validate_model_profile("TaskCatalogEntry",v,None,scenarios=("B08",))
        with self.assertRaisesRegex(s.SafetyError,"REQUIRED_VALUE"): s.normalize_managed_values("TaskCatalogEntry",dict(v,preferred_resource_version=None))
        r=self.by_ns[123]; c=r["constraint"]; o=r["observations"]; inputs=o["inputs"]; m=inputs["hypothetical_mutation"]; g=inputs["controls"]["gated_controls"]
        self.assertIsNone(r["managed_slice"]); self.assertEqual(r["evidence_class"],"PROFILE_GATED")
        self.assertEqual((c["unique"],c["sqlite_where"],c["mssql_where"],c["null_rule"]),(True,"erp_task_id IS NOT NULL","erp_task_id IS NOT NULL","FILTERED_MULTIPLE_NULLS"))
        self.assertEqual(m["values"]["erp_task_id"],g["anchor"]["erp_task_id"]); self.assertNotEqual(g["distinct"]["erp_task_id"],g["anchor"]["erp_task_id"])
        self.assertTrue(all(x["erp_task_id"] is None for x in g["null_pair"])); self.assertEqual(g["null_pair_expected"],dict(mssql="ALLOW",sqlite="ALLOW"))
        self.assertEqual(len({(x["project_number"],x["task_code"]) for x in [g["anchor"],g["distinct"],*g["null_pair"],m["values"]]}),5)
        self.assertFalse(g["managed"]); self.assertFalse(m["complete_values"]); self.assertFalse(o["expectation"]["independently_isolated_in_reviewed_slice"]); self.assertIsNone(o["expectation"]["preserved_starting_row_digests"])
        self.assertIn("TASK_ERP_TASK_ID_MUST_REMAIN_NULL_IN_REVIEWED_PROFILE",inputs["controls"]["prerequisites"]); self.assertIn("INDEPENDENT_ERP_LINKED_TASK_PROFILE_AND_PROVENANCE_AUTHORITY_REQUIRED",inputs["controls"]["prerequisites"])
        ordinary=next(row["values"] for row in self.by_ns[121]["managed_slice"]["rows"] if row["identity"]["model"]=="TaskCatalogEntry")
        with self.assertRaisesRegex(s.SafetyError,"UNSUPPORTED_VALUE"): s.validate_model_profile("TaskCatalogEntry",dict(ordinary,erp_task_id="Q869-B123-ERP-A"),None,scenarios=("B08",))
        controls=inputs["controls"]; filtered=controls["filtered_index"]
        anchor=dict(model="TaskCatalogEntry",key={"id":self.uid(123,6)})
        self.assertEqual((c["name"],c["columns"],c["predicate"]),("ux_task_catalog_items_erp_task_id_not_null",["erp_task_id"],"erp_task_id IS NOT NULL"))
        self.assertEqual(filtered,dict(name=c["name"],columns=["erp_task_id"],predicate="erp_task_id IS NOT NULL",
            null_rule="FILTERED_MULTIPLE_NULLS",deployed_comparison_verified=False,independent_nonconflict_required=False,
            intended_conflict=dict(exact_matching_row_count=1,designated_anchor=anchor,
                additional_matching_rows_absent_required=True,designated_anchor_ownership_required=True,
                independent_deployed_comparison_required=True,independent_collision_scope_verification_required=True)))
        described=[g["anchor"],g["distinct"],*g["null_pair"]]
        self.assertEqual([x for x in described if x["erp_task_id"]==m["values"]["erp_task_id"]],[g["anchor"]])
        self.assertEqual((g["anchor"]["id"],m["attempted_primary_key"],m["conflicting_unique_anchor"],m["conflicting_unique_key"]),
            (self.uid(123,6),{"id":self.uid(123,9)},anchor,{"erp_task_id":"Q869-B123-ERP-A"}))
        self.assertEqual(len({x["id"] for x in described+[m["values"]]}),5)
        self.assertIs(controls["independent_collision_and_comparison_required"],True)
        self.assertIs(controls["deployed_comparison_verified"],False); self.assertIs(controls["deployed_collision_verified"],False)
        p=o["expectation"]["pre_attempt_verification"]
        for field in ("deployed_comparison_and_constraint_binding_required","independent_collision_scope_verification_required","unique_anchor_ownership_required","attempted_primary_key_absence_required","competing_constraints_valid_required"):
            self.assertIs(p[field],True)
        self.assertEqual((r["fixture"],r["tier"],r["disposition"],r["physical_status"]),(None,None,"BLOCKED","NOT_RUN"))
        # Independently fixed rejected-R1 canonical record digests for the six unaffected cases.
        historical={121:"2702744b1c4206bf63fb5de2538376b788b2b3f531e6c2354a27267a2f93b508",
            122:"0263fbfef2ab27453c8fac7b766426b3eab89d6a2fdca2c7477f09c825dace41",
            124:"26922615c5d1cb6826b054ccf020404e9cbe942d04afc4884e23eca27fd6eb50",
            125:"e961231b85a6e36e0ddce63c77d4e9b3c8618b77d6e9529f1903a089b6ca5ec1",
            126:"d9a95f7df9d4103590d08396c3f968a2165541f965c4d82ef8e5909dc877205d",
            127:"387abed8a0626403e0fc8cc6fe2dcefe87f1aa884953fe3640acf5b917435e55"}
        for ns,expected in historical.items():
            other=self.by_ns[ns]; control=other["observations"]["inputs"]["controls"]["filtered_index"]
            self.assertIs(control["independent_nonconflict_required"],True); self.assertNotIn("intended_conflict",control)
            self.assertEqual(self.digest(other),expected)

    def test_v2b2b4c1_attempt_recovery_and_no_authority(self):
        for r in self.records:
            o=r["observations"]; m=o["inputs"]["hypothetical_mutation"]; e=o["expectation"]; p=e["pre_attempt_verification"]; v=e["independent_verification"]; c=r["constraint"]
            self.assertEqual((m["attempts_per_transaction"],m["owned"],m["executable"],m["grant"],m["actual_execution"]),(1,False,False,None,False))
            self.assertEqual(p["exact_deployed_constraint"],dict(dialect="mssql",table="task_catalog_items",name=c["name"],columns=c["columns"],target=c["target"],predicate=c["predicate"],independent_verification_required=True,verified=False,mismatch_or_unknown="STOP_RETAIN_RECOVERY_OBLIGATIONS"))
            for key in ("deployed_comparison_and_constraint_binding_required","competing_constraints_valid_required","independent_collision_scope_verification_required","no_namespace_inference","valid_attempt_references_independently_verified_required"): self.assertIs(p[key],True)
            controls=o["inputs"]["controls"]; self.assertTrue(controls["independent_collision_and_comparison_required"]); self.assertFalse(controls["deployed_comparison_verified"]); self.assertFalse(controls["deployed_collision_verified"])
            for key in ("rollback_required","isolation_required","actual_engine_constraint_identity_required","independent_starting_rows_unchanged_required","independent_nonfixture_preservation_required"): self.assertIs(e[key],True)
            for key in ("commit_allowed","actual_rollback_verified","actual_preservation_verified","automatic_retry","fallback","destructive_recovery","constraint_disabling_allowed","physical_ownership","deployed_constraint_binding_verified","operational_authority"): self.assertIs(e[key],False)
            for key in ("after_transaction_rollback","separate_observation","no_additional_attempted_effects","complete_conflict_and_incoming_reference_scope_required","nonfixture_primary_keys_and_row_digests_unchanged","no_nonfixture_mutation_or_claim","verify_before_owned_cleanup","cleanup_and_recovery_disposition_must_be_verified"): self.assertIs(v[key],True)
            self.assertEqual(e["wrong_constraint_or_unexpected_success"],"STOP_AND_ROLLBACK"); self.assertEqual(e["uncertain_disposition"],"STOP_RETAIN_RECOVERY_OBLIGATIONS")
            self.assertEqual((e["engine_result"],e["error_number"],e["error_message"],e["transaction_result"]),(None,None,None,None))

    def reject(self, r):
        o=r["observations"]; sl=r["managed_slice"]
        if sl is not None:
            sl["state_digest"]=self.digest({k:v for k,v in sl.items() if k!="state_digest"})
            o["expectation"]["preserved_starting_row_digests"]=[row["expected_row_digest"] for row in sl["rows"]]
        o["input_digest"]=self.digest(o["inputs"]); o["expectation_digest"]=self.digest(o["expectation"])
        with self.assertRaises(s.SafetyError): s.validate_b08_task_case(r)

    def test_v2b2b4c1_rehashed_semantic_negatives(self):
        for record in self.records:
            for field,value in (("rollback_required",False),("commit_allowed",True),("automatic_retry",True),("deployed_constraint_binding_verified",True),("physical_ownership",True),("independent_nonfixture_preservation_required",False)):
                wrong=copy.deepcopy(record); wrong["observations"]["expectation"][field]=value; self.reject(wrong)
            for field,value in (("verified",True),("name","wrong_constraint"),("mismatch_or_unknown","CONTINUE")):
                wrong=copy.deepcopy(record); wrong["observations"]["expectation"]["pre_attempt_verification"]["exact_deployed_constraint"][field]=value; self.reject(wrong)
            wrong=copy.deepcopy(record); wrong["observations"]["inputs"]["hypothetical_mutation"].update(executable=True,grant="T0"); self.reject(wrong)
        for ns in (124,125,126):
            wrong=copy.deepcopy(self.by_ns[ns]); o=wrong["observations"]; m=o["inputs"]["hypothetical_mutation"]; m["values"][m["missing_target"]["column"]]=None; self.reject(wrong)
            wrong=copy.deepcopy(self.by_ns[ns]); o=wrong["observations"]; m=o["inputs"]["hypothetical_mutation"]; m["values"]["project_number"]="Q869-unowned"; self.reject(wrong)
        wrong=copy.deepcopy(self.by_ns[121]); task=next(row for row in wrong["managed_slice"]["rows"] if row["identity"]["model"]=="TaskCatalogEntry"); wrong["observations"]["inputs"]["hypothetical_mutation"]["values"]["task_code"]=task["values"]["task_code"]; self.reject(wrong)
        wrong=copy.deepcopy(self.by_ns[122]); wrong["observations"]["inputs"]["controls"]["alternate_key"]["individual_component_unique"]=True; self.reject(wrong)
        wrong=copy.deepcopy(self.by_ns[123]); wrong["evidence_class"]="SCHEMA_COMPATIBLE_SYNTHETIC"; wrong["observations"]["inputs"]["controls"]["prerequisites"]=[]; self.reject(wrong)
        wrong=copy.deepcopy(self.by_ns[123]); wrong["constraint"]["mssql_where"]=None; wrong["constraint"]["null_rule"]="MSSQL_ONE_NULL_SQLITE_MULTIPLE_NULLS"; self.reject(wrong)
        wrong=copy.deepcopy(self.by_ns[127]); wrong["observations"]["inputs"]["hypothetical_mutation"]["values"]["preferred_resource_version"]=None; self.reject(wrong)
        wrong=copy.deepcopy(self.by_ns[127]); task=next(row for row in wrong["managed_slice"]["rows"] if row["identity"]["model"]=="TaskCatalogEntry"); task["values"]["label"]="Q869-altered"; task["expected_row_digest"]=self.digest(dict(schema_version=3,model="TaskCatalogEntry",values=task["values"])); self.reject(wrong)
        wrong=copy.deepcopy(self.by_ns[121]); task=next(row for row in wrong["managed_slice"]["rows"] if row["identity"]["model"]=="TaskCatalogEntry"); next(ref for ref in task["references"] if ref["column"]=="project_number")["kind"]="PHYSICAL"; self.reject(wrong)
        with self.assertRaises(s.SafetyError): s.reconcile_managed_graph(wrong["managed_slice"]["rows"])
        for inventory in (self.records[:-1],self.records+[self.records[0]],self.records+[dict(case_id="B08-UNAUTHORIZED")]):
            with self.assertRaises(s.SafetyError): s.validate_b08_task_cases(inventory)
        # Reconstruct the exact rejected R1 record, not just an arbitrary stale digest.
        wrong=copy.deepcopy(self.by_ns[123]); o=wrong["observations"]; f=o["inputs"]["controls"]["filtered_index"]
        del f["intended_conflict"]; f["independent_nonconflict_required"]=True
        o["input_digest"]=self.digest(o["inputs"])
        self.assertEqual(self.digest(wrong),"367222a3fa6b299c37b6a97766fa2c9ffda175ed7fbd696548158ad997c1df54")
        with self.assertRaisesRegex(s.SafetyError,"B08_TASK_CASE_MISMATCH"): s.validate_b08_task_case(wrong)
        for field,value in (("independent_nonconflict_required",True),("deployed_comparison_verified",True)):
            wrong=copy.deepcopy(self.by_ns[123]); wrong["observations"]["inputs"]["controls"]["filtered_index"][field]=value; self.reject(wrong)
        wrong=copy.deepcopy(self.by_ns[123]); del wrong["observations"]["inputs"]["controls"]["filtered_index"]["intended_conflict"]; self.reject(wrong)
        for field,value in (("exact_matching_row_count",0),("exact_matching_row_count",2),
                ("designated_anchor",dict(model="TaskCatalogEntry",key={"id":self.uid(123,7)})),
                ("additional_matching_rows_absent_required",False),("designated_anchor_ownership_required",False),
                ("independent_deployed_comparison_required",False),("independent_collision_scope_verification_required",False)):
            wrong=copy.deepcopy(self.by_ns[123]); wrong["observations"]["inputs"]["controls"]["filtered_index"]["intended_conflict"][field]=value; self.reject(wrong)
        for field,value in (("independent_collision_and_comparison_required",False),("deployed_comparison_verified",True),("deployed_collision_verified",True)):
            wrong=copy.deepcopy(self.by_ns[123]); wrong["observations"]["inputs"]["controls"][field]=value; self.reject(wrong)
        for ns in (121,122,124,125,126,127):
            wrong=copy.deepcopy(self.by_ns[ns]); f=wrong["observations"]["inputs"]["controls"]["filtered_index"]
            f.update(independent_nonconflict_required=False,intended_conflict=copy.deepcopy(self.by_ns[123]["observations"]["inputs"]["controls"]["filtered_index"]["intended_conflict"]))
            self.reject(wrong)

    def test_v2b2b4c1_actual_orm_and_offline_migration(self):
        from app.infrastructure.sql import Base
        from sqlalchemy import CheckConstraint,ForeignKeyConstraint,UniqueConstraint
        root=Path(s.__file__).resolve().parents[1]
        for path,sha in self.SOURCES.items(): self.assertEqual(self.blob((root/path).read_bytes()),sha)
        t=Base.metadata.tables["task_catalog_items"]
        self.assertEqual(set(t.columns.keys()),self.NONNULL|self.NULLABLE)
        self.assertEqual({col.name for col in t.columns if col.nullable},self.NULLABLE)
        self.assertEqual((t.primary_key.name,list(t.primary_key.columns.keys())),("pk_task_catalog_items",["id"]))
        self.assertEqual({(c.name,tuple(c.columns.keys())) for c in t.constraints if isinstance(c,UniqueConstraint)},{("uq_task_catalog_items_project_code",("project_number","task_code"))})
        self.assertEqual({(c.name,tuple(c.columns.keys()),tuple(f.target_fullname for f in c.elements)) for c in t.constraints if isinstance(c,ForeignKeyConstraint)},{(row[3],row[4],(row[5],)) for row in self.MATRIX[3:6]})
        self.assertEqual({(c.name,str(c.sqltext)) for c in t.constraints if isinstance(c,CheckConstraint)},{("ck_task_catalog_items_preferred_resource_version_positive","preferred_resource_version >= 1")})
        self.assertEqual(len(t.constraints),6)
        idx,=[i for i in t.indexes if i.unique]; self.assertEqual((idx.name,list(idx.columns.keys())),("ux_task_catalog_items_erp_task_id_not_null",["erp_task_id"]))
        self.assertEqual(str(idx.dialect_options["mssql"]["where"]),"erp_task_id IS NOT NULL"); self.assertEqual(str(idx.dialect_options["sqlite"]["where"]),"erp_task_id IS NOT NULL")
        self.assertEqual(str(t.c.preferred_resource_version.server_default.arg),"1")
        self.assertFalse(t.c.project_number.foreign_keys); self.assertFalse(t.c.resource_class_code.foreign_keys)
        self.assertTrue(Base.metadata.tables["projects"].c.number.unique); self.assertTrue(Base.metadata.tables["resource_class_configs"].c.code.primary_key)
        def render(revision):
            return subprocess.run([sys.executable,"-m","alembic","upgrade",revision,"--sql"],cwd=root,env=dict(os.environ,RESOURCEPLANNER_DATABASE_URL="mssql+pyodbc://"),capture_output=True,text=True,timeout=120,check=True).stdout
        first=render("v2_production_baseline"); later=render("0015_verification_executions:0017_task_preferred_resource")
        table=" ".join(first.split("CREATE TABLE task_catalog_items (",1)[1].split(");",1)[0].split())
        self.assertEqual(table.count("CONSTRAINT "),4)
        self.assertIn("CONSTRAINT pk_task_catalog_items PRIMARY KEY (id)",table); self.assertIn("CONSTRAINT uq_task_catalog_items_project_code UNIQUE (project_number, task_code)",table)
        for row in self.MATRIX[3:5]: self.assertIn("CONSTRAINT "+row[3]+" FOREIGN KEY("+row[4][0]+") REFERENCES business_contacts (id)",table)
        self.assertIn("CREATE UNIQUE INDEX ux_task_catalog_items_erp_task_id_not_null ON task_catalog_items (erp_task_id) WHERE erp_task_id IS NOT NULL",first)
        self.assertIn("CREATE INDEX ix_task_catalog_items_erp_task_id ON task_catalog_items (erp_task_id)",first)
        self.assertIn("ALTER TABLE task_catalog_items ADD erp_budget_last_success_at DATETIMEOFFSET NULL",later)
        self.assertIn("ALTER TABLE task_catalog_items ADD preferred_resource_id VARCHAR(36) NULL",later)
        self.assertIn("ALTER TABLE task_catalog_items ADD preferred_resource_version INTEGER NOT NULL DEFAULT 1",later)
        self.assertIn("CONSTRAINT fk_task_catalog_items_preferred_resource_id_resources FOREIGN KEY(preferred_resource_id) REFERENCES resources (id)",later)
        self.assertIn("CONSTRAINT ck_task_catalog_items_preferred_resource_version_positive CHECK (preferred_resource_version >= 1)",later)
        self.assertIn("CREATE INDEX ix_task_catalog_items_preferred_resource_id ON task_catalog_items (preferred_resource_id)",later)

    def test_v2b2b4c1_preserve_123_records_and_predecessor_source(self):
        source=Path(s.__file__).read_bytes(); parent=source[:379616]
        self.assertEqual(len(parent),379616); self.assertEqual(self.blob(parent),"d81d4454bcbfb4c568997ccf92aaa20a7b883955")
        test_parent,marker,_=Path(__file__).read_bytes().partition(b"\n# C1b.2a-V2b.2b.4c.1: independently fixed TaskCatalogEntry expectations.")
        self.assertTrue(marker)
        footer=b'\n\nif __name__ == "__main__":\n    unittest.main()\n'
        self.assertEqual(self.blob(test_parent+footer),"ef82ffe18573c26c52859eda39c11152c393d022")
        self.assertEqual(sum(line.startswith(b"    def test_") for line in test_parent.splitlines()),205)
        namespace={"__name__":"q869_4c1_parent","__file__":s.__file__}; exec(compile(parent,"q869_4c1_parent","exec"),namespace)
        groups = (
            ("compile_c08_scenario_case", ("C08-B0899","C08-B0900","C08-B0901","C08-B1802","C08-S-GLOBAL-EMPTY","C08-S-MULTI-CLASS","C08-S-OUT-OF-WEEK"), ("2030-01-07",)),
            ("compile_b06_b11_scenario_case", [key for row in B06B11ScenarioCompilerTests.MATRIX.values() for key in row], ()),
            ("compile_b01_b03_b04_scenario_case", [f"{scenario}-{suffix}" for scenario,suffixes in ManagerPopulationBindingScenarioTests.MATRIX.items() for suffix in suffixes], ()),
            ("compile_b05_scenario_case", ["B05-"+row[1] for row in B05ScenarioCompilerTests.MATRIX+B05ScenarioCompilerTests.GATED], ()),
            ("compile_b02_positive_case", ["B02-"+row[1] for row in B02PositiveScenarioCompilerTests.CASES], ()),
            ("compile_b02_fault_case", ["B02-"+row[1] for row in B02FaultScenarioCompilerTests.MATRIX], ()),
            ("compile_b02_final_case", list(B02FinalScenarioCompilerTests.CASES), ()),
            ("compile_b07_case", ["B07-"+row[1] for row in B07ComparisonScenarioTests.MATRIX], ()),
            ("compile_b07_population_case", ["B07-"+row[1] for row in B07PopulationScenarioTests.MATRIX], ()),
            ("compile_b08_unique_case", ["B08-"+row[1] for row in B08UniqueScenarioTests.MATRIX], ()),
            ("compile_b08_core_case", ["B08-"+row[1] for row in B08CoreScenarioTests.MATRIX], ()),
            ("compile_b08_catalogue_core_case", ["B08-"+row[1] for row in B08CatalogueCoreScenarioTests.MATRIX], ()),
            ("compile_b08_membership_case", ["B08-"+row[1] for row in B08MembershipScenarioTests.MATRIX], ()),
            ("compile_b08_project_case", ["B08-"+row[1] for row in B08ProjectScenarioTests.MATRIX], ()),
            ("compile_b08_co_manager_case", ["B08-"+row[1] for row in B08CoManagerScenarioTests.MATRIX], ()))
        self.assertEqual(sum(len(keys) for _,keys,_ in groups),123); self.assertEqual(sum(len(keys) for _,keys,_ in groups)+len(self.records),130)
        previous_keys={key for _,keys,_ in groups for key in keys}; self.assertEqual(len(previous_keys),123); self.assertTrue(previous_keys.isdisjoint(self.keys))
        new_keys=set()
        for r in self.records:
            sl=r["managed_slice"]; inputs=r["observations"]["inputs"]; m=inputs["hypothetical_mutation"]
            for row in [] if sl is None else sl["rows"]:
                new_keys.update(row["identity"]["key"].values())
                for key in ("number","project_number","task_code","resource_class_code","resource_class"):
                    if row["values"].get(key) is not None: new_keys.add(row["values"][key])
            new_keys.update(m["attempted_primary_key"].values()); new_keys.update(m["values"][k] for k in ("project_number","task_code"))
            if m["missing_target"]: new_keys.add(m["missing_target"]["value"])
            if sl is None:
                g=inputs["controls"]["gated_controls"]
                for values in [g["anchor"],g["distinct"],*g["null_pair"],m["values"]]: new_keys.update(v for v in values.values() if v is not None)
        for name,keys,args in groups:
            for key in keys:
                previous=s.canonical(namespace[name](key,*args)); self.assertEqual(previous,s.canonical(getattr(s,name)(key,*args)))
                for value in new_keys: self.assertNotIn(json.dumps(value).encode("ascii"),previous)


# C1b.2a-V2b.2b.4c.2: independently fixed AssetType expectations.
class B08AssetTypeScenarioTests(unittest.TestCase):
    MATRIX = ((128, "B08-ASSET-TYPE-PK", "PRIMARY_KEY", "pk_asset_types", "id", 19, 50),
              (129, "B08-ASSET-TYPE-CODE", "UNIQUE_CONSTRAINT", "uq_asset_types_code", "code", 17, 51))
    SOURCES = {"app/infrastructure/sql/asset_models.py": "f2ee70afc4191a0af0422011bfe2442dcf4bfc4e",
               "app/infrastructure/sql/base.py": "ca47b1c1702451b7518129860f41aaabd086f772",
               "migrations/versions/0001_v2_production_baseline.py": "3c025e52863cb28c0a3f232f39f4ede4c12f0953",
               "migrations/env.py": "a06a207535a58bf0fbc990e3b6157562685017aa"}
    INCOMING = {("asset_type_competencies", "asset_type_id", "asset_types.id", None),
                ("assets", "asset_type_id", "asset_types.id", None),
                ("request_lines", "asset_type_id", "asset_types.id", None),
                ("asset_requirements", "asset_type_id", "asset_types.id", None),
                ("approval_requirements", "asset_type_id", "asset_types.id", None),
                ("asset_type_approval_scope_mappings", "asset_type_id", "asset_types.id", None)}

    @staticmethod
    def uid(ns, slot):
        return f"8694b000-0000-4000-8000-{ns:03d}{slot:09d}"

    @staticmethod
    def digest(value):
        import hashlib
        return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")).hexdigest()

    @staticmethod
    def blob(raw):
        import hashlib
        return hashlib.sha1(f"blob {len(raw)}\0".encode("ascii") + raw).hexdigest()

    @classmethod
    def setUpClass(cls):
        cls.keys = [x[1] for x in cls.MATRIX]
        cls.records = [s.compile_b08_asset_type_case(key) for key in cls.keys]

    def test_v2b2b4c2_inventory_sources_history(self):
        self.assertEqual([r["case_id"] for r in s.b08_asset_type_case_specification()], self.keys)
        self.assertEqual([r["case_id"] for r in s.validate_b08_asset_type_cases(list(reversed(self.records)))], self.keys)
        for r, (ns, key, category, name, column, line, ml) in zip(self.records, self.MATRIX):
            self.assertEqual((r["namespace"], r["case_id"], r["scenario"], r["sequence"], r["obligation_source"]),
                (ns, key, "B08", ["S", "REJECT", "ROLLBACK", "V"], "RUNBOOK_B08"))
            self.assertEqual((r["fixture"], r["tier"], r["disposition"], r["physical_status"], r["evidence_class"]),
                (None, None, "BLOCKED", "NOT_RUN", "SCHEMA_COMPATIBLE_SYNTHETIC"))
            c = r["constraint"]
            self.assertEqual(tuple(c[k] for k in ("model", "table", "category", "name", "columns", "target", "predicate")),
                ("AssetType", "asset_types", category, name, [column], None, None))
            src = c["source"]
            for binding in (src["orm"], src["naming"], src["migration"], src["migration"]["environment"]):
                self.assertEqual(binding["blob"], self.SOURCES[binding["file"]])
            self.assertEqual((src["orm"]["line"], src["migration"]["line"], src["migration"]["mssql_rendered_constraint_name"], src["migration"]["mssql_name_finalized"]), (line, ml, name, ns == 128))
            history = r["observations"]["evidence_references"]
            self.assertEqual([v["test_method"] for v in history], ["test_c1a_asset_type_full_plan", "test_c1a_catalogue_incoming_fk_inventory", "test_r1a_07_actual_orm_metadata_inventory"])
            for i, v in enumerate(history):
                self.assertEqual(v["source_blob"], "99de5ecde4bb25c2b1a5e420554e91974cca564e")
                self.assertEqual(v["file"], "tests/test_869_sqlserver_qualification_safety.py")
                self.assertEqual(v["test_class"], "QualificationSafetyTests")
                self.assertEqual(v["correspondence"], "ANALOGOUS_BEHAVIOR_ONLY")
                self.assertIs(v["exact_case_executed"], False)
                self.assertEqual(v["execution"], dict(source_head="8cc169c8fd64369ceb808e1985e3a966318181b2", workflow_number=3327, run_id=47201466039, job_id=144594057855, attempt=1, outcome="PASS", environment="OFFLINE" if i == 0 else "ORM_METADATA"))

    def test_v2b2b4c2_namespace_and_accounting(self):
        for ns in (128, 129):
            for slot in (1, 2, 999999999): self.assertEqual(s._b08_asset_type_uuid(ns, slot), self.uid(ns, slot))
            for slot in (True, False, "1", 1.0, 1.5, 0, -1, 1000000000):
                with self.assertRaises(s.SafetyError): s._b08_asset_type_uuid(ns, slot)
        for ns in (True, False, "128", 128.0, 128.5, 0, -1, 127, 130, 1000):
            with self.assertRaises(s.SafetyError): s._b08_asset_type_uuid(ns, 1)
        ids, codes, labels = set(), set(), set()
        counts = []
        for r in self.records:
            rows = r["managed_slice"]["rows"]
            mutation = r["observations"]["inputs"]["hypothetical_mutation"]
            values = [row["values"] for row in rows] + [mutation["values"]]
            ri = {v["id"] for v in values}; rc = {v["code"] for v in values}; rl = {v["label"] for v in values}
            counts.append((len(rows), mutation["attempts_per_transaction"], len(ri), len(rc), len(rl)))
            self.assertFalse(ids & ri or codes & rc or labels & rl)
            ids.update(ri); codes.update(rc); labels.update(rl)
        self.assertEqual(counts, [(1, 1, 1, 2, 2), (1, 1, 2, 1, 2)])
        self.assertEqual((len(ids), len(codes), len(labels)), (3, 3, 4))

    def test_v2b2b4c2_complete_typed_images_and_graph(self):
        for i, r in enumerate(self.records):
            ns = 128 + i; prefix = f"Q869-B{ns}"
            sl = r["managed_slice"]; row, = sl["rows"]
            obs = r["observations"]; m = obs["inputs"]["hypothetical_mutation"]
            for slot, v in enumerate((row["values"], m["values"]), 1):
                expected = dict(id=self.uid(ns, slot if i else 1), code=f"{prefix}-A{1 if i else slot}",
                    label=f"{prefix}-type{slot}", category=(("VEHICLE", "EQUIPMENT"), ("TOOL", "WORKCENTER"))[i][slot-1],
                    occupancy_policy="EXCLUSIVE_DAY", qualification_policy="ANY_ASSIGNED_WORKFORCE", active=slot == 1,
                    metadata_json=None if slot == 1 else "{}", created_at="2030-01-01T00:00:00Z", updated_at="2030-01-01T00:00:00Z")
                self.assertEqual(v, expected); self.assertIs(type(v["active"]), bool)
                self.assertEqual(s.normalize_managed_values("AssetType", v), expected)
                s.validate_model_profile("AssetType", v, lambda *args: self.fail("Unexpected parent"), scenarios=("B08",))
            identity = dict(model="AssetType", key={"id": row["values"]["id"]})
            self.assertEqual(row["identity"], identity)
            self.assertEqual(row["alternate_keys"], [{"code": row["values"]["code"]}])
            self.assertEqual((row["references"], row["collision_keys"], sl["resource_multiplicity"]), ([], [], []))
            self.assertEqual(sl["setup_order"], [identity]); self.assertEqual(sl["cleanup_order"], [identity])
            for values, digest in ((row["values"], row["expected_row_digest"]), (m["values"], m["attempted_row_digest"])):
                self.assertEqual(digest, self.digest(dict(schema_version=3, model="AssetType", values=values)))
            self.assertEqual(sl["state_digest"], self.digest({k:v for k,v in sl.items() if k != "state_digest"}))
            self.assertEqual(obs["input_digest"], self.digest(obs["inputs"])); self.assertEqual(obs["expectation_digest"], self.digest(obs["expectation"]))
            graph, order, collisions = s.reconcile_managed_graph(sl["rows"])
            self.assertEqual((len(graph), len(order), collisions), (1, 1, {}))

    def test_v2b2b4c2_intended_and_competing_constraints(self):
        for r in self.records:
            pk = r["namespace"] == 128; row, = r["managed_slice"]["rows"]
            o = r["observations"]; c = o["inputs"]["controls"]; m = o["inputs"]["hypothetical_mutation"]; e = o["expectation"]
            self.assertEqual(m["attempted_primary_key"], {"id": m["values"]["id"]})
            for key, conflict, name, value in (("primary_key", pk, "pk_asset_types", {"id": m["values"]["id"]}), ("alternate_key", not pk, "uq_asset_types_code", {"code": m["values"]["code"]})):
                self.assertEqual(c[key], dict(constraint=name, key=value, role="INTENDED_CONFLICT" if conflict else "COMPETING_NONCONFLICT", exact_matching_row_count=int(conflict), designated_anchor=row["identity"] if conflict else None, designated_anchor_ownership_required=conflict, additional_matching_rows_absent_required=True, independent_deployed_comparison_required=True, independent_collision_scope_verification_required=True, deployed_comparison_verified=False, deployed_collision_verified=False))
            self.assertEqual(m["values"]["id"] == row["values"]["id"], pk)
            self.assertEqual(m["values"]["code"] == row["values"]["code"], not pk)
            self.assertEqual(m["conflicting_primary_key"], row["identity"]["key"] if pk else None)
            self.assertEqual(m["conflicting_unique_anchor"], None if pk else row["identity"])
            self.assertEqual(m["conflicting_unique_key"], None if pk else {"code": row["values"]["code"]})
            p = e["pre_attempt_verification"]
            self.assertIs(p["attempted_primary_key_absence_required"], not pk); self.assertIs(p["attempted_alternate_code_absence_required"], pk)
            for k in ("deployed_comparison_and_constraint_binding_required", "competing_constraints_valid_required", "independent_collision_scope_verification_required", "intended_anchor_ownership_required", "independent_incoming_reference_inventory_required", "no_namespace_inference"): self.assertIs(p[k], True)
            self.assertEqual(p["exact_deployed_constraint"], dict(dialect="mssql", table="asset_types", name=r["constraint"]["name"], columns=r["constraint"]["columns"], target=None, predicate=None, independent_verification_required=True, verified=False, mismatch_or_unknown="STOP_RETAIN_RECOVERY_OBLIGATIONS"))
            self.assertEqual({tuple(x) for x in c["incoming_references"]["source_inventory"]}, self.INCOMING)
            for k in ("independent_complete_deployed_inventory_required", "logical_consumers_included_required", "unexpected_children_stop_required", "no_deletion_authority"): self.assertIs(c["incoming_references"][k], True)

    def test_v2b2b4c2_rollback_preservation_and_no_authority(self):
        for r in self.records:
            pk = r["namespace"] == 128; row, = r["managed_slice"]["rows"]
            o = r["observations"]; m = o["inputs"]["hypothetical_mutation"]; e = o["expectation"]; v = e["independent_verification"]
            self.assertIs(e["independent_primary_key_absence_required"], not pk); self.assertIs(e["independent_alternate_code_absence_required"], pk)
            self.assertEqual(e["absent_attempted_primary_key"], None if pk else m["attempted_primary_key"])
            self.assertEqual(e["absent_attempted_alternate_code"], {"code": m["values"]["code"]} if pk else None)
            self.assertEqual(e["preserved_anchor"], row["identity"]); self.assertEqual(e["preserved_starting_row_digests"], [row["expected_row_digest"]])
            self.assertEqual((v["original_anchor_code"], v["original_anchor_digest"]), (row["values"]["code"], row["expected_row_digest"]))
            self.assertIs(v["attempted_primary_key_absent"], not pk); self.assertIs(v["attempted_alternate_code_absent"], pk)
            for k in ("after_transaction_rollback", "separate_observation", "original_anchor_present_and_unchanged", "complete_conflict_and_incoming_reference_scope_required", "no_additional_attempted_effects", "nonfixture_primary_keys_and_row_digests_unchanged", "no_nonfixture_mutation_or_claim", "verify_before_owned_cleanup", "cleanup_and_recovery_disposition_must_be_verified"): self.assertIs(v[k], True)
            for k in ("rollback_required", "independent_anchor_unchanged_required", "independent_starting_rows_unchanged_required", "independent_nonfixture_preservation_required", "actual_engine_constraint_identity_required"): self.assertIs(e[k], True)
            for k in ("commit_allowed", "actual_rollback_verified", "actual_preservation_verified", "automatic_retry", "fallback", "destructive_recovery", "constraint_disabling_allowed", "physical_ownership", "deployed_constraint_binding_verified", "operational_authority"): self.assertIs(e[k], False)
            self.assertEqual(e["wrong_constraint_or_unexpected_success"], "STOP_AND_ROLLBACK"); self.assertEqual(e["uncertain_disposition"], "STOP_RETAIN_RECOVERY_OBLIGATIONS")
            self.assertEqual(m["attempts_per_transaction"], 1); self.assertIs(m["complete_values"], True)
            for k in ("owned", "executable", "actual_execution"): self.assertIs(m[k], False)
            self.assertIsNone(m["grant"])

    def test_v2b2b4c2_rehashed_semantic_negatives(self):
        import copy
        for r in self.records:
            pk = r["namespace"] == 128; intended = "primary_key" if pk else "alternate_key"; other = "alternate_key" if pk else "primary_key"
            controls = ("observations", "inputs", "controls")
            expectation = ("observations", "expectation")
            mutation = ("observations", "inputs", "hypothetical_mutation")
            changes = [(controls+(intended,"role"),"COMPETING_NONCONFLICT"), (controls+(other,"role"),"INTENDED_CONFLICT"),
                (controls+(intended,"designated_anchor"),dict(model="AssetType",key={"id":self.uid(r["namespace"],9)})),
                (controls+(intended,"exact_matching_row_count"),0), (controls+(intended,"exact_matching_row_count"),2),
                (controls+(other,"exact_matching_row_count"),1), (controls+(intended,"additional_matching_rows_absent_required"),False),
                (controls+(other,"independent_deployed_comparison_required"),False), (controls+(other,"independent_collision_scope_verification_required"),False),
                (controls+(intended,"deployed_comparison_verified"),True), (controls+(other,"deployed_collision_verified"),True),
                (controls+("incoming_references","independent_complete_deployed_inventory_required"),False),
                (expectation+("pre_attempt_verification","attempted_primary_key_absence_required"),pk),
                (expectation+("pre_attempt_verification","attempted_alternate_code_absence_required"),not pk),
                (expectation+("pre_attempt_verification","exact_deployed_constraint","verified"),True),
                (expectation+("rollback_required",),False), (expectation+("commit_allowed",),True),
                (expectation+("independent_nonfixture_preservation_required",),False),
                (expectation+("independent_verification","original_anchor_present_and_unchanged"),False),
                (expectation+("independent_verification","separate_observation"),False),
                (expectation+("independent_verification","attempted_alternate_code_absent"),not pk),
                (expectation+("independent_verification","attempted_primary_key_absent"),pk),
                (expectation+("uncertain_disposition",),"RETRY"), (mutation+("executable",),True),
                (mutation+("values","category"),"UNSUPPORTED"), (mutation+("values","occupancy_policy"),"OTHER"),
                (mutation+("values","qualification_policy"),"OTHER"), (mutation+("values","metadata_json"),'{"x":1}'),
                (("managed_slice","rows",0,"values","category"),"UNSUPPORTED"), (("tier",),"T0")]
            for path, value in changes:
                bad = copy.deepcopy(r); node = bad
                for key in path[:-1]: node = node[key]
                node[path[-1]] = value
                sl = bad["managed_slice"]; row, = sl["rows"]; o = bad["observations"]; m = o["inputs"]["hypothetical_mutation"]
                row["expected_row_digest"] = self.digest(dict(schema_version=3,model="AssetType",values=row["values"]))
                sl["state_digest"] = self.digest({k:v for k,v in sl.items() if k != "state_digest"})
                m["attempted_row_digest"] = self.digest(dict(schema_version=3,model="AssetType",values=m["values"]))
                if path[:3] == ("managed_slice","rows",0):
                    o["expectation"]["preserved_starting_row_digests"] = [row["expected_row_digest"]]
                    o["expectation"]["independent_verification"]["original_anchor_digest"] = row["expected_row_digest"]
                o["input_digest"] = self.digest(o["inputs"]); o["expectation_digest"] = self.digest(o["expectation"])
                with self.subTest(case=r["case_id"],path=path,value=value), self.assertRaises(s.SafetyError): s.validate_b08_asset_type_case(bad)
        for inventory in (self.records[:-1], self.records+[self.records[0]], self.records+[dict(case_id="B08-UNAUTHORIZED")]):
            with self.assertRaises(s.SafetyError): s.validate_b08_asset_type_cases(inventory)

    def test_v2b2b4c2_actual_orm_and_offline_migration(self):
        from app.infrastructure.sql import Base
        from sqlalchemy import UniqueConstraint
        from sqlalchemy.dialects import mssql
        root = Path(s.__file__).resolve().parents[1]
        for path, sha in self.SOURCES.items(): self.assertEqual(self.blob((root/path).read_bytes()), sha)
        t = Base.metadata.tables["asset_types"]; dialect = mssql.dialect()
        expected = [("id","VARCHAR(36)",False,None),("code","VARCHAR(64)",False,None),("label","VARCHAR(255)",False,None),
            ("category","VARCHAR(32)",False,None),("occupancy_policy","VARCHAR(32)",False,"'EXCLUSIVE_DAY'"),
            ("qualification_policy","VARCHAR(32)",False,"'ANY_ASSIGNED_WORKFORCE'"),("active","BIT",False,"1"),
            ("metadata_json","TEXT",True,None),("created_at","DATETIMEOFFSET",False,"CURRENT_TIMESTAMP"),
            ("updated_at","DATETIMEOFFSET",False,"CURRENT_TIMESTAMP")]
        self.assertEqual([(c.name,c.type.compile(dialect=dialect),c.nullable,None if c.server_default is None else str(c.server_default.arg.compile(dialect=dialect))) for c in t.columns], expected)
        self.assertEqual((t.primary_key.name,tuple(t.primary_key.columns.keys())), ("pk_asset_types",("id",)))
        self.assertEqual({(c.name,tuple(c.columns.keys())) for c in t.constraints if isinstance(c,UniqueConstraint)}, {("uq_asset_types_code",("code",))})
        self.assertEqual(len(t.constraints),2); self.assertFalse(t.indexes); self.assertFalse(t.foreign_keys)
        self.assertEqual({(table.name,f.parent.name,f.target_fullname,f.ondelete) for table in Base.metadata.tables.values() for f in table.foreign_keys if f.target_fullname == "asset_types.id"}, self.INCOMING)
        sql = subprocess.run([sys.executable,"-m","alembic","upgrade","head","--sql"],cwd=root,env=dict(os.environ,RESOURCEPLANNER_DATABASE_URL="mssql+pyodbc://"),capture_output=True,text=True,timeout=120,check=True).stdout
        self.assertEqual(sql.count("CREATE TABLE asset_types ("),1)
        table = " ".join(sql.split("CREATE TABLE asset_types (",1)[1].split(");",1)[0].split())
        self.assertEqual(table.count("CONSTRAINT "),2)
        self.assertIn("CONSTRAINT pk_asset_types PRIMARY KEY (id)",table); self.assertIn("CONSTRAINT uq_asset_types_code UNIQUE (code)",table)
        for name, kind, nullable, default in expected:
            ddl = f"{name} {kind} {'NULL' if nullable else 'NOT NULL'}"
            if default is not None: ddl += " DEFAULT " + ("(CURRENT_TIMESTAMP)" if default == "CURRENT_TIMESTAMP" else default)
            self.assertIn(ddl,table)
        import re
        self.assertIsNone(re.search(r"(?:ALTER|DROP)\s+TABLE\s+(?:\[dbo\]\.)?\[?asset_types\]?\b|CREATE\s+(?:UNIQUE\s+)?INDEX\s+[^;]*?\s+ON\s+\[?asset_types\]?\b",sql,re.I))

    def test_v2b2b4c2_preserve_130_records_and_predecessor_source(self):
        source = Path(s.__file__).read_bytes(); parent = source[:401483]
        self.assertEqual(self.blob(parent),"75194e76b9f008fc2b7a5458a0f3d8736236e534")
        test_parent, marker, _ = Path(__file__).read_bytes().partition(b"\n\n# C1b.2a-V2b.2b.4c.2: independently fixed AssetType expectations.")
        self.assertTrue(marker)
        footer = b'\n\nif __name__ == "__main__":\n    unittest.main()\n'
        self.assertEqual(self.blob(test_parent+footer),"99de5ecde4bb25c2b1a5e420554e91974cca564e")
        self.assertEqual(sum(line.startswith(b"    def test_") for line in test_parent.splitlines()),215)
        ns = {"__name__":"q869_4c2_parent","__file__":s.__file__}; exec(compile(parent,"q869_4c2_parent","exec"),ns)
        groups = (
            ("compile_c08_scenario_case", ("C08-B0899","C08-B0900","C08-B0901","C08-B1802","C08-S-GLOBAL-EMPTY","C08-S-MULTI-CLASS","C08-S-OUT-OF-WEEK"), ("2030-01-07",)),
            ("compile_b06_b11_scenario_case", [key for row in B06B11ScenarioCompilerTests.MATRIX.values() for key in row], ()),
            ("compile_b01_b03_b04_scenario_case", [f"{scenario}-{suffix}" for scenario,suffixes in ManagerPopulationBindingScenarioTests.MATRIX.items() for suffix in suffixes], ()),
            ("compile_b05_scenario_case", ["B05-"+row[1] for row in B05ScenarioCompilerTests.MATRIX+B05ScenarioCompilerTests.GATED], ()),
            ("compile_b02_positive_case", ["B02-"+row[1] for row in B02PositiveScenarioCompilerTests.CASES], ()),
            ("compile_b02_fault_case", ["B02-"+row[1] for row in B02FaultScenarioCompilerTests.MATRIX], ()),
            ("compile_b02_final_case", list(B02FinalScenarioCompilerTests.CASES), ()),
            ("compile_b07_case", ["B07-"+row[1] for row in B07ComparisonScenarioTests.MATRIX], ()),
            ("compile_b07_population_case", ["B07-"+row[1] for row in B07PopulationScenarioTests.MATRIX], ()),
            ("compile_b08_unique_case", ["B08-"+row[1] for row in B08UniqueScenarioTests.MATRIX], ()),
            ("compile_b08_core_case", ["B08-"+row[1] for row in B08CoreScenarioTests.MATRIX], ()),
            ("compile_b08_catalogue_core_case", ["B08-"+row[1] for row in B08CatalogueCoreScenarioTests.MATRIX], ()),
            ("compile_b08_membership_case", ["B08-"+row[1] for row in B08MembershipScenarioTests.MATRIX], ()),
            ("compile_b08_project_case", ["B08-"+row[1] for row in B08ProjectScenarioTests.MATRIX], ()),
            ("compile_b08_co_manager_case", ["B08-"+row[1] for row in B08CoManagerScenarioTests.MATRIX], ()),
            ("compile_b08_task_case", ["B08-"+row[1] for row in B08TaskScenarioTests.MATRIX], ()))
        keys = [key for _, group, _ in groups for key in group]
        self.assertEqual(len(keys),130); self.assertEqual(len(set(keys)),130); self.assertTrue(set(keys).isdisjoint(self.keys))
        for name, group, args in groups:
            for key in group:
                prior = s.canonical(ns[name](key,*args)); self.assertEqual(prior,s.canonical(getattr(s,name)(key,*args)))
                for prefix in (b"8694b000-0000-4000-8000-128",b"8694b000-0000-4000-8000-129",b"Q869-B128-",b"Q869-B129-"):
                    self.assertNotIn(prefix,prior)


# C1b.2a-V2b.2b.4c.3: independently fixed AssetTypeCompetency expectations.
class B08AssetMembershipScenarioTests(unittest.TestCase):
    MATRIX = (
        (130, "B08-ASSET-TYPE-COMPETENCY-ASSET-TYPE-FK", "FOREIGN_KEY", "fk_asset_type_competencies_asset_type_id_asset_types", ("asset_type_id",), "asset_types.id", 34, 309),
        (131, "B08-ASSET-TYPE-COMPETENCY-COMPETENCY-FK", "FOREIGN_KEY", "fk_asset_type_competencies_competency_id_competencies", ("competency_id",), "competencies.id", 37, 310),
        (132, "B08-ASSET-TYPE-COMPETENCY-COMPOSITE-PK", "PRIMARY_KEY", "pk_asset_type_competencies", ("asset_type_id", "competency_id"), None, 34, 311),
    )
    SOURCES = {"app/infrastructure/sql/asset_models.py": "f2ee70afc4191a0af0422011bfe2442dcf4bfc4e",
        "app/infrastructure/sql/models.py": "a0ec48d43d74cce84fa833df58d25e1f326d6dc3",
        "app/infrastructure/sql/base.py": "ca47b1c1702451b7518129860f41aaabd086f772",
        "migrations/env.py": "a06a207535a58bf0fbc990e3b6157562685017aa",
        "migrations/versions/0001_v2_production_baseline.py": "3c025e52863cb28c0a3f232f39f4ede4c12f0953",
        "migrations/versions/0018_competency_resource_class.py": "5cfa7b419337a0af35a26cbdc9a5a19204b358e6",
        "app/infrastructure/sql/asset_qualification.py": "986386cd8427e7b62a7dedf3b1d438d90942fa5f",
        "app/infrastructure/sql/asset_service.py": "7c960ecef998c725ac7a13ed385c481d3c8f5044",
        "app/infrastructure/sql/query_repository.py": "4c461dafff5071df7269f6db03e686f421e4c253"}
    INCOMING = {("asset_type_competencies", "asset_type_id", "asset_types.id", None),
        ("assets", "asset_type_id", "asset_types.id", None), ("request_lines", "asset_type_id", "asset_types.id", None),
        ("asset_requirements", "asset_type_id", "asset_types.id", None), ("approval_requirements", "asset_type_id", "asset_types.id", None),
        ("asset_type_approval_scope_mappings", "asset_type_id", "asset_types.id", None),
        ("asset_type_competencies", "competency_id", "competencies.id", None), ("resource_competencies", "competency_id", "competencies.id", None),
        ("workforce_request_competencies", "competency_id", "competencies.id", None), ("request_line_competencies", "competency_id", "competencies.id", None),
        ("resource_requirements", "required_competency_id", "competencies.id", None), ("resource_requirement_competencies", "competency_id", "competencies.id", None),
        ("competency_resource_class_audit", "competency_id", "competencies.id", None)}

    @staticmethod
    def uid(ns, slot):
        return f"8694b000-0000-4000-8000-{ns:03d}{slot:09d}"

    @staticmethod
    def blob(raw):
        import hashlib
        return hashlib.sha1(f"blob {len(raw)}\0".encode("ascii")+raw).hexdigest()

    @staticmethod
    def digest(value):
        import hashlib
        return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=True,allow_nan=False).encode("ascii")).hexdigest()

    @classmethod
    def setUpClass(cls):
        cls.keys = [row[1] for row in cls.MATRIX]
        cls.records = [s.compile_b08_asset_membership_case(key) for key in cls.keys]

    def test_v2b2b4c3_inventory_sources_history(self):
        self.assertEqual([v["case_id"] for v in s.b08_asset_membership_case_specification()], self.keys)
        self.assertEqual([v["case_id"] for v in s.validate_b08_asset_membership_cases(list(reversed(self.records)))], self.keys)
        for r, (ns,key,category,name,cols,target,line,ml) in zip(self.records,self.MATRIX):
            self.assertEqual((r["namespace"],r["case_id"],r["scenario"],r["sequence"],r["obligation_source"]),(ns,key,"B08",["S","REJECT","ROLLBACK","V"],"RUNBOOK_B08"))
            c=r["constraint"]; src=c["source"]
            self.assertEqual((c["model"],c["table"],c["category"],c["name"],tuple(c["columns"]),c["target"],c["predicate"]),("AssetTypeCompetency","asset_type_competencies",category,name,cols,target,None))
            self.assertEqual(src["orm"],dict(file="app/infrastructure/sql/asset_models.py",blob=self.SOURCES["app/infrastructure/sql/asset_models.py"],line=line))
            self.assertEqual(src["migration"]["line"],ml); self.assertEqual(src["migration"]["blob"],self.SOURCES["migrations/versions/0001_v2_production_baseline.py"])
            self.assertEqual(src["migration"]["mssql_rendered_constraint_name"],name); self.assertIs(src["migration"]["mssql_name_finalized"],True)
            for entry in [src["naming"],src["migration"]["environment"],*src["parent_schema"]]: self.assertEqual(entry["blob"],self.SOURCES[entry["file"]])
            history=r["observations"]["evidence_references"]
            self.assertEqual([(v["test_class"],v["test_method"]) for v in history],[("QualificationSafetyTests","test_c1a_asset_type_competency_full_plan"),("QualificationSafetyTests","test_c1a_catalogue_incoming_fk_inventory"),("QualificationSafetyTests","test_r1a_07_actual_orm_metadata_inventory"),("B08MembershipScenarioTests","test_v2b2b4b3_membership_two_parent_isolation_and_exact_duplicate")])
            for v in history:
                self.assertEqual(v["source_blob"],"7e760d5654554451a68acbd818d00a74e78898e9"); self.assertIs(v["exact_case_executed"],False); self.assertEqual(v["correspondence"],"ANALOGOUS_BEHAVIOR_ONLY")
                self.assertEqual({k:v["execution"][k] for k in ("source_head","workflow_number","run_id","job_id","attempt","outcome")},dict(source_head="0d9dff9bcccbdfe9d03ca1fd768495995c9fb83d",workflow_number=3329,run_id=47913871762,job_id=146958487869,attempt=1,outcome="PASS"))

    def test_v2b2b4c3_namespace_and_accounting(self):
        allocated=set()
        for ns in (130,131,132):
            for slot in [*range(1,101),999999999]:
                value=s._b08_asset_membership_uuid(ns,slot); self.assertEqual(value,self.uid(ns,slot)); self.assertNotIn(value,allocated); allocated.add(value)
        for ns in (True,False,"130",130.0,129,133,0,-1,1000,None):
            with self.assertRaises(s.SafetyError): s._b08_asset_membership_uuid(ns,1)
        for ns in (130,131,132):
            for slot in (True,False,"1",1.0,0,-1,1000000000,None):
                with self.assertRaises(s.SafetyError): s._b08_asset_membership_uuid(ns,slot)
        all_rows,all_uuid,all_pairs,all_alt=set(),set(),set(),set(); counts=[]
        for r in self.records:
            rows=r["managed_slice"]["rows"]; m=r["observations"]["inputs"]["hypothetical_mutation"]
            ri={self.digest(v["identity"]) for v in rows}|{self.digest(dict(model="AssetTypeCompetency",key=m["attempted_primary_key"]))}
            u={v for row in rows for v in row["identity"]["key"].values()}|set(m["attempted_primary_key"].values())
            pair={tuple(row["values"][k] for k in ("asset_type_id","competency_id")) for row in rows if row["identity"]["model"]=="AssetTypeCompetency"}|{tuple(m["values"][k] for k in ("asset_type_id","competency_id"))}
            alt={self.digest([row["identity"]["model"],a]) for row in rows for a in row["alternate_keys"]}
            counts.append((len(rows),m["attempts_per_transaction"],len(ri),len(u),len(pair),len(alt),sum(len(row["references"]) for row in rows),len(m["valid_attempt_references"])))
            self.assertFalse(all_rows&ri or all_uuid&u or all_pairs&pair or all_alt&alt)
            all_rows.update(ri); all_uuid.update(u); all_pairs.update(pair); all_alt.update(alt)
        self.assertEqual(counts,[(3,1,4,3,2,2,2,1),(3,1,4,3,2,2,2,1),(3,1,3,2,1,2,2,2)])
        self.assertEqual((len(all_rows),len(all_uuid),len(all_pairs),len(all_alt)),(11,8,5,6))

    def test_v2b2b4c3_complete_parent_images_and_physical_graph(self):
        for r in self.records:
            ns=r["namespace"]; prefix=f"Q869-B{ns}"; stamp="2030-01-01T00:00:00Z"; sl=r["managed_slice"]
            rows={v["identity"]["model"]:v for v in sl["rows"]}; self.assertEqual(set(rows),{"AssetType","Competency","AssetTypeCompetency"})
            typ=rows["AssetType"]; comp=rows["Competency"]; pair=rows["AssetTypeCompetency"]
            self.assertEqual(typ["values"],dict(id=self.uid(ns,1),code=prefix+"-A1",label=prefix+"-type1",category="TOOL",occupancy_policy="EXCLUSIVE_DAY",qualification_policy="ANY_ASSIGNED_WORKFORCE",active=True,metadata_json=None,created_at=stamp,updated_at=stamp))
            self.assertEqual(comp["values"],dict(id=self.uid(ns,2),name=prefix+"-competency2",description=None,active=False,sort_order=0,resource_class_code=None,resource_class_version=1,created_at=stamp,updated_at=stamp))
            self.assertEqual(pair["values"],dict(asset_type_id=self.uid(ns,1),competency_id=self.uid(ns,2)))
            for model,row in rows.items():
                key=pair["values"] if model=="AssetTypeCompetency" else {"id":row["values"]["id"]}
                self.assertEqual(row["identity"],dict(model=model,key=key)); self.assertEqual(row["expected_row_digest"],self.digest(dict(schema_version=3,model=model,values=row["values"])))
                self.assertEqual(row["collision_keys"],[])
            self.assertEqual(typ["alternate_keys"],[dict(code=prefix+"-A1")]); self.assertEqual(comp["alternate_keys"],[dict(name=prefix+"-competency2")]); self.assertEqual(pair["alternate_keys"],[])
            self.assertEqual(typ["references"],[]); self.assertEqual(comp["references"],[])
            self.assertEqual(pair["references"],[dict(column="asset_type_id",target_column="id",kind="PHYSICAL",identity=typ["identity"]),dict(column="competency_id",target_column="id",kind="PHYSICAL",identity=comp["identity"])])
            order=sl["setup_order"]; self.assertEqual(order[-1],pair["identity"]); self.assertEqual({self.digest(x) for x in order[:2]},{self.digest(typ["identity"]),self.digest(comp["identity"])})
            self.assertEqual(sl["cleanup_order"],list(reversed(order))); self.assertEqual(sl["state_digest"],self.digest({k:v for k,v in sl.items() if k!="state_digest"})); self.assertEqual(sl["resource_multiplicity"],[])

    def test_v2b2b4c3_fk_and_composite_pk_isolation(self):
        for r in self.records:
            ns=r["namespace"]; pk=ns==132; o=r["observations"]; m=o["inputs"]["hypothetical_mutation"]; c=o["inputs"]["controls"]; e=o["expectation"]
            expected=dict(asset_type_id=self.uid(ns,3 if ns==130 else 1),competency_id=self.uid(ns,3 if ns==131 else 2))
            self.assertEqual(m["values"],expected); self.assertEqual(m["attempted_primary_key"],expected); self.assertEqual(m["primary_key_columns"],["asset_type_id","competency_id"])
            self.assertEqual(m["attempted_row_digest"],self.digest(dict(schema_version=3,model="AssetTypeCompetency",values=expected)))
            anchor=dict(model="AssetTypeCompetency",key=dict(asset_type_id=self.uid(ns,1),competency_id=self.uid(ns,2)))
            self.assertEqual(c["primary_key"],dict(name="pk_asset_type_competencies",columns=["asset_type_id","competency_id"],key=expected,role="INTENDED_CONFLICT" if pk else "COMPETING_NONCONFLICT",exact_matching_row_count=1 if pk else 0,designated_anchor=anchor if pk else None,designated_anchor_ownership_required=pk,additional_matching_rows_absent_required=True,individual_components_unique=False,independent_deployed_comparison_required=True,independent_collision_scope_verification_required=True,deployed_comparison_verified=False,deployed_collision_verified=False))
            missing=None if pk else dict(column="asset_type_id" if ns==130 else "competency_id",target="asset_types.id" if ns==130 else "competencies.id",value=self.uid(ns,3),absence_required=True,independent_before_attempt=True,independent_after_rollback=True,no_namespace_inference=True)
            self.assertEqual(m["missing_target"],missing)
            refs=[dict(column=col,target_column="id",kind="PHYSICAL",identity=dict(model=model,key=dict(id=self.uid(ns,slot))),independent_validity_required=True) for col,model,slot in (("asset_type_id","AssetType",1),("competency_id","Competency",2)) if missing is None or col!=missing["column"]]
            self.assertEqual(m["valid_attempt_references"],refs); self.assertEqual(c["required_references"],refs)
            self.assertEqual(m["conflicting_primary_key"],expected if pk else None); self.assertEqual(e["absent_attempted_primary_key"],None if pk else expected)
            self.assertIs(e["pre_attempt_verification"]["attempted_primary_key_absence_required"],not pk); self.assertIs(e["independent_verification"]["attempted_primary_key_absent"],not pk)
            self.assertIs(e["independent_verification"]["missing_target_still_absent_required"],not pk); self.assertIs(e["independent_verification"]["conflicting_anchor_present_and_unchanged"],pk)

    def test_v2b2b4c3_recovery_and_no_authority(self):
        for r in self.records:
            o=r["observations"]; c=o["inputs"]["controls"]; m=o["inputs"]["hypothetical_mutation"]; e=o["expectation"]; v=e["independent_verification"]; p=e["pre_attempt_verification"]; inc=c["incoming_references"]
            self.assertEqual((r["fixture"],r["tier"],r["disposition"],r["physical_status"]),(None,None,"BLOCKED","NOT_RUN")); self.assertEqual(m["attempts_per_transaction"],1)
            for key in ("owned","executable","actual_execution"): self.assertIs(m[key],False)
            self.assertIsNone(m["grant"]); self.assertIs(m["complete_values"],True)
            for key in ("commit_allowed","actual_rollback_verified","actual_preservation_verified","automatic_retry","fallback","destructive_recovery","constraint_disabling_allowed","physical_ownership","deployed_constraint_binding_verified","operational_authority"): self.assertIs(e[key],False)
            for key in ("rollback_required","actual_engine_constraint_identity_required","mssql_rejection_required","independent_starting_rows_unchanged_required","independent_nonfixture_preservation_required"): self.assertIs(e[key],True)
            for key in ("deployed_comparison_and_constraint_binding_required","competing_constraints_valid_required","independent_collision_scope_verification_required","valid_attempt_references_independently_verified_required","independent_incoming_reference_inventory_required","no_namespace_inference"): self.assertIs(p[key],True)
            self.assertEqual(p["exact_deployed_constraint"],dict(dialect="mssql",table="asset_type_competencies",name=r["constraint"]["name"],columns=r["constraint"]["columns"],target=r["constraint"]["target"],predicate=None,independent_verification_required=True,verified=False,mismatch_or_unknown="STOP_RETAIN_RECOVERY_OBLIGATIONS"))
            for key in ("after_transaction_rollback","separate_observation","original_association_present_and_unchanged","valid_attempt_references_unchanged_required","all_starting_parents_unchanged_required","complete_conflict_and_incoming_reference_scope_required","no_additional_attempted_effects","nonfixture_primary_keys_and_row_digests_unchanged","no_nonfixture_mutation_or_claim","verify_before_owned_cleanup","cleanup_and_recovery_disposition_must_be_verified"): self.assertIs(v[key],True)
            self.assertEqual(e["wrong_constraint_or_unexpected_success"],"STOP_AND_ROLLBACK"); self.assertEqual(e["uncertain_disposition"],"STOP_RETAIN_RECOVERY_OBLIGATIONS")
            self.assertEqual(e["preserved_starting_row_digests"],[row["expected_row_digest"] for row in r["managed_slice"]["rows"]])
            self.assertEqual(v["original_association_digest"],r["managed_slice"]["rows"][-1]["expected_row_digest"])
            self.assertEqual({tuple(x) for x in inc["source_parent_incoming_fks"]},self.INCOMING); self.assertEqual(inc["source_association_incoming_fks"],[])
            self.assertEqual(inc["source_logical_consumers"],[
                dict(file="app/infrastructure/sql/asset_qualification.py",blob=self.SOURCES["app/infrastructure/sql/asset_qualification.py"],lines=[61,235]),
                dict(file="app/infrastructure/sql/asset_service.py",blob=self.SOURCES["app/infrastructure/sql/asset_service.py"],lines=[665,675,681,2179]),
                dict(file="app/infrastructure/sql/query_repository.py",blob=self.SOURCES["app/infrastructure/sql/query_repository.py"],lines=[2464,2490,2502])])
            for key in ("independent_complete_deployed_inventory_required","logical_consumers_included_required","unexpected_children_stop_required","no_deletion_authority"): self.assertIs(inc[key],True)
            self.assertEqual({self.digest(x) for x in c["parent_preservation"]},{self.digest(dict(identity=row["identity"],digest=row["expected_row_digest"],independent_validity_required=True)) for row in r["managed_slice"]["rows"] if row["identity"]["model"]!="AssetTypeCompetency"})

    def test_v2b2b4c3_rehashed_semantic_negatives(self):
        import copy
        for r in self.records:
            pk=r["namespace"]==132; ns=r["namespace"]; o=("observations",); m=o+("inputs","hypothetical_mutation"); c=o+("inputs","controls"); e=o+("expectation",); v=e+("independent_verification",); p=e+("pre_attempt_verification",); sl=("managed_slice",)
            changes=[(("fixture",),{}),(("tier",),"T0"),(("physical_status",),"PASS"),(("disposition",),"ACCEPTED"),
                (("constraint","target"),"assets.id"),(("constraint","columns"),["competency_id","asset_type_id"]),
                (m+("primary_key_columns",),["competency_id","asset_type_id"]),(m+("values","asset_type_id"),self.uid(ns,8)),
                (m+("valid_attempt_references",),[]),(m+("actual_execution",),True),(m+("attempts_per_transaction",),2),
                (m+("missing_target",),dict(column="competency_id",target="competencies.id",value=self.uid(ns,9))),
                (c+("primary_key","role"),"COMPETING_NONCONFLICT" if pk else "INTENDED_CONFLICT"),(c+("primary_key","exact_matching_row_count"),2),
                (c+("primary_key","designated_anchor"),dict(model="AssetTypeCompetency",key=dict(asset_type_id=self.uid(ns,8),competency_id=self.uid(ns,2)))),
                (c+("primary_key","additional_matching_rows_absent_required"),False),(c+("primary_key","individual_components_unique"),True),
                (c+("primary_key","deployed_comparison_verified"),True),(c+("required_references",),[]),(c+("parent_preservation",),[]),
                (c+("incoming_references","source_parent_incoming_fks"),[]),(c+("incoming_references","unexpected_children_stop_required"),False),
                (p+("exact_deployed_constraint","verified"),True),(p+("competing_constraints_valid_required",),False),
                (p+("attempted_primary_key_absence_required",),pk),(e+("rollback_required",),False),(e+("commit_allowed",),True),
                (e+("automatic_retry",),True),(e+("destructive_recovery",),True),(e+("uncertain_disposition",),"ALLOW"),
                (v+("attempted_primary_key_absent",),pk),(v+("original_association_present_and_unchanged",),False),
                (v+("missing_target_still_absent_required",),pk),(v+("all_starting_parents_unchanged_required",),False),
                (v+("nonfixture_primary_keys_and_row_digests_unchanged",),False),(v+("verify_before_owned_cleanup",),False),
                (sl+("rows",),r["managed_slice"]["rows"][:-1]),(sl+("rows",),r["managed_slice"]["rows"]+[r["managed_slice"]["rows"][-1]]),
                (sl+("rows",2,"references"),[]),(sl+("cleanup_order",),r["managed_slice"]["setup_order"])]
            for path,value in changes:
                bad=copy.deepcopy(r); node=bad
                for key in path[:-1]: node=node[key]
                node[path[-1]]=copy.deepcopy(value)
                state=bad["managed_slice"]; obs=bad["observations"]; mut=obs["inputs"]["hypothetical_mutation"]
                for row in state["rows"]: row["expected_row_digest"]=self.digest(dict(schema_version=3,model=row["identity"]["model"],values=row["values"]))
                state["state_digest"]=self.digest({k:v for k,v in state.items() if k!="state_digest"})
                mut["attempted_row_digest"]=self.digest(dict(schema_version=3,model="AssetTypeCompetency",values=mut["values"]))
                obs["expectation"]["preserved_starting_row_digests"]=[row["expected_row_digest"] for row in state["rows"]]
                obs["input_digest"]=self.digest(obs["inputs"]); obs["expectation_digest"]=self.digest(obs["expectation"])
                with self.subTest(case=r["case_id"],path=path),self.assertRaises(s.SafetyError): s.validate_b08_asset_membership_case(bad)
        for bad in (self.records[:-1],self.records+[self.records[0]],self.records+[dict(case_id="B08-UNAUTHORIZED")],None):
            with self.assertRaises(s.SafetyError): s.validate_b08_asset_membership_cases(bad)

    def test_v2b2b4c3_actual_orm_and_offline_migration(self):
        from app.infrastructure.sql import Base
        from sqlalchemy import UniqueConstraint,CheckConstraint
        from sqlalchemy.dialects import mssql
        import re
        root=Path(s.__file__).resolve().parents[1]
        for path,sha in self.SOURCES.items(): self.assertEqual(self.blob((root/path).read_bytes()),sha)
        tables=Base.metadata.tables; t=tables["asset_type_competencies"]; d=mssql.dialect()
        self.assertEqual([(c.name,c.type.compile(dialect=d),c.nullable,c.server_default) for c in t.columns],[("asset_type_id","VARCHAR(36)",False,None),("competency_id","VARCHAR(36)",False,None)])
        self.assertEqual((t.primary_key.name,tuple(t.primary_key.columns.keys())),("pk_asset_type_competencies",("asset_type_id","competency_id")))
        self.assertEqual({(f.constraint.name,f.parent.name,f.target_fullname,f.ondelete,f.onupdate) for f in t.foreign_keys},{(row[3],row[4][0],row[5],None,None) for row in self.MATRIX[:2]}); self.assertEqual(len(t.constraints),3); self.assertFalse(t.indexes)
        self.assertEqual({(table.name,f.parent.name,f.target_fullname,f.ondelete) for table in tables.values() for f in table.foreign_keys if f.target_fullname in ("asset_types.id","competencies.id")},self.INCOMING)
        self.assertFalse([f for table in tables.values() for f in table.foreign_keys if f.column.table.name==t.name])
        def columns(table): return [(c.name,c.type.compile(dialect=d),c.nullable,None if c.server_default is None else str(c.server_default.arg.compile(dialect=d))) for c in table.columns]
        self.assertEqual(columns(tables["asset_types"]),[("id","VARCHAR(36)",False,None),("code","VARCHAR(64)",False,None),("label","VARCHAR(255)",False,None),("category","VARCHAR(32)",False,None),("occupancy_policy","VARCHAR(32)",False,"'EXCLUSIVE_DAY'"),("qualification_policy","VARCHAR(32)",False,"'ANY_ASSIGNED_WORKFORCE'"),("active","BIT",False,"1"),("metadata_json","TEXT",True,None),("created_at","DATETIMEOFFSET",False,"CURRENT_TIMESTAMP"),("updated_at","DATETIMEOFFSET",False,"CURRENT_TIMESTAMP")])
        comp=tables["competencies"]
        self.assertEqual(columns(comp),[("id","VARCHAR(36)",False,None),("name","VARCHAR(255)",False,None),("description","TEXT",True,None),("active","BIT",False,"1"),("sort_order","INTEGER",False,"0"),("resource_class_code","VARCHAR(64)",True,None),("resource_class_version","INTEGER",False,"1"),("created_at","DATETIMEOFFSET",False,"CURRENT_TIMESTAMP"),("updated_at","DATETIMEOFFSET",False,"CURRENT_TIMESTAMP")])
        self.assertEqual((comp.primary_key.name,tuple(comp.primary_key.columns.keys())),("pk_competencies",("id",)))
        self.assertEqual({(c.name,tuple(c.columns.keys())) for c in comp.constraints if isinstance(c,UniqueConstraint)},{("uq_competencies_name",("name",))}); self.assertEqual({(c.name,str(c.sqltext)) for c in comp.constraints if isinstance(c,CheckConstraint)},{("ck_competencies_resource_class_version_positive","resource_class_version >= 1")})
        self.assertEqual({(f.constraint.name,f.parent.name,f.target_fullname) for f in comp.foreign_keys},{("fk_competencies_resource_class_code_resource_class_configs","resource_class_code","resource_class_configs.code")})
        sql=subprocess.run([sys.executable,"-m","alembic","upgrade","head","--sql"],cwd=root,env=dict(os.environ,RESOURCEPLANNER_DATABASE_URL="mssql+pyodbc://"),capture_output=True,text=True,timeout=120,check=True).stdout
        self.assertEqual(sql.count("CREATE TABLE asset_type_competencies ("),1)
        ddl=" ".join(sql.split("CREATE TABLE asset_type_competencies (",1)[1].split(");",1)[0].split())
        self.assertTrue(ddl.startswith("asset_type_id VARCHAR(36) NOT NULL, competency_id VARCHAR(36) NOT NULL,")); self.assertEqual(ddl.count("CONSTRAINT "),3)
        for exact in ("CONSTRAINT pk_asset_type_competencies PRIMARY KEY (asset_type_id, competency_id)","CONSTRAINT fk_asset_type_competencies_asset_type_id_asset_types FOREIGN KEY(asset_type_id) REFERENCES asset_types (id)","CONSTRAINT fk_asset_type_competencies_competency_id_competencies FOREIGN KEY(competency_id) REFERENCES competencies (id)"): self.assertIn(exact,ddl)
        self.assertNotIn("ON DELETE",ddl); self.assertNotIn("ON UPDATE",ddl)
        self.assertIsNone(re.search(r"(?:ALTER|DROP)\s+TABLE\s+(?:\[dbo\]\.)?\[?asset_type_competencies\]?\b|CREATE\s+(?:UNIQUE\s+)?INDEX\s+[^;]*?\s+ON\s+\[?asset_type_competencies\]?\b",sql,re.I))
        self.assertIn("CONSTRAINT pk_asset_types PRIMARY KEY (id)",sql); self.assertIn("CONSTRAINT uq_asset_types_code UNIQUE (code)",sql)
        self.assertIn("CONSTRAINT pk_competencies PRIMARY KEY (id)",sql); self.assertIn("CONSTRAINT uq_competencies_name UNIQUE (name)",sql)
        self.assertIn("ALTER TABLE competencies ADD resource_class_code VARCHAR(64) NULL",sql); self.assertIn("ALTER TABLE competencies ADD resource_class_version INTEGER NOT NULL DEFAULT 1",sql)
        self.assertIn("CONSTRAINT fk_competencies_resource_class_code_resource_class_configs FOREIGN KEY(resource_class_code) REFERENCES resource_class_configs (code)",sql); self.assertIn("CONSTRAINT ck_competencies_resource_class_version_positive CHECK (resource_class_version >= 1)",sql)

    def test_v2b2b4c3_preserve_132_records_and_predecessor_source(self):
        source=Path(s.__file__).read_bytes(); parent=source[:412943]
        self.assertEqual(len(parent),412943); self.assertEqual(self.blob(parent),"38865549510e6cd10750df91877ffda996c54bed")
        test_parent,marker,_=Path(__file__).read_bytes().partition(b"\n\n# C1b.2a-V2b.2b.4c.3: independently fixed AssetTypeCompetency expectations.")
        self.assertTrue(marker); footer=b'\n\nif __name__ == "__main__":\n    unittest.main()\n'
        self.assertEqual(self.blob(test_parent+footer),"7e760d5654554451a68acbd818d00a74e78898e9")
        self.assertEqual(sum(line.startswith(b"    def test_") for line in test_parent.splitlines()),223)
        ns={"__name__":"q869_4c3_parent","__file__":s.__file__}; exec(compile(parent,"q869_4c3_parent","exec"),ns)
        groups = (
            ("compile_c08_scenario_case", ("C08-B0899","C08-B0900","C08-B0901","C08-B1802","C08-S-GLOBAL-EMPTY","C08-S-MULTI-CLASS","C08-S-OUT-OF-WEEK"), ("2030-01-07",)),
            ("compile_b06_b11_scenario_case", [key for row in B06B11ScenarioCompilerTests.MATRIX.values() for key in row], ()),
            ("compile_b01_b03_b04_scenario_case", [f"{scenario}-{suffix}" for scenario,suffixes in ManagerPopulationBindingScenarioTests.MATRIX.items() for suffix in suffixes], ()),
            ("compile_b05_scenario_case", ["B05-"+row[1] for row in B05ScenarioCompilerTests.MATRIX+B05ScenarioCompilerTests.GATED], ()),
            ("compile_b02_positive_case", ["B02-"+row[1] for row in B02PositiveScenarioCompilerTests.CASES], ()),
            ("compile_b02_fault_case", ["B02-"+row[1] for row in B02FaultScenarioCompilerTests.MATRIX], ()),
            ("compile_b02_final_case", list(B02FinalScenarioCompilerTests.CASES), ()),
            ("compile_b07_case", ["B07-"+row[1] for row in B07ComparisonScenarioTests.MATRIX], ()),
            ("compile_b07_population_case", ["B07-"+row[1] for row in B07PopulationScenarioTests.MATRIX], ()),
            ("compile_b08_unique_case", ["B08-"+row[1] for row in B08UniqueScenarioTests.MATRIX], ()),
            ("compile_b08_core_case", ["B08-"+row[1] for row in B08CoreScenarioTests.MATRIX], ()),
            ("compile_b08_catalogue_core_case", ["B08-"+row[1] for row in B08CatalogueCoreScenarioTests.MATRIX], ()),
            ("compile_b08_membership_case", ["B08-"+row[1] for row in B08MembershipScenarioTests.MATRIX], ()),
            ("compile_b08_project_case", ["B08-"+row[1] for row in B08ProjectScenarioTests.MATRIX], ()),
            ("compile_b08_co_manager_case", ["B08-"+row[1] for row in B08CoManagerScenarioTests.MATRIX], ()),
            ("compile_b08_task_case", ["B08-"+row[1] for row in B08TaskScenarioTests.MATRIX], ()),
            ("compile_b08_asset_type_case", [row[1] for row in B08AssetTypeScenarioTests.MATRIX], ()))
        keys=[key for _,group,_ in groups for key in group]
        self.assertEqual(len(keys),132); self.assertEqual(len(set(keys)),132); self.assertTrue(set(keys).isdisjoint(self.keys))
        for name,group,args in groups:
            for key in group:
                prior=s.canonical(ns[name](key,*args)); self.assertEqual(prior,s.canonical(getattr(s,name)(key,*args)))
                for namespace in (130,131,132):
                    for prefix in (f"8694b000-0000-4000-8000-{namespace}",f"Q869-B{namespace}-"):
                        self.assertNotIn(prefix.encode("ascii"),prior)


# C1b.2a-V2b.2b.4c.4: independently fixed Asset expectations.
class B08AssetScenarioTests(unittest.TestCase):
    MATRIX = (
        (133,"B08-ASSET-PK","PRIMARY_KEY","pk_assets","id",None),
        (134,"B08-ASSET-CODE","UNIQUE_CONSTRAINT","uq_assets_code","code",None),
        (135,"B08-ASSET-ASSET-TYPE-FK","FOREIGN_KEY","fk_assets_asset_type_id_asset_types","asset_type_id","asset_types.id"),
    )
    INCOMING = {
        ("asset_unavailability","asset_id","assets.id",None),("request_lines","proposed_asset_id","assets.id",None),
        ("asset_allocations","asset_id","assets.id",None),("asset_approvers","asset_id","assets.id",None),
        ("approval_requirements","proposed_asset_id","assets.id",None),
        ("asset_type_competencies","asset_type_id","asset_types.id",None),("assets","asset_type_id","asset_types.id",None),
        ("request_lines","asset_type_id","asset_types.id",None),("asset_requirements","asset_type_id","asset_types.id",None),
        ("approval_requirements","asset_type_id","asset_types.id",None),("asset_type_approval_scope_mappings","asset_type_id","asset_types.id",None),
    }
    uid = staticmethod(B08AssetMembershipScenarioTests.uid)
    blob = staticmethod(B08AssetMembershipScenarioTests.blob)
    digest = staticmethod(B08AssetMembershipScenarioTests.digest)

    @classmethod
    def setUpClass(cls):
        cls.keys=[r[1] for r in cls.MATRIX]
        cls.records=[s.compile_b08_asset_case(key) for key in cls.keys]

    def test_v2b2b4c4_inventory_and_history(self):
        self.assertEqual([r["case_id"] for r in s.b08_asset_case_specification()],self.keys)
        self.assertEqual([r["case_id"] for r in s.validate_b08_asset_cases(self.records[::-1])],self.keys)
        for r,(ns,key,category,name,column,target) in zip(self.records,self.MATRIX):
            self.assertEqual((r["namespace"],r["case_id"],r["fixture"],r["tier"],r["disposition"],r["physical_status"]),(ns,key,None,None,"BLOCKED","NOT_RUN"))
            c=r["constraint"]
            self.assertEqual((c["model"],c["table"],c["category"],c["name"],c["columns"],c["target"],c["predicate"]),("Asset","assets",category,name,[column],target,None))
            self.assertEqual(c["source"]["migration"]["mssql_name_finalized"],ns!=134)
            self.assertEqual(c["source"]["orm"]["line"],{133:46,134:44,135:49}[ns])
            self.assertEqual(c["source"]["migration"]["line"],{133:323,134:324,135:322}[ns])
            root=Path(s.__file__).resolve().parents[1]
            for item in (c["source"]["orm"],c["source"]["naming"],c["source"]["migration"],c["source"]["migration"]["environment"],c["source"]["incoming_migration"],*r["observations"]["inputs"]["controls"]["incoming_references"]["source_logical_consumers"]):
                self.assertEqual(self.blob((root/item["file"]).read_bytes()),item["blob"])
            for h in r["observations"]["evidence_references"]:
                self.assertEqual(h["source_blob"],"2b051301a512b369d07274fbb81a7af80f75131b")
                self.assertFalse(h["exact_case_executed"])
                self.assertEqual(h["correspondence"],"ANALOGOUS_BEHAVIOR_ONLY")
                self.assertEqual((h["execution"]["run_id"],h["execution"]["job_id"],h["execution"]["outcome"]),(48088343227,147555024639,"PASS"))
            self.assertEqual([h["test_method"] for h in r["observations"]["evidence_references"]],
                ["test_c1a_asset_full_plan","test_c1a_catalogue_incoming_fk_inventory","test_r1a_07_actual_orm_metadata_inventory","test_v2b2b4c2_intended_and_competing_constraints"])

    def test_v2b2b4c4_namespace_and_accounting(self):
        allocated=set(); all_ids=set(); all_scalar=set(); all_alt=set(); counts=[]
        for ns in (133,134,135):
            for slot in [*range(1,101),999999999]:
                value=s._b08_asset_uuid(ns,slot)
                self.assertEqual(value,self.uid(ns,slot)); self.assertNotIn(value,allocated); allocated.add(value)
            for slot in (True,False,0,-1,1000000000,"1",1.0,None):
                with self.assertRaises(s.SafetyError): s._b08_asset_uuid(ns,slot)
        for ns in (True,False,132,136,0,-1,"133",133.0,None):
            with self.assertRaises(s.SafetyError): s._b08_asset_uuid(ns,1)
        for r in self.records:
            rows=r["managed_slice"]["rows"]; m=r["observations"]["inputs"]["hypothetical_mutation"]
            identities={self.digest(v["identity"]) for v in rows}|{self.digest(dict(model="Asset",key={"id":m["values"]["id"]}))}
            scalars={v["values"]["id"] for v in rows}|{m["values"]["id"],m["values"]["asset_type_id"]}
            alt={(v["identity"]["model"],v["values"]["code"]) for v in rows}|{("Asset",m["values"]["code"])}
            counts.append((len(rows),m["attempts_per_transaction"],len(identities),len(scalars),len(alt),sum(len(v["references"]) for v in rows),len(m["valid_attempt_references"]),int(m["missing_target"] is not None)))
            self.assertFalse(all_ids&identities or all_scalar&scalars or all_alt&alt)
            all_ids.update(identities); all_scalar.update(scalars); all_alt.update(alt)
        self.assertEqual(counts,[(2,1,2,2,3,1,1,0),(2,1,3,3,2,1,1,0),(1,1,2,3,2,0,0,1)])
        self.assertEqual((len(all_ids),len(all_scalar),len(all_alt)),(7,8,7))

    def test_v2b2b4c4_complete_images_graph_and_digests(self):
        stamp="2030-01-01T00:00:00Z"
        for r in self.records:
            ns=r["namespace"]; prefix=f"Q869-B{ns:03d}"; state=r["managed_slice"]; rows=state["rows"]; obs=r["observations"]; m=obs["inputs"]["hypothetical_mutation"]
            parent=dict(id=self.uid(ns,1),code=prefix+"-T1",label=prefix+"-type1",category="TOOL",
                occupancy_policy="EXCLUSIVE_DAY",qualification_policy="ANY_ASSIGNED_WORKFORCE",active=True,metadata_json=None,created_at=stamp,updated_at=stamp)
            self.assertEqual(rows[0]["values"],parent); self.assertEqual(rows[0]["references"],[])
            ref=dict(column="asset_type_id",target_column="id",kind="PHYSICAL",identity={"model":"AssetType","key":{"id":parent["id"]}})
            if ns!=135:
                self.assertEqual(rows[1]["values"],dict(id=self.uid(ns,2),code=prefix+"-A1",label=prefix+"-asset1",asset_type_id=parent["id"],active=True,metadata_json=None,created_at=stamp,updated_at=stamp))
                self.assertEqual(rows[1]["references"],[ref])
            self.assertEqual(m["values"],dict(id=self.uid(ns,2 if ns==133 else 3),code=prefix+("-A1" if ns==134 else "-A2"),label=prefix+"-asset2",
                asset_type_id=self.uid(ns,4 if ns==135 else 1),active=False,metadata_json="{}",created_at=stamp,updated_at=stamp))
            self.assertEqual(state["setup_order"],[v["identity"] for v in rows]); self.assertEqual(state["cleanup_order"],state["setup_order"][::-1])
            for row in rows:
                self.assertEqual(row["expected_row_digest"],self.digest(dict(schema_version=3,model=row["identity"]["model"],values=row["values"])))
                self.assertEqual(row["alternate_keys"],[{"code":row["values"]["code"]}]); self.assertEqual(row["collision_keys"],[])
            self.assertEqual(m["attempted_row_digest"],self.digest(dict(schema_version=3,model="Asset",values=m["values"])))
            self.assertEqual(state["state_digest"],self.digest({k:v for k,v in state.items() if k!="state_digest"}))
            self.assertEqual(obs["input_digest"],self.digest(obs["inputs"])); self.assertEqual(obs["expectation_digest"],self.digest(obs["expectation"]))
            incoming=obs["inputs"]["controls"]["incoming_references"]
            self.assertEqual({tuple(v) for v in incoming["source_asset_incoming_fks"]+incoming["source_parent_incoming_fks"]},self.INCOMING)
            self.assertTrue(incoming["independent_complete_deployed_inventory_required"]); self.assertTrue(incoming["unexpected_children_stop_required"]); self.assertTrue(incoming["no_deletion_authority"])
            self.assertEqual(obs["inputs"]["controls"]["parent_preservation"]["digest"],rows[0]["expected_row_digest"])

    def test_v2b2b4c4_exact_isolation_and_recovery(self):
        for r in self.records:
            ns=r["namespace"]; pk,unique,fk=ns==133,ns==134,ns==135
            rows=r["managed_slice"]["rows"]; obs=r["observations"]; c=obs["inputs"]["controls"]; m=obs["inputs"]["hypothetical_mutation"]; e=obs["expectation"]; pre=e["pre_attempt_verification"]; post=e["independent_verification"]
            self.assertEqual((c["primary_key"]["exact_matching_row_count"],c["alternate_key"]["exact_matching_row_count"]),(int(pk),int(unique)))
            for control,occupied in ((c["primary_key"],pk),(c["alternate_key"],unique)):
                self.assertEqual(control["designated_anchor"],rows[1]["identity"] if occupied else None)
                self.assertEqual(control["designated_anchor_ownership_required"],occupied)
                self.assertTrue(control["independent_deployed_comparison_required"]); self.assertFalse(control["deployed_comparison_verified"])
            for stage in (pre,post):
                self.assertEqual(stage.get("attempted_primary_key_absence_required",stage.get("attempted_primary_key_absent")),not pk)
                self.assertEqual(stage.get("attempted_alternate_code_absence_required",stage.get("attempted_alternate_code_absent")),not unique)
            self.assertEqual(e["preserved_anchor"],None if fk else rows[1]["identity"])
            self.assertEqual(post["original_anchor_digest"],None if fk else rows[1]["expected_row_digest"])
            self.assertEqual(e["preserved_starting_row_digests"],[v["expected_row_digest"] for v in rows])
            self.assertEqual(m["missing_target"] is not None,fk)
            if fk:
                self.assertEqual(m["missing_target"]["value"],self.uid(ns,4)); self.assertFalse(m["missing_target"]["owned"])
                self.assertTrue(m["missing_target"]["independent_before_attempt"]); self.assertTrue(post["missing_target_still_absent_required"])
                self.assertEqual(m["valid_attempt_references"],[])
            else:
                self.assertEqual(m["valid_attempt_references"],[dict(rows[1]["references"][0],independent_validity_required=True)])
            self.assertEqual(e["wrong_constraint_or_unexpected_success"],"STOP_AND_ROLLBACK")
            self.assertEqual(e["uncertain_disposition"],"STOP_RETAIN_RECOVERY_OBLIGATIONS")
            for key in ("commit_allowed","actual_rollback_verified","actual_preservation_verified","automatic_retry","fallback","destructive_recovery","constraint_disabling_allowed","physical_ownership","operational_authority","deployed_constraint_binding_verified"): self.assertIs(e[key],False)
            self.assertTrue(e["rollback_required"]); self.assertTrue(post["separate_observation"]); self.assertTrue(post["nonfixture_primary_keys_and_row_digests_unchanged"])
            self.assertIsNone(m["grant"]); self.assertFalse(m["executable"]); self.assertFalse(m["actual_execution"])

    def test_v2b2b4c4_rehashed_semantic_negatives(self):
        for r in self.records:
            ns=r["namespace"]; rows=r["managed_slice"]["rows"]; o=("observations",); i=o+("inputs",); m=i+("hypothetical_mutation",); c=i+("controls",); e=o+("expectation",)
            changes=[
                (("tier",),"T0"),(("fixture",),{}),(("physical_status",),"PASS"),(("namespace",),136),
                (m+("executable",),True),(m+("grant",),{}),(m+("actual_execution",),True),(m+("attempts_per_transaction",),2),
                (m+("values","asset_type_id"),self.uid(ns,9)),(m+("values","code"),"Q869-B999-false"),
                (c+("primary_key","exact_matching_row_count"),2),(c+("alternate_key","designated_anchor"),rows[0]["identity"]),
                (c+("incoming_references","source_asset_incoming_fks"),[]),(c+("incoming_references","source_parent_incoming_fks"),[]),
                (c+("incoming_references","source_logical_consumers"),[]),(c+("incoming_references","no_deletion_authority"),False),
                (c+("parent_preservation","digest"),"0"*64),(e+("commit_allowed",),True),(e+("actual_rollback_verified",),True),
                (e+("automatic_retry",),True),(e+("fallback",),True),(e+("destructive_recovery",),True),
                (e+("constraint_disabling_allowed",),True),(e+("operational_authority",),True),
                (e+("pre_attempt_verification","attempted_primary_key_absence_required"),ns==133),
                (e+("pre_attempt_verification","attempted_alternate_code_absence_required"),ns==134),
                (e+("pre_attempt_verification","exact_deployed_constraint","verified"),True),
                (e+("independent_verification","separate_observation"),False),(e+("independent_verification","original_anchor_digest"),"0"*64),
                (("managed_slice","cleanup_order"),[]),(("managed_slice","rows",0,"values","active"),False)]
            if ns==135: changes.extend([(m+("missing_target","owned"),True),(m+("missing_target","value"),rows[0]["values"]["id"]),(e+("independent_verification","missing_target_still_absent_required"),False)])
            else: changes.extend([(m+("valid_attempt_references",),[]),(("managed_slice","rows",1,"references"),[]),(e+("preserved_anchor",),rows[0]["identity"])])
            for path,value in changes:
                bad=copy.deepcopy(r); node=bad
                for key in path[:-1]: node=node[key]
                node[path[-1]]=copy.deepcopy(value)
                state=bad["managed_slice"]; obs=bad["observations"]; mut=obs["inputs"]["hypothetical_mutation"]
                for row in state["rows"]: row["expected_row_digest"]=self.digest(dict(schema_version=3,model=row["identity"]["model"],values=row["values"]))
                state["state_digest"]=self.digest({k:v for k,v in state.items() if k!="state_digest"})
                mut["attempted_row_digest"]=self.digest(dict(schema_version=3,model="Asset",values=mut["values"]))
                obs["expectation"]["preserved_starting_row_digests"]=[v["expected_row_digest"] for v in state["rows"]]
                obs["input_digest"]=self.digest(obs["inputs"]); obs["expectation_digest"]=self.digest(obs["expectation"])
                with self.subTest(case=r["case_id"],path=path),self.assertRaises(s.SafetyError): s.validate_b08_asset_case(bad)
        for bad in (self.records[:-1],self.records+[self.records[0]],self.records+[dict(case_id="B08-UNAUTHORIZED")],None,{}):
            with self.assertRaises(s.SafetyError): s.validate_b08_asset_cases(bad)

    def test_v2b2b4c4_actual_orm_and_offline_migration(self):
        from app.infrastructure.sql import Base
        from sqlalchemy import UniqueConstraint
        from sqlalchemy.dialects import mssql
        import re
        root=Path(s.__file__).resolve().parents[1]; tables=Base.metadata.tables; t=tables["assets"]; d=mssql.dialect()
        def columns(table): return [(c.name,c.type.compile(dialect=d),c.nullable,None if c.server_default is None else str(c.server_default.arg.compile(dialect=d))) for c in table.columns]
        self.assertEqual(columns(t),[("id","VARCHAR(36)",False,None),("code","VARCHAR(64)",False,None),("label","VARCHAR(255)",False,None),("asset_type_id","VARCHAR(36)",False,None),("active","BIT",False,"1"),("metadata_json","TEXT",True,None),("created_at","DATETIMEOFFSET",False,"CURRENT_TIMESTAMP"),("updated_at","DATETIMEOFFSET",False,"CURRENT_TIMESTAMP")])
        self.assertEqual((t.primary_key.name,tuple(t.primary_key.columns.keys())),("pk_assets",("id",)))
        self.assertEqual({(c.name,tuple(c.columns.keys())) for c in t.constraints if isinstance(c,UniqueConstraint)},{("uq_assets_code",("code",))})
        self.assertEqual({(f.constraint.name,f.parent.name,f.target_fullname,f.ondelete,f.onupdate) for f in t.foreign_keys},{("fk_assets_asset_type_id_asset_types","asset_type_id","asset_types.id",None,None)})
        self.assertEqual(len(t.constraints),3); self.assertEqual({(i.name,tuple(i.columns.keys()),i.unique) for i in t.indexes},{("ix_assets_asset_type_id",("asset_type_id",),False)})
        self.assertEqual({(table.name,f.parent.name,f.target_fullname,f.ondelete) for table in tables.values() for f in table.foreign_keys if f.target_fullname in ("assets.id","asset_types.id")},self.INCOMING)
        self.assertEqual(columns(tables["asset_types"]),[("id","VARCHAR(36)",False,None),("code","VARCHAR(64)",False,None),("label","VARCHAR(255)",False,None),("category","VARCHAR(32)",False,None),("occupancy_policy","VARCHAR(32)",False,"'EXCLUSIVE_DAY'"),("qualification_policy","VARCHAR(32)",False,"'ANY_ASSIGNED_WORKFORCE'"),("active","BIT",False,"1"),("metadata_json","TEXT",True,None),("created_at","DATETIMEOFFSET",False,"CURRENT_TIMESTAMP"),("updated_at","DATETIMEOFFSET",False,"CURRENT_TIMESTAMP")])
        sql=subprocess.run([sys.executable,"-m","alembic","upgrade","head","--sql"],cwd=root,env=dict(os.environ,RESOURCEPLANNER_DATABASE_URL="mssql+pyodbc://"),capture_output=True,text=True,timeout=120,check=True).stdout
        self.assertEqual(sql.count("CREATE TABLE assets ("),1)
        ddl=" ".join(sql.split("CREATE TABLE assets (",1)[1].split(");",1)[0].split())
        self.assertEqual(ddl.count("CONSTRAINT "),3)
        for exact in ("id VARCHAR(36) NOT NULL","code VARCHAR(64) NOT NULL","label VARCHAR(255) NOT NULL","asset_type_id VARCHAR(36) NOT NULL","active BIT NOT NULL DEFAULT 1","metadata_json TEXT NULL","created_at DATETIMEOFFSET NOT NULL DEFAULT (CURRENT_TIMESTAMP)","updated_at DATETIMEOFFSET NOT NULL DEFAULT (CURRENT_TIMESTAMP)","CONSTRAINT pk_assets PRIMARY KEY (id)","CONSTRAINT uq_assets_code UNIQUE (code)","CONSTRAINT fk_assets_asset_type_id_asset_types FOREIGN KEY(asset_type_id) REFERENCES asset_types (id)"): self.assertIn(exact,ddl)
        self.assertIn("CREATE INDEX ix_assets_asset_type_id ON assets (asset_type_id)",sql)
        self.assertIsNone(re.search(r"(?:ALTER|DROP)\s+TABLE\s+(?:\[dbo\]\.)?\[?assets\]?\b|CREATE\s+UNIQUE\s+INDEX\s+[^;]*?\s+ON\s+\[?assets\]?\b",sql,re.I))
        edges=set()
        for table,body in re.findall(r"CREATE TABLE (\w+) \((.*?)\);",sql,re.S):
            for col,target in re.findall(r"FOREIGN KEY\((\w+)\) REFERENCES (assets|asset_types) \(id\)",body):
                edges.add((table,col,target+".id",None))
        for table,col,target in re.findall(r"ALTER TABLE (\w+) ADD CONSTRAINT \w+ FOREIGN KEY\((\w+)\) REFERENCES (assets|asset_types) \(id\)",sql):
            edges.add((table,col,target+".id",None))
        self.assertEqual(edges,self.INCOMING)
        self.assertEqual(len(re.findall(r"REFERENCES (?:assets|asset_types) \(id\)",sql)),len(self.INCOMING))

    def test_v2b2b4c4_preserve_135_records_and_predecessor_source(self):
        source=Path(s.__file__).read_bytes(); parent=source[:428282]
        self.assertEqual(self.blob(parent),"2d9f626aa4b2b8e6db7df5de780aef82074d12c5")
        test_parent,marker,_=Path(__file__).read_bytes().partition(b"\n\n# C1b.2a-V2b.2b.4c.4: independently fixed Asset expectations.")
        self.assertTrue(marker); self.assertEqual(self.blob(test_parent+b'\n\nif __name__ == "__main__":\n    unittest.main()\n'),"2b051301a512b369d07274fbb81a7af80f75131b")
        self.assertEqual(sum(line.startswith(b"    def test_") for line in test_parent.splitlines()),231)
        ns={"__name__":"q869_4c4_parent","__file__":s.__file__}; exec(compile(parent,"q869_4c4_parent","exec"),ns)
        groups = (
            ("compile_c08_scenario_case", ("C08-B0899","C08-B0900","C08-B0901","C08-B1802","C08-S-GLOBAL-EMPTY","C08-S-MULTI-CLASS","C08-S-OUT-OF-WEEK"), ("2030-01-07",)),
            ("compile_b06_b11_scenario_case", [key for row in B06B11ScenarioCompilerTests.MATRIX.values() for key in row], ()),
            ("compile_b01_b03_b04_scenario_case", [f"{scenario}-{suffix}" for scenario,suffixes in ManagerPopulationBindingScenarioTests.MATRIX.items() for suffix in suffixes], ()),
            ("compile_b05_scenario_case", ["B05-"+row[1] for row in B05ScenarioCompilerTests.MATRIX+B05ScenarioCompilerTests.GATED], ()),
            ("compile_b02_positive_case", ["B02-"+row[1] for row in B02PositiveScenarioCompilerTests.CASES], ()),
            ("compile_b02_fault_case", ["B02-"+row[1] for row in B02FaultScenarioCompilerTests.MATRIX], ()),
            ("compile_b02_final_case", list(B02FinalScenarioCompilerTests.CASES), ()),
            ("compile_b07_case", ["B07-"+row[1] for row in B07ComparisonScenarioTests.MATRIX], ()),
            ("compile_b07_population_case", ["B07-"+row[1] for row in B07PopulationScenarioTests.MATRIX], ()),
            ("compile_b08_unique_case", ["B08-"+row[1] for row in B08UniqueScenarioTests.MATRIX], ()),
            ("compile_b08_core_case", ["B08-"+row[1] for row in B08CoreScenarioTests.MATRIX], ()),
            ("compile_b08_catalogue_core_case", ["B08-"+row[1] for row in B08CatalogueCoreScenarioTests.MATRIX], ()),
            ("compile_b08_membership_case", ["B08-"+row[1] for row in B08MembershipScenarioTests.MATRIX], ()),
            ("compile_b08_project_case", ["B08-"+row[1] for row in B08ProjectScenarioTests.MATRIX], ()),
            ("compile_b08_co_manager_case", ["B08-"+row[1] for row in B08CoManagerScenarioTests.MATRIX], ()),
            ("compile_b08_task_case", ["B08-"+row[1] for row in B08TaskScenarioTests.MATRIX], ()),
            ("compile_b08_asset_type_case", [row[1] for row in B08AssetTypeScenarioTests.MATRIX], ()),
            ("compile_b08_asset_membership_case", [row[1] for row in B08AssetMembershipScenarioTests.MATRIX], ()))
        keys=[key for _,group,_ in groups for key in group]
        self.assertEqual(len(keys),135); self.assertEqual(len(set(keys)),135); self.assertTrue(set(keys).isdisjoint(self.keys))
        for name,group,args in groups:
            for key in group:
                prior=s.canonical(ns[name](key,*args)); self.assertEqual(prior,s.canonical(getattr(s,name)(key,*args)))
                for namespace in (133,134,135):
                    for prefix in (f"8694b000-0000-4000-8000-{namespace}",f"Q869-B{namespace}-"):
                        self.assertNotIn(prefix.encode("ascii"),prior)


# C1b.2a-V2b.2b.4d.1: independent gated WorkforceRequest expectations.
class B08WorkforceRequestScenarioTests(unittest.TestCase):
    KEYS=("B08-WORKFORCE-REQUEST-PK","B08-WORKFORCE-REQUEST-PROJECT-FK")
    uid=staticmethod(B08AssetMembershipScenarioTests.uid)
    digest=staticmethod(B08AssetMembershipScenarioTests.digest)
    blob=staticmethod(B08AssetMembershipScenarioTests.blob)

    @classmethod
    def setUpClass(cls):
        cls.records=[s.compile_b08_request_case(k) for k in cls.KEYS]

    def test_v2b2b4d1_inventory_and_profile_gate(self):
        self.assertEqual([r["case_id"] for r in s.b08_request_case_specification()],list(self.KEYS))
        self.assertEqual([r["case_id"] for r in s.validate_b08_request_cases(self.records[::-1])],list(self.KEYS))
        for n,r in enumerate(self.records):
            self.assertEqual((r["namespace"],r["fixture"],r["managed_slice"],r["tier"],r["evidence_class"],r["disposition"],r["physical_status"]),(136+n,None,None,None,"PROFILE_GATED","BLOCKED","NOT_RUN"))
            self.assertEqual((r["constraint"]["name"],r["constraint"]["category"],r["constraint"]["columns"],r["constraint"]["target"]),
                [("pk_workforce_requests","PRIMARY_KEY",["id"],None),("fk_workforce_requests_project_id_projects","FOREIGN_KEY",["project_id"],"projects.id")][n])
            self.assertTrue(set(s._B08_UNIQUE_BLOCKERS+s._B02_RELATIONSHIP_BLOCKERS).issubset(r["blocked_by"]))
            self.assertNotIn("WorkforceRequest",s.REVIEWED_PROFILES)
            i=r["observations"]["inputs"]; start=i["hypothetical_starting_state"]; mut=i["hypothetical_mutation"]
            self.assertFalse(start["admitted"]); self.assertIsNone(start["allocation_grant"])
            self.assertFalse(start["actual_setup"]); self.assertFalse(start["actual_cleanup"])
            self.assertFalse(mut["executable"]); self.assertFalse(mut["owned"]); self.assertIsNone(mut["grant"])
            for row in start["rows"]+[mut["image"]]:
                self.assertFalse(row["admitted"]); self.assertFalse(row["physical_ownership"])
        with patch.object(s,"reconcile_managed_graph",side_effect=AssertionError("gated row passed to managed graph")),patch.object(s,"validate_model_profile",side_effect=AssertionError("gated row passed to profile")):
            self.assertEqual([s.compile_b08_request_case(k) for k in self.KEYS],self.records)

    def test_v2b2b4d1_images_isolation_and_accounting(self):
        counts=[]; ids=set(); keys=set(); stamp="2030-01-01T00:00:00Z"
        for n,r in enumerate(self.records):
            ns=136+n; pk=n==0; prefix=f"Q869-B{ns:03d}"; o=r["observations"]; i=o["inputs"]; start=i["hypothetical_starting_state"]; rows=start["rows"]; m=i["hypothetical_mutation"]["image"]; c=i["controls"]
            expected_project=dict(id=self.uid(ns,1),erp_external_id=None,number=prefix+"-P1",name=prefix+"-project1",client=None,
                project_manager_external_id=None,project_manager_name=None,project_manager_contact_id=None,operational_responsible_override_contact_id=None,
                operational_responsible_override_version=1,co_managers_version=1,status="active",created_at=stamp,updated_at=stamp)
            self.assertEqual(rows[0]["values"],expected_project)
            def expected_request(slot,code,project_slot):
                nulls="work_package_id erp_task_code erp_task_label requester_user_id requester_external_id requester_name operational_responsible_override_contact_id desired_start desired_end description site_client site_contact_name site_contact_phone project_manager_contact_phone location required_competencies estimated_hours estimated_days proposed_resource_id cancellation_request_id cancellation_state cancellation_requested_by_user_id cancellation_requested_at cancellation_reason cancellation_resolved_by_user_id cancellation_resolved_at cancellation_resolution_comment approved_by_external_id approved_by_name approved_at approval_comment emergency_override_reason emergency_override_by_name emergency_override_at"
                return dict({k:None for k in nulls.split()},id=self.uid(ns,slot),legacy_demand_number=prefix+code,project_id=self.uid(ns,project_slot),
                    request_type="Projet",priority="Normale",confirmation="Confirmée",include_project_manager_contact_phone=False,resource_count=1,
                    status="Brouillon",emergency_override_active=False,aggregate_version=1,line_mode=False,created_at=stamp,updated_at=stamp)
            if pk: self.assertEqual(rows[1]["values"],expected_request(2,"-D1",1))
            self.assertEqual(m["values"],expected_request(2 if pk else 3,"-D2",1 if pk else 4)); self.assertEqual(len(m["values"]),48)
            self.assertEqual(c["primary_key"]["exact_matching_row_count"],int(pk)); self.assertEqual(c["legacy_key"]["exact_matching_row_count"],0)
            self.assertEqual(c["primary_key"]["designated_anchor"],rows[1]["identity"] if pk else None)
            self.assertEqual(len(c["nullable_competing_fks"]),6); self.assertTrue(all(m["values"][k] is None for k in c["nullable_competing_fks"]))
            self.assertEqual(len(c["competing_checks"]),5)
            self.assertEqual(start["setup_order"],[v["identity"] for v in rows]); self.assertEqual(start["cleanup_order"],start["setup_order"][::-1])
            for row in rows+[m]:
                self.assertEqual(row["description_digest"],self.digest(dict(schema_version=3,image_class="PROFILE_GATED_HYPOTHETICAL",model=row["identity"]["model"],values=row["values"])))
                self.assertEqual(row["collision_keys"],[]); self.assertEqual(row["alternate_keys"],s.derived_alternate_keys(row["identity"]["model"],row["values"]))
            self.assertEqual(start["description_digest"],self.digest({k:v for k,v in start.items() if k!="description_digest"}))
            self.assertEqual(o["input_digest"],self.digest(i)); self.assertEqual(o["expectation_digest"],self.digest(o["expectation"]))
            ri={self.digest(v["identity"]) for v in rows+[m]}; scalar={v["values"]["id"] for v in rows+[m]}|{m["values"]["project_id"]}
            alt={self.digest([v["identity"]["model"],v["alternate_keys"][0]]) for v in rows+[m]}
            counts.append((len(rows),1,len(ri),len(scalar),len(alt),len(start["starting_references"]),len(c["valid_attempt_references"]),int(c["missing_target"] is not None)))
            self.assertFalse(ids&scalar or keys&alt); ids.update(scalar); keys.update(alt)
        self.assertEqual(counts,[(2,1,2,2,3,1,1,0),(1,1,2,3,2,0,0,1)])
        self.assertEqual((len(ids),len(keys)),(5,5))

    def test_v2b2b4d1_recovery_and_namespace(self):
        seen=set()
        for ns in (136,137):
            for slot in [*range(1,101),999999999]:
                value=s._b08_request_uuid(ns,slot); self.assertEqual(value,self.uid(ns,slot)); self.assertNotIn(value,seen); seen.add(value)
            for slot in (0,-1,1000000000,True,1.0,"1",None):
                with self.assertRaises(s.SafetyError): s._b08_request_uuid(ns,slot)
        for ns in (135,138,True,136.0,"136",None):
            with self.assertRaises(s.SafetyError): s._b08_request_uuid(ns,1)
        for n,r in enumerate(self.records):
            pk=n==0; o=r["observations"]; e=o["expectation"]; i=o["inputs"]; c=i["controls"]; pre=e["pre_attempt_verification"]; post=e["independent_verification"]; rows=i["hypothetical_starting_state"]["rows"]
            self.assertEqual(pre["independent_primary_key_absence_required"],not pk); self.assertEqual(post["attempted_primary_key_absent_required"],not pk)
            self.assertTrue(pre["independent_legacy_key_absence_required"]); self.assertTrue(post["attempted_legacy_key_absent_required"])
            self.assertEqual(post["preserved_anchor_digest"],rows[1]["description_digest"] if pk else None)
            self.assertEqual(post["preserved_starting_description_digests"],[v["description_digest"] for v in rows])
            self.assertEqual(post["missing_target_still_absent_required"],not pk)
            self.assertEqual(post["preserved_parent"],rows[0]["identity"]); self.assertEqual(post["preserved_parent_digest"],rows[0]["description_digest"])
            self.assertTrue(c["hypothetical_setup_prerequisites"]["all_starting_primary_and_alternate_keys_independently_absent_before_setup_required"])
            self.assertTrue(c["hypothetical_setup_prerequisites"]["independent_target_classification_required"]); self.assertFalse(c["hypothetical_setup_prerequisites"]["actual_setup_verified"])
            if not pk:
                missing=c["missing_target"]; self.assertEqual(missing["identity"]["key"]["id"],self.uid(137,4))
                for key in ("owned","create","cleanup","verified"): self.assertFalse(missing[key])
                self.assertNotIn(missing["identity"],i["hypothetical_starting_state"]["cleanup_order"])
            self.assertTrue(e["rollback_required"]); self.assertTrue(post["separate_observation"])
            self.assertEqual(e["wrong_constraint_or_unexpected_success"],"STOP_AND_ROLLBACK"); self.assertEqual(e["uncertain_disposition"],"STOP_RETAIN_RECOVERY_OBLIGATIONS")
            for key in ("commit_allowed","actual_rollback_verified","actual_preservation_verified","automatic_retry","fallback","destructive_recovery","constraint_disabling_allowed","physical_ownership","operational_authority","deployed_constraint_binding_verified"): self.assertIs(e[key],False)

    def test_v2b2b4d1_rehashed_negatives(self):
        for n,r in enumerate(self.records):
            o=("observations",); i=o+("inputs",); st=i+("hypothetical_starting_state",); m=i+("hypothetical_mutation",); c=i+("controls",); e=o+("expectation",)
            changes=[(("fixture",),{}),(("managed_slice",),{}),(("evidence_class",),"SCHEMA_COMPATIBLE_SYNTHETIC"),(("blocked_by",),[]),
                (st+("admitted",),True),(st+("allocation_grant",),{}),(st+("actual_cleanup",),True),(st+("cleanup_order",),[]),
                (m+("executable",),True),(m+("grant",),{}),(m+("attempts_per_transaction",),2),
                (m+("image","values","resource_count"),0),(m+("image","values","requester_user_id"),self.uid(136+n,8)),
                (m+("image","values","project_id"),self.uid(136+n,9)),(m+("image","values","legacy_demand_number"),None),
                (m+("image","physical_ownership"),True),(c+("legacy_key","exact_matching_row_count"),1),
                (c+("hypothetical_setup_prerequisites","actual_setup_verified"),True),(e+("independent_verification","preserved_parent_digest"),"0"*64),(c+("nullable_competing_fks",),[]),(c+("competing_checks",),[]),(c+("no_deletion_authority",),False),
                (i+("source_inventory","incoming_request_fks"),[]),(i+("source_inventory","logical_consumers"),[]),
                (e+("pre_attempt_verification","independent_primary_key_absence_required"),n==0),
                (e+("exact_deployed_constraint","verified"),True),(e+("actual_rollback_verified",),True),
                (e+("commit_allowed",),True),(e+("fallback",),True),(e+("independent_verification","separate_observation"),False),
                (e+("independent_verification","preserved_anchor_digest"),"0"*64)]
            if n: changes.extend([(c+("missing_target","owned"),True),(c+("missing_target","cleanup"),True),(c+("missing_target","create"),True)])
            else: changes.extend([(c+("primary_key","exact_matching_row_count"),0),(c+("valid_attempt_references",),[]),(st+("rows",1,"values","legacy_demand_number"),r["observations"]["inputs"]["hypothetical_mutation"]["image"]["values"]["legacy_demand_number"])])
            for path,value in changes:
                bad=copy.deepcopy(r); node=bad
                for part in path[:-1]: node=node[part]
                node[path[-1]]=value
                obs=bad["observations"]; inp=obs["inputs"]; state=inp["hypothetical_starting_state"]; attempt=inp["hypothetical_mutation"]["image"]
                for row in state["rows"]+[attempt]:
                    row["description_digest"]=self.digest(dict(schema_version=3,image_class="PROFILE_GATED_HYPOTHETICAL",model=row["identity"]["model"],values=row["values"]))
                state["description_digest"]=self.digest({k:v for k,v in state.items() if k!="description_digest"})
                obs["expectation"]["independent_verification"]["preserved_starting_description_digests"]=[v["description_digest"] for v in state["rows"]]
                obs["input_digest"]=self.digest(inp); obs["expectation_digest"]=self.digest(obs["expectation"])
                with self.subTest(path=path,case=r["case_id"]),self.assertRaises(s.SafetyError): s.validate_b08_request_case(bad)
        for bad in (None,{},self.records[:-1],self.records+[self.records[0]],self.records+[dict(case_id="B08-UNAUTHORIZED")]):
            with self.assertRaises(s.SafetyError): s.validate_b08_request_cases(bad)

    def test_v2b2b4d1_actual_orm_and_full_migration(self):
        from app.infrastructure.sql import Base
        from sqlalchemy import CheckConstraint
        from sqlalchemy.dialects import mssql
        import re
        root=Path(s.__file__).resolve().parents[1]; tables=Base.metadata.tables; t=tables["workforce_requests"]; p=tables["projects"]; d=mssql.dialect()
        source=self.records[0]["constraint"]["source"]; inv=self.records[0]["observations"]["inputs"]["source_inventory"]
        for path,sha in source["source_blobs"].items(): self.assertEqual(self.blob((root/path).read_bytes()),sha)
        for path,sha,lines in inv["logical_consumers"]:
            raw=(root/path).read_bytes(); self.assertEqual(self.blob(raw),sha)
            for line in lines: self.assertRegex(raw.decode().splitlines()[line-1],r"WorkforceRequest|workforce_request_id")
        def columns(table): return [[c.name,c.type.compile(dialect=d),c.nullable,str(c.server_default.arg.compile(dialect=d)) if c.server_default else None] for c in table.columns]
        def fks(table): return sorted([f.constraint.name,f.parent.name,f.target_fullname,f.ondelete,f.onupdate] for f in table.foreign_keys)
        def checks(table): return sorted([c.name,str(c.sqltext)] for c in table.constraints if isinstance(c,CheckConstraint))
        def incoming(target): return sorted([v.name,f.parent.name,f.constraint.name,f.ondelete,f.onupdate] for v in tables.values() for f in v.foreign_keys if f.target_fullname==target)
        self.assertEqual(inv["columns"],columns(t)); self.assertEqual(inv["project_columns"],columns(p))
        self.assertEqual(inv["foreign_keys"],fks(t)); self.assertEqual(inv["project_foreign_keys"],fks(p)); self.assertEqual(inv["checks"],checks(t))
        self.assertEqual(inv["project_checks"],checks(p)); self.assertEqual(inv["incoming_request_fks"],incoming("workforce_requests.id")); self.assertEqual(inv["incoming_project_fks"],incoming("projects.id"))
        self.assertEqual((t.primary_key.name,list(t.primary_key.columns.keys())),("pk_workforce_requests",["id"]))
        self.assertEqual(inv["indexes"],sorted([x.name,list(x.columns.keys()),x.unique] for x in t.indexes))
        self.assertEqual([(x.name,list(x.columns.keys()),x.dialect_options["mssql"].get("where"),x.dialect_options["sqlite"].get("where")) for x in t.indexes if x.unique],[("ux_workforce_requests_demand_number",["legacy_demand_number"],None,None)])
        self.assertEqual((len(t.columns),len(t.foreign_keys),len(t.constraints),len(t.indexes)),(48,7,13,20))
        sql=subprocess.run([sys.executable,"-m","alembic","upgrade","head","--sql"],cwd=root,env=dict(os.environ,RESOURCEPLANNER_DATABASE_URL="mssql+pyodbc://"),capture_output=True,text=True,timeout=120,check=True).stdout
        ddl=sql.split("CREATE TABLE workforce_requests (",1)[1].split(");",1)[0]
        self.assertEqual(ddl.count("CONSTRAINT "),13)
        for name,column,target,_,_ in inv["foreign_keys"]: self.assertIn(f"CONSTRAINT {name} FOREIGN KEY({column}) REFERENCES {target.replace('.', ' (')})",ddl)
        for name,predicate in inv["checks"]: self.assertIn(f"CONSTRAINT {name} CHECK ({predicate})",ddl)
        self.assertIn("CONSTRAINT pk_workforce_requests PRIMARY KEY (id)",ddl)
        for name,type_,nullable,default in inv["columns"]:
            expected=f"{name} {type_} "+("NULL" if nullable else "NOT NULL")
            if default is not None: expected+=" DEFAULT "+("(CURRENT_TIMESTAMP)" if default=="CURRENT_TIMESTAMP" else default)
            self.assertTrue(expected in ddl or ("ALTER TABLE workforce_requests ADD "+expected+";") in sql,expected)
        self.assertEqual(len(re.findall(r"ALTER TABLE workforce_requests ADD ",sql)),4)
        for name,cols,unique in inv["indexes"]:
            self.assertIn(f"CREATE {'UNIQUE ' if unique else ''}INDEX {name} ON workforce_requests ({', '.join(cols)});",sql)
        for target,key in (("workforce_requests","incoming_request_fks"),("projects","incoming_project_fks")):
            found=[]
            for table,body in re.findall(r"CREATE TABLE (\w+) \((.*?)\);",sql,re.S):
                for name,col in re.findall(r"CONSTRAINT (\w+) FOREIGN KEY\((\w+)\) REFERENCES "+target+r" \(id\)",body):
                    found.append([table,col,name,None,None])
            self.assertEqual(sorted(found),inv[key])
        self.assertIn("CONSTRAINT ck_projects_ck_projects_operational_responsible_override_version_positive CHECK",sql)

    def test_v2b2b4d1_preserve_138_records_and_predecessor_source(self):
        source=Path(s.__file__).read_bytes(); parent=source[:443270]
        self.assertEqual(self.blob(parent),"f2edcf114bd585c7a564eca45963fcc2d884ad87")
        raw,marker,_=Path(__file__).read_bytes().partition(b"\n\n# C1b.2a-V2b.2b.4d.1: independent gated WorkforceRequest expectations.")
        self.assertTrue(marker); self.assertEqual(self.blob(raw+b'\n\nif __name__ == "__main__":\n    unittest.main()\n'),"b6ec92a418ed8a4c05f9311d2f10a0bc10a77a5c")
        self.assertEqual(sum(line.startswith(b"    def test_") for line in raw.splitlines()),238)
        ns={"__name__":"q869_4d1_parent","__file__":s.__file__}; exec(compile(parent,"q869_4d1_parent","exec"),ns)
        groups = (
            ("compile_c08_scenario_case", ("C08-B0899","C08-B0900","C08-B0901","C08-B1802","C08-S-GLOBAL-EMPTY","C08-S-MULTI-CLASS","C08-S-OUT-OF-WEEK"), ("2030-01-07",)),
            ("compile_b06_b11_scenario_case", [key for row in B06B11ScenarioCompilerTests.MATRIX.values() for key in row], ()),
            ("compile_b01_b03_b04_scenario_case", [f"{scenario}-{suffix}" for scenario,suffixes in ManagerPopulationBindingScenarioTests.MATRIX.items() for suffix in suffixes], ()),
            ("compile_b05_scenario_case", ["B05-"+row[1] for row in B05ScenarioCompilerTests.MATRIX+B05ScenarioCompilerTests.GATED], ()),
            ("compile_b02_positive_case", ["B02-"+row[1] for row in B02PositiveScenarioCompilerTests.CASES], ()),
            ("compile_b02_fault_case", ["B02-"+row[1] for row in B02FaultScenarioCompilerTests.MATRIX], ()),
            ("compile_b02_final_case", list(B02FinalScenarioCompilerTests.CASES), ()),
            ("compile_b07_case", ["B07-"+row[1] for row in B07ComparisonScenarioTests.MATRIX], ()),
            ("compile_b07_population_case", ["B07-"+row[1] for row in B07PopulationScenarioTests.MATRIX], ()),
            ("compile_b08_unique_case", ["B08-"+row[1] for row in B08UniqueScenarioTests.MATRIX], ()),
            ("compile_b08_core_case", ["B08-"+row[1] for row in B08CoreScenarioTests.MATRIX], ()),
            ("compile_b08_catalogue_core_case", ["B08-"+row[1] for row in B08CatalogueCoreScenarioTests.MATRIX], ()),
            ("compile_b08_membership_case", ["B08-"+row[1] for row in B08MembershipScenarioTests.MATRIX], ()),
            ("compile_b08_project_case", ["B08-"+row[1] for row in B08ProjectScenarioTests.MATRIX], ()),
            ("compile_b08_co_manager_case", ["B08-"+row[1] for row in B08CoManagerScenarioTests.MATRIX], ()),
            ("compile_b08_task_case", ["B08-"+row[1] for row in B08TaskScenarioTests.MATRIX], ()),
            ("compile_b08_asset_type_case", [row[1] for row in B08AssetTypeScenarioTests.MATRIX], ()),
            ("compile_b08_asset_membership_case", [row[1] for row in B08AssetMembershipScenarioTests.MATRIX], ()),
            ("compile_b08_asset_case", [row[1] for row in B08AssetScenarioTests.MATRIX], ()))
        keys=[key for _,group,_ in groups for key in group]
        self.assertEqual(len(keys),138); self.assertEqual(len(set(keys)),138); self.assertTrue(set(keys).isdisjoint(self.KEYS))
        for name,group,args in groups:
            for key in group:
                prior=s.canonical(ns[name](key,*args)); self.assertEqual(prior,s.canonical(getattr(s,name)(key,*args)))
                for namespace in (136,137):
                    for prefix in (f"8694b000-0000-4000-8000-{namespace}",f"Q869-B{namespace}-"):
                        self.assertNotIn(prefix.encode("ascii"),prior)


if __name__ == "__main__":
    unittest.main()
