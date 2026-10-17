"""Version/consent and cost metadata for existing Harness Tasks.

No execution, Review or completion authority lives here. Revisions are new
Tasks; Company approval IDs and normal execution policies remain authoritative.
All money is integer USD millionths. Unknown billing stays reserved.
"""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import uuid

SCHEMA = """
CREATE TABLE IF NOT EXISTS verification_contracts (
 task_id INTEGER PRIMARY KEY REFERENCES tasks(id),
 series_task_id INTEGER NOT NULL REFERENCES tasks(id),
 version INTEGER NOT NULL CHECK(version>0), project_id INTEGER NOT NULL,
 company_session_id TEXT NOT NULL, criteria_sha256 TEXT NOT NULL,
 target_commit TEXT NOT NULL, source_fingerprint TEXT NOT NULL,
 contract_hash TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL,
 UNIQUE(series_task_id,version)
);
CREATE TABLE IF NOT EXISTS execution_budget_accounts (
 project_id INTEGER PRIMARY KEY, currency TEXT NOT NULL CHECK(currency='USD'),
 limit_micros INTEGER NOT NULL CHECK(limit_micros>=0), consent_ref TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS execution_budget_consents (
 task_id INTEGER PRIMARY KEY REFERENCES verification_contracts(task_id),
 max_micros INTEGER NOT NULL CHECK(max_micros>=0), approval_ref TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS execution_budget_reservations (
 reservation_id TEXT PRIMARY KEY, project_id INTEGER NOT NULL,
 task_id INTEGER NOT NULL REFERENCES tasks(id), claim_id TEXT NOT NULL UNIQUE,
 max_micros INTEGER NOT NULL CHECK(max_micros>=0),
 actual_micros INTEGER CHECK(actual_micros>=0),
 status TEXT NOT NULL CHECK(status IN ('HELD','UNKNOWN','SETTLED')),
 created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS execution_budget_calls (
 call_id TEXT PRIMARY KEY, reservation_id TEXT NOT NULL REFERENCES execution_budget_reservations(reservation_id),
 quoted_micros INTEGER NOT NULL CHECK(quoted_micros>=0),
 actual_micros INTEGER CHECK(actual_micros>=0), usage_ref TEXT
);
"""


class ContractError(ValueError):
    pass


def digest(value) -> str:
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":")).encode()).hexdigest()


def requirements_digest(task):
    # Approval covers the request and executable validation inputs, not just
    # the visible list. Editing a command/profile cannot retain old consent.
    return digest({"request":task["objective"],"criteria":json.loads(task["acceptance_criteria"]),
                   "validation":json.loads(task["validation_requirements"])})


def money(value):
    if type(value) is not int or not 0 <= value <= 10**12:
        raise ContractError("cost must be integer USD millionths within policy")
    return value


@contextmanager
def transaction(conn):
    if conn.in_transaction:
        raise ContractError("operation requires its own write transaction")
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


def contract(conn, task_id):
    exists = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='verification_contracts'").fetchone()
    if not exists:
        return None  # Legacy Tasks retain their existing policy.
    row = conn.execute("SELECT * FROM verification_contracts WHERE task_id=?", (task_id,)).fetchone()
    return dict(row) if row else None


def source(conn, root, task_id):
    from .source_root import for_task
    from .fingerprint import worktree_fingerprint, head_ref
    path = for_task(conn, Path(root), task_id)
    if path == Path(root).resolve():
        raise ContractError("verification requires a distinct canonical Project root")
    head = head_ref(path)
    if head == "no-commits":
        raise ContractError("a committed Project source is required")
    return head, worktree_fingerprint(path, project_source=True)


def bind(conn, root, task_id, *, project_id, company_session_id,
         expected_commit, parent_task_id=None):
    """Bind an unstarted Task once. A failed bind cannot authorize dispatch."""
    from . import db, tasks
    with transaction(conn):
        task = tasks.resolve_task(conn, task_id)
        validation = tasks.validation(task)
        if (task["attempts"] or validation.get("project_id") != project_id or
                not validation.get("project_source_bound") or
                validation.get("company_session_id") != company_session_id):
            raise ContractError("unstarted Project/Session-bound Task required")
        if contract(conn, task_id):
            raise ContractError("Task contract is immutable")
        head, fp = source(conn, root, task_id)
        if head != expected_commit:
            raise ContractError("target Commit changed")
        parent = contract(conn, parent_task_id) if parent_task_id else None
        if parent_task_id and (not parent or parent["project_id"] != project_id or
                               parent["company_session_id"] != company_session_id):
            raise ContractError("revision parent scope differs")
        series = parent["series_task_id"] if parent else task_id
        latest = conn.execute("SELECT MAX(version) FROM verification_contracts WHERE series_task_id=?", (series,)).fetchone()[0]
        if parent and parent["version"] != latest:
            raise ContractError("revision parent is stale")
        criteria = json.loads(task["acceptance_criteria"])
        if not criteria or any(not isinstance(x, str) or not x.strip() for x in criteria):
            raise ContractError("explicit completion criteria required")
        values = dict(task_id=task_id, series_task_id=series, version=(latest or 0)+1,
                      project_id=project_id, company_session_id=company_session_id,
                      criteria_sha256=requirements_digest(task), target_commit=head, source_fingerprint=fp)
        conn.execute("INSERT INTO verification_contracts VALUES(?,?,?,?,?,?,?,?,?,?)",
                     (*values.values(), digest(values), db.now()))
    return contract(conn, task_id)


def require_current(conn, task_id, root=None, *, approval=True):
    from . import tasks
    item = contract(conn, task_id)
    if item is None:
        if tasks.validation(tasks.resolve_task(conn, task_id)).get("verification_required"):
            raise ContractError("verification contract is missing")
        return None
    task = tasks.resolve_task(conn, task_id)
    validation = tasks.validation(task)
    fields = {k: item[k] for k in ("task_id", "series_task_id", "version", "project_id",
              "company_session_id", "criteria_sha256", "target_commit", "source_fingerprint")}
    if (digest(fields) != item["contract_hash"] or
            requirements_digest(task) != item["criteria_sha256"] or
            validation.get("project_id") != item["project_id"] or
            validation.get("company_session_id") != item["company_session_id"] or
            not validation.get("project_source_bound")):
        raise ContractError("contract or Task input changed")
    latest = conn.execute("SELECT MAX(version) FROM verification_contracts WHERE series_task_id=?", (item["series_task_id"],)).fetchone()[0]
    if item["version"] != latest:
        raise ContractError("requirements superseded: verification is STALE")
    if root is not None and source(conn, root, task_id) != (item["target_commit"], item["source_fingerprint"]):
        raise ContractError("target source changed: verification is STALE")
    if root is not None and validation.get("verification_profile"):
        from .verification_execution import profile
        try:
            if profile(root, item["project_id"]) != validation["verification_profile"]:
                raise ContractError("profile differs")
        except ContractError:
            raise ContractError("verification profile changed: verification is STALE") from None
    if validation.get('agent_plan'):
        from web_control_plane.agent_registry import require_plan
        require_plan(root if root is not None else control_root(conn),item['project_id'],item['company_session_id'],validation['agent_plan'])
    if approval:
        proof = conn.execute("SELECT a.approval_ref,p.approval_subject FROM execution_policy_approvals a JOIN task_execution_policies b ON b.task_id=a.task_id AND b.policy_ref=a.policy_ref AND b.policy_version=a.policy_version JOIN execution_policies p ON p.policy_ref=b.policy_ref AND p.policy_version=b.policy_version WHERE a.task_id=?", (task_id,)).fetchone()
        consent = conn.execute("SELECT approval_ref FROM execution_budget_consents WHERE task_id=?", (task_id,)).fetchone()
        if not proof or not str(proof["approval_subject"]).startswith("verification:") or not consent or consent[0] != proof["approval_ref"]:
            raise ContractError("exact criteria/Commit and budget approval required")
    return item


def control_root(conn):
    file = next((row[2] for row in conn.execute("PRAGMA database_list") if row[1] == "main"), "")
    path = Path(file)
    if path.name != "harness.db" or path.parent.name != "_workspace":
        raise ContractError("canonical Harness database path required")
    return path.parent.parent


def request_execution(conn, root, task_id):
    from . import db
    with transaction(conn):
        item = require_current(conn, task_id, root)
        if not item:
            raise ContractError("versioned verification required")
        if not conn.execute("SELECT 1 FROM events WHERE task_id=? AND source='verification' AND tool='execution.request' AND detail=?", (task_id,item["contract_hash"])).fetchone():
            conn.execute("INSERT INTO events(task_id,source,tool,detail,created_at) VALUES(?,'verification','execution.request',?,?)", (task_id,item["contract_hash"],db.now()))


def consent(conn, task_id, *, approval_ref, max_micros, project_limit_micros):
    """Company adapter imports exact authenticated approval in its transaction."""
    if not conn.in_transaction:
        raise ContractError("consent requires an owning transaction")
    item = require_current(conn, task_id, approval=False)
    if item is None:
        raise ContractError("missing contract")
    cap, limit = money(max_micros), money(project_limit_micros)
    if cap > limit:
        raise ContractError("Task cap exceeds approved Project limit")
    account = conn.execute("SELECT * FROM execution_budget_accounts WHERE project_id=?", (item["project_id"],)).fetchone()
    # Raising an existing shared ceiling is not a side effect of Task approval.
    if account and account["limit_micros"] != limit:
        raise ContractError("existing Project budget ceiling differs; explicit budget amendment required")
    conn.execute("INSERT OR IGNORE INTO execution_budget_accounts VALUES(?,'USD',?,?)", (item["project_id"], limit, approval_ref))
    conn.execute("INSERT INTO execution_budget_consents VALUES(?,?,?)", (task_id, cap, approval_ref))


def reserve_for_claim(conn, task_id, claim_id):
    """Runs inside canonical claim transaction, never after Provider start."""
    from . import db
    if not conn.in_transaction:
        raise ContractError("reservation requires atomic claim transaction")
    item = require_current(conn, task_id)
    if item is None:
        return
    cap = conn.execute("SELECT max_micros FROM execution_budget_consents WHERE task_id=?", (task_id,)).fetchone()[0]
    account = budget_status(conn,item["project_id"])
    if not account:
        raise ContractError("Project budget missing")
    if account["reconciliation_required"]:
        raise ContractError("Project budget exhausted or awaiting reconciliation")
    if cap > account["available_micros"]:
        raise ContractError("Project budget exhausted or awaiting reconciliation")
    conn.execute("INSERT INTO execution_budget_reservations VALUES(?,?,?,?,?,NULL,'HELD',?)",
                 ("ebr_"+uuid.uuid4().hex, item["project_id"], task_id, claim_id, cap, db.now()))


def budget_status(conn, project_id):
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='execution_budget_accounts'").fetchone():
        return None
    account=conn.execute("SELECT currency,limit_micros FROM execution_budget_accounts WHERE project_id=?", (project_id,)).fetchone()
    if not account:
        return None
    used=conn.execute("SELECT COALESCE(SUM(CASE WHEN status='SETTLED' THEN actual_micros ELSE MAX(max_micros,COALESCE((SELECT SUM(c.actual_micros) FROM execution_budget_calls c WHERE c.reservation_id=r.reservation_id),0)) END),0) FROM execution_budget_reservations r WHERE project_id=?", (project_id,)).fetchone()[0]
    unknown=bool(conn.execute("SELECT 1 FROM execution_budget_reservations WHERE project_id=? AND status='UNKNOWN' LIMIT 1",(project_id,)).fetchone())
    return {"currency":account["currency"],"limit_micros":account["limit_micros"],
            "committed_micros":used,"reconciliation_required":unknown,
            "available_micros":0 if unknown else max(0,account["limit_micros"]-used)}


def begin_call(conn, task_id, claim_id, *, guaranteed_max_micros):
    quote = money(guaranteed_max_micros)
    with transaction(conn):
        require_current(conn, task_id)
        active = conn.execute("SELECT 1 FROM execution_claims WHERE task_id=? AND claim_id=? AND released_at IS NULL", (task_id, claim_id)).fetchone()
        if not active:
            raise ContractError("active canonical ExecutionClaim required")
        row = conn.execute("SELECT * FROM execution_budget_reservations WHERE task_id=? AND claim_id=? AND status='HELD'", (task_id, claim_id)).fetchone()
        if not row:
            raise ContractError("active cost reservation required")
        used = conn.execute("SELECT COALESCE(SUM(COALESCE(actual_micros,quoted_micros)),0) FROM execution_budget_calls WHERE reservation_id=?", (row["reservation_id"],)).fetchone()[0]
        if used+quote > row["max_micros"]:
            raise ContractError("Provider quote exceeds remaining reserved budget")
        call_id = "ebc_"+uuid.uuid4().hex
        conn.execute("INSERT INTO execution_budget_calls VALUES(?,?,?,NULL,NULL)", (call_id, row["reservation_id"], quote))
    return call_id


def settle_call(conn, call_id, *, actual_micros=None, usage_ref=None):
    with transaction(conn):
        row = conn.execute("SELECT * FROM execution_budget_calls WHERE call_id=?", (call_id,)).fetchone()
        if not row:
            raise ContractError("billing call is absent")
        if actual_micros is None:
            # Missing metadata, timeout and cancellation are never zero cost.
            conn.execute("UPDATE execution_budget_reservations SET status='UNKNOWN' WHERE reservation_id=? AND status<>'SETTLED'", (row["reservation_id"],))
            return
        try:
            amount = money(actual_micros)
        except ContractError:
            conn.execute("UPDATE execution_budget_reservations SET status='UNKNOWN' WHERE reservation_id=?", (row["reservation_id"],))
            return  # Invalid/unrepresentable usage is never accepted as zero.
        if not isinstance(usage_ref, str) or not usage_ref.strip():
            raise ContractError("measured Provider usage reference required")
        if row["actual_micros"] is not None:
            if (row["actual_micros"], row["usage_ref"]) != (amount, usage_ref):
                raise ContractError("settlement replay differs")
            return
        conn.execute("UPDATE execution_budget_calls SET actual_micros=?,usage_ref=? WHERE call_id=?", (amount, usage_ref, call_id))
        if amount > row["quoted_micros"]:
            conn.execute("UPDATE execution_budget_reservations SET status='UNKNOWN' WHERE reservation_id=?", (row["reservation_id"],))
            # Persist the overrun; never discard an actual charge.


def finish_claim(conn, claim_id):
    with transaction(conn):
        row = conn.execute("SELECT * FROM execution_budget_reservations WHERE claim_id=?", (claim_id,)).fetchone()
        if not row or row["status"] in {"SETTLED", "UNKNOWN"}:
            return
        calls = conn.execute("SELECT quoted_micros,actual_micros FROM execution_budget_calls WHERE reservation_id=?", (row["reservation_id"],)).fetchall()
        if any(c[1] is None or c[1] > c[0] for c in calls):
            conn.execute("UPDATE execution_budget_reservations SET status='UNKNOWN' WHERE claim_id=?", (claim_id,))
        else:
            conn.execute("UPDATE execution_budget_reservations SET status='SETTLED',actual_micros=? WHERE claim_id=?", (sum(c[1] for c in calls), claim_id))


def completion_budget_reason(conn, task_id):
    """Existing Gate's financial precondition for versioned verification only.

    A released claim is not proof of settled usage. Read the exact current
    attempt; never let a historical zero-cost reservation hide UNKNOWN usage.
    """
    from . import tasks
    item = contract(conn, task_id)
    if item is None:
        return None  # Do not reinterpret legacy Tasks as budgeted executions.
    task = tasks.resolve_task(conn, task_id)
    rows = conn.execute(
        "SELECT r.* FROM execution_budget_reservations r JOIN execution_claims c"
        " ON c.claim_id=r.claim_id AND c.task_id=r.task_id WHERE r.task_id=?"
        " AND c.attempt_number=?", (task_id, task["attempts"])).fetchall()
    if len(rows) != 1:
        return "current execution budget settlement is missing or ambiguous"
    row = rows[0]
    if row["status"] != "SETTLED" or row["actual_micros"] is None:
        return "current execution cost is unsettled; reservation must remain held"
    calls = conn.execute("SELECT quoted_micros,actual_micros,usage_ref FROM execution_budget_calls WHERE reservation_id=?",
                         (row["reservation_id"],)).fetchall()
    if (row["project_id"] != item["project_id"]
            or row["actual_micros"] > row["max_micros"]
            or any(c["actual_micros"] is None or not c["usage_ref"] or c["actual_micros"] > c["quoted_micros"] for c in calls)
            or sum(c["actual_micros"] for c in calls) != row["actual_micros"]):
        return "current execution usage evidence does not prove settlement"
    return None


def begin_provider_call(root, task_id, runtime):
    from . import db, execution_authority
    from contextlib import closing
    with closing(db.connect_readonly(Path(root))) as read:
        from . import tasks
        declared_type = tasks.validation(tasks.resolve_task(read, task_id)).get("execution_cost_type")
        if (declared_type == "CUSTOMER_SUBSCRIPTION"
                or getattr(runtime, "execution_cost_type", None) == "CUSTOMER_SUBSCRIPTION"):
            # A subscription is metered by provider entitlement/allowance, not
            # an invented zero-USD quote. No supported canonical entitlement
            # verifier/consent path is active yet. Never fall back to API funds.
            raise ContractError("Customer subscription BLOCKED: official entitlement and usage consent contract NOT_AVAILABLE; no API fallback")
        if not contract(read, task_id):
            require_current(read, task_id)
            if tasks.validation(tasks.resolve_task(read, task_id)).get("trust_root_candidate_id"):
                # Maintenance reports historically have no Project budget
                # contract. They must not bypass the explicit no-unbounded-
                # Provider rule merely because they predate customer Tasks.
                raise ContractError("TrustRoot Review BLOCKED: approved bounded maintenance Provider cost contract NOT_AVAILABLE")
            return None
    conn = db.connect(Path(root))
    try:
        require_current(conn, task_id, root)
        from . import tasks
        selected = tasks.validation(tasks.resolve_task(conn, task_id)).get("verification_profile")
        if selected and selected.get("provider_calls") == 0:
            raise ContractError("test-only profile approval does not authorize any Provider invocation, including Review")
        claim = execution_authority.active_claim_for_task(conn, task_id)
        if not claim:
            raise ContractError("Provider requires an active ExecutionClaim")
        # This is a capability of the configured adapter, NOT a UI-supplied
        # estimate. Unknown/unbounded subscription/API billing fails closed.
        quote = getattr(runtime, "guaranteed_max_cost_micros", None)
        if quote is None:
            raise ContractError("Provider billing upper bound NOT_AVAILABLE")
        return begin_call(conn, task_id, claim["claim_id"], guaranteed_max_micros=quote)
    finally:
        conn.close()


def end_provider_call(root, call_id, outcome=None):
    if call_id is None:
        return
    from . import db
    billing = (getattr(outcome, "raw", {}) or {}).get("billing", {})
    conn = db.connect(Path(root))
    try:
        if billing.get("currency") == "USD" and type(billing.get("actual_cost_micros")) is int and billing.get("usage_ref"):
            settle_call(conn, call_id, actual_micros=billing["actual_cost_micros"], usage_ref=billing["usage_ref"])
        else:
            settle_call(conn, call_id)
    finally:
        conn.close()
