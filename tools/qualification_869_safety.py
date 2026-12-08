"""Offline safety contracts for #869. No database or application imports.

All observations are untrusted input to pure validators, not proof that SQL ran.
Q2b/Q2c must supply independently verified physical evidence and owned adapters.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import subprocess
import tempfile
import threading
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID
from urllib.parse import parse_qsl, urlsplit


URL_ENV = "RESOURCEPLANNER_869_QUALIFICATION_URL"
OPT_ENV = "RESOURCEPLANNER_869_QUALIFICATION_OPT_IN"
OPT_IN = "RUN_869_SQLSERVER_QUALIFICATION"
PROTECTED = {
    "app/infrastructure/sql/communication_canonical_acquisition.py": "69a24bfaeeb7aa4ab8090f6d95e61fe243ecc3a1",
    "app/infrastructure/sql/communication_generator_capture.py": "61b75dd5c43e07f20404184181a6964cc1a4aad5",
    "app/infrastructure/sql/communication_read_uow.py": "b60fad6acb84a764c2395468a588838da618cc68",
    "tests/test_sql_communication_canonical_generator_integration.py": "582bff2b010d115c89e9ade0a5be2aef73c27917",
}
TIERS = {"T0", "T1", "T2", "T3", "T4", "T5"}
SCENARIOS = frozenset(f"{group}{i:02d}" for group, n in
                      zip("ABCDEFG", (6, 13, 10, 5, 11, 8, 11)) for i in range(1, n+1))
# Candidate values only. Never used as implicit approval. Sizes: projects,
# Shifts, eligible superintendents, allocations, distinct overrides, rules.
CANDIDATE_FIXTURE_SIZES = {
    "T0": (3, 12, 8, 12, 4, 12), "T1": (25, 250, 50, 250, 25, 100),
    "T2": (100, 901, 901, 901, 100, 901), "T3": (1101, 1101, 1101, 2202, 100, 1101),
    "T4": (1802, 1802, 1802, 3604, 200, 1802), "T5": (25, 250, 50, 250, (0, 25, 100, 250), 100),
}
CANDIDATE_PERFORMANCE = {
    "T0": ("empirical_p95", 10, 1.5, 3), "T1": ("empirical_p95", 10, 3, 5),
    "T2": ("median", 3, 8, 12), "T3": ("median", 3, 15, 25),
    "T4": ("median", 3, 25, 40), "T1_concurrent": ("empirical_p95", 10, 5, 8),
    "checkout": ("empirical_p95", 10, .25, 1), "release": ("empirical_p95", 10, .25, 1),
    "ordinary_generator": ("median", 10, .5, None), "large_generator_50": ("median", 3, None, 3),
}
CANDIDATE_LIMITS = {
    "connections": 3, "statement_seconds": 15, "large_statement_seconds": 25,
    "lock_seconds": 2, "barrier_seconds": 5, "reader_seconds": 45,
    "mutation_seconds": 10, "block_seconds": 300, "window_seconds": 2700,
    "recovery_reserve_seconds": 300,  # proposed Q2a refinement; not live approval
    "sql_cpu_percent": 80, "sql_cpu_delta_points": 20,
    "app_cpu_percent": 80, "app_memory_mib": 1024, "disk_free_percent": 20,
    "disk_free_mib": 2048, "version_store_growth_mib": 512, "log_percent": 75,
    "blocking_seconds": 2, "sample_interval_seconds": 5, "sustained_samples": 3,
}


class SafetyError(ValueError):
    """Fixed reason codes only; never interpolate inputs or exception messages."""


def require(condition, code):
    if not condition:
        raise SafetyError(code)


def fields(value, names):
    require(type(value) is dict and set(value) == set(names.split()), "INVALID_FIELDS")


def exact_bool(value):
    require(type(value) is bool, "INVALID_BOOLEAN")
    return value


def number(value, *, positive=True):
    require(type(value) in (int, float) and abs(value) <= 10**15 and math.isfinite(value) and
            (value > 0 if positive else value >= 0), "INVALID_NUMBER")
    return value


def token(value, pattern=r"[A-Za-z0-9_.-]{1,128}"):
    require(type(value) is str and re.fullmatch(pattern, value) is not None, "INVALID_TOKEN")
    return value


def sha(value, size=64):
    return token(value, rf"[0-9a-f]{{{size}}}")


def utc(value):
    require(type(value) is str and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value), "INVALID_TIME")
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise SafetyError("INVALID_TIME") from None


def canonical(value):
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                          allow_nan=False).encode("ascii")
    except (ValueError, TypeError, OverflowError):
        raise SafetyError("INVALID_JSON") from None


def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def read_json(path):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, "DUPLICATE_FIELD")
            result[key] = value
        return result
    try:
        with open(path, "rb") as stream:
            data = stream.read(8 * 1024 * 1024 + 1)
        require(len(data) <= 8 * 1024 * 1024, "DOCUMENT_TOO_LARGE")
        return json.loads(data, object_pairs_hook=pairs, parse_constant=lambda _: require(False, "INVALID_JSON"))
    except (OSError, UnicodeError, ValueError, RecursionError) as error:
        if isinstance(error, SafetyError):
            raise
        raise SafetyError("INVALID_DOCUMENT") from None


def validate_target(target):
    fields(target, "server database classification")
    token(target["server"], r"[A-Za-z0-9_.-]{1,128}(?:\\[A-Za-z0-9_.-]{1,128})?")
    token(target["database"])
    database = target["database"].casefold()
    require(database not in {"rplanner", "master", "model", "msdb", "tempdb"} and
            "prod" not in database and "erp" not in database, "PROHIBITED_DATABASE")
    if target["classification"] == "POPULATED_DEV":
        require(target["database"] == "rplanner_dev", "PROHIBITED_DATABASE")
    else:
        require(target["classification"] == "DEDICATED_ISOLATED" and database != "rplanner_dev",
                "PROHIBITED_ENVIRONMENT")


# R1a authority documents use version 3; v1/v2 are not execution authority.
# Journal and evidence envelopes remain version 1, bound to the exact v3 plan.
# These checks validate supplied observations only.
SHARED_LIMITS = {"io_latency_ms", "prod_latency_ms", "erp_latency_ms"}
SCOPE_DIGESTS = ("availability_digest", "competency_digest", "background_digest", "preservation_digest")
ENV_FACTS = ("exclusive_reservation", "application_stopped", "background_stopped",
             "erp_sync_prevented", "integrations_prevented", "restarts_prevented",
             "manual_access_prevented", "delivery_prevented", "dev_credentials_confined",
             "prod_erp_excluded", "backup_recoverable", "log_backup_arranged",
             "restore_capability_verified", "recovery_procedure_approved")
SCOPE_FACTS = ("week_clear", "collation_verified", "relationships_verified",
               "availability_inventoried", "competency_inventoried",
               "independent_expectations", "preservation_verified")
PROBE_SCENARIOS = {f"F{i:02d}" for i in range(1, 9)} - {"F07"}
ROLLBACK_SCENARIOS = {"F01", "F03", "F04", "F08"}
CONCURRENT = {**{f"D{i:02d}": 2 for i in range(1, 6)},
              "E08": 2, "E09": 2, "E10": 2, "G09": 2, "G10": 3}
PROBE_VALUES = {"column": "project_snapshot_json", "kind": "Q869_STORAGE_ONLY",
                "status": "Q869_PROBE", "model_version": "q869_storage_only",
                "no_children": True, "no_workflow": True}


def validate_environment(a):
    e = a["environment"]
    fields(e, "reservation_ref reservation_until quiescence_ref credential_scope_ref backup_ref backup_at backup_max_age_seconds log_backup_ref restore_capability_ref restore_evidence_kind recovery_owner recovery_procedure_ref")
    for key in ("reservation_ref", "quiescence_ref", "credential_scope_ref", "backup_ref",
                "log_backup_ref", "restore_capability_ref", "recovery_owner", "recovery_procedure_ref"):
        token(e[key])
    require(e["restore_evidence_kind"] in ("RESTORE_REHEARSAL", "INDEPENDENT_RECOVERY_CAPABILITY"),
            "RESTORE_CAPABILITY_REQUIRED")
    start, end = utc(a["window"]["start"]), utc(a["window"]["end"])
    backup = utc(e["backup_at"])
    number(e["backup_max_age_seconds"])
    require(backup <= start and (end-backup).total_seconds() <= e["backup_max_age_seconds"],
            "BACKUP_NOT_RECENT")
    require(utc(e["reservation_until"]) >= utc(a["recovery_until"]), "RESERVATION_TOO_SHORT")


def validate_scope(a, grants):
    scope = a["scope"]
    fields(scope, "week_start availability_digest competency_digest background_digest preservation_digest expectations")
    token(scope["week_start"], r"\d{4}-\d\d-\d\d")
    try:
        week = date.fromisoformat(scope["week_start"])
    except ValueError:
        raise SafetyError("INVALID_WEEK") from None
    require(week.weekday() == 0, "INVALID_WEEK")
    for key in SCOPE_DIGESTS:
        sha(scope[key])
    require(type(scope["expectations"]) is list, "INVALID_SCOPE")
    pairs = set()
    for item in scope["expectations"]:
        fields(item, "scenario tier status expected_digest max_active concurrency_ref")
        pair = (item["scenario"], item["tier"])
        require(all(type(x) is str for x in pair) and pair in grants and pair not in pairs, "INVALID_SCOPE")
        pairs.add(pair)
        require(item["status"] in ("READY", "BLOCKED"), "INVALID_SCOPE")
        if item["status"] == "READY":
            sha(item["expected_digest"])
        else:
            require(item["expected_digest"] is None, "INVALID_SCOPE")
        cap = item["max_active"]
        require(type(cap) is int and 1 <= cap <= min(a["limits"]["connections"], CONCURRENT.get(pair[0], 1)),
                "CONCURRENCY_NOT_APPROVED")
        if cap > 1:
            token(item["concurrency_ref"])
        else:
            require(item["concurrency_ref"] is None, "CONCURRENCY_NOT_APPROVED")
    require(pairs == grants, "MISSING_SCOPE_EXPECTATION")


OWNERSHIP_CONTRACT = "Q869_PHYSICAL_OWNERSHIP_1"
_AMENDED_FIELDS = frozenset({"availability_impact", "scenario_requirements"})


def _require_ownership_revision(document):
    require(type(document) is dict and type(document.get("schema_version")) is int and
            document["schema_version"] == 3, "VERSION")
    require(document.get("ownership_contract") == OWNERSHIP_CONTRACT,
            "OWNERSHIP_CONTRACT_REQUIRED")


def _reject_pending_impact_document(document):
    """Private offline shared-field checks, never an authority entry point."""
    _require_ownership_revision(document)
    require(not (_AMENDED_FIELDS & document.keys()), "C1B2_AUTHORITY_DEFERRED")


def _defer_authority(document):
    """No amended operational authority exists yet, even for a complete plan.

    The only public successful amended binding is the BLOCKED offline
    availability manifest check. Stripping fields cannot restore old authority.
    """
    _require_ownership_revision(document)
    raise SafetyError("C1B2_AUTHORITY_DEFERRED")


def _offline_scope_expectation(a, scenario, tier):
    _reject_pending_impact_document(a)
    for item in a["scope"]["expectations"]:
        if (item["scenario"], item["tier"]) == (scenario, tier):
            require(item["status"] == "READY", "SCENARIO_BLOCKED")
            return item
    raise SafetyError("GRANT_REQUIRED")


def validate_progression(a, grants):
    p = a["progression"]
    fields(p, "stage admission_ref prior_evidence monitoring_ref monitoring_connections contention_ref")
    token(p["admission_ref"]); token(p["monitoring_ref"])
    require(type(p["monitoring_connections"]) is int and 0 <= p["monitoring_connections"] <= 1,
            "MONITOR_CONNECTION_LIMIT")
    require(type(p["stage"]) is str and p["stage"] in TIERS | {"PILOT"}, "INVALID_STAGE")
    stage = p["stage"]
    prior = {"PILOT": set(), "T0": {"PILOT"}, "T1": {"PILOT", "T0"}}
    needed = prior.get(stage, {"PILOT", "T0", "T1"})
    require(type(p["prior_evidence"]) is dict and set(p["prior_evidence"]) == needed, "PROGRESSION_NOT_APPROVED")
    for evidence in p["prior_evidence"].values():
        fields(evidence, "status evidence_digest review_ref")
        require(evidence["status"] == "PASS", "PROGRESSION_NOT_APPROVED")
        sha(evidence["evidence_digest"]); token(evidence["review_ref"])
    require(all(tier == ("T0" if stage == "PILOT" else stage) for _, tier in grants), "STAGE_NOT_APPROVED")
    if stage == "PILOT":
        require(grants == {("A06", "T0")}, "PILOT_ONLY")
    if any(scenario == "E09" for scenario, _ in grants):
        boundary = p["contention_ref"]
        fields(boundary, "po_ref it_ref max_connections lock_seconds mutation_seconds")
        token(boundary["po_ref"]); token(boundary["it_ref"])
        require(type(boundary["max_connections"]) is int and
                boundary["max_connections"] == 2 <= a["limits"]["connections"],
                "INVALID_CONTENTION_PERMIT")
        for key in ("lock_seconds", "mutation_seconds"):
            number(boundary[key])
            require(boundary[key] <= a["limits"][key], "INVALID_CONTENTION_PERMIT")
    else:
        require(p["contention_ref"] is None, "INVALID_CONTENTION_PERMIT")


def _offline_validate_probe_permit(a, grants):
    _reject_pending_impact_document(a)
    permit = a["probe_permit"]
    required = {scenario for scenario, _ in grants if scenario in PROBE_SCENARIOS}
    if not required:
        require(permit is None, "UNEXPECTED_PROBE_PERMIT")
        return
    fields(permit, "mode po_ref it_ref source_head source_tree target run_id manifest_digest start end scenarios")
    require(permit["mode"] in ("ROLLBACK_ONLY", "COMMITTED_STORAGE_ONLY"), "INVALID_PROBE_MODE")
    token(permit["po_ref"]); token(permit["it_ref"]); uuid_text(permit["run_id"])
    sha(permit["manifest_digest"])
    require(permit["source_head"] == a["source_head"] and permit["source_tree"] == a["source_tree"] and
            permit["target"] == a["target"] and permit["manifest_digest"] == a["manifest_digest"],
            "PROBE_PERMIT_BINDING")
    require(type(permit["scenarios"]) is list and all(type(x) is str for x in permit["scenarios"]) and
            len(permit["scenarios"]) == len(required) and set(permit["scenarios"]) == required,
            "PROBE_SCENARIO_MISMATCH")
    require(permit["mode"] != "ROLLBACK_ONLY" or required <= ROLLBACK_SCENARIOS, "COMMITTED_PROBE_REQUIRED")
    require(utc(a["window"]["start"]) <= utc(permit["start"]) < utc(permit["end"]) <= utc(a["window"]["end"]),
            "PROBE_WINDOW")


def _offline_authorize_probe_window(a, now):
    _reject_pending_impact_document(a)
    require(type(a) is dict and type(a.get("schema_version")) is int and a["schema_version"] == 3, "VERSION")
    p = a["probe_permit"]
    require(p is not None and utc(p["start"]) <= now < utc(p["end"]), "PROBE_WINDOW_CLOSED")


def _offline_validate_approval(a):
    _reject_pending_impact_document(a)
    fields(a, "schema_version ownership_contract source_head source_tree protected target routing prerequisites mode window recovery_until manifest_digest grants fixture_limits limits performance monitoring operator approval_ref it_approval_ref recovery_approval_ref capacity_tiers deadlock_approval environment scope progression shared_limits probe_permit")
    require(type(a["schema_version"]) is int and a["schema_version"] == 3, "VERSION")
    sha(a["source_head"], 40); sha(a["source_tree"], 40)
    require(a["protected"] == PROTECTED, "PROTECTED_SOURCE")
    validate_target(a["target"])
    fields(a["routing"], "host port")
    token(a["routing"]["host"], r"[A-Za-z0-9_.-]{1,128}")
    port = a["routing"]["port"]
    require(port is None or type(port) is int and 1 <= port <= 65535, "INVALID_ROUTING")
    require(a["mode"] in ("WORKLOAD", "RECOVERY_ONLY"), "INVALID_MODE")
    fields(a["prerequisites"], "version alembic_revision driver")
    token(a["prerequisites"]["version"], r"14\.0\.\d+\.\d+")
    if a["target"]["classification"] == "POPULATED_DEV":
        require(a["prerequisites"]["version"] == "14.0.3445.2", "ENGINE_PREREQUISITE")
    token(a["prerequisites"]["alembic_revision"])
    token(a["prerequisites"]["driver"])
    fields(a["window"], "start end")
    start, end, recovery = utc(a["window"]["start"]), utc(a["window"]["end"]), utc(a["recovery_until"])
    require(start < end < recovery, "INVALID_WINDOW")
    if a["manifest_digest"] is not None:
        sha(a["manifest_digest"])
    require(a["mode"] != "RECOVERY_ONLY" or a["manifest_digest"] is not None, "RECOVERY_NOT_AUTHORIZED")
    token(a["operator"]); token(a["approval_ref"]); token(a["it_approval_ref"]); token(a["recovery_approval_ref"])
    fields(a["monitoring"], "authority reserved monitoring_available recovery_authorized")
    token(a["monitoring"]["authority"])
    for key in ("reserved", "monitoring_available", "recovery_authorized"):
        require(exact_bool(a["monitoring"][key]), "MONITORING_OR_RECOVERY_NOT_AUTHORIZED")
    require(type(a["capacity_tiers"]) is dict and set(a["capacity_tiers"]) <= {"T3", "T4"}, "CAPACITY_TIERS")
    for decision in list(a["capacity_tiers"].values()) + ([a["deadlock_approval"]] if a["deadlock_approval"] is not None else []):
        fields(decision, "it_ref po_ref")
        token(decision["it_ref"]); token(decision["po_ref"])
    require(type(a["grants"]) is list and bool(a["grants"]), "NO_GRANTS")
    grants = set()
    for g in a["grants"]:
        fields(g, "scenario tier")
        require(type(g["scenario"]) is str and g["scenario"] in SCENARIOS and type(g["tier"]) is str and g["tier"] in TIERS, "INVALID_GRANT")
        require(g["tier"] not in {"T3", "T4"} or g["tier"] in a["capacity_tiers"], "CAPACITY_NOT_APPROVED")
        require(g["scenario"] != "E10" or a["deadlock_approval"], "DEADLOCK_NOT_APPROVED")
        require((g["scenario"], g["tier"]) not in grants, "DUPLICATE_GRANT")
        grants.add((g["scenario"], g["tier"]))
    require(type(a["fixture_limits"]) is dict and set(a["fixture_limits"]) == {tier for _, tier in grants}, "INVALID_FIXTURE_LIMITS")
    for limits_by_model in a["fixture_limits"].values():
        require(type(limits_by_model) is dict and bool(limits_by_model) and set(limits_by_model) <= set(MODELS), "INVALID_FIXTURE_LIMITS")
        for limit in limits_by_model.values():
            require(type(limit) is int and limit > 0, "INVALID_FIXTURE_LIMITS")
    require(type(a["limits"]) is dict and set(a["limits"]) == set(CANDIDATE_LIMITS), "INVALID_LIMITS")
    limits = a["limits"]
    for key, value in limits.items():
        number(value)
        if key in {"connections", "sustained_samples"}:
            require(type(value) is int, "INVALID_LIMITS")
        if key.endswith("percent") or key.endswith("points"):
            require(value <= 100, "INVALID_LIMITS")
    require(limits["connections"] <= 3 and limits["recovery_reserve_seconds"] < limits["window_seconds"] and
            limits["lock_seconds"] <= limits["statement_seconds"] <= limits["large_statement_seconds"] <= limits["reader_seconds"] <= limits["block_seconds"] <= limits["window_seconds"] and
            limits["mutation_seconds"] <= limits["block_seconds"] and limits["barrier_seconds"] <= limits["reader_seconds"] and
            limits["sample_interval_seconds"] * limits["sustained_samples"] <= limits["block_seconds"] and
            (end-start).total_seconds() <= limits["window_seconds"] and
            (recovery-end).total_seconds() >= limits["recovery_reserve_seconds"], "INVALID_LIMITS")
    require(type(a["performance"]) is dict and set(a["performance"]) == set(CANDIDATE_PERFORMANCE), "INVALID_PERFORMANCE")
    for key, rule in a["performance"].items():
        fields(rule, "metric samples target maximum")
        require(rule["metric"] == CANDIDATE_PERFORMANCE[key][0] and type(rule["samples"]) is int and rule["samples"] >= CANDIDATE_PERFORMANCE[key][1], "INVALID_PERFORMANCE")
        for name, index in (("target", 2), ("maximum", 3)):
            if CANDIDATE_PERFORMANCE[key][index] is None:
                require(rule[name] is None, "INVALID_PERFORMANCE")
            else:
                number(rule[name])
        require(rule["target"] is None or rule["maximum"] is None or rule["target"] <= rule["maximum"], "INVALID_PERFORMANCE")
    require(type(a["shared_limits"]) is dict and set(a["shared_limits"]) == SHARED_LIMITS, "SHARED_LIMITS_REQUIRED")
    for value in a["shared_limits"].values():
        number(value)
    validate_environment(a)
    validate_scope(a, grants)
    validate_progression(a, grants)
    _offline_validate_probe_permit(a, grants)
    return json.loads(canonical(a))


def _offline_authorize_window(a, now, *, recovery=False):
    _reject_pending_impact_document(a)
    require(type(a) is dict and type(a.get("schema_version")) is int and a["schema_version"] == 3, "VERSION")
    require(now.tzinfo is not None, "INVALID_TIME")
    start, end = utc(a["window"]["start"]), utc(a["window"]["end"])
    if recovery:
        require(a["manifest_digest"] is not None and a["monitoring"]["recovery_authorized"] and start <= now < utc(a["recovery_until"]), "RECOVERY_NOT_AUTHORIZED")
    else:
        require(a["mode"] == "WORKLOAD" and start <= now < end, "WINDOW_CLOSED")


def validate_configuration(env, target=None, routing=None):
    require(env.get(OPT_ENV) == OPT_IN, "OPT_IN_REQUIRED")
    # Reject ambient DB routing even if it appears to equal the dedicated URL.
    for name, value in env.items():
        upper = name.upper()
        if name != URL_ENV and value and ("DATABASE_URL" in upper or "DATABASE_URI" in upper or upper in {"DB_URL", "DB_URI", "ODBC_DSN", "MSSQL_URL"} or "SQLSERVER" in upper and ("URL" in upper or "DSN" in upper)):
            raise SafetyError("AMBIENT_DATABASE_CONFIGURATION")
    value = env.get(URL_ENV)
    require(type(value) is str and value.startswith("mssql+pyodbc://") and len(value) > 16 and
            not any(c in value for c in "\r\n\x00"), "DEDICATED_URL_REQUIRED")
    try:
        parsed = urlsplit(value)
        require(parsed.scheme == "mssql+pyodbc" and bool(parsed.hostname) and not parsed.fragment and
                re.fullmatch(r"/[A-Za-z0-9_.-]{1,128}", parsed.path) is not None, "INVALID_DEDICATED_URL")
        port = parsed.port
        require(routing is None or parsed.hostname.casefold() == routing["host"].casefold() and port == routing["port"], "CONFIGURED_ENDPOINT_MISMATCH")
        opts = parse_qsl(parsed.query, keep_blank_values=True, strict_parsing=True)
        names = [key.casefold() for key, _ in opts]
        require(len(set(names)) == len(names) and set(names) <= {"driver", "encrypt", "trustservercertificate", "longasmax", "authentication", "connect_timeout", "timeout"}, "AMBIGUOUS_URL_ROUTING")
        # No opaque ODBC strings or delimiters that could add hidden attributes.
        require(all(re.fullmatch(r"[A-Za-z0-9_. -]{1,128}", val) is not None for _, val in opts), "AMBIGUOUS_URL_ROUTING")
        require(target is None or parsed.path[1:] == target["database"], "CONFIGURED_DATABASE_MISMATCH")
    except (ValueError, UnicodeError) as error:
        if isinstance(error, SafetyError):
            raise
        raise SafetyError("INVALID_DEDICATED_URL") from None
    # Deliberately not returned, logged or treated as actual target identity.


def verify_source(a, observation):
    fields(observation, "head tree clean protected")
    require(observation["head"] == a["source_head"] and observation["tree"] == a["source_tree"] and
            observation["clean"] is True and observation["protected"] == PROTECTED, "SOURCE_MISMATCH")


def observe_source(root):
    def git(*args):
        try:
            return subprocess.run(["git", "-C", str(root), *args], check=True,
                                  capture_output=True, text=True, timeout=10,
                                  env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")}).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            raise SafetyError("SOURCE_UNAVAILABLE") from None
    require(Path(git("rev-parse", "--show-toplevel")).resolve() == Path(root).resolve(), "SOURCE_UNAVAILABLE")
    head = git("rev-parse", "HEAD")
    tree = git("rev-parse", "HEAD^{tree}")
    clean = not git("status", "--porcelain", "--untracked-files=all")
    # Reject index flags that can hide tracked-file changes from status.
    clean = clean and all(line.startswith("H ") for line in git("ls-files", "-v").splitlines())
    protected = {path: git("rev-parse", f"HEAD:{path}") for path in PROTECTED}
    for path, blob in protected.items():
        worktree_file = Path(root)/path
        require(worktree_file.is_file() and not worktree_file.is_symlink() and
                git("hash-object", "--no-filters", "--", path) == blob, "SOURCE_MISMATCH")
    require(git("rev-parse", "HEAD") == head, "SOURCE_MISMATCH")
    clean = clean and not git("status", "--porcelain", "--untracked-files=all")
    return dict(head=head, tree=tree, clean=clean, protected=protected)


def _offline_validate_preflight(a, observed):
    a = _offline_validate_approval(a)
    _require_ownership_revision(observed)
    fields(observed, "schema_version ownership_contract approval_digest target version edition compatibility collation snapshot rcsi recovery alembic_revision python sqlalchemy pyodbc alembic driver constraints_verified permissions_verified reservation_verified monitoring_verified no_consumers environment scope active_probe_count probe_constraints_verified probe_triggers_verified probe_workflow_excluded monitoring_connection_count")
    require(type(observed["schema_version"]) is int and observed["schema_version"] == 3 and
            observed["approval_digest"] == digest(a), "PREFLIGHT_BINDING")
    validate_target(observed["target"])
    require(observed["target"] == a["target"], "TARGET_MISMATCH")
    require(observed["version"] == a["prerequisites"]["version"] and observed["edition"] == "Standard" and
            type(observed["compatibility"]) is int and observed["compatibility"] == 140 and
            observed["collation"] == "SQL_Latin1_General_CP1_CI_AI" and observed["snapshot"] == "ON" and observed["rcsi"] is False and observed["recovery"] == "FULL", "ENGINE_PREREQUISITE")
    require(observed["alembic_revision"] == a["prerequisites"]["alembic_revision"], "SCHEMA_REVISION")
    require(type(observed["python"]) is str and re.fullmatch(r"3\.12\.\d+", observed["python"]) and
            (observed["sqlalchemy"], observed["pyodbc"], observed["alembic"]) == ("2.0.52", "5.3.0", "1.19.1"), "DEPENDENCY_MISMATCH")
    require(observed["driver"] == a["prerequisites"]["driver"], "DRIVER_MISMATCH")
    for key in ("constraints_verified", "permissions_verified", "reservation_verified", "monitoring_verified", "no_consumers"):
        require(observed[key] is True, "PREFLIGHT_INCOMPLETE")
    fields(observed["environment"], " ".join(ENV_FACTS))
    require(all(observed["environment"][k] is True for k in ENV_FACTS), "ENVIRONMENT_INCOMPLETE")
    fields(observed["scope"], " ".join(SCOPE_DIGESTS + SCOPE_FACTS + ("week_start", "expectations_digest")))
    require(all(observed["scope"][k] is True for k in SCOPE_FACTS), "SCOPE_INCOMPLETE")
    require(all(observed["scope"][k] == a["scope"][k] for k in SCOPE_DIGESTS + ("week_start",)) and
            observed["scope"]["expectations_digest"] == digest(a["scope"]["expectations"]), "BACKGROUND_DRIFT")
    require(type(observed["monitoring_connection_count"]) is int and
            0 <= observed["monitoring_connection_count"] <= a["progression"]["monitoring_connections"],
            "MONITOR_CONNECTION_LIMIT")
    require(type(observed["active_probe_count"]) is int and observed["active_probe_count"] >= 0,
            "INVALID_PROBE_COUNT")
    # Recovery may need to observe one still-owned probe; it cannot create another.
    require(observed["active_probe_count"] <= (1 if a["probe_permit"] is not None else 0),
            "ACTIVE_PROBE_CONFLICT")
    for key in ("probe_constraints_verified", "probe_triggers_verified", "probe_workflow_excluded"):
        if a["probe_permit"] is not None:
            require(observed[key] is True, "PROBE_CONSTRAINTS_UNVERIFIED")
        else:
            exact_bool(observed[key])


# Model -> exact table, primary key columns, allowed alternate key columns.
# The actual complete deployed unique/FK graph must still be verified by Q2b/Q3.
MODELS = {
    "BusinessContact": ("business_contacts", ("id",), (("external_system", "external_entity", "external_id"),)),
    "AppUser": ("app_users", ("id",), (("issuer", "subject"), ("business_contact_id",), ("employee_external_id",), ("erp_user_id",))),
    "Resource": ("resources", ("id",), (("external_id",),)),
    "Project": ("projects", ("id",), (("number",),)),
    "ProjectCoManager": ("project_co_managers", ("project_id", "business_contact_id"), ()),
    "ResourceClassConfig": ("resource_class_configs", ("code",), ()),
    "Competency": ("competencies", ("id",), (("name",),)),
    "ResourceCompetency": ("resource_competencies", ("resource_id", "competency_id"), ()),
    "TaskCatalogEntry": ("task_catalog_items", ("id",), (("project_number", "task_code"), ("erp_task_id",))),
    "WorkforceRequest": ("workforce_requests", ("id",), (("legacy_demand_number",),)),
    "RequestLine": ("request_lines", ("id",), ()),
    "ResourceRequirement": ("resource_requirements", ("id",), (("legacy_segment_id",),)),
    "Shift": ("shifts", ("id",), ()),
    "ResourceAvailabilityRule": ("resource_availability_rules", ("id",), ()),
    "AvailabilityRuleResourceClass": ("availability_rule_resource_classes", ("availability_rule_id", "resource_class_code"), ()),
    "AssetType": ("asset_types", ("id",), (("code",),)),
    "AssetTypeCompetency": ("asset_type_competencies", ("asset_type_id", "competency_id"), ()),
    "Asset": ("assets", ("id",), (("code",),)),
    "AssetRequirement": ("asset_requirements", ("id",), (("workforce_request_id", "approved_entry_key", "slot_index"), ("shift_id",))),
    "AssetAllocation": ("asset_allocations", ("id",), (("asset_requirement_id",),)),
    "CommunicationBatchRow": ("communication_batches", ("id",), ()),
}


# Exact relationship field allowlist. Q2b must complete the deployed schema check;
# unsupported dependencies fail closed rather than extending this registry at runtime.
RELATIONS = {
    "AppUser": {"business_contact_id": "BusinessContact"},
    "Resource": {"coordinator_contact_id": "BusinessContact", "resource_class": "ResourceClassConfig"},
    "Project": {"project_manager_contact_id": "BusinessContact", "operational_responsible_override_contact_id": "BusinessContact"},
    "ProjectCoManager": {"project_id": "Project", "business_contact_id": "BusinessContact", "created_by_user_id": "AppUser"},
    "Competency": {"resource_class_code": "ResourceClassConfig"},
    "ResourceCompetency": {"resource_id": "Resource", "competency_id": "Competency"},
    "TaskCatalogEntry": {"project_number": "Project", "resource_class_code": "ResourceClassConfig", "operational_responsible_contact_id": "BusinessContact", "coordinator_contact_id": "BusinessContact", "preferred_resource_id": "Resource"},
    "WorkforceRequest": {"project_id": "Project", "requester_user_id": "AppUser", "operational_responsible_override_contact_id": "BusinessContact", "proposed_resource_id": "Resource"},
    "RequestLine": {"required_resource_class": "ResourceClassConfig", "workforce_request_id": "WorkforceRequest", "task_catalog_item_id": "TaskCatalogEntry", "proposed_resource_id": "Resource", "asset_type_id": "AssetType", "proposed_asset_id": "Asset"},
    "ResourceRequirement": {"required_resource_class": "ResourceClassConfig", "project_id": "Project", "workforce_request_id": "WorkforceRequest", "source_request_line_id": "RequestLine", "approved_task_catalog_item_id": "TaskCatalogEntry", "approved_operational_responsible_override_contact_id": "BusinessContact", "operational_responsible_override_contact_id": "BusinessContact", "captured_operational_responsible_contact_id": "BusinessContact", "assigned_resource_id": "Resource", "required_competency_id": "Competency"},
    "Shift": {"resource_requirement_id": "ResourceRequirement", "resource_id": "Resource", "operational_responsible_override_contact_id": "BusinessContact"},
    "ResourceAvailabilityRule": {"resource_id": "Resource"},
    "AvailabilityRuleResourceClass": {"availability_rule_id": "ResourceAvailabilityRule", "resource_class_code": "ResourceClassConfig"},
    "AssetTypeCompetency": {"asset_type_id": "AssetType", "competency_id": "Competency"},
    "Asset": {"asset_type_id": "AssetType"},
    "AssetRequirement": {"project_id": "Project", "shift_id": "Shift", "resource_requirement_id": "ResourceRequirement", "context_resource_id": "Resource", "workforce_request_id": "WorkforceRequest", "source_request_line_id": "RequestLine", "asset_type_id": "AssetType"},
    "AssetAllocation": {"asset_requirement_id": "AssetRequirement", "asset_id": "Asset", "operator_resource_id": "Resource"},
}
REQUIRED_RELATIONS = {
    "ProjectCoManager": {"project_id", "business_contact_id", "created_by_user_id"},
    "ResourceCompetency": {"resource_id", "competency_id"},
    "WorkforceRequest": {"project_id"}, "RequestLine": {"workforce_request_id"},
    "TaskCatalogEntry": {"project_number"},
    "ResourceRequirement": {"project_id"}, "Shift": {"resource_requirement_id", "resource_id"},
    "AvailabilityRuleResourceClass": {"availability_rule_id", "resource_class_code"},
    "AssetTypeCompetency": {"asset_type_id", "competency_id"}, "Asset": {"asset_type_id"},
    "AssetRequirement": {"asset_type_id"}, "AssetAllocation": {"asset_requirement_id", "asset_id"},
}


def uuid_text(value):
    try:
        require(type(value) is str and str(UUID(value)) == value, "INVALID_UUID")
    except (ValueError, AttributeError, TypeError):
        raise SafetyError("INVALID_UUID") from None
    return value


def row_key(value):
    fields(value, "model key")
    model = value["model"]
    require(type(model) is str and model in MODELS, "MODEL_NOT_ALLOWED")
    key = value["key"]
    require(type(key) is dict and set(key) == set(MODELS[model][1]), "KEY_NOT_ALLOWED")
    for column, val in key.items():
        if column in {"code", "resource_class_code"}:
            token(val, r"Q869[-_][A-Za-z0-9_-]{1,58}")
        else:
            uuid_text(val)
    return digest(value)



# R1a managed persisted-row inventory. Explicit values, including all nullable
# fields and timestamps; no implicit ORM/server defaults. This is an offline
# repository contract, not a statement about deployed SQL Server metadata.
# Types are exact persisted representations, with '?' denoting nullable fields.
ROW_COLUMNS = {
    "AppUser": {
        "id": "str:36",
        "issuer": "str:512?",
        "subject": "str:255?",
        "display_name": "str:255",
        "email": "str:320?",
        "employee_external_id": "str:128?",
        "erp_user_id": "str:128?",
        "business_contact_id": "str:36?",
        "roles_json": "text",
        "active": "bool",
        "created_at": "datetime",
        "updated_at": "datetime",
    },
    "Asset": {
        "id": "str:36",
        "code": "str:64",
        "label": "str:255",
        "asset_type_id": "str:36",
        "active": "bool",
        "metadata_json": "text?",
        "created_at": "datetime",
        "updated_at": "datetime",
    },
    "AssetAllocation": {
        "id": "str:36",
        "asset_requirement_id": "str:36",
        "asset_id": "str:36",
        "operator_resource_id": "str:36?",
        "start_date": "date",
        "end_date": "date?",
        "locked": "bool",
        "source": "str:32",
        "created_at": "datetime",
        "updated_at": "datetime",
    },
    "AssetRequirement": {
        "id": "str:36",
        "project_id": "str:36?",
        "origin": "str:32",
        "shift_id": "str:36?",
        "resource_requirement_id": "str:36?",
        "context_resource_id": "str:36?",
        "workforce_request_id": "str:36?",
        "source_request_line_id": "str:36?",
        "source_period_id": "str:36?",
        "approval_revision_id": "str:36?",
        "approved_entry_key": "str:512?",
        "slot_index": "int",
        "asset_type_id": "str:36",
        "start_date": "date",
        "end_date": "date?",
        "resource_period_mode": "str:16?",
        "usage_hours": "decimal:12,2?",
        "status": "str:32",
        "created_at": "datetime",
        "updated_at": "datetime",
    },
    "AssetType": {
        "id": "str:36",
        "code": "str:64",
        "label": "str:255",
        "category": "str:32",
        "occupancy_policy": "str:32",
        "qualification_policy": "str:32",
        "active": "bool",
        "metadata_json": "text?",
        "created_at": "datetime",
        "updated_at": "datetime",
    },
    "AssetTypeCompetency": {
        "asset_type_id": "str:36",
        "competency_id": "str:36",
    },
    "AvailabilityRuleResourceClass": {
        "availability_rule_id": "str:36",
        "resource_class_code": "str:64",
    },
    "BusinessContact": {
        "id": "str:36",
        "display_name": "str:255",
        "email": "str:320?",
        "phone": "str:64?",
        "active": "bool",
        "source": "str:32",
        "external_system": "str:64?",
        "external_entity": "str:64?",
        "external_id": "str:128?",
        "version": "int",
        "created_at": "datetime",
        "updated_at": "datetime",
    },
    "CommunicationBatchRow": {
        "id": "str:36",
        "week_start": "date",
        "kind": "str:32",
        "snapshot_fingerprint": "str:64",
        "status": "str:32",
        "prepared_by": "str:255?",
        "prepared_at": "datetime",
        "approved_by": "str:255?",
        "approved_at": "datetime?",
        "communicated_by": "str:255?",
        "communicated_at": "datetime?",
        "cancelled_by": "str:255?",
        "cancelled_at": "datetime?",
        "drafts_provider": "str:64?",
        "drafts_created_count": "int",
        "drafts_created_by": "str:255?",
        "drafts_created_at": "datetime?",
        "model_version": "str:32",
        "project_snapshot_json": "text?",
    },
    "Competency": {
        "id": "str:36",
        "name": "str:255",
        "description": "text?",
        "active": "bool",
        "sort_order": "int",
        "resource_class_code": "str:64?",
        "resource_class_version": "int",
        "created_at": "datetime",
        "updated_at": "datetime",
    },
    "Project": {
        "id": "str:36",
        "erp_external_id": "str:128?",
        "number": "str:64",
        "name": "str:255",
        "client": "str:255?",
        "project_manager_external_id": "str:128?",
        "project_manager_name": "str:255?",
        "project_manager_contact_id": "str:36?",
        "operational_responsible_override_contact_id": "str:36?",
        "operational_responsible_override_version": "int",
        "co_managers_version": "int",
        "status": "str:32",
        "created_at": "datetime",
        "updated_at": "datetime",
    },
    "ProjectCoManager": {
        "project_id": "str:36",
        "business_contact_id": "str:36",
        "created_at": "datetime",
        "created_by_user_id": "str:36",
    },
    "RequestLine": {
        "id": "str:36",
        "workforce_request_id": "str:36",
        "position": "int",
        "kind": "str:32",
        "slot_count": "int",
        "required_resource_class": "str:64?",
        "required_competencies_snapshot": "text?",
        "desired_start": "date?",
        "desired_end": "date?",
        "desired_active_days": "decimal:12,2?",
        "estimated_hours": "decimal:12,2?",
        "estimated_hours_source": "str:32?",
        "default_hours_per_day": "decimal:12,2?",
        "confirmation": "str:32",
        "work_package_id": "str:36?",
        "task_catalog_item_id": "str:36?",
        "erp_task_code": "str:64?",
        "erp_task_label": "str:255?",
        "proposed_resource_id": "str:36?",
        "asset_type_id": "str:36?",
        "proposed_asset_id": "str:36?",
        "description": "text?",
        "active": "bool",
        "created_at": "datetime",
        "updated_at": "datetime",
    },
    "Resource": {
        "id": "str:36",
        "external_id": "str:128?",
        "name": "str:255",
        "email": "str:320?",
        "residence_city": "str:255?",
        "coordinator_contact_id": "str:36?",
        "resource_class": "str:64?",
        "competencies": "text?",
        "note": "text?",
        "active": "bool",
        "erp_status": "str:32?",
        "erp_active": "bool",
        "erp_department_description": "str:255?",
        "erp_department_code": "str:64?",
        "erp_employee_class": "str:64?",
        "erp_supervisor_external_id": "str:128?",
        "erp_phone": "str:64?",
        "erp_branch_code": "str:64?",
        "erp_contact_id": "int?",
        "sort_order": "int",
        "created_at": "datetime",
        "updated_at": "datetime",
    },
    "ResourceAvailabilityRule": {
        "id": "str:36",
        "legacy_id": "str:128?",
        "resource_id": "str:36?",
        "availability_type": "str:64",
        "start_date": "date?",
        "end_date": "date?",
        "weekdays": "str:64?",
        "start_time": "time?",
        "end_time": "time?",
        "note": "text?",
        "active": "bool",
        "created_at": "datetime",
        "updated_at": "datetime",
    },
    "ResourceClassConfig": {
        "code": "str:64",
        "label": "str:255",
        "average_hourly_cost_cad": "decimal:18,4?",
        "active": "bool",
        "version": "int",
        "created_at": "datetime",
        "updated_at": "datetime",
    },
    "ResourceCompetency": {
        "resource_id": "str:36",
        "competency_id": "str:36",
    },
    "ResourceRequirement": {
        "id": "str:36",
        "legacy_segment_id": "str:64?",
        "project_id": "str:36",
        "workforce_request_id": "str:36?",
        "source_request_line_id": "str:36?",
        "approved_task_catalog_item_id": "str:36?",
        "approved_operational_responsible_override_contact_id": "str:36?",
        "operational_responsible_override_contact_id": "str:36?",
        "captured_operational_responsible_contact_id": "str:36?",
        "captured_operational_responsible_source_type": "str:64?",
        "captured_operational_responsible_source_entity_id": "str:36?",
        "captured_operational_responsible_status": "str:32?",
        "captured_operational_responsible_diagnostics": "text?",
        "operational_responsibility_context_provenance": "str:32",
        "operational_responsibility_context_version": "int?",
        "approved_request_version": "int?",
        "approved_contact_context_status": "str:32",
        "approval_revision_id": "str:36?",
        "approved_entry_key": "str:512?",
        "approval_reference_status": "str:32",
        "assigned_resource_id": "str:36?",
        "start_date": "date",
        "end_date": "date",
        "planned_hours": "decimal:12,2",
        "desired_active_days": "int?",
        "load_profile": "str:32",
        "status": "str:32",
        "description": "text?",
        "source_effort_id": "str:128?",
        "required_resource_class": "str:64?",
        "required_competency": "str:128?",
        "required_competency_id": "str:36?",
        "planning_type": "str:32",
        "priority": "str:32",
        "outside_standard_hours_allowed": "bool",
        "confirmation": "str:32",
        "confirmation_overridden": "bool",
        "origin": "str:32",
        "created_by_external_id": "str:128?",
        "created_by_name": "str:255?",
        "created_at": "datetime",
        "updated_at": "datetime",
    },
    "Shift": {
        "id": "str:36",
        "legacy_allocation_id": "str:64?",
        "resource_requirement_id": "str:36",
        "resource_id": "str:36",
        "operational_responsible_override_contact_id": "str:36?",
        "work_date": "date",
        "hours": "decimal:12,2",
        "allocation_type": "str:32?",
        "source": "str:32",
        "locked": "bool",
        "outside_standard_hours": "bool",
        "confirmation": "str:32?",
        "note": "text?",
        "created_at": "datetime",
        "updated_at": "datetime",
    },
    "TaskCatalogEntry": {
        "id": "str:36",
        "project_number": "str:64",
        "task_code": "str:64",
        "label": "str:255",
        "status": "str:32",
        "active": "bool",
        "billing_rule": "str:128?",
        "allocation_rule": "str:128?",
        "completion_percent": "decimal:7,2?",
        "erp_created_at": "datetime?",
        "branch": "str:64?",
        "approver_name": "str:255?",
        "operational_responsible_contact_id": "str:36?",
        "coordinator_contact_id": "str:36?",
        "cv_enabled": "bool?",
        "time_entry_enabled": "bool?",
        "expenses_enabled": "bool?",
        "erp_task_id": "str:128?",
        "account_group": "str:64?",
        "cost_code": "str:128?",
        "inventory_id": "str:128?",
        "budget_amount_cad": "decimal:38,10?",
        "budget_actual_cad": "decimal:38,10?",
        "erp_budget_last_success_at": "datetime?",
        "budget_diagnostic": "str:64?",
        "workforce_eligible": "bool?",
        "resource_class_code": "str:64?",
        "average_hourly_cost_cad": "decimal:18,4?",
        "budget_hours": "decimal:38,18?",
        "workforce_diagnostics": "text?",
        "preferred_resource_id": "str:36?",
        "preferred_resource_version": "int",
        "created_at": "datetime",
        "updated_at": "datetime",
    },
    "WorkforceRequest": {
        "id": "str:36",
        "legacy_demand_number": "str:64?",
        "project_id": "str:36",
        "work_package_id": "str:36?",
        "erp_task_code": "str:64?",
        "erp_task_label": "str:255?",
        "requester_user_id": "str:36?",
        "requester_external_id": "str:128?",
        "requester_name": "str:255?",
        "operational_responsible_override_contact_id": "str:36?",
        "request_type": "str:64",
        "priority": "str:32",
        "confirmation": "str:32",
        "desired_start": "date?",
        "desired_end": "date?",
        "description": "text?",
        "site_client": "str:255?",
        "site_contact_name": "str:255?",
        "site_contact_phone": "str:64?",
        "include_project_manager_contact_phone": "bool",
        "project_manager_contact_phone": "str:64?",
        "location": "str:255?",
        "resource_count": "int",
        "required_competencies": "text?",
        "estimated_hours": "decimal:12,2?",
        "estimated_days": "decimal:12,2?",
        "proposed_resource_id": "str:36?",
        "status": "str:32",
        "cancellation_request_id": "str:36?",
        "cancellation_state": "str:16?",
        "cancellation_requested_by_user_id": "str:36?",
        "cancellation_requested_at": "datetime?",
        "cancellation_reason": "text?",
        "cancellation_resolved_by_user_id": "str:36?",
        "cancellation_resolved_at": "datetime?",
        "cancellation_resolution_comment": "text?",
        "approved_by_external_id": "str:128?",
        "approved_by_name": "str:255?",
        "approved_at": "datetime?",
        "approval_comment": "text?",
        "emergency_override_active": "bool",
        "emergency_override_reason": "text?",
        "emergency_override_by_name": "str:255?",
        "emergency_override_at": "datetime?",
        "aggregate_version": "int",
        "line_mode": "bool",
        "created_at": "datetime",
        "updated_at": "datetime",
    },
}

# Actual ORM FK targets, including explicitly unsupported nullable dependencies.
# A physical FK is not inferred from a name, alternate key or logical relation.
PHYSICAL_FKS = {
    "AppUser": {
        "erp_user_id": "erp_user_directory.user_id",
        "business_contact_id": "business_contacts.id",
    },
    "Asset": {
        "asset_type_id": "asset_types.id",
    },
    "AssetAllocation": {
        "asset_requirement_id": "asset_requirements.id",
        "asset_id": "assets.id",
        "operator_resource_id": "resources.id",
    },
    "AssetRequirement": {
        "project_id": "projects.id",
        "shift_id": "shifts.id",
        "resource_requirement_id": "resource_requirements.id",
        "context_resource_id": "resources.id",
        "workforce_request_id": "workforce_requests.id",
        "source_request_line_id": "request_lines.id",
        "source_period_id": "workforce_request_periods.id",
        "approval_revision_id": "request_approval_revisions.id",
        "asset_type_id": "asset_types.id",
    },
    "AssetTypeCompetency": {
        "asset_type_id": "asset_types.id",
        "competency_id": "competencies.id",
    },
    "AvailabilityRuleResourceClass": {
        "availability_rule_id": "resource_availability_rules.id",
        "resource_class_code": "resource_class_configs.code",
    },
    "Competency": {
        "resource_class_code": "resource_class_configs.code",
    },
    "Project": {
        "project_manager_contact_id": "business_contacts.id",
        "operational_responsible_override_contact_id": "business_contacts.id",
    },
    "ProjectCoManager": {
        "project_id": "projects.id",
        "business_contact_id": "business_contacts.id",
        "created_by_user_id": "app_users.id",
    },
    "RequestLine": {
        "workforce_request_id": "workforce_requests.id",
        "work_package_id": "work_packages.id",
        "task_catalog_item_id": "task_catalog_items.id",
        "proposed_resource_id": "resources.id",
        "asset_type_id": "asset_types.id",
        "proposed_asset_id": "assets.id",
    },
    "Resource": {
        "coordinator_contact_id": "business_contacts.id",
    },
    "ResourceAvailabilityRule": {
        "resource_id": "resources.id",
    },
    "ResourceCompetency": {
        "resource_id": "resources.id",
        "competency_id": "competencies.id",
    },
    "ResourceRequirement": {
        "project_id": "projects.id",
        "workforce_request_id": "workforce_requests.id",
        "source_request_line_id": "request_lines.id",
        "approved_task_catalog_item_id": "task_catalog_items.id",
        "approved_operational_responsible_override_contact_id": "business_contacts.id",
        "operational_responsible_override_contact_id": "business_contacts.id",
        "captured_operational_responsible_contact_id": "business_contacts.id",
        "approval_revision_id": "request_approval_revisions.id",
        "assigned_resource_id": "resources.id",
        "required_competency_id": "competencies.id",
    },
    "Shift": {
        "resource_requirement_id": "resource_requirements.id",
        "resource_id": "resources.id",
        "operational_responsible_override_contact_id": "business_contacts.id",
    },
    "TaskCatalogEntry": {
        "operational_responsible_contact_id": "business_contacts.id",
        "coordinator_contact_id": "business_contacts.id",
        "preferred_resource_id": "resources.id",
    },
    "WorkforceRequest": {
        "project_id": "projects.id",
        "work_package_id": "work_packages.id",
        "requester_user_id": "app_users.id",
        "operational_responsible_override_contact_id": "business_contacts.id",
        "proposed_resource_id": "resources.id",
        "cancellation_requested_by_user_id": "app_users.id",
        "cancellation_resolved_by_user_id": "app_users.id",
    },
}
LOGICAL_TARGETS = {
    "Resource": {"resource_class": ("ResourceClassConfig", "code")},
    "TaskCatalogEntry": {"project_number": ("Project", "number"),
                         "resource_class_code": ("ResourceClassConfig", "code")},
    "RequestLine": {"required_resource_class": ("ResourceClassConfig", "code")},
    "ResourceRequirement": {"required_resource_class": ("ResourceClassConfig", "code")},
}
UNSUPPORTED_RELATIONS = {
    "AppUser": {"erp_user_id"},
    "WorkforceRequest": {"work_package_id", "cancellation_requested_by_user_id",
                         "cancellation_resolved_by_user_id"},
    "RequestLine": {"work_package_id"},
    "ResourceRequirement": {"approval_revision_id"},
    "AssetRequirement": {"source_period_id", "approval_revision_id"},
}

# Physical uniqueness is separate from conservative nonunique collision scopes.
# Predicates are validated against actual metadata in the completed R1a tests.
FILTERED_UNIQUE = {
    "BusinessContact": {("external_system", "external_entity", "external_id"): "external_id IS NOT NULL"},
    "AppUser": {("issuer", "subject"): "issuer IS NOT NULL AND subject IS NOT NULL",
                ("business_contact_id",): "business_contact_id IS NOT NULL",
                ("employee_external_id",): "employee_external_id IS NOT NULL",
                ("erp_user_id",): "erp_user_id IS NOT NULL"},
    "Resource": {("external_id",): "external_id IS NOT NULL"},
    "TaskCatalogEntry": {("erp_task_id",): "erp_task_id IS NOT NULL"},
    "AssetRequirement": {("workforce_request_id", "approved_entry_key", "slot_index"): "origin = 'REQUEST'",
                         ("shift_id",): "origin = 'SHIFT_AD_HOC'"},
}
CONSERVATIVE_COLLISION = {}  # No nonunique Resource ownership exception.
# SQL Server unique indexes include one table-wide null slot for these keys.
UNFILTERED_NULL_UNIQUE = {
    "WorkforceRequest": ("legacy_demand_number",),
    "ResourceRequirement": ("legacy_segment_id",),
}

# Exact repository incoming FK inventory for the four catalogue profiles.
# These are physical preflight/cleanup obligations, not a deletion allowlist.
# A later adapter must independently inventory ALL deployed incoming references
# (including unsupported tables and logical consumers), abort on unexpected
# children, and delete only confirmed owned rows in reverse dependency order.
CATALOGUE_INCOMING_FKS = frozenset({
    ("task_catalog_preferred_resource_audit", "task_catalog_item_id", "task_catalog_items.id", None),
    ("work_packages", "task_catalog_item_id", "task_catalog_items.id", None),
    ("request_lines", "task_catalog_item_id", "task_catalog_items.id", None),
    ("resource_requirements", "approved_task_catalog_item_id", "task_catalog_items.id", None),
    ("approval_requirements", "task_catalog_item_id", "task_catalog_items.id", None),
    ("task_approval_scope_mappings", "task_catalog_item_id", "task_catalog_items.id", None),
    ("asset_type_competencies", "asset_type_id", "asset_types.id", None),
    ("assets", "asset_type_id", "asset_types.id", None),
    ("request_lines", "asset_type_id", "asset_types.id", None),
    ("asset_requirements", "asset_type_id", "asset_types.id", None),
    ("approval_requirements", "asset_type_id", "asset_types.id", None),
    ("asset_type_approval_scope_mappings", "asset_type_id", "asset_types.id", None),
    ("asset_approvers", "asset_id", "assets.id", None),
    ("asset_unavailability", "asset_id", "assets.id", None),
    ("request_lines", "proposed_asset_id", "assets.id", None),
    ("asset_allocations", "asset_id", "assets.id", None),
    ("approval_requirements", "proposed_asset_id", "assets.id", None),
})


def normalize_field(spec, value):
    """Canonical JSON representation; no lossy coercion or implicit defaults."""
    nullable = spec.endswith("?")
    spec = spec.removesuffix("?")
    if value is None:
        require(nullable, "REQUIRED_VALUE")
        return None
    if spec == "bool":
        return exact_bool(value)
    if spec == "int":
        require(type(value) is int and -(2**31) <= value < 2**31, "INVALID_INTEGER")
        return value
    if spec.startswith("decimal:"):
        precision, scale = map(int, spec.split(":")[1].split(","))
        require(type(value) is str and re.fullmatch(
            rf"-?(?:0|[1-9][0-9]{{0,{precision-scale-1}}})\.[0-9]{{{scale}}}", value) is not None,
                "INVALID_DECIMAL")
        require(value != "-0." + "0"*scale, "INVALID_DECIMAL")
        return value
    require(type(value) is str, "INVALID_STRING")
    if spec == "datetime":
        utc(value)
    elif spec in {"date", "time"}:
        pattern = r"[0-9]{4}-[0-9]{2}-[0-9]{2}" if spec == "date" else r"[0-9]{2}:[0-9]{2}:[0-9]{2}"
        require(re.fullmatch(pattern, value) is not None, "INVALID_TIME")
        try:
            (date if spec == "date" else time).fromisoformat(value)
        except ValueError:
            raise SafetyError("INVALID_TIME") from None
    elif spec.startswith("str:"):
        require(len(value) <= int(spec.split(":")[1]), "STRING_LENGTH")
    else:
        require(spec == "text", "UNSUPPORTED_TYPE")
    # Reject lone surrogates and embedded NUL; SQL comparison/roundtrip remains
    # a later physical obligation, not a property of this normalization.
    try:
        value.encode("utf-8")
    except UnicodeError:
        raise SafetyError("INVALID_STRING") from None
    require("\x00" not in value, "INVALID_STRING")
    return value


def normalize_managed_values(model, values):
    require(type(model) is str and model in ROW_COLUMNS, "MODEL_NOT_ALLOWED")
    fields(values, " ".join(ROW_COLUMNS[model]))
    result = {col: normalize_field(spec, values[col]) for col, spec in ROW_COLUMNS[model].items()}
    for col in MODELS[model][1]:
        if col in {"code", "resource_class_code"}:
            token(result[col], r"Q869[-_][A-Za-z0-9_-]{1,58}")
        else:
            uuid_text(result[col])
    for col in UNSUPPORTED_RELATIONS.get(model, ()):
        require(result[col] is None, "UNSUPPORTED_RELATION")
    for col, target in PHYSICAL_FKS.get(model, {}).items():
        if result[col] is not None:
            if target == "resource_class_configs.code":
                token(result[col], r"Q869[-_][A-Za-z0-9_-]{1,58}")
            else:
                uuid_text(result[col])
    if "created_at" in result and "updated_at" in result:
        require(result["created_at"] <= result["updated_at"], "INVALID_TIME_ORDER")
    return result


def managed_row_digest(model, values):
    return digest({"schema_version": 3, "model": model,
                   "values": normalize_managed_values(model, values)})


def derived_identity(model, values):
    identity = dict(model=model, key={col: values[col] for col in MODELS[model][1]})
    row_key(identity)
    return identity


def relationship_targets(model):
    """Column -> (model, target column, physical/logical), excluding blocked FKs."""
    tables = {entry[0]: name for name, entry in MODELS.items()}
    result = {}
    for col, target in PHYSICAL_FKS.get(model, {}).items():
        if col in UNSUPPORTED_RELATIONS.get(model, ()):
            continue
        table, column = target.split(".")
        require(table in tables, "UNSUPPORTED_RELATION")
        result[col] = (tables[table], column, "PHYSICAL")
    for col, (parent, column) in LOGICAL_TARGETS.get(model, {}).items():
        require(col not in result, "CONTRADICTORY_SCHEMA")
        result[col] = (parent, column, "LOGICAL")
    return result


def derived_alternate_keys(model, values):
    """Applicable physical unique keys only; never a proof of SQL collation."""
    keys = []
    for columns in MODELS[model][2]:
        if model in {"BusinessContact", "Resource"} and values["external_id"] is None:
            continue
        if model == "AppUser" and any(values[col] is None for col in columns):
            continue
        if model == "TaskCatalogEntry" and columns == ("erp_task_id",) and values["erp_task_id"] is None:
            continue
        if model == "AssetRequirement":
            if (columns == ("shift_id",) and values["origin"] != "SHIFT_AD_HOC" or
                    columns != ("shift_id",) and values["origin"] != "REQUEST"):
                continue
        if columns != UNFILTERED_NULL_UNIQUE.get(model):
            require(all(values[col] is not None for col in columns), "MISSING_ALTERNATE_KEY")
        keys.append({col: values[col] for col in columns})
    return keys


def derived_collision_keys(model, values):
    return [{col: values[col] for col in columns}
            for columns in CONSERVATIVE_COLLISION.get(model, ())
            if all(values[col] is not None for col in columns)]


def exact_views(actual, expected, code):
    require(type(actual) is list, code)
    serialized = [canonical(item) for item in actual]
    require(len(serialized) == len(set(serialized)) and
            set(serialized) == {canonical(item) for item in expected}, code)


def reconcile_managed_graph(rows):
    """Pure managed-row structure and graph. Profile rules are a separate gate.

    No physical ownership or absence is established. The eventual v3 entry point
    must call both this and all accepted model/profile, authority and probe checks.
    """
    require(type(rows) is list and bool(rows), "EMPTY_PLAN")
    by_key = {}
    uniques = set()
    conservative_uniques = set()
    collision_groups = {}
    for row in rows:
        fields(row, "identity values alternate_keys collision_keys references expected_row_digest")
        key = row_key(row["identity"])
        model = row["identity"]["model"]
        values = normalize_managed_values(model, row["values"])
        require(canonical(row["identity"]) == canonical(derived_identity(model, values)), "IDENTITY_MISMATCH")
        require(key not in by_key, "DUPLICATE_ROW")
        require(row["expected_row_digest"] == managed_row_digest(model, values), "ROW_DIGEST_MISMATCH")
        exact_views(row["alternate_keys"], derived_alternate_keys(model, values), "ALTERNATE_VIEW_MISMATCH")
        exact_views(row["collision_keys"], derived_collision_keys(model, values), "COLLISION_VIEW_MISMATCH")
        for alternate in row["alternate_keys"]:
            signature = digest([model, alternate])
            require(signature not in uniques, "ALTERNATE_COLLISION")
            uniques.add(signature)
            # Conservative in-plan screening is a rejection safeguard only.
            # Never equate Python comparison with deployed SQL collation.
            # Keep model scope: equal employee IDs across tables can be valid links.
            if model in {"TaskCatalogEntry", "AssetType", "Asset", "Resource",
                         "WorkforceRequest", "ResourceRequirement"}:
                conservative = digest([model, {
                    col: val.casefold().rstrip(" ") if isinstance(val, str) else val
                    for col, val in alternate.items()}])
                code = ("CATALOGUE_COLLATION_COLLISION"
                        if model in {"TaskCatalogEntry", "AssetType", "Asset"}
                        else "PHYSICAL_KEY_COLLATION_COLLISION")
                require(conservative not in conservative_uniques, code)
                conservative_uniques.add(conservative)
        for collision in row["collision_keys"]:
            collision_groups.setdefault(digest([model, collision]), []).append(key)
        by_key[key] = (model, values, row)
    # Index exact canonical target values once. This is not a SQL collation
    # index and cannot certify physical absence or uniqueness.
    target_columns = {(parent_model, target_column)
                      for model in MODELS
                      for parent_model, target_column, _ in relationship_targets(model).values()}
    targets = {}
    for key, (model, values, _) in by_key.items():
        for target_model, column in target_columns:
            if model == target_model:
                targets.setdefault((model, column, canonical(values[column])), []).append(key)
    dependencies = {key: set() for key in by_key}
    for key, (model, values, row) in by_key.items():
        expected = []
        for col, (parent_model, target_column, kind) in relationship_targets(model).items():
            if values[col] is None:
                continue
            parents = targets.get((parent_model, target_column, canonical(values[col])), ())
            require(len(parents) == 1 and parents[0] != key, "UNOWNED_REFERENCE")
            parent_key = parents[0]
            parent_values = by_key[parent_key][1]
            expected.append(dict(column=col, target_column=target_column, kind=kind,
                                 identity=derived_identity(parent_model, parent_values)))
            dependencies[key].add(parent_key)
        exact_views(row["references"], expected, "REFERENCE_VIEW_MISMATCH")
    remaining = {key: set(edges) for key, edges in dependencies.items()}
    ordered = []
    while remaining:
        ready = sorted(key for key, edges in remaining.items() if not edges)
        require(bool(ready), "DEPENDENCY_CYCLE")
        ordered.extend(ready)
        for key in ready:
            del remaining[key]
        for edges in remaining.values():
            edges.difference_update(ready)
    return by_key, tuple(ordered), collision_groups


# Development checkpoint: only reviewed profiles may enter structural authority.
# Remaining profile semantics must be completed and independently tested before
# publication; this candidate is intentionally not yet eligible for a PR update.
REVIEWED_PROFILES = frozenset({
    "Project", "BusinessContact", "AppUser", "ResourceClassConfig", "Competency",
    "Resource", "ResourceCompetency", "ProjectCoManager", "CommunicationBatchRow",
    "TaskCatalogEntry", "AssetType", "Asset", "AssetTypeCompetency",
})


def _null(values, *columns):
    require(all(values[col] is None for col in columns), "UNSUPPORTED_VALUE")


def _synthetic(value, *, nullable=False):
    if nullable and value is None:
        return
    token(value, r"[Qq]869[-_][A-Za-z0-9_.-]{1,123}")


def _synthetic_email(value):
    if value is None:
        return
    # No deliverable identity. A namespace-only string can intentionally model
    # malformed address diagnostics, not an actual external account.
    require(re.fullmatch(r"[Qq]869[-_][A-Za-z0-9_.-]{1,123}(?:@example\.invalid)?", value)
            is not None, "UNSAFE_EMAIL")


def _nonnegative(value):
    require(value is None or Decimal(value) >= 0, "INVALID_RANGE")


def _positive(value):
    require(value is not None and Decimal(value) > 0, "INVALID_RANGE")


def _window(values, start, end):
    require(values[start] is None or values[end] is None or values[start] <= values[end],
            "INVALID_DATE_WINDOW")


def _line_entry(values):
    # Actual domain EnvelopeEntryIdentity.stable_key for a line with no period.
    # Period authority is unsupported, and the v3 manifest cannot fabricate it.
    expected = json.dumps(["LINE", values["source_request_line_id"], None],
                          ensure_ascii=False, separators=(",", ":"))
    require(values["approved_entry_key"] == expected, "ENTRY_KEY_MISMATCH")


def validate_asset_origin(values, lookup):
    """Structural origin rules; final profile/application review still required.

    lookup(model, primary_key_column_value) must return an already-owned row.
    """
    origin = values["origin"]
    require(origin in {"REQUEST", "SHIFT_AD_HOC", "PROJECT_DIRECT", "SEGMENT", "RESOURCE_PERIOD"},
            "INVALID_ORIGIN")
    require(type(values["slot_index"]) is int and values["slot_index"] >= 0, "INVALID_SLOT")
    _null(values, "source_period_id", "approval_revision_id")
    _window(values, "start_date", "end_date")
    if values["usage_hours"] is not None:
        _positive(values["usage_hours"])
    require(values["end_date"] is not None or
            origin == "RESOURCE_PERIOD" and values["resource_period_mode"] == "CONTINUOUS",
            "INVALID_DATE_WINDOW")
    if origin == "RESOURCE_PERIOD":
        require(values["context_resource_id"] is not None and
                values["resource_period_mode"] in {"BOUNDED", "CONTINUOUS"}, "INVALID_ORIGIN")
        _null(values, "shift_id", "resource_requirement_id", "workforce_request_id",
              "source_request_line_id", "approved_entry_key")
    else:
        require(values["project_id"] is not None, "INVALID_ORIGIN")
        _null(values, "context_resource_id", "resource_period_mode")
        if origin == "REQUEST":
            _null(values, "shift_id", "resource_requirement_id")
            require(values["workforce_request_id"] is not None and
                    values["source_request_line_id"] is not None, "INVALID_ORIGIN")
            request = lookup("WorkforceRequest", values["workforce_request_id"])
            line = lookup("RequestLine", values["source_request_line_id"])
            require(request["project_id"] == values["project_id"] and
                    line["workforce_request_id"] == values["workforce_request_id"] and
                    line["kind"] == "ASSET" and line["asset_type_id"] == values["asset_type_id"] and
                    values["slot_index"] < line["slot_count"], "ORIGIN_CONTEXT_MISMATCH")
            _line_entry(values)
            # This is only legacy/no-revision representation. Positive captured
            # approval is deferred to R1b and cannot be inferred from the key.
        else:
            _null(values, "workforce_request_id", "source_request_line_id", "approved_entry_key")
            if origin == "SHIFT_AD_HOC":
                require(values["shift_id"] is not None, "INVALID_ORIGIN")
                _null(values, "resource_requirement_id")
                shift = lookup("Shift", values["shift_id"])
                requirement = lookup("ResourceRequirement", shift["resource_requirement_id"])
                require(requirement["project_id"] == values["project_id"], "ORIGIN_CONTEXT_MISMATCH")
            elif origin == "SEGMENT":
                require(values["resource_requirement_id"] is not None, "INVALID_ORIGIN")
                _null(values, "shift_id")
                requirement = lookup("ResourceRequirement", values["resource_requirement_id"])
                require(requirement["project_id"] == values["project_id"], "ORIGIN_CONTEXT_MISMATCH")
            else:
                _null(values, "shift_id", "resource_requirement_id")


def _employee_scope(value, scenarios=(), *, nullable=True):
    """Bound synthetic keys; B07 alone can intentionally contain inexact text.

    Do not normalize these values or infer deployed collation equivalence.
    The prefix remains synthetic even for the deliberate inexact cases.
    """
    if nullable and value is None:
        return
    if tuple(scenarios) == ("B07",):
        token(value, r"[Qq]869[-_][A-Za-z0-9_.\-À-ÖØ-öø-ÿ]{1,119} {0,4}")
    else:
        _synthetic(value)


def validate_model_profile(model, values, lookup, *, scenarios=(), week_start=None):
    """Bounded reviewed profiles, with unfinished profiles explicitly blocked."""
    if model == "BusinessContact":
        _synthetic(values["display_name"]); _synthetic_email(values["email"])
        _null(values, "phone")
        require(values["version"] >= 1, "INVALID_VERSION")
        if values["external_id"] is not None:
            _employee_scope(values["external_id"], scenarios)
            require(values["external_system"] in {"RESOURCEPLANNER", "ACUMATICA"} and
                    values["external_entity"] in {"EMPLOYEE", "CONTACT", "USER"}, "INVALID_IDENTITY")
        else:
            _null(values, "external_system", "external_entity")
        require(values["source"] in {"LOCAL", "ACUMATICA"}, "INVALID_SOURCE")
    elif model == "AppUser":
        _synthetic(values["display_name"]); _synthetic_email(values["email"])
        require(values["roles_json"] == "[]", "OPERATIONAL_ROLES_PROHIBITED")
        _null(values, "erp_user_id")
        require((values["issuer"] is None) == (values["subject"] is None), "INCOMPLETE_OIDC_IDENTITY")
        for key in ("issuer", "subject"):
            _synthetic(values[key], nullable=True)
        _employee_scope(values["employee_external_id"], scenarios)
    elif model == "Project":
        _synthetic(values["number"]); _synthetic(values["name"])
        _null(values, "erp_external_id")
        # The ERP manager employee key is an independent identity root, not a
        # foreign key to a Resource or BusinessContact. Missing/ambiguous
        # matching authority is deliberately exercisable by B-group scenarios.
        _employee_scope(values["project_manager_external_id"], scenarios)
        for key in ("client", "project_manager_name"):
            _synthetic(values[key], nullable=True)
        require(values["co_managers_version"] >= 1 and
                values["operational_responsible_override_version"] >= 1, "INVALID_VERSION")
        require(values["status"] == "active", "UNSUPPORTED_PROJECT_STATUS")
    elif model == "ResourceClassConfig":
        _synthetic(values["label"]); _nonnegative(values["average_hourly_cost_cad"])
        require(values["version"] >= 1, "INVALID_VERSION")
    elif model == "Competency":
        _synthetic(values["name"]); _synthetic(values["description"], nullable=True)
        require(values["resource_class_version"] >= 1 and values["sort_order"] >= 0, "INVALID_RANGE")
    elif model == "Resource":
        _synthetic(values["name"]); _synthetic_email(values["email"])
        _employee_scope(values["external_id"], scenarios)
        _null(values, "residence_city", "competencies", "note", "erp_status",
              "erp_department_description", "erp_department_code", "erp_employee_class",
              "erp_supervisor_external_id", "erp_phone", "erp_branch_code", "erp_contact_id")
        require(values["sort_order"] >= 0, "INVALID_RANGE")
    elif model == "CommunicationBatchRow":
        for key in ("kind", "status", "model_version"):
            require(values[key] == PROBE_VALUES[key], "NONOPERATIONAL_PROBE_REQUIRED")
        sha(values["snapshot_fingerprint"])
        require(values["project_snapshot_json"] is not None, "PROBE_PAYLOAD_REQUIRED")
        _null(values, "prepared_by", "approved_by", "approved_at", "communicated_by",
              "communicated_at", "cancelled_by", "cancelled_at", "drafts_provider",
              "drafts_created_by", "drafts_created_at")
        require(values["drafts_created_count"] == 0, "NONOPERATIONAL_PROBE_REQUIRED")
    elif model == "TaskCatalogEntry":
        # Local owned project-scoped task only; never an ERP-linked budget row.
        _synthetic(values["label"])
        # Local task codes are scoped by the exact owned Project.number, not
        # global employee/ERP identities. Numeric and bounded textual codes
        # are supported without manufacturing ERP TaskID provenance.
        token(values["task_code"], r"[A-Za-z0-9_.-]{1,64}")
        # The file-source active predicate recognizes these four aliases.
        # Admit the explicit inactive fixture variants, not arbitrary statuses.
        active_statuses = {"actif", "active", "ouvert", "open"}
        status = values["status"].casefold()
        require(status in active_statuses | {"inactif", "inactive"}, "UNSUPPORTED_TASK_STATUS")
        require(values["active"] == (status in active_statuses), "TASK_STATUS_MISMATCH")
        require(values["preferred_resource_version"] >= 1, "INVALID_VERSION")
        _null(values, "erp_task_id", "billing_rule", "allocation_rule",
              "completion_percent", "erp_created_at", "branch", "approver_name",
              "cv_enabled", "time_entry_enabled", "expenses_enabled",
              "account_group", "cost_code", "inventory_id", "budget_amount_cad",
              "budget_actual_cad", "erp_budget_last_success_at", "budget_diagnostic",
              "average_hourly_cost_cad", "budget_hours", "workforce_diagnostics")
    elif model == "AssetType":
        _synthetic(values["code"]); _synthetic(values["label"])
        # ORM null and the catalogue service's canonical empty object are
        # both non-authoritative. No arbitrary metadata/operational state.
        require(values["metadata_json"] in (None, "{}"), "UNSUPPORTED_VALUE")
        require(values["category"] in {"VEHICLE", "EQUIPMENT", "TOOL", "WORKCENTER"}
                and values["occupancy_policy"] == "EXCLUSIVE_DAY"
                and values["qualification_policy"] == "ANY_ASSIGNED_WORKFORCE",
                "UNSUPPORTED_ASSET_POLICY")
    elif model == "Asset":
        _synthetic(values["code"]); _synthetic(values["label"])
        require(values["metadata_json"] in (None, "{}"), "UNSUPPORTED_VALUE")
        # Persisted asset and type activity are independent. A historical
        # active asset may reference a subsequently deactivated owned type.
    elif model == "AssetTypeCompetency":
        # The full composite identity and both physical parents are checked by
        # reconcile_managed_graph; there is no other persisted field. Existing
        # memberships can remain after the competency becomes inactive.
        pass
    elif model == "ResourceAvailabilityRule":
        _null(values, "legacy_id")
        _synthetic(values["note"], nullable=True)
        _window(values, "start_date", "end_date")
        require(values["availability_type"] in {"Horaire standard", "Jour férié"},
                "UNSUPPORTED_AVAILABILITY_TYPE")
        if values["weekdays"] is not None:
            weekdays = values["weekdays"].split(",")
            require(len(weekdays) == len(set(weekdays)) and
                    set(weekdays) <= {"Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"},
                    "INVALID_WEEKDAYS")
        if values["availability_type"] == "Horaire standard":
            require(values["resource_id"] is not None and values["start_time"] is not None
                    and values["end_time"] is not None and values["start_time"] < values["end_time"],
                    "INVALID_STANDARD_SCHEDULE")
        else:
            _null(values, "start_time", "end_time")
            require(values["start_date"] is not None and values["end_date"] is not None,
                    "INVALID_HOLIDAY_WINDOW")
            if values["resource_id"] is None:
                # Global rules are never isolated by a synthetic ID. Bound
                # their dates to the exclusively reserved week; physical
                # applicability/background verification remains mandatory.
                require(week_start is not None, "GLOBAL_RULE_SCOPE_REQUIRED")
                week_end = (date.fromisoformat(week_start) + timedelta(days=6)).isoformat()
                require(week_start <= values["start_date"] <= values["end_date"] <= week_end,
                        "GLOBAL_RULE_SCOPE_REQUIRED")
    elif model == "AvailabilityRuleResourceClass":
        rule = lookup("ResourceAvailabilityRule", values["availability_rule_id"])
        require(rule["availability_type"] == "Jour férié" and rule["resource_id"] is None,
                "UNSUPPORTED_AVAILABILITY_CLASS_SCOPE")
    elif model == "ResourceRequirement":
        _null(values, "approval_revision_id", "approved_entry_key", "approved_request_version")
        require(values["approval_reference_status"] in {"LEGACY_UNKNOWN", "NOT_APPLICABLE"} and
                values["approved_contact_context_status"] != "CAPTURED" and
                values["operational_responsibility_context_provenance"] != "APPROVAL_CAPTURE",
                "CAPTURED_APPROVAL_DEFERRED")
        _positive(values["planned_hours"]); _window(values, "start_date", "end_date")
        require(values["workforce_request_id"] is not None or values["origin"] in {"QUICK_SHIFT", "AD_HOC"},
                "INVALID_ORIGIN")
        if values["workforce_request_id"] is not None:
            request = lookup("WorkforceRequest", values["workforce_request_id"])
            require(request["project_id"] == values["project_id"], "ORIGIN_CONTEXT_MISMATCH")
        if values["source_request_line_id"] is not None:
            line = lookup("RequestLine", values["source_request_line_id"])
            require(line["workforce_request_id"] == values["workforce_request_id"], "ORIGIN_CONTEXT_MISMATCH")
    elif model == "AssetRequirement":
        validate_asset_origin(values, lookup)
    # This gate is intentional in the recoverable development candidate.
    # Do not remove before remaining profiles and conformance are complete.
    require(model in REVIEWED_PROFILES, "R1A_PROFILE_REVIEW_REQUIRED")


def _offline_validate_ownership_structure(plan):
    """Private offline structural envelope for historical safety regressions."""
    _reject_pending_impact_document(plan)
    fields(plan, "schema_version ownership_contract run_id source_head source_tree target tier scenarios week_start rows resource_multiplicity probe")
    require(type(plan["schema_version"]) is int and plan["schema_version"] == 3, "VERSION")
    uuid_text(plan["run_id"]); sha(plan["source_head"], 40); sha(plan["source_tree"], 40)
    validate_target(plan["target"])
    require(type(plan["tier"]) is str and plan["tier"] in TIERS, "PLAN_AUTHORITY")
    require(type(plan["scenarios"]) is list and bool(plan["scenarios"]) and
            all(type(x) is str and x in SCENARIOS for x in plan["scenarios"]) and
            len(set(plan["scenarios"])) == len(plan["scenarios"]), "PLAN_SCENARIOS")
    normalize_field("date", plan["week_start"])
    require(date.fromisoformat(plan["week_start"]).weekday() == 0, "INVALID_WEEK")
    rows, ordered, _ = reconcile_managed_graph(plan["rows"])

    def lookup(model, identity):
        key = row_key(dict(model=model, key={MODELS[model][1][0]: identity}))
        require(key in rows, "UNOWNED_REFERENCE")
        return rows[key][1]

    for model, values, _ in rows.values():
        validate_model_profile(model, values, lookup, scenarios=plan["scenarios"],
                               week_start=plan["week_start"])

    # The retained field is a checked empty representation, never permission
    # to own physically impossible duplicate external IDs.
    exact_views(plan["resource_multiplicity"], [], "MULTIPLICITY_VIEW_MISMATCH")
    probes = [(values, row) for model, values, row in rows.values() if model == "CommunicationBatchRow"]
    scenarios = set(plan["scenarios"]) & PROBE_SCENARIOS
    if scenarios:
        require(len(probes) == 1, "PROBE_PLAN_BINDING")
        values, row = probes[0]
        p = plan["probe"]
        fields(p, "mode identity week_start snapshot_fingerprint payload_digest " + " ".join(PROBE_VALUES))
        require(type(p["mode"]) is str and p["mode"] in {"ROLLBACK_ONLY", "COMMITTED_STORAGE_ONLY"} and
                (p["mode"] != "ROLLBACK_ONLY" or scenarios <= ROLLBACK_SCENARIOS), "INVALID_PROBE_MODE")
        require(canonical(p["identity"]) == canonical(row["identity"]) and
                all(type(p[key]) is type(value) and p[key] == value for key, value in PROBE_VALUES.items()) and
                p["week_start"] == values["week_start"] == plan["week_start"] and
                p["snapshot_fingerprint"] == values["snapshot_fingerprint"] and
                p["payload_digest"] == digest(values["project_snapshot_json"]) and
                not row["references"], "PROBE_ROW_MISMATCH")
    else:
        require(not probes and plan["probe"] is None, "PROBE_NOT_AUTHORIZED")
    return rows, ordered


def _offline_validate_plan(a, plan, *, bound=True):
    a = _offline_validate_approval(a)
    rows, _ = _offline_validate_ownership_structure(plan)
    require(plan["source_head"] == a["source_head"] and plan["source_tree"] == a["source_tree"] and
            plan["target"] == a["target"] and plan["week_start"] == a["scope"]["week_start"] and
            any(g["tier"] == plan["tier"] for g in a["grants"]), "PLAN_AUTHORITY")
    require(all(dict(scenario=x, tier=plan["tier"]) in a["grants"] for x in plan["scenarios"]),
            "PLAN_SCENARIOS")
    for scenario in plan["scenarios"]:
        _offline_scope_expectation(a, scenario, plan["tier"])
    counts = {}
    for model, _, _ in rows.values():
        counts[model] = counts.get(model, 0) + 1
        require(counts[model] <= a["fixture_limits"][plan["tier"]].get(model, 0), "FIXTURE_LIMIT")
    if plan["probe"] is not None:
        permit = a["probe_permit"]
        scenarios = set(plan["scenarios"]) & PROBE_SCENARIOS
        require(permit is not None and scenarios <= set(permit["scenarios"]) and
                plan["run_id"] == permit["run_id"] and plan["probe"]["mode"] == permit["mode"] and
                digest(plan) == permit["manifest_digest"], "PROBE_PLAN_BINDING")
    if bound:
        require(a["manifest_digest"] is not None and digest(plan) == a["manifest_digest"], "PLAN_DIGEST_MISMATCH")
    return set(rows)


def _offline_authorize_mutation(a, plan, observation, preflight, env, now, *, recovery=False):
    # Private offline observation simulation ONLY; never mutation authority.
    a = _offline_validate_approval(a); validate_configuration(env, a["target"], a["routing"]); verify_source(a, observation)
    _offline_validate_preflight(a, preflight); _offline_authorize_window(a, now, recovery=recovery)
    _offline_validate_plan(a, plan)
    if not recovery:
        require(preflight["active_probe_count"] == 0, "ACTIVE_PROBE_CONFLICT")
        if plan["probe"] is not None:
            _offline_authorize_probe_window(a, now)


STATES = {
    "PLANNED": {"SETUP_PENDING", "RECOVERY_REQUIRED"},
    "SETUP_PENDING": {"COMMITTED", "RECOVERY_REQUIRED"},
    "COMMITTED": {"RUNNING", "CLEANUP_PENDING", "RECOVERY_REQUIRED"},
    "RUNNING": {"CLEANUP_PENDING", "RECOVERY_REQUIRED"},
    "CLEANUP_PENDING": {"VERIFIED_CLEAN", "RECOVERY_REQUIRED"},
    "RECOVERY_REQUIRED": {"CLEANUP_PENDING"}, "VERIFIED_CLEAN": set(),
}


def _offline_initial_journal(plan):
    _offline_validate_ownership_structure(plan)
    return dict(schema_version=1, plan_digest=digest(plan), run_id=plan["run_id"], revision=0,
                state="PLANNED", owned=[], pending=[], uncertain=False, history=[])


def _offline_validate_journal(plan, journal):
    rows, _ = _offline_validate_ownership_structure(plan)
    fields(journal, "schema_version plan_digest run_id revision state owned pending uncertain history")
    require(type(journal["schema_version"]) is int and journal["schema_version"] == 1 and
            journal["plan_digest"] == digest(plan) and journal["run_id"] == plan["run_id"] and
            type(journal["revision"]) is int and journal["revision"] >= 0 and
            type(journal["state"]) is str and journal["state"] in STATES, "JOURNAL_BINDING")
    keys = set(rows)
    for name in ("owned", "pending"):
        values = journal[name]
        require(type(values) is list and all(type(k) is str and k in keys for k in values) and
                len(values) == len(set(values)), "JOURNAL_KEYS")
    exact_bool(journal["uncertain"])
    require(type(journal["history"]) is list and len(journal["history"]) == journal["revision"], "JOURNAL_HISTORY")
    previous_state = "PLANNED"
    for rev, event in enumerate(journal["history"], 1):
        fields(event, "revision state owned pending uncertain observation_digest")
        require(type(event["revision"]) is int and event["revision"] == rev and type(event["state"]) is str and event["state"] in STATES[previous_state], "JOURNAL_HISTORY")
        for name in ("owned", "pending"):
            require(type(event[name]) is list and all(type(k) is str and k in keys for k in event[name]) and len(event[name]) == len(set(event[name])), "JOURNAL_HISTORY")
        exact_bool(event["uncertain"])
        if event["observation_digest"] is not None:
            sha(event["observation_digest"])
        previous_state = event["state"]
    if journal["history"]:
        require(all(journal[name] == journal["history"][-1][name] for name in ("revision", "state", "owned", "pending", "uncertain")), "JOURNAL_HISTORY")
    else:
        require(journal == _offline_initial_journal(plan), "JOURNAL_HISTORY")
    require(journal["state"] != "VERIFIED_CLEAN" or not (journal["owned"] or journal["pending"] or journal["uncertain"]), "FALSE_CLEAN")
    return keys


def _offline_transition(plan, journal, state, *, confirmed=(), pending=(), independent=False, uncertain=False, observations=None):
    keys = _offline_validate_journal(plan, journal)
    require(type(state) is str and state in STATES[journal["state"]], "ILLEGAL_TRANSITION")
    require(type(independent) is bool and type(uncertain) is bool, "INVALID_BOOLEAN")
    confirmed, pending = set(confirmed), set(pending)
    require(confirmed <= keys and pending <= keys, "UNOWNED_MUTATION")
    old_owned = set(journal["owned"])
    if state == "SETUP_PENDING":
        require(not _offline_reconcile(plan, journal, observations), "PREEXISTING_ROW")
        require(pending == keys and not confirmed and not uncertain, "SETUP_INTENT_REQUIRED")
    elif state == "COMMITTED":
        # Check independent physical outcome against the exact recorded setup intent.
        require(type(observations) is dict and set(observations) == keys, "MISSING_OWNERSHIP_EVIDENCE")
        for row in plan["rows"]:
            obs = observations[row_key(row["identity"])]
            fields(obs, "exists actual_digest alternate_collision unexpected_references independent transaction_confirmed")
            require(obs["exists"] is True and obs["independent"] is True and obs["transaction_confirmed"] is True and
                    obs["actual_digest"] == row["expected_row_digest"] and obs["alternate_collision"] is False and obs["unexpected_references"] is False, "OWNERSHIP_NOT_CONFIRMED")
        require(independent and confirmed == set(journal["pending"]) == keys and not pending and not uncertain, "OWNERSHIP_NOT_CONFIRMED")
    elif state == "RUNNING":
        require(confirmed == old_owned == keys and not pending and not uncertain and not journal["uncertain"], "OWNERSHIP_NOT_CONFIRMED")
    elif state == "CLEANUP_PENDING":
        require(_offline_reconcile(plan, journal, observations) == old_owned, "RECOVERY_UNCERTAIN")
        require(independent and not journal["uncertain"] and not uncertain and confirmed == old_owned and pending == old_owned, "RECOVERY_UNCERTAIN")
    elif state == "VERIFIED_CLEAN":
        require(not _offline_reconcile(plan, journal, observations), "RESIDUAL_ROWS")
        require(independent and not confirmed and not pending and not uncertain and not journal["uncertain"], "FALSE_CLEAN")
    else:
        require(confirmed == old_owned and pending == set(journal["pending"]), "RECOVERY_LOST_INTENT")
        uncertain = uncertain or journal["uncertain"] or journal["state"] in {"SETUP_PENDING", "CLEANUP_PENDING"}
    event = dict(revision=journal["revision"]+1, state=state, owned=sorted(confirmed),
                 pending=sorted(pending), uncertain=uncertain,
                 observation_digest=None if observations is None else digest(observations))
    return dict(journal, revision=event["revision"], state=state, owned=event["owned"],
                pending=event["pending"], uncertain=uncertain, history=journal["history"]+[event])


def _offline_reconcile(plan, journal, observations):
    """Return only proven owned row digests; never infer ownership from namespace.

    Unknown commit, partial cleanup, or missing physical evidence is terminal here.
    Q2b must establish actual durable independently verified transaction evidence.
    """
    keys = _offline_validate_journal(plan, journal)
    require(not journal["uncertain"], "RECOVERY_UNCERTAIN")
    require(type(observations) is dict and set(observations) == keys, "MISSING_OWNERSHIP_EVIDENCE")
    owned = set(journal["owned"])
    deletable = set()
    for row in plan["rows"]:
        key = row_key(row["identity"])
        obs = observations[key]
        fields(obs, "exists actual_digest alternate_collision unexpected_references independent transaction_confirmed")
        require(obs["independent"] is True and obs["alternate_collision"] is False and obs["unexpected_references"] is False, "COLLISION_OR_REFERENCE")
        if exact_bool(obs["exists"]):
            require(key in owned and obs["transaction_confirmed"] is True and obs["actual_digest"] == row["expected_row_digest"], "OWNERSHIP_NOT_CONFIRMED")
            deletable.add(key)
        else:
            require(obs["actual_digest"] is None and obs["transaction_confirmed"] is False, "CONTRADICTORY_OBSERVATION")
            require(key not in owned or journal["state"] == "CLEANUP_PENDING", "UNEXPECTED_MISSING_ROW")
    return frozenset(deletable)


def _offline_store_journal(path, plan, *, previous=None, state=None, **transition_evidence):
    """Single local writer; durable replace with stale-revision check. Never auto-break lock."""
    record = _offline_initial_journal(plan) if previous is None else _offline_transition(plan, previous, state, **transition_evidence)
    _offline_validate_journal(plan, record)
    path = Path(path)
    lock = path.with_name(path.name + ".lock")
    temp = None
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except OSError:
        raise SafetyError("JOURNAL_LOCKED") from None
    try:
        os.close(fd)
        if previous is None:
            require(not path.exists() and record == _offline_initial_journal(plan), "JOURNAL_CONFLICT")
        else:
            _offline_validate_journal(plan, previous)
            require(read_json(path) == previous and record["revision"] == previous["revision"]+1 and
                    record["state"] in STATES[previous["state"]], "JOURNAL_CONFLICT")
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".q869-", delete=False) as stream:
            temp = Path(stream.name)
            stream.write(canonical(record)); stream.flush(); os.fsync(stream.fileno())
        os.replace(temp, path)
        dir_fd = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    except OSError:
        raise SafetyError("JOURNAL_DURABILITY_UNCERTAIN") from None
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
        lock.unlink(missing_ok=True)
    return record


def _offline_validate_restart(a, plan, journal, observed, now):
    """Offline restart gate only. No restart, connection or physical reconciliation."""
    a = _offline_validate_approval(a)
    _offline_authorize_window(a, now, recovery=True)
    _offline_validate_plan(a, plan)
    _offline_validate_journal(plan, journal)
    require(journal["state"] == "VERIFIED_CLEAN" and not journal["uncertain"] and
            not journal["owned"] and not journal["pending"], "RESTART_NOT_CLEAN")
    fields(observed, "approval_digest plan_digest target run_id source independent_absence preserved_digest no_active_transactions no_active_probe reservation_held operator_checks_passed restart_ref")
    verify_source(a, observed["source"])
    require(observed["approval_digest"] == digest(a) and observed["plan_digest"] == digest(plan) and
            observed["target"] == a["target"] and observed["run_id"] == plan["run_id"] and
            observed["preserved_digest"] == a["scope"]["preservation_digest"], "RESTART_BINDING")
    for key in ("independent_absence", "no_active_transactions", "no_active_probe", "reservation_held",
                "operator_checks_passed"):
        require(observed[key] is True, "RESTART_NOT_CLEAN")
    token(observed["restart_ref"])


class _OfflineSafetyController:
    """Private offline admission/stop simulation; no authority or driver operations."""
    def __init__(self, approval):
        self.approval = _offline_validate_approval(approval)
        self.lock = threading.RLock()
        self.cancel_requested = threading.Event()
        self.active = {}
        self.block_started = None
        self.stopped = False
        self.uncertain = False
        self.reason = None
        self.last_sample = None
        self.sustained = {"sql": 0, "app": 0}

    def stop(self, reason="OPERATOR_STOP", *, uncertain=False):
        with self.lock:
            self.stopped = True
            self.cancel_requested.set()
            self.uncertain = self.uncertain or uncertain or bool(self.active)
            self.reason = reason if reason in {"OPERATOR_STOP", "ENVIRONMENT_ABORT", "MONITORING_LOST", "WORKLOAD_ERROR", "TIMEOUT", "WINDOW_CLOSED"} else "WORKLOAD_ERROR"

    def sample(self, values, now):
        with self.lock:
            try:
                fields(values, "sql_cpu sql_cpu_baseline app_cpu memory_mib disk_free_percent disk_free_mib tempdb_free_percent tempdb_free_mib version_store_growth_mib log_percent blocking_seconds external_activity available io_latency_ms prod_latency_ms erp_latency_ms business_impact ownership_uncertain unexpected_consumers availability_digest competency_digest background_digest preservation_digest")
                require(values["available"] is True and values["external_activity"] is False, "MONITORING_LOST")
                for key in ("business_impact", "ownership_uncertain", "unexpected_consumers"):
                    exact_bool(values[key])
                if values["business_impact"] or values["ownership_uncertain"] or values["unexpected_consumers"] or any(
                        values[key] != self.approval["scope"][key] for key in SCOPE_DIGESTS):
                    self.stop("ENVIRONMENT_ABORT", uncertain=values["ownership_uncertain"])
                    return False
                for key in set(values)-{"external_activity", "available", "business_impact", "ownership_uncertain", "unexpected_consumers", *SCOPE_DIGESTS}:
                    number(values[key], positive=False)
                for key in ("sql_cpu", "sql_cpu_baseline", "app_cpu", "disk_free_percent", "tempdb_free_percent", "log_percent"):
                    require(values[key] <= 100, "MONITORING_LOST")
                lim = self.approval["limits"]
                require(now.tzinfo is not None, "MONITORING_LOST")
                if self.last_sample is not None:
                    elapsed = (now-self.last_sample).total_seconds()
                    require(0 < elapsed <= lim["sample_interval_seconds"]*2, "MONITORING_LOST")
                    require(elapsed >= lim["sample_interval_seconds"], "MONITORING_LOST")
                self.last_sample = now
                for key, high in (("sql", values["sql_cpu"] >= lim["sql_cpu_percent"] or values["sql_cpu"]-values["sql_cpu_baseline"] >= lim["sql_cpu_delta_points"]), ("app", values["app_cpu"] >= lim["app_cpu_percent"])):
                    self.sustained[key] = self.sustained[key]+1 if high else 0
                if (max(self.sustained.values()) >= lim["sustained_samples"] or
                    values["memory_mib"] < lim["app_memory_mib"] or values["disk_free_percent"] < lim["disk_free_percent"] or
                    values["disk_free_mib"] < lim["disk_free_mib"] or
                    values["tempdb_free_percent"] < lim["disk_free_percent"] or values["tempdb_free_mib"] < lim["disk_free_mib"] or values["version_store_growth_mib"] >= lim["version_store_growth_mib"] or
                    values["log_percent"] >= lim["log_percent"] or values["blocking_seconds"] > lim["blocking_seconds"] or
                    any(values[key] >= self.approval["shared_limits"][key] for key in SHARED_LIMITS)):
                    self.stop("ENVIRONMENT_ABORT")
            except (SafetyError, TypeError, AttributeError):
                self.stop("MONITORING_LOST")
            return not self.stopped

    def check_deadlines(self, now):
        """Future scheduler must invoke this while workers are active; no timer or SQL here."""
        with self.lock:
            if self.stopped:
                return False
            lim = self.approval["limits"]
            try:
                _offline_authorize_window(self.approval, now)
                if any(pair[0] in PROBE_SCENARIOS for _, _, pair in self.active.values()):
                    _offline_authorize_probe_window(self.approval, now)
            except SafetyError:
                self.stop("WINDOW_CLOSED")
                return False
            if self.last_sample is None or not 0 <= (now-self.last_sample).total_seconds() <= lim["sample_interval_seconds"]:
                self.stop("MONITORING_LOST")
            elif (self.block_started is not None and (now-self.block_started).total_seconds() >= lim["block_seconds"] or
                  any((now-started).total_seconds() >= (
                      self.approval["progression"]["contention_ref"]["mutation_seconds"]
                      if kind == "mutation" and pair[0] == "E09" else
                      lim["mutation_seconds" if kind == "mutation" else "reader_seconds"])
                      for started, kind, pair in self.active.values())):
                self.stop("TIMEOUT")
            return not self.stopped

    def admit(self, scenario, tier, now, *, kind="reader"):
        with self.lock:
            require(not self.stopped, "STOPPED")
            require(self.check_deadlines(now), "STOPPED")
            require(kind in ("reader", "mutation"), "INVALID_WORKLOAD_KIND")
            require(dict(scenario=scenario, tier=tier) in self.approval["grants"], "GRANT_REQUIRED")
            expectation = _offline_scope_expectation(self.approval, scenario, tier)
            if scenario in PROBE_SCENARIOS:
                _offline_authorize_probe_window(self.approval, now)
            require(not self.active or all(pair == (scenario, tier) for _, _, pair in self.active.values()),
                    "MIXED_WORKLOAD")
            require(len(self.active) < expectation["max_active"], "CONCURRENCY_LIMIT")
            ticket = object()
            if self.block_started is None:
                self.block_started = now
            self.active[ticket] = (now, kind, (scenario, tier))
            return ticket

    def check_operation_deadline(self, ticket, operation, started, now):
        """Caller-supplied elapsed observation; physical enforcement is deferred."""
        with self.lock:
            require(ticket in self.active, "UNKNOWN_WORKLOAD")
            require(operation in ("statement", "lock", "barrier"), "INVALID_OPERATION")
            require(started.tzinfo is not None and now.tzinfo is not None and
                    self.active[ticket][0] <= started <= now, "INVALID_TIME")
            key = operation + "_seconds"
            if operation == "statement" and self.active[ticket][2][1] in {"T2", "T3", "T4"}:
                key = "large_statement_seconds"
            limit = self.approval["limits"][key]
            if operation == "lock" and self.active[ticket][2][0] == "E09":
                limit = self.approval["progression"]["contention_ref"]["lock_seconds"]
            if (now-started).total_seconds() >= limit:
                self.stop("TIMEOUT")
            return self.check_deadlines(now)

    def finish(self, ticket, *, physical_release_confirmed, timeout=False, error=False):
        with self.lock:
            require(ticket in self.active, "UNKNOWN_WORKLOAD")
            for flag in (physical_release_confirmed, timeout, error):
                exact_bool(flag)
            del self.active[ticket]
            if timeout or error or not physical_release_confirmed:
                self.stop("TIMEOUT" if timeout else "WORKLOAD_ERROR", uncertain=not physical_release_confirmed)


def performance_result(rule, samples, *, environmental_abort=False):
    fields(rule, "metric samples target maximum")
    require(rule["metric"] in ("median", "empirical_p95") and type(rule["samples"]) is int and rule["samples"] > 0, "INVALID_PERFORMANCE")
    for name in ("target", "maximum"):
        if rule[name] is not None:
            number(rule[name])
    require(rule["target"] is not None or rule["maximum"] is not None, "INVALID_PERFORMANCE")
    require(type(samples) in (list, tuple), "INVALID_SAMPLES")
    for sample in samples:
        number(sample, positive=False)
    if environmental_abort is True:
        return "ABORTED"
    require(environmental_abort is False, "INVALID_BOOLEAN")
    if len(samples) < rule["samples"]:
        return "NOT RUN"
    ordered = sorted(number(x, positive=False) for x in samples)
    n = len(ordered)
    if rule["metric"] == "median":
        observed = (ordered[(n-1)//2]+ordered[n//2])/2
    elif rule["metric"] == "empirical_p95":
        observed = ordered[math.ceil(.95*n)-1]
    else:
        raise SafetyError("INVALID_PERFORMANCE")
    return "FAIL" if (rule["target"] is not None and observed > rule["target"] or
                      rule["maximum"] is not None and ordered[-1] > rule["maximum"]) else "PASS"


def evidence_record(scenario, tier, status, metrics, *, probe_mode=None):
    """Allowlist numeric/boolean measurements, no free text or raw exception export."""
    require(type(scenario) is str and scenario in SCENARIOS and type(tier) is str and tier in TIERS and
            type(status) is str and status in {"PASS", "FAIL", "ABORTED", "NOT RUN", "BLOCKED"}, "INVALID_EVIDENCE")
    if scenario in PROBE_SCENARIOS:
        require(probe_mode in ("ROLLBACK_ONLY", "COMMITTED_STORAGE_ONLY") or
                (probe_mode is None and status in {"BLOCKED", "NOT RUN"}), "PROBE_EVIDENCE_MODE")
        require(probe_mode != "ROLLBACK_ONLY" or status != "PASS", "COMMITTED_PROBE_REQUIRED")
    else:
        require(probe_mode is None, "UNEXPECTED_PROBE_MODE")
    require(type(metrics) is dict and set(metrics) <= {"sample_count", "elapsed_seconds", "maximum_total_binds", "statement_count", "owned_session_count", "checkout_seconds", "release_seconds", "physical_coverage_equal", "cleanup_verified", "io_latency_ms", "prod_latency_ms", "erp_latency_ms", "rollback_check_passed"}, "UNSAFE_EVIDENCE")
    for key, val in metrics.items():
        if key in {"physical_coverage_equal", "cleanup_verified", "rollback_check_passed"}:
            require(key != "rollback_check_passed" or probe_mode == "ROLLBACK_ONLY", "PROBE_EVIDENCE_MODE")
            exact_bool(val)
        else:
            number(val, positive=False)
            if key in {"sample_count", "maximum_total_binds", "statement_count", "owned_session_count"}:
                require(type(val) is int, "INVALID_EVIDENCE")
    record = dict(schema_version=1, execution_mode="OFFLINE_ONLY", scenario_id=scenario,
                  fixture_tier=tier, status=status, metrics=dict(metrics))
    if scenario in PROBE_SCENARIOS:
        record.update(probe_mode=probe_mode, committed_acceptance=False)
    return record


def performance_evidence(rule, samples, *, environmental_abort=False):
    """Numeric offline evaluation, not a live scenario result or tail certification."""
    result = performance_result(rule, samples, environmental_abort=environmental_abort)
    clean = [number(x, positive=False) for x in samples]
    ordered = sorted(clean)
    n = len(clean)
    observed = None
    if n:
        observed = ((ordered[(n-1)//2]+ordered[n//2])/2 if rule["metric"] == "median"
                    else ordered[math.ceil(.95*n)-1])
    return dict(schema_version=1, execution_mode="OFFLINE_ONLY", status=result,
                sample_count=n, samples_seconds=clean, metric=rule["metric"],
                minimum_samples=rule["samples"], target_seconds=rule["target"],
                maximum_seconds=rule["maximum"], observed_metric_seconds=observed,
                observed_maximum_seconds=max(clean, default=None))


def _offline_run_record(a, plan):
    """Only digests of private approval/target, never raw approval or URL."""
    a = _offline_validate_approval(a)
    _offline_validate_plan(a, plan, bound=a["manifest_digest"] is not None)
    return dict(schema_version=1, execution_mode="OFFLINE_ONLY", status="NOT RUN",
                source_head=a["source_head"], source_tree=a["source_tree"],
                run_id=plan["run_id"], approval_digest=digest(a), target_digest=digest(a["target"]),
                plan_digest=digest(plan))


def sql_metric_record(family, transaction_id, binds, seconds):
    """Schema rehearsal only: SQL statement text and parameter values cannot be exported."""
    require(family in ("CAN", "UOW", "GEN", "ID", "ERP", "NOM", "PRES", "POP", "ASSIGN", "ASSET", "CONTACT", "QUAL", "AVAIL", "JSON"), "INVALID_STATEMENT_FAMILY")
    uuid_text(transaction_id)
    require(type(binds) is int and binds >= 0, "INVALID_BINDS")
    number(seconds, positive=False)
    return dict(schema_version=1, execution_mode="OFFLINE_ONLY", statement_family=family,
                transaction_id=transaction_id, total_binds=binds, elapsed_seconds=seconds)


# C1b.1: standalone, offline availability impact. No execution-authority
# entry point calls these helpers until a separately accepted binding phase.
AVAILABILITY_IMPACT_CONTRACT = "Q869_AVAILABILITY_IMPACT_1"
_IMPACT_RULE = "ResourceAvailabilityRule"
_IMPACT_ASSOC = "AvailabilityRuleResourceClass"
_IMPACT_STAGES = ("BASELINE", "SETUP", "WRITER", "CLEANUP")
_IMPACT_CONTEXT = {"Resource", "ResourceClassConfig", "BusinessContact"}
_IMPACT_OPERATIONS = {
    "SETUP": {"ADD_CONTEXT", "ADD_RULE", "ADD_MEMBERSHIP", "ACTIVATE_RULE"},
    "WRITER": {"ADD_RULE", "REMOVE_RULE", "ADD_MEMBERSHIP", "REMOVE_MEMBERSHIP",
               "ACTIVATE_RULE", "DEACTIVATE_RULE", "CHANGE_RULE_DATES",
               "CHANGE_RULE_RESOURCE", "CHANGE_RESOURCE_CLASS"},
    "CLEANUP": {"REMOVE_CONTEXT", "REMOVE_RULE", "REMOVE_MEMBERSHIP", "DEACTIVATE_RULE"},
}


def _impact_sorted(items):
    return sorted(items, key=canonical)


def _impact_state_ref(state):
    return dict(identity=state["identity"], state_digest=state["state_digest"])


def _impact_state_identity(identity):
    fields(identity, "scenario tier stage ordinal")
    require(type(identity["scenario"]) is str and identity["scenario"] in SCENARIOS and
            type(identity["tier"]) is str and identity["tier"] in TIERS and
            type(identity["stage"]) is str and identity["stage"] in _IMPACT_STAGES and
            type(identity["ordinal"]) is int and identity["ordinal"] >= 0,
            "INVALID_IMPACT_STATE")


def _impact_rule_view(values, row, associations, state_ref):
    """Applicability from managed values, not from a supplied selector."""
    _null(values, "legacy_id")
    _synthetic(values["note"], nullable=True)
    _window(values, "start_date", "end_date")
    kind = values["availability_type"]
    require(kind in {"Horaire standard", "Jour férié"}, "UNSUPPORTED_AVAILABILITY_TYPE")
    if values["weekdays"] is not None:
        weekdays = values["weekdays"].split(",")
        require(len(weekdays) == len(set(weekdays)) and
                set(weekdays) <= {"Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"},
                "INVALID_WEEKDAYS")
    rid = values["resource_id"]
    if kind == "Horaire standard":
        require(rid is not None and not associations and
                values["start_time"] is not None and values["end_time"] is not None and
                values["start_time"] != values["end_time"], "INVALID_STANDARD_SCHEDULE")
        # The actual domain supports overnight schedules. Calendar scope is
        # still the rule's exact inclusive date envelope, not clock arithmetic.
    else:
        _null(values, "start_time", "end_time")
        require(values["start_date"] is not None and values["end_date"] is not None,
                "INVALID_HOLIDAY_WINDOW")
    require(not (rid is not None and associations), "UNSUPPORTED_AVAILABILITY_CLASS_SCOPE")
    if rid is not None:
        selector = dict(kind="RESOURCE", resource_id=rid)
    elif associations:
        selector = dict(kind="RESOURCE_CLASSES",
                        class_codes=sorted(x["key"]["resource_class_code"] for x in associations))
    else:
        selector = dict(kind="ALL_RESOURCES")
    return dict(state=state_ref, identity=row["identity"], row_digest=row["expected_row_digest"],
                active=values["active"], availability_type=kind, start_date=values["start_date"],
                end_date=values["end_date"], resource_id=rid, associations=associations,
                weekdays=values["weekdays"], start_time=values["start_time"],
                end_time=values["end_time"], selector=selector)


def _impact_graph(state, week_start):
    fields(state, "identity rows rule_presence association_groups resource_multiplicity")
    identity = state["identity"]
    _impact_state_identity(identity)
    require(type(state["rows"]) is list, "INVALID_IMPACT_ROWS")
    # An explicitly empty graph is meaningful for baseline/cleanup. Reuse the
    # unchanged nonempty managed-row graph validator for every populated state.
    rows, _, _ = reconcile_managed_graph(state["rows"]) if state["rows"] else ({}, (), {})
    require(all(model in REVIEWED_PROFILES | {_IMPACT_RULE, _IMPACT_ASSOC}
                for model, _, _ in rows.values()), "IMPACT_MODEL_NOT_REVIEWED")

    def lookup(model, value):
        key = row_key(dict(model=model, key={MODELS[model][1][0]: value}))
        require(key in rows, "UNOWNED_REFERENCE")
        return rows[key][1]

    groups = {values["id"]: [] for model, values, _ in rows.values() if model == _IMPACT_RULE}
    for model, values, row in rows.values():
        if model == _IMPACT_ASSOC:
            groups[values["availability_rule_id"]].append(row["identity"])
        elif model != _IMPACT_RULE:
            validate_model_profile(model, values, lookup, scenarios=[identity["scenario"]],
                                   week_start=week_start)
    groups = {rid: _impact_sorted(items) for rid, items in groups.items()}
    expected_groups = _impact_sorted(dict(rule=dict(model=_IMPACT_RULE, key=dict(id=rid)),
                                          associations=items) for rid, items in groups.items())
    require(type(state["association_groups"]) is list, "IMPACT_ASSOCIATIONS_REQUIRED")
    supplied_groups = []
    for group in state["association_groups"]:
        fields(group, "rule associations")
        require(type(group["associations"]) is list, "IMPACT_ASSOCIATIONS_REQUIRED")
        supplied_groups.append(dict(rule=group["rule"], associations=_impact_sorted(group["associations"])))
    exact_views(supplied_groups, expected_groups, "IMPACT_ASSOCIATION_MISMATCH")
    multiplicity = []
    exact_views(state["resource_multiplicity"], [], "MULTIPLICITY_VIEW_MISMATCH")
    # Canonicalize only the lists that are existing set-valued checked views.
    normalized_rows = {}
    for key, (_, _, row) in rows.items():
        normalized_rows[key] = dict(row, **{name: _impact_sorted(row[name])
            for name in ("alternate_keys", "collision_keys", "references")})
    return normalized_rows, groups, expected_groups, _impact_sorted(multiplicity)


def _impact_change(before, after):
    """Classify an exact row delta; no mixed operation or arbitrary predicate."""
    row = after if after is not None else before
    model = row["identity"]["model"]
    if before is None or after is None:
        prefix = "ADD_" if before is None else "REMOVE_"
        suffix = ("RULE" if model == _IMPACT_RULE else "MEMBERSHIP" if model == _IMPACT_ASSOC
                  else "CONTEXT" if model in _IMPACT_CONTEXT else None)
        require(suffix is not None, "UNSUPPORTED_IMPACT_TRANSITION")
        return prefix + suffix, []
    old, new = before["values"], after["values"]
    changed = sorted(k for k in old if canonical(old[k]) != canonical(new[k]))
    semantic = set(changed) - {"updated_at"}
    require(bool(semantic) and ("updated_at" not in changed or old["updated_at"] <= new["updated_at"]),
            "UNSUPPORTED_IMPACT_TRANSITION")
    if model == _IMPACT_RULE:
        if semantic == {"active"}:
            operation = "ACTIVATE_RULE" if new["active"] else "DEACTIVATE_RULE"
        elif semantic <= {"start_date", "end_date"}:
            operation = "CHANGE_RULE_DATES"
        elif semantic == {"resource_id"}:
            operation = "CHANGE_RULE_RESOURCE"
        else:
            raise SafetyError("UNSUPPORTED_IMPACT_TRANSITION")
    elif model == "Resource" and semantic == {"resource_class"}:
        operation = "CHANGE_RESOURCE_CLASS"
    else:
        raise SafetyError("UNSUPPORTED_IMPACT_TRANSITION")
    return operation, changed


def _impact_transition(before, after, old_rows, new_rows):
    changes, operations, class_changes = [], set(), []
    for key in sorted(old_rows.keys() | new_rows.keys()):
        old, new = old_rows.get(key), new_rows.get(key)
        if old == new:
            continue
        operation, changed = _impact_change(old, new)
        operations.add(operation)
        row = new if new is not None else old
        changes.append(dict(identity=row["identity"],
                            before_digest=None if old is None else old["expected_row_digest"],
                            after_digest=None if new is None else new["expected_row_digest"],
                            changed_fields=changed))
        if operation == "CHANGE_RESOURCE_CLASS":
            class_changes.append(dict(resource_id=row["values"]["id"],
                                      before_class=old["values"]["resource_class"],
                                      after_class=new["values"]["resource_class"]))
    require(len(operations) == 1, "MIXED_OR_EMPTY_IMPACT_TRANSITION")
    operation = next(iter(operations))
    require(operation in _IMPACT_OPERATIONS[after["identity"]["stage"]],
            "UNSUPPORTED_IMPACT_TRANSITION")
    # Every edge is homogeneous. Membership removal+addition, rule creation
    # plus membership creation, or resource reassignment plus membership
    # changes must use separate states. The endpoint union bounds any subset
    # of these exact row-image operations, NOT arbitrary partial field writes.
    # A future adapter must prove each changed row is visible only as its
    # declared before/after image (including both date bounds together), or
    # represent additional intermediate states and obtain renewed authority.
    # This is a required obligation, never a claim of observed atomicity.
    return dict(before=_impact_state_ref(before), after=_impact_state_ref(after),
                operation=operation, changes=changes, resource_class_changes=class_changes,
                visibility_requirement="EXACT_ROW_IMAGES_REQUIRED", physical_visibility="UNVERIFIED")


def derive_availability_impact(week_start, states):
    """Canonical checked offline graph/state/transition views, not a permit.

    Each path has exact scenario/tier/stage/ordinal identities; baseline and
    final cleanup have the same graph and no managed availability rules.
    Explicit rule presence and association groups are checked independently of
    list order. Future C1b.2 must bind all paths/rows to the approved manifest,
    expectations, background catalogue and actual reservation.
    """
    normalize_field("date", week_start)
    week = date.fromisoformat(week_start)
    require(week.weekday() == 0 and week.toordinal() <= date.max.toordinal() - 6, "INVALID_WEEK")
    require(type(states) is list and bool(states), "IMPACT_STATES_REQUIRED")
    paths = {}
    for state in states:
        rows, groups, association_groups, multiplicity = _impact_graph(state, week_start)
        identity = state["identity"]
        pair = (identity["scenario"], identity["tier"])
        path = paths.setdefault(pair, {})
        require(identity["ordinal"] not in path, "DUPLICATE_IMPACT_STATE")
        path[identity["ordinal"]] = (state, rows, groups, association_groups, multiplicity)
    normalized, applicability, transitions, regions = [], [], [], {}

    def add_region(start, end, selector, provenance):
        # Exact interval/selector pairs are the canonical union; group equal
        # pairs, retain distinct overlapping regions and every provenance.
        # Never combine dates independently from their resource selector.
        region = dict(start_date=start, end_date=end, selector=selector)
        key = canonical(region)
        entry = regions.setdefault(key, dict(region, provenance=[]))
        entry["provenance"].append(provenance)

    for pair, path in sorted(paths.items()):
        require(sorted(path) == list(range(len(path))), "INCOMPLETE_IMPACT_PATH")
        sequence = [path[n] for n in range(len(path))]
        stages = [entry[0]["identity"]["stage"] for entry in sequence]
        require(stages[0] == "BASELINE" and stages.count("BASELINE") == 1 and
                stages == sorted(stages, key=_IMPACT_STAGES.index) and
                (len(stages) == 1 or stages[1] == "SETUP" and stages[-1] == "CLEANUP"),
                "INVALID_IMPACT_PATH")
        require(not sequence[0][2] and not sequence[-1][2] and
                sequence[0][1] == sequence[-1][1], "IMPACT_CLEANUP_MISMATCH")
        # The runbook's G10 is the generic bounded-writer scenario. Other
        # scenario grants (including read-only C08) do not establish an
        # availability writer path. This is a structural restriction only;
        # even G10 requires later scenario-specific operational approval.
        require("WRITER" not in stages or pair[0] == "G10", "IMPACT_WRITER_SCENARIO_REQUIRED")
        universe = sorted({rid for _, _, groups, _, _ in sequence for rid in groups})
        previous = None
        for state, rows, groups, association_groups, multiplicity in sequence:
            presence = [dict(identity=dict(model=_IMPACT_RULE, key=dict(id=rid)),
                             present=rid in groups) for rid in universe]
            exact_views(state["rule_presence"], presence, "IMPACT_PRESENCE_MISMATCH")
            image = dict(identity=state["identity"], rows=[rows[k] for k in sorted(rows)],
                         rule_presence=presence, association_groups=association_groups,
                         resource_multiplicity=multiplicity)
            image["state_digest"] = digest(image)
            normalized.append(image)
            state_ref = _impact_state_ref(image)
            for rid, associations in sorted(groups.items()):
                rule = rows[row_key(dict(model=_IMPACT_RULE, key=dict(id=rid)))]
                view = _impact_rule_view(rule["values"], rule, associations, state_ref)
                applicability.append(view)
                if view["active"]:
                    add_region(view["start_date"], view["end_date"], view["selector"],
                               dict(kind="RULE", state=state_ref, rule=view["identity"],
                                    row_digest=view["row_digest"]))
            if previous is not None:
                before, old_rows = previous
                transition = _impact_transition(before, image, old_rows, rows)
                transitions.append(transition)
                for change in transition["resource_class_changes"]:
                    # A changed owned resource may encounter background class
                    # holidays at any date. Until independently inventoried,
                    # reserve the conservative full-range resource obligation;
                    # this is NOT physical ownership or permission.
                    add_region(None, None, dict(kind="RESOURCE", resource_id=change["resource_id"]),
                               dict(kind="RESOURCE_CLASS_CHANGE", before=transition["before"],
                                    after=transition["after"], change=change))
            previous = (image, rows)
    for region in regions.values():
        region["provenance"] = _impact_sorted(region["provenance"])
    block = dict(contract=AVAILABILITY_IMPACT_CONTRACT, week_start=week_start,
                week_end=(week + timedelta(days=6)).isoformat(),
                catalogue=dict(mode="ALL_ACTIVE_RULES", associations="COMPLETE",
                               date_filter=None, resource_filter=None, class_filter=None),
                operational_authority="DEFERRED_TO_C1B_2",
                states=normalized, transitions=transitions, rule_applicability=_impact_sorted(applicability),
                regions=[regions[k] for k in sorted(regions)])
    # Detach all nested values from caller-owned mutable state before hashing.
    return json.loads(canonical(block))


def validate_availability_impact(impact):
    """Require the exact complete canonical derived block, including digests."""
    fields(impact, "contract week_start week_end catalogue operational_authority states transitions rule_applicability regions")
    require(impact["contract"] == AVAILABILITY_IMPACT_CONTRACT, "IMPACT_CONTRACT")
    require(type(impact["states"]) is list, "IMPACT_STATES_REQUIRED")
    states = []
    for state in impact["states"]:
        fields(state, "identity rows rule_presence association_groups resource_multiplicity state_digest")
        sha(state["state_digest"])
        states.append({k: v for k, v in state.items() if k != "state_digest"})
    expected = derive_availability_impact(impact["week_start"], states)
    require(canonical(impact) == canonical(expected), "IMPACT_VIEW_MISMATCH")
    return expected


AVAILABILITY_SCENARIO_REQUIREMENTS_CONTRACT = "Q869_AVAILABILITY_SCENARIO_REQUIREMENTS_1"

# Independent, repository-defined minimum obligations from runbook C08 and
# the accepted availability batching regression. Requested batch sizes are
# not the number of active rows in a state or the full observed catalogue.
_C08_BATCH_BOUNDARIES = (899, 900, 901, 1802)
_C08_REQUIRED_SHAPES = (
    "ACTIVE_GLOBAL_EMPTY_GROUP", "ACTIVE_MULTIPLE_CLASS_MEMBERSHIPS",
    "ACTIVE_OUT_OF_WEEK_HOLIDAY",
)


def availability_scenario_case_requirements(scenario):
    """Known requirements, not a fixture compiler or per-tier case allocation."""
    require(type(scenario) is str and scenario in SCENARIOS, "INVALID_GRANT")
    if scenario == "C08":
        return dict(batch_boundaries=list(_C08_BATCH_BOUNDARIES),
                    fixture_shapes=list(_C08_REQUIRED_SHAPES),
                    assertion_requirements=["SQL_ORDERED_GROUPS", "COMPLETE_MEMBERSHIP_COVERAGE"])
    # Unknown must not mean there are no required cases.
    return None


# C1b.2a-V2a: independent, unallocated offline C08 case inventory. This is
# deliberately NOT an approval/plan schema or a source of execution authority.
_C08_CASE_SPECS = (
    ("C08-B0899", 1, 899, None),
    ("C08-B0900", 2, 900, None),
    ("C08-B0901", 3, 901, None),
    ("C08-B1802", 4, 1802, None),
    ("C08-S-GLOBAL-EMPTY", 5, None, "ACTIVE_GLOBAL_EMPTY_GROUP"),
    ("C08-S-MULTI-CLASS", 6, None, "ACTIVE_MULTIPLE_CLASS_MEMBERSHIPS"),
    ("C08-S-OUT-OF-WEEK", 7, None, "ACTIVE_OUT_OF_WEEK_HOLIDAY"),
)
_C08_UNALLOCATED = "C08_CASE_TO_TIER_AUTHORITY_UNSPECIFIED"
_C08_CASE_FIELDS = ("case_id tier disposition reason physical_status requested_rule_ids "
                    "batch_sizes ordered_groups catalogue_groups impact")


def c08_mandatory_case_specification():
    """Repository obligations and controlled synthetic cases; no tier grant."""
    require(tuple(n for _, _, n, _ in _C08_CASE_SPECS if n is not None) ==
            _C08_BATCH_BOUNDARIES and
            tuple(shape for _, _, _, shape in _C08_CASE_SPECS if shape is not None) ==
            _C08_REQUIRED_SHAPES, "C08_SPECIFICATION_INCOMPLETE")
    require(len({case for case, _, _, _ in _C08_CASE_SPECS}) == len(_C08_CASE_SPECS) and
            len({namespace for _, namespace, _, _ in _C08_CASE_SPECS}) == len(_C08_CASE_SPECS),
            "C08_SPECIFICATION_INCOMPLETE")
    return [dict(case_id=case, requested_boundary=n, fixture_shape=shape,
                 tier=None, disposition="BLOCKED", reason=_C08_UNALLOCATED,
                 physical_status="NOT_RUN") for case, _, n, shape in _C08_CASE_SPECS]


def derive_c08_offline_case_impact(week_start, states):
    """Normalize a candidate's separate, tierless synthetic path.

    The established impact normalizer needs a scenario/tier coordinate. T0 is
    a private normalization slot only, never a case allocation: callers cannot
    supply it, it is removed from every returned identity and all state digests
    are recomputed for the neutral identities. The result is not an impact
    contract and cannot be used in an approval or manifest.
    """
    require(type(states) is list, "C08_CASE_STATES")
    inputs = []
    for state in states:
        fields(state, "identity rows rule_presence association_groups resource_multiplicity")
        fields(state["identity"], "stage ordinal")
        inputs.append(dict(state, identity=dict(state["identity"], scenario="C08", tier="T0")))
    block = derive_availability_impact(week_start, inputs)
    refs = {}
    for state in block["states"]:
        old_digest = state.pop("state_digest")
        state["identity"] = {k: state["identity"][k] for k in ("stage", "ordinal")}
        state["state_digest"] = digest(state)
        refs[old_digest] = _impact_state_ref(state)
    for transition in block["transitions"]:
        for side in ("before", "after"):
            transition[side] = refs[transition[side]["state_digest"]]
    for view in block["rule_applicability"]:
        view["state"] = refs[view["state"]["state_digest"]]
    block["rule_applicability"] = _impact_sorted(block["rule_applicability"])
    for region in block["regions"]:
        for provenance in region["provenance"]:
            # C08 has no writer or resource-class-change path.
            require(provenance["kind"] == "RULE", "C08_CASE_WRITER_DEFERRED")
            provenance["state"] = refs[provenance["state"]["state_digest"]]
        region["provenance"] = _impact_sorted(region["provenance"])
    del block["contract"]
    del block["operational_authority"]
    return json.loads(canonical(block))


def _c08_row(model, values, references=()):
    return dict(identity=derived_identity(model, values), values=values,
                alternate_keys=derived_alternate_keys(model, values),
                collision_keys=derived_collision_keys(model, values),
                references=list(references), expected_row_digest=managed_row_digest(model, values))


def _c08_reference(column, parent, target_column):
    return dict(column=column, target_column=target_column, kind="PHYSICAL",
                identity=parent["identity"])


def compile_c08_scenario_case(case_id, week_start):
    """Compile required images from fixed synthetic inputs, never observations.

    Four boundary cases have exactly N requested rule identifiers and one
    additional active catalogue control, so request size is not catalogue size.
    Three independently mandatory shape cases use one rule each. The classes
    use distinct uppercase ASCII suffixes with explicitly specified group order;
    the protected SQL test and later physical SQL evidence remain authoritative
    for actual deployed collation/order. No database, live input, fixture adapter,
    grant, capacity inference or candidate impact is accepted by this compiler.
    """
    specs = c08_mandatory_case_specification()
    require(type(case_id) is str and case_id in {x["case_id"] for x in specs},
            "C08_CASE_IDENTITY")
    # Fixed numeric namespace is explicit, not dependent on specification order.
    index = next(namespace for case, namespace, _, _ in _C08_CASE_SPECS if case == case_id)
    spec = next(x for x in specs if x["case_id"] == case_id)
    normalize_field("date", week_start)
    week = date.fromisoformat(week_start)
    require(week.weekday() == 0 and week.toordinal() <= date.max.toordinal() - 16,
            "INVALID_WEEK")
    outside = (week + timedelta(days=16)).isoformat()
    stamp = "2030-01-01T00:00:00Z"
    codes = ("Q869-C08-A", "Q869-C08-B", "Q869-C08-Z")
    boundary, shape = spec["requested_boundary"], spec["fixture_shape"]
    if boundary is not None:
        # Explicit synthetic controls: the first requested rule has two classes,
        # subsequent ones three, and the extra global catalogue row has none.
        definitions = [(week_start, codes[:2])] + [(outside, codes)] * (boundary - 1)
        definitions.append((week_start, ()))
    elif shape == "ACTIVE_GLOBAL_EMPTY_GROUP":
        definitions = [(week_start, ())]
    elif shape == "ACTIVE_MULTIPLE_CLASS_MEMBERSHIPS":
        definitions = [(week_start, codes)]
    else:
        require(shape == "ACTIVE_OUT_OF_WEEK_HOLIDAY", "C08_SPECIFICATION_INCOMPLETE")
        definitions = [(outside, codes[:2])]
    classes = {code: _c08_row("ResourceClassConfig", dict(
        code=code, label=code, active=True, average_hourly_cost_cad=None, version=1,
        created_at=stamp, updated_at=stamp)) for code in codes
        if any(code in members for _, members in definitions)}
    context = list(classes.values())
    inactive, active, memberships, catalogue_groups = [], [], [], []
    for ordinal, (day, members) in enumerate(definitions, 1):
        rid = f"86900000-0000-4000-8000-{index:02d}{ordinal:010d}"
        values = dict(id=rid, legacy_id=None, resource_id=None,
                      availability_type="Jour férié", start_date=day, end_date=day,
                      weekdays=None, start_time=None, end_time=None, note=None,
                      created_at=stamp, updated_at=stamp)
        rule = _c08_row(_IMPACT_RULE, dict(values, active=False))
        inactive.append(rule)
        active.append(_c08_row(_IMPACT_RULE, dict(values, active=True)))
        catalogue_groups.append(dict(rule_id=rid, class_codes=list(members)))
        for code in members:
            memberships.append(_c08_row(_IMPACT_ASSOC,
                dict(availability_rule_id=rid, resource_class_code=code),
                [_c08_reference("availability_rule_id", rule, "id"),
                 _c08_reference("resource_class_code", classes[code], "code")]))
    requested = catalogue_groups[:boundary] if boundary is not None else catalogue_groups
    request_ids = [group["rule_id"] for group in requested]
    # Explicit stage and operation inventory. Class-scoped holidays remain
    # inactive until their complete memberships exist, and are deactivated
    # before memberships are removed. The global case is synthetic only.
    stages = [("BASELINE", [], None)]
    if context:
        stages.append(("SETUP", context, "ADD_CONTEXT"))
    stages.append(("SETUP", context + inactive, "ADD_RULE"))
    if memberships:
        stages.append(("SETUP", context + inactive + memberships, "ADD_MEMBERSHIP"))
    stages.append(("SETUP", context + active + memberships, "ACTIVATE_RULE"))
    stages.append(("CLEANUP", context + inactive + memberships, "DEACTIVATE_RULE"))
    if memberships:
        stages.append(("CLEANUP", context + inactive, "REMOVE_MEMBERSHIP"))
    stages.append(("CLEANUP", context, "REMOVE_RULE"))
    if context:
        stages.append(("CLEANUP", [], "REMOVE_CONTEXT"))
    # Compile every required presence and group from independent row inputs.
    universe = [row["identity"] for row in active]
    states = []
    for ordinal, (stage, rows, _) in enumerate(stages):
        groups = {row["values"]["id"]: [] for row in rows if row["identity"]["model"] == _IMPACT_RULE}
        for row in rows:
            if row["identity"]["model"] == _IMPACT_ASSOC:
                groups[row["values"]["availability_rule_id"]].append(row["identity"])
        states.append(dict(identity=dict(stage=stage, ordinal=ordinal), rows=rows,
            rule_presence=[dict(identity=identity, present=identity["key"]["id"] in groups)
                           for identity in universe],
            association_groups=[dict(rule=identity, associations=groups[identity["key"]["id"]])
                                for identity in universe if identity["key"]["id"] in groups],
            resource_multiplicity=[]))
    impact = derive_c08_offline_case_impact(week_start, states)
    # Check the independently specified operations and exact row-image deltas,
    # not just the normalizer's internal consistency.
    require(len(impact["transitions"]) == len(stages) - 1, "C08_COMPILER_TRANSITIONS")
    for ordinal, transition in enumerate(impact["transitions"], 1):
        old = {row_key(r["identity"]): r for r in stages[ordinal - 1][1]}
        new = {row_key(r["identity"]): r for r in stages[ordinal][1]}
        operation = stages[ordinal][2]
        changes = []
        for key in sorted(old.keys() | new.keys()):
            before, after = old.get(key), new.get(key)
            if before == after:
                continue
            changes.append(dict(identity=(after if after is not None else before)["identity"],
                before_digest=None if before is None else before["expected_row_digest"],
                after_digest=None if after is None else after["expected_row_digest"],
                changed_fields=["active"] if before is not None and after is not None else []))
        require(transition["operation"] == operation and transition["changes"] == changes and
                transition["before"] == _impact_state_ref(impact["states"][ordinal - 1]) and
                transition["after"] == _impact_state_ref(impact["states"][ordinal]),
                "C08_COMPILER_TRANSITIONS")
    # Independently specified applicability includes all active catalogue rules,
    # even controls outside the requested batch and holidays outside the week.
    active_ordinal = next(i for i, (_, _, op) in enumerate(stages) if op == "ACTIVATE_RULE")
    state_ref = _impact_state_ref(impact["states"][active_ordinal])
    regions = {}
    for row, (day, members) in zip(active, definitions):
        selector = (dict(kind="RESOURCE_CLASSES", class_codes=list(members)) if members
                    else dict(kind="ALL_RESOURCES"))
        region = dict(start_date=day, end_date=day, selector=selector)
        entry = regions.setdefault(canonical(region), dict(region, provenance=[]))
        entry["provenance"].append(dict(kind="RULE", state=state_ref, rule=row["identity"],
                                        row_digest=row["expected_row_digest"]))
    for entry in regions.values():
        entry["provenance"] = _impact_sorted(entry["provenance"])
    require(impact["regions"] == [regions[k] for k in sorted(regions)], "C08_COMPILER_REGIONS")
    require(impact["catalogue"] == dict(mode="ALL_ACTIVE_RULES", associations="COMPLETE",
                date_filter=None, resource_filter=None, class_filter=None), "C08_COMPILER_CATALOGUE")
    return json.loads(canonical(dict(case_id=case_id, tier=None, disposition="BLOCKED",
        reason=_C08_UNALLOCATED, physical_status="NOT_RUN", requested_rule_ids=request_ids,
        batch_sizes=[min(900, len(request_ids) - i) for i in range(0, len(request_ids), 900)],
        ordered_groups=requested, catalogue_groups=catalogue_groups, impact=impact)))


def _c08_check_case_identity(case):
    fields(case, _C08_CASE_FIELDS)
    require(type(case["case_id"]) is str, "C08_CASE_IDENTITY")
    require(case["tier"] is None, "C08_CASE_TIER_UNAUTHORIZED")
    require(case["disposition"] == "BLOCKED" and case["reason"] == _C08_UNALLOCATED and
            case["physical_status"] == "NOT_RUN", "C08_CASE_NOT_AUTHORIZED")


def validate_c08_scenario_case(week_start, candidate):
    """Exact comparison of one synthetic case, not inventory completeness."""
    _c08_check_case_identity(candidate)
    expected = compile_c08_scenario_case(candidate["case_id"], week_start)
    for name, code in (("requested_rule_ids", "C08_REQUEST_SCOPE_MISMATCH"),
                       ("batch_sizes", "C08_BATCH_BOUNDARY_MISMATCH"),
                       ("ordered_groups", "C08_ORDERED_GROUPS_MISMATCH"),
                       ("catalogue_groups", "C08_CATALOGUE_GROUPS_MISMATCH")):
        require(canonical(candidate[name]) == canonical(expected[name]), code)
    fields(candidate["impact"], "week_start week_end catalogue states transitions rule_applicability regions")
    for name, code in (("week_start", "C08_CASE_WEEK_MISMATCH"),
                       ("week_end", "C08_CASE_WEEK_MISMATCH"),
                       ("catalogue", "C08_CATALOGUE_MISMATCH"),
                       ("states", "C08_REQUIRED_STATE_OR_IMAGE_MISMATCH"),
                       ("transitions", "C08_REQUIRED_TRANSITION_MISMATCH"),
                       ("rule_applicability", "C08_APPLICABILITY_MISMATCH"),
                       ("regions", "C08_REGIONS_MISMATCH")):
        require(canonical(candidate["impact"][name]) == canonical(expected["impact"][name]), code)
    return {k: expected[k] for k in ("case_id", "tier", "disposition", "reason", "physical_status")}


def validate_c08_scenario_cases(week_start, candidates):
    """Require all mandatory synthetic cases exactly once, with no substitutions."""
    require(type(candidates) is list, "C08_CASE_INVENTORY")
    seen = {}
    mandatory = [spec["case_id"] for spec in c08_mandatory_case_specification()]
    for case in candidates:
        _c08_check_case_identity(case)
        key = case["case_id"]
        require(key in mandatory and key not in seen, "C08_CASE_INVENTORY")
        seen[key] = case
    require(set(seen) == set(mandatory), "C08_CASE_INVENTORY")
    return [validate_c08_scenario_case(week_start, seen[key]) for key in mandatory]


# C1b.2a-V2b.1: independent B06/B11 identity-slice specification. Neither
# this inventory nor its neutral paths are approval/manifest documents.
_B_IDENTITY_MATRIX = (
    "B06_LOCAL_INACTIVE", "B06_ERP_INACTIVE", "B06_ACTIVE_NONMEMBER",
    "B06_DELIVERY_CONTROLS", "B11_ORDINARY_OVERLAP", "B11_AMBIGUOUS_OVERLAP",
    "B11_ORDINARY_DISJOINT", "B11_AMBIGUOUS_DISJOINT", "B11_OBSERVATION_FAULTS",
    "DOMAIN_DUPLICATE_RESOURCE",
)
_B_IDENTITY_CASES = (
    # Stable case, namespace, matrix row, fixture variant.
    ("B06-LOCAL-INACTIVE", 1, 0, "LOCAL_INACTIVE"),
    ("B06-ERP-INACTIVE", 2, 1, "ERP_INACTIVE"),
    ("B06-ACTIVE-NONMEMBER", 3, 2, "ACTIVE_NONMEMBER"),
    ("B06-CONTACT-VALID-RESOURCE-VALID", 4, 3, "VALID_VALID"),
    ("B06-CONTACT-MISSING-RESOURCE-VALID", 5, 3, "MISSING_VALID"),
    ("B06-CONTACT-VALID-RESOURCE-MISSING", 6, 3, "VALID_MISSING"),
    ("B06-CONTACT-MISSING-RESOURCE-MISSING", 7, 3, "MISSING_MISSING"),
    ("B06-NONAUTHORITATIVE-NAMESPACE", 8, 3, "NAMESPACE_CONTROL"),
    ("B11-ORDINARY-OVERLAP", 9, 4, "ORDINARY_OVERLAP"),
    ("B11-AMBIGUOUS-OVERLAP", 10, 5, "AMBIGUOUS_OVERLAP"),
    ("B11-ORDINARY-DISJOINT", 11, 6, "ORDINARY_DISJOINT"),
    ("B11-AMBIGUOUS-DISJOINT", 12, 7, "AMBIGUOUS_DISJOINT"),
    ("B11-CONTRADICTORY-OBSERVATION", 13, 8, "CONTRADICTORY"),
    ("B11-INCOMPLETE-OBSERVATION", 14, 8, "INCOMPLETE"),
    ("B11-BRIDGING-OBSERVATION", 15, 8, "BRIDGING"),
    ("B-DOMAIN-DUPLICATE-RESOURCE", 16, 9, "DOMAIN_DUPLICATE"),
)
_B_IDENTITY_BLOCKED = "B06_B11_CASE_TO_TIER_AUTHORITY_UNSPECIFIED"
_B_IDENTITY_MODELS = frozenset({"Resource", "AppUser", "BusinessContact", "Project",
                                 "Competency", "ResourceCompetency"})
_B_IDENTITY_FAULTS = ("CONTRADICTORY", "INCOMPLETE", "BRIDGING")
_B_IDENTITY_CURRENT_PRESERVATION = ("CURRENT_FACTS_UNCHANGED", "CURRENT_INDEX_UNCHANGED", "P5_UNCHANGED")


def b06_b11_mandatory_case_specification():
    """Independent runbook matrix and concrete obligations, not observed outcomes."""
    require(set(row for _, _, row, _ in _B_IDENTITY_CASES) == set(range(len(_B_IDENTITY_MATRIX))) and
            len({case for case, _, _, _ in _B_IDENTITY_CASES}) == len(_B_IDENTITY_CASES) and
            len({ns for _, ns, _, _ in _B_IDENTITY_CASES}) == len(_B_IDENTITY_CASES),
            "B_IDENTITY_SPECIFICATION_INCOMPLETE")
    result = []
    for case, _, row, variant in _B_IDENTITY_CASES:
        scenario = "B06" if row < 4 else "B11" if row < 9 else None
        evidence_class = ("DOMAIN_ONLY" if row == 9 else "FAULT_INJECTION" if row == 8
                          else "SCHEMA_COMPATIBLE_SYNTHETIC")
        obligations = []
        if scenario == "B06":
            obligations.extend(("COMPLETE_IDENTITY_CLOSURE", "EXACT_ERP_PRINCIPAL"))
            if variant == "NAMESPACE_CONTROL":
                obligations.extend(("NO_NONAUTHORITATIVE_EMPLOYEE_LINK", "CLOSURE_ONLY_BY_CANONICAL_RULES"))
            else:
                obligations.extend(("RETAIN_COMPETITOR_IN_CLOSURE", "AMBIGUITY_RETAINED",
                                    "NO_UNSUPPORTED_CROSS_ROOT_EQUIVALENCE", "NO_UNPROVEN_RESOURCE_FALLBACK",
                                    "NO_MANDATORY_FULFILLMENT_FROM_AMBIGUITY"))
            if row < 3:
                obligations.append("COMPETITOR_EXCLUDED_FROM_ELIGIBILITY")
            else:
                if variant.startswith("MISSING_"):
                    obligations.extend(("MISSING_MANAGER_ADDRESS", "MANAGER_NOT_DELIVERABLE_WITHOUT_PROVEN_ADDRESS"))
                else:
                    obligations.append("VALID_INDEPENDENT_MANAGER_CONTACT_USABLE")
                if variant.endswith("_MISSING") or variant == "NAMESPACE_CONTROL":
                    obligations.append("ELIGIBLE_RESOURCE_A_MISSING_ADDRESS")
                    if variant != "NAMESPACE_CONTROL":
                        obligations.append("MANDATORY_MISSING_ADDRESS_BLOCKER")
        elif evidence_class == "SCHEMA_COMPATIBLE_SYNTHETIC":
            obligations.extend(_B_IDENTITY_CURRENT_PRESERVATION)
            if variant.endswith("OVERLAP"):
                obligations.extend(("COMPLETE_COMPONENT_CORROBORATION", "NO_COMPOSITION_EXTENSION"))
                if variant == "ORDINARY_OVERLAP":
                    obligations.extend(("IDENTITY_DEDUPLICATION", "TO_PRIORITY"))
            else:
                obligations.extend(("EXACT_DISJOINT_CLOSURE", "COMPOSITION_ONLY_EVIDENCE"))
            if variant.startswith("AMBIGUOUS_"):
                obligations.extend(("AMBIGUITY_RETAINED", "NO_UNSUPPORTED_CROSS_ROOT_EQUIVALENCE",
                                    "NO_WIDENING_CURRENT_AUTHORITY"))
                if variant.endswith("DISJOINT"):
                    obligations.extend(("NONELIGIBLE_COMPETITOR_RETAINED", "AUTHENTICATED_ADDRESS_AUTHORITY"))
            else:
                obligations.append("ORDINARY_COMPONENT")
        elif evidence_class == "FAULT_INJECTION":
            obligations.extend((variant + "_OBSERVATION", "REJECT_WITHOUT_RESULT", "NO_REPAIR",
                                "NO_WIDENING_CURRENT_AUTHORITY", "VERIFY_RELEASE"))
            obligations.extend(_B_IDENTITY_CURRENT_PRESERVATION)
        else:
            obligations.extend(("DISTINCT_DOMAIN_RESOURCE_IDENTITIES", "DUPLICATE_EMPLOYEE_KEY_AMBIGUITY",
                                "CORRESPONDING_PHYSICAL_OWNERSHIP_REJECTED"))
        result.append(dict(case_id=case, matrix_row=_B_IDENTITY_MATRIX[row], scenario=scenario,
                           variant=variant, evidence_class=evidence_class,
                           obligation_source="RUNBOOK_B06_B11_MANDATORY_ACCEPTANCE_MATRIX",
                           obligations=obligations, tier=None, disposition="BLOCKED", physical_status="NOT_RUN",
                           reason=_B_IDENTITY_BLOCKED))
    return result


def _b_identity_row(model, values, references=()):
    require(model in _B_IDENTITY_MODELS and model in REVIEWED_PROFILES, "B_IDENTITY_PROFILE_NOT_REVIEWED")
    return dict(identity=derived_identity(model, values), values=values,
                alternate_keys=derived_alternate_keys(model, values),
                collision_keys=derived_collision_keys(model, values), references=list(references),
                expected_row_digest=managed_row_digest(model, values))


def _b_identity_reference(column, parent):
    return dict(column=column, target_column="id", kind="PHYSICAL", identity=parent["identity"])


def _b_identity_uuid(namespace, slot):
    return f"86910000-0000-4000-8000-{namespace:02d}{slot:010d}"


def _b_identity_component(namespace, offset, *, ambiguous, competitor=(True, True, False),
                          manager_missing=False, resource_missing=False, nonauthoritative=False,
                          eligible=True):
    """Independently controlled row definitions; never inspect candidate facts."""
    prefix = f"Q869-B{namespace:02d}-{offset:02d}"
    stamp = "2030-01-01T00:00:00Z"
    key_a, key_b = prefix + "-A", prefix + "-B"

    def resource(slot, key, active, erp_active, missing):
        return _b_identity_row("Resource", dict(id=_b_identity_uuid(namespace, offset + slot),
            external_id=key, name=key, email=None if missing else key + "@example.invalid",
            residence_city=None, coordinator_contact_id=None, resource_class=None, competencies=None,
            note=None, active=active, erp_status=None, erp_active=erp_active,
            erp_department_description=None, erp_department_code=None, erp_employee_class=None,
            erp_supervisor_external_id=None, erp_phone=None, erp_branch_code=None, erp_contact_id=None,
            sort_order=0, created_at=stamp, updated_at=stamp))

    a = resource(1, key_a, True, True, resource_missing)
    b = resource(2, key_b, competitor[0], competitor[1], False) if ambiguous or nonauthoritative else None
    contact = _b_identity_row("BusinessContact", dict(id=_b_identity_uuid(namespace, offset + 3),
        display_name=prefix + "-contact", email=None if manager_missing else prefix + "-manager" + "@example.invalid",
        phone=None, active=True, source="LOCAL", external_system="ACUMATICA" if nonauthoritative else "RESOURCEPLANNER",
        external_entity="EMPLOYEE", external_id=key_b if b is not None else key_a,
        version=1, created_at=stamp, updated_at=stamp))
    user = _b_identity_row("AppUser", dict(id=_b_identity_uuid(namespace, offset + 4),
        issuer=prefix + "-issuer", subject=prefix + "-subject", display_name=prefix + "-user",
        email=prefix + "-local" + "@example.invalid", employee_external_id=key_a, erp_user_id=None,
        business_contact_id=contact["values"]["id"], roles_json="[]", active=True,
        created_at=stamp, updated_at=stamp), [_b_identity_reference("business_contact_id", contact)])
    project = _b_identity_row("Project", dict(id=_b_identity_uuid(namespace, offset + 5),
        erp_external_id=None, number=prefix + "-project", name=prefix + "-project", client=None,
        project_manager_external_id=key_a, project_manager_name=None, project_manager_contact_id=None,
        operational_responsible_override_contact_id=None, operational_responsible_override_version=1,
        co_managers_version=1, status="active", created_at=stamp, updated_at=stamp))
    return dict(a=a, b=b, contact=contact, user=user, project=project,
                members=([a] if eligible else []) + ([b] if b is not None and competitor[2] else []),
                authenticated_email=prefix + "-authenticated" + "@example.invalid")


def _b_identity_facts(component):
    # Observation *inputs* for fault descriptions, not a closure/outcome oracle.
    return dict(resources=[dict(resource_id=r["values"]["id"], employee_external_id=r["values"]["external_id"])
                           for r in (component["a"], component["b"]) if r is not None],
                contacts=[dict(contact_id=component["contact"]["values"]["id"],
                    **{k: component["contact"]["values"][k] for k in
                       ("external_system", "external_entity", "external_id")})],
                users=[dict(user_id=component["user"]["values"]["id"],
                    **{k: component["user"]["values"][k] for k in
                       ("employee_external_id", "business_contact_id")})])


def _b_identity_path(case_id, scenario, roots, dependents, generator, fault):
    """Explicit dependency-ordered fixture/read/cleanup images, never a writer path."""
    complete = roots + dependents
    stages = [("BASELINE", "NONE", []), ("SETUP", "ADD_ROOTS", roots),
              ("SETUP", "ADD_DEPENDENTS", complete), ("READ", "CURRENT_ACQUISITION", complete)]
    if generator is not None:
        stages.append(("READ", "INJECT_GENERATOR_OBSERVATION" if fault else "GENERATOR_CAPTURE", complete))
    stages.extend((("CLEANUP", "REMOVE_DEPENDENTS", roots), ("CLEANUP", "REMOVE_ROOTS", [])))
    states, transitions = [], []
    previous = {}
    for ordinal, (stage, operation, rows) in enumerate(stages):
        graph, _, _ = reconcile_managed_graph(rows) if rows else ({}, (), {})
        require(all(model in _B_IDENTITY_MODELS for model, _, _ in graph.values()), "B_IDENTITY_PROFILE_NOT_REVIEWED")

        def lookup(model, value):
            key = row_key(dict(model=model, key={MODELS[model][1][0]: value}))
            require(key in graph, "UNOWNED_REFERENCE")
            return graph[key][1]

        for model, values, _ in graph.values():
            validate_model_profile(model, values, lookup, scenarios=(scenario,))
        images = {key: row for key, (_, _, row) in graph.items()}
        state = dict(identity=dict(case_id=case_id, stage=stage, ordinal=ordinal),
                     rows=[images[key] for key in sorted(images)], resource_multiplicity=[])
        state["state_digest"] = digest(state)
        if states:
            changes = []
            for key in sorted(previous.keys() | images.keys()):
                old, new = previous.get(key), images.get(key)
                if old != new:
                    require(old is None or new is None, "B_IDENTITY_WRITER_DEFERRED")
                    changes.append(dict(identity=(new if new is not None else old)["identity"],
                        before_digest=None if old is None else old["expected_row_digest"],
                        after_digest=None if new is None else new["expected_row_digest"]))
            transitions.append(dict(before_digest=states[-1]["state_digest"], after_digest=state["state_digest"],
                                    operation=operation, changes=changes))
        states.append(state)
        previous = images
    return dict(states=states, transitions=transitions)


def compile_b06_b11_scenario_case(case_id):
    """Compile the bounded identity slice, not a complete operational fixture or outcome."""
    specs = b06_b11_mandatory_case_specification()
    require(type(case_id) is str and case_id in {x["case_id"] for x in specs}, "B_IDENTITY_CASE_IDENTITY")
    spec = next(x for x in specs if x["case_id"] == case_id)
    namespace = next(ns for key, ns, _, _ in _B_IDENTITY_CASES if key == case_id)
    variant, scenario = spec["variant"], spec["scenario"]
    if spec["evidence_class"] == "DOMAIN_ONLY":
        key = f"Q869-B{namespace:02d}-duplicate"
        return dict(spec, fixture=None, fault=None, domain_input=dict(resources=[
            dict(resource_id=_b_identity_uuid(namespace, slot), employee_external_id=key) for slot in (1, 2)]))
    competitor = {"LOCAL_INACTIVE": (False, True, True), "ERP_INACTIVE": (True, False, True)}.get(
        variant, (True, True, False))
    current = _b_identity_component(namespace, 0,
        ambiguous=(scenario == "B06" and variant != "NAMESPACE_CONTROL") or variant == "AMBIGUOUS_OVERLAP",
        competitor=competitor, manager_missing=variant.startswith("MISSING_"),
        resource_missing=variant.endswith("_MISSING") or variant == "NAMESPACE_CONTROL",
        nonauthoritative=variant == "NAMESPACE_CONTROL")
    disjoint = variant in ("ORDINARY_DISJOINT", "AMBIGUOUS_DISJOINT", "BRIDGING")
    separate = (_b_identity_component(namespace, 10, ambiguous=variant == "AMBIGUOUS_DISJOINT",
                                      competitor=(False, True, False), eligible=False) if disjoint else None)
    generator_component = separate if disjoint else current if scenario == "B11" else None
    generator = None
    if generator_component is not None:
        user = generator_component["user"]["values"]
        generator = dict(local_user_id=user["id"], issuer=user["issuer"], subject=user["subject"],
                         email=generator_component["authenticated_email"], display_name=user["display_name"],
                         employee_external_id=user["employee_external_id"], roles=[], permissions=[], auth_mode="oidc",
                         authority="SYNTHETIC_TRUSTED_PRINCIPAL_INPUT")
    fault = None
    if variant in _B_IDENTITY_FAULTS:
        facts = _b_identity_facts(generator_component)
        if variant == "CONTRADICTORY":
            facts["users"][0]["business_contact_id"] = None
        elif variant == "INCOMPLETE":
            facts["contacts"] = []
        else:
            # The generator user still explicitly links to its own contact. At
            # the observation seam only, that contact now claims the current
            # employee key in the canonical RESOURCEPLANNER/EMPLOYEE namespace.
            # This connects both components rather than merely over-returning
            # disconnected facts. _b_identity_facts builds fresh dictionaries.
            facts["contacts"][0]["external_id"] = current["a"]["values"]["external_id"]
            for kind, entries in _b_identity_facts(current).items():
                facts[kind].extend(entries)
        for kind, identity_key in (("resources", "resource_id"), ("contacts", "contact_id"), ("users", "user_id")):
            facts[kind].sort(key=lambda row: row[identity_key])
        fault = dict(boundary="communication_generator_capture.read_recipient_identity_evidence",
                     operation=variant, observation=facts, persisted_mutation=False)
    stamp = "2030-01-01T00:00:00Z"
    competency = _b_identity_row("Competency", dict(id=_b_identity_uuid(namespace, 90),
        name=f"Q869-B{namespace:02d}-bound-competency", description=None, active=True, sort_order=0,
        resource_class_code=None, resource_class_version=1, created_at=stamp, updated_at=stamp))
    roots, dependents = [competency], []
    for component in (current, separate):
        if component is None:
            continue
        roots.extend(r for r in (component["a"], component["b"], component["contact"], component["project"]) if r is not None)
        dependents.append(component["user"])
        for member in component["members"]:
            dependents.append(_b_identity_row("ResourceCompetency",
                dict(resource_id=member["values"]["id"], competency_id=competency["values"]["id"]),
                [_b_identity_reference("resource_id", member), _b_identity_reference("competency_id", competency)]))
    project = current["project"]["values"]
    read_inputs = dict(scope="IDENTITY_SLICE_ONLY", current_project_ids=[project["id"]],
        erp_principals=[dict(project_id=project["id"], employee_external_id=project["project_manager_external_id"])],
        bound_competency_id=competency["values"]["id"], generator=generator,
        # The disjoint fixture's project is outside the originating projection;
        # its ERP principal must never be added to current acquisition authority.
        excluded_project_ids=[] if separate is None else [separate["project"]["values"]["id"]])
    fixture = dict(read_inputs=read_inputs, **_b_identity_path(case_id, scenario, roots, dependents, generator, fault))
    return json.loads(canonical(dict(spec, fixture=fixture, fault=fault, domain_input=None)))


def _b_identity_check_case(candidate):
    fields(candidate, "case_id matrix_row scenario variant evidence_class obligation_source obligations tier disposition "
                      "physical_status reason fixture fault domain_input")
    require(type(candidate["case_id"]) is str, "B_IDENTITY_CASE_IDENTITY")
    require(candidate["tier"] is None, "B_IDENTITY_TIER_UNAUTHORIZED")
    require(candidate["disposition"] == "BLOCKED" and candidate["physical_status"] == "NOT_RUN" and
            candidate["reason"] == _B_IDENTITY_BLOCKED, "B_IDENTITY_CASE_NOT_AUTHORIZED")


def validate_b06_b11_scenario_case(candidate):
    """Require exact independent case images, read inputs and obligations."""
    _b_identity_check_case(candidate)
    expected = compile_b06_b11_scenario_case(candidate["case_id"])
    for name in ("matrix_row", "scenario", "variant", "evidence_class", "obligation_source", "obligations"):
        require(canonical(candidate[name]) == canonical(expected[name]), "B_IDENTITY_SPECIFICATION_MISMATCH")
    for name in ("fault", "domain_input"):
        require(canonical(candidate[name]) == canonical(expected[name]), "B_IDENTITY_EVIDENCE_MISMATCH")
    if expected["fixture"] is None:
        require(candidate["fixture"] is None, "B_IDENTITY_EVIDENCE_MISMATCH")
    else:
        fields(candidate["fixture"], "read_inputs states transitions")
        for name, code in (("read_inputs", "B_IDENTITY_READ_INPUT_MISMATCH"),
                           ("states", "B_IDENTITY_REQUIRED_IMAGE_MISMATCH"),
                           ("transitions", "B_IDENTITY_TRANSITION_MISMATCH")):
            require(canonical(candidate["fixture"][name]) == canonical(expected["fixture"][name]), code)
    return {k: expected[k] for k in ("case_id", "evidence_class", "tier", "disposition", "physical_status", "reason")}


def validate_b06_b11_scenario_cases(candidates):
    """Every independent mandatory case exactly once; no self-confirming inventory."""
    require(type(candidates) is list, "B_IDENTITY_CASE_INVENTORY")
    mandatory = [spec["case_id"] for spec in b06_b11_mandatory_case_specification()]
    seen = {}
    for candidate in candidates:
        _b_identity_check_case(candidate)
        key = candidate["case_id"]
        require(key in mandatory and key not in seen, "B_IDENTITY_CASE_INVENTORY")
        seen[key] = candidate
    require(set(seen) == set(mandatory), "B_IDENTITY_CASE_INVENTORY")
    return [validate_b06_b11_scenario_case(seen[key]) for key in mandatory]


def _availability_known_shape_gaps(impact, pair):
    if pair[0] != "C08":
        return []
    found = set()
    for view in impact["rule_applicability"]:
        identity = view["state"]["identity"]
        if (identity["scenario"], identity["tier"]) != pair or not view["active"]:
            continue
        if view["availability_type"] != "Jour férié":
            continue
        if view["selector"]["kind"] == "ALL_RESOURCES" and not view["associations"]:
            found.add("ACTIVE_GLOBAL_EMPTY_GROUP")
        if view["selector"]["kind"] == "RESOURCE_CLASSES" and len(view["associations"]) > 1:
            found.add("ACTIVE_MULTIPLE_CLASS_MEMBERSHIPS")
        if view["start_date"] < impact["week_start"] or view["end_date"] > impact["week_end"]:
            found.add("ACTIVE_OUT_OF_WEEK_HOLIDAY")
    return sorted(set(_C08_REQUIRED_SHAPES) - found)


def _validate_availability_scenario_requirements(impact, requirements, approval_ref):
    """Compare separately specified exact paths against a validated impact.

    This checks a proposed independent requirement inventory; it cannot attest
    to who prepared it, compiler completeness, physical execution, or review.
    Until mandatory case-to-tier assignments and full fixture specifications
    are independently available, every path remains explicitly BLOCKED.
    """
    fields(requirements, "contract approval_ref paths")
    require(requirements["contract"] == AVAILABILITY_SCENARIO_REQUIREMENTS_CONTRACT,
            "SCENARIO_REQUIREMENTS_CONTRACT")
    require(requirements["approval_ref"] == approval_ref, "SCENARIO_REQUIREMENTS_APPROVAL")
    token(approval_ref)
    require(type(requirements["paths"]) is list, "SCENARIO_REQUIREMENTS_PATHS")
    states_by_pair, transitions_by_pair = {}, {}
    for state in impact["states"]:
        identity = state["identity"]
        pair = (identity["scenario"], identity["tier"])
        states_by_pair.setdefault(pair, []).append(dict(
            identity=identity, state_digest=state["state_digest"],
            managed_images=_impact_sorted([dict(identity=row["identity"],
                row_digest=row["expected_row_digest"]) for row in state["rows"]])))
    for transition in impact["transitions"]:
        identity = transition["before"]["identity"]
        pair = (identity["scenario"], identity["tier"])
        transitions_by_pair.setdefault(pair, []).append(transition)
    seen, results = set(), []
    for path in requirements["paths"]:
        fields(path, "scenario tier disposition reason case_requirements required_states required_transitions")
        pair = (path["scenario"], path["tier"])
        require(all(type(x) is str for x in pair) and pair in states_by_pair and pair not in seen,
                "SCENARIO_REQUIREMENTS_PATHS")
        seen.add(pair)
        require(path["disposition"] == "BLOCKED" and
                path["reason"] == "INDEPENDENT_COMPILER_REQUIREMENTS_UNAVAILABLE",
                "SCENARIO_REQUIREMENTS_NOT_AUTHORIZED")
        require(canonical(path["case_requirements"]) ==
                canonical(availability_scenario_case_requirements(pair[0])),
                "SCENARIO_CASE_REQUIREMENTS_MISMATCH")
        # Compare complete independent path requirements, not just the
        # supplied graph's internal consistency or a caller's matching digest.
        exact_views(path["required_states"], states_by_pair[pair],
                    "REQUIRED_STATE_OR_IMAGE_MISMATCH")
        exact_views(path["required_transitions"], transitions_by_pair.get(pair, []),
                    "REQUIRED_TRANSITION_MISMATCH")
        results.append(dict(scenario=pair[0], tier=pair[1], disposition="BLOCKED",
                            reason=path["reason"],
                            missing_known_shapes=_availability_known_shape_gaps(impact, pair)))
    require(seen == set(states_by_pair), "SCENARIO_REQUIREMENTS_PATHS")
    return json.loads(canonical(_impact_sorted(results)))


def validate_availability_scenario_requirements(impact, requirements, approval_ref):
    """Offline comparison only, with explicit unresolved case completeness."""
    return _validate_availability_scenario_requirements(
        validate_availability_impact(impact), requirements, approval_ref)


def validate_availability_manifest_binding(approval, plan):
    """Partial C1b.2a offline binding, NOT an amended approval or plan validator.

    The full canonical block is approved verbatim and covered by the exact
    manifest digest. The manifest is the identity universe; its representative
    image for each identity must occur in the approved state graphs. Changed
    images are explicitly included in those graphs, not inferred from a row
    key or accepted as physical ownership.

    A separate proposed exact scenario requirement inventory is mandatory and
    bound verbatim. Until independent compiler completeness, outcome expectations
    and preservation authority are established, every applicable grant is BLOCKED.
    No successful return supplies execution, reservation, recovery, probe or
    restart authority. The old authority entry points reject these documents.
    """
    fields(plan, "schema_version ownership_contract run_id source_head source_tree target tier scenarios week_start rows resource_multiplicity probe availability_impact scenario_requirements")
    require(type(plan["schema_version"]) is int and plan["schema_version"] == 3, "VERSION")
    _require_ownership_revision(plan)
    _require_ownership_revision(approval)
    require(_AMENDED_FIELDS <= approval.keys(), "IMPACT_APPROVAL_REQUIRED")
    # Check the unchanged approval fields internally. This is not conversion
    # or rebinding: the full amended document remains the only input to this
    # binding check, and its manifest digest is never recomputed or replaced.
    old_fields = _offline_validate_approval({k: v for k, v in approval.items()
                                    if k not in _AMENDED_FIELDS})
    uuid_text(plan["run_id"]); sha(plan["source_head"], 40); sha(plan["source_tree"], 40)
    validate_target(plan["target"])
    require(type(plan["tier"]) is str and plan["tier"] in TIERS, "PLAN_AUTHORITY")
    require(type(plan["scenarios"]) is list and bool(plan["scenarios"]) and
            all(type(x) is str and x in SCENARIOS for x in plan["scenarios"]) and
            len(set(plan["scenarios"])) == len(plan["scenarios"]), "PLAN_SCENARIOS")
    require(plan["source_head"] == old_fields["source_head"] and
            plan["source_tree"] == old_fields["source_tree"] and
            plan["target"] == old_fields["target"] and
            plan["week_start"] == old_fields["scope"]["week_start"], "PLAN_AUTHORITY")
    planned = {(scenario, plan["tier"]) for scenario in plan["scenarios"]}
    granted = {(g["scenario"], g["tier"]) for g in old_fields["grants"]}
    # This incomplete checkpoint deliberately permits no unrelated grants and
    # no probe authority; broader composition belongs to later integration.
    require(planned == granted, "IMPACT_GRANT_MISMATCH")
    require(plan["probe"] is None and old_fields["probe_permit"] is None and
            not (set(plan["scenarios"]) & PROBE_SCENARIOS), "C1B2B_PROBE_DEFERRED")
    require(old_fields["manifest_digest"] is not None and
            old_fields["manifest_digest"] == digest(plan), "PLAN_DIGEST_MISMATCH")

    impact = validate_availability_impact(plan["availability_impact"])
    require(canonical(approval["availability_impact"]) == canonical(impact),
            "IMPACT_APPROVAL_MISMATCH")
    require(impact["week_start"] == plan["week_start"], "IMPACT_WEEK_MISMATCH")
    paths = {(state["identity"]["scenario"], state["identity"]["tier"])
             for state in impact["states"]}
    require(paths == planned, "IMPACT_SCENARIO_PATH_MISMATCH")

    rows, _, _ = reconcile_managed_graph(plan["rows"])
    require(all(model in REVIEWED_PROFILES | {_IMPACT_RULE, _IMPACT_ASSOC} and
                model != "CommunicationBatchRow" for model, _, _ in rows.values()),
            "IMPACT_MODEL_NOT_REVIEWED")
    counts = {}
    for model, _, _ in rows.values():
        counts[model] = counts.get(model, 0) + 1
        require(counts[model] <= old_fields["fixture_limits"][plan["tier"]].get(model, 0),
                "FIXTURE_LIMIT")
    exact_views(plan["resource_multiplicity"], [], "MULTIPLICITY_VIEW_MISMATCH")

    manifest_images = {
        key: canonical(dict(row, **{name: _impact_sorted(row[name])
                   for name in ("alternate_keys", "collision_keys", "references")}))
        for key, (_, _, row) in rows.items()
    }
    seen, exact_images = set(), set()
    for state in impact["states"]:
        for row in state["rows"]:
            key = row_key(row["identity"])
            require(key in manifest_images, "IMPACT_MANIFEST_IDENTITY_MISMATCH")
            seen.add(key)
            if canonical(row) == manifest_images[key]:
                exact_images.add(key)
    require(seen == set(rows), "IMPACT_MANIFEST_IDENTITY_MISMATCH")
    require(exact_images == set(rows), "IMPACT_MANIFEST_IMAGE_MISMATCH")
    # Each transition is derived from the complete states by the existing
    # validator; do not create a second mutable image or ownership inventory.

    require(canonical(approval["scenario_requirements"]) == canonical(plan["scenario_requirements"]),
            "SCENARIO_REQUIREMENTS_APPROVAL_MISMATCH")
    _validate_availability_scenario_requirements(impact, plan["scenario_requirements"],
                                                 old_fields["approval_ref"])

    global_paths = {
        (view["state"]["identity"]["scenario"], view["state"]["identity"]["tier"])
        for view in impact["rule_applicability"]
        if view["active"] and view["selector"]["kind"] == "ALL_RESOURCES"
    }
    for item in old_fields["scope"]["expectations"]:
        pair = (item["scenario"], item["tier"])
        if pair in global_paths:
            require(item["status"] == "BLOCKED", "GLOBAL_OPERATIONAL_AUTHORITY_REQUIRED")
        # A graph alone cannot establish independently specified scenario
        # completeness or independent outcome/preservation expectations.
        require(item["status"] == "BLOCKED", "C1B2A_INDEPENDENT_EXPECTATIONS_DEFERRED")

# Public authority gates remain fail-closed until amended integration is accepted.
# Private _offline_* helpers exercise historical shared-field and journal mechanics
# without providing an alternate public validation/authorization mode.

def scope_expectation(a, scenario, tier):
    _defer_authority(a)

def validate_probe_permit(a, grants):
    _defer_authority(a)

def authorize_probe_window(a, now):
    _defer_authority(a)

def validate_approval(a):
    _defer_authority(a)

def authorize_window(a, now, *, recovery=False):
    _defer_authority(a)

def validate_preflight(a, observed):
    _require_ownership_revision(a)
    _require_ownership_revision(observed)
    _defer_authority(a)

def validate_ownership_structure(plan):
    _defer_authority(plan)

def validate_plan(a, plan, *, bound=True):
    _require_ownership_revision(a)
    _require_ownership_revision(plan)
    _defer_authority(a)

def authorize_mutation(a, plan, observation, preflight, env, now, *, recovery=False):
    _require_ownership_revision(a)
    _require_ownership_revision(plan)
    _defer_authority(a)

def initial_journal(plan):
    _defer_authority(plan)

def validate_journal(plan, journal):
    _defer_authority(plan)

def transition(plan, journal, state, *, confirmed=(), pending=(), independent=False, uncertain=False, observations=None):
    _defer_authority(plan)

def reconcile(plan, journal, observations):
    _defer_authority(plan)

def store_journal(path, plan, *, previous=None, state=None, **transition_evidence):
    _defer_authority(plan)

def validate_restart(a, plan, journal, observed, now):
    _require_ownership_revision(a)
    _require_ownership_revision(plan)
    _defer_authority(a)

def run_record(a, plan):
    _require_ownership_revision(a)
    _require_ownership_revision(plan)
    _defer_authority(a)


class SafetyController:
    """Operational admission remains unavailable pending amended authority."""
    def __init__(self, approval):
        _defer_authority(approval)

# C1b.2a-V2b.2a: standalone manager/population/binding specifications.
# These records cannot authorize an operational fixture or writer.
_B_MPB_CASES = (
    ("B01-ERP-ONLY", 21, "B01", "ERP_ONLY"),
    ("B01-HIDDEN-NOMINATION", 22, "B01", "HIDDEN"),
    ("B01-DISTINCT-NOMINATION", 23, "B01", "DISTINCT"),
    ("B03-GLOBAL-MIXED", 24, "B03", "GLOBAL"),
    ("B03-LEGACY-TEXT-ONLY", 25, "B03", "LEGACY_TEXT"),
    ("B04-ACTIVE-BINDING", 26, "B04", "ACTIVE"),
    ("B04-RENAME-BINDING", 27, "B04", "RENAME"),
    ("B04-EMPTY-POPULATION", 28, "B04", "EMPTY"),
    ("B04-INACTIVE-BINDING", 29, "B04", "INACTIVE"),
    ("B04-MISSING-BINDING", 30, "B04", "MISSING"),
    ("B04-BLANK-BINDING", 31, "B04", "BLANK"),
    ("B04-UNKNOWN-BINDING", 32, "B04", "UNKNOWN"),
    ("B04-INEXACT-BINDING", 33, "B04", "INEXACT"),
    ("B04-PADDED-BINDING", 34, "B04", "PADDED"),
    ("B04-OVERLONG-BINDING", 35, "B04", "OVERLONG"),
    ("B04-ACTIVITY-TRANSITIONS", 36, "B04", "ACTIVITY"),
)
_B_MPB_MODELS = _B_IDENTITY_MODELS | {"ProjectCoManager"}
_B_MPB_REASON = "B01_B03_B04_CASE_TO_TIER_AUTHORITY_UNSPECIFIED"
_B_MPB_STAMP = "2030-01-01T00:00:00Z"
_B_MPB_UPDATED = "2030-01-02T00:00:00Z"


def b01_b03_b04_mandatory_case_specification():
    result = []
    for case, _, scenario, variant in _B_MPB_CASES:
        blocked = ["CASE_TO_TIER_AUTHORITY", "PHYSICAL_EXECUTION", "INDEPENDENT_OUTCOME"]
        if scenario == "B01":
            obligations = ["EXACT_ERP_PRINCIPAL", "EXACT_RAW_NOMINATION", "EFFECTIVE_PRESENTATION",
                           "TO_IDENTITY_DEDUPLICATION", "CONTACT_ADDRESS_AUTHORITY"]
            obligations.append({"ERP_ONLY": "EXPLICIT_EMPTY_NOMINATION", "HIDDEN": "RETAIN_HIDDEN_ROLE",
                                "DISTINCT": "NO_NAME_BASED_EQUIVALENCE"}[variant])
            blocked.append("COMPLETE_ORIGINATING_PROJECTION_PROFILE_GATED")
        else:
            obligations = ["EXACT_STABLE_COMPETENCY_ID", "NO_LABEL_OR_LEGACY_TEXT_INFERENCE",
                           "NO_BINDING_OR_MEMBERSHIP_REPAIR", "RESOURCE_EMAIL_AUTHORITY",
                           "NO_LOGIN_OR_SECURITY_ROLE_DEPENDENCY"]
            blocked.extend(("DEPLOYMENT_BINDING_UNVERIFIED", "GLOBAL_POPULATION_BACKGROUND_UNVERIFIED"))
            if scenario == "B03":
                obligations.extend(("GLOBAL_MEMBERSHIP", "INDEPENDENT_ACTIVITY_FLAGS", "EXCLUDE_NONMEMBERS",
                                    "SAME_POPULATION_ACROSS_PROJECTS"))
            else:
                obligations.extend(("PRECISE_BINDING_DIAGNOSTIC", "DISTINGUISH_VALID_EMPTY_FROM_INVALID"))
                if variant == "RENAME":
                    obligations.append("RETAIN_BOUND_ID_AFTER_RENAME")
        gated = variant == "LEGACY_TEXT"
        if gated:
            blocked.append("RESOURCE_LEGACY_COMPETENCIES_FIELD_PROFILE_GATED")
        result.append(dict(case_id=case, scenario=scenario, variant=variant,
                           obligation_source="RUNBOOK_B01_B03_B04", obligations=obligations,
                           evidence_class="PROFILE_GATED" if gated else "SCHEMA_COMPATIBLE_SYNTHETIC",
                           tier=None, disposition="BLOCKED", physical_status="NOT_RUN",
                           reason=_B_MPB_REASON, blocked_by=blocked))
    return result


def _bmp_row(model, values, references=()):
    require(model in _B_MPB_MODELS and model in REVIEWED_PROFILES, "B_MPB_PROFILE_NOT_REVIEWED")
    return dict(identity=derived_identity(model, values), values=values,
                alternate_keys=derived_alternate_keys(model, values),
                collision_keys=derived_collision_keys(model, values), references=list(references),
                expected_row_digest=managed_row_digest(model, values))


def _bmp_modified(row, **updates):
    return _bmp_row(row["identity"]["model"], dict(row["values"], **updates), row["references"])


def _bmp_delta(old, new):
    row = old if old is not None else new
    if old is None or new is None:
        kind = ("ADD_" if old is None else "REMOVE_") + (
            "MEMBERSHIP" if row["identity"]["model"] == "ResourceCompetency" else "ROW")
    else:
        kind = "MODIFY_ROW"
    before, after = ({} if r is None else r["values"] for r in (old, new))
    changes = {k: dict(before=before.get(k), after=after.get(k)) for k in sorted(before.keys() | after.keys())
               if k not in before or k not in after or before[k] != after[k]}
    return dict(identity=row["identity"], kind=kind, fields=changes,
                before_digest=None if old is None else old["expected_row_digest"],
                after_digest=None if new is None else new["expected_row_digest"])


def _bmp_path(case_id, scenario, stages):
    """Validate exact controlled stage images; writers are only data specifications."""
    states, edges, reads = [], [], []
    previous = {}
    for ordinal, (stage, operation, rows, writer, read) in enumerate(stages):
        graph, _, _ = reconcile_managed_graph(rows) if rows else ({}, (), {})
        require(all(model in _B_MPB_MODELS for model, _, _ in graph.values()), "B_MPB_PROFILE_NOT_REVIEWED")

        def lookup(model, value):
            key = row_key(dict(model=model, key={MODELS[model][1][0]: value}))
            require(key in graph, "UNOWNED_REFERENCE")
            return graph[key][1]

        for model, values, _ in graph.values():
            validate_model_profile(model, values, lookup, scenarios=(scenario,))
        images = {key: row for key, (_, _, row) in graph.items()}
        state = dict(identity=dict(case_id=case_id, stage=stage, ordinal=ordinal),
                     rows=[images[key] for key in sorted(images)], resource_multiplicity=[])
        state["state_digest"] = digest(state)
        if states:
            changes = [_bmp_delta(previous.get(key), images.get(key))
                       for key in sorted(previous.keys() | images.keys()) if previous.get(key) != images.get(key)]
            if stage == "READ":
                require(not changes and read is not None and writer is None, "B_MPB_READ_MUTATION")
                reads.append(dict(state_digest=state["state_digest"], ordinal=ordinal, **read))
            elif stage == "WRITER":
                require(read is None and writer is not None and len(changes) == 1, "B_MPB_WRITER_SCOPE")
                require({k: changes[0][k] for k in ("identity", "kind", "fields")} == writer,
                        "B_MPB_WRITER_SCOPE")
            else:
                require(writer is None and read is None and bool(changes) and
                        all(c["kind"].startswith("ADD_" if stage == "SETUP" else "REMOVE_") for c in changes),
                        "B_MPB_SETUP_CLEANUP_SCOPE")
            edges.append(dict(operation=operation, before_digest=states[-1]["state_digest"],
                              after_digest=state["state_digest"], changes=changes, writer=writer))
        states.append(state)
        previous = images
    return dict(states=states, transitions=edges, reads=reads)


def compile_b01_b03_b04_scenario_case(case_id):
    """Fixed standalone cases; no candidate input, evaluator or operational writer."""
    specs = b01_b03_b04_mandatory_case_specification()
    require(type(case_id) is str and case_id in {x["case_id"] for x in specs}, "B_MPB_CASE_IDENTITY")
    spec = next(x for x in specs if x["case_id"] == case_id)
    namespace = next(ns for key, ns, _, _ in _B_MPB_CASES if key == case_id)
    scenario, variant = spec["scenario"], spec["variant"]
    if variant == "LEGACY_TEXT":
        # The reviewed Resource profile explicitly requires competencies=None.
        # Do not fabricate a valid managed image or silently omit this control.
        return dict(spec, fixture=None, gated_input=dict(model="Resource", field="competencies",
            required_shape="BOUND_LABEL_TEXT_WITHOUT_CANONICAL_MEMBERSHIP"))

    def uid(slot):
        return _b_identity_uuid(namespace, slot)

    def component(offset):
        return _b_identity_component(namespace, offset, ambiguous=False, eligible=False)

    def competency(slot, name):
        # A hex letter permits a genuinely inexact case variant of the bound ID.
        return _bmp_row("Competency", dict(id=f"8692a000-0000-4000-8000-{namespace:02d}{slot:010d}",
            name=name, description=None, active=True, sort_order=0, resource_class_code=None,
            resource_class_version=1, created_at=_B_MPB_STAMP, updated_at=_B_MPB_STAMP))

    def member(resource, comp):
        return _bmp_row("ResourceCompetency", dict(resource_id=resource["values"]["id"],
            competency_id=comp["values"]["id"]), [_b_identity_reference("resource_id", resource),
                _b_identity_reference("competency_id", comp)])

    roots, users, links = [], [], []
    stages = [("BASELINE", "NONE", [], None, None)]

    def add_stage(stage, op, rows, writer=None, read=None):
        stages.append((stage, op, list(rows), writer, read))

    def setup():
        add_stage("SETUP", "ADD_ROOTS", roots)
        if users:
            add_stage("SETUP", "ADD_USERS", roots + users)
        if links:
            add_stage("SETUP", "ADD_LINKS", roots + users + links)

    def read(inputs, expected):
        add_stage("READ", "READ_CURRENT", roots + users + links,
                  read=dict(inputs=inputs, expected_obligations=expected))

    def modify_root(row, operation, fields):
        # Callers independently specify exact before/after values and fields.
        require(all(row["values"][k] == v["before"] for k, v in fields.items()), "B_MPB_WRITER_BEFORE")
        new = _bmp_modified(row, **{k: v["after"] for k, v in fields.items()})
        roots[roots.index(row)] = new
        add_stage("WRITER", operation, roots + users + links,
                  dict(identity=row["identity"], kind="MODIFY_ROW", fields=fields))
        return new

    def change_member(row, add):
        if add:
            links.append(row)
        else:
            links.remove(row)
        fields = {k: dict(before=None if add else v, after=v if add else None)
                  for k, v in row["values"].items()}
        add_stage("WRITER", "ADD_MEMBERSHIP" if add else "REMOVE_MEMBERSHIP", roots + users + links,
                  dict(identity=row["identity"], kind="ADD_MEMBERSHIP" if add else "REMOVE_MEMBERSHIP", fields=fields))

    if scenario == "B01":
        pm = component(0)
        roots.extend((pm["a"], pm["contact"], pm["project"]))
        users.append(pm["user"])
        nominated = []
        effective = []
        groups = [dict(resource_id=uid(1), contact_id=uid(3), roles=["MANAGER"], channel="TO",
                       address_source="BUSINESS_CONTACT_EMAIL")]
        if variant != "ERP_ONLY":
            co = pm if variant == "HIDDEN" else component(10)
            if variant == "DISTINCT":
                # Same presentation names do not establish identity equivalence.
                contact = _bmp_modified(co["contact"], display_name=pm["contact"]["values"]["display_name"])
                user = _bmp_modified(co["user"], display_name=pm["user"]["values"]["display_name"])
                roots.extend((co["a"], contact))
                users.append(user)
                effective.append(uid(13))
                groups.append(dict(resource_id=uid(11), contact_id=uid(13), roles=["CO_MANAGER"],
                                   channel="TO", address_source="BUSINESS_CONTACT_EMAIL"))
            else:
                contact = pm["contact"]
                groups[0]["roles"].append("CO_MANAGER")
            nominated.append(contact["values"]["id"])
            links.append(_bmp_row("ProjectCoManager", dict(project_id=uid(5), business_contact_id=nominated[0],
                created_at=_B_MPB_STAMP, created_by_user_id=uid(4)), [
                    _b_identity_reference("project_id", pm["project"]),
                    _b_identity_reference("business_contact_id", contact),
                    _b_identity_reference("created_by_user_id", pm["user"])]))
        setup()
        read(dict(scope="MANAGER_NOMINATION_SLICE", originating_project_ids=[uid(5)]),
             dict(erp_principal=dict(project_id=uid(5), employee_external_id=f"Q869-B{namespace:02d}-00-A"),
                  nomination_contact_ids=nominated, effective_manager_contact_id=uid(3),
                  effective_co_manager_contact_ids=effective, manager_to_contributions=groups))
    else:
        label = f"Q869-B{namespace:02d}-bound"
        bound, other = competency(90, label), competency(91, label + "-other")
        binding = bound["values"]["id"]
        roots.extend((bound, other))
        count = 6 if variant == "GLOBAL" else 2
        resources = [component(10 * i)["a"] for i in range(count)]
        if variant == "GLOBAL":
            resources[2] = _bmp_modified(resources[2], active=False)
            resources[3] = _bmp_modified(resources[3], erp_active=False)
        roots.extend(resources)
        if variant == "GLOBAL":
            roots.extend(_bmp_modified(component(offset)["project"], project_manager_external_id=None)
                         for offset in (0, 10))
            links.extend(member(resources[i], bound) for i in (0, 1, 2, 3))
            links.append(member(resources[5], other))
        else:
            if variant != "ACTIVE":
                links.append(member(resources[0], bound))
            links.append(member(resources[1], bound if variant == "ACTIVITY" else other))
        setup()

        def population_read(configured, expected_ids, diagnostic=None, projects=()):
            read(dict(scope="GLOBAL_POPULATION_SLICE", originating_project_ids=list(projects),
                      synthetic_binding=configured), dict(eligible_resource_ids=expected_ids,
                      diagnostic=diagnostic, complete=diagnostic is None, address_authority="RESOURCE_EMAIL"))

        if variant == "GLOBAL":
            for project in (uid(5), uid(15)):
                population_read(binding, [uid(1), uid(11)], projects=(project,))
        elif variant in ("MISSING", "BLANK", "UNKNOWN", "INEXACT", "PADDED", "OVERLONG"):
            configured = {"MISSING": None, "BLANK": "  ", "UNKNOWN": uid(99), "INEXACT": binding.upper(),
                          "PADDED": binding + " ", "OVERLONG": binding + "x"}[variant]
            diagnostic = "MISSING" if variant in ("MISSING", "BLANK") else "INVALID"
            population_read(configured, [], "SUPERINTENDENT_BINDING_" + diagnostic)
        else:
            eligible = [] if variant == "ACTIVE" else [uid(1), uid(11)] if variant == "ACTIVITY" else [uid(1)]
            population_read(binding, eligible)
            if variant == "ACTIVE":
                change_member(member(resources[0], bound), True)
                population_read(binding, [uid(1)])
            elif variant == "EMPTY":
                change_member(member(resources[0], bound), False)
                population_read(binding, [])
            elif variant == "RENAME":
                modify_root(bound, "RENAME_BOUND_COMPETENCY", dict(name=dict(before=label, after=label + "-renamed"),
                            updated_at=dict(before=_B_MPB_STAMP, after=_B_MPB_UPDATED)))
                population_read(binding, [uid(1)])
                modify_root(other, "REUSE_OLD_LABEL", dict(name=dict(before=label + "-other", after=label),
                            updated_at=dict(before=_B_MPB_STAMP, after=_B_MPB_UPDATED)))
                population_read(binding, [uid(1)])
            elif variant == "INACTIVE":
                modify_root(bound, "DEACTIVATE_BINDING", dict(active=dict(before=True, after=False),
                            updated_at=dict(before=_B_MPB_STAMP, after=_B_MPB_UPDATED)))
                population_read(binding, [], "SUPERINTENDENT_BINDING_INACTIVE")
            elif variant == "ACTIVITY":
                modify_root(resources[0], "DEACTIVATE_LOCAL_RESOURCE", dict(active=dict(before=True, after=False),
                            updated_at=dict(before=_B_MPB_STAMP, after=_B_MPB_UPDATED)))
                population_read(binding, [uid(11)])
                modify_root(resources[1], "DEACTIVATE_ERP_RESOURCE", dict(erp_active=dict(before=True, after=False),
                            updated_at=dict(before=_B_MPB_STAMP, after=_B_MPB_UPDATED)))
                population_read(binding, [])
    if links:
        add_stage("CLEANUP", "REMOVE_LINKS", roots + users)
    if users:
        add_stage("CLEANUP", "REMOVE_USERS", roots)
    add_stage("CLEANUP", "REMOVE_ROOTS", [])
    return json.loads(canonical(dict(spec, fixture=_bmp_path(case_id, scenario, stages), gated_input=None)))


def validate_b01_b03_b04_scenario_case(candidate):
    fields(candidate, "case_id scenario variant obligation_source obligations evidence_class tier disposition "
                      "physical_status reason blocked_by fixture gated_input")
    require(candidate["tier"] is None, "B_MPB_TIER_UNAUTHORIZED")
    require(candidate["disposition"] == "BLOCKED" and candidate["physical_status"] == "NOT_RUN",
            "B_MPB_CASE_NOT_AUTHORIZED")
    expected = compile_b01_b03_b04_scenario_case(candidate["case_id"])
    for key in expected:
        require(canonical(candidate[key]) == canonical(expected[key]), "B_MPB_CASE_MISMATCH")
    return {k: expected[k] for k in ("case_id", "scenario", "evidence_class", "tier", "disposition", "physical_status", "reason")}


def validate_b01_b03_b04_scenario_cases(candidates):
    require(type(candidates) is list, "B_MPB_CASE_INVENTORY")
    mandatory = [spec["case_id"] for spec in b01_b03_b04_mandatory_case_specification()]
    seen = {}
    for candidate in candidates:
        require(type(candidate) is dict and type(candidate.get("case_id")) is str, "B_MPB_CASE_INVENTORY")
        key = candidate["case_id"]
        require(key in mandatory and key not in seen, "B_MPB_CASE_INVENTORY")
        seen[key] = candidate
    require(set(seen) == set(mandatory), "B_MPB_CASE_INVENTORY")
    return [validate_b01_b03_b04_scenario_case(seen[key]) for key in mandatory]
# C1b.2a-V2b.2a-R1: non-managed legacy-text behavioral specification.
# Retain the accepted compiler as the exact source prefix for replay. Only the
# legacy-text record takes the new dispatch; managed paths remain unchanged.
_v2b2a_specification = b01_b03_b04_mandatory_case_specification
_v2b2a_compile = compile_b01_b03_b04_scenario_case
_v2b2a_validate = validate_b01_b03_b04_scenario_case


def b01_b03_b04_mandatory_case_specification():
    records = _v2b2a_specification()
    for record in records:
        if record["case_id"] == "B03-LEGACY-TEXT-ONLY":
            record["evidence_class"] = "NON_MANAGED_BEHAVIORAL"
    return records


def _legacy_text_behavioral_specification():
    # Relevant subset of the exact supporting SQLite test, not its full fixture.
    # R-TEXT's activity flags are true by the model's server defaults.
    inputs = dict(binding="COMP-869", competency=dict(id="COMP-869", name="Surintendant", active=True),
                  resources=[dict(id="R-ELIGIBLE", active=True, erp_active=True, competencies=None,
                                  email=None, canonical_competency_ids=["COMP-869"]),
                             dict(id="R-TEXT", active=True, erp_active=True, competencies="Surintendant",
                                  email=None, canonical_competency_ids=[])])
    # Fixed expectations, not derived from the input or an observed result.
    expectation = dict(eligible_resource_ids=["R-ELIGIBLE"], excluded_resource_ids=["R-TEXT"],
                       complete=True, diagnostic=None, legacy_text_confers_eligibility=False,
                       address_authority="RESOURCE_EMAIL")
    evidence = dict(file="tests/test_superintendent_population.py",
                    source_blob="0656c249c4308c98bf90222d2debabc347518263",
                    test_class="SuperintendentPopulationTests",
                    test_method="test_canonical_membership_and_independent_active_flags",
                    historical_execution=dict(source_head="b0075fedf709f379e244a9a3c1cf3b4478e41aa5",
                                              workflow_number=3295, run_id=46461349199,
                                              job_id=141998219800, attempt=1, outcome="PASS",
                                              environment="SQLITE_IN_MEMORY"))
    return dict(input_scope="LEGACY_TEXT_CONTROL_SUBSET", inputs=inputs, input_digest=digest(inputs),
                expectation=expectation, expectation_digest=digest(expectation), evidence_reference=evidence)


def compile_b01_b03_b04_scenario_case(case_id):
    record = _v2b2a_compile(case_id)
    if case_id == "B03-LEGACY-TEXT-ONLY":
        record["behavioral_specification"] = _legacy_text_behavioral_specification()
    return record


def validate_b01_b03_b04_scenario_case(candidate):
    if type(candidate) is not dict or candidate.get("case_id") != "B03-LEGACY-TEXT-ONLY":
        return _v2b2a_validate(candidate)
    expected = compile_b01_b03_b04_scenario_case("B03-LEGACY-TEXT-ONLY")
    fields(candidate, " ".join(expected))
    require(candidate["fixture"] is None, "B_MPB_NON_MANAGED_FIXTURE_PROHIBITED")
    require(candidate["tier"] is None, "B_MPB_TIER_UNAUTHORIZED")
    require(candidate["disposition"] == "BLOCKED" and candidate["physical_status"] == "NOT_RUN",
            "B_MPB_CASE_NOT_AUTHORIZED")
    for key in expected:
        require(canonical(candidate[key]) == canonical(expected[key]), "B_MPB_CASE_MISMATCH")
    return {k: expected[k] for k in ("case_id", "scenario", "evidence_class", "tier", "disposition", "physical_status", "reason")}


# C1b.2a-V2b.2b.1: independent B05 address/identity slice specifications.
# Fixed independent expected codes: resource input, existing contact input,
# identity relationship, employee failure, selected existing source, mandatory
# channel, mandatory blocker, existing warning. No observed outcomes.
_B05_CASES = (
    ("MISSING", 37, "MISSING", None, "NONE", "MISSING", None, None, "MISSING", None),
    ("INVALID", 38, "INVALID", None, "NONE", "INVALID", None, None, "INVALID", None),
    ("VALID", 39, "VALID", None, "NONE", None, None, "CC", None, None),
    ("CANONICAL-TO-MISSING", 40, "MISSING", "VALID", "PROVEN", "MISSING", "BUSINESS_CONTACT_EMAIL", "TO", None, None),
    ("CANONICAL-TO-INVALID", 41, "INVALID", "VALID", "PROVEN", "INVALID", "BUSINESS_CONTACT_EMAIL", "TO", None, None),
    ("CONTACT-MISSING-FALLBACK", 42, "VALID", "MISSING", "PROVEN", None, "RESOURCE_EMAIL", "TO", None, None),
    ("CONTACT-INVALID-NO-FALLBACK", 43, "VALID", "INVALID", "PROVEN", None, "BUSINESS_CONTACT_EMAIL", "CC", None, "INVALID"),
    ("CONTACT-MISSING-BOTH", 44, "MISSING", "MISSING", "PROVEN", "MISSING", "RESOURCE_EMAIL", None, "MISSING", "MISSING"),
    ("UNLINKED-MISSING-CONTACT", 45, "VALID", "MISSING", "UNLINKED", None, "BUSINESS_CONTACT_EMAIL", "CC", None, "MISSING"),
    ("UNLINKED-EQUAL-NAME", 46, "MISSING", "VALID", "UNLINKED", "MISSING", "BUSINESS_CONTACT_EMAIL", None, "MISSING", None),
    ("AMBIGUOUS-IDENTITY", 47, "MISSING", "VALID", "AMBIGUOUS", "MISSING", "BUSINESS_CONTACT_EMAIL", None, "MISSING", None),
    ("AMBIGUOUS-IDENTITY-NO-FALLBACK", 48, "VALID", "MISSING", "AMBIGUOUS", None, "BUSINESS_CONTACT_EMAIL", "CC", None, "MISSING"),
    ("AMBIGUOUS-COMMA-LIST", 49, "COMMA_LIST", None, "NONE", "AMBIGUOUS", None, None, "AMBIGUOUS", None),
    ("AMBIGUOUS-SEMICOLON-LIST", 50, "SEMICOLON_LIST", None, "NONE", "AMBIGUOUS", None, None, "AMBIGUOUS", None),
    ("AMBIGUOUS-MULTIPLE-AT", 51, "MULTIPLE_AT", None, "NONE", "AMBIGUOUS", None, None, "AMBIGUOUS", None),
    ("BLANK-ADDRESS", 52, "BLANK", None, "NONE", "MISSING", None, None, "MISSING", None),
    ("HEADER-INJECTION", 53, "CONTROL", None, "NONE", "HEADER_INJECTION", None, None, "HEADER_INJECTION", None),
)
_B05_GATED = frozenset({"COMMA_LIST", "SEMICOLON_LIST", "MULTIPLE_AT", "BLANK", "CONTROL"})


def b05_mandatory_case_specification():
    records = []
    for suffix, _, resource, contact, relation, *_ in _B05_CASES:
        blocked = ["CASE_TO_TIER_AUTHORITY", "ALLOCATION_AUTHORITY_UNVERIFIED",
                   "PHYSICAL_EXECUTION", "INDEPENDENT_OUTCOME", "DEPLOYMENT_BINDING_UNVERIFIED",
                   "GLOBAL_POPULATION_BACKGROUND_UNVERIFIED"]
        if contact is not None:
            blocked.append("COMPLETE_ORIGINATING_PROJECTION_PROFILE_GATED")
        if resource in _B05_GATED:
            blocked.extend(("RESOURCE_EMAIL_SHAPE_PROFILE_GATED", "EVIDENCE_DISPOSITION_REVIEW_REQUIRED"))
        records.append(dict(case_id="B05-" + suffix, scenario="B05",
            evidence_class="PROFILE_GATED" if resource in _B05_GATED else "SCHEMA_COMPATIBLE_SYNTHETIC",
            tier=None, disposition="BLOCKED", physical_status="NOT_RUN",
            obligation_source="RUNBOOK_B05", reason="B05_CASE_TO_TIER_AUTHORITY_UNSPECIFIED",
            blocked_by=blocked))
    return records


def compile_b05_scenario_case(case_id):
    """Owned S/R slice or explicitly unsupported raw input; never an operational fixture grant."""
    require(type(case_id) is str, "B05_CASE_IDENTITY")
    specs = b05_mandatory_case_specification()
    require(case_id in {s["case_id"] for s in specs}, "B05_CASE_IDENTITY")
    spec = next(s for s in specs if s["case_id"] == case_id)
    suffix, ns, resource_kind, contact_kind, relation, failure, selected_source, channel, blocker, warning = next(
        row for row in _B05_CASES if "B05-" + row[0] == case_id)
    prefix = f"Q869-B{ns:02d}-00"
    uid = lambda slot: _b_identity_uuid(ns, slot)
    resource_id, contact_id, project_id = uid(1), uid(3), uid(5)
    binding = uid(90)
    display = prefix + "-A"

    def raw(kind, stem):
        if kind == "MISSING":
            return None
        if kind == "INVALID":
            return stem + "-invalid"
        if kind == "VALID":
            return stem + "@example.invalid"
        # These unsupported strings exist only in the gated behavioral input.
        if kind == "BLANK":
            return "  "
        if kind == "CONTROL":
            return "a" + chr(64) + "example.test" + chr(10)
        return ("a" + chr(64) + "example.test" +
                {"COMMA_LIST": ",", "SEMICOLON_LIST": ";", "MULTIPLE_AT": " "}[kind] +
                "b" + chr(64) + "example.test")

    resource_raw = raw(resource_kind, display)
    contact_raw = raw(contact_kind, prefix + "-manager") if contact_kind is not None else None
    contact_display = display if suffix == "UNLINKED-EQUAL-NAME" else prefix + "-contact"
    fallback_id = resource_id if relation == "PROVEN" else None
    inputs = dict(scope="B05_ADDRESS_IDENTITY_SLICE", synthetic_binding=binding,
                  originating_project_ids=[project_id] if contact_kind is not None else [],
                  eligible_employee=dict(resource_id=resource_id, display_name=display,
                      active=True, erp_active=True, canonical_competency_ids=[binding], raw_address=resource_raw),
                  bound_competency=dict(id=binding, active=True),
                  existing_contact=None if contact_kind is None else dict(contact_id=contact_id,
                      display_name=contact_display, raw_address=contact_raw, role="CO_MANAGER",
                      requested_channel="TO", address_source="BUSINESS_CONTACT_EMAIL",
                      proven_fallback_resource_id=fallback_id))
    # These fixed expectations are specified from the matrix, not evaluated
    # from candidate observations, graph results or actual recipients.
    def contribution(kind, identity, name, role, requested, source, address, error):
        return dict(identity=dict(kind=kind, id=identity), display_name=name, role=role,
                    requested_channel=requested, address_source=source, raw_address=address,
                    resolved_address=address if error is None else None, address_failure=error)

    mandatory_contribution = contribution("RESOURCE", resource_id, display, "SUPERINTENDENT", "CC",
                                          "RESOURCE_EMAIL", resource_raw, failure)
    existing = None
    if contact_kind is not None:
        existing_raw = resource_raw if selected_source == "RESOURCE_EMAIL" else contact_raw
        existing = contribution("CONTACT", contact_id, contact_display, "CO_MANAGER", "TO",
                                selected_source, existing_raw, warning)
    recipients = []
    if existing is not None and warning is None:
        recipients.append(dict(channel="TO", address=existing["resolved_address"], selected=existing,
                               contributions=[existing] + ([mandatory_contribution] if channel == "TO" else [])))
    if channel == "CC":
        recipients.append(dict(channel="CC", address=resource_raw, selected=mandatory_contribution,
                               contributions=[mandatory_contribution]))
    diagnostic = None if failure is None else dict(resource_id=resource_id, display_name=display,
        reason=failure, action="CORRECT_EMPLOYEE_EMAIL_REGENERATE_PREVIEW")
    expectation = dict(population_complete=True, binding_diagnostic=None, eligible_resource_ids=[resource_id],
        employee_address=mandatory_contribution, employee_diagnostic=diagnostic,
        identity_relationship=relation, canonical_to_resource_id=fallback_id,
        mandatory=dict(resource_id=resource_id, effective_address=(existing["resolved_address"] if channel == "TO"
            else resource_raw if channel == "CC" else None), fulfilled_by_existing=channel == "TO",
            blocker_reason=blocker), mandatory_complete=blocker is None,
        recipients=recipients, unusable_existing=[] if warning is None else [existing])
    if resource_kind in _B05_GATED:
        # Not a managed fixture and not an approved alternative evidence
        # classification. Preserve exact existing behavioral regression identity.
        return dict(spec, fixture=None, gated_input=dict(model="Resource", field="email",
            profile_rejection="UNSAFE_EMAIL", inputs=inputs, input_digest=digest(inputs),
            expectation=expectation, expectation_digest=digest(expectation),
            evidence_reference=dict(file="tests/test_superintendent_recipient_resolution.py",
                source_blob="c1f7f0e2b9c2e2a5ff81f9cd5dd8441815d4c4c7",
                test_class="SuperintendentAddressTests",
                test_method="test_missing_invalid_ambiguous_and_injection_are_distinct",
                scope="RAW_ADDRESS_RESOLUTION_ONLY")))
    component = _b_identity_component(ns, 0, ambiguous=relation == "AMBIGUOUS")
    employee = _bmp_modified(component["a"], email=resource_raw)
    competency = _bmp_row("Competency", dict(id=binding, name=prefix + "-bound",
        description=None, active=True, sort_order=0, resource_class_code=None,
        resource_class_version=1, created_at=_B_MPB_STAMP, updated_at=_B_MPB_STAMP))
    roots = [employee, competency]
    users = []
    links = [_bmp_row("ResourceCompetency", dict(resource_id=resource_id, competency_id=binding),
        [_b_identity_reference("resource_id", employee), _b_identity_reference("competency_id", competency)])]
    if contact_kind is not None:
        contact = _bmp_modified(component["contact"], email=contact_raw, display_name=contact_display)
        user = component["user"]
        if relation == "UNLINKED":
            contact = _bmp_modified(contact, external_system="ACUMATICA")
            user = _bmp_modified(user, employee_external_id=None)
        project = _bmp_modified(component["project"], project_manager_external_id=None)
        roots.extend((contact, project))
        if relation == "AMBIGUOUS":
            roots.append(component["b"])
        users.append(user)
        links.append(_bmp_row("ProjectCoManager", dict(project_id=project_id,
            business_contact_id=contact_id, created_at=_B_MPB_STAMP, created_by_user_id=uid(4)),
            [_b_identity_reference("project_id", project), _b_identity_reference("business_contact_id", contact),
             _b_identity_reference("created_by_user_id", user)]))
    stages = [("BASELINE", "NONE", [], None, None),
              ("SETUP", "ADD_ROOTS", roots, None, None)]
    if users:
        stages.append(("SETUP", "ADD_USERS", roots + users, None, None))
    stages.extend((("SETUP", "ADD_LINKS", roots + users + links, None, None),
                   ("READ", "READ_CURRENT", roots + users + links, None,
                    dict(inputs=inputs, expected_obligations=expectation)),
                   ("CLEANUP", "REMOVE_LINKS", roots + users, None, None)))
    if users:
        stages.append(("CLEANUP", "REMOVE_USERS", roots, None, None))
    stages.append(("CLEANUP", "REMOVE_ROOTS", [], None, None))
    return json.loads(canonical(dict(spec, fixture=_bmp_path(case_id, "B05", stages), gated_input=None)))


def validate_b05_scenario_case(candidate):
    fields(candidate, "case_id scenario evidence_class tier disposition physical_status obligation_source reason blocked_by fixture gated_input")
    require(candidate["tier"] is None, "B05_TIER_UNAUTHORIZED")
    require(candidate["disposition"] == "BLOCKED" and candidate["physical_status"] == "NOT_RUN",
            "B05_CASE_NOT_AUTHORIZED")
    expected = compile_b05_scenario_case(candidate["case_id"])
    require(canonical(candidate) == canonical(expected), "B05_CASE_MISMATCH")
    return {k: expected[k] for k in ("case_id", "scenario", "evidence_class", "tier", "disposition", "physical_status", "reason")}


def validate_b05_scenario_cases(candidates):
    require(type(candidates) is list, "B05_CASE_INVENTORY")
    mandatory = [s["case_id"] for s in b05_mandatory_case_specification()]
    seen = {}
    for candidate in candidates:
        require(type(candidate) is dict and type(candidate.get("case_id")) is str, "B05_CASE_INVENTORY")
        key = candidate["case_id"]
        require(key in mandatory and key not in seen, "B05_CASE_INVENTORY")
        seen[key] = candidate
    require(set(seen) == set(mandatory), "B05_CASE_INVENTORY")
    return [validate_b05_scenario_case(seen[key]) for key in mandatory]


# C1b.2a-V2b.2b.1-R2: approved raw-address-only behavioral disposition.
# Keep the accepted compiler as an exact trusted replay prefix.
_v2b2b1_b05_specification = b05_mandatory_case_specification
_v2b2b1_b05_compile = compile_b05_scenario_case


def b05_mandatory_case_specification():
    records = _v2b2b1_b05_specification()
    for record in records:
        if record["evidence_class"] == "PROFILE_GATED":
            record["evidence_class"] = "NON_MANAGED_BEHAVIORAL"
            record["blocked_by"].remove("EVIDENCE_DISPOSITION_REVIEW_REQUIRED")
    return records


def compile_b05_scenario_case(case_id):
    record = _v2b2b1_b05_compile(case_id)
    if record["evidence_class"] == "NON_MANAGED_BEHAVIORAL":
        # Only the exact raw-address resolver assertion was executed. No
        # population, membership, composition, provenance or physical proof.
        record["gated_input"]["evidence_reference"]["historical_execution"] = dict(
            source_head="e277507915c37a1c15578c6a844dbfe36989d1f4",
            workflow_number=3298, run_id=46484605639, job_id=142080806850,
            attempt=1, outcome="PASS", environment="PURE_PYTHON_RESOLVER")
    return record


# C1b.2a-V2b.2b.2a: bounded positive B02 standalone specifications.
# The entire originating relationship is profile-gated even when a separately
# owned source-row slice is representable. No evidence disposition is approved.
_B02_POSITIVE = (
    ("B02-DIRECT-SOURCE-AUTHORITY", 54),
    ("B02-NULL-REQUESTER-ADDRESS", 55),
    ("B02-NULL-ASSIGNED-ADDRESS", 56),
    ("B02-RAW-PRESENTATION-DISTINCTION", 57),
    ("B02-ACTUAL-SHIFT-RESOURCE", 58),
    ("B02-MULTI-PROJECT", 59),
    ("B02-REQUESTER-FALLBACK-DUPLICATE", 60),
)
_B02_RELATIONSHIP_BLOCKERS = (
    "WORKFORCE_REQUEST_PROFILE_GATED", "RESOURCE_REQUIREMENT_PROFILE_GATED",
    "SHIFT_PROFILE_GATED", "COMPLETE_ORIGINATING_PROJECTION_PROFILE_GATED",
)
_B02_BASE_BLOCKERS = (
    "CASE_TO_TIER_AUTHORITY", "ALLOCATION_AUTHORITY_UNVERIFIED",
    "PHYSICAL_EXECUTION", "INDEPENDENT_OUTCOME", "DEPLOYMENT_BINDING_UNVERIFIED",
    "GLOBAL_POPULATION_BACKGROUND_UNVERIFIED", "EVIDENCE_DISPOSITION_REVIEW_REQUIRED",
)


def b02_positive_case_specification():
    """The seven authorized cases only; not the complete B02 inventory."""
    records = []
    for key, ns in _B02_POSITIVE:
        extra = {
            57: ["APP_USER_EMAIL_SHAPE_PROFILE_GATED", "RESOURCE_EMAIL_SHAPE_PROFILE_GATED"],
            60: ["APP_USER_DISPLAY_NAME_PROFILE_GATED"],
        }.get(ns, [])
        records.append(dict(case_id=key, scenario="B02", namespace=ns, sequence=["S", "R"],
            obligation_source="RUNBOOK_B02", evidence_class="PROFILE_GATED",
            tier=None, disposition="BLOCKED", physical_status="NOT_RUN",
            reason="B02_CASE_TO_TIER_AUTHORITY_UNSPECIFIED",
            blocked_by=list(_B02_BASE_BLOCKERS + _B02_RELATIONSHIP_BLOCKERS) + extra))
    return records


def _b02_positive_evidence(ns):
    # Historical execution binds only the named assertions, not these synthetic
    # inputs or the complete relationship oracle. The null cases are source-
    # derived obligations; this regression does not assert null email behavior.
    method = ("test_requester_duplicate_role_retains_originating_fallback_label" if ns == 60
              else "test_complete_multi_project_raw_authority_and_frozen_round_trip")
    scope = {
        54: "DIRECT_ROOT_RAW_ADDRESS_AND_SOURCE",
        55: "ANALOGOUS_REQUESTER_ROOT_ONLY_NULL_NOT_ASSERTED",
        56: "ANALOGOUS_ASSIGNED_ROOT_ONLY_NULL_NOT_ASSERTED",
        57: "PADDED_RAW_BOTH_AND_NORMALIZED_REQUESTER_PRESENTATION",
        58: "ASSIGNED_ROOT_ONLY_DISTINCT_REQUIREMENT_PROPOSAL_NOT_ASSERTED",
        59: "MULTI_PROJECT_SCOPE_AND_SHIFT_SET_NOT_DISTINCT_ROOTS_PER_PROJECT",
        60: "ONE_REQUESTER_ORIGINATING_PROJECTION_LABEL_AND_RAW_EMAIL",
    }[ns]
    return dict(file="tests/test_sql_communication_canonical_acquisition.py",
        source_blob="0d70a00979a0dae720bbf4af97b845a07f8538cf",
        test_class="SqlCanonicalCommunicationAcquisitionTests", test_method=method,
        scope=scope, correspondence="ANALOGOUS_BEHAVIOR_ONLY",
        historical_execution=dict(source_head="0d5e86c512ec49882ee3241511048dc67cc6ae2c",
            tested_commit="89cc7cccf38f8579dabd5575940dd871b431f489",
            tested_tree="f210de1735b58ebd62b25023554a0f54d621f0b0",
            workflow_number=3299, run_id=46490818079, job_id=142102677455,
            attempt=1, outcome="PASS", environment="SQLITE_ACQUISITION"))


def compile_b02_positive_case(case_id):
    """Concrete positive source observations and independently specified obligations."""
    require(type(case_id) is str, "B02_CASE_IDENTITY")
    spec = next((row for row in b02_positive_case_specification()
                 if row["case_id"] == case_id), None)
    require(spec is not None, "B02_CASE_IDENTITY")
    ns = spec["namespace"]
    prefix = f"Q869-B{ns:02d}"
    uid = lambda slot: _b_identity_uuid(ns, slot)
    def label(slot):
        return f"{prefix}-label-{slot:02d}"
    def address(slot):
        return f"{prefix}-mail-{slot:02d}" + chr(64) + "example.invalid"

    # Fixed source images are scalar observations, NOT full managed rows for
    # the gated models. No relationship is inferred from name/address equality.
    project_slots = [5, 15] if ns == 59 else [5]
    user_slots = [4, 14] if ns in (54, 59) else [4]
    resource_slots = [1, 2, 3] if ns == 58 else [1, 11] if ns == 59 else [1, 2] if ns == 54 else [1]
    projects = [dict(id=uid(p), number=label(p), name=label(p)) for p in project_slots]
    users = [dict(id=uid(u), business_contact_id=None, employee_external_id=None,
                  display_name="" if ns == 60 else label(4 if ns == 54 else u),
                  email=(None if ns == 55 else " " + address(u) + " " if ns == 57 else address(u)),
                  active=True) for u in user_slots]
    resources = [dict(id=uid(r), external_id=None, name=label(1 if ns == 54 else r),
                      email=(None if ns == 56 else " " + address(r) + " " if ns == 57 else address(r)),
                      active=True, erp_active=True) for r in resource_slots]
    # Each tuple: project, request, requirement, Shift, requester, actual Resource,
    # requirement-level assigned Resource, proposed Resource. Different values
    # in the last three positions are legitimate distinct business meanings.
    origin = [(5, 6, 7, 8, 4, 1, 2 if ns == 58 else 1, 3 if ns == 58 else None)]
    if ns == 59:
        origin.append((15, 16, 17, 18, 14, 11, 11, None))
    if ns == 60:
        origin.append((5, 16, 17, 18, 4, 1, 1, None))
    requests = [dict(id=uid(q), project_id=uid(p), requester_user_id=uid(u),
                     requester_name=label(q), proposed_resource_id=None if proposed is None else uid(proposed))
                for p,q,req,sh,u,r,assigned,proposed in origin]
    requirements = [dict(id=uid(req), project_id=uid(p), workforce_request_id=uid(q),
                         assigned_resource_id=uid(assigned), origin="REQUEST",
                         description=label(req), start_date="2030-01-07", end_date="2030-01-07")
                    for p,q,req,sh,u,r,assigned,proposed in origin]
    shifts = [dict(id=uid(sh), resource_requirement_id=uid(req), resource_id=uid(r),
                   work_date="2030-01-07", hours="1.00", allocation_type="Flexible")
              for p,q,req,sh,u,r,assigned,proposed in origin]
    inputs = dict(scope="B02_ORIGINATING_SCALAR_OBSERVATIONS", week_start="2030-01-07",
                  projects=projects, app_users=users, resources=resources, workforce_requests=requests,
                  resource_requirements=requirements, shifts=shifts,
                  competency_memberships=[], resource_multiplicity=[])

    # Oracle specified by case, not by querying/projecting the input images.
    # Preserve all origin keys, but do not claim these keys are themselves
    # emitted in role_evidence (that payload contains project/role/root/relation).
    def relationship(p, q, req, sh, u, r):
        return dict(project_id=uid(p), workforce_request_id=uid(q),
            requirement_id=uid(req), shift_id=uid(sh), requester_user_id=uid(u),
            actual_resource_id=uid(r))
    def role(p, kind, slot, name, raw, presented):
        requester = kind == "USER"
        return dict(project_id=uid(p), identity=dict(kind=kind, id=uid(slot)),
            display_name=name, active=True, role="REQUESTER" if requester else "ASSIGNED",
            requested_channel="TO" if requester else "CC",
            address_source="APP_USER_EMAIL" if requester else "RESOURCE_EMAIL",
            relationship="PROJECT_REQUESTER" if requester else "PROJECT_ASSIGNMENT",
            source_row_present=True, raw_address=raw, presentation_address=presented)
    requester_raw = None if ns == 55 else " " + address(4) + " " if ns == 57 else address(4)
    assigned_raw = None if ns == 56 else " " + address(1) + " " if ns == 57 else address(1)
    expected_relationships = [relationship(5, 6, 7, 8, 4, 1)]
    expected_roles = [
        role(5, "USER", 4, label(6 if ns == 60 else 4), requester_raw,
             None if ns == 55 else address(4)),
        role(5, "RESOURCE", 1, label(1), assigned_raw, None if ns == 56 else address(1)),
    ]
    if ns == 59:
        expected_relationships.append(relationship(15, 16, 17, 18, 14, 11))
        expected_roles.extend((role(15, "USER", 14, label(14), address(14), address(14)),
                               role(15, "RESOURCE", 11, label(11), address(11), address(11))))
    if ns == 60:
        expected_relationships.append(relationship(5, 16, 17, 18, 4, 1))
    expectation = dict(originating_relationships=expected_relationships,
        direct_roles=expected_roles, project_ids=[uid(5), uid(15)] if ns == 59 else [uid(5)],
        absent_direct_roots=([dict(kind="USER", id=uid(14)), dict(kind="RESOURCE", id=uid(2))]
            if ns == 54 else [dict(kind="RESOURCE", id=uid(2)), dict(kind="RESOURCE", id=uid(3))]
            if ns == 58 else []),
        excluded_cross_project_roots=([
            dict(project_id=uid(5), identities=[dict(kind="USER", id=uid(14)), dict(kind="RESOURCE", id=uid(11))]),
            dict(project_id=uid(15), identities=[dict(kind="USER", id=uid(4)), dict(kind="RESOURCE", id=uid(1))])]
            if ns == 59 else []),
        source_observations_complete=True, requester_contributions_per_project=1,
        assigned_contributions_per_project=1, assignment_does_not_establish_superintendent_eligibility=True,
        full_composition_evaluated=False)

    # Only the source rows are owned here. In particular the read is a source-
    # row specification, not acquisition of a project/assignment projection.
    managed_slice = None
    if ns not in (57, 60):
        template = _b_identity_component(ns, 0, ambiguous=False)
        roots = []
        for model, rows, source in (("Project", projects, "project"),
                                     ("AppUser", users, "user"), ("Resource", resources, "a")):
            for row in rows:
                values = dict(template[source]["values"], **row)
                if model == "Project":
                    values["project_manager_external_id"] = None
                elif model == "AppUser":
                    values["issuer"] = prefix + "-issuer-" + row["id"][-2:]
                    values["subject"] = prefix + "-subject-" + row["id"][-2:]
                roots.append(_bmp_row(model, values))
        managed_slice = _bmp_path(case_id, "B02", [
            ("BASELINE", "NONE", [], None, None),
            ("SETUP", "ADD_ROOTS", roots, None, None),
            ("READ", "READ_SOURCE_ROWS_ONLY", roots, None,
             dict(inputs=dict(projects=projects, app_users=users, resources=resources),
                  expected_obligations=dict(exact_source_rows=True, originating_relationship_proven=False))),
            ("CLEANUP", "REMOVE_ROOTS", [], None, None),
        ])
    return json.loads(canonical(dict(spec, fixture=None, managed_slice=managed_slice,
        gated_input=dict(inputs=inputs, input_digest=digest(inputs),
            expectation=expectation, expectation_digest=digest(expectation),
            unsupported_models=["WorkforceRequest", "ResourceRequirement", "Shift"],
            unsupported_fields=({"AppUser.email": "UNSAFE_EMAIL", "Resource.email": "UNSAFE_EMAIL"}
                if ns == 57 else {"AppUser.display_name": "INVALID_TOKEN"} if ns == 60 else {}),
            evidence_reference=_b02_positive_evidence(ns),
            acquisition_source=dict(file="app/infrastructure/sql/communication_canonical_acquisition.py",
                source_blob="69a24bfaeeb7aa4ab8090f6d95e61fe243ecc3a1", method="_capture_assignment_inputs"),
            presentation_source=dict(file="app/infrastructure/sql/project_communication_repository.py",
                source_blob="0f948d4612647eccc8722efbe52c1aa292507b94",
                methods=["list_assignments", "_requester", "_resource_contact"]),
            fallback_source=dict(file="app/domain/project_communication.py",
                source_blob="40199308e9996ea12149717266c04224039939fe",
                method="build_project_communication_projection")))))


def validate_b02_positive_case(candidate):
    require(type(candidate) is dict and type(candidate.get("case_id")) is str, "B02_CASE_IDENTITY")
    expected = compile_b02_positive_case(candidate["case_id"])
    require(canonical(candidate) == canonical(expected), "B02_CASE_MISMATCH")
    return {k: expected[k] for k in ("case_id", "scenario", "evidence_class", "tier", "disposition", "physical_status")}


def validate_b02_positive_cases(candidates):
    require(type(candidates) is list, "B02_CASE_INVENTORY")
    keys = [key for key, _ in _B02_POSITIVE]
    seen = {}
    for candidate in candidates:
        require(type(candidate) is dict and type(candidate.get("case_id")) is str, "B02_CASE_INVENTORY")
        key = candidate["case_id"]
        require(key in keys and key not in seen, "B02_CASE_INVENTORY")
        seen[key] = candidate
    require(set(seen) == set(keys), "B02_CASE_INVENTORY")
    return [validate_b02_positive_case(seen[key]) for key in keys]


# C1b.2a-V2b.2b.2b: bounded B02 independent scalar-observation faults.
_B02_FAULTS = (
    ("B02-MISSING-REQUESTER-ROW", 61, "AppUser", None),
    ("B02-MISSING-RESOURCE-ROW", 62, "Resource", None),
    ("B02-MISSING-SHIFT-ROW", 63, "Shift", None),
    ("B02-MISSING-REQUIREMENT-ROW", 64, "ResourceRequirement", None),
    ("B02-MISSING-REQUEST-ROW", 65, "WorkforceRequest", None),
    ("B02-INEXACT-SHIFT-RESOURCE", 66, "Shift", "resource_id"),
    ("B02-INEXACT-REQUIREMENT", 67, "ResourceRequirement", "workforce_request_id"),
    ("B02-INEXACT-REQUESTER", 68, "WorkforceRequest", "requester_user_id"),
)
_B02_FAULT_REJECTIONS = (
    ("SOURCE_ROW_KEY_COVERAGE", "Missing or inexact persisted assignment recipient authority", 5),
    ("SOURCE_ROW_KEY_COVERAGE", "Missing or inexact persisted assignment recipient authority", 5),
    ("ASSIGNMENT_RELATIONSHIP_KEY_COVERAGE", "Missing or inexact persisted assignment relationship", 2),
    ("ASSIGNMENT_RELATIONSHIP_KEY_COVERAGE", "Missing or inexact persisted assignment relationship", 2),
    ("REQUEST_RELATIONSHIP_KEY_COVERAGE", "Missing or inexact persisted requester relationship", 3),
    ("ASSIGNMENT_RELATIONSHIP_TUPLE_COMPARISON", "Contradictory or inexact persisted assignment relationship", 2),
    ("ASSIGNMENT_RELATIONSHIP_TUPLE_COMPARISON", "Contradictory or inexact persisted assignment relationship", 2),
    ("RAW_REQUESTER_CANONICAL_IDENTITY", "Invalid canonical recipient identity", 3),
)


def b02_fault_case_specification():
    return [dict(case_id=key, scenario="B02", namespace=ns, sequence=["S", "R"],
        obligation_source="RUNBOOK_B02", evidence_class="PROFILE_GATED",
        tier=None, disposition="BLOCKED", physical_status="NOT_RUN",
        reason="B02_CASE_TO_TIER_AUTHORITY_UNSPECIFIED",
        blocked_by=list(_B02_BASE_BLOCKERS + _B02_RELATIONSHIP_BLOCKERS))
        for key, ns, _, _ in _B02_FAULTS]


def _b02_fault_evidence(ns):
    # Historical test mutates a yielded Shift FK or omits one yielded AppUser
    # row, after the originating assignment is formed. It asserts a shared
    # regex and pool release, not the exact exception messages or all eight.
    if ns not in (61, 66):
        return dict(scope="SOURCE_DERIVED_OBLIGATION_ONLY", execution_references=[],
                    exact_case_executed=False)
    return dict(scope=("OMITTED_APP_USER_OBSERVATION" if ns == 61 else "PADDED_SHIFT_RESOURCE_OBSERVATION"),
        correspondence="ANALOGOUS_FAULT_MECHANISM_ONLY", exact_case_executed=False,
        file="tests/test_sql_communication_canonical_acquisition.py",
        source_blob="0d70a00979a0dae720bbf4af97b845a07f8538cf",
        test_class="SqlCanonicalCommunicationAcquisitionTests",
        test_method="test_inexact_assignment_relationship_and_missing_raw_address_row_fail_closed",
        asserted_exception_type="ValueError", asserted_message_regex="persisted assignment",
        asserted_pool_checkedout=0,
        execution_references=[
            dict(source_head="0d5e86c512ec49882ee3241511048dc67cc6ae2c",
                 workflow_number=3299, run_id=46490818079, job_id=142102677455,
                 attempt=1, outcome="PASS", environment="SQLITE_ACQUISITION"),
            dict(source_head="42b18e6fabffd339f0b04994ead1110c19786bae",
                 workflow_number=3302, run_id=46520768359, job_id=142208697694,
                 attempt=1, outcome="PASS", environment="SQLITE_ACQUISITION")])


def compile_b02_fault_case(case_id):
    """Specify a complete scalar baseline and one post-origin read fault, not a DB fixture."""
    require(type(case_id) is str, "B02_FAULT_CASE_IDENTITY")
    spec = next((row for row in b02_fault_case_specification() if row["case_id"] == case_id), None)
    require(spec is not None, "B02_FAULT_CASE_IDENTITY")
    ns = spec["namespace"]
    _, _, target, field = _B02_FAULTS[ns - 61]
    uid = lambda slot: _b_identity_uuid(ns, slot)
    label = lambda slot: f"Q869-B{ns:02d}-label-{slot:02d}"
    address = lambda slot: f"Q869-B{ns:02d}-mail-{slot:02d}" + chr(64) + "example.invalid"
    # The first two cases start with a present NULL email. The injected
    # omission removes the entire scalar row, never just its email.
    user_email = None if ns == 61 else address(4)
    resource_email = None if ns == 62 else address(1)
    origin = dict(project=dict(id=uid(5), number=label(5), name=label(5)),
        workforce_request=dict(id=uid(6), project_id=uid(5), requester_user_id=uid(4),
            requester_name=label(6), proposed_resource_id=uid(3)),
        requirement=dict(id=uid(7), project_id=uid(5), workforce_request_id=uid(6),
            assigned_resource_id=uid(2), origin="REQUEST", description=label(7),
            start_date="2030-01-07", end_date="2030-01-07"),
        shift=dict(id=uid(8), resource_requirement_id=uid(7), resource_id=uid(1),
            work_date="2030-01-07", hours="1.00", allocation_type="Flexible"),
        app_user=dict(id=uid(4), employee_external_id=None, business_contact_id=None,
            email=user_email, active=True, display_name=label(4)),
        resources=[dict(id=uid(slot), external_id=None, name=label(slot),
            email=resource_email if slot == 1 else address(slot), active=True, erp_active=True)
            for slot in (1, 2, 3)])
    assignment = dict(shift_id=uid(8), requirement_id=uid(7), project_id=uid(5),
        workforce_request_id=uid(6), resource_id=uid(1), resource_name=label(1),
        requester=dict(user_id=uid(4), contact_id=None, display_name=label(4),
            active=True, email=user_email),
        resource_contact=dict(user_id=None, contact_id=None, display_name=label(1),
            active=True, email=resource_email))
    def read(model, columns, row):
        return dict(model=model, match_column="id", columns=columns.split(),
                    requested_ids=[row[0]], rows=[row])
    # Exact column order from _capture_assignment_inputs, with one exact key
    # per read. These are hypothetical complete observations, not SQL results.
    complete = [
        read("Shift", "id resource_requirement_id resource_id", [uid(8), uid(7), uid(1)]),
        read("ResourceRequirement", "id project_id workforce_request_id", [uid(7), uid(5), uid(6)]),
        read("WorkforceRequest", "id requester_user_id requester_name", [uid(6), uid(4), label(6)]),
        read("AppUser", "id employee_external_id business_contact_id email active display_name",
             [uid(4), None, None, user_email, True, label(4)]),
        read("Resource", "id external_id name email active erp_active",
             [uid(1), None, label(1), resource_email, True, True]),
    ]
    stage, message, reached = _B02_FAULT_REJECTIONS[ns - 61]
    observed = json.loads(canonical(complete[:reached]))
    changed = next(row for row in observed if row["model"] == target)
    original_row = list(changed["rows"][0])
    if field is None:
        changed["rows"] = []
        replacement = None
    else:
        idx = changed["columns"].index(field)
        # Preserve the exact lookup key; only the returned relationship
        # scalar is inexact. No invalid FK is installed in a physical image.
        changed["rows"][0][idx] += " "
        replacement = changed["rows"][0]
    inputs = dict(scope="B02_POST_ORIGIN_SCALAR_READ_FAULT", week_start="2030-01-07",
        project_ids=[uid(5)], originating_scalar_rows=origin, originating_assignment=assignment,
        complete_read_plan=complete, injected_read_prefix=observed,
        fault=dict(model=target, match_column="id", requested_id=original_row[0],
            kind="OMIT_ROW" if field is None else "PAD_RELATIONSHIP_VALUE",
            field=field, before_row=original_row, after_row=replacement),
        persisted_rows_mutated=False)
    # Independent starting obligations are fixed from the source contract,
    # not obtained by replaying the injected observations or production code.
    expectation = dict(complete_starting_authority=dict(
        relationship=dict(project_id=uid(5), workforce_request_id=uid(6), requirement_id=uid(7),
            shift_id=uid(8), requester_user_id=uid(4), actual_resource_id=uid(1),
            requirement_assigned_resource_id=uid(2), proposed_resource_id=uid(3)),
        roles=[
            dict(identity=dict(kind="USER", id=uid(4)), role="REQUESTER", channel="TO",
                relationship="PROJECT_REQUESTER", address_source="APP_USER_EMAIL",
                raw_address=user_email, presentation_address=user_email, source_row_present=True,
                display_name=label(4), active=True),
            dict(identity=dict(kind="RESOURCE", id=uid(1)), role="ASSIGNED", channel="CC",
                relationship="PROJECT_ASSIGNMENT", address_source="RESOURCE_EMAIL",
                raw_address=resource_email, presentation_address=resource_email, source_row_present=True,
                display_name=label(1), active=True)],
        excluded_direct_resource_ids=[uid(2), uid(3)]),
        rejection=dict(boundary="_capture_assignment_inputs", stage=stage,
            exception_type="ValueError", message=message,
            read_models_reached=["Shift", "ResourceRequirement", "WorkforceRequest", "AppUser", "Resource"][:reached],
            recipient_authority_result=None, partial_result_accepted=False,
            raw_requester_matches_after_trim=(True if ns == 68 else None),
            repair_or_retry_authorized=False),
        physical_execution_claimed=False, full_composition_evaluated=False)
    return json.loads(canonical(dict(spec, fixture=None, managed_slice=None,
        gated_input=dict(inputs=inputs, input_digest=digest(inputs),
            expectation=expectation, expectation_digest=digest(expectation),
            unsupported_models=["WorkforceRequest", "ResourceRequirement", "Shift"],
            observation_representation="SYNTHETIC_READ_FAULT_ONLY",
            evidence_reference=_b02_fault_evidence(ns),
            acquisition_source=dict(file="app/infrastructure/sql/communication_canonical_acquisition.py",
                source_blob="69a24bfaeeb7aa4ab8090f6d95e61fe243ecc3a1", method="_capture_assignment_inputs"),
            read_source=dict(file="app/infrastructure/sql/communication_recipient_identity.py",
                source_blob="96137af0cd0995976525cd80fe5f58f3bebf1771", method="_read_matches"),
            presentation_source=dict(file="app/infrastructure/sql/project_communication_repository.py",
                source_blob="0f948d4612647eccc8722efbe52c1aa292507b94",
                methods=["list_assignments", "_requester", "_resource_contact"]),
            identity_source=dict(file="app/domain/communication_recipient_identity.py",
                source_blob="9c03de71053257cba9bb1d8f8b7c9398edfcdf39", method="RecipientIdentity.__post_init__")))))


def validate_b02_fault_case(candidate):
    require(type(candidate) is dict and type(candidate.get("case_id")) is str, "B02_FAULT_CASE_IDENTITY")
    expected = compile_b02_fault_case(candidate["case_id"])
    require(canonical(candidate) == canonical(expected), "B02_FAULT_CASE_MISMATCH")
    return {k: expected[k] for k in ("case_id", "scenario", "evidence_class", "tier", "disposition", "physical_status")}


def validate_b02_fault_cases(candidates):
    require(type(candidates) is list, "B02_FAULT_CASE_INVENTORY")
    keys = [key for key, _, _, _ in _B02_FAULTS]
    seen = {}
    for candidate in candidates:
        require(type(candidate) is dict and type(candidate.get("case_id")) is str, "B02_FAULT_CASE_INVENTORY")
        key = candidate["case_id"]
        require(key in keys and key not in seen, "B02_FAULT_CASE_INVENTORY")
        seen[key] = candidate
    require(set(seen) == set(keys), "B02_FAULT_CASE_INVENTORY")
    return [validate_b02_fault_case(seen[key]) for key in keys]


# C1b.2a-V2b.2b.2c: final bounded B02 specification controls.
_B02_FINAL = (("B02-EXACT-RESOURCE-COLLATION", 69),
              ("B02-CONTRIBUTION-PRESERVATION", 70))


def b02_final_case_specification():
    return [dict(case_id=key, scenario="B02", namespace=ns, sequence=["S", "R"],
        obligation_source="RUNBOOK_B02", evidence_class="PROFILE_GATED",
        tier=None, disposition="BLOCKED", physical_status="NOT_RUN",
        reason="B02_CASE_TO_TIER_AUTHORITY_UNSPECIFIED",
        blocked_by=list(_B02_BASE_BLOCKERS + _B02_RELATIONSHIP_BLOCKERS) +
        (["RESOURCE_ID_COMPARISON_PHYSICAL_UNVERIFIED", "RESOURCE_EMAIL_SHAPE_PROFILE_GATED"]
         if ns == 69 else ["APP_USER_EMAIL_SHAPE_PROFILE_GATED", "RESOURCE_EMAIL_SHAPE_PROFILE_GATED"]))
        for key, ns in _B02_FINAL]


def _b02_final_evidence(ns):
    acquisition = ("tests/test_sql_communication_canonical_acquisition.py",
                   "0d70a00979a0dae720bbf4af97b845a07f8538cf", "SqlCanonicalCommunicationAcquisitionTests")
    authority = ("tests/test_communication_recipient_source_authority.py",
                 "5462a03a841ee33c4110234a371e7aa3579d10c9", "RecipientSourceAuthorityTests")
    provenance = ("tests/test_communication_recipient_provenance.py",
                  "629229f840946e3c64dbaaa4b7ca96bf69f6075a", "RecipientPolicyContextTests")
    def reference(source, method, scope, old_job, new_job, environment):
        return dict(file=source[0], source_blob=source[1], test_class=source[2], test_method=method,
            scope=scope, correspondence="ANALOGOUS_BEHAVIOR_ONLY", exact_case_executed=False,
            execution_references=[
                dict(source_head="0d5e86c512ec49882ee3241511048dc67cc6ae2c", workflow_number=3299,
                     run_id=46490818079, job_id=old_job, attempt=1, outcome="PASS", environment=environment),
                dict(source_head="68a1b07b5067fe534e9766a5803bd8fead130a50", workflow_number=3303,
                     run_id=46566003772, job_id=new_job, attempt=1, outcome="PASS", environment=environment)])
    if ns == 69:
        return [reference(acquisition, "test_collation_variant_resource_not_added_to_exact_assigned_authority",
            "SQLITE_NOCASE_EXACT_ASSIGNED_RAW_ADDRESS_AND_VARIANT_ABSENT_FROM_RESOURCE_FACTS",
            142102677455, 142365048236, "SQLITE_ACQUISITION")]
    return [
        reference(acquisition, "test_complete_multi_project_raw_authority_and_frozen_round_trip",
            "DIRECT_REQUESTER_ASSIGNED_RAW_ADDRESS_SOURCE_AND_PROJECTION_ROUND_TRIP_NOT_ALL_CONTRIBUTIONS",
            142102677455, 142365048236, "SQLITE_ACQUISITION"),
        reference(authority, "test_combined_valid_assignment_retains_every_role",
            "REQUESTER_AND_VALID_ASSIGNED_ROLES_RETAINED_AMONG_OTHER_LINKED_ROLES",
            142102677431, 142365048259, "PURE_PYTHON_DOMAIN"),
        reference(authority, "test_combined_roles_nomination_and_address_deduplication",
            "REQUESTER_RETAINED_NULL_ASSIGNED_UNUSABLE_ROLE_EVIDENCE_AND_CONTEXT_ROUND_TRIP",
            142102677431, 142365048259, "PURE_PYTHON_DOMAIN"),
        reference(provenance, "test_effective_authority_roles_and_distinct_shared_address",
            "SHARED_ADDRESS_DISTINCT_CANONICAL_IDENTITIES_AND_SERIALIZED_CONTRIBUTIONS_NOT_EXACT_DIRECT_PAIR",
            142102677455, 142365048236, "PURE_PYTHON_DOMAIN"),
    ]


def compile_b02_final_case(case_id):
    """Two standalone oracles, not physical fixtures or an integrated outcome evaluator."""
    require(type(case_id) is str, "B02_FINAL_CASE_IDENTITY")
    spec = next((row for row in b02_final_case_specification() if row["case_id"] == case_id), None)
    require(spec is not None, "B02_FINAL_CASE_IDENTITY")
    ns = spec["namespace"]
    uid = lambda slot: _b_identity_uuid(ns, slot)
    label = lambda slot: f"Q869-B{ns:02d}-label-{slot:02d}"
    address = lambda name: f"Q869-B{ns:02d}-{name}" + chr(64) + "example.invalid"
    # The case variant belongs only to hypothetical query rows, not persisted rows.
    exact = "86910000-0000-4000-8000-69ab00000001" if ns == 69 else uid(1)
    variant = "86910000-0000-4000-8000-69AB00000001"
    employee = None if ns == 69 else "Q869-B70-employee"
    shared = address("shared")
    user_raw = address("requester") if ns == 69 else " " + shared + " "
    resource_raw = " " + address("assigned") + " "
    user = dict(id=uid(4), employee_external_id=employee, business_contact_id=None,
                display_name=label(4), email=user_raw, active=True)
    resources = [dict(id=exact, external_id=employee, name=label(1), email=resource_raw,
                      active=True, erp_active=True)]
    if ns == 70:
        resources.extend((dict(id=uid(2), external_id=None, name=label(2), email=shared.lower(),
                               active=True, erp_active=True),
                          dict(id=uid(3), external_id=None, name=label(3), email=None,
                               active=True, erp_active=True)))
    project = dict(id=uid(5), number=label(5), name=label(5))
    request = dict(id=uid(6), project_id=uid(5), requester_user_id=uid(4),
                   requester_name=label(6), proposed_resource_id=None)
    origin = [(7, 8, exact)] if ns == 69 else [(7, 8, exact), (17, 18, uid(2)), (27, 28, uid(3))]
    requirements = [dict(id=uid(q), project_id=uid(5), workforce_request_id=uid(6),
                         assigned_resource_id=r, origin="REQUEST", description=label(q),
                         start_date="2030-01-07", end_date="2030-01-07") for q, _, r in origin]
    shifts = [dict(id=uid(sh), resource_requirement_id=uid(q), resource_id=r,
                   work_date="2030-01-07", hours="1.00", allocation_type="Flexible") for q, sh, r in origin]
    def participant(row, is_user):
        return dict(user_id=row["id"] if is_user else None, contact_id=None,
            display_name=row["display_name" if is_user else "name"], active=True,
            email=None if row["email"] is None else row["email"].strip())
    assignments = [dict(project_id=uid(5), workforce_request_id=uid(6), requirement_id=uid(q),
        shift_id=uid(sh), resource_id=r, resource_name=row["name"],
        requester=participant(user, True), resource_contact=participant(row, False))
        for (q, sh, r), row in zip(origin, resources)]
    facts = dict(users=[dict(user_id=uid(4), employee_external_id=employee, business_contact_id=None)],
        resources=[dict(resource_id=row["id"], employee_external_id=row["external_id"]) for row in resources],
        contacts=[])
    inputs = dict(scope="B02_STANDALONE_SCALAR_SPECIFICATION", week_start="2030-01-07",
        project_ids=[uid(5)], originating_scalar_rows=dict(projects=[project], workforce_requests=[request],
        resource_requirements=requirements, shifts=shifts, app_users=[user], resources=resources),
        originating_assignments=assignments, exact_identity_facts=facts,
        manager_and_nomination_candidates=[], generator=None,
        composition_scope=dict(competency_id=uid(90), population_complete=True, employees=[],
            hypothetical_only=True, actual_population_authority=False))

    # Fixed expected authority: never derive from permissive SQL results or composition.
    def root(kind, key):
        return dict(kind=kind, id=key)
    def candidate(kind, key, name_slot, role, channel, raw, source, relationship, normalized, canonical_root):
        primary = dict(identity=root(kind, key), display_name=label(name_slot), role=role,
                       channel=channel, email=raw, address_source=source, active=True)
        resolution = dict(address=normalized, failure="MISSING" if normalized is None else None)
        observation = dict(source=source, record=root(kind, key), scope="CURRENT", raw_address=raw,
                           resolution=resolution)
        authority = dict(primary=primary, resource_fallback=None, observations=[observation])
        evidence = dict(project_id=uid(5), role=role, identity=root(kind, key), relationship=relationship)
        contribution = dict(identity=root(kind, key), display_name=label(name_slot), role=role,
            requested_channel=channel, address_source=source, resolution=resolution, canonical_identity=canonical_root)
        return authority, evidence, contribution
    ur = root("USER", uid(4))
    rr = root("RESOURCE", exact)
    expected = [
        candidate("USER", uid(4), 4, "REQUESTER", "TO", user_raw, "APP_USER_EMAIL",
                  "PROJECT_REQUESTER", address("requester") if ns == 69 else shared, ur if ns == 69 else rr),
        candidate("RESOURCE", exact, 1, "ASSIGNED", "CC", resource_raw, "RESOURCE_EMAIL",
                  "PROJECT_ASSIGNMENT", address("assigned"), rr),
    ]
    expected_relationships = [dict(project_id=uid(5), workforce_request_id=uid(6),
        requirement_id=uid(7), shift_id=uid(8), requester_user_id=uid(4), actual_resource_id=exact)]
    if ns == 70:
        expected.extend((
            candidate("RESOURCE", uid(2), 2, "ASSIGNED", "CC", shared.lower(), "RESOURCE_EMAIL",
                      "PROJECT_ASSIGNMENT", shared.lower(), root("RESOURCE", uid(2))),
            candidate("RESOURCE", uid(3), 3, "ASSIGNED", "CC", None, "RESOURCE_EMAIL",
                      "PROJECT_ASSIGNMENT", None, root("RESOURCE", uid(3))),
        ))
        expected_relationships.extend((
            dict(project_id=uid(5), workforce_request_id=uid(6), requirement_id=uid(17),
                 shift_id=uid(18), requester_user_id=uid(4), actual_resource_id=uid(2)),
            dict(project_id=uid(5), workforce_request_id=uid(6), requirement_id=uid(27),
                 shift_id=uid(28), requester_user_id=uid(4), actual_resource_id=uid(3)),
        ))
    expectation = dict(originating_relationships=expected_relationships,
        message_inputs=dict(project_id=uid(5), candidates=[item[0] for item in expected],
            role_evidence=[item[1] for item in expected],
            nomination_source=dict(project_id=uid(5), source_kind="CANONICAL_PERSISTED", contact_ids=[])),
        physical_execution_claimed=False, integrated_outcome_evaluated=False)
    if ns == 69:
        # Match column is the physical id, not email/name or employee key.
        direct_exact = [exact, None, label(1), resource_raw, True, True]
        direct_variant = [variant, None, label(11), address("variant"), True, True]
        inputs["comparison_queries"] = [
            dict(boundary="DIRECT_ASSIGNED_READ", columns=["id", "external_id", "name", "email", "active", "erp_active"],
                 match_column="id", requested_ids=[exact], permissive_returned_rows=[direct_variant, direct_exact]),
            dict(boundary="IDENTITY_ROOT_READ", columns=["id", "external_id"], match_column="id",
                 requested_ids=[exact], permissive_returned_rows=[[variant, None], [exact, None]])]
        inputs["comparison_shape"] = dict(kind="HYPOTHETICAL_PERMISSIVE_QUERY_RESULTS",
            physical_coexistence_claimed=False, separate_stable_link_to_variant=False,
            actual_sqlserver_collation_verified=False)
        expectation.update(exact_filtered_rows=[
            [ [exact, None, label(1), resource_raw, True, True] ], [[exact, None]]],
            direct_assigned_ids=[exact], excluded_resource_ids=[variant],
            identity_evidence=dict(resources=[dict(resource_id=exact, employee_external_id=None)],
                contacts=[], users=[dict(user_id=uid(4), employee_external_id=None, business_contact_id=None)]),
            exclusion_limited_to_no_independent_stable_link=True,
            variant_only_cannot_supply_exact_root=True, composition_evaluated=False)
    else:
        # Identity merge keeps the requester envelope despite a different valid
        # assigned mailbox. Address merge then adds an unlinked Resource's
        # contribution; the null assigned address is retained as unusable.
        contributions = [item[2] for item in expected]
        effective = dict(channel="TO", address=shared, selected=contributions[0],
                         contributions=contributions[:3])
        message = dict(project_id=uid(5), recipients=[effective], mandatory=[],
                       unusable_existing=[contributions[3]], mandatory_complete=True)
        expectation.update(identity_equivalence=dict(
            canonical_roots=[rr, rr, root("RESOURCE", uid(2)), root("RESOURCE", uid(3))],
            requester_and_first_assigned_equivalent=True,
            requester_and_shared_address_resource_equivalent=False, ambiguous=[]),
            deduplication=dict(identity_suppressed_roots=[rr],
                address_suppressed_roots=[root("RESOURCE", uid(2))],
                unusable_roots=[root("RESOURCE", uid(3))]),
            current_resolution=[message], messages=[message],
            frozen_obligations=dict(request_provenance_version=5, request_provenance_complete=True,
                raw_observations_retained=True, exact_role_evidence_retained=True,
                canonical_contribution_identities_retained=True, unusable_evidence_retained=True,
                reconstruct_from_frozen_inputs=True, full_payload_and_fingerprint_round_trip_required=True,
                actual_full_projection_round_trip_claimed=False))
    sources = dict(
        acquisition=["app/infrastructure/sql/communication_canonical_acquisition.py", "69a24bfaeeb7aa4ab8090f6d95e61fe243ecc3a1", ["_capture_assignment_inputs", "acquire_canonical_current_projection"]],
        read=["app/infrastructure/sql/communication_recipient_identity.py", "96137af0cd0995976525cd80fe5f58f3bebf1771", ["_read_matches", "read_recipient_identity_evidence"]],
        presentation=["app/infrastructure/sql/project_communication_repository.py", "0f948d4612647eccc8722efbe52c1aa292507b94", ["list_assignments", "_requester", "_resource_contact"]],
        identity=["app/domain/communication_recipient_identity.py", "9c03de71053257cba9bb1d8f8b7c9398edfcdf39", ["build_recipient_identity_index_v1"]],
        composition=["app/domain/communication_recipient_composition.py", "6259e09c7581e393e2fa3d12cfc6f8d9d1648447", ["compose_mandatory_recipients_v1"]],
        resolution=["app/domain/superintendent_recipient_resolution.py", "89a60c5eae4d8966e29ee573222ae35fc3847942", ["resolve_address_v1"]],
        authority=["app/domain/communication_recipient_authority.py", "371d24ebb5a920eb5e141c1dccd774e372dcc878", ["RecipientAddressObservation"]],
        provenance=["app/domain/communication_recipient_provenance.py", "f5aabfef513e9f99bae85fc046d4bdce05750c06", ["RecipientAuthorityInput", "MessageRecipientInputs", "RecipientPolicyContext"]],
        serialization=["app/domain/project_communication_messages.py", "99192aaedbe2069558f99ac1d400080220b404c9", ["serialize_project_projection", "deserialize_project_projection", "project_projection_fingerprint"]],
        physical_model=["app/infrastructure/sql/models.py", "a0ec48d43d74cce84fa833df58d25e1f326d6dc3", ["Resource"]])
    return json.loads(canonical(dict(spec, fixture=None, managed_slice=None,
        gated_input=dict(inputs=inputs, input_digest=digest(inputs),
            expectation=expectation, expectation_digest=digest(expectation),
            unsupported_models=["WorkforceRequest", "ResourceRequirement", "Shift"],
            unsupported_fields={"Resource.email": "UNSAFE_EMAIL"} if ns == 69 else
                {"AppUser.email": "UNSAFE_EMAIL", "Resource.email": "UNSAFE_EMAIL"},
            evidence_references=_b02_final_evidence(ns),
            source_references={key: dict(file=value[0], source_blob=value[1], methods=value[2])
                               for key, value in sources.items()}))))


def validate_b02_final_case(candidate):
    require(type(candidate) is dict and type(candidate.get("case_id")) is str, "B02_FINAL_CASE_IDENTITY")
    expected = compile_b02_final_case(candidate["case_id"])
    require(canonical(candidate) == canonical(expected), "B02_FINAL_CASE_MISMATCH")
    return {k: expected[k] for k in ("case_id", "scenario", "evidence_class", "tier", "disposition", "physical_status")}


def validate_b02_final_cases(candidates):
    require(type(candidates) is list, "B02_FINAL_CASE_INVENTORY")
    keys = [key for key, _ in _B02_FINAL]
    seen = {}
    for candidate in candidates:
        require(type(candidate) is dict and type(candidate.get("case_id")) is str, "B02_FINAL_CASE_INVENTORY")
        key = candidate["case_id"]
        require(key in keys and key not in seen, "B02_FINAL_CASE_INVENTORY")
        seen[key] = candidate
    require(set(seen) == set(keys), "B02_FINAL_CASE_INVENTORY")
    return [validate_b02_final_case(seen[key]) for key in keys]


# C1b.2a-V2b.2b.3: independent B07 identity comparison specifications.
# These are standalone obligations, not the actual SQL predicate evaluator.
_B07_CASES = (
    ("B07-ID-CASE", 71, "ID", "CASE"),
    ("B07-ID-ACCENT", 72, "ID", "ACCENT"),
    ("B07-ID-TRAILING-SPACE", 73, "ID", "TRAILING_SPACE"),
)


def b07_case_specification():
    return [dict(case_id=key, scenario="B07", namespace=ns, sequence=["S", "R"],
        boundary=boundary, variant=variant, obligation_source="RUNBOOK_B07",
        evidence_class="PROFILE_GATED",
        tier=None, disposition="BLOCKED", physical_status="NOT_RUN",
        reason="B07_CASE_TO_TIER_AUTHORITY_UNSPECIFIED",
        blocked_by=["CASE_TO_TIER_AUTHORITY", "ALLOCATION_AUTHORITY_UNVERIFIED",
            "PHYSICAL_EXECUTION", "INDEPENDENT_OUTCOME", "DEPLOYMENT_BINDING_UNVERIFIED",
            "GLOBAL_POPULATION_BACKGROUND_UNVERIFIED", "EVIDENCE_DISPOSITION_REVIEW_REQUIRED",
            "DEPLOYED_COMPARISON_UNVERIFIED", "PHYSICAL_COLLISION_AND_FK_AUTHORITY_UNVERIFIED"] +
            ["HYPOTHETICAL_COMPARISON_ROWS_NOT_ADMITTED", "RAW_TEXTUAL_ID_PROFILE_GATED"])
        for key, ns, boundary, variant in _B07_CASES]


def _b07_evidence(ns):
    entries = (
        ("test_sql_communication_erp_manager_capture", "390a0659bc4603b95f6d0132aa784b32b79e0d61",
         "SqlERPManagerCaptureTests", "test_exact_key_filter_rejects_sqlite_collation_equivalent_match",
         142686195387, "RESOURCE_EXTERNAL_ID_SQLITE_NOCASE_EXACT_FILTER"),
        ("test_sql_communication_canonical_acquisition", "0d70a00979a0dae720bbf4af97b845a07f8538cf",
         "SqlCanonicalCommunicationAcquisitionTests", "test_collation_variant_resource_not_added_to_exact_assigned_authority",
         142686195387, "RESOURCE_ID_SQLITE_NOCASE_DIRECT_RAW_ADDRESS_AND_CLOSURE"),
        ("test_sql_communication_rp_co_manager_capture", "4ad50c5f37d6cb282d2332cded64602364c6f962",
         "SqlRPCoManagerCaptureTests", "test_exact_contact_key_filters_collation_equivalent_contact",
         142686195387, "CONTACT_ID_SQLITE_NOCASE_EXACT_NOMINATION_AND_ADDRESS"),
        ("test_sql_communication_rp_co_manager_capture", "4ad50c5f37d6cb282d2332cded64602364c6f962",
         "SqlRPCoManagerCaptureTests", "test_exact_project_and_nomination_keys_under_sqlite_nocase",
         142686195387, "PROJECT_ROOT_AND_NOMINATION_RELATIONSHIP_REJECTION_SQLITE_NOCASE"),
        ("test_sql_communication_canonical_acquisition", "0d70a00979a0dae720bbf4af97b845a07f8538cf",
         "SqlCanonicalCommunicationAcquisitionTests", "test_padded_presentation_only_resource_never_becomes_delivery_root",
         142686195387, "SQLITE_RTRIM_PRESENTATION_ONLY_PADDED_RESOURCE_NOT_CANONICAL_ROOT"),
        ("test_superintendent_recipient_sql", "3947863043798a2e5381372621419d47c73ef6e4",
         "SuperintendentRecipientSqlTests", "test_identity_read_follows_stable_links_and_includes_inactive_competitors",
         142686195398, "EXACT_LINKS_AND_INACTIVE_COMPETITOR_AMBIGUITY"),
        ("test_sql_communication_manager_presentation", "93ba32a315e4ba359667cfd28ee86c115c1c016e",
         "SqlManagerPresentationTests", "test_collation_equivalent_nonidentical_key_not_in_complete_scope",
         142686195398, "SQLITE_NOCASE_NONIDENTICAL_EMPLOYEE_NOT_IN_PRESENTATION_SCOPE"),
        ("test_sql_communication_manager_presentation", "93ba32a315e4ba359667cfd28ee86c115c1c016e",
         "SqlManagerPresentationTests", "test_padded_raw_resource_identifier_retained",
         142686195398, "SQLITE_RTRIM_RAW_PADDED_EMPLOYEE_RETAINED_BY_PRESENTATION"),
        ("test_869_sqlserver_qualification_safety", "5e3a176b9b11a52857b34a5002ff7b7f659faea2",
         "QualificationSafetyTests", "test_r1a_12_employee_roots_and_inexact_keys",
         142686195387, "OFFLINE_B07_ONLY_PROJECT_EMPLOYEE_SCOPE_RAW_PRESERVATION_NOT_SQL"),
    )
    selected = {71: (0, 1, 2, 3, 5, 6, 8), 72: (5, 8), 73: (4, 5, 7, 8)}[ns]
    return [dict(file="tests/" + entries[i][0] + ".py", source_blob=entries[i][1],
        test_class=entries[i][2], test_method=entries[i][3], scope=entries[i][5],
        correspondence="ANALOGOUS_BEHAVIOR_ONLY", exact_case_executed=False,
        execution=dict(source_head="1b1803fa90a9d2c0603cb7335bb77c289207994c",
            workflow_number=3304, run_id=46659839070, job_id=entries[i][4],
            attempt=1, outcome="PASS", environment="OFFLINE_PROFILE" if i == 8 else "SQLITE"))
        for i in selected]


def compile_b07_case(case_id):
    require(type(case_id) is str, "B07_CASE_IDENTITY")
    spec = next((r for r in b07_case_specification() if r["case_id"] == case_id), None)
    require(spec is not None, "B07_CASE_IDENTITY")
    ns = spec["namespace"]
    uid = lambda slot: _b_identity_uuid(ns, slot)
    prefix = f"Q869-B{ns:02d}"
    component = _b_identity_component(ns, 0, ambiguous=False, eligible=False)
    def modify(row, **values):
        return _bmp_modified(row, **values)
    def root(kind, key):
        return dict(kind=kind, id=key)
    def query(model, cols, match, key, exact, variant):
        return dict(model=model, columns=cols.split(), match_column=match,
                    requested_keys=[key], hypothetical_returned_rows=[variant, exact])

    roots, dependents = [], []
    fixture = None
    employee = prefix + "-employee"
    variant = {71: prefix + "-EMPLOYEE", 72: prefix + "-employ\u00e9e",
               73: prefix + "-employee "}[ns]
    # Across different tables only. No comparison-equivalent duplicate
    # non-null Resource external_id, PK, or contact alternate key installed.
    a = modify(component["a"], external_id=employee)
    c = modify(component["contact"], external_id=variant)
    # Existing helper's user has an explicit contact reference. It remains
    # a legitimate separately rooted component, not a link to Resource A.
    u = modify(component["user"], employee_external_id=variant)
    roots = [a, c]
    dependents = [u]
    rr, cr, ur = root("RESOURCE", uid(1)), root("CONTACT", uid(3)), root("USER", uid(4))
    inputs = dict(scope="INDEPENDENT_ID_COMPARISON", employee_exact=employee,
        employee_variant=variant, roots=[rr, cr, ur],
        identity_facts=dict(resources=[dict(resource_id=uid(1), employee_external_id=employee)],
            contacts=[dict(contact_id=uid(3), external_system="RESOURCEPLANNER",
                           external_entity="EMPLOYEE", external_id=variant)],
            users=[dict(user_id=uid(4), employee_external_id=variant, business_contact_id=uid(3))]),
        hypothetical_comparison=True, physical_coexistence_of_candidate_rows_claimed=False)
    # Actual selected columns and match positions of the three employee
    # searches. Returned row pairs are separate hypothetical query results;
    # a variant returned by a predicate is not a second admitted row.
    queries = [
        query("Resource", "id external_id", "external_id", employee,
              [uid(1), employee], [uid(11), variant]),
        query("BusinessContact", "id external_system external_entity external_id", "external_id", employee,
              [uid(3), "RESOURCEPLANNER", "EMPLOYEE", employee],
              [uid(13), "RESOURCEPLANNER", "EMPLOYEE", variant]),
        query("AppUser", "id employee_external_id business_contact_id", "employee_external_id", employee,
              [uid(4), employee, None], [uid(14), variant, None]),
    ]
    # Raw textual ID comparison is not a managed UUID admission. The case
    # pair is UUID-shaped; accent/space pairs are short hypothetical textual
    # keys. No comparison-equivalent physical PK/FK pair is admitted.
    exact_id = "86910000-0000-4000-8000-71ab00000001" if ns == 71 else prefix + "-id-e"
    variant_id = ("86910000-0000-4000-8000-71AB00000001" if ns == 71 else
                  prefix + "-id-\u00e9" if ns == 72 else exact_id + " ")
    queries.extend((
        query("Resource", "id external_id", "id", exact_id,
              [exact_id, None], [variant_id, None]),
        query("BusinessContact", "id external_system external_entity external_id", "id", exact_id,
              [exact_id, None, None, None], [variant_id, None, None, None]),
        query("AppUser", "id employee_external_id business_contact_id", "id", exact_id,
              [exact_id, None, None], [variant_id, None, None]),
        query("AppUser", "id employee_external_id business_contact_id", "business_contact_id", exact_id,
              [uid(4), None, exact_id], [uid(14), None, variant_id]),
    ))
    inputs.update(comparison_queries=queries, raw_textual_id_control=dict(
        exact=exact_id, variant=variant_id, managed_admission_claimed=False),
        # Separate hypothetical stable-link control: explicit contact FK
        # reaches the contact even if its employee key is different.
        independently_linked_facts=dict(resources=[dict(resource_id=uid(1), employee_external_id=employee)],
            contacts=[dict(contact_id=uid(3), external_system="RESOURCEPLANNER",
                           external_entity="EMPLOYEE", external_id=variant)],
            users=[dict(user_id=uid(4), employee_external_id=employee, business_contact_id=uid(3))]),
        # Exact namespace, not a normalized namespace or shared address.
        noncanonical_namespace=dict(contact_id=uid(13), external_system="resourceplanner",
                                     external_entity="EMPLOYEE", external_id=employee))
    expectation = dict(exact_filtered_rows=[
        [[uid(1), employee]],
        [[uid(3), "RESOURCEPLANNER", "EMPLOYEE", employee]],
        [[uid(4), employee, None]], [[exact_id, None]],
        [[exact_id, None, None, None]], [[exact_id, None, None]],
        [[uid(4), None, exact_id]]],
        independently_requested_identity_roots=[rr, cr, ur],
        resource_only_closure=dict(roots=[rr], canonical_roots=[rr], excluded_unlinked_roots=[cr, ur]),
        canonical_roots=[rr, cr, cr], ambiguous=[],
        resource_equivalent_to_variant_contact=False,
        resource_equivalent_to_variant_user=False,
        explicit_contact_user_equivalent=True,
        variant_employee_key_usable=ns != 73,
        independently_linked=dict(closure_roots=[rr, cr, ur],
            ambiguous=[rr, cr, ur] if ns != 73 else [],
            canonical_roots=[rr, cr, ur] if ns != 73 else [rr, rr, rr]),
        noncanonical_namespace_employee_key=None,
        no_name_or_address_inferred_equivalence=True,
        resource_multiplicity=[], physical_comparison_claimed=False)

    # Independently linked active/inactive competitors use distinct employee
    # keys. Activity flags are scenario facts, not identity-reader columns.
    # This hypothetical result set does not claim physical execution.
    competitor = prefix + "-competitor"
    ir = root("RESOURCE", uid(2))
    inputs["competitor_control"] = dict(
        resource_activity=[dict(resource_id=uid(1), active=True, erp_active=True),
                           dict(resource_id=uid(2), active=False, erp_active=True)],
        facts=dict(resources=[dict(resource_id=uid(1), employee_external_id=employee),
                              dict(resource_id=uid(2), employee_external_id=competitor)],
                   contacts=[dict(contact_id=uid(3), external_system="RESOURCEPLANNER",
                                  external_entity="EMPLOYEE", external_id=competitor)],
                   users=[dict(user_id=uid(4), employee_external_id=employee,
                               business_contact_id=uid(3))]),
        requested_roots=[rr], hypothetical_comparison=True)
    expectation["competitor_control"] = dict(closure_roots=[rr, ir, cr, ur],
        canonical_roots=[rr, ir, cr, ur], ambiguous=[rr, ir, cr, ur],
        active_and_inactive_retained=True, fallback_authority_inferred=False)

    # Source-specific subsidiary observations are independent of the seven
    # identity-reader queries. In particular a raw relationship mismatch
    # cannot be silently filtered, and legacy presentation is not delivery.
    raw_address = " " + prefix + "-assigned" + chr(64) + "example.invalid "
    other_address = prefix + "-other" + chr(64) + "example.invalid"
    label = prefix + "-assigned"
    good = [exact_id, employee, label, raw_address, True, True]
    bad = [variant_id, variant, prefix + "-other", other_address, False, True]
    presentation_row = [uid(11), variant, other_address, True, True]
    inputs["adapter_controls"] = dict(
        erp_principal=dict(project_id=uid(5), selected_columns=["id", "project_manager_external_id"],
            raw_project_row=[uid(5), employee], resolved_employee=variant),
        rp_nomination=dict(project_id=exact_id, selected_columns=["id"], raw_project_row=[exact_id],
            returned_nomination=dict(project_id=variant_id, business_contact_id=uid(3))),
        direct_assignment=dict(project_id=uid(5), shift_id=uid(6), requirement_id=uid(7),
            resource_id=exact_id, raw_shift_row=[uid(6), uid(7), exact_id],
            inexact_shift_row=[uid(6), uid(7), variant_id],
            raw_requirement_row=[uid(7), uid(5), None],
            resource_columns=["id", "external_id", "name", "email", "active", "erp_active"],
            hypothetical_returned_rows=[bad, good], displayed_email=raw_address.strip()),
        manager_presentation=dict(project_id=uid(5), employee_key=employee,
            selected_columns=["id", "external_id", "email", "active", "erp_active"],
            hypothetical_returned_rows=[presentation_row], contact_status="ABSENT",
            resolution_status="UNRESOLVED_USER"),
        physical_sql_executed=False)
    expectation["adapter_controls"] = dict(
        erp_principal=dict(error="Contradictory or inexact ERP principal resolution"),
        rp_nomination=dict(error="Inexact persisted RP nomination project key"),
        direct_assignment=dict(exact_rows=[good], resource_root=root("RESOURCE", exact_id),
            raw_address=raw_address, role="ASSIGNED", channel="CC", address_source="RESOURCE_EMAIL",
            active=True, inexact_only_error="Missing or inexact persisted assignment recipient authority",
            relationship_error="Contradictory or inexact persisted assignment relationship"),
        manager_presentation=dict(employee_keys=[employee],
            raw_retained_rows=[presentation_row] if ns == 73 else [],
            partition_results=[[uid(11)]] if ns == 73 else [[]],
            derived_email=other_address if ns == 73 else None, derived_active=ns == 73,
            canonical_resource_rows=[], effective_delivery_authority_inferred=False),
        physical_comparison_claimed=False)
    if roots:
        # B07 scenario context is used only for the existing private profile
        # validation. This path is neutral, has no tier, no writer or grant.
        stages = [("BASELINE", "NONE", [], None, None), ("SETUP", "ADD_ROOTS", roots, None, None)]
        if dependents:
            stages.append(("SETUP", "ADD_DEPENDENTS", roots+dependents, None, None))
        stages.append(("READ", "READ_CONTROLLED_SLICE", roots+dependents, None,
                       dict(inputs=dict(scope="CONTROLLED_SCHEMA_SLICE", scenario="B07"),
                            expected_obligations=dict(physical_execution=False, actual_comparison=False))))
        if dependents:
            stages.append(("CLEANUP", "REMOVE_DEPENDENTS", roots, None, None))
        stages.append(("CLEANUP", "REMOVE_ROOTS", [], None, None))
        fixture = _bmp_path(case_id, "B07", stages)
    source = dict(identity_reader=["app/infrastructure/sql/communication_recipient_identity.py",
            "96137af0cd0995976525cd80fe5f58f3bebf1771"],
        domain_identity=["app/domain/communication_recipient_identity.py", "9c03de71053257cba9bb1d8f8b7c9398edfcdf39"],
        identity_evidence=["app/domain/communication_recipient_provenance.py", "f5aabfef513e9f99bae85fc046d4bdce05750c06"],
        manager_presentation_domain=["app/domain/communication_recipient_authority.py", "371d24ebb5a920eb5e141c1dccd774e372dcc878"],
        canonical_acquisition=["app/infrastructure/sql/communication_canonical_acquisition.py", "69a24bfaeeb7aa4ab8090f6d95e61fe243ecc3a1"],
        erp_manager=["app/infrastructure/sql/communication_erp_manager_capture.py", "d6c1a1b32c7a81bf6d3139ff2b9279fd51f49a09"],
        rp_nomination=["app/infrastructure/sql/communication_rp_co_manager_capture.py", "6e4bd238e2fb672f0dff86bed3685bd47ee355c6"],
        manager_presentation=["app/infrastructure/sql/communication_manager_presentation_capture.py", "352cca01743b8ceeb8e939640a81e7eb6162d3ab"])
    return json.loads(canonical(dict(spec,
        fixture=None, managed_slice=fixture,
        observations=dict(inputs=inputs, input_digest=digest(inputs), expectation=expectation,
                          expectation_digest=digest(expectation), evidence_references=_b07_evidence(ns),
                          source_references=source))))


def validate_b07_case(candidate):
    require(type(candidate) is dict and type(candidate.get("case_id")) is str, "B07_CASE_IDENTITY")
    expected = compile_b07_case(candidate["case_id"])
    require(canonical(candidate) == canonical(expected), "B07_CASE_MISMATCH")
    return {k: expected[k] for k in ("case_id", "scenario", "evidence_class", "tier", "disposition", "physical_status")}


def validate_b07_cases(candidates):
    require(type(candidates) is list, "B07_CASE_INVENTORY")
    keys = [key for key, _, _, _ in _B07_CASES]
    found = {}
    for candidate in candidates:
        require(type(candidate) is dict and type(candidate.get("case_id")) is str, "B07_CASE_INVENTORY")
        key = candidate["case_id"]
        require(key in keys and key not in found, "B07_CASE_INVENTORY")
        found[key] = candidate
    require(set(found) == set(keys), "B07_CASE_INVENTORY")
    return [validate_b07_case(found[key]) for key in keys]


# C1b.2a-V2b.2b.3: independent B07 population comparison specifications.
# These are standalone obligations, not the actual SQL predicate evaluator.
_B07_POP_CASES = (
    ("B07-POP-BINDING-CASE", 74, "POP", "CASE"),
    ("B07-POP-BINDING-ACCENT", 75, "POP", "ACCENT"),
    ("B07-POP-BINDING-TRAILING-SPACE", 76, "POP", "TRAILING_SPACE"),
    ("B07-POP-EXACT-MEMBERSHIP", 77, "POP", "EXACT"),
    ("B07-POP-JOIN-COMPARISON", 78, "POP", "JOIN"),
)


def b07_population_case_specification():
    return [dict(case_id=key, scenario="B07", namespace=ns, sequence=["S", "R"],
        boundary=boundary, variant=variant, obligation_source="RUNBOOK_B07",
        evidence_class="PROFILE_GATED",
        tier=None, disposition="BLOCKED", physical_status="NOT_RUN",
        reason="B07_CASE_TO_TIER_AUTHORITY_UNSPECIFIED",
        blocked_by=["CASE_TO_TIER_AUTHORITY", "ALLOCATION_AUTHORITY_UNVERIFIED",
            "PHYSICAL_EXECUTION", "INDEPENDENT_OUTCOME", "DEPLOYMENT_BINDING_UNVERIFIED",
            "GLOBAL_POPULATION_BACKGROUND_UNVERIFIED", "EVIDENCE_DISPOSITION_REVIEW_REQUIRED",
            "DEPLOYED_COMPARISON_UNVERIFIED", "PHYSICAL_COLLISION_AND_FK_AUTHORITY_UNVERIFIED"] +
            ["HYPOTHETICAL_COMPARISON_ROWS_NOT_ADMITTED", "RAW_MEMBERSHIP_KEYS_NOT_PROJECTED", "PHYSICAL_JOIN_OBLIGATION_UNRESOLVED"] +
            (["HYPOTHETICAL_NON_UUID_BINDING_PROFILE_GATED"] if ns == 75 else []))
        for key, ns, boundary, variant in _B07_POP_CASES]


def _b07_population_evidence(ns):
    methods = (("test_binding_diagnostics_and_valid_empty", "SQLITE_BINDING_DIAGNOSTICS_AND_VALID_EMPTY"),
               ("test_canonical_membership_and_independent_active_flags", "SQLITE_EXACT_MEMBERSHIP_AND_INDEPENDENT_ACTIVITY"))
    selected = (0, 1) if ns == 77 else (1,) if ns == 78 else (0,)
    runs = (("1b1803fa90a9d2c0603cb7335bb77c289207994c", 3304, 46659839070, 142686195387),
            ("1f1d64c4e0a30e89da50559cbbc3604bd5f42705", 3305, 46698514802, 142825262937))
    return [dict(file="tests/test_superintendent_population.py",
        source_blob="0656c249c4308c98bf90222d2debabc347518263",
        test_class="SuperintendentPopulationTests", test_method=methods[i][0],
        scope=methods[i][1], correspondence="ANALOGOUS_BEHAVIOR_ONLY", exact_case_executed=False,
        execution=dict(source_head=head, workflow_number=number, run_id=run, job_id=job,
            attempt=1, outcome="PASS", environment="SQLITE"))
        for i in selected for head, number, run, job in runs]


def compile_b07_population_case(case_id):
    require(type(case_id) is str, "B07_POP_CASE_IDENTITY")
    spec = next((r for r in b07_population_case_specification() if r["case_id"] == case_id), None)
    require(spec is not None, "B07_POP_CASE_IDENTITY")
    ns = spec["namespace"]
    uid = lambda slot: _b_identity_uuid(ns, slot)
    prefix = f"Q869-B{ns:02d}"
    def modify(row, **values):
        return _bmp_modified(row, **values)
    def root(kind, key):
        return dict(kind=kind, id=key)
    roots, dependents = [], []
    fixture = None
    bound_id = "8692a000-0000-4000-8000-" + f"{ns:02d}" + "0000000090"
    if ns == 75:
        bound_id = prefix + "-comp-e"
    variant = {74: bound_id.upper(), 75: prefix + "-comp-\u00e9",
               76: bound_id + " "}.get(ns, bound_id)
    bound = None if ns in (75, 78) else _bmp_row("Competency", dict(id=bound_id,
        name=prefix + "-bound", description=None, active=True, sort_order=0,
        resource_class_code=None, resource_class_version=1,
        created_at=_B_MPB_STAMP, updated_at=_B_MPB_STAMP))
    # Exact member, local inactive, ERP inactive, unrelated active root.
    offsets = (0, 10, 20, 30, 40, 50) if ns == 77 else (0, 10, 20, 30)
    resources = [modify(_b_identity_component(ns, off, ambiguous=False)["a"],
                 active=off != 10, erp_active=off != 20,
                 email=None if off == 40 else prefix + f"-{off:02d}-A" + chr(64) + "example.invalid")
                 for off in offsets]
    scalar_resources = [dict(id=uid(off+1), active=off != 10, erp_active=off != 20,
                             name=prefix + f"-{off:02d}-A",
                             email=None if off == 40 else prefix + f"-{off:02d}-A" + chr(64) + "example.invalid")
                        for off in offsets]
    member_slots = (1, 11, 21, 41) if ns == 77 else (1, 11, 21)
    other_id = "8692a000-0000-4000-8000-770000000091"
    memberships = [dict(competency_id=bound_id, resource_id=uid(i)) for i in member_slots]
    exact_row = [bound_id, True, uid(1), scalar_resources[0]["name"], scalar_resources[0]["email"]]
    empty_row = [bound_id, True, None, None, None]
    exact_rows = [exact_row, empty_row, empty_row]
    if ns == 77:
        memberships.append(dict(competency_id=other_id, resource_id=uid(31)))
        # Unsorted eligible results, with null rows from inactive members.
        exact_rows = [[bound_id, True, uid(41), scalar_resources[4]["name"], None],
                      empty_row, exact_row, empty_row]
    inputs = dict(scope="INDEPENDENT_POP_COMPARISON", bound_competency=dict(id=bound_id, active=True),
        configured_binding=variant, resources=scalar_resources,
        memberships=memberships,
        selected_columns=["Competency.id", "Competency.active", "Resource.id", "Resource.name", "Resource.email"],
        hypothetical_returned_rows=[] if ns == 76 else exact_rows,
        raw_membership_keys_projected=False, comparison_behavior_verified=False)
    if bound is not None:
        roots = [bound] + resources
        if ns == 77:
            other = _bmp_modified(bound, id=other_id, name=prefix + "-other")
            roots.append(other)
            inputs["unrelated_competency"] = dict(id=other_id, active=True)
        by_id = {r["values"]["id"]: r for r in roots if r["identity"]["model"] == "Resource"}
        competencies = {r["values"]["id"]: r for r in roots if r["identity"]["model"] == "Competency"}
        dependents = [_bmp_row("ResourceCompetency", membership,
                      [_b_identity_reference("resource_id", by_id[membership["resource_id"]]),
                       _b_identity_reference("competency_id", competencies[membership["competency_id"]])])
                      for membership in memberships]
    if ns == 78:
        # SQL performs the two joins; Python cannot inspect the unselected
        # FK spelling. The conditional outcome is not a physical grant.
        inputs["hypothetical_join_controls"] = [
            dict(column=column, comparison=mode, parent_key=key, raw_fk=raw_fk,
                 selected_row=[key if column == "competency_id" else bound_id, True,
                               key if column == "resource_id" else uid(1),
                               scalar_resources[0]["name"], scalar_resources[0]["email"]],
                 configured_binding=key if column == "competency_id" else bound_id,
                 physical_fk_acceptance_claimed=False)
            for column in ("competency_id", "resource_id")
            for mode, key, raw_fk in (
                ("CASE", prefix + "-join-e", prefix + "-join-E"),
                ("ACCENT", prefix + "-join-e", prefix + "-join-\u00e9"),
                ("TRAILING_SPACE", prefix + "-join-e", prefix + "-join-e "))]
        inputs["hypothetical_join_control_note"] = "CONDITIONAL_ON_SQL_RETURNING_EXACT_COMPETENCY_AND_ELIGIBLE_RESOURCE"
    first = dict(resource_id=uid(1), display_name=scalar_resources[0]["name"], email=scalar_resources[0]["email"])
    eligible = [first] + ([dict(resource_id=uid(41), display_name=scalar_resources[4]["name"], email=None)] if ns == 77 else [])
    expectation = dict(competency_id=variant, complete=ns in (77,78),
        diagnostic=None if ns in (77,78) else "SUPERINTENDENT_BINDING_INVALID",
        employees=eligible if ns in (77,78) else [],
        query_executed=ns != 76, actual_sql_predicate_executed=False,
        exact_binding_control=dict(configured=bound_id, complete=True, eligible_resource_ids=[row["resource_id"] for row in eligible]),
        independent_identity_roots=[root("RESOURCE", uid(off+1)) for off in offsets],
        noneligible_not_globally_excluded_from_identity=True, resource_multiplicity=[])
    if ns == 78:
        expectation["conditional_join_controls"] = [
            dict(column=column, comparison=mode, complete=True, diagnostic=None,
                 competency_id=prefix + "-join-e" if column == "competency_id" else bound_id,
                 employees=[dict(resource_id=prefix + "-join-e" if column == "resource_id" else uid(1),
                                 display_name=scalar_resources[0]["name"], email=scalar_resources[0]["email"])])
            for column in ("competency_id", "resource_id")
            for mode in ("CASE", "ACCENT", "TRAILING_SPACE")]
        expectation["conditional_join_result_only"] = True
        expectation["raw_fk_exact_recheck_available"] = False
        expectation["physical_membership_authority_established"] = False

    # Separate selected-row observations from hypothetical physical membership.
    # The configured variant is not necessarily malformed: if an exact active
    # returned row has that spelling, it is a valid binding (except padding).
    compare = variant if ns <= 76 else bound_id.upper()
    comparison_row = [compare, True, uid(1), first["display_name"], first["email"]]
    observations, outcomes = [], []
    def control(key, configured, rows, observed_id, diagnostic, employees, calls):
        observations.append(dict(control=key, configured=configured, returned_rows=rows))
        outcomes.append(dict(control=key, competency_id=observed_id, complete=diagnostic is None,
            diagnostic=None if diagnostic is None else "SUPERINTENDENT_BINDING_" + diagnostic,
            employees=employees, query_calls=calls))
    control("MISSING", None, [exact_row], None, "MISSING", [], 0)
    control("BLANK", "  ", [exact_row], None, "MISSING", [], 0)
    control("PADDED_CONFIG", bound_id+" ", [exact_row], bound_id+" ", "INVALID", [], 0)
    control("OVERLENGTH", "x"*37, [exact_row], "x"*37, "INVALID", [], 0)
    control("NO_ROWS", bound_id, [], bound_id, "INVALID", [], 1)
    control("EXACT_ACTIVE", bound_id, [exact_row], bound_id, None, [first], 1)
    control("VALID_EMPTY", bound_id, [empty_row], bound_id, None, [], 1)
    control("INACTIVE", bound_id, [[bound_id,False,None,None,None]], bound_id, "INACTIVE", [], 1)
    control("INEXACT_RETURN", bound_id, [comparison_row], bound_id, "INVALID", [], 1)
    control("MIXED_EXACT_FIRST", bound_id, [exact_row,comparison_row], bound_id, "INVALID", [], 1)
    control("MIXED_VARIANT_FIRST", bound_id, [comparison_row,exact_row], bound_id, "INVALID", [], 1)
    control("VARIANT_CONFIG", compare, [exact_row], compare, "INVALID", [], 0 if ns == 76 else 1)
    control("EXACT_VARIANT_RETURN", compare, [comparison_row], compare, "INVALID" if ns == 76 else None,
        [] if ns == 76 else [first], 0 if ns == 76 else 1)
    if ns == 77:
        control("MEMBERSHIP_ORDER", bound_id, exact_rows, bound_id, None, eligible, 1)
        raw = dict(resource_id=uid(1), display_name=" "+first["display_name"]+" ", email=" "+first["email"]+" ")
        control("RAW_SELECTED_VALUES", bound_id, [[bound_id,True,uid(1),raw["display_name"],raw["email"]]],
            bound_id, None, [raw], 1)
        expectation["membership_control"] = dict(eligible=[uid(1),uid(41)], local_inactive=[uid(11)],
            erp_inactive=[uid(21)], unrelated=[uid(31)], absent=[uid(51)],
            raw_padded_selected_values_hypothetical=True, delivery_authority_inferred=False)
    inputs["binding_controls"] = observations
    expectation["binding_controls"] = outcomes
    expectation["delivery_authority_inferred"] = False
    expectation["physical_comparison_claimed"] = False
    if roots:
        # B07 scenario context is used only for the existing private profile
        # validation. This path is neutral, has no tier, no writer or grant.
        stages = [("BASELINE", "NONE", [], None, None), ("SETUP", "ADD_ROOTS", roots, None, None)]
        if dependents:
            stages.append(("SETUP", "ADD_DEPENDENTS", roots+dependents, None, None))
        stages.append(("READ", "READ_CONTROLLED_SLICE", roots+dependents, None,
                       dict(inputs=dict(scope="CONTROLLED_SCHEMA_SLICE", scenario="B07"),
                            expected_obligations=dict(physical_execution=False, actual_comparison=False))))
        if dependents:
            stages.append(("CLEANUP", "REMOVE_DEPENDENTS", roots, None, None))
        stages.append(("CLEANUP", "REMOVE_ROOTS", [], None, None))
        fixture = _bmp_path(case_id, "B07", stages)
    source = dict(population_reader=["app/infrastructure/sql/project_communication_repository.py",
            "0f948d4612647eccc8722efbe52c1aa292507b94"],
        population_domain=["app/domain/superintendent_population.py",
            "dbc6b6972ab76cf441287eb8d878030518d6c91a"],
        population_fragment="f2febe3b9bccf4e065483942861c5a6faef059f5")
    return json.loads(canonical(dict(spec, fixture=None, managed_slice=fixture,
        observations=dict(inputs=inputs, input_digest=digest(inputs), expectation=expectation,
                          expectation_digest=digest(expectation), evidence_references=_b07_population_evidence(ns),
                          source_references=source))))


def validate_b07_population_case(candidate):
    require(type(candidate) is dict and type(candidate.get("case_id")) is str, "B07_POP_CASE_IDENTITY")
    expected = compile_b07_population_case(candidate["case_id"])
    require(canonical(candidate) == canonical(expected), "B07_POP_CASE_MISMATCH")
    return {k: expected[k] for k in ("case_id", "scenario", "evidence_class", "tier", "disposition", "physical_status")}


def validate_b07_population_cases(candidates):
    require(type(candidates) is list, "B07_POP_CASE_INVENTORY")
    keys = [key for key, _, _, _ in _B07_POP_CASES]
    found = {}
    for candidate in candidates:
        require(type(candidate) is dict and type(candidate.get("case_id")) is str, "B07_POP_CASE_INVENTORY")
        key = candidate["case_id"]
        require(key in keys and key not in found, "B07_POP_CASE_INVENTORY")
        found[key] = candidate
    require(set(found) == set(keys), "B07_POP_CASE_INVENTORY")
    return [validate_b07_population_case(found[key]) for key in keys]


# C1b.2a-V2b.2b.4a: independent offline uniqueness rejection obligations.
# Neither the starting slice nor the hypothetical attempted values are a plan,
# physical ownership, SQL instruction, or grant. Never reconcile invalid rows
# into the starting graph or claim an actual engine/transaction outcome.
_B08_UNIQUE_CASES = (
    ("B08-RESOURCE-EXTERNAL-ID", 79, "Resource", "resources", "ux_resources_external_id_not_null", ("external_id",), "external_id IS NOT NULL", False, "resource_identity_constraints.py", 8, 435),
    ("B08-USER-OIDC", 80, "AppUser", "app_users", "ux_app_users_oidc_identity_not_null", ("issuer", "subject"), "issuer IS NOT NULL AND subject IS NOT NULL", False, "identity_models.py", 32, 304),
    ("B08-USER-EMPLOYEE", 81, "AppUser", "app_users", "ux_app_users_employee_external_id_not_null", ("employee_external_id",), "employee_external_id IS NOT NULL", False, "identity_models.py", 41, 302),
    ("B08-USER-CONTACT", 82, "AppUser", "app_users", "ux_app_users_business_contact_id_not_null", ("business_contact_id",), "business_contact_id IS NOT NULL", False, "identity_models.py", 56, 301),
    ("B08-USER-ERP", 83, "AppUser", "app_users", "ux_app_users_erp_user_id_not_null", ("erp_user_id",), "erp_user_id IS NOT NULL", False, "identity_models.py", 48, 303),
    ("B08-CONTACT-EXTERNAL-IDENTITY", 84, "BusinessContact", "business_contacts", "ux_business_contacts_ext_identity", ("external_system", "external_entity", "external_id"), "external_id IS NOT NULL", False, "business_contact_models.py", 34, 90),
    ("B08-DEMAND-NONNULL", 85, "WorkforceRequest", "workforce_requests", "ux_workforce_requests_demand_number", ("legacy_demand_number",), None, False, "identity_constraints.py", 10, 828),
    ("B08-DEMAND-SECOND-NULL", 86, "WorkforceRequest", "workforce_requests", "ux_workforce_requests_demand_number", ("legacy_demand_number",), None, True, "identity_constraints.py", 10, 828),
    ("B08-SEGMENT-NONNULL", 87, "ResourceRequirement", "resource_requirements", "ux_resource_requirements_segment_id", ("legacy_segment_id",), None, False, "identity_constraints.py", 15, 1134),
    ("B08-SEGMENT-SECOND-NULL", 88, "ResourceRequirement", "resource_requirements", "ux_resource_requirements_segment_id", ("legacy_segment_id",), None, True, "identity_constraints.py", 15, 1134),
)
_B08_UNIQUE_ORM_BLOBS = {
    "resource_identity_constraints.py": "3624f27269c409de472eb309974e9a747d7e3127",
    "identity_constraints.py": "837248169a71280c30a61452675eb9b35da347c1",
    "identity_models.py": "cfc18df8ea121e832e7156351b2bf423ca3d0c33",
    "business_contact_models.py": "f9850b9dd6a9611d391c8a0fcf8ded72304fbe95",
    "models.py": "a0ec48d43d74cce84fa833df58d25e1f326d6dc3",
}
_B08_UNIQUE_GATED = frozenset({83, 85, 86, 87, 88})
_B08_UNIQUE_BLOCKERS = (
    "CASE_TO_TIER_AUTHORITY", "ALLOCATION_AUTHORITY_UNVERIFIED",
    "PHYSICAL_EXECUTION", "INDEPENDENT_OUTCOME", "DEPLOYMENT_BINDING_UNVERIFIED",
    "GLOBAL_POPULATION_BACKGROUND_UNVERIFIED", "EVIDENCE_DISPOSITION_REVIEW_REQUIRED",
    "DEPLOYED_COMPARISON_UNVERIFIED", "PHYSICAL_COLLISION_AND_FK_AUTHORITY_UNVERIFIED",
    "TRANSACTION_DISPOSITION_UNVERIFIED", "NONFIXTURE_PRESERVATION_UNVERIFIED",
    "ACTUAL_ENGINE_CONSTRAINT_EVIDENCE_REQUIRED",
)


def b08_unique_case_specification():
    result = []
    for key, ns, model, table, index, columns, predicate, second_null, source, line, migration_line in _B08_UNIQUE_CASES:
        gated = ns in _B08_UNIQUE_GATED
        extra = (["APPUSER_ERP_USER_ID_RESTRICTED", "ERP_TARGET_PROFILE_UNSUPPORTED"] if ns == 83 else
                 ["LEGACY_PROFILE_GATED", "COMPLETE_ORIGINATING_RELATIONSHIPS_UNVERIFIED"] if ns >= 85 else [])
        if second_null:
            extra += ["TABLE_WIDE_NULL_SLOT_AUTHORITY_UNVERIFIED", "SEPARATE_NULL_CASE_AUTHORIZATION_REQUIRED"]
        result.append(dict(case_id=key, scenario="B08", namespace=ns, sequence=["S", "REJECT", "ROLLBACK", "V"],
            obligation_source="RUNBOOK_B08", evidence_class="PROFILE_GATED" if gated else "SCHEMA_COMPATIBLE_SYNTHETIC",
            tier=None, disposition="BLOCKED", physical_status="NOT_RUN", reason="B08_CASE_TO_TIER_AUTHORITY_UNSPECIFIED",
            blocked_by=list(_B08_UNIQUE_BLOCKERS)+extra, constraint=dict(model=model, table=table, index=index,
                columns=list(columns), unique=True, sqlite_where=predicate, mssql_where=predicate,
                source=dict(orm=dict(file="app/infrastructure/sql/"+source, blob=_B08_UNIQUE_ORM_BLOBS[source], line=line),
                    model=dict(file="app/infrastructure/sql/"+(source if model in {"AppUser", "BusinessContact"} else "models.py"),
                        blob=_B08_UNIQUE_ORM_BLOBS[source if model in {"AppUser", "BusinessContact"} else "models.py"],
                        line={"Resource": 265, "AppUser": 23, "BusinessContact": 20, "WorkforceRequest": 492, "ResourceRequirement": 817}[model]),
                    migration=dict(file="migrations/versions/0001_v2_production_baseline.py",
                        blob="3c025e52863cb28c0a3f232f39f4ede4c12f0953", line=migration_line))),
            dialect_expectation=dict(mssql="REJECT", sqlite="ALLOW" if second_null else "REJECT",
                null_rule="FILTERED_MULTIPLE_NULLS" if predicate else "MSSQL_ONE_NULL_SQLITE_MULTIPLE_NULLS",
                comparison_verified=False, engine_observed=False)))
    return result


def _b08_unique_history(ns):
    methods = (("test_r1a_07_actual_orm_metadata_inventory", "ORM_METADATA_PK_FK_UNIQUE_FILTERS"),
        ("test_r1a_09_resource_nonunique_collision_and_owned_multiplicity", "OFFLINE_RESOURCE_COLLISION_AND_MULTIPLICITY"),
        ("test_v1_r2_resource_physical_key_views_and_nulls", "OFFLINE_RESOURCE_KEY_VIEWS_NULLS_AND_COLLISIONS"),
        ("test_v1_r2_legacy_unfiltered_unique_keys", "OFFLINE_LEGACY_KEY_VIEWS_AND_COLLISIONS"),
        ("test_v1_r2a_sqlite_null_behavior_is_not_sqlserver_authority", "MINIMAL_SQLITE_UNIQUE_NULL_AND_DUPLICATE_CONTROL"),
        ("test_r1a_13_draft_profiles_remain_gated", "OFFLINE_PROFILE_GATES"))
    selected = (0, 1, 2) if ns == 79 else (0, 3, 4, 5) if ns >= 85 else (0,)
    return [dict(file="tests/test_869_sqlserver_qualification_safety.py", source_blob="3534ee534af823f99075a869ed0a78bbc44f017e",
        test_class="QualificationSafetyTests", test_method=methods[i][0], scope=methods[i][1],
        correspondence="ANALOGOUS_BEHAVIOR_ONLY", exact_case_executed=False,
        execution=dict(source_head="e04f7f1450a64e713695779da21db32a8fa3d168", workflow_number=3307,
            run_id=46727092379, job_id=142928062441, attempt=1, outcome="PASS",
            environment="SQLITE_MINIMAL" if i == 4 else "ORM_METADATA" if i == 0 else "OFFLINE")) for i in selected]


def _b08_unique_start(ns, model):
    """Full valid source-only starting images; attempted raw values stay separate."""
    prefix = f"Q869-B{ns:02d}"
    stamp = "2030-01-01T00:00:00Z"
    uid = lambda slot: _b_identity_uuid(ns, slot)

    def values(kind, slot, **updates):
        common = dict(id=uid(slot), created_at=stamp, updated_at=stamp, active=True, email=None)
        if kind == "Resource":
            base = dict(common, name=f"{prefix}-R{slot}", external_id=None, residence_city=None,
                coordinator_contact_id=None, resource_class=None, competencies=None, note=None, erp_status=None,
                erp_active=True, erp_department_description=None, erp_department_code=None, erp_employee_class=None,
                erp_supervisor_external_id=None, erp_phone=None, erp_branch_code=None, erp_contact_id=None, sort_order=0)
        elif kind == "AppUser":
            base = dict(common, display_name=f"{prefix}-U{slot}", issuer=None, subject=None,
                employee_external_id=None, erp_user_id=None, business_contact_id=None, roles_json="[]")
        else:
            require(kind == "BusinessContact", "B08_MODEL")
            base = dict(common, display_name=f"{prefix}-C{slot}", phone=None, source="LOCAL",
                external_system=None, external_entity=None, external_id=None, version=1)
        return dict(base, **updates)

    pairs = {
        79: (dict(external_id=prefix+"-A"), dict(external_id=prefix+"-B")),
        80: (dict(issuer=prefix+"-issuer", subject=prefix+"-A"), dict(issuer=prefix+"-issuer", subject=prefix+"-B")),
        81: (dict(employee_external_id=prefix+"-A"), dict(employee_external_id=prefix+"-B")),
        82: (dict(business_contact_id=uid(11)), dict(business_contact_id=uid(12))),
        84: (dict(external_system="RESOURCEPLANNER", external_entity="EMPLOYEE", external_id=prefix+"-A"),
             dict(external_system="ACUMATICA", external_entity="EMPLOYEE", external_id=prefix+"-A")),
    }
    first, distinct = pairs[ns]
    parents = {uid(slot): _b_identity_row("BusinessContact", values("BusinessContact", slot)) for slot in (11, 12)} if ns == 82 else {}
    rows = list(parents.values())
    for slot, changes in ((1, first), (2, distinct), (3, {}), (4, {})):
        raw = values(model, slot, **changes)
        refs = [_b_identity_reference("business_contact_id", parents[raw["business_contact_id"]])] if ns == 82 and slot in (1, 2) else []
        rows.append(_b_identity_row(model, raw, refs))
    if ns == 79:
        # Equal employee keys across different physical tables are not a
        # second Resource row. Keep a legitimate user/contact link control.
        contact = _b_identity_row("BusinessContact", values("BusinessContact", 11,
            external_system="RESOURCEPLANNER", external_entity="EMPLOYEE", external_id=first["external_id"]))
        user = _b_identity_row("AppUser", values("AppUser", 12,
            employee_external_id=first["external_id"], business_contact_id=uid(11)),
            [_b_identity_reference("business_contact_id", contact)])
        rows.extend([contact, user])
    graph, order, collisions = reconcile_managed_graph(rows)
    require(not collisions, "B08_MULTIPLICITY")

    def lookup(kind, identity):
        key = row_key(dict(model=kind, key={"id": identity}))
        require(key in graph, "UNOWNED_REFERENCE")
        return graph[key][1]

    for kind, raw, _ in graph.values():
        validate_model_profile(kind, raw, lookup, scenarios=("B08",))
    # This is the valid, pre-attempt image only; setup and cleanup are ordered
    # identity obligations, never executed transitions or permission to mutate.
    starting = dict(rows=[graph[k][2] for k in order], resource_multiplicity=[],
        setup_order=[graph[k][2]["identity"] for k in order],
        cleanup_order=[graph[k][2]["identity"] for k in reversed(order)])
    starting["state_digest"] = digest(starting)
    attempted = values(model, 9, **first)
    # Validate ordinary fields and supported references, without inserting the
    # duplicate into the managed graph or assigning it an owned-row digest.
    normalize_managed_values(model, attempted)
    validate_model_profile(model, attempted, lookup, scenarios=("B08",))
    for column, (parent, target_column, _) in relationship_targets(model).items():
        if attempted[column] is not None:
            require(target_column == "id", "B08_UNSUPPORTED_ATTEMPT_REFERENCE")
            lookup(parent, attempted[column])
    require(row_key(derived_identity(model, attempted)) not in graph, "B08_ATTEMPT_PRIMARY_KEY_COLLISION")
    keys = derived_alternate_keys(model, attempted)
    require(keys == [first], "B08_ATTEMPT_OTHER_UNIQUE_KEYS")
    exact_conflicts = [(row["identity"], key) for kind, _, row in graph.values() if kind == model
                       for key in row["alternate_keys"] if key in keys]
    require(exact_conflicts == [(dict(model=model, key={"id": uid(1)}), first)], "B08_ATTEMPT_CONFLICT_SCOPE")
    return starting, attempted, first, distinct


def compile_b08_unique_case(case_id):
    require(type(case_id) is str, "B08_UNIQUE_CASE_IDENTITY")
    spec = next((r for r in b08_unique_case_specification() if r["case_id"] == case_id), None)
    require(spec is not None, "B08_UNIQUE_CASE_IDENTITY")
    ns, constraint = spec["namespace"], spec["constraint"]
    model, columns = constraint["model"], constraint["columns"]
    uid = lambda slot: _b_identity_uuid(ns, slot)
    prefix = f"Q869-B{ns:02d}"
    starting, prerequisites, null_slot = None, [], None
    if ns not in _B08_UNIQUE_GATED:
        starting, attempted, first, distinct = _b08_unique_start(ns, model)
        nulls = {column: None for column in columns}
        completeness = "OIDC_BOTH_PRESENT_OR_BOTH_NULL" if ns == 80 else "EXTERNAL_ID_REQUIRES_SYSTEM_AND_ENTITY" if ns == 84 else "CONTACT_TARGET_EXISTS" if ns == 82 else "DISTINCT_PHYSICAL_RESOURCE_IDS_NOT_CROSS_TABLE_LINKS" if ns == 79 else "OTHER_USER_UNIQUE_KEYS_NULL"
        references = [{"column": "business_contact_id", "target": "business_contacts.id", "value": uid(11)}] if ns == 82 else []
    else:
        first = {columns[0]: None if ns in (86, 88) else prefix+"-A"}
        distinct = {columns[0]: prefix+"-B"}
        nulls = {columns[0]: None}
        attempted = dict(id=uid(9), **first)
        if ns == 83:
            attempted.update(issuer=None, subject=None, employee_external_id=None, business_contact_id=None)
            references = [dict(column="erp_user_id", target="erp_user_directory.user_id", value=first["erp_user_id"])]
            prerequisites = ["VALID_ERP_DIRECTORY_TARGET_AND_DISTINCT_CONTROL_TARGET", "APPUSER_ERP_USER_ID_MUST_REMAIN_NULL_IN_REVIEWED_PROFILE"]
            completeness = "VALID_COMPLETE_APPUSER_AND_ERP_FK_REQUIRED_NOT_ADMITTED"
        else:
            attempted["project_id"] = uid(11)
            if model == "ResourceRequirement":
                attempted.update(origin="AD_HOC", workforce_request_id=None)
            references = [dict(column="project_id", target="projects.id", value=uid(11))]
            prerequisites = ["VALID_OWNED_PROJECT_AND_COMPLETE_ORIGINATING_ROW", "ALL_OTHER_REQUIRED_COLUMNS_AND_CONSTRAINTS_VERIFIED",
                             "EXPLICIT_NONNULL_RUN_SCOPED_LEGACY_IDS_FOR_ORDINARY_FIXTURES"]
            completeness = "COMPLETE_LEGACY_ROW_AND_RELATIONSHIPS_NOT_ADMITTED"
        if ns in (86, 88):
            prerequisites += ["TABLE_WIDE_NULL_SLOT_INSPECTION", "STOP_IF_NULL_SLOT_NOT_AVAILABLE_FOR_OWNED_SETUP",
                "DISTINGUISH_FIXTURE_AND_NONFIXTURE_OCCUPANCY", "NO_MODIFY_DELETE_RENAME_OR_CLAIM_NONFIXTURE_OCCUPANT",
                "SEPARATE_FUTURE_NULL_CASE_AUTHORIZATION"]
    second_null = ns in (86, 88)
    if second_null:
        null_slot = dict(entire_table_verification_required=True, pre_setup_null_count=0,
            post_setup_null_count=1, owned_anchor_primary_key={"id": uid(1)},
            no_namespace_inference=True, distinguish_fixture_nonfixture=True,
            if_occupied_or_uncertain="STOP_RETAIN_RECOVERY_OBLIGATIONS",
            modify_delete_rename_claim_nonfixture=False, separate_authorization_required=True,
            post_rollback_anchor_unchanged_required=True)
    control_reference_obligations = []
    if ns in (82, 83):
        target = "business_contacts.id" if ns == 82 else "erp_user_directory.user_id"
        column = columns[0]
        control_reference_obligations = [dict(control_primary_key={"id": uid(slot)}, column=column,
            target=target, value=key[column], target_valid_required=True)
            for slot, key in ((1, first), (2, distinct))]
    elif ns >= 85:
        control_reference_obligations = [dict(control_primary_key={"id": uid(slot)}, column="project_id",
            target="projects.id", value=uid(11), target_valid_required=True) for slot in (1, 2, 3, 4)]
    controls = dict(anchor=dict(id=uid(1), **first), distinct=dict(id=uid(2), **distinct),
        null_pair=[dict(id=uid(3), **nulls), dict(id=uid(4), **nulls)],
        null_pair_expected=dict(mssql="ALLOW" if constraint["mssql_where"] else "REJECT_SECOND_NULL", sqlite="ALLOW"),
        complete_valid_images=starting is not None, completeness=completeness,
        required_references=references, control_reference_obligations=control_reference_obligations,
        prerequisites=prerequisites, null_slot=null_slot, null_pair_separate_from_rejected_transaction=True,
        relationship_source=None if ns not in (82,83,85,86,87,88) else (
            dict(file="app/infrastructure/sql/identity_models.py", blob="cfc18df8ea121e832e7156351b2bf423ca3d0c33",
                target_model_file="app/infrastructure/sql/business_contact_models.py", target_model_blob="f9850b9dd6a9611d391c8a0fcf8ded72304fbe95") if ns==82 else
            dict(file="app/infrastructure/sql/identity_models.py", blob="cfc18df8ea121e832e7156351b2bf423ca3d0c33",
                target_model_file="app/infrastructure/sql/erp_user_models.py", target_model_blob="5ea8d35464e39265c5c92a54e52ccb41879af386") if ns==83 else
            dict(file="app/infrastructure/sql/models.py", blob="a0ec48d43d74cce84fa833df58d25e1f326d6dc3",
                target_model_file="app/infrastructure/sql/models.py", target_model_blob="a0ec48d43d74cce84fa833df58d25e1f326d6dc3")),
        ordinary_legacy_null_controls_require_separate_authorization=ns >= 85,
        cross_table_employee_link_control=None if ns != 79 else dict(resource_id=uid(1),
            contact_id=uid(11), user_id=uid(12), employee_external_id=first["external_id"]))
    mutation = dict(kind="HYPOTHETICAL_INSERT_DESCRIPTION_ONLY", model=model, values=attempted,
        complete_values=starting is not None, intended_index=constraint["index"], attempted_primary_key={"id": uid(9)},
        conflicting_primary_key={"id": uid(1)}, conflicting_key=first, attempts_per_transaction=1,
        owned=False, executable=False, grant=None, actual_execution=False)
    expectation = dict(expected_constraint_category="UNIQUE_INDEX", intended_index=constraint["index"],
        isolation_required=True, independently_isolated_in_reviewed_slice=starting is not None,
        mssql_rejection_required=True, sqlite_rejection_required=not second_null,
        actual_engine_index_identity_required=True, wrong_constraint_or_unexpected_success="STOP_AND_ROLLBACK",
        engine_result=None,
        error_number=None, error_message=None, transaction_result=None, commit_allowed=False,
        rollback_required=True, actual_rollback_verified=False, independent_absence_required=True,
        absent_attempted_primary_key={"id": uid(9)}, independent_starting_rows_unchanged_required=True,
        preserved_starting_row_digests=None if starting is None else [r["expected_row_digest"] for r in starting["rows"]],
        independent_nonfixture_preservation_required=True, nonfixture_scope="ALL_AFFECTED_ROWS_AND_REFERENCES",
        independent_verification=dict(after_transaction_rollback=True, separate_observation=True,
            target_table=constraint["table"], attempted_primary_key_absent=True, intended_index_anchor_unchanged=True,
            complete_conflict_and_incoming_reference_scope_required=True, nonfixture_primary_keys_and_row_digests_unchanged=True,
            no_nonfixture_mutation_or_claim=True, verify_before_owned_cleanup=True,
            cleanup_and_recovery_disposition_must_be_verified=True),
        actual_preservation_verified=False, automatic_retry=False, fallback=False, destructive_recovery=False,
        uncertain_disposition="STOP_RETAIN_RECOVERY_OBLIGATIONS", physical_ownership=False,
        deployed_constraint_binding_verified=False, operational_authority=False, resource_multiplicity=[])
    inputs = dict(controls=controls, hypothetical_mutation=mutation)
    return json.loads(canonical(dict(spec, fixture=None, managed_slice=starting, observations=dict(inputs=inputs,
        input_digest=digest(inputs), expectation=expectation, expectation_digest=digest(expectation),
        evidence_references=_b08_unique_history(ns)))))


def validate_b08_unique_case(candidate):
    require(type(candidate) is dict and type(candidate.get("case_id")) is str, "B08_UNIQUE_CASE_IDENTITY")
    expected = compile_b08_unique_case(candidate["case_id"])
    require(canonical(candidate) == canonical(expected), "B08_UNIQUE_CASE_MISMATCH")
    return {k: expected[k] for k in ("case_id", "scenario", "evidence_class", "tier", "disposition", "physical_status")}


def validate_b08_unique_cases(candidates):
    require(type(candidates) is list, "B08_UNIQUE_CASE_INVENTORY")
    keys = [key for key, *_ in _B08_UNIQUE_CASES]
    found = {}
    for candidate in candidates:
        require(type(candidate) is dict and type(candidate.get("case_id")) is str, "B08_UNIQUE_CASE_INVENTORY")
        key = candidate["case_id"]
        require(key in keys and key not in found, "B08_UNIQUE_CASE_INVENTORY")
        found[key] = candidate
    require(set(found) == set(keys), "B08_UNIQUE_CASE_INVENTORY")
    return [validate_b08_unique_case(found[key]) for key in keys]


# C1b.2a-V2b.2b.4b.1: core Resource/AppUser rejection specifications.
# Valid starting images only; hypothetical invalid inserts are not managed rows.
_B08_CORE_OIDC = ("(issuer IS NULL AND subject IS NULL) OR "
                  "(issuer IS NOT NULL AND subject IS NOT NULL AND issuer <> '' AND subject <> '')")
_B08_CORE_CASES = (
    (89, "RESOURCE-PK", "Resource", "PRIMARY_KEY", "pk_resources", ("id",), None, 268, 426),
    (90, "RESOURCE-COORDINATOR-FK", "Resource", "FOREIGN_KEY", "fk_resources_coordinator_contact_id_business_contacts", ("coordinator_contact_id",), "business_contacts.id", 273, 425),
    (91, "USER-PK", "AppUser", "PRIMARY_KEY", "pk_app_users", ("id",), None, 66, 295),
    (92, "USER-CONTACT-FK", "AppUser", "FOREIGN_KEY", "fk_app_users_business_contact_id_business_contacts", ("business_contact_id",), "business_contacts.id", 77, 293),
    (93, "USER-ERP-FK", "AppUser", "FOREIGN_KEY", "fk_app_users_erp_user_id_erp_user_directory", ("erp_user_id",), "erp_user_directory.user_id", 72, 294),
    (94, "USER-OIDC-MISSING-ISSUER", "AppUser", "CHECK", "ck_app_users_oidc_identity_complete", ("issuer", "subject"), None, 26, 292),
    (95, "USER-OIDC-MISSING-SUBJECT", "AppUser", "CHECK", "ck_app_users_oidc_identity_complete", ("issuer", "subject"), None, 26, 292),
    (96, "USER-OIDC-EMPTY-ISSUER", "AppUser", "CHECK", "ck_app_users_oidc_identity_complete", ("issuer", "subject"), None, 26, 292),
    (97, "USER-OIDC-EMPTY-SUBJECT", "AppUser", "CHECK", "ck_app_users_oidc_identity_complete", ("issuer", "subject"), None, 26, 292),
)


def _b08_core_uuid(namespace, slot):
    require(type(namespace) is int and 89 <= namespace <= 120 and
            type(slot) is int and 1 <= slot <= 999999999, "B08_CORE_NAMESPACE")
    return uuid_text(f"8694b000-0000-4000-8000-{namespace:03d}{slot:09d}")


def b08_core_case_specification():
    result = []
    for ns, suffix, model, category, name, columns, target, line, migration_line in _B08_CORE_CASES:
        gated = ns == 93
        source = "models.py" if model == "Resource" else "identity_models.py"
        constraint = dict(model=model, table="resources" if model == "Resource" else "app_users",
            category=category, name=name, columns=list(columns), target=target,
            predicate=_B08_CORE_OIDC if category == "CHECK" else None,
            source=dict(orm=dict(file="app/infrastructure/sql/"+source,
                blob=_B08_UNIQUE_ORM_BLOBS[source], line=line),
                naming=dict(file="app/infrastructure/sql/base.py",
                    blob="ca47b1c1702451b7518129860f41aaabd086f772", line=10),
                migration=dict(file="migrations/versions/0001_v2_production_baseline.py",
                    blob="3c025e52863cb28c0a3f232f39f4ede4c12f0953", line=migration_line)))
        if target:
            target_source = "business_contact_models.py" if ns != 93 else "erp_user_models.py"
            constraint["source"]["target"] = dict(file="app/infrastructure/sql/"+target_source,
                blob=(_B08_UNIQUE_ORM_BLOBS[target_source] if ns != 93 else
                      "5ea8d35464e39265c5c92a54e52ccb41879af386"), line=46 if ns != 93 else 13)
        result.append(dict(case_id="B08-"+suffix, scenario="B08", namespace=ns,
            sequence=["S", "REJECT", "ROLLBACK", "V"], obligation_source="RUNBOOK_B08",
            evidence_class="PROFILE_GATED" if gated else "SCHEMA_COMPATIBLE_SYNTHETIC",
            tier=None, disposition="BLOCKED", physical_status="NOT_RUN",
            reason="B08_CASE_TO_TIER_AUTHORITY_UNSPECIFIED",
            blocked_by=list(_B08_UNIQUE_BLOCKERS)+(
                ["APPUSER_ERP_USER_ID_RESTRICTED", "ERP_TARGET_PROFILE_UNSUPPORTED"] if gated else []),
            constraint=constraint))
    return result


def _b08_core_values(ns, model, slot, **updates):
    prefix = f"Q869-B{ns:03d}"
    stamp = "2030-01-01T00:00:00Z"
    common = dict(id=_b08_core_uuid(ns, slot), active=True, email=None,
                  created_at=stamp, updated_at=stamp)
    if model == "Resource":
        base = dict(common, name=f"{prefix}-R{slot}", external_id=None, residence_city=None,
            coordinator_contact_id=None, resource_class=None, competencies=None, note=None,
            erp_status=None, erp_active=True, erp_department_description=None,
            erp_department_code=None, erp_employee_class=None, erp_supervisor_external_id=None,
            erp_phone=None, erp_branch_code=None, erp_contact_id=None, sort_order=0)
    elif model == "AppUser":
        base = dict(common, display_name=f"{prefix}-U{slot}", issuer=None, subject=None,
            employee_external_id=None, erp_user_id=None, business_contact_id=None, roles_json="[]")
    else:
        require(model == "BusinessContact", "B08_CORE_MODEL")
        base = dict(common, display_name=f"{prefix}-C{slot}", phone=None, source="LOCAL",
            external_system=None, external_entity=None, external_id=None, version=1)
    return dict(base, **updates)


def _b08_core_history(ns):
    methods = [("test_r1a_07_actual_orm_metadata_inventory", "ORM_METADATA_PK_FK_UNIQUE_FILTERS")]
    if ns in (90, 92):
        methods.append(("test_r1a_02_f01_nullable_and_owned_graph_edges", "OFFLINE_NULLABLE_OWNERSHIP"))
    if ns == 90:
        methods.append(("test_r1a_10_composite_and_logical_parent_views", "OFFLINE_PHYSICAL_LOGICAL_REFERENCE_VIEWS"))
    if ns >= 91:
        methods.append(("test_r1a_03_f02_filtered_app_user_views", "OFFLINE_FILTERED_USER_KEYS"))
    return [dict(file="tests/test_869_sqlserver_qualification_safety.py",
        source_blob="7b807250cdcf8aec775e9f678da870b9536c05ae",
        test_class="QualificationSafetyTests", test_method=method, scope=scope,
        correspondence="ANALOGOUS_BEHAVIOR_ONLY", exact_case_executed=False,
        execution=dict(source_head="73d9aacca475579581c1ae93fd0308d55c02c060",
            workflow_number=3308, run_id=46798223790, job_id=143177645298,
            attempt=1, outcome="PASS", environment="ORM_METADATA" if i == 0 else "OFFLINE"))
        for i, (method, scope) in enumerate(methods)]


def compile_b08_core_case(case_id):
    require(type(case_id) is str, "B08_CORE_CASE_IDENTITY")
    spec = next((r for r in b08_core_case_specification() if r["case_id"] == case_id), None)
    require(spec is not None, "B08_CORE_CASE_IDENTITY")
    ns, constraint = spec["namespace"], spec["constraint"]
    model, category = constraint["model"], constraint["category"]
    uid = lambda slot: _b08_core_uuid(ns, slot)
    prefix = f"Q869-B{ns:03d}"
    values = lambda kind, slot, **kw: _b08_core_values(ns, kind, slot, **kw)
    rows, starting, prerequisites = [], None, []
    pk = category == "PRIMARY_KEY"
    missing, oidc = None, None
    attempted = values(model, 1 if pk else 9)
    controls = dict(valid_primary_keys=[], required_references=[], permitted_null=None,
                    oidc=None, prerequisites=prerequisites)
    if pk:
        rows.append(_b_identity_row(model, values(model, 1)))
        # Different otherwise valid payload makes unchanged-anchor verification meaningful.
        attempted.update({("name" if model == "Resource" else "display_name"): prefix+"-attempt"})
    elif category == "FOREIGN_KEY":
        column = constraint["columns"][0]
        target_value = prefix+"-missing" if ns == 93 else uid(19)
        valid_value = prefix+"-existing" if ns == 93 else uid(11)
        missing = dict(column=column, target=constraint["target"], value=target_value,
                       absence_required=True, independent_before_attempt=True, independent_after_rollback=True,
                       no_namespace_inference=True)
        controls["permitted_null"] = {column: None}
        controls["required_references"] = [dict(column=column, target=constraint["target"],
            value=valid_value, target_valid_required=True)]
        attempted[column] = target_value
        if ns == 93:
            prerequisites.extend(["APPUSER_ERP_USER_ID_MUST_REMAIN_NULL_IN_REVIEWED_PROFILE",
                "VALID_ERP_DIRECTORY_TARGET_CONTROL_NOT_ADMITTED",
                "ERP_DIRECTORY_OWNERSHIP_PROFILE_UNSUPPORTED"])
            controls["gated_controls"] = dict(null_user=values(model, 2),
                linked_user=values(model, 1, erp_user_id=valid_value),
                managed=False, valid_target_profile_required=True)
        else:
            parent = _b_identity_row("BusinessContact", values("BusinessContact", 11))
            rows.extend([parent, _b_identity_row(model, values(model, 1, **{column: valid_value}),
                [_b_identity_reference(column, parent)]), _b_identity_row(model, values(model, 2))])
    else:
        complete = dict(issuer=prefix+"-issuer", subject=prefix+"-subject")
        alternative = {94: dict(issuer=None, subject=complete["subject"]),
            95: dict(issuer=complete["issuer"], subject=None),
            96: dict(issuer="", subject=complete["subject"]),
            97: dict(issuer=complete["issuer"], subject="")}[ns]
        rows.extend([_b_identity_row(model, values(model, 1, **complete)),
                     _b_identity_row(model, values(model, 2))])
        attempted.update(alternative)
        oidc = dict(complete=complete, both_null=dict(issuer=None, subject=None),
            invalid=alternative, equivalent_false_controls=[
                dict(issuer="", subject=""), dict(issuer=None, subject=""),
                dict(issuer="", subject=None)], physical_comparison_verified=False,
            managed_profile_stricter=True, other_constraints_valid_required=True)
        controls["oidc"] = oidc
    if ns != 93:
        graph, order, collisions = reconcile_managed_graph(rows)
        require(not collisions, "B08_CORE_MULTIPLICITY")

        def lookup(kind, identity):
            key = row_key(dict(model=kind, key={"id": identity}))
            require(key in graph, "UNOWNED_REFERENCE")
            return graph[key][1]

        for kind, raw, _ in graph.values():
            validate_model_profile(kind, raw, lookup, scenarios=("B08",))
        starting = dict(rows=[graph[k][2] for k in order], resource_multiplicity=[],
            setup_order=[graph[k][2]["identity"] for k in order],
            cleanup_order=[graph[k][2]["identity"] for k in reversed(order)])
        starting["state_digest"] = digest(starting)
        controls["valid_primary_keys"] = [r["identity"] for r in starting["rows"]]
        normalize_managed_values(model, attempted)
        # For the deliberately invalid OIDC pair, check all unrelated profile
        # fields using the accepted both-null shape, not the invalid row.
        ordinary = dict(attempted, issuer=None, subject=None) if oidc else attempted
        validate_model_profile(model, ordinary, lookup, scenarios=("B08",))
        require((row_key(derived_identity(model, attempted)) in graph) == pk, "B08_CORE_PK_SCOPE")
        keys = derived_alternate_keys(model, attempted)
        require(not any(key in row["alternate_keys"] for kind, _, row in graph.values()
                        if kind == model for key in keys), "B08_CORE_ALTERNATE_COLLISION")
        for column, (parent, target_column, _) in relationship_targets(model).items():
            if attempted[column] is not None:
                require(target_column == "id", "B08_CORE_REFERENCE")
                if missing and column == missing["column"]:
                    require(row_key(dict(model=parent, key={"id": attempted[column]})) not in graph,
                            "B08_CORE_MISSING_TARGET")
                else:
                    lookup(parent, attempted[column])
    primary = {"id": attempted["id"]}
    mutation = dict(kind="HYPOTHETICAL_INSERT_DESCRIPTION_ONLY", model=model, values=attempted,
        complete_values=True, intended_constraint=constraint["name"],
        attempted_primary_key=primary, conflicting_primary_key=primary if pk else None,
        missing_target=missing, attempts_per_transaction=1, owned=False, executable=False,
        grant=None, actual_execution=False)
    expectation = dict(expected_constraint_category=category, intended_constraint=constraint["name"],
        isolation_required=True, independently_isolated_in_reviewed_slice=starting is not None,
        pre_attempt_verification=dict(deployed_comparison_and_constraint_binding_required=True,
            competing_constraints_valid_required=True, fixture_anchor_ownership_required=pk,
            attempted_primary_key_absence_required=not pk, missing_target_absence_required=missing is not None,
            no_namespace_inference=True),
        mssql_rejection_required=True, actual_engine_constraint_identity_required=True,
        wrong_constraint_or_unexpected_success="STOP_AND_ROLLBACK",
        engine_result=None, error_number=None, error_message=None, transaction_result=None,
        commit_allowed=False, rollback_required=True, actual_rollback_verified=False,
        independent_absence_required=not pk, absent_attempted_primary_key=None if pk else primary,
        independent_anchor_unchanged_required=pk, conflicting_primary_key=primary if pk else None,
        independent_starting_rows_unchanged_required=True,
        preserved_starting_row_digests=None if starting is None else [r["expected_row_digest"] for r in starting["rows"]],
        independent_nonfixture_preservation_required=True, nonfixture_scope="ALL_AFFECTED_ROWS_AND_REFERENCES",
        independent_verification=dict(after_transaction_rollback=True, separate_observation=True,
            target_table=constraint["table"], attempted_primary_key_absent=not pk,
            conflicting_anchor_present_and_unchanged=pk, no_additional_attempted_effects=True,
            complete_conflict_and_incoming_reference_scope_required=True,
            nonfixture_primary_keys_and_row_digests_unchanged=True,
            no_nonfixture_mutation_or_claim=True, verify_before_owned_cleanup=True,
            cleanup_and_recovery_disposition_must_be_verified=True),
        actual_preservation_verified=False, automatic_retry=False, fallback=False, destructive_recovery=False,
        uncertain_disposition="STOP_RETAIN_RECOVERY_OBLIGATIONS", physical_ownership=False,
        deployed_constraint_binding_verified=False, operational_authority=False, resource_multiplicity=[])
    inputs = dict(controls=controls, hypothetical_mutation=mutation)
    return json.loads(canonical(dict(spec, fixture=None, managed_slice=starting,
        observations=dict(inputs=inputs, input_digest=digest(inputs), expectation=expectation,
            expectation_digest=digest(expectation), evidence_references=_b08_core_history(ns)))))


def validate_b08_core_case(candidate):
    require(type(candidate) is dict and type(candidate.get("case_id")) is str, "B08_CORE_CASE_IDENTITY")
    expected = compile_b08_core_case(candidate["case_id"])
    require(canonical(candidate) == canonical(expected), "B08_CORE_CASE_MISMATCH")
    return {k: expected[k] for k in ("case_id", "scenario", "evidence_class", "tier", "disposition", "physical_status")}


def validate_b08_core_cases(candidates):
    require(type(candidates) is list, "B08_CORE_CASE_INVENTORY")
    keys = ["B08-"+row[1] for row in _B08_CORE_CASES]
    found = {}
    for candidate in candidates:
        require(type(candidate) is dict and type(candidate.get("case_id")) is str, "B08_CORE_CASE_INVENTORY")
        key = candidate["case_id"]
        require(key in keys and key not in found, "B08_CORE_CASE_INVENTORY")
        found[key] = candidate
    require(set(found) == set(keys), "B08_CORE_CASE_INVENTORY")
    return [validate_b08_core_case(found[key]) for key in keys]


# C1b.2a-V2b.2b.4b.2: BusinessContact and ResourceClassConfig constraints.
_B08_CATALOGUE_COMPLETENESS = (
    "external_id IS NULL OR (external_system IS NOT NULL AND external_entity IS NOT NULL)"
)
_B08_CATALOGUE_CASES = (
    (98, "CONTACT-PK", "BusinessContact", "PRIMARY_KEY", "pk_business_contacts", ("id",), None, 46, 84),
    (99, "CONTACT-EXTERNAL-MISSING-SYSTEM", "BusinessContact", "CHECK", "ck_business_contacts_business_contact_external_identity_complete", ("external_system", "external_entity", "external_id"), _B08_CATALOGUE_COMPLETENESS, 25, 82),
    (100, "CONTACT-EXTERNAL-MISSING-ENTITY", "BusinessContact", "CHECK", "ck_business_contacts_business_contact_external_identity_complete", ("external_system", "external_entity", "external_id"), _B08_CATALOGUE_COMPLETENESS, 25, 82),
    (101, "CONTACT-VERSION", "BusinessContact", "CHECK", "ck_business_contacts_business_contact_version_positive", ("version",), "version >= 1", 30, 83),
    (102, "RESOURCE-CLASS-PK", "ResourceClassConfig", "PRIMARY_KEY", "pk_resource_class_configs", ("code",), None, 34, 219),
    (103, "RESOURCE-CLASS-VERSION", "ResourceClassConfig", "CHECK", "ck_resource_class_configs_resource_class_config_version_positive", ("version",), "version >= 1", 28, 218),
)


def b08_catalogue_core_case_specification():
    result = []
    for ns, suffix, model, category, name, columns, predicate, line, migration_line in _B08_CATALOGUE_CASES:
        contact = model == "BusinessContact"
        constraint = dict(model=model, table="business_contacts" if contact else "resource_class_configs",
            category=category, name=name, columns=list(columns), target=None, predicate=predicate,
            source=dict(orm=dict(file="app/infrastructure/sql/" + (
                "business_contact_models.py" if contact else "resource_class_models.py"),
                blob="f9850b9dd6a9611d391c8a0fcf8ded72304fbe95" if contact else
                     "17c94f458f3e8a3e8722de41f1ba500789e0b86b", line=line),
                naming=dict(file="app/infrastructure/sql/base.py",
                    blob="ca47b1c1702451b7518129860f41aaabd086f772", line=10),
                migration=dict(file="migrations/versions/0001_v2_production_baseline.py",
                    blob="3c025e52863cb28c0a3f232f39f4ede4c12f0953", line=migration_line)))
        result.append(dict(case_id="B08-"+suffix, scenario="B08", namespace=ns,
            sequence=["S", "REJECT", "ROLLBACK", "V"], obligation_source="RUNBOOK_B08",
            evidence_class="SCHEMA_COMPATIBLE_SYNTHETIC", tier=None, disposition="BLOCKED",
            physical_status="NOT_RUN", reason="B08_CASE_TO_TIER_AUTHORITY_UNSPECIFIED",
            blocked_by=list(_B08_UNIQUE_BLOCKERS), constraint=constraint))
    return result


def _b08_catalogue_core_values(ns, model, slot, **updates):
    require(type(ns) is int and 98 <= ns <= 103 and type(slot) is int and slot in (1, 2, 9),
            "B08_CATALOGUE_CORE_NAMESPACE")
    if model == "BusinessContact":
        require(ns <= 101, "B08_CATALOGUE_CORE_MODEL")
        return _b08_core_values(ns, model, slot, **updates)
    require(model == "ResourceClassConfig" and ns >= 102, "B08_CATALOGUE_CORE_MODEL")
    prefix = f"Q869-B{ns:03d}"
    stamp = "2030-01-01T00:00:00Z"
    return dict(dict(code=f"{prefix}-C{slot}", label=f"{prefix}-class{slot}",
        average_hourly_cost_cad="25.0000", active=True, version=1,
        created_at=stamp, updated_at=stamp), **updates)


def _b08_catalogue_core_row(model, values):
    require(model in {"BusinessContact", "ResourceClassConfig"} and model in REVIEWED_PROFILES,
            "B08_CATALOGUE_CORE_MODEL")
    return dict(identity=derived_identity(model, values), values=values,
        alternate_keys=derived_alternate_keys(model, values),
        collision_keys=derived_collision_keys(model, values), references=[],
        expected_row_digest=managed_row_digest(model, values))


def _b08_catalogue_core_history(ns):
    methods = [("QualificationSafetyTests", "test_r1a_07_actual_orm_metadata_inventory",
                "ORM_METADATA_PK_FK_UNIQUE_FILTERS")]
    if ns <= 101:
        methods.append(("B08UniqueScenarioTests", "test_v2b2b4a_actual_orm_metadata_and_baseline_index_declarations",
                        "ORM_METADATA_FILTERED_EXTERNAL_IDENTITY_INDEX"))
    return [dict(file="tests/test_869_sqlserver_qualification_safety.py",
        source_blob="1b631af04af0b193b29c0666208e7205f98b1aae",
        test_class=cls, test_method=method, scope=scope,
        correspondence="ANALOGOUS_BEHAVIOR_ONLY", exact_case_executed=False,
        execution=dict(source_head="fd4146bcb6e3c413ebccf5711245808f08bc0154",
            workflow_number=3309, run_id=46906009721, job_id=143548345350,
            attempt=1, outcome="PASS", environment="ORM_METADATA"))
        for cls, method, scope in methods]


def compile_b08_catalogue_core_case(case_id):
    require(type(case_id) is str, "B08_CATALOGUE_CORE_CASE_IDENTITY")
    spec = next((r for r in b08_catalogue_core_case_specification() if r["case_id"] == case_id), None)
    require(spec is not None, "B08_CATALOGUE_CORE_CASE_IDENTITY")
    ns, constraint = spec["namespace"], spec["constraint"]
    model, category = constraint["model"], constraint["category"]
    prefix = f"Q869-B{ns:03d}"
    pk = category == "PRIMARY_KEY"
    values = lambda slot, **kw: _b08_catalogue_core_values(ns, model, slot, **kw)
    attempted = values(1 if pk else 9)
    controls = dict(valid_primary_keys=[], external_identity=None, version=None, competing_index=None)
    start_values = [values(1)]
    if model == "BusinessContact":
        controls["competing_index"] = dict(name="ux_business_contacts_ext_identity",
            columns=["external_system", "external_entity", "external_id"],
            predicate="external_id IS NOT NULL", source=dict(
                orm=dict(file="app/infrastructure/sql/business_contact_models.py",
                         blob="f9850b9dd6a9611d391c8a0fcf8ded72304fbe95", line=34),
                migration=dict(file="migrations/versions/0001_v2_production_baseline.py",
                               blob="3c025e52863cb28c0a3f232f39f4ede4c12f0953", line=90)),
            deployed_comparison_verified=False, independent_nonconflict_required=True)
    if pk:
        attempted["display_name" if model == "BusinessContact" else "label"] = prefix+"-attempt"
    elif ns in (99, 100):
        complete = dict(external_system="RESOURCEPLANNER", external_entity="EMPLOYEE", external_id=prefix+"-valid")
        all_null = dict(external_system=None, external_entity=None, external_id=None)
        start_values = [values(1, **complete), values(2)]
        invalid = dict(external_system=None if ns == 99 else "RESOURCEPLANNER",
            external_entity="EMPLOYEE" if ns == 99 else None, external_id=prefix+"-attempt")
        attempted.update(invalid)
        # These are predicate descriptions, never admitted row images or
        # observations of actual SQL Server behavior.
        boundary_shapes = (
            (dict(external_system="", external_entity="EMPLOYEE", external_id=prefix+"-empty-system"), True),
            (dict(external_system="RESOURCEPLANNER", external_entity="", external_id=prefix+"-empty-entity"), True),
            (dict(external_system="Q869-OTHER", external_entity="EMPLOYEE", external_id=prefix+"-other-system"), True),
            (dict(external_system="RESOURCEPLANNER", external_entity="Q869-OTHER", external_id=prefix+"-other-entity"), True),
            (dict(external_system="RESOURCEPLANNER", external_entity=None, external_id=None), True),
            (dict(external_system=None, external_entity="EMPLOYEE", external_id=None), True),
            (dict(external_system="RESOURCEPLANNER", external_entity="EMPLOYEE", external_id=None), True),
            (dict(external_system=None, external_entity=None, external_id=prefix+"-both-missing"), False),
        )
        controls["external_identity"] = dict(complete=complete, all_null=all_null,
            invalid=invalid, managed_profile_stricter=True, physical_comparison_verified=False,
            boundary_controls=[dict(values=shape, predicate_expected=truth,
                managed_profile_admissible=False, owned=False, executable=False,
                actual_execution=False) for shape, truth in boundary_shapes])
    else:
        attempted["version"] = 0
        controls["version"] = dict(valid=1, invalid=0, equivalent_false=[-1],
            null=dict(value=None, predicate_expected="UNKNOWN",
                column_nullable=False, obligation="DISTINCT_NOT_NULL", standalone_case=False),
            actual_execution=False)
    rows = [_b08_catalogue_core_row(model, raw) for raw in start_values]
    graph, order, collisions = reconcile_managed_graph(rows)
    require(not collisions, "B08_CATALOGUE_CORE_MULTIPLICITY")

    def lookup(kind, identity):
        raise SafetyError("B08_CATALOGUE_CORE_UNEXPECTED_REFERENCE")

    for kind, raw, _ in graph.values():
        validate_model_profile(kind, raw, lookup, scenarios=("B08",))
    starting = dict(rows=[graph[k][2] for k in order], resource_multiplicity=[],
        setup_order=[graph[k][2]["identity"] for k in order],
        cleanup_order=[graph[k][2]["identity"] for k in reversed(order)])
    starting["state_digest"] = digest(starting)
    controls["valid_primary_keys"] = [r["identity"] for r in starting["rows"]]
    normalize_managed_values(model, attempted)
    # Only the intended invalid component is removed for the otherwise-valid
    # profile check; the actual hypothetical insert remains unchanged.
    ordinary = dict(attempted)
    if ns in (99, 100):
        column = "external_system" if ns == 99 else "external_entity"
        ordinary[column] = complete[column]
    elif ns in (101, 103):
        ordinary["version"] = 1
    validate_model_profile(model, ordinary, lookup, scenarios=("B08",))
    identity = derived_identity(model, attempted)
    require((row_key(identity) in graph) == pk, "B08_CATALOGUE_CORE_PK_SCOPE")
    # The accepted managed alternate-key helper intentionally rejects partial
    # external identities. The invalid attempt is not a managed row: describe
    # the source-declared filtered index key including its NULL component.
    if ns in (99, 100):
        keys = [{column: attempted[column] for column in
                 ("external_system", "external_entity", "external_id")}]
    else:
        keys = derived_alternate_keys(model, attempted)
    if model == "BusinessContact":
        controls["competing_index"]["hypothetical_key"] = keys[0] if keys else None
    require(not any(key in row["alternate_keys"] for _, _, row in graph.values()
                    for key in keys), "B08_CATALOGUE_CORE_ALTERNATE_COLLISION")
    require(not relationship_targets(model), "B08_CATALOGUE_CORE_UNEXPECTED_REFERENCE")
    primary = identity["key"]
    mutation = dict(kind="HYPOTHETICAL_INSERT_DESCRIPTION_ONLY", model=model, values=attempted,
        complete_values=True, intended_constraint=constraint["name"], attempted_primary_key=primary,
        conflicting_primary_key=primary if pk else None, missing_target=None,
        attempts_per_transaction=1, owned=False, executable=False, grant=None, actual_execution=False)
    expectation = dict(expected_constraint_category=category, intended_constraint=constraint["name"],
        isolation_required=True, independently_isolated_in_reviewed_slice=True,
        pre_attempt_verification=dict(deployed_comparison_and_constraint_binding_required=True,
            competing_constraints_valid_required=True, fixture_anchor_ownership_required=pk,
            attempted_primary_key_absence_required=not pk, missing_target_absence_required=False,
            no_namespace_inference=True),
        mssql_rejection_required=True, actual_engine_constraint_identity_required=True,
        wrong_constraint_or_unexpected_success="STOP_AND_ROLLBACK",
        engine_result=None, error_number=None, error_message=None, transaction_result=None,
        commit_allowed=False, rollback_required=True, actual_rollback_verified=False,
        independent_absence_required=not pk, absent_attempted_primary_key=None if pk else primary,
        independent_anchor_unchanged_required=pk, conflicting_primary_key=primary if pk else None,
        independent_starting_rows_unchanged_required=True,
        preserved_starting_row_digests=[r["expected_row_digest"] for r in starting["rows"]],
        independent_nonfixture_preservation_required=True, nonfixture_scope="ALL_AFFECTED_ROWS_AND_REFERENCES",
        independent_verification=dict(after_transaction_rollback=True, separate_observation=True,
            target_table=constraint["table"], attempted_primary_key_absent=not pk,
            conflicting_anchor_present_and_unchanged=pk, no_additional_attempted_effects=True,
            complete_conflict_and_incoming_reference_scope_required=True,
            nonfixture_primary_keys_and_row_digests_unchanged=True, no_nonfixture_mutation_or_claim=True,
            verify_before_owned_cleanup=True, cleanup_and_recovery_disposition_must_be_verified=True),
        actual_preservation_verified=False, automatic_retry=False, fallback=False, destructive_recovery=False,
        constraint_disabling_allowed=False, uncertain_disposition="STOP_RETAIN_RECOVERY_OBLIGATIONS",
        physical_ownership=False, deployed_constraint_binding_verified=False, operational_authority=False,
        resource_multiplicity=[])
    inputs = dict(controls=controls, hypothetical_mutation=mutation)
    return json.loads(canonical(dict(spec, fixture=None, managed_slice=starting,
        observations=dict(inputs=inputs, input_digest=digest(inputs), expectation=expectation,
            expectation_digest=digest(expectation), evidence_references=_b08_catalogue_core_history(ns)))))


def validate_b08_catalogue_core_case(candidate):
    require(type(candidate) is dict and type(candidate.get("case_id")) is str,
            "B08_CATALOGUE_CORE_CASE_IDENTITY")
    expected = compile_b08_catalogue_core_case(candidate["case_id"])
    require(canonical(candidate) == canonical(expected), "B08_CATALOGUE_CORE_CASE_MISMATCH")
    return {k: expected[k] for k in ("case_id", "scenario", "evidence_class", "tier", "disposition", "physical_status")}


def validate_b08_catalogue_core_cases(candidates):
    require(type(candidates) is list, "B08_CATALOGUE_CORE_CASE_INVENTORY")
    keys = ["B08-"+row[1] for row in _B08_CATALOGUE_CASES]
    found = {}
    for candidate in candidates:
        require(type(candidate) is dict and type(candidate.get("case_id")) is str,
                "B08_CATALOGUE_CORE_CASE_INVENTORY")
        key = candidate["case_id"]
        require(key in keys and key not in found, "B08_CATALOGUE_CORE_CASE_INVENTORY")
        found[key] = candidate
    require(set(found) == set(keys), "B08_CATALOGUE_CORE_CASE_INVENTORY")
    return [validate_b08_catalogue_core_case(found[key]) for key in keys]


# C1b.2a-V2b.2b.4b.3: Competency and ResourceCompetency constraints.
_B08_MEMBERSHIP_CASES = (
    (104, "COMPETENCY-PK", "Competency", "PRIMARY_KEY", "pk_competencies", ("id",), None, None, 222, 153),
    (105, "COMPETENCY-NAME-UNIQUE", "Competency", "UNIQUE_CONSTRAINT", "uq_competencies_name", ("name",), None, None, 217, 154),
    (106, "COMPETENCY-CLASS-FK", "Competency", "FOREIGN_KEY", "fk_competencies_resource_class_code_resource_class_configs", ("resource_class_code",), "resource_class_configs.code", None, 227, 65),
    (107, "COMPETENCY-CLASS-VERSION", "Competency", "CHECK", "ck_competencies_resource_class_version_positive", ("resource_class_version",), None, "resource_class_version >= 1", 213, 72),
    (108, "MEMBERSHIP-RESOURCE-FK", "ResourceCompetency", "FOREIGN_KEY", "fk_resource_competencies_resource_id_resources", ("resource_id",), "resources.id", None, 326, 646),
    (109, "MEMBERSHIP-COMPETENCY-FK", "ResourceCompetency", "FOREIGN_KEY", "fk_resource_competencies_competency_id_competencies", ("competency_id",), "competencies.id", None, 331, 645),
    (110, "MEMBERSHIP-COMPOSITE-PK", "ResourceCompetency", "PRIMARY_KEY", "pk_resource_competencies", ("resource_id", "competency_id"), None, None, 326, 647),
)


def b08_membership_case_specification():
    result = []
    for ns, suffix, model, category, name, columns, target, predicate, line, migration_line in _B08_MEMBERSHIP_CASES:
        later = ns in (106, 107)
        source = dict(orm=dict(file="app/infrastructure/sql/models.py",
            blob="a0ec48d43d74cce84fa833df58d25e1f326d6dc3", line=line),
            naming=dict(file="app/infrastructure/sql/base.py",
                blob="ca47b1c1702451b7518129860f41aaabd086f772", line=10),
            migration=dict(file="migrations/versions/"+("0018_competency_resource_class.py" if later else
                "0001_v2_production_baseline.py"), blob="5cfa7b419337a0af35a26cbdc9a5a19204b358e6" if later else
                "3c025e52863cb28c0a3f232f39f4ede4c12f0953", line=migration_line))
        if later:
            source["migration"]["sqlite_line"] = 35 if ns == 106 else 41
        if ns == 106:
            source["target"] = dict(file="app/infrastructure/sql/resource_class_models.py",
                blob="17c94f458f3e8a3e8722de41f1ba500789e0b86b", line=34)
        elif ns in (108, 109):
            source["target"] = dict(file="app/infrastructure/sql/models.py",
                blob="a0ec48d43d74cce84fa833df58d25e1f326d6dc3", line=268 if ns == 108 else 222)
        constraint = dict(model=model, table="competencies" if ns <= 107 else "resource_competencies",
            category=category, name=name, columns=list(columns), target=target, predicate=predicate, source=source)
        result.append(dict(case_id="B08-"+suffix, scenario="B08", namespace=ns,
            sequence=["S", "REJECT", "ROLLBACK", "V"], obligation_source="RUNBOOK_B08",
            evidence_class="SCHEMA_COMPATIBLE_SYNTHETIC", tier=None, disposition="BLOCKED",
            physical_status="NOT_RUN", reason="B08_CASE_TO_TIER_AUTHORITY_UNSPECIFIED",
            blocked_by=list(_B08_UNIQUE_BLOCKERS), constraint=constraint))
    return result


def _b08_membership_values(ns, model, slot, **updates):
    require(type(ns) is int and 104 <= ns <= 110 and type(slot) is int and slot in (1, 2, 9, 11, 12, 19),
            "B08_MEMBERSHIP_NAMESPACE")
    prefix = f"Q869-B{ns:03d}"
    stamp = "2030-01-01T00:00:00Z"
    if model == "Resource":
        return _b08_core_values(ns, model, slot, **updates)
    if model == "ResourceClassConfig":
        return dict(dict(code=f"{prefix}-C{slot}", label=f"{prefix}-class{slot}",
            average_hourly_cost_cad="25.0000", active=True, version=1, created_at=stamp, updated_at=stamp), **updates)
    require(model == "Competency", "B08_MEMBERSHIP_MODEL")
    return dict(dict(id=_b08_core_uuid(ns, slot), name=f"{prefix}-competency{slot}", description=None,
        active=True, sort_order=0, resource_class_code=None, resource_class_version=1,
        created_at=stamp, updated_at=stamp), **updates)


def _b08_membership_row(model, values, parents=()):
    require(model in {"Competency", "ResourceClassConfig", "Resource", "ResourceCompetency"} and
            model in REVIEWED_PROFILES, "B08_MEMBERSHIP_MODEL")
    references = []
    for col, (parent_model, target_col, kind) in relationship_targets(model).items():
        if values[col] is None:
            continue
        matches = [p for p in parents if p["identity"]["model"] == parent_model and
                   p["values"][target_col] == values[col]]
        require(len(matches) == 1 and kind == "PHYSICAL", "B08_MEMBERSHIP_REFERENCE")
        references.append(dict(column=col, target_column=target_col, kind=kind, identity=matches[0]["identity"]))
    return dict(identity=derived_identity(model, values), values=values,
        alternate_keys=derived_alternate_keys(model, values), collision_keys=derived_collision_keys(model, values),
        references=references, expected_row_digest=managed_row_digest(model, values))


def _b08_membership_history(ns):
    methods = [("test_r1a_07_actual_orm_metadata_inventory", "ORM_METADATA_PK_FK_UNIQUE_FILTERS", "ORM_METADATA")]
    if ns in (106, 108, 109, 110):
        methods.append(("test_r1a_02_f01_nullable_and_owned_graph_edges", "OFFLINE_NULLABLE_OWNERSHIP", "OFFLINE"))
        methods.append(("test_r1a_10_composite_and_logical_parent_views", "OFFLINE_COMPOSITE_PHYSICAL_LOGICAL_REFERENCE_VIEWS", "OFFLINE"))
    return [dict(file="tests/test_869_sqlserver_qualification_safety.py",
        source_blob="0e1e2a5d3f2e7d77f29c2f727c8afba0c8bd6cd0", test_class="QualificationSafetyTests",
        test_method=method, scope=scope, correspondence="ANALOGOUS_BEHAVIOR_ONLY", exact_case_executed=False,
        execution=dict(source_head="d73d98910c35494f64c938f852b1c06a8799b2db",
            workflow_number=3310, run_id=46928378604, job_id=143629730477,
            attempt=1, outcome="PASS", environment=environment)) for method, scope, environment in methods]


def compile_b08_membership_case(case_id):
    require(type(case_id) is str, "B08_MEMBERSHIP_CASE_IDENTITY")
    spec = next((r for r in b08_membership_case_specification() if r["case_id"] == case_id), None)
    require(spec is not None, "B08_MEMBERSHIP_CASE_IDENTITY")
    ns, constraint = spec["namespace"], spec["constraint"]
    model, category = constraint["model"], constraint["category"]
    prefix = f"Q869-B{ns:03d}"
    pk = category == "PRIMARY_KEY"
    uid = lambda slot: _b08_core_uuid(ns, slot)
    comp = lambda slot, **kw: _b08_membership_values(ns, "Competency", slot, **kw)
    rows, missing, unique_anchor = [], None, None
    controls = dict(valid_primary_keys=[], required_references=[], permitted_null=None,
                    version=None, name_uniqueness=None)
    if ns <= 107:
        anchor = comp(1)
        attempted = comp(1 if pk else 9)
        if ns == 104:
            attempted["name"] = prefix+"-attempt"
        elif ns == 105:
            attempted["name"] = anchor["name"]
        elif ns == 106:
            parent = _b08_membership_row("ResourceClassConfig",
                _b08_membership_values(ns, "ResourceClassConfig", 11))
            rows.append(parent)
            anchor["resource_class_code"] = parent["values"]["code"]
            attempted["resource_class_code"] = prefix+"-C19"
            controls["permitted_null"] = dict(resource_class_code=None)
        elif ns == 107:
            attempted["resource_class_version"] = 0
            controls["version"] = dict(valid=1, invalid=0, equivalent_false=[-1],
                null=dict(value=None, predicate_expected="UNKNOWN", column_nullable=False,
                          obligation="DISTINCT_NOT_NULL", standalone_case=False),
                sort_order_profile_only=True, actual_execution=False)
        row = _b08_membership_row("Competency", anchor, rows)
        rows.append(row)
        if ns == 105:
            unique_anchor = row["identity"]
        controls["name_uniqueness"] = dict(name="uq_competencies_name", category="UNIQUE_CONSTRAINT",
            columns=["name"], predicate=None, lookup_index=dict(name="ix_competencies_name", unique=False),
            deployed_comparison_verified=False, hypothetical_key=dict(name=attempted["name"]),
            conflicting_anchor=unique_anchor, independent_comparison_required=True)
        if ns == 106:
            missing = dict(column="resource_class_code", target="resource_class_configs.code",
                value=attempted["resource_class_code"], absence_required=True,
                independent_before_attempt=True, independent_after_rollback=True, no_namespace_inference=True)
            controls["required_references"].append(dict(column="resource_class_code",
                target="resource_class_configs.code", value=anchor["resource_class_code"], target_valid_required=True))
    else:
        resource = _b08_membership_row("Resource", _b08_membership_values(ns, "Resource", 11))
        competency = _b08_membership_row("Competency", comp(12))
        rows.extend([resource, competency])
        membership = dict(resource_id=uid(11), competency_id=uid(12))
        rows.append(_b08_membership_row("ResourceCompetency", membership, rows))
        attempted = dict(membership)
        if ns in (108, 109):
            col = "resource_id" if ns == 108 else "competency_id"
            attempted[col] = uid(19)
            missing = dict(column=col, target=constraint["target"], value=uid(19), absence_required=True,
                independent_before_attempt=True, independent_after_rollback=True, no_namespace_inference=True)
    graph, order, collisions = reconcile_managed_graph(rows)
    require(not collisions, "B08_MEMBERSHIP_MULTIPLICITY")

    def lookup(kind, identity):
        key = row_key(dict(model=kind, key={MODELS[kind][1][0]: identity}))
        require(key in graph, "UNOWNED_REFERENCE")
        return graph[key][1]

    for kind, raw, _ in graph.values():
        validate_model_profile(kind, raw, lookup, scenarios=("B08",))
    starting = dict(rows=[graph[k][2] for k in order], resource_multiplicity=[],
        setup_order=[graph[k][2]["identity"] for k in order],
        cleanup_order=[graph[k][2]["identity"] for k in reversed(order)])
    starting["state_digest"] = digest(starting)
    controls["valid_primary_keys"] = [r["identity"] for r in starting["rows"]]
    normalize_managed_values(model, attempted)
    ordinary = dict(attempted)
    if ns == 107:
        ordinary["resource_class_version"] = 1
    validate_model_profile(model, ordinary, lookup, scenarios=("B08",))
    identity = derived_identity(model, attempted)
    require((row_key(identity) in graph) == pk, "B08_MEMBERSHIP_PK_SCOPE")
    keys = derived_alternate_keys(model, attempted)
    matching = [row["identity"] for kind, _, row in graph.values() if kind == model and
                any(key in row["alternate_keys"] for key in keys)]
    require(matching == ([unique_anchor] if ns == 105 else []), "B08_MEMBERSHIP_ALTERNATE_SCOPE")
    valid_attempt_references = []
    for col, (parent, target_column, kind) in relationship_targets(model).items():
        if attempted[col] is None:
            continue
        require(kind == "PHYSICAL", "B08_MEMBERSHIP_REFERENCE")
        parent_identity = dict(model=parent, key={target_column: attempted[col]})
        if missing and col == missing["column"]:
            require(row_key(parent_identity) not in graph, "B08_MEMBERSHIP_MISSING_TARGET")
        else:
            lookup(parent, attempted[col])
            valid_attempt_references.append(dict(column=col, target_column=target_column,
                kind=kind, identity=parent_identity, independent_validity_required=True))
    primary = identity["key"]
    mutation = dict(kind="HYPOTHETICAL_INSERT_DESCRIPTION_ONLY", model=model, values=attempted,
        complete_values=True, intended_constraint=constraint["name"], attempted_primary_key=primary,
        primary_key_columns=list(MODELS[model][1]), conflicting_primary_key=primary if pk else None,
        missing_target=missing, valid_attempt_references=valid_attempt_references,
        conflicting_unique_anchor=unique_anchor, attempts_per_transaction=1, owned=False,
        executable=False, grant=None, actual_execution=False)
    expectation = dict(expected_constraint_category=category, intended_constraint=constraint["name"],
        isolation_required=True, independently_isolated_in_reviewed_slice=True,
        pre_attempt_verification=dict(deployed_comparison_and_constraint_binding_required=True,
            competing_constraints_valid_required=True, fixture_anchor_ownership_required=pk,
            unique_anchor_ownership_required=unique_anchor is not None,
            attempted_primary_key_absence_required=not pk, missing_target_absence_required=missing is not None,
            valid_attempt_references_independently_verified_required=bool(valid_attempt_references),
            no_namespace_inference=True),
        mssql_rejection_required=True, actual_engine_constraint_identity_required=True,
        wrong_constraint_or_unexpected_success="STOP_AND_ROLLBACK",
        engine_result=None, error_number=None, error_message=None, transaction_result=None,
        commit_allowed=False, rollback_required=True, actual_rollback_verified=False,
        independent_absence_required=not pk, absent_attempted_primary_key=None if pk else primary,
        independent_anchor_unchanged_required=pk, conflicting_primary_key=primary if pk else None,
        independent_unique_anchor_unchanged_required=unique_anchor is not None, conflicting_unique_anchor=unique_anchor,
        independent_starting_rows_unchanged_required=True,
        preserved_starting_row_digests=[r["expected_row_digest"] for r in starting["rows"]],
        independent_nonfixture_preservation_required=True, nonfixture_scope="ALL_AFFECTED_ROWS_AND_REFERENCES",
        independent_verification=dict(after_transaction_rollback=True, separate_observation=True,
            target_table=constraint["table"], attempted_primary_key_absent=not pk,
            conflicting_anchor_present_and_unchanged=pk, unique_anchor_present_and_unchanged=unique_anchor is not None,
            valid_attempt_references_unchanged_required=bool(valid_attempt_references),
            no_additional_attempted_effects=True, complete_conflict_and_incoming_reference_scope_required=True,
            nonfixture_primary_keys_and_row_digests_unchanged=True, no_nonfixture_mutation_or_claim=True,
            verify_before_owned_cleanup=True, cleanup_and_recovery_disposition_must_be_verified=True),
        actual_preservation_verified=False, automatic_retry=False, fallback=False, destructive_recovery=False,
        constraint_disabling_allowed=False, uncertain_disposition="STOP_RETAIN_RECOVERY_OBLIGATIONS",
        physical_ownership=False, deployed_constraint_binding_verified=False, operational_authority=False,
        resource_multiplicity=[])
    inputs = dict(controls=controls, hypothetical_mutation=mutation)
    return json.loads(canonical(dict(spec, fixture=None, managed_slice=starting,
        observations=dict(inputs=inputs, input_digest=digest(inputs), expectation=expectation,
            expectation_digest=digest(expectation), evidence_references=_b08_membership_history(ns)))))


def validate_b08_membership_case(candidate):
    require(type(candidate) is dict and type(candidate.get("case_id")) is str, "B08_MEMBERSHIP_CASE_IDENTITY")
    expected = compile_b08_membership_case(candidate["case_id"])
    require(canonical(candidate) == canonical(expected), "B08_MEMBERSHIP_CASE_MISMATCH")
    return {k: expected[k] for k in ("case_id", "scenario", "evidence_class", "tier", "disposition", "physical_status")}


def validate_b08_membership_cases(candidates):
    require(type(candidates) is list, "B08_MEMBERSHIP_CASE_INVENTORY")
    keys = ["B08-"+row[1] for row in _B08_MEMBERSHIP_CASES]
    found = {}
    for candidate in candidates:
        require(type(candidate) is dict and type(candidate.get("case_id")) is str, "B08_MEMBERSHIP_CASE_INVENTORY")
        key = candidate["case_id"]
        require(key in keys and key not in found, "B08_MEMBERSHIP_CASE_INVENTORY")
        found[key] = candidate
    require(set(found) == set(keys), "B08_MEMBERSHIP_CASE_INVENTORY")
    return [validate_b08_membership_case(found[key]) for key in keys]


# C1b.2a-V2b.2b.4b.4: Project constraint rejection specifications.
_B08_PROJECT_CASES = (
    (111, "PROJECT-PK", "PRIMARY_KEY", "pk_projects", "id", None, None, 51, 384, "0001_v2_production_baseline.py", None),
    (112, "PROJECT-NUMBER-UNIQUE", "UNIQUE_CONSTRAINT", "uq_projects_number", "number", None, None, 53, 385, "0001_v2_production_baseline.py", None),
    (113, "PROJECT-MANAGER-CONTACT-FK", "FOREIGN_KEY", "fk_projects_project_manager_contact_id_business_contacts", "project_manager_contact_id", "business_contacts.id", None, 58, 383, "0001_v2_production_baseline.py", None),
    (114, "PROJECT-OVERRIDE-CONTACT-FK", "FOREIGN_KEY", "fk_projects_operational_responsible_override_contact_id_business_contacts", "operational_responsible_override_contact_id", "business_contacts.id", None, 61, 340, "0010_operational_responsibility_context.py", 73),
    (115, "PROJECT-CO-MANAGERS-VERSION", "CHECK", "ck_projects_co_managers_version_positive", "co_managers_version", None, "co_managers_version >= 1", 41, 43, "0007_project_co_managers.py", 36),
    (116, "PROJECT-OVERRIDE-VERSION", "CHECK", "ck_projects_ck_projects_operational_responsible_override_version_positive", "operational_responsible_override_version", None, "operational_responsible_override_version >= 1", 45, 112, "0010_operational_responsibility_context.py", 95),
)
_B08_PROJECT_MIGRATIONS = {
    "0001_v2_production_baseline.py": "3c025e52863cb28c0a3f232f39f4ede4c12f0953",
    "0007_project_co_managers.py": "11c390d673f063da1217e6ee3aeca1dde7b7c7da",
    "0010_operational_responsibility_context.py": "f581840a9f85a06d89b690f5ccc431640bbf4b1e",
}


def b08_project_case_specification():
    result = []
    for ns, suffix, category, name, column, target, predicate, line, migration_line, migration, sqlite_line in _B08_PROJECT_CASES:
        source = dict(orm=dict(file="app/infrastructure/sql/models.py",
            blob="a0ec48d43d74cce84fa833df58d25e1f326d6dc3", line=line),
            naming=dict(file="app/infrastructure/sql/base.py",
                blob="ca47b1c1702451b7518129860f41aaabd086f772", line=10),
            migration=dict(file="migrations/versions/"+migration,
                blob=_B08_PROJECT_MIGRATIONS[migration], line=migration_line))
        if sqlite_line is not None:
            source["migration"]["sqlite_line"] = sqlite_line
        if ns == 114:
            source["migration"].update(mssql_helper_line=83, sqlite_inline_reference=True,
                                       sqlite_declares_constraint_name=False)
        if target:
            source["target"] = dict(file="app/infrastructure/sql/business_contact_models.py",
                blob="f9850b9dd6a9611d391c8a0fcf8ded72304fbe95", line=46)
        # F01 NS116 source authority begin
        if ns == 116:
            orm_name = "ck_projects_operational_responsible_override_version_positive"
            source["orm"]["constraint_name"] = orm_name
            source["naming"]["convention_line"] = 13
            source["migration"].update(source_constant_name=orm_name,
                sqlite_inline_constraint_name=orm_name, mssql_rendered_constraint_name=name,
                mssql_name_finalized=False, mssql_rendering_authority="OFFLINE_MIGRATION_DDL",
                environment=dict(file="migrations/env.py",
                    blob="a06a207535a58bf0fbc990e3b6157562685017aa", line=23))
        # F01 NS116 source authority end
        constraint = dict(model="Project", table="projects", category=category, name=name,
            columns=[column], target=target, predicate=predicate, source=source)
        result.append(dict(case_id="B08-"+suffix, scenario="B08", namespace=ns,
            sequence=["S", "REJECT", "ROLLBACK", "V"], obligation_source="RUNBOOK_B08",
            evidence_class="SCHEMA_COMPATIBLE_SYNTHETIC", tier=None, disposition="BLOCKED",
            physical_status="NOT_RUN", reason="B08_CASE_TO_TIER_AUTHORITY_UNSPECIFIED",
            blocked_by=list(_B08_UNIQUE_BLOCKERS), constraint=constraint))
    return result


def _b08_project_values(ns, slot, **updates):
    require(type(ns) is int and 111 <= ns <= 116 and type(slot) is int and slot in (1, 9),
            "B08_PROJECT_NAMESPACE")
    prefix = f"Q869-B{ns:03d}"
    stamp = "2030-01-01T00:00:00Z"
    return dict(dict(id=_b08_core_uuid(ns, slot), erp_external_id=None,
        number=f"{prefix}-P{slot}", name=f"{prefix}-project{slot}", client=None,
        project_manager_external_id=None, project_manager_name=None, project_manager_contact_id=None,
        operational_responsible_override_contact_id=None, operational_responsible_override_version=1,
        co_managers_version=1, status="active", created_at=stamp, updated_at=stamp), **updates)


def _b08_project_history(ns):
    methods = [("test_r1a_07_actual_orm_metadata_inventory", "ORM_METADATA_PK_FK_UNIQUE_FILTERS", "ORM_METADATA")]
    if ns in (113, 114):
        methods.extend([("test_r1a_02_f01_nullable_and_owned_graph_edges", "OFFLINE_NULLABLE_OWNERSHIP", "OFFLINE"),
            ("test_r1a_10_composite_and_logical_parent_views", "OFFLINE_COMPOSITE_PHYSICAL_LOGICAL_REFERENCE_VIEWS", "OFFLINE")])
    return [dict(file="tests/test_869_sqlserver_qualification_safety.py",
        source_blob="c0395cbdb18a5d3482bd8cf0ae1eb09960fd09ad", test_class="QualificationSafetyTests",
        test_method=method, scope=scope, correspondence="ANALOGOUS_BEHAVIOR_ONLY", exact_case_executed=False,
        execution=dict(source_head="d4d56110197560ec43e83a346c742a1b8023a0d3",
            workflow_number=3315, run_id=46962821284, job_id=143755474855,
            attempt=1, outcome="PASS", environment=environment)) for method, scope, environment in methods]


def compile_b08_project_case(case_id):
    require(type(case_id) is str, "B08_PROJECT_CASE_IDENTITY")
    spec = next((r for r in b08_project_case_specification() if r["case_id"] == case_id), None)
    require(spec is not None, "B08_PROJECT_CASE_IDENTITY")
    ns, constraint = spec["namespace"], spec["constraint"]
    model, category = "Project", constraint["category"]
    column = constraint["columns"][0]
    pk = category == "PRIMARY_KEY"
    fk = category == "FOREIGN_KEY"
    unique = category == "UNIQUE_CONSTRAINT"
    uid = lambda slot: _b08_core_uuid(ns, slot)
    anchor = _b08_project_values(ns, 1)
    attempted = _b08_project_values(ns, 1 if pk else 9)
    rows, references, missing, unique_anchor = [], [], None, None
    fk_columns = ("project_manager_contact_id", "operational_responsible_override_contact_id")
    versions = ("co_managers_version", "operational_responsible_override_version")
    controls = dict(valid_primary_keys=[], required_references=[], permitted_null={c: None for c in fk_columns},
        version=None, number_uniqueness=None, competing_versions={c: 1 for c in versions if category != "CHECK" or c != column},
        logical_manager_identity_is_not_fk=True)
    if pk:
        attempted["number"] = f"Q869-B{ns:03d}-attempt"
        attempted["name"] = f"Q869-B{ns:03d}-attempt"
    elif unique:
        attempted["number"] = anchor["number"]
    elif fk:
        for col, slot in zip(fk_columns, (11, 12)):
            parent = _b_identity_row("BusinessContact", _b08_core_values(ns, "BusinessContact", slot))
            rows.append(parent)
            anchor[col] = uid(slot)
            attempted[col] = uid(19) if col == column else uid(slot)
            references.append(_b_identity_reference(col, parent))
            controls["required_references"].append(dict(column=col, target="business_contacts.id",
                value=uid(slot), target_valid_required=True))
        missing = dict(column=column, target="business_contacts.id", value=uid(19),
            absence_required=True, independent_before_attempt=True, independent_after_rollback=True,
            no_namespace_inference=True)
    else:
        attempted[column] = 0
        controls["version"] = dict(column=column, valid=1, invalid=0, equivalent_false=[-1],
            null=dict(value=None, predicate_expected="UNKNOWN", column_nullable=False,
                obligation="DISTINCT_NOT_NULL", standalone_case=False), actual_execution=False)
    row = _b_identity_row(model, anchor, references)
    rows.append(row)
    if unique:
        unique_anchor = row["identity"]
    controls["number_uniqueness"] = dict(name="uq_projects_number", category="UNIQUE_CONSTRAINT",
        columns=["number"], predicate=None, deployed_comparison_verified=False,
        hypothetical_key=dict(number=attempted["number"]), conflicting_anchor=unique_anchor,
        independent_comparison_required=True)
    graph, order, collisions = reconcile_managed_graph(rows)
    require(not collisions, "B08_PROJECT_MULTIPLICITY")

    def lookup(kind, identity):
        key = row_key(dict(model=kind, key={MODELS[kind][1][0]: identity}))
        require(key in graph, "UNOWNED_REFERENCE")
        return graph[key][1]

    for kind, raw, _ in graph.values():
        validate_model_profile(kind, raw, lookup, scenarios=("B08",))
    starting = dict(rows=[graph[k][2] for k in order], resource_multiplicity=[],
        setup_order=[graph[k][2]["identity"] for k in order],
        cleanup_order=[graph[k][2]["identity"] for k in reversed(order)])
    starting["state_digest"] = digest(starting)
    controls["valid_primary_keys"] = [r["identity"] for r in starting["rows"]]
    normalize_managed_values(model, attempted)
    ordinary = dict(attempted)
    if category == "CHECK":
        ordinary[column] = 1
    validate_model_profile(model, ordinary, lookup, scenarios=("B08",))
    require(all(ordinary[c] == 1 for c in versions), "B08_PROJECT_VERSION_SCOPE")
    identity = derived_identity(model, attempted)
    require((row_key(identity) in graph) == pk, "B08_PROJECT_PK_SCOPE")
    keys = derived_alternate_keys(model, attempted)
    matching = [row["identity"] for kind, _, row in graph.values() if kind == model and
                any(key in row["alternate_keys"] for key in keys)]
    require(matching == ([unique_anchor] if unique else []), "B08_PROJECT_ALTERNATE_SCOPE")
    valid_attempt_references = []
    for col, (parent, target_column, kind) in relationship_targets(model).items():
        if attempted[col] is None:
            continue
        require(kind == "PHYSICAL", "B08_PROJECT_REFERENCE")
        parent_identity = dict(model=parent, key={target_column: attempted[col]})
        if missing and col == missing["column"]:
            require(row_key(parent_identity) not in graph, "B08_PROJECT_MISSING_TARGET")
        else:
            lookup(parent, attempted[col])
            valid_attempt_references.append(dict(column=col, target_column=target_column,
                kind=kind, identity=parent_identity, independent_validity_required=True))
    primary = identity["key"]
    mutation = dict(kind="HYPOTHETICAL_INSERT_DESCRIPTION_ONLY", model=model, values=attempted,
        complete_values=True, intended_constraint=constraint["name"], attempted_primary_key=primary,
        primary_key_columns=list(MODELS[model][1]), conflicting_primary_key=primary if pk else None,
        missing_target=missing, valid_attempt_references=valid_attempt_references,
        conflicting_unique_anchor=unique_anchor, attempts_per_transaction=1, owned=False,
        executable=False, grant=None, actual_execution=False)
    expectation = dict(expected_constraint_category=category, intended_constraint=constraint["name"],
        isolation_required=True, independently_isolated_in_reviewed_slice=True,
        pre_attempt_verification=dict(deployed_comparison_and_constraint_binding_required=True,
            competing_constraints_valid_required=True, fixture_anchor_ownership_required=pk,
            unique_anchor_ownership_required=unique_anchor is not None,
            attempted_primary_key_absence_required=not pk, missing_target_absence_required=missing is not None,
            valid_attempt_references_independently_verified_required=bool(valid_attempt_references),
            no_namespace_inference=True),
        mssql_rejection_required=True, actual_engine_constraint_identity_required=True,
        wrong_constraint_or_unexpected_success="STOP_AND_ROLLBACK",
        engine_result=None, error_number=None, error_message=None, transaction_result=None,
        commit_allowed=False, rollback_required=True, actual_rollback_verified=False,
        independent_absence_required=not pk, absent_attempted_primary_key=None if pk else primary,
        independent_anchor_unchanged_required=pk, conflicting_primary_key=primary if pk else None,
        independent_unique_anchor_unchanged_required=unique_anchor is not None, conflicting_unique_anchor=unique_anchor,
        independent_starting_rows_unchanged_required=True,
        preserved_starting_row_digests=[r["expected_row_digest"] for r in starting["rows"]],
        independent_nonfixture_preservation_required=True, nonfixture_scope="ALL_AFFECTED_ROWS_AND_REFERENCES",
        independent_verification=dict(after_transaction_rollback=True, separate_observation=True,
            target_table=constraint["table"], attempted_primary_key_absent=not pk,
            conflicting_anchor_present_and_unchanged=pk, unique_anchor_present_and_unchanged=unique_anchor is not None,
            valid_attempt_references_unchanged_required=bool(valid_attempt_references),
            no_additional_attempted_effects=True, complete_conflict_and_incoming_reference_scope_required=True,
            nonfixture_primary_keys_and_row_digests_unchanged=True, no_nonfixture_mutation_or_claim=True,
            verify_before_owned_cleanup=True, cleanup_and_recovery_disposition_must_be_verified=True),
        actual_preservation_verified=False, automatic_retry=False, fallback=False, destructive_recovery=False,
        constraint_disabling_allowed=False, uncertain_disposition="STOP_RETAIN_RECOVERY_OBLIGATIONS",
        physical_ownership=False, deployed_constraint_binding_verified=False, operational_authority=False,
        resource_multiplicity=[])
    # F01 NS116 deployed binding begin
    if ns == 116:
        expectation["pre_attempt_verification"]["exact_deployed_constraint"] = dict(
            dialect="mssql", table=constraint["table"], name=constraint["name"],
            columns=constraint["columns"], predicate=constraint["predicate"],
            independent_verification_required=True, verified=False,
            mismatch_or_unknown="STOP_RETAIN_RECOVERY_OBLIGATIONS")
    # F01 NS116 deployed binding end
    inputs = dict(controls=controls, hypothetical_mutation=mutation)
    return json.loads(canonical(dict(spec, fixture=None, managed_slice=starting,
        observations=dict(inputs=inputs, input_digest=digest(inputs), expectation=expectation,
            expectation_digest=digest(expectation), evidence_references=_b08_project_history(ns)))))


def validate_b08_project_case(candidate):
    require(type(candidate) is dict and type(candidate.get("case_id")) is str, "B08_PROJECT_CASE_IDENTITY")
    expected = compile_b08_project_case(candidate["case_id"])
    require(canonical(candidate) == canonical(expected), "B08_PROJECT_CASE_MISMATCH")
    return {k: expected[k] for k in ("case_id", "scenario", "evidence_class", "tier", "disposition", "physical_status")}


def validate_b08_project_cases(candidates):
    require(type(candidates) is list, "B08_PROJECT_CASE_INVENTORY")
    keys = ["B08-"+row[1] for row in _B08_PROJECT_CASES]
    found = {}
    for candidate in candidates:
        require(type(candidate) is dict and type(candidate.get("case_id")) is str, "B08_PROJECT_CASE_INVENTORY")
        key = candidate["case_id"]
        require(key in keys and key not in found, "B08_PROJECT_CASE_INVENTORY")
        found[key] = candidate
    require(set(found) == set(keys), "B08_PROJECT_CASE_INVENTORY")
    return [validate_b08_project_case(found[key]) for key in keys]

# C1b.2a-V2b.2b.4b.5: ProjectCoManager constraint rejection specifications.
_B08_CO_MANAGER_CASES = (
    (117, "CO-MANAGER-COMPOSITE-PK", "PRIMARY_KEY", "pk_project_co_managers", ("project_id", "business_contact_id"), None, 34, 81),
    (118, "CO-MANAGER-PROJECT-FK", "FOREIGN_KEY", "fk_project_co_managers_project_id_projects", ("project_id",), "projects.id", 34, 64),
    (119, "CO-MANAGER-CONTACT-FK", "FOREIGN_KEY", "fk_project_co_managers_business_contact_id_business_contacts", ("business_contact_id",), "business_contacts.id", 39, 69),
    (120, "CO-MANAGER-CREATOR-FK", "FOREIGN_KEY", "fk_project_co_managers_created_by_user_id_app_users", ("created_by_user_id",), "app_users.id", 49, 76),
)
_B08_CO_MANAGER_PARENTS = (
    ("project_id", "Project", "projects.id", "models.py", "a0ec48d43d74cce84fa833df58d25e1f326d6dc3", 51),
    ("business_contact_id", "BusinessContact", "business_contacts.id", "business_contact_models.py", "f9850b9dd6a9611d391c8a0fcf8ded72304fbe95", 46),
    ("created_by_user_id", "AppUser", "app_users.id", "identity_models.py", "cfc18df8ea121e832e7156351b2bf423ca3d0c33", 66),
)


def b08_co_manager_case_specification():
    result = []
    for ns, suffix, category, name, columns, target, line, migration_line in _B08_CO_MANAGER_CASES:
        source = dict(orm=dict(file="app/infrastructure/sql/project_manager_models.py",
            blob="09b1cbc9ba2a7ef4062c53800e43649591b643e3", line=line),
            naming=dict(file="app/infrastructure/sql/base.py", blob="ca47b1c1702451b7518129860f41aaabd086f772", line=10),
            migration=dict(file="migrations/versions/0007_project_co_managers.py",
                blob="11c390d673f063da1217e6ee3aeca1dde7b7c7da", line=migration_line,
                mssql_name_finalized=True, mssql_rendered_constraint_name=name,
                mssql_rendering_authority="OFFLINE_MIGRATION_DDL",
                environment=dict(file="migrations/env.py", blob="a06a207535a58bf0fbc990e3b6157562685017aa", line=23)))
        if target:
            _, _, _, file, blob, target_line = next(p for p in _B08_CO_MANAGER_PARENTS if p[2] == target)
            source["target"] = dict(file="app/infrastructure/sql/"+file, blob=blob, line=target_line)
        result.append(dict(case_id="B08-"+suffix, scenario="B08", namespace=ns,
            sequence=["S", "REJECT", "ROLLBACK", "V"], obligation_source="RUNBOOK_B08",
            evidence_class="SCHEMA_COMPATIBLE_SYNTHETIC", tier=None, disposition="BLOCKED",
            physical_status="NOT_RUN", reason="B08_CASE_TO_TIER_AUTHORITY_UNSPECIFIED",
            blocked_by=list(_B08_UNIQUE_BLOCKERS), constraint=dict(model="ProjectCoManager",
                table="project_co_managers", category=category, name=name, columns=list(columns),
                target=target, predicate=None, source=source)))
    return result


def _b08_co_manager_project(ns, slot):
    require(type(ns) is int and 117 <= ns <= 120 and type(slot) is int and slot in (1, 4),
            "B08_CO_MANAGER_NAMESPACE")
    prefix = f"Q869-B{ns:03d}"
    stamp = "2030-01-01T00:00:00Z"
    return dict(id=_b08_core_uuid(ns, slot), erp_external_id=None,
        number=f"{prefix}-P{slot}", name=f"{prefix}-project{slot}", client=None,
        project_manager_external_id=None, project_manager_name=None, project_manager_contact_id=None,
        operational_responsible_override_contact_id=None, operational_responsible_override_version=1,
        co_managers_version=1, status="active", created_at=stamp, updated_at=stamp)


def _b08_co_manager_history():
    methods = (("test_r1a_07_actual_orm_metadata_inventory", "ORM_METADATA_PK_FK_UNIQUE_FILTERS", "ORM_METADATA"),
        ("test_r1a_02_f01_nullable_and_owned_graph_edges", "OFFLINE_NULLABLE_OWNERSHIP", "OFFLINE"),
        ("test_r1a_10_composite_and_logical_parent_views", "OFFLINE_COMPOSITE_PHYSICAL_LOGICAL_REFERENCE_VIEWS", "OFFLINE"))
    return [dict(file="tests/test_869_sqlserver_qualification_safety.py",
        source_blob="874c955132c90b3a8e19e466d40257000ae0ed47", test_class="QualificationSafetyTests",
        test_method=method, scope=scope, correspondence="ANALOGOUS_BEHAVIOR_ONLY", exact_case_executed=False,
        execution=dict(source_head="52f2c15cc93729e73ce4cb6fbfe4097e1d7f7025", workflow_number=3319,
            run_id=46978489354, job_id=143812740273, attempt=1, outcome="PASS", environment=environment))
        for method, scope, environment in methods]


def compile_b08_co_manager_case(case_id):
    require(type(case_id) is str, "B08_CO_MANAGER_CASE_IDENTITY")
    spec = next((r for r in b08_co_manager_case_specification() if r["case_id"] == case_id), None)
    require(spec is not None, "B08_CO_MANAGER_CASE_IDENTITY")
    ns, constraint = spec["namespace"], spec["constraint"]
    model, category = constraint["model"], constraint["category"]
    pk = category == "PRIMARY_KEY"
    uid = lambda slot: _b08_core_uuid(ns, slot)
    rows = [_bmp_row("Project", _b08_co_manager_project(ns, 1)),
        _bmp_row("BusinessContact", _b08_core_values(ns, "BusinessContact", 2)),
        _bmp_row("AppUser", _b08_core_values(ns, "AppUser", 3))]
    if ns in (117, 120):
        rows.append(_bmp_row("Project", _b08_co_manager_project(ns, 4)))
    if pk:
        rows.append(_bmp_row("BusinessContact", _b08_core_values(ns, "BusinessContact", 5)))
    parents = {row["values"]["id"]: row for row in rows}
    stamp = "2030-01-01T00:00:00Z"
    anchor = dict(project_id=uid(1), business_contact_id=uid(2), created_at=stamp, created_by_user_id=uid(3))
    valid_links = [anchor]
    if pk:
        valid_links.extend([dict(anchor, project_id=uid(4)), dict(anchor, business_contact_id=uid(5))])
    for values in valid_links:
        references = [_b_identity_reference(col, parents[values[col]]) for col, *_ in _B08_CO_MANAGER_PARENTS]
        rows.append(_bmp_row(model, values, references))
    attempted = dict(anchor)
    missing = None
    if not pk:
        column = constraint["columns"][0]
        attempted[column] = uid(9)
        if ns == 120:
            attempted["project_id"] = uid(4)
        missing = dict(column=column, target=constraint["target"], value=uid(9), absence_required=True,
            independent_before_attempt=True, independent_after_rollback=True, no_namespace_inference=True)
    graph, order, collisions = reconcile_managed_graph(rows)
    require(not collisions, "B08_CO_MANAGER_MULTIPLICITY")

    def lookup(kind, identity):
        key = row_key(dict(model=kind, key={MODELS[kind][1][0]: identity}))
        require(key in graph, "UNOWNED_REFERENCE")
        return graph[key][1]

    for kind, raw, _ in graph.values():
        validate_model_profile(kind, raw, lookup, scenarios=("B08",))
    starting = dict(rows=[graph[k][2] for k in order], resource_multiplicity=[],
        setup_order=[graph[k][2]["identity"] for k in order],
        cleanup_order=[graph[k][2]["identity"] for k in reversed(order)])
    starting["state_digest"] = digest(starting)
    normalize_managed_values(model, attempted)
    validate_model_profile(model, attempted, lookup, scenarios=("B08",))
    identity = derived_identity(model, attempted)
    require((row_key(identity) in graph) == pk, "B08_CO_MANAGER_PK_SCOPE")
    require(not derived_alternate_keys(model, attempted) and not derived_collision_keys(model, attempted),
            "B08_CO_MANAGER_ALTERNATE_SCOPE")
    valid_attempt_references = []
    for col, (parent, target_column, kind) in relationship_targets(model).items():
        require(kind == "PHYSICAL", "B08_CO_MANAGER_REFERENCE")
        parent_identity = dict(model=parent, key={target_column: attempted[col]})
        if missing and col == missing["column"]:
            require(row_key(parent_identity) not in graph, "B08_CO_MANAGER_MISSING_TARGET")
        else:
            lookup(parent, attempted[col])
            valid_attempt_references.append(dict(column=col, target_column=target_column,
                kind=kind, identity=parent_identity, independent_validity_required=True))
    primary = identity["key"]
    columns = list(MODELS[model][1])
    require(columns == ["project_id", "business_contact_id"], "B08_CO_MANAGER_PK_ORDER")
    controls = dict(valid_primary_keys=starting["setup_order"], required_references=valid_attempt_references,
        ordered_composite_primary_key=columns, individual_component_unique=False,
        sharing_one_component_valid_keys=[derived_identity(model, v)["key"] for v in valid_links[1:]],
        contact_project_index=dict(name="ix_project_co_managers_contact_project",
            columns=["business_contact_id", "project_id"], unique=False, constraint_authority=False),
        creator_independent_identity_required=True, nullable_columns=[],
        independent_collision_and_comparison_required=True, deployed_comparison_verified=False)
    mutation = dict(kind="HYPOTHETICAL_INSERT_DESCRIPTION_ONLY", model=model, values=attempted,
        complete_values=True, intended_constraint=constraint["name"], attempted_primary_key=primary,
        primary_key_columns=columns, ordered_primary_key_values=[primary[c] for c in columns],
        conflicting_primary_key=primary if pk else None, missing_target=missing,
        valid_attempt_references=valid_attempt_references, conflicting_unique_anchor=None,
        attempts_per_transaction=1, owned=False, executable=False, grant=None, actual_execution=False)
    expectation = dict(expected_constraint_category=category, intended_constraint=constraint["name"],
        isolation_required=True, independently_isolated_in_reviewed_slice=True,
        pre_attempt_verification=dict(deployed_comparison_and_constraint_binding_required=True,
            competing_constraints_valid_required=True, fixture_anchor_ownership_required=pk,
            unique_anchor_ownership_required=False, attempted_primary_key_absence_required=not pk,
            missing_target_absence_required=missing is not None,
            valid_attempt_references_independently_verified_required=True, no_namespace_inference=True,
            exact_deployed_constraint=dict(dialect="mssql", table=constraint["table"], name=constraint["name"],
                columns=constraint["columns"], target=constraint["target"], predicate=None,
                independent_verification_required=True, verified=False,
                mismatch_or_unknown="STOP_RETAIN_RECOVERY_OBLIGATIONS")),
        mssql_rejection_required=True, actual_engine_constraint_identity_required=True,
        wrong_constraint_or_unexpected_success="STOP_AND_ROLLBACK",
        engine_result=None, error_number=None, error_message=None, transaction_result=None,
        commit_allowed=False, rollback_required=True, actual_rollback_verified=False,
        independent_absence_required=not pk, absent_attempted_primary_key=None if pk else primary,
        independent_anchor_unchanged_required=pk, conflicting_primary_key=primary if pk else None,
        independent_unique_anchor_unchanged_required=False, conflicting_unique_anchor=None,
        independent_starting_rows_unchanged_required=True,
        preserved_starting_row_digests=[r["expected_row_digest"] for r in starting["rows"]],
        independent_nonfixture_preservation_required=True, nonfixture_scope="ALL_AFFECTED_ROWS_AND_REFERENCES",
        independent_verification=dict(after_transaction_rollback=True, separate_observation=True,
            target_table=constraint["table"], attempted_primary_key_absent=not pk,
            conflicting_anchor_present_and_unchanged=pk, unique_anchor_present_and_unchanged=False,
            valid_attempt_references_unchanged_required=True, no_additional_attempted_effects=True,
            complete_conflict_and_incoming_reference_scope_required=True,
            nonfixture_primary_keys_and_row_digests_unchanged=True, no_nonfixture_mutation_or_claim=True,
            verify_before_owned_cleanup=True, cleanup_and_recovery_disposition_must_be_verified=True),
        actual_preservation_verified=False, automatic_retry=False, fallback=False, destructive_recovery=False,
        constraint_disabling_allowed=False, uncertain_disposition="STOP_RETAIN_RECOVERY_OBLIGATIONS",
        physical_ownership=False, deployed_constraint_binding_verified=False, operational_authority=False,
        resource_multiplicity=[])
    inputs = dict(controls=controls, hypothetical_mutation=mutation)
    return json.loads(canonical(dict(spec, fixture=None, managed_slice=starting,
        observations=dict(inputs=inputs, input_digest=digest(inputs), expectation=expectation,
            expectation_digest=digest(expectation), evidence_references=_b08_co_manager_history()))))


def validate_b08_co_manager_case(candidate):
    require(type(candidate) is dict and type(candidate.get("case_id")) is str, "B08_CO_MANAGER_CASE_IDENTITY")
    expected = compile_b08_co_manager_case(candidate["case_id"])
    require(canonical(candidate) == canonical(expected), "B08_CO_MANAGER_CASE_MISMATCH")
    return {k: expected[k] for k in ("case_id", "scenario", "evidence_class", "tier", "disposition", "physical_status")}


def validate_b08_co_manager_cases(candidates):
    require(type(candidates) is list, "B08_CO_MANAGER_CASE_INVENTORY")
    keys = ["B08-"+row[1] for row in _B08_CO_MANAGER_CASES]
    found = {}
    for candidate in candidates:
        require(type(candidate) is dict and type(candidate.get("case_id")) is str, "B08_CO_MANAGER_CASE_INVENTORY")
        key = candidate["case_id"]
        require(key in keys and key not in found, "B08_CO_MANAGER_CASE_INVENTORY")
        found[key] = candidate
    require(set(found) == set(keys), "B08_CO_MANAGER_CASE_INVENTORY")
    return [validate_b08_co_manager_case(found[key]) for key in keys]

# C1b.2a-V2b.2b.4c.1: TaskCatalogEntry constraint-rejection specifications.
_B08_TASK_CASES = (
    (121, "TASK-CATALOG-PK", "PRIMARY_KEY", "pk_task_catalog_items", ("id",), None, None, 101, 471),
    (122, "TASK-CATALOG-PROJECT-CODE", "UNIQUE_CONSTRAINT", "uq_task_catalog_items_project_code", ("project_number", "task_code"), None, None, 80, 472),
    (123, "TASK-CATALOG-ERP-TASK-ID", "UNIQUE_INDEX", "ux_task_catalog_items_erp_task_id_not_null", ("erp_task_id",), None, "erp_task_id IS NOT NULL", 92, 487),
    (124, "TASK-CATALOG-OPERATIONAL-CONTACT-FK", "FOREIGN_KEY", "fk_task_catalog_items_operational_responsible_contact_id_business_contacts", ("operational_responsible_contact_id",), "business_contacts.id", None, 117, 470),
    (125, "TASK-CATALOG-COORDINATOR-CONTACT-FK", "FOREIGN_KEY", "fk_task_catalog_items_coordinator_contact_id_business_contacts", ("coordinator_contact_id",), "business_contacts.id", None, 120, 469),
    (126, "TASK-CATALOG-PREFERRED-RESOURCE-FK", "FOREIGN_KEY", "fk_task_catalog_items_preferred_resource_id_resources", ("preferred_resource_id",), "resources.id", None, 149, 71),
    (127, "TASK-CATALOG-PREFERRED-RESOURCE-VERSION", "CHECK", "ck_task_catalog_items_preferred_resource_version_positive", ("preferred_resource_version",), None, "preferred_resource_version >= 1", 76, 78),
)
_B08_TASK_MODEL_BLOB = "a0ec48d43d74cce84fa833df58d25e1f326d6dc3"
_B08_TASK_BASELINE = "migrations/versions/0001_v2_production_baseline.py"
_B08_TASK_PREFERRED = "migrations/versions/0017_task_preferred_resource.py"
_B08_TASK_BASELINE_BLOB = "3c025e52863cb28c0a3f232f39f4ede4c12f0953"
_B08_TASK_PREFERRED_BLOB = "e0a994d7905dc0a8bbadf61a6b54eee423bb1e7b"


def _b08_task_uuid(namespace, slot):
    require(type(namespace) is int and 121 <= namespace <= 127 and
            type(slot) is int and 1 <= slot <= 999999999, "B08_TASK_NAMESPACE")
    return uuid_text(f"8694b000-0000-4000-8000-{namespace:03d}{slot:09d}")


def b08_task_case_specification():
    result = []
    for ns, suffix, category, name, columns, target, predicate, line, ml in _B08_TASK_CASES:
        preferred = ns >= 126
        gated = ns == 123
        source = dict(orm=dict(file="app/infrastructure/sql/models.py", blob=_B08_TASK_MODEL_BLOB, line=line),
            naming=dict(file="app/infrastructure/sql/base.py", blob="ca47b1c1702451b7518129860f41aaabd086f772", line=10),
            migration=dict(file=_B08_TASK_PREFERRED if preferred else _B08_TASK_BASELINE,
                blob=_B08_TASK_PREFERRED_BLOB if preferred else _B08_TASK_BASELINE_BLOB, line=ml,
                mssql_name_finalized=ns not in (122, 123), mssql_rendered_constraint_name=name,
                mssql_rendering_authority="OFFLINE_MIGRATION_DDL", environment=dict(file="migrations/env.py",
                    blob="a06a207535a58bf0fbc990e3b6157562685017aa", line=23)),
            row_shape=[dict(file=_B08_TASK_BASELINE, blob=_B08_TASK_BASELINE_BLOB, line=437),
                dict(file="migrations/versions/0016_task_erp_budget_freshness.py", blob="9a4e279e84bb0055e04befb5fc75e7dd9b93973f", line=19),
                dict(file=_B08_TASK_PREFERRED, blob=_B08_TASK_PREFERRED_BLOB, line=57)],
            logical_targets=dict(project_number=dict(model="Project", target_column="number", kind="LOGICAL",
                file="app/infrastructure/sql/models.py", blob=_B08_TASK_MODEL_BLOB, line=53),
                resource_class_code=dict(model="ResourceClassConfig", target_column="code", kind="LOGICAL",
                    file="app/infrastructure/sql/resource_class_models.py", blob="17c94f458f3e8a3e8722de41f1ba500789e0b86b", line=34)))
        if target:
            contact = ns in (124, 125)
            source["target"] = dict(file="app/infrastructure/sql/"+("business_contact_models.py" if contact else "models.py"),
                blob="f9850b9dd6a9611d391c8a0fcf8ded72304fbe95" if contact else _B08_TASK_MODEL_BLOB,
                line=46 if contact else 268)
        constraint = dict(model="TaskCatalogEntry", table="task_catalog_items", category=category,
            name=name, columns=list(columns), target=target, predicate=predicate, source=source)
        if gated:
            constraint.update(unique=True, sqlite_where=predicate, mssql_where=predicate,
                null_rule="FILTERED_MULTIPLE_NULLS")
        result.append(dict(case_id="B08-"+suffix, scenario="B08", namespace=ns,
            sequence=["S", "REJECT", "ROLLBACK", "V"], obligation_source="RUNBOOK_B08",
            evidence_class="PROFILE_GATED" if gated else "SCHEMA_COMPATIBLE_SYNTHETIC",
            tier=None, disposition="BLOCKED", physical_status="NOT_RUN", reason="B08_CASE_TO_TIER_AUTHORITY_UNSPECIFIED",
            blocked_by=list(_B08_UNIQUE_BLOCKERS)+(["TASK_ERP_TASK_ID_RESTRICTED", "ERP_LINKED_TASK_PROFILE_UNSUPPORTED"] if gated else []),
            constraint=constraint))
    return result


def _b08_task_history():
    return [dict(file="tests/test_869_sqlserver_qualification_safety.py", source_blob="ef82ffe18573c26c52859eda39c11152c393d022",
        test_class="QualificationSafetyTests", test_method=method, scope=scope,
        correspondence="ANALOGOUS_BEHAVIOR_ONLY", exact_case_executed=False,
        execution=dict(source_head="47f5b3e6f7d30be49645c5bf3453eb063908f860", workflow_number=3322,
            run_id=47137948977, job_id=144365272515, attempt=1, outcome="PASS", environment=environment))
        for method, scope, environment in (
            ("test_r1a_07_actual_orm_metadata_inventory", "ORM_METADATA_PK_FK_UNIQUE_FILTERS", "ORM_METADATA"),
            ("test_c1a_task_catalogue_full_plan", "OFFLINE_TASK_PROFILE_AND_OWNED_GRAPH", "OFFLINE"),
            ("test_r1a_10_composite_and_logical_parent_views", "OFFLINE_PHYSICAL_LOGICAL_REFERENCE_VIEWS", "OFFLINE"))]


def _b08_task_values(ns, model, slot, **updates):
    uid = _b08_task_uuid(ns, slot)
    prefix = f"Q869-B{ns:03d}"
    stamp = "2030-01-01T00:00:00Z"
    times = dict(created_at=stamp, updated_at=stamp)
    if model == "Project":
        raw = dict(times, id=uid, number=f"{prefix}-P{slot}", name=f"{prefix}-project{slot}",
            erp_external_id=None, client=None, project_manager_external_id=None, project_manager_name=None,
            project_manager_contact_id=None, operational_responsible_override_contact_id=None,
            operational_responsible_override_version=1, co_managers_version=1, status="active")
    elif model == "ResourceClassConfig":
        raw = dict(times, code=f"{prefix}-C{slot}", label=f"{prefix}-class{slot}",
            average_hourly_cost_cad="25.0000", active=True, version=1)
    elif model == "BusinessContact":
        raw = dict(times, id=uid, display_name=f"{prefix}-contact{slot}", email=None, phone=None,
            active=True, source="LOCAL", external_system=None, external_entity=None, external_id=None, version=1)
    elif model == "Resource":
        raw = dict(times, id=uid, name=f"{prefix}-resource{slot}", external_id=None, email=None,
            residence_city=None, coordinator_contact_id=None, resource_class=f"{prefix}-C2", competencies=None,
            note=None, active=True, erp_status=None, erp_active=True, erp_department_description=None,
            erp_department_code=None, erp_employee_class=None, erp_supervisor_external_id=None, erp_phone=None,
            erp_branch_code=None, erp_contact_id=None, sort_order=0)
    else:
        require(model == "TaskCatalogEntry", "B08_TASK_MODEL")
        raw = dict(times, id=uid, project_number=f"{prefix}-P1", task_code=f"{prefix}-T{slot}",
            label=f"{prefix}-task{slot}", status="Actif", active=True, billing_rule=None, allocation_rule=None,
            completion_percent=None, erp_created_at=None, branch=None, approver_name=None,
            operational_responsible_contact_id=_b08_task_uuid(ns, 3), coordinator_contact_id=_b08_task_uuid(ns, 4),
            cv_enabled=None, time_entry_enabled=None, expenses_enabled=None, erp_task_id=None,
            account_group=None, cost_code=None, inventory_id=None, budget_amount_cad=None, budget_actual_cad=None,
            erp_budget_last_success_at=None, budget_diagnostic=None, workforce_eligible=True,
            resource_class_code=f"{prefix}-C2", average_hourly_cost_cad=None, budget_hours=None,
            workforce_diagnostics=None, preferred_resource_id=_b08_task_uuid(ns, 5), preferred_resource_version=1)
    return dict(raw, **updates)


def _b08_task_references(model, values, rows, missing=None):
    refs = []
    for col, (parent, target_column, kind) in relationship_targets(model).items():
        if values[col] is None:
            continue
        matches = [r for r in rows if r["identity"]["model"] == parent and r["values"][target_column] == values[col]]
        if missing is not None and col == missing["column"]:
            require(kind == "PHYSICAL" and not matches, "B08_TASK_MISSING_TARGET")
            continue
        require(len(matches) == 1, "B08_TASK_PARENT")
        refs.append(dict(column=col, target_column=target_column, kind=kind, identity=matches[0]["identity"]))
    return refs


def _b08_task_row(model, values, rows):
    require(model in {"Project", "ResourceClassConfig", "BusinessContact", "Resource", "TaskCatalogEntry"}
            and model in REVIEWED_PROFILES, "B08_TASK_MODEL")
    return dict(identity=derived_identity(model, values), values=values,
        alternate_keys=derived_alternate_keys(model, values), collision_keys=derived_collision_keys(model, values),
        references=_b08_task_references(model, values, rows), expected_row_digest=managed_row_digest(model, values))


def compile_b08_task_case(case_id):
    require(type(case_id) is str, "B08_TASK_CASE_IDENTITY")
    spec = next((r for r in b08_task_case_specification() if r["case_id"] == case_id), None)
    require(spec is not None, "B08_TASK_CASE_IDENTITY")
    ns, constraint = spec["namespace"], spec["constraint"]
    model, category = constraint["model"], constraint["category"]
    pk, unique, gated = ns == 121, ns in (122, 123), ns == 123
    uid = lambda slot: _b08_task_uuid(ns, slot)
    prefix = f"Q869-B{ns:03d}"
    values = lambda kind, slot, **kw: _b08_task_values(ns, kind, slot, **kw)
    starting, missing, unique_anchor, check = None, None, None, None
    valid_refs, prerequisites, rows = [], [], []
    controls = dict(valid_primary_keys=[], required_references=[], permitted_null=None, version=None,
        prerequisites=prerequisites, independent_collision_and_comparison_required=True,
        deployed_comparison_verified=False, deployed_collision_verified=False, filtered_index=dict(name="ux_task_catalog_items_erp_task_id_not_null",
            columns=["erp_task_id"], predicate="erp_task_id IS NOT NULL", null_rule="FILTERED_MULTIPLE_NULLS",
            deployed_comparison_verified=False, independent_nonconflict_required=True),
        alternate_key=dict(name="uq_task_catalog_items_project_code", columns=["project_number", "task_code"],
            individual_component_unique=False, deployed_comparison_verified=False),
        logical_references=dict(project_number="Project.number", resource_class_code="ResourceClassConfig.code",
            physical_rejection_authority=False, independently_owned_valid_required=True))
    if gated:
        # Future obligation only. Partial key descriptions, never managed images.
        def key_description(slot, erp):
            return dict(id=uid(slot), project_number=prefix+"-P1", task_code=f"{prefix}-T{slot}", erp_task_id=erp)
        anchor = key_description(6, prefix+"-ERP-A")
        attempted = key_description(9, anchor["erp_task_id"])
        unique_anchor = dict(model=model, key={"id": anchor["id"]})
        controls["filtered_index"].update(independent_nonconflict_required=False,
            intended_conflict=dict(exact_matching_row_count=1, designated_anchor=unique_anchor,
                additional_matching_rows_absent_required=True, designated_anchor_ownership_required=True,
                independent_deployed_comparison_required=True, independent_collision_scope_verification_required=True))
        prerequisites.extend(["TASK_ERP_TASK_ID_MUST_REMAIN_NULL_IN_REVIEWED_PROFILE",
            "INDEPENDENT_ERP_LINKED_TASK_PROFILE_AND_PROVENANCE_AUTHORITY_REQUIRED",
            "COMPLETE_VALID_IMAGES_AND_OWNED_LOGICAL_PHYSICAL_PARENTS_REQUIRED",
            "EXACT_FILTERED_INDEX_BINDING_AND_DEPLOYED_COMPARISON_REQUIRED",
            "COMPETING_PK_COMPOSITE_ALTERNATE_KEY_FK_CHECK_AND_NOT_NULL_CONTROLS_REQUIRED",
            "SEPARATE_FUTURE_FIXTURE_AND_EXECUTION_AUTHORIZATION_REQUIRED"])
        controls["gated_controls"] = dict(anchor=anchor, distinct=key_description(7, prefix+"-ERP-B"),
            null_pair=[key_description(8, None), key_description(10, None)],
            null_pair_expected=dict(mssql="ALLOW", sqlite="ALLOW"), complete_values=False, managed=False,
            valid_profile_required=True, independent_project_class_and_physical_parent_validity_required=True,
            null_pair_separate_from_rejected_transaction=True, no_erp_lookup_or_provenance_claim=True)
    else:
        for kind, slot in (("Project", 1), ("ResourceClassConfig", 2), ("BusinessContact", 3),
                           ("BusinessContact", 4), ("Resource", 5)):
            rows.append(_b08_task_row(kind, values(kind, slot), rows))
        if ns == 122:
            rows.append(_b08_task_row("Project", values("Project", 10), rows))
        anchor = values(model, 6)
        start_values = [anchor]
        attempted = values(model, 6 if pk else 9, task_code=prefix+"-attempt")
        if ns == 122:
            start_values.extend([values(model, 7, project_number=prefix+"-P10", task_code=anchor["task_code"]),
                                 values(model, 8)])
            attempted["task_code"] = anchor["task_code"]
            unique_anchor = derived_identity(model, anchor)
        elif category == "FOREIGN_KEY":
            column = constraint["columns"][0]
            start_values.append(values(model, 7, **{column: None}))
            attempted[column] = uid(19)
            missing = dict(column=column, target=constraint["target"], value=uid(19), absence_required=True,
                independent_before_attempt=True, independent_after_rollback=True, no_namespace_inference=True)
            controls["permitted_null"] = {column: None}
        elif ns == 127:
            start_values.append(values(model, 7, preferred_resource_version=2))
            attempted["preferred_resource_version"] = 0
            check = dict(valid=1, invalid=0, equivalent_false=[-1], null=dict(value=None,
                predicate_expected="UNKNOWN", column_nullable=False, obligation="DISTINCT_NOT_NULL", standalone_case=False),
                actual_execution=False)
            controls["version"] = check
        for raw in start_values:
            rows.append(_b08_task_row(model, raw, rows))
        graph, order, collisions = reconcile_managed_graph(rows)
        require(not collisions, "B08_TASK_MULTIPLICITY")

        def lookup(kind, identity):
            key = row_key(dict(model=kind, key={MODELS[kind][1][0]: identity}))
            require(key in graph, "UNOWNED_REFERENCE")
            return graph[key][1]

        for kind, raw, _ in graph.values():
            validate_model_profile(kind, raw, lookup, scenarios=("B08",))
        starting = dict(rows=[graph[k][2] for k in order], resource_multiplicity=[],
            setup_order=[graph[k][2]["identity"] for k in order], cleanup_order=[graph[k][2]["identity"] for k in reversed(order)])
        starting["state_digest"] = digest(starting)
        controls["valid_primary_keys"] = starting["setup_order"]
        normalize_managed_values(model, attempted)
        validate_model_profile(model, dict(attempted, preferred_resource_version=1) if check else attempted,
            lookup, scenarios=("B08",))
        require((row_key(derived_identity(model, attempted)) in graph) == pk, "B08_TASK_PK_SCOPE")
        keys = derived_alternate_keys(model, attempted)
        require(len(keys) == 1 and set(keys[0]) == {"project_number", "task_code"}, "B08_TASK_ALTERNATE_VIEW")
        matches = [r["identity"] for kind, _, r in graph.values() if kind == model and
                   any(k in r["alternate_keys"] for k in keys)]
        require(matches == ([unique_anchor] if unique else []), "B08_TASK_ALTERNATE_SCOPE")
        require(not derived_collision_keys(model, attempted), "B08_TASK_COLLISION_SCOPE")
        valid_refs = [dict(ref, independent_validity_required=True) for ref in _b08_task_references(model, attempted, rows, missing)]
        controls["required_references"] = valid_refs
    primary = {"id": attempted["id"]}
    conflicting_key = ({"erp_task_id": attempted["erp_task_id"]} if gated else
        {"project_number": attempted["project_number"], "task_code": attempted["task_code"]} if unique else None)
    mutation = dict(kind="HYPOTHETICAL_INSERT_DESCRIPTION_ONLY", model=model, values=attempted,
        complete_values=not gated, intended_constraint=constraint["name"], attempted_primary_key=primary,
        conflicting_primary_key=primary if pk else None, conflicting_unique_anchor=unique_anchor,
        conflicting_unique_key=conflicting_key, missing_target=missing, valid_attempt_references=valid_refs,
        attempts_per_transaction=1, owned=False, executable=False, grant=None, actual_execution=False)
    expectation = dict(expected_constraint_category=category, intended_constraint=constraint["name"],
        isolation_required=True, independently_isolated_in_reviewed_slice=not gated,
        pre_attempt_verification=dict(deployed_comparison_and_constraint_binding_required=True,
            competing_constraints_valid_required=True, independent_collision_scope_verification_required=True,
            fixture_anchor_ownership_required=pk,
            unique_anchor_ownership_required=unique, attempted_primary_key_absence_required=not pk,
            missing_target_absence_required=missing is not None, valid_attempt_references_independently_verified_required=True,
            complete_profile_and_independent_parent_authority_required=gated, no_namespace_inference=True,
            exact_deployed_constraint=dict(dialect="mssql", table=constraint["table"], name=constraint["name"],
                columns=constraint["columns"], target=constraint["target"], predicate=constraint["predicate"],
                independent_verification_required=True, verified=False, mismatch_or_unknown="STOP_RETAIN_RECOVERY_OBLIGATIONS")),
        mssql_rejection_required=True, actual_engine_constraint_identity_required=True,
        wrong_constraint_or_unexpected_success="STOP_AND_ROLLBACK", engine_result=None, error_number=None,
        error_message=None, transaction_result=None, commit_allowed=False, rollback_required=True,
        actual_rollback_verified=False, independent_absence_required=not pk, absent_attempted_primary_key=None if pk else primary,
        independent_anchor_unchanged_required=pk, conflicting_primary_key=primary if pk else None,
        independent_unique_anchor_unchanged_required=unique, conflicting_unique_anchor=unique_anchor,
        independent_starting_rows_unchanged_required=True,
        preserved_starting_row_digests=None if gated else [r["expected_row_digest"] for r in starting["rows"]],
        independent_nonfixture_preservation_required=True, nonfixture_scope="ALL_AFFECTED_ROWS_AND_REFERENCES",
        independent_verification=dict(after_transaction_rollback=True, separate_observation=True,
            target_table=constraint["table"], attempted_primary_key_absent=not pk,
            conflicting_anchor_present_and_unchanged=pk, unique_anchor_present_and_unchanged=unique,
            valid_attempt_references_unchanged_required=True, missing_target_still_absent_required=missing is not None,
            no_additional_attempted_effects=True, complete_conflict_and_incoming_reference_scope_required=True,
            nonfixture_primary_keys_and_row_digests_unchanged=True, no_nonfixture_mutation_or_claim=True,
            verify_before_owned_cleanup=True, cleanup_and_recovery_disposition_must_be_verified=True),
        actual_preservation_verified=False, automatic_retry=False, fallback=False, destructive_recovery=False,
        constraint_disabling_allowed=False, uncertain_disposition="STOP_RETAIN_RECOVERY_OBLIGATIONS",
        physical_ownership=False, deployed_constraint_binding_verified=False, operational_authority=False,
        resource_multiplicity=[])
    inputs = dict(controls=controls, hypothetical_mutation=mutation)
    return json.loads(canonical(dict(spec, fixture=None, managed_slice=starting,
        observations=dict(inputs=inputs, input_digest=digest(inputs), expectation=expectation,
            expectation_digest=digest(expectation), evidence_references=_b08_task_history()))))


def validate_b08_task_case(candidate):
    require(type(candidate) is dict and type(candidate.get("case_id")) is str, "B08_TASK_CASE_IDENTITY")
    expected = compile_b08_task_case(candidate["case_id"])
    require(canonical(candidate) == canonical(expected), "B08_TASK_CASE_MISMATCH")
    return {k: expected[k] for k in ("case_id", "scenario", "evidence_class", "tier", "disposition", "physical_status")}


def validate_b08_task_cases(candidates):
    require(type(candidates) is list, "B08_TASK_CASE_INVENTORY")
    keys = ["B08-"+row[1] for row in _B08_TASK_CASES]
    found = {}
    for candidate in candidates:
        require(type(candidate) is dict and type(candidate.get("case_id")) is str, "B08_TASK_CASE_INVENTORY")
        key = candidate["case_id"]
        require(key in keys and key not in found, "B08_TASK_CASE_INVENTORY")
        found[key] = candidate
    require(set(found) == set(keys), "B08_TASK_CASE_INVENTORY")
    return [validate_b08_task_case(found[key]) for key in keys]

# C1b.2a-V2b.2b.4c.2: standalone AssetType constraint-rejection specifications.
_B08_ASSET_TYPE_CASES = (
    (128, "B08-ASSET-TYPE-PK", "PRIMARY_KEY", "pk_asset_types", "id", 19, 50),
    (129, "B08-ASSET-TYPE-CODE", "UNIQUE_CONSTRAINT", "uq_asset_types_code", "code", 17, 51),
)


def _b08_asset_type_uuid(namespace, slot):
    require(type(namespace) is int and namespace in (128, 129) and
            type(slot) is int and 1 <= slot <= 999999999, "B08_ASSET_TYPE_NAMESPACE")
    return uuid_text(f"8694b000-0000-4000-8000-{namespace:03d}{slot:09d}")


def b08_asset_type_case_specification():
    result = []
    for ns, key, category, name, column, line, ml in _B08_ASSET_TYPE_CASES:
        constraint = dict(model="AssetType", table="asset_types", category=category,
            name=name, columns=[column], target=None, predicate=None,
            source=dict(orm=dict(file="app/infrastructure/sql/asset_models.py",
                blob="f2ee70afc4191a0af0422011bfe2442dcf4bfc4e", line=line),
                naming=dict(file="app/infrastructure/sql/base.py",
                    blob="ca47b1c1702451b7518129860f41aaabd086f772", line=10),
                migration=dict(file="migrations/versions/0001_v2_production_baseline.py",
                    blob="3c025e52863cb28c0a3f232f39f4ede4c12f0953", line=ml,
                    mssql_name_finalized=ns == 128, mssql_rendered_constraint_name=name,
                    mssql_rendering_authority="OFFLINE_MIGRATION_DDL", environment=dict(file="migrations/env.py",
                        blob="a06a207535a58bf0fbc990e3b6157562685017aa", line=23))))
        result.append(dict(case_id=key, scenario="B08", namespace=ns, sequence=["S", "REJECT", "ROLLBACK", "V"],
            obligation_source="RUNBOOK_B08", evidence_class="SCHEMA_COMPATIBLE_SYNTHETIC", tier=None,
            disposition="BLOCKED", physical_status="NOT_RUN", reason="B08_CASE_TO_TIER_AUTHORITY_UNSPECIFIED",
            blocked_by=list(_B08_UNIQUE_BLOCKERS), constraint=constraint))
    return result


def _b08_asset_type_history():
    return [dict(file="tests/test_869_sqlserver_qualification_safety.py",
        source_blob="99de5ecde4bb25c2b1a5e420554e91974cca564e", test_class="QualificationSafetyTests",
        test_method=method, scope=scope, correspondence="ANALOGOUS_BEHAVIOR_ONLY", exact_case_executed=False,
        execution=dict(source_head="8cc169c8fd64369ceb808e1985e3a966318181b2", workflow_number=3327,
            run_id=47201466039, job_id=144594057855, attempt=1, outcome="PASS", environment=env))
        for method, scope, env in (
            ("test_c1a_asset_type_full_plan", "OFFLINE_ASSET_TYPE_PROFILE_AND_OWNED_GRAPH", "OFFLINE"),
            ("test_c1a_catalogue_incoming_fk_inventory", "ORM_CATALOGUE_INCOMING_REFERENCE_INVENTORY", "ORM_METADATA"),
            ("test_r1a_07_actual_orm_metadata_inventory", "ORM_METADATA_PK_FK_UNIQUE_FILTERS", "ORM_METADATA"))]


def compile_b08_asset_type_case(case_id):
    require(type(case_id) is str, "B08_ASSET_TYPE_CASE_IDENTITY")
    spec = next((r for r in b08_asset_type_case_specification() if r["case_id"] == case_id), None)
    require(spec is not None, "B08_ASSET_TYPE_CASE_IDENTITY")
    ns, constraint = spec["namespace"], spec["constraint"]
    model, pk = "AssetType", ns == 128
    prefix = f"Q869-B{ns:03d}"
    def values(slot, identity_slot, code_slot, category, active, metadata):
        return normalize_managed_values(model, dict(id=_b08_asset_type_uuid(ns, identity_slot),
            code=f"{prefix}-A{code_slot}", label=f"{prefix}-type{slot}", category=category,
            occupancy_policy="EXCLUSIVE_DAY", qualification_policy="ANY_ASSIGNED_WORKFORCE",
            active=active, metadata_json=metadata, created_at="2030-01-01T00:00:00Z", updated_at="2030-01-01T00:00:00Z"))
    anchor = values(1, 1, 1, "VEHICLE" if pk else "TOOL", True, None)
    attempted = values(2, 1 if pk else 2, 2 if pk else 1, "EQUIPMENT" if pk else "WORKCENTER", False, "{}")
    def no_parent(*args):
        require(False, "B08_ASSET_TYPE_UNEXPECTED_PARENT")
    require(model in REVIEWED_PROFILES and not relationship_targets(model), "B08_ASSET_TYPE_MODEL")
    for raw in (anchor, attempted):
        validate_model_profile(model, raw, no_parent, scenarios=("B08",))
        require(not derived_collision_keys(model, raw), "B08_ASSET_TYPE_COLLISION_SCOPE")
    anchor_id, attempt_id = derived_identity(model, anchor), derived_identity(model, attempted)
    anchor_keys, attempt_keys = derived_alternate_keys(model, anchor), derived_alternate_keys(model, attempted)
    require(anchor_keys == [{"code": anchor["code"]}] and attempt_keys == [{"code": attempted["code"]}], "B08_ASSET_TYPE_ALTERNATE_VIEW")
    row = dict(identity=anchor_id, values=anchor, alternate_keys=anchor_keys, collision_keys=[], references=[],
        expected_row_digest=managed_row_digest(model, anchor))
    graph, order, collisions = reconcile_managed_graph([row])
    require(not collisions and (row_key(attempt_id) in graph) == pk and (attempt_keys == anchor_keys) != pk,
        "B08_ASSET_TYPE_CONFLICT_SCOPE")
    starting = dict(rows=[graph[k][2] for k in order], resource_multiplicity=[],
        setup_order=[graph[k][2]["identity"] for k in order], cleanup_order=[graph[k][2]["identity"] for k in reversed(order)])
    starting["state_digest"] = digest(starting)
    def comparison(name, key, conflict):
        return dict(constraint=name, key=key, role="INTENDED_CONFLICT" if conflict else "COMPETING_NONCONFLICT",
            exact_matching_row_count=1 if conflict else 0, designated_anchor=anchor_id if conflict else None,
            designated_anchor_ownership_required=conflict, additional_matching_rows_absent_required=True,
            independent_deployed_comparison_required=True, independent_collision_scope_verification_required=True,
            deployed_comparison_verified=False, deployed_collision_verified=False)
    primary = comparison("pk_asset_types", attempt_id["key"], pk)
    alternate = comparison("uq_asset_types_code", attempt_keys[0], not pk)
    incoming = [list(x) for x in sorted(CATALOGUE_INCOMING_FKS) if x[2] == "asset_types.id"]
    controls = dict(primary_key=primary, alternate_key=alternate, independent_collision_and_comparison_required=True,
        deployed_comparison_verified=False, deployed_collision_verified=False, required_references=[],
        incoming_references=dict(source_inventory=incoming, independent_complete_deployed_inventory_required=True,
            logical_consumers_included_required=True, unexpected_children_stop_required=True, no_deletion_authority=True))
    mutation = dict(kind="HYPOTHETICAL_INSERT_DESCRIPTION_ONLY", model=model, values=attempted, complete_values=True,
        attempted_row_digest=managed_row_digest(model, attempted), intended_constraint=constraint["name"],
        attempted_primary_key=attempt_id["key"], conflicting_primary_key=attempt_id["key"] if pk else None,
        conflicting_unique_anchor=None if pk else anchor_id, conflicting_unique_key=None if pk else attempt_keys[0],
        valid_attempt_references=[], attempts_per_transaction=1, owned=False, executable=False, grant=None, actual_execution=False)
    expectation = dict(expected_constraint_category=constraint["category"], intended_constraint=constraint["name"],
        isolation_required=True, independently_isolated_in_reviewed_slice=True,
        pre_attempt_verification=dict(deployed_comparison_and_constraint_binding_required=True,
            competing_constraints_valid_required=True, independent_collision_scope_verification_required=True,
            intended_anchor_ownership_required=True, attempted_primary_key_absence_required=not pk,
            attempted_alternate_code_absence_required=pk, independent_incoming_reference_inventory_required=True,
            no_namespace_inference=True, exact_deployed_constraint=dict(dialect="mssql", table="asset_types",
                name=constraint["name"], columns=constraint["columns"], target=None, predicate=None,
                independent_verification_required=True, verified=False, mismatch_or_unknown="STOP_RETAIN_RECOVERY_OBLIGATIONS")),
        mssql_rejection_required=True, actual_engine_constraint_identity_required=True,
        wrong_constraint_or_unexpected_success="STOP_AND_ROLLBACK", engine_result=None, error_number=None,
        error_message=None, transaction_result=None, commit_allowed=False, rollback_required=True,
        actual_rollback_verified=False, independent_primary_key_absence_required=not pk,
        independent_alternate_code_absence_required=pk, absent_attempted_primary_key=None if pk else attempt_id["key"],
        absent_attempted_alternate_code=attempt_keys[0] if pk else None,
        independent_anchor_unchanged_required=True, preserved_anchor=anchor_id,
        independent_starting_rows_unchanged_required=True, preserved_starting_row_digests=[row["expected_row_digest"]],
        independent_nonfixture_preservation_required=True, nonfixture_scope="ALL_AFFECTED_ROWS_AND_REFERENCES",
        independent_verification=dict(after_transaction_rollback=True, separate_observation=True,
            target_table="asset_types", attempted_primary_key_absent=not pk, attempted_alternate_code_absent=pk,
            original_anchor_present_and_unchanged=True, original_anchor_code=anchor["code"], original_anchor_digest=row["expected_row_digest"],
            complete_conflict_and_incoming_reference_scope_required=True, no_additional_attempted_effects=True,
            nonfixture_primary_keys_and_row_digests_unchanged=True, no_nonfixture_mutation_or_claim=True,
            verify_before_owned_cleanup=True, cleanup_and_recovery_disposition_must_be_verified=True),
        actual_preservation_verified=False, automatic_retry=False, fallback=False, destructive_recovery=False,
        constraint_disabling_allowed=False, uncertain_disposition="STOP_RETAIN_RECOVERY_OBLIGATIONS",
        physical_ownership=False, deployed_constraint_binding_verified=False, operational_authority=False, resource_multiplicity=[])
    inputs = dict(controls=controls, hypothetical_mutation=mutation)
    return json.loads(canonical(dict(spec, fixture=None, managed_slice=starting,
        observations=dict(inputs=inputs, input_digest=digest(inputs), expectation=expectation,
            expectation_digest=digest(expectation), evidence_references=_b08_asset_type_history()))))


def validate_b08_asset_type_case(candidate):
    require(type(candidate) is dict and type(candidate.get("case_id")) is str, "B08_ASSET_TYPE_CASE_IDENTITY")
    expected = compile_b08_asset_type_case(candidate["case_id"])
    require(canonical(candidate) == canonical(expected), "B08_ASSET_TYPE_CASE_MISMATCH")
    return {k: expected[k] for k in ("case_id", "scenario", "evidence_class", "tier", "disposition", "physical_status")}


def validate_b08_asset_type_cases(candidates):
    require(type(candidates) is list, "B08_ASSET_TYPE_CASE_INVENTORY")
    keys = [r[1] for r in _B08_ASSET_TYPE_CASES]
    found = {}
    for candidate in candidates:
        require(type(candidate) is dict and type(candidate.get("case_id")) is str, "B08_ASSET_TYPE_CASE_INVENTORY")
        key = candidate["case_id"]
        require(key in keys and key not in found, "B08_ASSET_TYPE_CASE_INVENTORY")
        found[key] = candidate
    require(set(found) == set(keys), "B08_ASSET_TYPE_CASE_INVENTORY")
    return [validate_b08_asset_type_case(found[key]) for key in keys]

# C1b.2a-V2b.2b.4c.3: standalone AssetTypeCompetency rejection specifications.
_B08_ASSET_MEMBERSHIP_CASES = (
    (130, "B08-ASSET-TYPE-COMPETENCY-ASSET-TYPE-FK", "FOREIGN_KEY", "fk_asset_type_competencies_asset_type_id_asset_types", ("asset_type_id",), "asset_types.id", 34, 309),
    (131, "B08-ASSET-TYPE-COMPETENCY-COMPETENCY-FK", "FOREIGN_KEY", "fk_asset_type_competencies_competency_id_competencies", ("competency_id",), "competencies.id", 37, 310),
    (132, "B08-ASSET-TYPE-COMPETENCY-COMPOSITE-PK", "PRIMARY_KEY", "pk_asset_type_competencies", ("asset_type_id", "competency_id"), None, 34, 311),
)


def _b08_asset_membership_uuid(namespace, slot):
    require(type(namespace) is int and namespace in (130, 131, 132) and
            type(slot) is int and 1 <= slot <= 999999999, "B08_ASSET_MEMBERSHIP_NAMESPACE")
    return uuid_text(f"8694b000-0000-4000-8000-{namespace:03d}{slot:09d}")


def b08_asset_membership_case_specification():
    result = []
    for ns, key, category, name, columns, target, line, ml in _B08_ASSET_MEMBERSHIP_CASES:
        source = dict(orm=dict(file="app/infrastructure/sql/asset_models.py", blob="f2ee70afc4191a0af0422011bfe2442dcf4bfc4e", line=line),
            naming=dict(file="app/infrastructure/sql/base.py", blob="ca47b1c1702451b7518129860f41aaabd086f772", line=10),
            migration=dict(file="migrations/versions/0001_v2_production_baseline.py", blob="3c025e52863cb28c0a3f232f39f4ede4c12f0953", line=ml,
                mssql_name_finalized=True, mssql_rendered_constraint_name=name, mssql_rendering_authority="OFFLINE_MIGRATION_DDL",
                environment=dict(file="migrations/env.py", blob="a06a207535a58bf0fbc990e3b6157562685017aa", line=23)),
            parent_schema=[dict(file="app/infrastructure/sql/asset_models.py", blob="f2ee70afc4191a0af0422011bfe2442dcf4bfc4e", line=15),
                dict(file="app/infrastructure/sql/models.py", blob="a0ec48d43d74cce84fa833df58d25e1f326d6dc3", line=210),
                dict(file="migrations/versions/0018_competency_resource_class.py", blob="5cfa7b419337a0af35a26cbdc9a5a19204b358e6", line=51)])
        result.append(dict(case_id=key, scenario="B08", namespace=ns, sequence=["S", "REJECT", "ROLLBACK", "V"],
            obligation_source="RUNBOOK_B08", evidence_class="SCHEMA_COMPATIBLE_SYNTHETIC", tier=None,
            disposition="BLOCKED", physical_status="NOT_RUN", reason="B08_CASE_TO_TIER_AUTHORITY_UNSPECIFIED",
            blocked_by=list(_B08_UNIQUE_BLOCKERS), constraint=dict(model="AssetTypeCompetency", table="asset_type_competencies",
                category=category, name=name, columns=list(columns), target=target, predicate=None, source=source)))
    return result


def _b08_asset_membership_history():
    return [dict(file="tests/test_869_sqlserver_qualification_safety.py", source_blob="7e760d5654554451a68acbd818d00a74e78898e9",
        test_class=cls, test_method=method, scope=scope, correspondence="ANALOGOUS_BEHAVIOR_ONLY", exact_case_executed=False,
        execution=dict(source_head="0d9dff9bcccbdfe9d03ca1fd768495995c9fb83d", workflow_number=3329,
            run_id=47913871762, job_id=146958487869, attempt=1, outcome="PASS", environment=env))
        for cls, method, scope, env in (
            ("QualificationSafetyTests", "test_c1a_asset_type_competency_full_plan", "OFFLINE_ASSET_MEMBERSHIP_PROFILE_AND_GRAPH", "OFFLINE"),
            ("QualificationSafetyTests", "test_c1a_catalogue_incoming_fk_inventory", "ORM_CATALOGUE_INCOMING_REFERENCE_INVENTORY", "ORM_METADATA"),
            ("QualificationSafetyTests", "test_r1a_07_actual_orm_metadata_inventory", "ORM_METADATA_PK_FK_UNIQUE_FILTERS", "ORM_METADATA"),
            ("B08MembershipScenarioTests", "test_v2b2b4b3_membership_two_parent_isolation_and_exact_duplicate", "OFFLINE_ANALOGOUS_RESOURCE_MEMBERSHIP", "OFFLINE"))]


def _b08_asset_membership_row(model, values, parents=()):
    require(model in {"AssetType", "Competency", "AssetTypeCompetency"} and model in REVIEWED_PROFILES, "B08_ASSET_MEMBERSHIP_MODEL")
    values = normalize_managed_values(model, values)
    references = []
    for col, (parent, target_column, kind) in relationship_targets(model).items():
        if values[col] is None:
            continue
        matches = [r for r in parents if r["identity"]["model"] == parent and r["values"][target_column] == values[col]]
        require(len(matches) == 1 and kind == "PHYSICAL", "B08_ASSET_MEMBERSHIP_REFERENCE")
        references.append(dict(column=col, target_column=target_column, kind=kind, identity=matches[0]["identity"]))
    return dict(identity=derived_identity(model, values), values=values, alternate_keys=derived_alternate_keys(model, values),
        collision_keys=derived_collision_keys(model, values), references=references, expected_row_digest=managed_row_digest(model, values))


def compile_b08_asset_membership_case(case_id):
    require(type(case_id) is str, "B08_ASSET_MEMBERSHIP_CASE_IDENTITY")
    spec = next((r for r in b08_asset_membership_case_specification() if r["case_id"] == case_id), None)
    require(spec is not None, "B08_ASSET_MEMBERSHIP_CASE_IDENTITY")
    ns, constraint = spec["namespace"], spec["constraint"]
    pk = ns == 132
    model = "AssetTypeCompetency"
    uid = lambda slot: _b08_asset_membership_uuid(ns, slot)
    prefix = f"Q869-B{ns:03d}"
    stamp = "2030-01-01T00:00:00Z"
    typ = _b08_asset_membership_row("AssetType", dict(id=uid(1), code=prefix+"-A1", label=prefix+"-type1",
        category="TOOL", occupancy_policy="EXCLUSIVE_DAY", qualification_policy="ANY_ASSIGNED_WORKFORCE",
        active=True, metadata_json=None, created_at=stamp, updated_at=stamp))
    comp = _b08_asset_membership_row("Competency", dict(id=uid(2), name=prefix+"-competency2", description=None,
        active=False, sort_order=0, resource_class_code=None, resource_class_version=1, created_at=stamp, updated_at=stamp))
    association = _b08_asset_membership_row(model, dict(asset_type_id=uid(1), competency_id=uid(2)), [typ, comp])
    graph, order, collisions = reconcile_managed_graph([typ, comp, association])
    require(not collisions, "B08_ASSET_MEMBERSHIP_COLLISION")
    def lookup(kind, identity):
        key = row_key(dict(model=kind, key={MODELS[kind][1][0]: identity}))
        require(key in graph, "UNOWNED_REFERENCE")
        return graph[key][1]
    for kind, values, _ in graph.values():
        validate_model_profile(kind, values, lookup, scenarios=("B08",))
    starting = dict(rows=[graph[k][2] for k in order], resource_multiplicity=[],
        setup_order=[graph[k][2]["identity"] for k in order], cleanup_order=[graph[k][2]["identity"] for k in reversed(order)])
    starting["state_digest"] = digest(starting)
    attempted = dict(association["values"])
    missing = None
    if not pk:
        col = constraint["columns"][0]
        attempted[col] = uid(3)
        missing = dict(column=col, target=constraint["target"], value=uid(3), absence_required=True,
            independent_before_attempt=True, independent_after_rollback=True, no_namespace_inference=True)
    normalize_managed_values(model, attempted)
    validate_model_profile(model, attempted, lookup, scenarios=("B08",))
    identity = derived_identity(model, attempted)
    require((row_key(identity) in graph) == pk and not derived_alternate_keys(model, attempted) and
        not derived_collision_keys(model, attempted), "B08_ASSET_MEMBERSHIP_PK_SCOPE")
    valid = []
    for col, (parent, target_column, kind) in relationship_targets(model).items():
        require(kind == "PHYSICAL", "B08_ASSET_MEMBERSHIP_REFERENCE")
        parent_id = dict(model=parent, key={target_column: attempted[col]})
        if missing and col == missing["column"]:
            require(row_key(parent_id) not in graph, "B08_ASSET_MEMBERSHIP_MISSING_TARGET")
        else:
            lookup(parent, attempted[col])
            valid.append(dict(column=col, target_column=target_column, kind=kind, identity=parent_id, independent_validity_required=True))
    primary = identity["key"]
    controls = dict(primary_key=dict(name="pk_asset_type_competencies", columns=["asset_type_id", "competency_id"],
        key=primary, role="INTENDED_CONFLICT" if pk else "COMPETING_NONCONFLICT", exact_matching_row_count=1 if pk else 0,
        designated_anchor=association["identity"] if pk else None, designated_anchor_ownership_required=pk,
        additional_matching_rows_absent_required=True, individual_components_unique=False,
        independent_deployed_comparison_required=True, independent_collision_scope_verification_required=True,
        deployed_comparison_verified=False, deployed_collision_verified=False), required_references=valid,
        independent_collision_and_comparison_required=True, deployed_comparison_verified=False, deployed_collision_verified=False,
        incoming_references=dict(source_association_incoming_fks=[],
            source_parent_incoming_fks=[list(x) for x in sorted(CATALOGUE_INCOMING_FKS) if x[2] == "asset_types.id"] + [
                [table, column, "competencies.id", None] for table, column in (
                    ("asset_type_competencies", "competency_id"), ("resource_competencies", "competency_id"),
                    ("workforce_request_competencies", "competency_id"), ("request_line_competencies", "competency_id"),
                    ("resource_requirements", "required_competency_id"), ("resource_requirement_competencies", "competency_id"),
                    ("competency_resource_class_audit", "competency_id"))],
            source_logical_consumers=[
                dict(file="app/infrastructure/sql/asset_qualification.py", blob="986386cd8427e7b62a7dedf3b1d438d90942fa5f", lines=[61, 235]),
                dict(file="app/infrastructure/sql/asset_service.py", blob="7c960ecef998c725ac7a13ed385c481d3c8f5044", lines=[665, 675, 681, 2179]),
                dict(file="app/infrastructure/sql/query_repository.py", blob="4c461dafff5071df7269f6db03e686f421e4c253", lines=[2464, 2490, 2502])],
            independent_complete_deployed_inventory_required=True, logical_consumers_included_required=True,
            unexpected_children_stop_required=True, no_deletion_authority=True),
        parent_preservation=[dict(identity=r["identity"], digest=r["expected_row_digest"], independent_validity_required=True) for r in (typ, comp)])
    mutation = dict(kind="HYPOTHETICAL_INSERT_DESCRIPTION_ONLY", model=model, values=attempted, complete_values=True,
        attempted_row_digest=managed_row_digest(model, attempted), intended_constraint=constraint["name"], attempted_primary_key=primary,
        primary_key_columns=["asset_type_id", "competency_id"], conflicting_primary_key=primary if pk else None,
        missing_target=missing, valid_attempt_references=valid, attempts_per_transaction=1, owned=False, executable=False, grant=None, actual_execution=False)
    expectation = dict(expected_constraint_category=constraint["category"], intended_constraint=constraint["name"],
        isolation_required=True, independently_isolated_in_reviewed_slice=True,
        pre_attempt_verification=dict(deployed_comparison_and_constraint_binding_required=True,
            competing_constraints_valid_required=True, independent_collision_scope_verification_required=True,
            intended_anchor_ownership_required=pk, attempted_primary_key_absence_required=not pk, missing_target_absence_required=not pk,
            valid_attempt_references_independently_verified_required=True, independent_incoming_reference_inventory_required=True,
            no_namespace_inference=True, exact_deployed_constraint=dict(dialect="mssql", table="asset_type_competencies",
                name=constraint["name"], columns=constraint["columns"], target=constraint["target"], predicate=None,
                independent_verification_required=True, verified=False, mismatch_or_unknown="STOP_RETAIN_RECOVERY_OBLIGATIONS")),
        mssql_rejection_required=True, actual_engine_constraint_identity_required=True,
        wrong_constraint_or_unexpected_success="STOP_AND_ROLLBACK", engine_result=None, error_number=None, error_message=None,
        transaction_result=None, commit_allowed=False, rollback_required=True, actual_rollback_verified=False,
        independent_absence_required=not pk, absent_attempted_primary_key=None if pk else primary,
        independent_anchor_unchanged_required=pk, conflicting_primary_key=primary if pk else None,
        independent_starting_rows_unchanged_required=True, preserved_starting_row_digests=[r["expected_row_digest"] for r in starting["rows"]],
        independent_nonfixture_preservation_required=True, nonfixture_scope="ALL_AFFECTED_ROWS_AND_REFERENCES",
        independent_verification=dict(after_transaction_rollback=True, separate_observation=True, target_table="asset_type_competencies",
            attempted_primary_key_absent=not pk, conflicting_anchor_present_and_unchanged=pk,
            original_association_present_and_unchanged=True, original_association_digest=association["expected_row_digest"],
            valid_attempt_references_unchanged_required=True, missing_target_still_absent_required=not pk,
            all_starting_parents_unchanged_required=True, complete_conflict_and_incoming_reference_scope_required=True,
            no_additional_attempted_effects=True, nonfixture_primary_keys_and_row_digests_unchanged=True, no_nonfixture_mutation_or_claim=True,
            verify_before_owned_cleanup=True, cleanup_and_recovery_disposition_must_be_verified=True),
        actual_preservation_verified=False, automatic_retry=False, fallback=False, destructive_recovery=False,
        constraint_disabling_allowed=False, uncertain_disposition="STOP_RETAIN_RECOVERY_OBLIGATIONS",
        physical_ownership=False, deployed_constraint_binding_verified=False, operational_authority=False, resource_multiplicity=[])
    inputs = dict(controls=controls, hypothetical_mutation=mutation)
    return json.loads(canonical(dict(spec, fixture=None, managed_slice=starting, observations=dict(inputs=inputs,
        input_digest=digest(inputs), expectation=expectation, expectation_digest=digest(expectation), evidence_references=_b08_asset_membership_history()))))


def validate_b08_asset_membership_case(candidate):
    require(type(candidate) is dict and type(candidate.get("case_id")) is str, "B08_ASSET_MEMBERSHIP_CASE_IDENTITY")
    expected = compile_b08_asset_membership_case(candidate["case_id"])
    require(canonical(candidate) == canonical(expected), "B08_ASSET_MEMBERSHIP_CASE_MISMATCH")
    return {k: expected[k] for k in ("case_id", "scenario", "evidence_class", "tier", "disposition", "physical_status")}


def validate_b08_asset_membership_cases(candidates):
    require(type(candidates) is list, "B08_ASSET_MEMBERSHIP_CASE_INVENTORY")
    keys = [r[1] for r in _B08_ASSET_MEMBERSHIP_CASES]
    found = {}
    for candidate in candidates:
        require(type(candidate) is dict and type(candidate.get("case_id")) is str, "B08_ASSET_MEMBERSHIP_CASE_INVENTORY")
        key = candidate["case_id"]
        require(key in keys and key not in found, "B08_ASSET_MEMBERSHIP_CASE_INVENTORY")
        found[key] = candidate
    require(set(found) == set(keys), "B08_ASSET_MEMBERSHIP_CASE_INVENTORY")
    return [validate_b08_asset_membership_case(found[key]) for key in keys]

# C1b.2a-V2b.2b.4c.4: standalone Asset constraint-rejection specifications.
_B08_ASSET_CASES = (
    (133, "B08-ASSET-PK", "PRIMARY_KEY", "pk_assets", "id", None, 46, 323),
    (134, "B08-ASSET-CODE", "UNIQUE_CONSTRAINT", "uq_assets_code", "code", None, 44, 324),
    (135, "B08-ASSET-ASSET-TYPE-FK", "FOREIGN_KEY", "fk_assets_asset_type_id_asset_types", "asset_type_id", "asset_types.id", 49, 322),
)


def _b08_asset_uuid(namespace, slot):
    require(type(namespace) is int and namespace in (133, 134, 135) and
            type(slot) is int and 1 <= slot <= 999999999, "B08_ASSET_NAMESPACE")
    return uuid_text(f"8694b000-0000-4000-8000-{namespace:03d}{slot:09d}")


def b08_asset_case_specification():
    result = []
    for ns, key, category, name, column, target, line, ml in _B08_ASSET_CASES:
        source = dict(orm=dict(file="app/infrastructure/sql/asset_models.py", blob="f2ee70afc4191a0af0422011bfe2442dcf4bfc4e", line=line),
            naming=dict(file="app/infrastructure/sql/base.py", blob="ca47b1c1702451b7518129860f41aaabd086f772", line=10),
            migration=dict(file="migrations/versions/0001_v2_production_baseline.py", blob="3c025e52863cb28c0a3f232f39f4ede4c12f0953", line=ml,
                mssql_name_finalized=ns != 134, mssql_rendered_constraint_name=name, mssql_rendering_authority="OFFLINE_MIGRATION_DDL",
                environment=dict(file="migrations/env.py", blob="a06a207535a58bf0fbc990e3b6157562685017aa", line=23)),
            incoming_migration=dict(file="migrations/versions/0004_asset_approval_authority.py", blob="1b425662a2b4241035f0396a1a836a619ba32207", lines=[20,47,100]))
        result.append(dict(case_id=key, scenario="B08", namespace=ns, sequence=["S", "REJECT", "ROLLBACK", "V"],
            obligation_source="RUNBOOK_B08", evidence_class="SCHEMA_COMPATIBLE_SYNTHETIC", tier=None,
            disposition="BLOCKED", physical_status="NOT_RUN", reason="B08_CASE_TO_TIER_AUTHORITY_UNSPECIFIED",
            blocked_by=list(_B08_UNIQUE_BLOCKERS), constraint=dict(model="Asset", table="assets", category=category,
                name=name, columns=[column], target=target, predicate=None, source=source)))
    return result


def _b08_asset_history():
    return [dict(file="tests/test_869_sqlserver_qualification_safety.py", source_blob="2b051301a512b369d07274fbb81a7af80f75131b",
        test_class=cls, test_method=method, scope=scope, correspondence="ANALOGOUS_BEHAVIOR_ONLY", exact_case_executed=False,
        execution=dict(source_head="a0056e7b6b358bd9602d24dec14688c820dc5287", workflow_number=3331,
            run_id=48088343227, job_id=147555024639, attempt=1, outcome="PASS", environment=env))
        for cls, method, scope, env in (
            ("QualificationSafetyTests", "test_c1a_asset_full_plan", "OFFLINE_ASSET_PROFILE_AND_GRAPH", "OFFLINE"),
            ("QualificationSafetyTests", "test_c1a_catalogue_incoming_fk_inventory", "ORM_CATALOGUE_INCOMING_REFERENCE_INVENTORY", "ORM_METADATA"),
            ("QualificationSafetyTests", "test_r1a_07_actual_orm_metadata_inventory", "ORM_METADATA_PK_FK_UNIQUE_FILTERS", "ORM_METADATA"),
            ("B08AssetTypeScenarioTests", "test_v2b2b4c2_intended_and_competing_constraints", "OFFLINE_ANALOGOUS_KEY_ISOLATION", "OFFLINE"))]


def compile_b08_asset_case(case_id):
    require(type(case_id) is str, "B08_ASSET_CASE_IDENTITY")
    spec = next((r for r in b08_asset_case_specification() if r["case_id"] == case_id), None)
    require(spec is not None, "B08_ASSET_CASE_IDENTITY")
    ns, constraint = spec["namespace"], spec["constraint"]
    pk, unique, fk = ns == 133, ns == 134, ns == 135
    uid = lambda slot: _b08_asset_uuid(ns, slot)
    prefix = f"Q869-B{ns:03d}"
    stamp = "2030-01-01T00:00:00Z"
    def row(model, values, references):
        values = normalize_managed_values(model, values)
        return dict(identity=derived_identity(model, values), values=values, alternate_keys=derived_alternate_keys(model, values),
            collision_keys=derived_collision_keys(model, values), references=references, expected_row_digest=managed_row_digest(model, values))
    parent = row("AssetType", dict(id=uid(1), code=prefix+"-T1", label=prefix+"-type1", category="TOOL",
        occupancy_policy="EXCLUSIVE_DAY", qualification_policy="ANY_ASSIGNED_WORKFORCE", active=True,
        metadata_json=None, created_at=stamp, updated_at=stamp), [])
    ref = dict(column="asset_type_id", target_column="id", kind="PHYSICAL", identity=parent["identity"])
    def asset(identity, code, target, active, metadata, label):
        return normalize_managed_values("Asset", dict(id=identity, code=code, label=prefix+label,
            asset_type_id=target, active=active, metadata_json=metadata, created_at=stamp, updated_at=stamp))
    anchor = None if fk else row("Asset", asset(uid(2), prefix+"-A1", uid(1), True, None, "-asset1"), [ref])
    graph, order, collisions = reconcile_managed_graph([parent] if fk else [parent, anchor])
    require(not collisions and relationship_targets("Asset") == {"asset_type_id": ("AssetType", "id", "PHYSICAL")}
        and not relationship_targets("AssetType"), "B08_ASSET_GRAPH")
    def lookup(model, identity):
        key = row_key(dict(model=model, key={"id": identity}))
        require(key in graph, "UNOWNED_REFERENCE")
        return graph[key][1]
    for model, values, _ in graph.values():
        validate_model_profile(model, values, lookup, scenarios=("B08",))
    rows = [graph[k][2] for k in order]
    starting = dict(rows=rows, resource_multiplicity=[], setup_order=[r["identity"] for r in rows],
        cleanup_order=[r["identity"] for r in reversed(rows)])
    starting["state_digest"] = digest(starting)
    attempted = asset(uid(2 if pk else 3), prefix+("-A1" if unique else "-A2"), uid(4 if fk else 1), False, "{}", "-asset2")
    validate_model_profile("Asset", attempted, lookup, scenarios=("B08",))
    identity = derived_identity("Asset", attempted)
    alternate = derived_alternate_keys("Asset", attempted)
    require(alternate == [{"code": attempted["code"]}] and not derived_collision_keys("Asset", attempted), "B08_ASSET_ALTERNATE")
    require((row_key(identity) in graph) == pk and bool(anchor and anchor["alternate_keys"] == alternate) == unique, "B08_ASSET_KEY_SCOPE")
    missing = None
    valid = []
    if fk:
        require(row_key(dict(model="AssetType", key={"id": attempted["asset_type_id"]})) not in graph, "B08_ASSET_MISSING_TARGET")
        missing = dict(column="asset_type_id", target="asset_types.id", value=attempted["asset_type_id"],
            absence_required=True, independent_before_attempt=True, independent_after_rollback=True, no_namespace_inference=True, owned=False)
    else:
        lookup("AssetType", attempted["asset_type_id"])
        valid = [dict(ref, independent_validity_required=True)]
    def comparison(name, key, conflict):
        return dict(constraint=name, key=key, role="INTENDED_CONFLICT" if conflict else "COMPETING_NONCONFLICT",
            exact_matching_row_count=1 if conflict else 0, designated_anchor=anchor["identity"] if conflict else None,
            designated_anchor_ownership_required=conflict, additional_matching_rows_absent_required=True,
            independent_deployed_comparison_required=True, independent_collision_scope_verification_required=True,
            deployed_comparison_verified=False, deployed_collision_verified=False)
    controls = dict(primary_key=comparison("pk_assets", identity["key"], pk), alternate_key=comparison("uq_assets_code", alternate[0], unique),
        required_references=valid, independent_collision_and_comparison_required=True, deployed_comparison_verified=False, deployed_collision_verified=False,
        incoming_references=dict(source_asset_incoming_fks=[list(x) for x in sorted(CATALOGUE_INCOMING_FKS) if x[2]=="assets.id"],
            source_parent_incoming_fks=[list(x) for x in sorted(CATALOGUE_INCOMING_FKS) if x[2]=="asset_types.id"],
            source_logical_consumers=[
                dict(file="app/infrastructure/sql/asset_service.py", blob="7c960ecef998c725ac7a13ed385c481d3c8f5044", lines=[478,492,2170,2171]),
                dict(file="app/infrastructure/sql/query_repository.py", blob="4c461dafff5071df7269f6db03e686f421e4c253", lines=[307,315,316,2479,2482]),
                dict(file="app/infrastructure/sql/asset_qualification.py", blob="986386cd8427e7b62a7dedf3b1d438d90942fa5f", lines=[61,235]),
                dict(file="app/infrastructure/sql/approval_scope_repository.py", blob="cd496f350ada08c8f5a15b2126e5fac205025158", lines=[311, 391, 402]),
                dict(file="app/infrastructure/sql/asset_plan.py", blob="21189b0f5474dea6d7fad242a63e4e34a074cc5c", lines=[58, 81]),
                dict(file="app/infrastructure/sql/asset_query.py", blob="8b4b7557cbf71150e1b8881c2ab865d7e5d03b37", lines=[166, 171, 300, 316, 612, 615]),
                dict(file="app/infrastructure/sql/demand_repository.py", blob="ac9efd67180ec6913d2ccdef0af135b2ca554b06", lines=[611, 630, 1143, 1146]),
                dict(file="app/infrastructure/sql/plan_delta_query_repository.py", blob="499775e85a5741853511fe87fac658676aaa4ddb", lines=[762, 770]),
                dict(file="app/infrastructure/sql/planning_audit.py", blob="c2331496eb76f9a57a37d4ad6c74da9f38feec58", lines=[171, 176]),
                dict(file="app/infrastructure/sql/project_communication_repository.py", blob="0f948d4612647eccc8722efbe52c1aa292507b94", lines=[101, 103, 104])],
            independent_complete_deployed_inventory_required=True, logical_consumers_included_required=True,
            unexpected_children_stop_required=True, no_deletion_authority=True),
        parent_preservation=dict(identity=parent["identity"], digest=parent["expected_row_digest"], independent_validity_required=True))
    mutation = dict(kind="HYPOTHETICAL_INSERT_DESCRIPTION_ONLY", model="Asset", values=attempted, complete_values=True,
        attempted_row_digest=managed_row_digest("Asset", attempted), intended_constraint=constraint["name"],
        attempted_primary_key=identity["key"], conflicting_primary_key=identity["key"] if pk else None,
        conflicting_unique_anchor=anchor["identity"] if unique else None, conflicting_unique_key=alternate[0] if unique else None,
        missing_target=missing, valid_attempt_references=valid, attempts_per_transaction=1, owned=False, executable=False, grant=None, actual_execution=False)
    expectation = dict(expected_constraint_category=constraint["category"], intended_constraint=constraint["name"],
        isolation_required=True, independently_isolated_in_reviewed_slice=True,
        pre_attempt_verification=dict(deployed_comparison_and_constraint_binding_required=True, competing_constraints_valid_required=True,
            independent_collision_scope_verification_required=True, intended_anchor_ownership_required=not fk,
            attempted_primary_key_absence_required=not pk, attempted_alternate_code_absence_required=not unique,
            missing_target_absence_required=fk, valid_attempt_references_independently_verified_required=not fk,
            independent_incoming_reference_inventory_required=True, no_namespace_inference=True,
            exact_deployed_constraint=dict(dialect="mssql", table="assets", name=constraint["name"], columns=constraint["columns"],
                target=constraint["target"], predicate=None, independent_verification_required=True, verified=False,
                mismatch_or_unknown="STOP_RETAIN_RECOVERY_OBLIGATIONS")),
        mssql_rejection_required=True, actual_engine_constraint_identity_required=True, wrong_constraint_or_unexpected_success="STOP_AND_ROLLBACK",
        engine_result=None, error_number=None, error_message=None, transaction_result=None, commit_allowed=False, rollback_required=True,
        actual_rollback_verified=False, independent_primary_key_absence_required=not pk, independent_alternate_code_absence_required=not unique,
        absent_attempted_primary_key=None if pk else identity["key"], absent_attempted_alternate_code=None if unique else alternate[0],
        independent_anchor_unchanged_required=not fk, preserved_anchor=None if fk else anchor["identity"],
        independent_starting_rows_unchanged_required=True, preserved_starting_row_digests=[r["expected_row_digest"] for r in rows],
        independent_nonfixture_preservation_required=True, nonfixture_scope="ALL_AFFECTED_ROWS_AND_REFERENCES",
        independent_verification=dict(after_transaction_rollback=True, separate_observation=True, target_table="assets",
            attempted_primary_key_absent=not pk, attempted_alternate_code_absent=not unique, missing_target_still_absent_required=fk,
            original_anchor_present_and_unchanged=not fk, original_anchor_code=None if fk else anchor["values"]["code"],
            original_anchor_digest=None if fk else anchor["expected_row_digest"], all_starting_parents_unchanged_required=True,
            valid_attempt_references_unchanged_required=not fk, complete_conflict_and_incoming_reference_scope_required=True,
            no_additional_attempted_effects=True, nonfixture_primary_keys_and_row_digests_unchanged=True, no_nonfixture_mutation_or_claim=True,
            verify_before_owned_cleanup=True, cleanup_and_recovery_disposition_must_be_verified=True),
        actual_preservation_verified=False, automatic_retry=False, fallback=False, destructive_recovery=False, constraint_disabling_allowed=False,
        uncertain_disposition="STOP_RETAIN_RECOVERY_OBLIGATIONS", physical_ownership=False, deployed_constraint_binding_verified=False,
        operational_authority=False, resource_multiplicity=[])
    inputs = dict(controls=controls, hypothetical_mutation=mutation)
    return json.loads(canonical(dict(spec, fixture=None, managed_slice=starting, observations=dict(inputs=inputs,
        input_digest=digest(inputs), expectation=expectation, expectation_digest=digest(expectation), evidence_references=_b08_asset_history()))))


def validate_b08_asset_case(candidate):
    require(type(candidate) is dict and type(candidate.get("case_id")) is str, "B08_ASSET_CASE_IDENTITY")
    expected = compile_b08_asset_case(candidate["case_id"])
    require(canonical(candidate) == canonical(expected), "B08_ASSET_CASE_MISMATCH")
    return {k: expected[k] for k in ("case_id", "scenario", "evidence_class", "tier", "disposition", "physical_status")}


def validate_b08_asset_cases(candidates):
    require(type(candidates) is list, "B08_ASSET_CASE_INVENTORY")
    keys = [r[1] for r in _B08_ASSET_CASES]
    found = {}
    for candidate in candidates:
        require(type(candidate) is dict and type(candidate.get("case_id")) is str, "B08_ASSET_CASE_INVENTORY")
        key = candidate["case_id"]
        require(key in keys and key not in found, "B08_ASSET_CASE_INVENTORY")
        found[key] = candidate
    require(set(found) == set(keys), "B08_ASSET_CASE_INVENTORY")
    return [validate_b08_asset_case(found[key]) for key in keys]


# C1b.2a-V2b.2b.4d.1: PROFILE_GATED WorkforceRequest source descriptions only.
_B08_REQUEST_COLUMNS = (('id', 'VARCHAR(36)', False, None),
 ('legacy_demand_number', 'VARCHAR(64)', True, None),
 ('project_id', 'VARCHAR(36)', False, None),
 ('work_package_id', 'VARCHAR(36)', True, None),
 ('erp_task_code', 'VARCHAR(64)', True, None),
 ('erp_task_label', 'VARCHAR(255)', True, None),
 ('requester_user_id', 'VARCHAR(36)', True, None),
 ('requester_external_id', 'VARCHAR(128)', True, None),
 ('requester_name', 'VARCHAR(255)', True, None),
 ('operational_responsible_override_contact_id', 'VARCHAR(36)', True, None),
 ('request_type', 'VARCHAR(64)', False, "'Projet'"),
 ('priority', 'VARCHAR(32)', False, "'Normale'"),
 ('confirmation', 'VARCHAR(32)', False, "'Confirmée'"),
 ('desired_start', 'DATETIME', True, None),
 ('desired_end', 'DATETIME', True, None),
 ('description', 'TEXT', True, None),
 ('site_client', 'VARCHAR(255)', True, None),
 ('site_contact_name', 'VARCHAR(255)', True, None),
 ('site_contact_phone', 'VARCHAR(64)', True, None),
 ('include_project_manager_contact_phone', 'BIT', False, '0'),
 ('project_manager_contact_phone', 'VARCHAR(64)', True, None),
 ('location', 'VARCHAR(255)', True, None),
 ('resource_count', 'INTEGER', False, '1'),
 ('required_competencies', 'TEXT', True, None),
 ('estimated_hours', 'NUMERIC(12, 2)', True, None),
 ('estimated_days', 'NUMERIC(12, 2)', True, None),
 ('proposed_resource_id', 'VARCHAR(36)', True, None),
 ('status', 'VARCHAR(32)', False, "'Brouillon'"),
 ('cancellation_request_id', 'VARCHAR(36)', True, None),
 ('cancellation_state', 'VARCHAR(16)', True, None),
 ('cancellation_requested_by_user_id', 'VARCHAR(36)', True, None),
 ('cancellation_requested_at', 'DATETIMEOFFSET', True, None),
 ('cancellation_reason', 'TEXT', True, None),
 ('cancellation_resolved_by_user_id', 'VARCHAR(36)', True, None),
 ('cancellation_resolved_at', 'DATETIMEOFFSET', True, None),
 ('cancellation_resolution_comment', 'TEXT', True, None),
 ('approved_by_external_id', 'VARCHAR(128)', True, None),
 ('approved_by_name', 'VARCHAR(255)', True, None),
 ('approved_at', 'DATETIMEOFFSET', True, None),
 ('approval_comment', 'TEXT', True, None),
 ('emergency_override_active', 'BIT', False, '0'),
 ('emergency_override_reason', 'TEXT', True, None),
 ('emergency_override_by_name', 'VARCHAR(255)', True, None),
 ('emergency_override_at', 'DATETIMEOFFSET', True, None),
 ('aggregate_version', 'INTEGER', False, '1'),
 ('line_mode', 'BIT', False, '0'),
 ('created_at', 'DATETIMEOFFSET', False, 'CURRENT_TIMESTAMP'),
 ('updated_at', 'DATETIMEOFFSET', False, 'CURRENT_TIMESTAMP'))
_B08_REQUEST_PROJECT_COLUMNS = (('id', 'VARCHAR(36)', False, None),
 ('erp_external_id', 'VARCHAR(128)', True, None),
 ('number', 'VARCHAR(64)', False, None),
 ('name', 'VARCHAR(255)', False, "''"),
 ('client', 'VARCHAR(255)', True, None),
 ('project_manager_external_id', 'VARCHAR(128)', True, None),
 ('project_manager_name', 'VARCHAR(255)', True, None),
 ('project_manager_contact_id', 'VARCHAR(36)', True, None),
 ('operational_responsible_override_contact_id', 'VARCHAR(36)', True, None),
 ('operational_responsible_override_version', 'INTEGER', False, '1'),
 ('co_managers_version', 'INTEGER', False, '1'),
 ('status', 'VARCHAR(32)', False, "'active'"),
 ('created_at', 'DATETIMEOFFSET', False, 'CURRENT_TIMESTAMP'),
 ('updated_at', 'DATETIMEOFFSET', False, 'CURRENT_TIMESTAMP'))
_B08_REQUEST_FKS = (('fk_workforce_requests_cancellation_requested_by_user_id_app_users',
  'cancellation_requested_by_user_id',
  'app_users.id',
  None,
  None),
 ('fk_workforce_requests_cancellation_resolved_by_user_id_app_users',
  'cancellation_resolved_by_user_id',
  'app_users.id',
  None,
  None),
 ('fk_workforce_requests_operational_responsible_override_contact_id_business_contacts',
  'operational_responsible_override_contact_id',
  'business_contacts.id',
  None,
  None),
 ('fk_workforce_requests_project_id_projects', 'project_id', 'projects.id', None, None),
 ('fk_workforce_requests_proposed_resource_id_resources', 'proposed_resource_id', 'resources.id', None, None),
 ('fk_workforce_requests_requester_user_id_app_users', 'requester_user_id', 'app_users.id', None, None),
 ('fk_workforce_requests_work_package_id_work_packages', 'work_package_id', 'work_packages.id', None, None))
_B08_REQUEST_CHECKS = (('ck_workforce_requests_workforce_request_cancellation_state',
  "cancellation_state IS NULL OR cancellation_state IN ('PENDING','REJECTED','ACCEPTED')"),
 ('ck_workforce_requests_workforce_request_date_window',
  'desired_end IS NULL OR desired_start IS NULL OR desired_end >= desired_start'),
 ('ck_workforce_requests_workforce_request_days_non_negative',
  'estimated_days IS NULL OR estimated_days >= 0'),
 ('ck_workforce_requests_workforce_request_hours_non_negative',
  'estimated_hours IS NULL OR estimated_hours >= 0'),
 ('ck_workforce_requests_workforce_request_resource_count', 'resource_count >= 1'))
_B08_REQUEST_INDEXES = (('ix_workforce_requests_cancellation_requested_by_user_id', ('cancellation_requested_by_user_id',), False),
 ('ix_workforce_requests_cancellation_resolved_by_user_id', ('cancellation_resolved_by_user_id',), False),
 ('ix_workforce_requests_cancellation_state', ('cancellation_state',), False),
 ('ix_workforce_requests_confirmation', ('confirmation',), False),
 ('ix_workforce_requests_desired_end', ('desired_end',), False),
 ('ix_workforce_requests_desired_start', ('desired_start',), False),
 ('ix_workforce_requests_emergency_override_active', ('emergency_override_active',), False),
 ('ix_workforce_requests_erp_task_code', ('erp_task_code',), False),
 ('ix_workforce_requests_legacy_demand_number', ('legacy_demand_number',), False),
 ('ix_workforce_requests_line_mode', ('line_mode',), False),
 ('ix_workforce_requests_operational_responsible_override_contact_id',
  ('operational_responsible_override_contact_id',),
  False),
 ('ix_workforce_requests_priority', ('priority',), False),
 ('ix_workforce_requests_project_id', ('project_id',), False),
 ('ix_workforce_requests_project_status', ('project_id', 'status'), False),
 ('ix_workforce_requests_proposed_resource_id', ('proposed_resource_id',), False),
 ('ix_workforce_requests_requester_user_id', ('requester_user_id',), False),
 ('ix_workforce_requests_status', ('status',), False),
 ('ix_workforce_requests_window', ('desired_start', 'desired_end'), False),
 ('ix_workforce_requests_work_package_id', ('work_package_id',), False),
 ('ux_workforce_requests_demand_number', ('legacy_demand_number',), True))
_B08_REQUEST_INCOMING = (('asset_requirements',
  'workforce_request_id',
  'fk_asset_requirements_workforce_request_id_workforce_requests',
  None,
  None),
 ('planning_window_overrides',
  'workforce_request_id',
  'fk_planning_window_overrides_workforce_request_id_workforce_requests',
  None,
  None),
 ('planning_work_queue_releases',
  'workforce_request_id',
  'fk_planning_work_queue_releases_workforce_request_id_workforce_requests',
  None,
  None),
 ('request_approval_cycles',
  'workforce_request_id',
  'fk_request_approval_cycles_workforce_request_id_workforce_requests',
  None,
  None),
 ('request_approval_references', 'workforce_request_id', 'fk_req_approval_refs_request', None, None),
 ('request_approval_revisions', 'workforce_request_id', 'fk_req_approval_revisions_request', None, None),
 ('request_completion_reductions',
  'workforce_request_id',
  'fk_request_completion_reductions_workforce_request_id_workforce_requests',
  None,
  None),
 ('request_lines',
  'workforce_request_id',
  'fk_request_lines_workforce_request_id_workforce_requests',
  None,
  None),
 ('request_operational_states', 'workforce_request_id', 'fk_request_operational_states_request', None, None),
 ('request_requirement_planning_intents',
  'workforce_request_id',
  'fk_request_requirement_planning_intents_workforce_request_id_workforce_requests',
  None,
  None),
 ('resource_requirements',
  'workforce_request_id',
  'fk_resource_requirements_workforce_request_id_workforce_requests',
  None,
  None),
 ('workforce_request_competencies',
  'workforce_request_id',
  'fk_workforce_request_competencies_workforce_request_id_workforce_requests',
  None,
  None),
 ('workforce_request_history',
  'workforce_request_id',
  'fk_workforce_request_history_workforce_request_id_workforce_requests',
  None,
  None),
 ('workforce_request_period_selections',
  'workforce_request_id',
  'fk_workforce_request_period_selections_workforce_request_id_workforce_requests',
  None,
  None),
 ('workforce_request_periods',
  'workforce_request_id',
  'fk_workforce_request_periods_workforce_request_id_workforce_requests',
  None,
  None))
_B08_REQUEST_PROJECT_INCOMING = (('asset_requirements', 'project_id', 'fk_asset_requirements_project_id_projects', None, None),
 ('project_co_managers', 'project_id', 'fk_project_co_managers_project_id_projects', None, None),
 ('project_manager_audit', 'project_id', 'fk_project_manager_audit_project_id_projects', None, None),
 ('project_task_class_overrides',
  'project_id',
  'fk_project_task_class_overrides_project_id_projects',
  None,
  None),
 ('resource_requirements', 'project_id', 'fk_resource_requirements_project_id_projects', None, None),
 ('work_packages', 'project_id', 'fk_work_packages_project_id_projects', None, None),
 ('workforce_requests', 'project_id', 'fk_workforce_requests_project_id_projects', None, None))
_B08_REQUEST_PROJECT_FKS = (('fk_projects_operational_responsible_override_contact_id_business_contacts',
  'operational_responsible_override_contact_id',
  'business_contacts.id',
  None,
  None),
 ('fk_projects_project_manager_contact_id_business_contacts',
  'project_manager_contact_id',
  'business_contacts.id',
  None,
  None))
_B08_REQUEST_PROJECT_CHECKS = (('ck_projects_co_managers_version_positive', 'co_managers_version >= 1'),
 ('ck_projects_operational_responsible_override_version_positive',
  'operational_responsible_override_version >= 1'))
_B08_REQUEST_SOURCES = (('app/infrastructure/sql/models.py', 'a0ec48d43d74cce84fa833df58d25e1f326d6dc3'),
 ('app/infrastructure/sql/base.py', 'ca47b1c1702451b7518129860f41aaabd086f772'),
 ('app/infrastructure/sql/identity_constraints.py', '837248169a71280c30a61452675eb9b35da347c1'),
 ('migrations/env.py', 'a06a207535a58bf0fbc990e3b6157562685017aa'),
 ('migrations/versions/0001_v2_production_baseline.py', '3c025e52863cb28c0a3f232f39f4ede4c12f0953'),
 ('migrations/versions/0037_workforce_request_project_manager_phone.py',
  '687ac8f8b67b1800153f9e8c2fb657392bed3fcc'),
 ('migrations/versions/0035_workforce_request_site_contact.py', 'bcfe50ce5db9cafc2357cb52b8086b1740df67ae'),
 ('migrations/versions/0023_request_work_queue_intent.py', 'b1b549080e16a69ca46da220148fab9569e7c5d2'),
 ('migrations/versions/0010_operational_responsibility_context.py',
  'f581840a9f85a06d89b690f5ccc431640bbf4b1e'),
 ('migrations/versions/0013_planning_window_overrides.py', 'dc96034eb601db163da3549bc58c59aa0b82a609'),
 ('migrations/versions/0007_project_co_managers.py', '11c390d673f063da1217e6ee3aeca1dde7b7c7da'))
_B08_REQUEST_LOGICAL_CONSUMERS = (('app/infrastructure/sql/active_days_query_repository.py',
  'bfa38b98475e477ab3f8e5a97315a29d9e6be043',
  (14, 158, 185)),
 ('app/infrastructure/sql/approval_cycle_repository.py',
  '34e0f6e83939e84013e1441cc9116a168e88f4ba',
  (32, 47, 48)),
 ('app/infrastructure/sql/approval_envelope_policy_repository.py',
  '27f3874ea5717dd3585edb67a3e4bff64666d191',
  (21, 36, 39)),
 ('app/infrastructure/sql/approval_revision_repository.py',
  '608047efa95e81d94783034f7061ecb8fbe6ccd8',
  (30, 31, 32)),
 ('app/infrastructure/sql/asset_plan.py', '21189b0f5474dea6d7fad242a63e4e34a074cc5c', (15, 23, 36)),
 ('app/infrastructure/sql/asset_qualification.py',
  '986386cd8427e7b62a7dedf3b1d438d90942fa5f',
  (112, 115, 116)),
 ('app/infrastructure/sql/asset_query.py', '8b4b7557cbf71150e1b8881c2ab865d7e5d03b37', (52, 75, 80)),
 ('app/infrastructure/sql/asset_service.py', '7c960ecef998c725ac7a13ed385c481d3c8f5044', (837, 892, 893)),
 ('app/infrastructure/sql/asset_shift_projection.py',
  '49ffcc1909ec4b4f1211ebfdc727cb851b95cc70',
  (50, 51, 52)),
 ('app/infrastructure/sql/business_contact_admin_repository.py',
  '150463c0e0deaa44b5bbcbdd715e8bcbbebc246f',
  (27, 28, 297)),
 ('app/infrastructure/sql/command_adapters.py', 'bb1e662015e009a5cdfecbdf2bff929cecf22f88', (38, 39, 1091)),
 ('app/infrastructure/sql/communication_canonical_acquisition.py',
  '69a24bfaeeb7aa4ab8090f6d95e61fe243ecc3a1',
  (31, 62, 69)),
 ('app/infrastructure/sql/communication_repository.py',
  '0cb656c7ce1786c81ebb0d00ed2106472070a279',
  (48, 199, 203)),
 ('app/infrastructure/sql/competency_catalog_repository.py',
  '39504081667ba013cb654bdc692c36dd7497a12c',
  (29, 30, 273)),
 ('app/infrastructure/sql/composite_allocation.py',
  '7c972f7284f3d36c423328981e1eaad7f33c0bdc',
  (54, 160, 256)),
 ('app/infrastructure/sql/delivery_projection_repository.py',
  'cad2a86038c50a658f18108e50d31072670e3611',
  (33, 125, 133)),
 ('app/infrastructure/sql/demand_period_repository.py',
  '09309cdbd7b645a584504446f64a3054cfabad8e',
  (30, 31, 33)),
 ('app/infrastructure/sql/demand_repository.py', 'ac9efd67180ec6913d2ccdef0af135b2ca554b06', (41, 42, 43)),
 ('app/infrastructure/sql/emergency_demand_repository.py',
  '45c6e39b09f10d54794f09e3b73f3ba2e2d74365',
  (12, 13, 21)),
 ('app/infrastructure/sql/emergency_planning_audit.py',
  '0ba3ff0f6bf349adc8ee44cd062a7efd7855b8ae',
  (9, 37, 38)),
 ('app/infrastructure/sql/emergency_query_repository.py', '77534e3fa9c100ea9f7dad6a9cb89944c2a5e456', (20,)),
 ('app/infrastructure/sql/estimated_days_sync.py', '4ef2eb31ff426ac1ef14e33c935c30491b1a693e', (9, 27)),
 ('app/infrastructure/sql/medium_term_competency_query.py',
  'b3d1a2e8d8fcd3d669131a84670190cba38cf6f5',
  (28, 29, 40)),
 ('app/infrastructure/sql/operational_choice_repository.py',
  '85a2b954b29796c4298f825ee7b4311785b144ac',
  (26, 73, 76)),
 ('app/infrastructure/sql/operational_contact_repository.py',
  '13047bcb4717bf2e4b077abef17aecce6c8e3f64',
  (53, 388, 389)),
 ('app/infrastructure/sql/period_approved_sync.py', 'acc5ec70871d58f5d6577d778302ad3f46214bec', (33, 34, 35)),
 ('app/infrastructure/sql/plan_delta_query_repository.py',
  '499775e85a5741853511fe87fac658676aaa4ddb',
  (46, 47, 48)),
 ('app/infrastructure/sql/planning_audit.py', 'c2331496eb76f9a57a37d4ad6c74da9f38feec58', (18, 94, 96)),
 ('app/infrastructure/sql/planning_authorization_repository.py',
  '1c18472989b5bae2271b49a694ac96523c95fab7',
  (19, 62, 67)),
 ('app/infrastructure/sql/planning_intent_repository.py',
  'ebf7eb2fa5ef360ddf501c649657c9fbb8ed8d54',
  (45, 57, 80)),
 ('app/infrastructure/sql/planning_repository.py', '7eb7842c692c400c307c72b121d6de638f89414b', (20, 55, 61)),
 ('app/infrastructure/sql/planning_window_override_repository.py',
  'd1baec0677ca8f129f3ba0d27d9d41871cbf8a0f',
  (90, 94, 135)),
 ('app/infrastructure/sql/project_communication_repository.py',
  '0f948d4612647eccc8722efbe52c1aa292507b94',
  (47, 113, 280)),
 ('app/infrastructure/sql/query_repository.py', '4c461dafff5071df7269f6db03e686f421e4c253', (98, 555, 556)),
 ('app/infrastructure/sql/request_plan_preparation.py',
  '5c2931bc7957ba287e362b5ecc801336233566fe',
  (20, 21, 22)),
 ('app/infrastructure/sql/request_version.py', '6a2d2a4860879b645ebe10044cb4a1777e5c30cf', (7, 12, 15)),
 ('app/infrastructure/sql/request_work_queue_commands.py',
  'fb7ca84c905095eba640113462c9e98e362e4cc7',
  (55, 227, 259)),
 ('app/infrastructure/sql/same_resource_periods.py',
  '9831e8050301e98591b22f7ecd5dc3f62a0ad828',
  (16, 17, 67)),
 ('app/infrastructure/sql/segment_repository.py', 'bd22a1f6e261773554b652a68a542658fc1ae88a', (24, 43, 130)),
 ('app/infrastructure/sql/user_view_context_repository.py',
  '290be8c8a35aecfe1f401ad281e31de3ae0f304e',
  (27, 121, 122)),
 ('app/infrastructure/sql/web_query_repository.py', 'd1c017ab67fa12dfe92bbebac3f1ff34816fd603', (70, 71, 80)),
 ('app/infrastructure/sql/work_package_repository.py',
  'a31d389b341ae367f9e958684ac1eaebfa859541',
  (43, 285, 286)))

_B08_REQUEST_CASES = (
    (136, "B08-WORKFORCE-REQUEST-PK", "PRIMARY_KEY", "pk_workforce_requests", "id", None),
    (137, "B08-WORKFORCE-REQUEST-PROJECT-FK", "FOREIGN_KEY", "fk_workforce_requests_project_id_projects", "project_id", "projects.id"),
)


def _b08_request_uuid(namespace, slot):
    require(type(namespace) is int and namespace in (136, 137) and type(slot) is int
            and 1 <= slot <= 999999999, "B08_REQUEST_NAMESPACE")
    return uuid_text(f"8694b000-0000-4000-8000-{namespace:03d}{slot:09d}")


def b08_request_case_specification():
    return [dict(case_id=key, scenario="B08", namespace=ns, sequence=["S","REJECT","ROLLBACK","V"],
        obligation_source="RUNBOOK_B08", evidence_class="PROFILE_GATED", tier=None, disposition="BLOCKED",
        physical_status="NOT_RUN", reason="B08_CASE_TO_TIER_AUTHORITY_UNSPECIFIED",
        blocked_by=list(_B08_UNIQUE_BLOCKERS)+list(_B02_RELATIONSHIP_BLOCKERS)+
            ["LEGACY_PROFILE_GATED","COMPLETE_ORIGINATING_RELATIONSHIPS_UNVERIFIED","HYPOTHETICAL_ROWS_NOT_ADMITTED","TARGET_CLASSIFICATION_UNVERIFIED"],
        constraint=dict(model="WorkforceRequest", table="workforce_requests", category=category, name=name,
            columns=[column], target=target, predicate=None, source=dict(
                orm_file="app/infrastructure/sql/models.py", migration_file="migrations/versions/0001_v2_production_baseline.py",
                source_blobs=dict(_B08_REQUEST_SOURCES), naming_authority="OFFLINE_MSSQL_MIGRATION_DDL")))
        for ns,key,category,name,column,target in _B08_REQUEST_CASES]


def _b08_request_description(model, values):
    # Intentionally separate from the managed row/profile validator: even the
    # valid control is a declarative image, not an admitted fixture.
    identity=dict(model=model,key={"id":values["id"]})
    key="number" if model=="Project" else "legacy_demand_number"
    return dict(identity=identity, values=values, alternate_keys=[{key:values[key]}], collision_keys=[],
        description_digest=digest(dict(schema_version=3, image_class="PROFILE_GATED_HYPOTHETICAL",model=model,values=values)),
        physical_ownership=False, admitted=False)


def compile_b08_request_case(case_id):
    require(type(case_id) is str, "B08_REQUEST_CASE_IDENTITY")
    spec=next((r for r in b08_request_case_specification() if r["case_id"]==case_id),None)
    require(spec is not None,"B08_REQUEST_CASE_IDENTITY")
    ns=spec["namespace"]; pk=ns==136
    uid=lambda slot:_b08_request_uuid(ns,slot)
    prefix=f"Q869-B{ns:03d}"; stamp="2030-01-01T00:00:00Z"
    project=dict(id=uid(1),erp_external_id=None,number=prefix+"-P1",name=prefix+"-project1",client=None,
        project_manager_external_id=None,project_manager_name=None,project_manager_contact_id=None,
        operational_responsible_override_contact_id=None,operational_responsible_override_version=1,
        co_managers_version=1,status="active",created_at=stamp,updated_at=stamp)
    def request(identity, number, project_id):
        v={column:None for column,_,_,_ in _B08_REQUEST_COLUMNS}
        v.update(id=identity,legacy_demand_number=number,project_id=project_id,request_type="Projet",priority="Normale",
            confirmation="Confirmée",include_project_manager_contact_phone=False,resource_count=1,status="Brouillon",
            emergency_override_active=False,aggregate_version=1,line_mode=False,created_at=stamp,updated_at=stamp)
        require(all(v[column] is not None for column,_,nullable,_ in _B08_REQUEST_COLUMNS if not nullable),
            "B08_REQUEST_REQUIRED_COLUMNS")
        return v
    parent=_b08_request_description("Project",project)
    anchor=_b08_request_description("WorkforceRequest",request(uid(2),prefix+"-D1",uid(1))) if pk else None
    attempted=_b08_request_description("WorkforceRequest",request(uid(2 if pk else 3),prefix+"-D2",uid(1 if pk else 4)))
    rows=[parent,anchor] if pk else [parent]
    ref=dict(column="project_id",target="projects.id",identity=parent["identity"],independent_validity_required=True,verified=False)
    missing=None if pk else dict(column="project_id",target="projects.id",identity=dict(model="Project",key={"id":uid(4)}),
        independent_absence_before_required=True,independent_absence_after_rollback_required=True,owned=False,create=False,cleanup=False,verified=False)
    described=dict(image_class="PROFILE_GATED_HYPOTHETICAL",rows=rows,starting_references=[ref] if pk else [],
        setup_order=[r["identity"] for r in rows],cleanup_order=[r["identity"] for r in reversed(rows)],
        actual_setup=False,actual_cleanup=False,admitted=False,allocation_grant=None)
    described["description_digest"]=digest(described)
    inventory=dict(columns=_B08_REQUEST_COLUMNS,primary_key=["pk_workforce_requests",["id"]],
        foreign_keys=_B08_REQUEST_FKS,checks=_B08_REQUEST_CHECKS,indexes=_B08_REQUEST_INDEXES,
        legacy_unique=dict(name="ux_workforce_requests_demand_number",columns=["legacy_demand_number"],predicate=None,
            mssql_null_rule="ONE_NULL",sqlite_null_rule="MULTIPLE_NULLS",prior_cases=["B08-DEMAND-NONNULL","B08-DEMAND-SECOND-NULL"]),
        incoming_request_fks=_B08_REQUEST_INCOMING,incoming_project_fks=_B08_REQUEST_PROJECT_INCOMING,
        project_columns=_B08_REQUEST_PROJECT_COLUMNS,project_foreign_keys=_B08_REQUEST_PROJECT_FKS,
        project_checks=_B08_REQUEST_PROJECT_CHECKS,project_primary_key=["pk_projects",["id"]],project_unique=["uq_projects_number",["number"]],
        project_mssql_check_name_difference=["ck_projects_operational_responsible_override_version_positive",
            "ck_projects_ck_projects_operational_responsible_override_version_positive"],
        logical_consumers=_B08_REQUEST_LOGICAL_CONSUMERS,
        project_logical_relationships=[dict(model="TaskCatalogEntry",column="project_number",target="projects.number",
            kind="LOGICAL",source_file="app/infrastructure/sql/models.py")])
    def comparison(name,key,occupied):
        return dict(constraint=name,key=key,role="INTENDED_CONFLICT" if occupied else "COMPETING_NONCONFLICT",
            exact_matching_row_count=1 if occupied else 0,designated_anchor=anchor["identity"] if occupied else None,
            independent_anchor_ownership_required=occupied,additional_matches_absent_required=True,
            independent_deployed_comparison_required=True,verified=False)
    controls=dict(hypothetical_setup_prerequisites=dict(independent_target_classification_required=True,
            all_starting_primary_and_alternate_keys_independently_absent_before_setup_required=True,
            independently_verified_exact_starting_images_and_ownership_required=True,
            project_competing_constraints_verified_required=True,actual_setup_verified=False,
            separate_admission_allocation_and_execution_authorization_required=True),
        primary_key=comparison("pk_workforce_requests",attempted["identity"]["key"],pk),
        legacy_key=comparison("ux_workforce_requests_demand_number",attempted["alternate_keys"][0],False),
        valid_attempt_references=[ref] if pk else [],missing_target=missing,
        nullable_competing_fks=[column for _,column,_,_,_ in _B08_REQUEST_FKS if column!="project_id"],
        competing_checks=[dict(name=name,predicate=predicate,source_shape_satisfied=True,deployed_verified=False)
            for name,predicate in _B08_REQUEST_CHECKS],
        independent_complete_deployed_inventory_required=True,logical_consumers_included_required=True,
        independent_collision_scope_required=True,no_namespace_inference=True,
        unexpected_children_stop_required=True,no_deletion_authority=True)
    mutation=dict(kind="HYPOTHETICAL_INSERT_DESCRIPTION_ONLY",image=attempted,intended_constraint=spec["constraint"]["name"],
        attempts_per_transaction=1,owned=False,executable=False,grant=None,actual_execution=False)
    expectation=dict(intended_constraint=spec["constraint"]["name"],expected_constraint_category=spec["constraint"]["category"],
        independently_isolated_in_reviewed_slice=False,complete_originating_projection_required=True,
        exact_deployed_constraint=dict(dialect="mssql",table="workforce_requests",name=spec["constraint"]["name"],
            columns=spec["constraint"]["columns"],target=spec["constraint"]["target"],predicate=None,
            independent_verification_required=True,verified=False,mismatch_or_unknown="STOP_RETAIN_RECOVERY_OBLIGATIONS"),
        pre_attempt_verification=dict(independent_primary_key_absence_required=not pk,independent_legacy_key_absence_required=True,
            intended_anchor_ownership_required=pk,missing_target_absence_required=not pk,valid_parent_required=pk,
            all_competing_constraints_verified_required=True,complete_originating_projection_required=True,
            separate_profile_admission_and_allocation_required=True,independent_deployed_comparison_required=True),
        mssql_rejection_required=True,actual_engine_constraint_identity_required=True,wrong_constraint_or_unexpected_success="STOP_AND_ROLLBACK",
        engine_result=None,error_number=None,transaction_result=None,commit_allowed=False,rollback_required=True,actual_rollback_verified=False,
        independent_verification=dict(after_rollback=True,separate_observation=True,attempted_primary_key_absent_required=not pk,
            attempted_legacy_key_absent_required=True,intended_anchor_unchanged_required=pk,
            preserved_anchor=None if not pk else anchor["identity"],preserved_anchor_digest=None if not pk else anchor["description_digest"],
            missing_target_still_absent_required=not pk,parent_preservation_required=True,
            preserved_parent=parent["identity"],preserved_parent_digest=parent["description_digest"],
            preserved_starting_description_digests=[r["description_digest"] for r in rows],
            nonfixture_primary_keys_and_row_digests_unchanged_required=True,complete_dependency_scope_required=True,
            verify_before_any_separately_authorized_cleanup=True,unexpected_children_stop_required=True,
            independent_cleanup_and_recovery_disposition_verification_required=True),
        actual_preservation_verified=False,automatic_retry=False,fallback=False,destructive_recovery=False,
        constraint_disabling_allowed=False,uncertain_disposition="STOP_RETAIN_RECOVERY_OBLIGATIONS",
        physical_ownership=False,deployed_constraint_binding_verified=False,operational_authority=False)
    inputs=dict(source_inventory=inventory,hypothetical_starting_state=described,controls=controls,hypothetical_mutation=mutation)
    return json.loads(canonical(dict(spec,fixture=None,managed_slice=None,observations=dict(inputs=inputs,input_digest=digest(inputs),
        expectation=expectation,expectation_digest=digest(expectation)))))


def validate_b08_request_case(candidate):
    require(type(candidate) is dict and type(candidate.get("case_id")) is str,"B08_REQUEST_CASE_IDENTITY")
    expected=compile_b08_request_case(candidate["case_id"])
    require(canonical(candidate)==canonical(expected),"B08_REQUEST_CASE_MISMATCH")
    return {k:expected[k] for k in ("case_id","scenario","evidence_class","tier","disposition","physical_status")}


def validate_b08_request_cases(candidates):
    require(type(candidates) is list,"B08_REQUEST_CASE_INVENTORY")
    keys=[r[1] for r in _B08_REQUEST_CASES]; found={}
    for candidate in candidates:
        require(type(candidate) is dict and type(candidate.get("case_id")) is str,"B08_REQUEST_CASE_INVENTORY")
        key=candidate["case_id"]
        require(key in keys and key not in found,"B08_REQUEST_CASE_INVENTORY")
        found[key]=candidate
    require(set(found)==set(keys),"B08_REQUEST_CASE_INVENTORY")
    return [validate_b08_request_case(found[key]) for key in keys]
