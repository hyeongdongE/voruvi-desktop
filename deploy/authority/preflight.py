"""Read-only preflight for the AI worker OS-account cutover.

This deliberately does not create users, stop services, copy credentials, or
change repository/database permissions.  An administrator can inspect its
output before a separate, checkpointed maintenance operation.
"""

from __future__ import annotations

import argparse
import ast
import grp
import hashlib
import json
import os
from pathlib import Path
import pwd
import shutil
import stat
import subprocess
import sys
from datetime import datetime, timezone

if __package__:
    from .source_snapshot import SnapshotError, source_identity, verify_snapshot
    from .worker_launcher_entry import PROVIDER_BINARIES
else:
    from source_snapshot import SnapshotError, source_identity, verify_snapshot
    from worker_launcher_entry import PROVIDER_BINARIES


PRIVILEGED_GROUPS = frozenset({"sudo", "wheel", "docker", "lxd", "adm"})
PROTECTED_PATHS = (
    "_workspace",
    "_workspace/company.db",
    "_workspace/harness.db",
    "_workspace/web_operator_auth.db",
)
INSTALLED_LAUNCHER = Path("/usr/local/libexec/aicompany-worker-launch")

# Static classification is intentionally independent of whether the site is
# still present.  A newly discovered subprocess must become UNCLASSIFIED and
# block admission; no absence-of-pattern heuristic can certify Worker UID.
EXECUTION_SITE_POLICY = {
    ("supervisor/runner.py", "_run_tests"): "LEGACY_ONLY_TO_REMOVE",
    ("supervisor/pipeline.py", "_check_tests"): "LEGACY_ONLY_TO_REMOVE",
    ("supervisor/pipeline.py", "_run_suite"): "LEGACY_ONLY_TO_REMOVE",
    ("supervisor/analyze.py", "_tracked"): "LEGACY_ONLY_TO_REMOVE",
    ("supervisor/analyze.py", "_head"): "LEGACY_ONLY_TO_REMOVE",
    ("supervisor/workspace.py", "is_dirty"): "LEGACY_ONLY_TO_REMOVE",
    ("supervisor/workspace.py", "head"): "LEGACY_ONLY_TO_REMOVE",
    ("supervisor/workspace.py", "changed_files"): "LEGACY_ONLY_TO_REMOVE",
    ("supervisor/adapters/codex.py", "_run_once"): "LEGACY_ONLY_TO_REMOVE",
    ("supervisor/adapters/claude_code.py", "run"): "LEGACY_ONLY_TO_REMOVE",
    ("supervisor/adapters/base.py", "bounded_native_process"): "REQUIRES_CALLER_ISOLATION",
    ("registry/probes.py", "_judge_implement"): "NOT_REACHABLE_FROM_WORKER_RESULT",
    ("registry/probes.py", "_judge_frontend"): "NOT_REACHABLE_FROM_WORKER_RESULT",
    ("registry/probes.py", "_judge_writer"): "NOT_REACHABLE_FROM_WORKER_RESULT",
    ("context_efficiency/broker.py", "run"): "NOT_REACHABLE_FROM_WORKER_RESULT",
    ("harness/plane.py", "run"): "MUST_RUN_AS_WORKER",
    ("harness/mutation_safety.py", "run_weakened"): "MUST_RUN_AS_WORKER",
    ("harness/validate.py", "_run"): "MUST_RUN_AS_WORKER",
    ("harness/cli.py", "cmd_test_run"): "MUST_RUN_AS_WORKER",
    ("harness/isolate.py", "run_suite"): "MUST_RUN_AS_WORKER",
    ("harness/evolve.py", "gate_regression"): "MUST_RUN_AS_WORKER",
    ("harness/tools.py", "gate_unit"): "MUST_RUN_AS_WORKER",
    ("harness/tools.py", "gate_integration"): "MUST_RUN_AS_WORKER",
}


def _execution_boundary(root: Path) -> dict:
    """Read-only static triage; absence of a pattern is never UID proof."""
    findings = []
    classified = []
    targets = {
        "supervisor/runner.py": {"_run_tests"},
        "supervisor/pipeline.py": {"_check_tests", "_run_suite"},
        "supervisor/analyze.py": {"_tracked", "_head"},
        "supervisor/workspace.py": {"is_dirty", "head", "changed_files"},
        "supervisor/adapters/codex.py": {"run", "_run_once"},
        "supervisor/adapters/claude_code.py": {"run"},
        "supervisor/adapters/base.py": {"bounded_native_process"},
        "registry/probes.py": {"_judge_implement", "_judge_frontend",
                                "_judge_test_engineer", "_judge_writer"},
        "harness/plane.py": {"run"},
        "harness/mutation_safety.py": {"run_weakened"},
        "harness/validate.py": {"_run"},
        "harness/cli.py": {"cmd_test_run"},
        "harness/isolate.py": {"run_suite"},
        "harness/evolve.py": {"gate_regression"},
        "harness/tools.py": {"gate_unit", "gate_integration"},
        "context_efficiency/broker.py": {"run"},
    }
    for relative, functions in targets.items():
        path = root / relative
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError):
            findings.append(f"{relative}: SOURCE_NOT_INSPECTABLE")
            continue
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                    or node.name not in functions:
                continue
            if any(isinstance(child, ast.Call)
                   and isinstance(child.func, ast.Attribute)
                   and isinstance(child.func.value, ast.Name)
                   and child.func.value.id == "subprocess"
                   and child.func.attr in {"run", "Popen", "call", "check_output"}
                   for child in ast.walk(node)):
                findings.append(f"{relative}:{node.lineno}:{node.name}: TRUSTED_SUBPROCESS")
                classified.append({"site": f"{relative}:{node.name}",
                                   "classification": EXECUTION_SITE_POLICY.get(
                                       (relative, node.name), "UNCLASSIFIED")})
    unresolved = [site for site in classified if site["classification"] in
                  {"MUST_RUN_AS_WORKER", "REQUIRES_CALLER_ISOLATION", "UNCLASSIFIED"}]
    return {
        "status": "FAIL" if unresolved or findings else "NOT_RUN",
        "known_trusted_subprocess_sites": findings,
        "classified_sites": classified,
        "unresolved_sites": unresolved,
        "worker_uid_provider_proof": "NOT_RUN",
        "worker_uid_test_proof": "NOT_RUN",
        "worker_uid_promotion_validation_proof": "NOT_RUN",
        "no_trusted_worker_import_proof": "NOT_RUN",
        "privilege_inversion_adversarial_proof": "NOT_RUN",
    }


def _identity(name: str) -> dict | None:
    try:
        account = pwd.getpwnam(name)
    except KeyError:
        return None
    groups = sorted(
        group.gr_name for group in grp.getgrall()
        if name in group.gr_mem or group.gr_gid == account.pw_gid
    )
    return {"uid": account.pw_uid, "gid": account.pw_gid, "groups": groups,
            "privileged_groups": sorted(PRIVILEGED_GROUPS.intersection(groups))}


def _path(path: Path) -> dict:
    try:
        info = path.stat()
    except FileNotFoundError:
        return {"exists": False}
    return {"exists": True, "uid": info.st_uid, "gid": info.st_gid,
            "mode": oct(info.st_mode & 0o777)}


def _provider_file(path: Path) -> dict:
    """Metadata only: no CLI execution, auth probing, file content or hashing.

    This observes an installation, not a vendor signature or launch grant.
    An operator-owned valid executable is not a trusted Worker installation.
    """
    result = {"path": str(path), "state": "MISSING", "issues": [],
              "vendor_authenticity": "NOT_VERIFIED"}
    try:
        resolved = path.resolve(strict=True)
        info = resolved.stat()
        result.update(resolved_path=str(resolved), uid=info.st_uid,
                      gid=info.st_gid, mode=oct(stat.S_IMODE(info.st_mode)))
        if not stat.S_ISREG(info.st_mode) or not info.st_mode & 0o111:
            result["issues"].append("NOT_REGULAR_EXECUTABLE")
        if info.st_mode & 0o022:
            result["issues"].append("EXECUTABLE_GROUP_OR_OTHER_WRITABLE")
        if path.is_symlink():
            result["issues"].append("ENTRY_SYMLINK_NOT_FIXED_LAUNCHER_TARGET")
        if info.st_uid != 0:
            result["issues"].append("EXECUTABLE_NOT_ROOT_OWNED")
        mutable = []
        # Inspect both lexical and resolved parents: neither entry replacement
        # nor resolved target replacement is safe under a mutable parent.
        for parent in dict.fromkeys((*path.parents, *resolved.parents)):
            meta = parent.lstat()
            if (not stat.S_ISDIR(meta.st_mode) or meta.st_uid != 0
                    or meta.st_mode & 0o022):
                mutable.append(str(parent))
        if mutable:
            result["issues"].append("MUTABLE_OR_NON_ROOT_PARENT")
        result["mutable_parents"] = mutable
        result["state"] = "UNSAFE_FOR_WORKER" if result["issues"] else "PRESENT_UNVERIFIED"
    except FileNotFoundError:
        pass
    except (OSError, RuntimeError):
        result.update(state="NOT_INSPECTABLE", issues=["METADATA_UNAVAILABLE"])
    return result


def provider_readiness() -> dict:
    """Read-only local operator diagnosis. Never admits a Worker or Provider.

    Fixed OS identities/paths only, no caller-supplied root or credentials.
    Source code alone cannot attest Claim leases, resource limits or teardown.
    """
    worker = _identity("aicompany-worker")
    trusted = _identity("aicompany")
    worker_state = "MISSING" if worker is None else "PRESENT_UNVERIFIED"
    if worker and (worker["uid"] == 0 or worker["privileged_groups"]
                   or trusted and worker["uid"] == trusted["uid"]):
        worker_state = "REJECTED_IDENTITY"
    providers = []
    for name in ("claude", "codex"):
        entry = shutil.which(name)
        providers.append({"provider": name,
            "operator_installation": _provider_file(Path(entry)) if entry else {"state": "MISSING"},
            "worker_installation": _provider_file(PROVIDER_BINARIES[name]),
            "authentication": "NOT_PROBED", "live": "BLOCKED"})
    files_present = (worker_state == "PRESENT_UNVERIFIED" and
        all(row["worker_installation"]["state"] == "PRESENT_UNVERIFIED" for row in providers))
    launcher = _provider_file(INSTALLED_LAUNCHER)
    return {"scope": "THIS_CONTROL_PLANE_SERVER_NOT_CUSTOMER_DEVICE",
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "worker": {"state": worker_state, "identity": worker},
        "launcher": launcher,
        "os_preparation": "FILES_PRESENT_ACCESS_PROOF_SEPARATE" if files_present else "INCOMPLETE_OR_UNSAFE",
        "launcher_validation": "BLOCKED_NOT_INSTALLED" if launcher["state"] == "MISSING" else "NOT_RUN",
        "dedicated_uid_test": "NOT_RUN",
        "next_action": "ADMINISTRATOR_TEST_EXECUTION_REQUIRED" if files_present else "COMPLETE_OS_PREPARATION",
        "workspace": _path(Path("/srv/ai-company/worker-runs")),
        "providers": providers, "launch_allowed": False,
        "claim_context_admission": "NOT_PROVEN",
        "canonical_task_worker": {"implementation":"STAGED_DEVELOPMENT_TRANSPORT",
            "uid996_e2e":"NOT_RUN","production_activation":"NOT_ENABLED",
            "next_action":"ADMINISTRATOR_ONE_TIME_CANONICAL_TEST_REQUIRED"},
        "resource_and_cross_uid_teardown": "NOT_PROVEN",
        "worker_access_probe": "NOT_RUN",
        "credential_isolation": "NOT_PROVEN_DO_NOT_PROVISION_CUSTOMER_AUTH",
        "provider_live_authorization": "NOT_GRANTED",
        "actual_provider_execution": "NOT_RUN", "independent_review": "NOT_RUN",
        "gate": "NOT_EVALUATED_BY_DIAGNOSTIC"}


def public_provider_readiness() -> dict:
    """Allowlisted operator UI projection; no paths, UIDs, groups or secrets."""
    value = provider_readiness()
    return {k: v for k, v in value.items() if k not in {"worker", "launcher", "workspace", "providers"}} | {
        "worker": value["worker"]["state"], "launcher": value["launcher"]["state"],
        "workspace": "PRESENT_UNVERIFIED" if value["workspace"]["exists"] else "MISSING",
        "providers": [{"provider": row["provider"],
            "operator_installation": row["operator_installation"]["state"],
            "worker_installation": row["worker_installation"]["state"],
            "authentication": row["authentication"], "live": row["live"]}
            for row in value["providers"]]}


def _mode_writable_by(path: dict, identity: dict) -> bool:
    if not path["exists"]:
        return False
    mode = int(path["mode"], 8)
    if path["uid"] == identity["uid"]:
        return bool(mode & 0o200)
    group_ids = {identity["gid"]}
    group_ids.update(grp.getgrnam(name).gr_gid for name in identity["groups"])
    return ((path["gid"] in group_ids and bool(mode & 0o020))
            or bool(mode & 0o002))


def _git(root: Path, *args: str) -> str:
    env = {"PATH": "/usr/bin:/bin", "HOME": "/nonexistent",
           "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
           "GIT_OPTIONAL_LOCKS": "0"}
    result = subprocess.run(("/usr/bin/git", "-c", "core.fsmonitor=false",
                             "-c", "core.hooksPath=/dev/null", *args),
                            cwd=root, env=env, check=True, text=True,
                            capture_output=True)
    return result.stdout.strip()


def _processes() -> dict[str, list[int]]:
    """Report only process IDs, never command arguments or credentials."""
    found: dict[str, list[int]] = {name: [] for name in
                                   ("codex", "claude", "web", "dispatcher")}
    for entry in Path("/proc").iterdir():
        if not entry.name.isdecimal():
            continue
        try:
            argv = (entry / "cmdline").read_bytes().split(b"\0")
        except (OSError, PermissionError):
            continue
        if not argv or not argv[0]:
            continue
        command = Path(os.fsdecode(argv[0])).name.lower()
        arguments = b" ".join(argv).decode("utf-8", "replace")
        kind = None
        if "harness.dispatcher" in arguments:
            kind = "dispatcher"
        elif "web_control_plane" in arguments:
            kind = "web"
        elif "claude" in command:
            kind = "claude"
        elif command == "codex" or command == "codex-code-mode-host":
            kind = "codex"
        if kind is not None:
            found[kind].append(int(entry.name))
    return {kind: sorted(pids) for kind, pids in found.items()}


def _promotion_api(root: Path) -> dict:
    """Static availability only; this does not claim a successful promotion."""
    path = root / "harness" / "promotion.py"
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return {"api_present": False, "end_to_end_proven": False}
    functions = {node.name for node in tree.body
                 if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
    required = {"register", "load_candidate", "promote", "recover_incomplete"}
    return {"api_present": required <= functions,
            "end_to_end_proven": False,
            "required_functions": sorted(required)}


def _worker_probe(root: Path, worker_name: str, worker: dict | None,
                  workspace: Path, trusted_home: Path) -> dict:
    if worker is None:
        return {"status": "NOT_RUN", "reason": "WORKER_ACCOUNT_NOT_INSTALLED"}
    script = Path(__file__).with_name("worker_probe.py")
    arguments = (str(script), "--root", str(root), "--workspace", str(workspace),
                 "--trusted-home", str(trusted_home), "--expected-uid",
                 str(worker["uid"]))
    if os.geteuid() == 0:
        launcher = shutil.which("runuser")
        if launcher is None:
            return {"status": "NOT_RUN", "reason": "RUNUSER_UNAVAILABLE"}
        command = (launcher, "-u", worker_name, "--", sys.executable, *arguments)
    elif os.geteuid() == worker["uid"]:
        command = (sys.executable, *arguments)
    else:
        return {"status": "NOT_RUN", "reason": "ADMIN_CROSS_UID_EXECUTION_REQUIRED"}
    try:
        done = subprocess.run(command, capture_output=True, text=True,
                              timeout=30, check=False, cwd="/",
                              env={"PATH":"/usr/sbin:/usr/bin:/bin", "HOME":"/nonexistent",
                                   "LANG":"C.UTF-8"})
        result = json.loads(done.stdout)
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return {"status": "FAIL", "reason": "WORKER_PROBE_EXECUTION_FAILED"}
    return {"status": "PASS" if done.returncode == 0 and result.get("pass")
            else "FAIL", "result": result}


def inspect(root: Path, *, worker_name: str = "aicompany-worker",
            worker_workspace: Path = Path("/srv/ai-company/worker-runs"),
            snapshot: Path | None = None,
            probe_workspace: Path | None = None) -> dict:
    root = root.resolve(strict=True)
    worker = _identity(worker_name)
    processes = _processes()
    dirty_paths = _git(root, "status", "--porcelain", "--untracked-files=all")
    protected = {name: _path(root / name) for name in PROTECTED_PATHS}
    trusted_root = _path(root)
    worker_workspace = worker_workspace.absolute()
    workspace = _path(worker_workspace)
    try:
        identity = source_identity(root)
        source = {"status": "CAPTURABLE", "head": identity["head"],
                  "source_sha256": identity["source_sha256"],
                  "file_count": identity["file_count"]}
        if snapshot is not None:
            staged = verify_snapshot(snapshot, expected=identity)
            source["status"] = "EXACT_SNAPSHOT_STAGED"
            source["snapshot_path"] = str(snapshot.resolve(strict=True))
            source["snapshot_created_at"] = staged["created_at"]
    except (SnapshotError, OSError, subprocess.CalledProcessError) as exc:
        source = {"status": "FAIL", "reason": str(exc)}
    promotion = _promotion_api(root)
    execution_boundary = _execution_boundary(root)
    code_boundary = {
        "status": "FAIL" if execution_boundary["unresolved_sites"] else "NOT_RUN",
        "provider_isolated_route": ("PRESENT" if (root / "supervisor/adapters/isolated_worker.py").is_file()
                                    else "MISSING"),
        "provider_start_receipt": ("PRESENT" if (root / "deploy/authority/worker_launcher_entry.py").is_file()
                                   and (root / "deploy/authority/launch_client.py").is_file()
                                   else "MISSING"),
        "runtime_assignment_worker_identity": ("PRESENT" if
             (root / "supervisor/runtime_assignment.py").is_file() else "MISSING"),
        "promotion_expected_source_cas": ("PRESENT" if
             (root / "harness/promotion.py").is_file() else "MISSING"),
        "promotion_worker_uid_validation": "FAIL",
        "isolated_promotion_guard": "FAIL_CLOSED",
        "all_reachable_repository_execution_as_worker": "NOT_PROVEN",
        "source_race_full_promotion_e2e": "NOT_RUN",
    }
    bridge_available = (root / "deploy/authority/worker_workspace.py").is_file()
    launch_client_available = (root / "deploy/authority/launch_client.py").is_file()
    project_route_available = (root / "supervisor/project_execution.py").is_file()
    launcher_source = root / "deploy/authority/worker_launcher_entry.py"
    launcher_source_available = launcher_source.is_file()
    try:
        launcher_info = INSTALLED_LAUNCHER.lstat()
        launcher_installed = (stat.S_ISREG(launcher_info.st_mode)
                              and launcher_info.st_uid == 0
                              and stat.S_IMODE(launcher_info.st_mode) & 0o111
                              and not stat.S_IMODE(launcher_info.st_mode) & 0o022)
    except FileNotFoundError:
        launcher_installed = False
    launcher_source_match = False
    if launcher_installed and launcher_source_available:
        launcher_source_match = (hashlib.sha256(INSTALLED_LAUNCHER.read_bytes()).digest()
                                 == hashlib.sha256(launcher_source.read_bytes()).digest())
    metadata_home = root / "_workspace" / "worker-isolation" / "workspaces"
    active_workspaces = []
    if metadata_home.is_dir():
        for path in metadata_home.glob("wrk_*.json"):
            try:
                item = json.loads(path.read_text(encoding="utf-8"))
                if item.get("disposition") in {"PREPARED", "RUNNING",
                                               "RECOVERY_REQUIRED"}:
                    active_workspaces.append(item.get("workspace_id"))
            except (OSError, ValueError):
                active_workspaces.append("INVALID_RECORD")
    trusted_home = Path(pwd.getpwuid(trusted_root["uid"]).pw_dir)
    if probe_workspace is None:
        cross_uid = {"status": "NOT_RUN", "reason":
                     "WORKER_ACCOUNT_NOT_INSTALLED" if worker is None
                     else "DEDICATED_PROBE_WORKSPACE_REQUIRED"}
    else:
        probe_workspace = probe_workspace.absolute()
        if (probe_workspace.parent != worker_workspace
                or not probe_workspace.name.startswith("wrk_")):
            cross_uid = {"status": "FAIL", "reason": "INVALID_PROBE_WORKSPACE"}
        else:
            cross_uid = _worker_probe(root, worker_name, worker,
                                      probe_workspace, trusted_home)
    warnings = []
    if worker is None:
        warnings.append("WORKER_ACCOUNT_NOT_INSTALLED")
    elif worker["privileged_groups"]:
        warnings.append("WORKER_HAS_PRIVILEGED_GROUP")
    if worker is not None and _mode_writable_by(trusted_root, worker):
        warnings.append("WORKER_CAN_WRITE_TRUSTED_ROOT")
    if worker is not None and any(
            _mode_writable_by(path, worker) for path in protected.values()):
        warnings.append("WORKER_CAN_WRITE_PROTECTED_STATE")
    if not workspace["exists"]:
        warnings.append("WORKER_WORKSPACE_NOT_INSTALLED")
    elif worker is not None and _mode_writable_by(workspace, worker):
        warnings.append("WORKER_CAN_RENAME_WORKSPACE_ROOT")
    if cross_uid["status"] != "PASS":
        warnings.append("CROSS_UID_PERMISSION_PROBE_NOT_PASSED")
    if source["status"] != "EXACT_SNAPSHOT_STAGED":
        warnings.append("EXACT_SOURCE_SNAPSHOT_NOT_STAGED")
    if not promotion["api_present"]:
        warnings.append("SANCTIONED_PROMOTION_API_UNAVAILABLE")
    if not promotion["end_to_end_proven"]:
        warnings.append("SANCTIONED_PROMOTION_E2E_NOT_PROVEN")
    if not (bridge_available and launch_client_available and project_route_available
            and launcher_source_available):
        warnings.append("WORKER_RUNTIME_SOURCE_INCOMPLETE")
    if execution_boundary["status"] != "PASS":
        warnings.append("TRUSTED_CODE_EXECUTION_BOUNDARY_NOT_PROVEN")
    if code_boundary["status"] != "PASS":
        warnings.append("CODE_SIDE_ISOLATION_NOT_READY")
    if not launcher_installed:
        warnings.append("ROOT_OWNED_LAUNCHER_NOT_INSTALLED")
    elif not launcher_source_match:
        warnings.append("INSTALLED_LAUNCHER_SOURCE_MISMATCH")
    if processes["codex"] or processes["claude"]:
        warnings.append("PROVIDER_SESSIONS_REQUIRE_CHECKPOINT")
    if processes["web"] or processes["dispatcher"]:
        warnings.append("SERVICES_REQUIRE_MAINTENANCE_STOP")
    return {
        "schema_version": 1,
        "read_only": True,
        "root": str(root),
        "head": _git(root, "rev-parse", "HEAD"),
        "branch": _git(root, "branch", "--show-current"),
        "dirty_path_count": len(dirty_paths.splitlines()),
        "trusted_runtime_uid": trusted_root.get("uid"),
        "worker_name": worker_name,
        "worker": worker,
        "worker_workspace": {"path": str(worker_workspace), **workspace},
        "protected_paths": protected,
        "active_processes": processes,
        "source_snapshot": source,
        "sanctioned_promotion": promotion,
        "trusted_code_execution_boundary": execution_boundary,
        "code_readiness": {
            "CODE_BOUNDARY": code_boundary,
            "OS_BOUNDARY": {"status": "USER_ACTION_REQUIRED" if worker is None
                            else cross_uid["status"],
                            "reason": "INSTALL_DEFERRED_UNTIL_CODE_READY"
                            if worker is None and code_boundary["status"] != "PASS"
                            else "ACTUAL_CROSS_UID_PROOF_REQUIRED"},
            "PROVIDER_BOUNDARY": {"status": "NOT_RUN",
                                  "cross_uid_provider": "NOT_RUN"},
            "RUNTIMEASSIGNMENT_BOUNDARY": {"status": "NOT_RUN",
                "actual_worker_process": "NOT_RUN"},
            "PROMOTION_BOUNDARY": {"status": "FAIL",
                "worker_uid_validation": "NOT_IMPLEMENTED",
                "source_cas_unit": "PRESENT_BUT_NOT_E2E"},
            "RECOVERY_BOUNDARY": {"status": "NOT_RUN",
                "orphan_child_recovery": "NOT_RUN"},
        },
        "worker_runtime": {
            "bridge_source": "PASS" if bridge_available else "FAIL",
            "bounded_launch_client_source": ("PRESENT" if launch_client_available else "MISSING"),
            "project_test_route_source": ("PRESENT" if project_route_available else "MISSING"),
            "launcher_source": "PASS" if launcher_source_available else "FAIL",
            "root_owned_launcher": "PASS" if launcher_installed else "USER_ACTION_REQUIRED",
            "installed_launcher_matches_source": ("PASS" if launcher_source_match
                                                  else "FAIL" if launcher_installed
                                                  else "NOT_RUN"),
            "provider_execution": "NOT_RUN",
            "provider_auth": "NOT_RUN",
            "runtime_assignment": "NOT_RUN",
            "provider_process_identity_binding": "NOT_RUN",
            "child_process_containment": "NOT_RUN",
            "promotion_validation_worker_uid": "NOT_RUN",
            "source_race_promotion": "NOT_RUN",
            "crash_recovery": "NOT_RUN",
            "rollback_rehearsal": "NOT_RUN",
            "service_route": "LEGACY",
            "active_workspace_ids": active_workspaces,
        },
        "cross_uid_probe": cross_uid,
        "production_service_cutover_ready": not any(processes.values()),
        "warnings": warnings,
        # This is intentionally not an authority/isolation verdict.  The
        # actual cutover still requires administrator installation and a
        # cross-UID adversarial test before Phase 1 can pass.
        "preflight_clear": not warnings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--worker-name", default="aicompany-worker")
    parser.add_argument("--worker-workspace", type=Path,
                        default=Path("/srv/ai-company/worker-runs"))
    parser.add_argument("--snapshot", type=Path)
    parser.add_argument("--probe-workspace", type=Path,
                        help="one prepared Worker-owned wrk_* directory, not the root")
    parser.add_argument("--require-pass", action="store_true",
                        help="exit nonzero unless every preflight condition passes")
    parser.add_argument("--provider-readiness", action="store_true",
                        help="metadata-only local Provider/Worker diagnosis; no admission or auth probe")
    args = parser.parse_args()
    if args.provider_readiness:
        print(json.dumps(provider_readiness(), indent=2, sort_keys=True))
        return 1 if args.require_pass else 0  # Observation is never admission.
    result = inspect(args.root, worker_name=args.worker_name,
                     worker_workspace=args.worker_workspace,
                     snapshot=args.snapshot,
                     probe_workspace=args.probe_workspace)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 1 if args.require_pass and not result["preflight_clear"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
