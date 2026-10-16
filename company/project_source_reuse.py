"""Read-only proof of an already promoted current customer source.

This proof allows a new execution to inspect existing bytes. It is not completion
evidence: the new execution still needs its own tests and independent Review.
"""
from pathlib import Path
import sqlite3

from .adapters.engineering import (
    canonical_harness_readonly, harness_durable as durable,
    harness_fingerprint as fingerprint, harness_source_root,
)


def promoted_source_proof(root: Path, task_id: int, *, link_id: str | None = None) -> dict | None:
    root = Path(root).resolve()
    hc = canonical_harness_readonly(root)
    cc = None
    try:
        source = harness_source_root.for_task(hc, root, task_id)
        if source == root:
            return None
        owner = hc.execute(
            "SELECT p.project_id FROM task_execution_policies b JOIN execution_policies p "
            "ON p.policy_ref=b.policy_ref AND p.policy_version=b.policy_version WHERE b.task_id=?",
            (task_id,)).fetchone()
        current = fingerprint.worktree_fingerprint(source, project_source=True)
        from .delivery_spine import artifact_link, _handoff_provenance
        from .adapters.engineering import harness_gate
        # Authority is the control-plane store, not an overridable path
        # returned by an unprotected Company storage convenience function.
        cc = sqlite3.connect((root / "_workspace" / "company.db").as_uri() + "?mode=ro", uri=True)
        cc.row_factory = sqlite3.Row
        cc.execute("PRAGMA query_only=ON")
        project = cc.execute("SELECT project_id FROM project_work_requests WHERE task_id=?", (task_id,)).fetchone()
        if (project is None or owner is None
                or (owner[0] is not None and owner[0] != project[0])):
            return None
        rows = cc.execute(
            "SELECT a.* FROM project_artifact_links a WHERE a.project_id=? "
            "AND a.origin='SUPERVISOR_HANDOFF' AND a.logical_kind IN "
            "('BACKEND_IMPLEMENTATION','FRONTEND_IMPLEMENTATION','IMPLEMENTATION') "
            "AND a.project_source_fingerprint=? AND a.producer_task_id!=? "
            "AND a.version=(SELECT MAX(b.version) FROM project_artifact_links b "
            "WHERE b.project_id=a.project_id AND b.logical_kind=a.logical_kind) "
            "ORDER BY a.created_at DESC", (project[0], current, task_id)).fetchall()
        assignments = durable.list_runtime_assignments(root=root)
        for row in rows:
            if link_id is not None and row['link_id'] != link_id:
                continue
            prior_task = hc.execute("SELECT status FROM tasks WHERE id=?", (row['producer_task_id'],)).fetchone()
            if prior_task is None or prior_task[0] != 'COMPLETED':
                continue
            if not harness_gate.evaluate(hc, row['producer_task_id'], root).ok:
                continue
            link = artifact_link(cc, root, row['link_id'])
            if harness_source_root.for_task(hc, root, link['producer_task_id']) != source:
                continue
            matches = [a for a in assignments if a.get('assignment_id') == link['producer_assignment_id']]
            if len(matches) != 1:
                continue
            prior = matches[0]
            if (prior.get('task_id') != link['producer_task_id'] or prior.get('role') != 'WORKER'
                    or prior.get('lifecycle') != durable.RUNTIME_ENDED
                    or prior.get('terminal_status') != 'COMPLETED' or prior.get('provider_failure')
                    or prior.get('project_source_root') != str(source)
                    or prior.get('project_source_end_fingerprint') != current):
                continue
            _handoff_provenance(root, hc, task_id=link['producer_task_id'],
                assignment_id=prior['assignment_id'], handoff_path=link['handoff_path'],
                artifact_id=link['artifact_id'], run_root=source)
            return {'kind': 'PROMOTED_PROJECT_SOURCE', 'project_id': project[0],
                    'producer_task_id': link['producer_task_id'], 'artifact_link_id': link['link_id'],
                    'assignment_id': prior['assignment_id'], 'source_fingerprint': current,
                    'project_source_root': str(source)}
        return None
    except (OSError, ValueError, sqlite3.Error):
        return None  # unavailable/malformed provenance never falls back to Company source
    finally:
        if cc is not None:
            cc.close()
        hc.close()
