"""Finite administrator TEST; reuses the existing verification sandbox worker.

Default is PLAN_ONLY. No sudo/login/vendor/Company DB/imports or permanent unit
installation. --run requires root, only six literal TEST fixtures and random
transient units, and never represents canonical Task/Claim/Review completion.
Freeze/hash-check this script before an administrator executes it as root.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import select
import selectors
import stat
import subprocess
import tempfile
import time
import uuid

ROOT = Path("/srv/ai-company/repo")
PINS = {"verification_sandbox.py": "6d3f2c15f0f2e0daf1b3c4ba37605c5c9b385b469d2ee50453e934dde87e4c35",
        "verification_test_runner.py": "69870d8448e5ca71f32681b7a8d0f15c66079d733453ff67fd412bed3e5e7884"}
CASES = ("pass", "failure", "empty", "timeout", "memory", "cancel_detached")
BOOTSTRAP = r'''import json,os,pathlib,runpy,subprocess,sys,tempfile
assert os.getuid()==os.geteuid()==996 and os.getgid()==988
assert not os.getgroups() or set(os.getgroups()) <= {988}
cg=pathlib.Path('/sys/fs/cgroup')/pathlib.Path('/proc/self/cgroup').read_text().split('0::',1)[1].strip().lstrip('/')
meta={'uid':os.getuid(),'gid':os.getgid(),'cgroup':str(cg),
 'memory':(cg/'memory.max').read_text().strip(),'pids':(cg/'pids.max').read_text().strip(),
 'cpu':(cg/'cpu.max').read_text().strip()}
assert meta['memory']=='268435456' and meta['pids']=='16'
quota,period=map(int,meta['cpu'].split());assert quota/period <= .5
with tempfile.TemporaryDirectory(prefix='TEST-NOT-A-CREDENTIAL-') as temp:
 p=pathlib.Path(temp)/'synthetic';p.write_text('TEST ONLY');p.chmod(0o600)
 child=subprocess.run(['/usr/bin/python3','-I','-c',
  'import pathlib,sys;assert pathlib.Path(sys.argv[1]).read_text()=="TEST ONLY"',str(p)],check=True)
 meta['same_uid_0600_readable']=True
print('WORKER_TEST_BOOTSTRAP:'+json.dumps(meta),flush=True)
module=runpy.run_path(str(pathlib.Path(__file__).with_name('verification_sandbox.py')),run_name='worker_test_library')
module['worker'](sys.argv[1])
'''
BASE = '''import os,socket,unittest
class Boundary(unittest.TestCase):
 def test_boundary(self):
  self.assertEqual(os.getuid(),996)
  self.assertFalse(any(os.path.exists(p) for p in ('/srv','/home','/run','/sys','/etc')))
  self.assertNotIn('DBUS_SESSION_BUS_ADDRESS',os.environ)
  with self.assertRaises(OSError): socket.create_connection(('1.1.1.1',443),timeout=.1)
  with self.assertRaises(OSError): open('/source/forbidden','w')
'''
PAYLOADS = {
    "pass": BASE,
    "failure": BASE.replace('self.assertEqual(os.getuid(),996)', 'self.fail("intentional TEST failure")'),
    "empty": "import unittest\n",
    "timeout": "import unittest\nclass Wait(unittest.TestCase):\n def test_wait(self):\n  while True: pass\n",
    "memory": "import unittest\nclass Memory(unittest.TestCase):\n def test_memory(self):\n  chunks=[]\n  while True: chunks.append(bytearray(16*1024*1024))\n",
    "cancel_detached": '''import json,os,pathlib,time,unittest
def identity():
 fields=pathlib.Path('/proc/self/stat').read_text().rsplit(')',1)[1].split()
 return {'ns_pid':os.getpid(),'parent_ns_pid':os.getppid(),'session_id':os.getsid(0),
  'start_ticks':int(fields[19]),'pid_namespace':os.readlink('/proc/self/ns/pid')}
class Detached(unittest.TestCase):
 def test_detached(self):
  print('',flush=True)
  print('CANCEL_PARENT_READY:'+json.dumps(identity()),flush=True)
  if os.fork()==0:
   os.setsid()
   print('',flush=True)
   print('DETACHED_CHILD_READY:'+json.dumps(identity()),flush=True)
   while True: time.sleep(1)
  while True: time.sleep(1)
''',
}

UNIT_RE = re.compile(r"ai-worker-validation-[0-9a-f]{32}\.service\Z")


def _unit_state(unit):
    if not UNIT_RE.fullmatch(unit):
        raise ValueError("Only this validator's exact UUID TEST unit")
    done = subprocess.run(["/usr/bin/systemctl", "show", unit, *["--property=" + key for key in (
        "Id", "LoadState", "ActiveState", "SubState", "MainPID", "ControlGroup", "InvocationID", "Result")]],
        capture_output=True, text=True, timeout=5, check=False,
        env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"})
    if len(done.stdout) > 16384:
        raise ValueError("Unit state exceeds bound")
    value = dict(line.split("=",1) for line in done.stdout.splitlines() if "=" in line)
    if value.get("Id") != unit or (done.returncode and value.get("LoadState") != "not-found"):
        raise ValueError("Unit state unavailable or substituted")
    return value


def _process_identity(pid):
    """Kernel identity only; never cmdline, environment, credentials or signals."""
    proc = Path("/proc") / str(pid)
    first = (proc / "stat").read_text().rsplit(")",1)[1].split()
    status = dict(line.split(":",1) for line in (proc / "status").read_text().splitlines() if ":" in line)
    result = {"pid": pid, "start_ticks": int(first[19]), "state": first[0],
        "parent_pid": int(first[1]), "session_id": int(first[3]),
        "uids": list(map(int,status["Uid"].split())), "ns_pids": list(map(int,status["NSpid"].split())),
        "pid_namespace": os.readlink(proc / "ns/pid"),
        "cgroup": (proc / "cgroup").read_text().split("0::",1)[1].strip()}
    second = (proc / "stat").read_text().rsplit(")",1)[1].split()
    if result["start_ticks"] != int(second[19]):
        raise ValueError("PID identity changed while observing")
    return result


def _pidfd_ready(fd):
    poll = select.poll(); poll.register(fd, select.POLLIN)
    events = poll.poll(0)
    if any(flags & select.POLLNVAL for _,flags in events):
        raise ValueError("Invalid process witness descriptor")
    return any(flags & select.POLLIN for _,flags in events)


def _cgroup_snapshot(group):
    try:
        info = group.lstat()
    except FileNotFoundError:
        return {"path":str(group), "status":"REMOVED", "pids":[]}
    if not stat.S_ISDIR(info.st_mode):
        raise ValueError("Cgroup replaced by non-directory")
    events = dict(line.split() for line in (group / "cgroup.events").read_text().splitlines())
    pids = set(); directories = 0
    def unreadable(exc):
        raise exc
    for current, dirs, _ in os.walk(group, followlinks=False, onerror=unreadable):
        directories += 1
        if directories > 64 or any((Path(current)/name).is_symlink() for name in dirs):
            raise ValueError("Unexpected cgroup tree")
        pids.update(int(pid) for pid in (Path(current)/"cgroup.procs").read_text().split())
        if len(pids) > 64:
            raise ValueError("Unexpected TEST process count")
    after = group.lstat()
    if (info.st_dev,info.st_ino) != (after.st_dev,after.st_ino):
        raise ValueError("Cgroup identity changed while observing")
    if events.get("populated") not in ("0","1"):
        raise ValueError("Missing recursive cgroup population state")
    return {"path":str(group), "directory_identity":[info.st_dev,info.st_ino],
        "status":"EMPTY" if events["populated"] == "0" and not pids else "POPULATED",
        "populated":int(events["populated"]), "pids":sorted(pids)}


def _marker_process(marker, processes):
    required = ("ns_pid","parent_ns_pid","session_id","start_ticks")
    if (not isinstance(marker,dict) or any(type(marker.get(k)) is not int or marker[k] < 0 for k in required)
            or not marker["ns_pid"] or not marker["start_ticks"]
            or not re.fullmatch(r"pid:\[\d+\]",str(marker.get("pid_namespace")))):
        raise ValueError("Malformed fixture process marker")
    matches = [p for p in processes if p["ns_pids"][-1] == marker["ns_pid"]
        and p["start_ticks"] == marker["start_ticks"] and p["pid_namespace"] == marker["pid_namespace"]]
    if len(matches) != 1:
        raise ValueError("Fixture process not independently found in exact cgroup")
    return matches[0]


def prepare_cancellation(unit, group, parent_marker, child_marker, *, expected_uid=996):
    handles = {}
    proof = {"schema_version":2, "unit":unit, "stage":"PREPARING", "outcome":"UNKNOWN",
             "observer":_process_identity(os.getpid()),"witness_method":"LINUX_PIDFD_AND_CGROUP_V2"}
    try:
        if not hasattr(os,"pidfd_open"):
            raise ValueError("Kernel process witnesses unavailable; no PID-only fallback")
        state = _unit_state(unit); snapshot = _cgroup_snapshot(group)
        if (state.get("LoadState") != "loaded" or state.get("ActiveState") != "active"
                or state.get("SubState") != "running" or snapshot["status"] != "POPULATED"
                or str(group) != "/sys/fs/cgroup" + state.get("ControlGroup", "")
                or not re.fullmatch(r"[0-9a-f]{32}",state.get("InvocationID",""))):
            raise ValueError("No exact running unit/cgroup to cancel")
        processes = []
        for pid in snapshot["pids"]:
            identity = _process_identity(pid)
            fd = os.pidfd_open(pid); handles[pid] = fd
            again = _process_identity(pid)
            if (identity["start_ticks"] != again["start_ticks"] or _pidfd_ready(fd)
                    or identity["state"] in ("Z","X","x") or set(identity["uids"]) != {expected_uid}
                    or identity["cgroup"] != state["ControlGroup"]):
                raise ValueError("Process exited, changed identity or belongs to another unit/UID")
            processes.append(identity)
        main = next(p for p in processes if p["pid"] == int(state["MainPID"]))
        parent = _marker_process(parent_marker,processes); child = _marker_process(child_marker,processes)
        if (child["pid"] == parent["pid"] or child["parent_pid"] != parent["pid"]
                or child["session_id"] != child["pid"] or child_marker["session_id"] != child_marker["ns_pid"]
                or child_marker["parent_ns_pid"] != parent_marker["ns_pid"]
                or child_marker["pid_namespace"] != parent_marker["pid_namespace"]):
            raise ValueError("Detached setsid child/parent relationship not proven")
        proof.update(stage="PREPARED", before={"recorded_ns":time.monotonic_ns(), "systemd":state,
            "cgroup":snapshot, "processes":processes, "main":main, "parent":parent, "detached_child":child,
            "parent_marker":parent_marker, "child_marker":child_marker,
            "boot_id":Path('/proc/sys/kernel/random/boot_id').read_text().strip()})
        return proof,handles
    except BaseException:
        for fd in handles.values(): os.close(fd)
        raise


def request_cancellation(proof,handles):
    unit = proof["unit"]; before = proof["before"]["systemd"]
    current = _unit_state(unit)
    if (any(current.get(k) != before.get(k) for k in ("Id","ControlGroup","MainPID","InvocationID","ActiveState","SubState"))
            or any(_pidfd_ready(fd) for fd in handles.values())):
        raise ValueError("Completion/restart raced cancellation; do not classify as cancelled")
    live = [_process_identity(p["pid"]) for p in proof["before"]["processes"]]
    if any(any(old[k] != new[k] for k in ("pid","start_ticks","uids","cgroup","pid_namespace"))
           or new["state"] in ("Z","X","x") for old,new in zip(proof["before"]["processes"],live)):
        raise ValueError("Process membership/identity changed before cancellation")
    proof["request_revalidation"] = {"recorded_ns":time.monotonic_ns(),"systemd":current,"processes":live}
    request = {"unit":unit,"action":"stop","invocation_id":before["InvocationID"],
        "submitted_ns":time.monotonic_ns(),"acknowledged":False,"status":"UNKNOWN"}
    proof["stop_request"] = request
    try:
        done = _control("stop",unit)
        request.update(status="ACKNOWLEDGED" if done.returncode == 0 else "FAILED",
                       acknowledged=done.returncode == 0,returncode=done.returncode)
    except subprocess.TimeoutExpired:
        request["status"] = "TIMEOUT"
    except (OSError,subprocess.CalledProcessError) as exc:
        request.update(status="FAILED",error_type=type(exc).__name__)
        if isinstance(exc,subprocess.CalledProcessError):
            request["returncode"] = exc.returncode
    finally:
        request["finished_ns"] = time.monotonic_ns()


def observe_cancellation(proof,handles):
    group = Path(proof["before"]["cgroup"]["path"]); deadline = time.monotonic()+5
    while True:
        ready = {pid:_pidfd_ready(fd) for pid,fd in handles.items()}
        try:
            snapshot = _cgroup_snapshot(group)
        except FileNotFoundError:
            if group.exists():
                raise
            snapshot = {"path":str(group),"status":"REMOVED","pids":[]}
        if (all(ready.values()) and snapshot["status"] in ("EMPTY","REMOVED")) or time.monotonic() >= deadline:
            break
        time.sleep(.02)
    exits = []
    for identity in proof["before"]["processes"]:
        try:
            current = _process_identity(identity["pid"])
        except (FileNotFoundError, ProcessLookupError):
            current = None
        exits.append({"pid":identity["pid"],"start_ticks":identity["start_ticks"],
            "pidfd_exited":ready[identity["pid"]],"post_identity":current,
            "pid_reused":current is not None and current["start_ticks"] != identity["start_ticks"]})
    proof["after"] = {"recorded_ns":time.monotonic_ns(),"systemd":_unit_state(proof["unit"]),
        "cgroup":snapshot,"processes":exits,
        "boot_id":Path('/proc/sys/kernel/random/boot_id').read_text().strip()}
    proof["stage"] = "OBSERVED_BEFORE_CLEANUP"


def cancellation_verified(proof, *, expected_unit, expected_uid=996, expected_group=None, expected_observer_uid=0):
    """Diagnostic proof only, never a task success/Review/Authority predicate."""
    try:
        group = expected_group or "/sys/fs/cgroup/system.slice/" + expected_unit
        if (proof["schema_version"] != 2 or proof["unit"] != expected_unit
                or not UNIT_RE.fullmatch(expected_unit) or proof["stage"] != "OBSERVED_BEFORE_CLEANUP"):
            return False
        before, after, request = proof["before"],proof["after"],proof["stop_request"]
        revalidation = proof["request_revalidation"]
        unit = before["systemd"]; ended = after["systemd"]
        if (unit["Id"] != expected_unit or unit["LoadState"] != "loaded" or unit["ActiveState"] != "active"
                or unit["SubState"] != "running" or before["cgroup"]["path"] != group
                or "/sys/fs/cgroup"+unit["ControlGroup"] != group or before["cgroup"]["status"] != "POPULATED"
                or request["unit"] != expected_unit or request["action"] != "stop"
                or request["invocation_id"] != unit["InvocationID"] or not re.fullmatch(r"[0-9a-f]{32}",unit["InvocationID"])
                or request["acknowledged"] is not True or request["status"] != "ACKNOWLEDGED"
                or type(request["returncode"]) is not int or request["returncode"] != 0
                or not before["recorded_ns"] <= revalidation["recorded_ns"] <= request["submitted_ns"] <= request["finished_ns"] <= after["recorded_ns"]
                or before["boot_id"] != after["boot_id"]):
            return False
        processes = before["processes"]
        observer = proof["observer"]
        if (not processes or before["cgroup"]["populated"] != 1
                or len(before["cgroup"]["directory_identity"]) != 2 or not before["boot_id"]
                or proof["witness_method"] != "LINUX_PIDFD_AND_CGROUP_V2"
                or set(observer["uids"]) != {expected_observer_uid}
                or observer["pid"] in before["cgroup"]["pids"]
                or observer["cgroup"] == unit["ControlGroup"] or observer["cgroup"].startswith(unit["ControlGroup"]+"/")
                or set(before["cgroup"]["pids"]) != {p["pid"] for p in processes}
                or any(set(p["uids"]) != {expected_uid} or p["cgroup"] != unit["ControlGroup"] or p["state"] in ("Z","X","x") for p in processes)):
            return False
        if (any(revalidation["systemd"].get(k) != unit[k] for k in ("Id","ControlGroup","MainPID","InvocationID","ActiveState","SubState"))
                or len(revalidation["processes"]) != len(processes)
                or any(any(p[k] != q[k] for k in ("pid","start_ticks","uids","cgroup","pid_namespace"))
                       or q["state"] in ("Z","X","x") for p,q in zip(processes,revalidation["processes"]))):
            return False
        main = next(p for p in processes if p["pid"] == int(unit["MainPID"]))
        parent = _marker_process(before["parent_marker"],processes)
        child = _marker_process(before["child_marker"],processes)
        if (before["main"] != main or before["parent"] != parent or before["detached_child"] != child
                or parent["pid"] == child["pid"] or child["parent_pid"] != parent["pid"]
                or child["session_id"] != child["pid"] or before["child_marker"]["session_id"] != before["child_marker"]["ns_pid"]
                or before["child_marker"]["parent_ns_pid"] != before["parent_marker"]["ns_pid"]
                or before["child_marker"]["pid_namespace"] != before["parent_marker"]["pid_namespace"]):
            return False
        exits = after["processes"]
        if (len(exits) != len(processes) or {(p["pid"],p["start_ticks"]) for p in exits} != {(p["pid"],p["start_ticks"]) for p in processes}
                or any(p["pidfd_exited"] is not True for p in exits)):
            return False
        for p in exits:
            current = p["post_identity"]
            if current is not None:
                reused = current["start_ticks"] != p["start_ticks"]
                if (current["pid"] != p["pid"] or p["pid_reused"] is not reused
                        or not reused and current["state"] not in ("Z","X","x")):
                    return False
            elif p["pid_reused"] is not False:
                return False
        if (after["cgroup"]["path"] != group or after["cgroup"]["status"] not in ("EMPTY","REMOVED") or after["cgroup"]["pids"]
                or after["cgroup"]["status"] == "EMPTY" and (after["cgroup"]["populated"] != 0
                    or before["cgroup"]["directory_identity"] != after["cgroup"]["directory_identity"])):
            return False
        if ended["Id"] != expected_unit:
            return False
        if ended["LoadState"] == "not-found":
            return ended["MainPID"] == "0" and not ended.get("ControlGroup") and not ended.get("InvocationID")
        return (ended["LoadState"] == "loaded" and ended["MainPID"] == "0"
            and ended["ActiveState"] in ("inactive","failed") and ended["InvocationID"] == unit["InvocationID"]
            and ended.get("ControlGroup") in ("",unit["ControlGroup"])
            and ended.get("Result") in ("success","signal","exit-code"))
    except (KeyError,TypeError,ValueError,IndexError,StopIteration):
        return False


def pinned_files():
    files = {}
    for name, expected in PINS.items():
        path = ROOT / "harness" / name
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
            info = os.fstat(f.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 65536:
                raise ValueError("Invalid bounded runtime source")
            body = f.read(65537)
        if hashlib.sha256(body).hexdigest() != expected:
            raise ValueError("Runtime source changed: require fresh review/pins")
        files[name] = body
    return files


def unit_command(unit, base, case):
    if not re.fullmatch(r"ai-worker-validation-[0-9a-f]{32}\.service", unit) or case not in CASES:
        raise ValueError("Only fixed development TEST units/cases")
    command = ["/usr/bin/systemd-run", "--wait", "--pipe", "--quiet", "--service-type=exec", "--unit=" + unit]
    for prop in ("User=996", "Group=988", "SupplementaryGroups=", "MemoryMax=268435456", "MemorySwapMax=0",
                 "TasksMax=16", "CPUQuota=50%", "RuntimeMaxSec=30", "TimeoutStopSec=2", "KillMode=control-group",
                 "OOMPolicy=kill", "NoNewPrivileges=yes", "PrivateNetwork=yes", "PrivateTmp=yes",
                 "ProtectSystem=strict", "ProtectHome=yes", "UMask=0077"):
        command.append("--property=" + prop)
    return command + ["/usr/bin/python3", "-I", str(base / "bootstrap.py"), str(base / case)]


def _control(action, unit):
    return subprocess.run(["/usr/bin/systemctl", action, unit], stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5,
        env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}, check=True)


def check_case(case, code, counts, cancelled, unit_result, *, cancellation=None, expected_unit=None):
    if case == "pass":
        return code == 0 and counts == {"tests": 1, "skipped": 0, "failures": 0, "errors": 0}
    if case == "failure":
        return code != 0 and counts == {"tests": 1, "skipped": 0, "failures": 1, "errors": 0}
    if case == "empty":
        return code != 0 and counts == {"tests": 0, "skipped": 0, "failures": 0, "errors": 0}
    if case == "cancel_detached":
        return (type(code) is int and cancelled is True and counts is None and expected_unit is not None
                and cancellation_verified(cancellation,expected_unit=expected_unit))
    if case in ("timeout", "memory"):
        return code != 0 and unit_result == {"timeout": "timeout", "memory": "oom-kill"}[case]
    raise ValueError("Unknown development TEST case")


def janitor_cleanup(unit, group, proof, handles):
    """Classify cleanup independently; a failed stop is not automatically GC.

    Only explicit not-found PLUS the earlier verified cancellation and current
    kernel exit witnesses may explain systemctl's nonzero 'unit not loaded'.
    A timeout, unknown manager state or remaining member always stays a failure.
    Never signals a PID obtained from customer stdout.
    """
    record = {"unit":unit,"action":"stop","purpose":"JANITOR_NOT_VERIFICATION",
              "status":"UNKNOWN","ok":False}
    failed = None
    try:
        done = _control("stop", unit)
        record["returncode"] = done.returncode
    except (OSError, subprocess.SubprocessError) as exc:
        failed = exc
        record["error_type"] = type(exc).__name__
        if isinstance(exc, subprocess.CalledProcessError):
            record["returncode"] = exc.returncode
    try:
        state = _unit_state(unit)
        current_group = _cgroup_snapshot(group)
        exited = bool(handles) and all(_pidfd_ready(fd) for fd in handles.values())
        record.update(systemd=state,cgroup=current_group,pidfds_exited=exited)
        no_members = current_group["status"] in ("EMPTY","REMOVED")
        stopped = (state.get("MainPID") == "0" and
                   state.get("ActiveState") in ("inactive","failed"))
        gone = (state.get("LoadState") == "not-found" and state.get("MainPID") == "0"
                and not state.get("ControlGroup") and not state.get("InvocationID"))
        if failed is None and record.get("returncode") == 0 and exited and no_members and (stopped or gone):
            record.update(status="CLEANED",ok=True)
        elif (isinstance(failed,subprocess.CalledProcessError) and gone and exited and no_members
              and cancellation_verified(proof,expected_unit=unit)):
            record.update(status="ALREADY_REMOVED_AFTER_VERIFIED_CANCELLATION",ok=True)
        else:
            record["status"] = "CLEANUP_FAILED"
    except (OSError,ValueError,KeyError,subprocess.SubprocessError) as exc:
        record["observation_error_type"] = type(exc).__name__
    return record


def execute_detached_cancel(base):
    unit = "ai-worker-validation-" + uuid.uuid4().hex + ".service"
    group = Path("/sys/fs/cgroup/system.slice") / unit
    proc = subprocess.Popen(unit_command(unit,base,"cancel_detached"),stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,stderr=subprocess.STDOUT,cwd="/",close_fds=True,
        env={"PATH":"/usr/bin:/bin","LANG":"C.UTF-8"})
    output = bytearray(); handles = {}; meta = None; started = time.monotonic()
    proof = {"schema_version":2,"unit":unit,"stage":"WAITING_FOR_LIVE_FIXTURE","outcome":"UNKNOWN"}
    error = None; cleanup = {"unit":unit,"action":"stop","purpose":"JANITOR_NOT_VERIFICATION"}
    selector = selectors.DefaultSelector(); selector.register(proc.stdout,selectors.EVENT_READ)
    try:
        while selector.get_map():
            if time.monotonic()-started > 10:
                raise ValueError("Missing live detached fixture before cancellation deadline")
            for key,_ in selector.select(.05):
                chunk = os.read(key.fd,4096)
                if not chunk:
                    selector.unregister(key.fileobj)
                else:
                    output.extend(chunk)
                if len(output)>65536:
                    raise ValueError("TEST output exceeded bound")
            markers = {}
            for line in bytes(output).split(b"\n")[:-1]:
                for prefix in (b"WORKER_TEST_BOOTSTRAP",b"CANCEL_PARENT_READY",b"DETACHED_CHILD_READY"):
                    if line.startswith(prefix+b":"):
                        if prefix in markers:
                            raise ValueError("Duplicate/substituted process marker")
                        markers[prefix] = json.loads(line.split(b":",1)[1])
            meta = markers.get(b"WORKER_TEST_BOOTSTRAP")
            if (meta and b"CANCEL_PARENT_READY" in markers and b"DETACHED_CHILD_READY" in markers
                    and time.monotonic()-started > 2):
                if meta.get("uid")!=996 or meta.get("gid")!=988 or meta.get("cgroup")!=str(group):
                    raise ValueError("Actual Worker/bootstrap/cgroup identity not proven")
                proof,handles = prepare_cancellation(unit,group,markers[b"CANCEL_PARENT_READY"],markers[b"DETACHED_CHILD_READY"])
                request_cancellation(proof,handles)
                # Capture exit witnesses BEFORE the finally janitor can change state.
                observe_cancellation(proof,handles)
                break
        if proof.get("stage")!="OBSERVED_BEFORE_CLEANUP":
            raise ValueError("Fixture completed or closed output without verified cancellation")
        proc.wait(timeout=5)
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as exc:
        error = {"type":type(exc).__name__,"detail":str(exc)[:1000]}
    finally:
        selector.close()
        cleanup = janitor_cleanup(unit, group, proof, handles)
        if proc.poll() is None:
            try: proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill(); proc.wait(timeout=5)
        proc.stdout.close()
        for fd in handles.values(): os.close(fd)
    counts = None
    try: counts = json.loads(output.decode("utf-8","replace").splitlines()[-1])
    except (IndexError,ValueError): pass
    cancelled = "stop_request" in proof
    result = proof.get("after",{}).get("systemd",{}).get("Result","UNKNOWN")
    ok = error is None and cleanup["ok"] and check_case("cancel_detached",proc.returncode,counts,cancelled,result,
        cancellation=proof,expected_unit=unit)
    proof["outcome"] = "CANCELLED_VERIFIED" if ok else "CANCELLATION_NOT_VERIFIED"
    return {"case":"cancel_detached","pass":ok,"unit":unit,"actual_worker":meta,
        "returncode":proc.returncode,"unit_result":result,"counts":counts,"cancel_requested":cancelled,
        "cancellation_evidence":proof,"error":error,"janitor_cleanup":cleanup,
        "execution_outcome":proof["outcome"],"normal_task_completion":False,
        "cgroup_empty_or_removed":proof.get("after",{}).get("cgroup",{}).get("status") in ("EMPTY","REMOVED"),
        "output":output.decode("utf-8","replace").splitlines(),"duration_seconds":round(time.monotonic()-started,3)}


def execute(base, case):
    if case == "cancel_detached":
        return execute_detached_cancel(base)
    unit = "ai-worker-validation-" + uuid.uuid4().hex + ".service"
    proc = subprocess.Popen(unit_command(unit, base, case), stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, cwd="/", close_fds=True,
        env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"})
    output = bytearray(); meta = None; cancelled = False; started = time.monotonic(); unit_result = "UNKNOWN"
    selector = selectors.DefaultSelector(); selector.register(proc.stdout, selectors.EVENT_READ)
    try:
        while selector.get_map():
            if time.monotonic() - started > 40:
                raise ValueError("TEST service exceeded observation deadline")
            for key, _ in selector.select(.1):
                chunk = os.read(key.fd, 4096)
                if not chunk:
                    selector.unregister(key.fileobj); continue
                output.extend(chunk)
                if len(output) > 65536:
                    raise ValueError("TEST output exceeded bound")
            for line in output.splitlines():
                if line.startswith(b"WORKER_TEST_BOOTSTRAP:"):
                    meta = json.loads(line.split(b":", 1)[1])
        proc.wait(timeout=5)
        state = subprocess.run(["/usr/bin/systemctl", "show", unit, "--property=Result", "--value"],
            capture_output=True, text=True, timeout=5, check=False)
        unit_result = state.stdout.strip() if state.returncode == 0 else "UNKNOWN"
    finally:
        selector.close()
        # Only the exact UUID unit created above. Never stop an existing service.
        subprocess.run(["/usr/bin/systemctl", "stop", unit], capture_output=True, timeout=5, check=False)
        if proc.poll() is None:
            proc.kill(); proc.wait(timeout=5)
        proc.stdout.close()
    expected_group = "/sys/fs/cgroup/system.slice/" + unit
    if not meta or meta.get("uid") != 996 or meta.get("gid") != 988 or meta.get("cgroup") != expected_group:
        raise ValueError("Actual Worker/bootstrap/cgroup identity not proven")
    group = Path(expected_group)
    if group.exists() and "populated 1" in (group / "cgroup.events").read_text():
        raise ValueError("TEST descendants remain: keep execution BLOCKED")
    lines = output.decode("utf-8", "replace").splitlines()
    counts = None
    try: counts = json.loads(lines[-1])
    except (IndexError, ValueError): pass
    ok = check_case(case, proc.returncode, counts, cancelled, unit_result)
    return {"case": case, "pass": ok, "unit": unit, "actual_worker": meta,
        "returncode": proc.returncode, "unit_result": unit_result, "counts": counts, "cancel_requested": cancelled,
        "cgroup_empty_or_removed": True, "output": lines, "duration_seconds": round(time.monotonic()-started, 3)}


def validate(*, run=False, cases=CASES):
    if run and os.geteuid() != 0:
        raise ValueError("Administrator TEST execution required; no sudo/login attempted")
    if not isinstance(cases,tuple) or not cases or len(set(cases)) != len(cases) or not set(cases) <= set(CASES):
        raise ValueError("Only explicit finite TEST case selection")
    worker = pwd.getpwnam("aicompany-worker")
    if (worker.pw_uid, worker.pw_gid, worker.pw_dir) != (996, 988, "/home/aicompany-worker"):
        raise ValueError("Worker identity changed")
    files = pinned_files()
    result = {"status": "PLAN_ONLY", "actual_worker_tests": "NOT_RUN", "cases": list(cases),
        "full_six_case_verdict":"NOT_REEVALUATED", "prior_results":"PRESERVED_NOT_REWRITTEN",
        "canonical_launcher": "NOT_INSTALLED_NOT_TESTED", "claim_context_e2e": "NOT_RUN",
        "actual_ai_calls": 0, "credential_isolation": "NOT_PROVEN", "gate": "NOT_EVALUATED"}
    if not run:
        return result
    base = Path(tempfile.mkdtemp(prefix="ai-worker-validation-", dir="/run"))
    for name, body in {**files, "bootstrap.py": BOOTSTRAP.encode()}.items():
        (base/name).write_bytes(body); (base/name).chmod(0o444)
    for case in cases:
        tests = base/case/"tests"; tests.mkdir(parents=True)
        (tests/"test_worker.py").write_text(PAYLOADS[case]); (tests/"test_worker.py").chmod(0o444)
        tests.chmod(0o555); tests.parent.chmod(0o555)
    base.chmod(0o755)
    result.update(status="PARTIAL", artifact_directory=str(base), tests=[])
    try:
        for case in cases:
            result["tests"].append(execute(base, case))
        result["actual_worker_tests"] = "PASS" if all(x["pass"] for x in result["tests"]) else "FAIL"
        if cases == CASES:
            result["full_six_case_verdict"] = result["actual_worker_tests"]
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        result["actual_worker_tests"] = "FAIL"
        result["failure"] = {"type": type(exc).__name__, "detail": str(exc)[:1000]}
    finally:
        path = base/"result.json"
        with os.fdopen(os.open(path, os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600), "w") as f:
            json.dump(result,f,indent=2)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__); parser.add_argument("--run", action="store_true")
    parser.add_argument("--case", choices=CASES, help="Retest only one existing fixture; never rewrites prior suite")
    args = parser.parse_args()
    report = validate(run=args.run,cases=(args.case,) if args.case else CASES); print(json.dumps(report,indent=2))
    raise SystemExit(0 if report["actual_worker_tests"] in ("NOT_RUN", "PASS") else 1)
