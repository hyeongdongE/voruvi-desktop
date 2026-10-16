# Worker OS administrator commands — 2026-10-16

Scope: manual, already-authorized OS preparation only. These are NOT an
Authority receipt, launcher activation, protected-source adoption or LIVE permit.
Run A, inspect the complete frozen source it prints, then B, then C in the
separate administrator's Ubuntu terminal. Each block is independent.
Codex has NOT run any of these sudo commands.

Verified host: aiworker, Ubuntu 24.04.4, x86_64. Company UID/GID1001.
Starting machine state565; Worker account/home and versioned root installs absent.
Existing user services: web/watchdog active; dispatcher FAILED; harvest inactive.
A prior FAILED dispatcher is preserved, not silently fixed by this preparation.

Claude2.1.284 publisher manifest GPG verification previously PASS.
Codex0.160.1 official TLS release digest verification PASS; Sigstore verification
NOT_RUN (no verifier installed). These commands pin the already-reviewed public
bytes; they do not claim a verified Codex Sigstore signature. If deployment
policy requires that signature, STOP before B; do not waive it.

New OS objects: private nologin system user/group aicompany-worker,
home /home/aicompany-worker (0700, empty tmp/cache/config/data), separate
root-owned versioned full native installations beneath
/usr/local/lib/ai-supervisor/providers. Existing /srv/ai-company/worker-runs
(Company-owned0711) stays unchanged; home/tmp is only an OS write-probe area,
NOT a canonical Task workspace or isolation proof.
B creates the explicitly NEW root-private audit/snapshot directory
/root/ai-supervisor-os-prep-b5c9f46407da. Existing audit target means STOP:
no overwrite, automatic cleanup or blind rerun. Inspect a partial operation.

Root execution uses ONLY the fixed-hash root-private script. Public inputs
are opened with no-follow directory/file descriptors and copied/hash-checked
before execution. No source-controlled imports: --probe is deliberately omitted.
C uses the frozen script's PLAN_ONLY to verify installed bytes and inline
permission checks under the actual Worker UID. It never imports mutable repo
probe modules. A prints the entire verified tool for human review.

## A. Administrator read-only preflight

```bash
set -euo pipefail
sudo /usr/bin/python3 -I - <<'PY'
import hashlib, os, pathlib, platform, pwd, grp, stat, subprocess
P = pathlib.Path
assert os.geteuid() == 0, "Administrator required"
assert platform.node() == "aiworker", "Wrong server: STOP"
assert platform.machine() == "x86_64", "Wrong architecture: STOP"
print("SERVER", platform.node(), platform.machine())
print(P("/etc/os-release").read_text())
print("ADMIN", os.environ.get("SUDO_USER", "root"), "effective_uid", os.geteuid())
assert pwd.getpwnam("aicompany").pw_uid == 1001, "Company UID changed"
bundle = P("/srv/ai-company/repo/_workspace/mvp-runner-validation/os-prep-20261016-tuJwNcFj")
files = {
 P("/srv/ai-company/repo/deploy/authority/prepare_worker_os.py"): "b5c9f46407daf837d7c8a5c066aebae18deeecff84f714c54cd61f711d349b75",
 bundle/"claude-2.1.284-linux-x64": "5cd90aabd83f8a15136c35aa37bb1d92b348993573316643dc3fe4e04afbf88f",
 bundle/"codex-package-x86_64-unknown-linux-musl.tar.gz": "340801565906a7028f6baaa9ab6853addaef221f0016a1417a7c1ffdd96c21f0",
}
for path, expected in files.items():
    for parent in reversed(path.parents):
        s = parent.lstat()
        assert stat.S_ISDIR(s.st_mode), ("Symlink/non-directory ancestor", str(parent))
        assert s.st_uid in (0,1001) and not s.st_mode & 0o002, ("Unexpected ancestor", str(parent))
        print("DIR", oct(stat.S_IMODE(s.st_mode)), s.st_uid, s.st_gid, parent)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        before = os.fstat(f.fileno())
        assert stat.S_ISREG(before.st_mode) and before.st_nlink == 1
        assert 0 < before.st_size <= 536870912
        body = f.read(536870913)
        after = os.fstat(f.fileno())
    assert (before.st_ino,before.st_size,before.st_mtime_ns,before.st_ctime_ns) == (after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns)
    assert len(body) == before.st_size and hashlib.sha256(body).hexdigest() == expected, ("HASH MISMATCH",str(path))
    print("SHA256 PASS", expected, "owner", before.st_uid, before.st_gid, "mode", oct(stat.S_IMODE(before.st_mode)), path)
    if path.name == "prepare_worker_os.py":
        print("\nBEGIN COMPLETE HASH-VERIFIED PREPARATION SOURCE\n"+body.decode()+"\nEND PREPARATION SOURCE")
for name in ("aicompany","aicompany-worker"):
    try:
        a = pwd.getpwnam(name)
        print("ACCOUNT", name, a.pw_uid, a.pw_gid, a.pw_dir, a.pw_shell,
              [grp.getgrgid(g).gr_name for g in os.getgrouplist(name,a.pw_gid)])
    except KeyError:
        print("ACCOUNT ABSENT", name)
for path in (P("/home/aicompany-worker"),P("/usr/local/lib/ai-supervisor/providers"),
             P("/root/ai-supervisor-os-prep-b5c9f46407da"),P("/srv/ai-company/worker-runs")):
    if os.path.lexists(path):
        s = path.lstat()
        print("TARGET EXISTS: inspect; never overwrite", path, s.st_uid, s.st_gid, oct(stat.S_IMODE(s.st_mode)))
    else:
        print("TARGET ABSENT", path)
for path in (P("/home/aicompany/.local/bin/claude"), P("/home/aicompany/.local/bin/codex")):
    print("OPERATOR CLI PRESERVE", path, "->", path.resolve(strict=True))
subprocess.run(["/usr/bin/df","-h","/usr/local/lib","/root"],check=True)
subprocess.run(["/usr/sbin/runuser","-u","aicompany","--","/usr/bin/env","-i",
 "PATH=/usr/bin:/bin","XDG_RUNTIME_DIR=/run/user/1001",
 "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1001/bus",
 "/usr/bin/systemctl","--user","show","ai-company-web.service","ai-company-watchdog.service",
 "ai-company-dispatcher.service","ai-company-knowledge-harvest.service",
 "-p","Id","-p","ActiveState","-p","SubState","-p","MainPID","-p","InvocationID"],check=True,timeout=15)
print("PREFLIGHT READ-ONLY FINISHED. Review source and provenance caveat BEFORE B.")
PY
```

## B. Administrator OS preparation

```bash
set -euo pipefail
sudo /usr/bin/python3 -I - <<'PY'
import hashlib, json, os, pathlib, platform, pwd, shutil, stat, subprocess
P = pathlib.Path
assert os.geteuid() == 0 and platform.node() == "aiworker" and platform.machine() == "x86_64"
assert pwd.getpwnam("aicompany").pw_uid == 1001
audit = P("/root/ai-supervisor-os-prep-b5c9f46407da")
for path in (P("/"),P("/root"),P("/usr"),P("/usr/local"),P("/usr/local/lib")):
    s = path.lstat()
    assert stat.S_ISDIR(s.st_mode) and s.st_uid == 0 and not s.st_mode & 0o022, ("Unsafe root ancestor",str(path))
assert not os.path.lexists(audit), "Audit target exists: STOP, inspect previous result; no overwrite"
assert shutil.disk_usage("/root").free >= 2147483648, "Need at least 2 GiB free for snapshot/install"
audit.mkdir(mode=0o700)
source = P("/srv/ai-company/repo")
bundle = source/"_workspace/mvp-runner-validation/os-prep-20261016-tuJwNcFj"
pins = {
 "prepare_worker_os.py": (source/"deploy/authority/prepare_worker_os.py","b5c9f46407daf837d7c8a5c066aebae18deeecff84f714c54cd61f711d349b75"),
 "claude-2.1.284-linux-x64": (bundle/"claude-2.1.284-linux-x64","5cd90aabd83f8a15136c35aa37bb1d92b348993573316643dc3fe4e04afbf88f"),
 "codex-package-x86_64-unknown-linux-musl.tar.gz": (bundle/"codex-package-x86_64-unknown-linux-musl.tar.gz","340801565906a7028f6baaa9ab6853addaef221f0016a1417a7c1ffdd96c21f0"),
}
def read_public(path, expected):
    directory = os.open("/",os.O_RDONLY|os.O_DIRECTORY)
    try:
        for name in path.parts[1:-1]:
            next_fd = os.open(name,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=directory)
            os.close(directory); directory = next_fd
            s = os.fstat(directory)
            assert s.st_uid in (0,1001) and not s.st_mode & 0o002, "Unsafe input ancestor"
        fd = os.open(path.name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=directory)
        with os.fdopen(fd,"rb") as f:
            before = os.fstat(f.fileno())
            assert stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and 0 < before.st_size <= 536870912
            body = f.read(536870913); after = os.fstat(f.fileno())
        assert (before.st_ino,before.st_size,before.st_mtime_ns,before.st_ctime_ns) == (after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns)
        assert len(body) == before.st_size and hashlib.sha256(body).hexdigest() == expected, "Input changed/hash mismatch"
        return body
    finally:
        os.close(directory)
for name,(path,digest) in pins.items():
    body = read_public(path,digest)
    fd = os.open(audit/name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"wb") as f:
        f.write(body); f.flush(); os.fsync(f.fileno())
    assert hashlib.sha256((audit/name).read_bytes()).hexdigest() == digest
    print("ROOT-PRIVATE COPY SHA256 PASS",name,digest)
def services():
    result = subprocess.run(["/usr/sbin/runuser","-u","aicompany","--","/usr/bin/env","-i",
     "PATH=/usr/bin:/bin","XDG_RUNTIME_DIR=/run/user/1001","DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1001/bus",
     "/usr/bin/systemctl","--user","show","ai-company-web.service","ai-company-watchdog.service",
     "ai-company-dispatcher.service","ai-company-knowledge-harvest.service",
     "-p","Id","-p","ActiveState","-p","SubState","-p","MainPID","-p","InvocationID"],
     check=True,capture_output=True,text=True,timeout=15)
    return result.stdout
def originals():
    result = {}
    paths = {"claude": P("/home/aicompany/.local/bin/claude"),
             "codex": P("/home/aicompany/.local/bin/codex"),
             "codex-native": P("/home/aicompany/.local/lib/node_modules/@openai/codex/node_modules/@openai/codex-linux-x64/vendor/x86_64-unknown-linux-musl/bin/codex")}
    for name,path in paths.items():
        target = path.resolve(strict=True); s = target.stat(); link = path.lstat()
        result[name] = [str(target),s.st_uid,s.st_gid,stat.S_IMODE(s.st_mode),
                       hashlib.sha256(target.read_bytes()).hexdigest(),link.st_ino,link.st_mtime_ns]
    return result
baseline = {"host":platform.node(),"services":services(),"operator_cli":originals(),
 "pins":{name:digest for name,(_,digest) in pins.items()}}
with (audit/"before.json").open("x") as f:
    os.chmod(audit/"before.json",0o600); json.dump(baseline,f,indent=2)
done = subprocess.run(["/usr/bin/python3","-I",str(audit/"prepare_worker_os.py"),
 "--apply","--bundle",str(audit)],cwd="/",env={"PATH":"/usr/sbin:/usr/bin:/bin","LANG":"C.UTF-8"},
 check=True,capture_output=True,text=True,timeout=240)
report = json.loads(done.stdout)
with (audit/"result.json").open("x") as f:
    os.chmod(audit/"result.json",0o600); json.dump(report,f,indent=2)
assert report["status"] == "OS_FILES_PREPARED_NOT_EXECUTION_APPROVED"
assert originals() == baseline["operator_cli"], "Operator CLI changed: STOP"
assert services() == baseline["services"], "Service state/PID changed: STOP; investigate, do not restart"
print(json.dumps(report,indent=2))
print("OS FILES PREPARED; run C. No launcher, authentication, AI, adoption or unlock.")
PY
```

## C. Administrator post-install verification

```bash
set -euo pipefail
sudo /usr/bin/python3 -I - <<'PY'
import hashlib, json, os, pathlib, platform, pwd, grp, stat, subprocess
P = pathlib.Path
assert os.geteuid() == 0 and platform.node() == "aiworker"
audit = P("/root/ai-supervisor-os-prep-b5c9f46407da")
for path in (P("/"),P("/root"),audit):
    s = path.lstat()
    assert stat.S_ISDIR(s.st_mode) and s.st_uid == 0 and not s.st_mode & 0o022
for name in ("before.json","result.json","prepare_worker_os.py"):
    s = (audit/name).lstat()
    assert stat.S_ISREG(s.st_mode) and s.st_uid == 0 and s.st_nlink == 1 and not s.st_mode & 0o077
baseline = json.loads((audit/"before.json").read_text())
assert baseline["pins"]["prepare_worker_os.py"] == "b5c9f46407daf837d7c8a5c066aebae18deeecff84f714c54cd61f711d349b75"
for name,digest in baseline["pins"].items():
    path = audit/name; s = path.lstat()
    assert stat.S_ISREG(s.st_mode) and s.st_uid == 0 and s.st_nlink == 1
    assert hashlib.sha256(path.read_bytes()).hexdigest() == digest, ("Root snapshot changed",name)
# The frozen tool's DEFAULT mode verifies ALL installed files/ancestors; no writes or vendor execution.
subprocess.run(["/usr/bin/python3","-I",str(audit/"prepare_worker_os.py"),"--bundle",str(audit)],
 cwd="/",env={"PATH":"/usr/sbin:/usr/bin:/bin","LANG":"C.UTF-8"},check=True,timeout=120)
a = pwd.getpwnam("aicompany-worker")
assert a.pw_uid not in (0,1001) and a.pw_dir == "/home/aicompany-worker" and a.pw_shell == "/usr/sbin/nologin"
assert os.getgrouplist(a.pw_name,a.pw_gid) == [a.pw_gid]
assert grp.getgrgid(a.pw_gid).gr_name == a.pw_name
print("WORKER",a.pw_name,"UID",a.pw_uid,"GID",a.pw_gid,"GROUP",grp.getgrgid(a.pw_gid).gr_name)
existing = [str(p) for p in (
 P("/srv/ai-company/repo/_workspace/company.db"),
 P("/srv/ai-company/repo/_workspace/harness.db"),
 P("/srv/ai-company/repo/_workspace/web_operator_auth.db")) if p.exists()]
assert len(existing) == 3, "Canonical state paths changed: STOP"
worker_check = r'''
import errno, json, os, pathlib, stat, subprocess, sys, tempfile
uid,gid = map(int,sys.argv[1:3])
assert os.getuid() == os.geteuid() == uid and os.getgid() == gid
assert set(os.getgroups()) <= {gid}
home = pathlib.Path("/home/aicompany-worker")
assert home.stat().st_uid == uid and stat.S_IMODE(home.stat().st_mode) == 0o700
for path in ("/srv/ai-company","/srv/ai-company/repo","/srv/ai-company/repo/.git"):
    assert not os.access(path,os.W_OK), ("Canonical directory writable",path)
for path in ("/srv/ai-company/repo/AGENTS.md",*json.loads(sys.argv[3])):
    for flags in (os.O_RDONLY,os.O_WRONLY) if path.endswith(".db") else (os.O_WRONLY,):
        try:
            fd = os.open(path,flags|os.O_NOFOLLOW|os.O_NONBLOCK)
        except OSError as exc:
            assert exc.errno in (errno.EACCES,errno.EPERM), ("Unexpected access error",path,exc.errno)
        else:
            os.close(fd)
            raise AssertionError(("FORBIDDEN OPEN ALLOWED; no bytes read/written",path,flags))
for path in ("/home/aicompany","/home/aicompany/.claude","/home/aicompany/.codex"):
    assert not os.access(path,os.R_OK) and not os.access(path,os.X_OK), ("Operator realm accessible",path)
for path in ("/var/run/docker.sock","/var/snap/lxd/common/lxd/unix.socket","/run/user/1001/bus"):
    assert not os.access(path,os.W_OK), ("Privileged/control socket accessible",path)
denied = subprocess.run(["/usr/bin/sudo","-n","/usr/bin/true"],stdin=subprocess.DEVNULL,
 stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=5)
assert denied.returncode != 0, "Worker has noninteractive sudo: STOP"
binaries = (
 "/usr/local/lib/ai-supervisor/providers/claude/2.1.284/claude",
 "/usr/local/lib/ai-supervisor/providers/codex/0.160.1/bin/codex")
for name in binaries:
    p = pathlib.Path(name)
    assert os.access(p,os.X_OK|os.R_OK), ("CLI not executable/readable",name)
    for item in (p,*p.parents):
        assert not item.is_symlink() and not os.access(item,os.W_OK), ("CLI/path mutable",str(item))
with tempfile.NamedTemporaryFile(prefix="os-access-check-",dir=home/"tmp") as f:
    f.write(b"TEST ONLY"); f.flush()
print("ACTUAL WORKER UID ACCESS CHECKS PASS; workspace canary removed; no DB/auth contents read.")
'''
subprocess.run(["/usr/sbin/runuser","-u",a.pw_name,"--","/usr/bin/python3","-I","-",
 str(a.pw_uid),str(a.pw_gid),json.dumps(existing)],input=worker_check,text=True,
 cwd="/",env={"PATH":"/usr/bin:/bin","HOME":a.pw_dir,"LANG":"C.UTF-8"},check=True,timeout=30)
# Version-only probes: no login/prompt/AI; new network namespace, empty environment.
# If network namespace creation is unavailable, STOP. No network-enabled fallback.
for binary in ("/usr/local/lib/ai-supervisor/providers/claude/2.1.284/claude",
               "/usr/local/lib/ai-supervisor/providers/codex/0.160.1/bin/codex"):
    done = subprocess.run(["/usr/bin/timeout","--kill-after=2s","15s",
     "/usr/bin/unshare","--net","--","/usr/sbin/runuser","-u",a.pw_name,"--","/usr/bin/env","-i",
     "PATH=/usr/bin:/bin","HOME="+a.pw_dir,"TMPDIR="+a.pw_dir+"/tmp","LANG=C.UTF-8",binary,"--version"],
     cwd="/",stdin=subprocess.DEVNULL,capture_output=True,text=True,check=True,timeout=20)
    assert len(done.stdout) + len(done.stderr) <= 4096, "Unexpected version output size"
    expected = "2.1.284" if binary.endswith("/claude") else "0.160.1"
    assert expected in done.stdout, "Unexpected CLI version"
    print("WORKER NO-NETWORK VERSION PASS",done.stdout.strip())
now = subprocess.run(["/usr/sbin/runuser","-u","aicompany","--","/usr/bin/env","-i",
 "PATH=/usr/bin:/bin","XDG_RUNTIME_DIR=/run/user/1001","DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1001/bus",
 "/usr/bin/systemctl","--user","show","ai-company-web.service","ai-company-watchdog.service",
 "ai-company-dispatcher.service","ai-company-knowledge-harvest.service",
 "-p","Id","-p","ActiveState","-p","SubState","-p","MainPID","-p","InvocationID"],
 check=True,capture_output=True,text=True,timeout=15).stdout
assert now == baseline["services"], "Service state/PID changed: investigate; do not restart automatically"
for name,expected in baseline["operator_cli"].items():
    path = (P("/home/aicompany/.local/lib/node_modules/@openai/codex/node_modules/@openai/codex-linux-x64/vendor/x86_64-unknown-linux-musl/bin/codex")
            if name == "codex-native" else P("/home/aicompany/.local/bin")/name)
    target = path.resolve(strict=True); s = target.stat(); link = path.lstat()
    actual = [str(target),s.st_uid,s.st_gid,stat.S_IMODE(s.st_mode),
              hashlib.sha256(target.read_bytes()).hexdigest(),link.st_ino,link.st_mtime_ns]
    assert actual == expected, ("Operator installation changed",name)
print("SERVICES AND OPERATOR CLI UNCHANGED")
print("OS VERIFICATION PASS ONLY; Launcher/AI/Review/VERIFIED remain NOT_RUN or BLOCKED.")
PY
```

## Success, stop and recovery

Expected account: distinct non-root UID/private group only, nologin, home0700.
Install directories root-owned0755, executables0555, nonexecutables0444.
Both fixed native version probes run under Worker with networking absent.
No new global symlink, operator edit, runtime profile, service activation or auth.

Any assertion/nonzero/timeout/hash conflict/symlink/unknown existing object:
STOP. Keep exact error/output; do NOT force overwrite/chmod, retry user creation,
delete account/home or rerun B blindly. Source changes need a newly reviewed
hash, not an edited digest in this command. Version namespace failure is an
explicit failed/not-run diagnostic, not permission to use host networking.

No automatic rollback or deletion. The nologin user and prepared root files
stay inactive for inspection; no routing or service was enabled. Retain the
root-private before/result/snapshot files. If installation stopped partially,
do not execute that version. Inventory exact created objects and obtain a
targeted recovery command before removing anything. Original CLI/DB/Vault and
the four previous directories must be preserved if nonempty or referenced.

After administrator output is returned: re-query actual UID/groups/path hashes,
canonical state and protected status; record real results, then existing
cross-UID TEST launcher/current Claim/Contract/Context/resource/cancel/revoke/
crash/descendant cleanup tests. That later execution is NOT established by C.
No LIVE usage or customer auth is authorized. T4 NOT_RUN. UI unchanged this turn.
