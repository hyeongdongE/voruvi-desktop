"""Best-effort, failure-only metadata. Never Authority, Evidence, or root-cause proof."""
from __future__ import annotations
import json
import os
from pathlib import Path
import stat
import sys
import time
import uuid

PREFIX = "AI_SUPERVISOR_FILE_DIAGNOSTIC_V1 "
UNKNOWN = "UNKNOWN"


def _attempt(work, fallback):
    try:
        return work()
    except BaseException:
        # Diagnostic collection cannot replace the original operation's exception.
        return fallback


def _number(value):
    return value if type(value) is int and 0 <= value <= 0x7fffffff else None


def _file_metadata(path):
    empty = dict(exists=UNKNOWN, readonly=UNKNOWN, directory=UNKNOWN, reparse=UNKNOWN)
    try:
        value = Path(path).lstat()
    except FileNotFoundError:
        return dict(empty, exists=False)
    except OSError:
        return empty
    attributes = getattr(value, "st_file_attributes", None)
    return dict(exists=True,
                readonly=bool(attributes & 1) if type(attributes) is int else UNKNOWN,
                directory=stat.S_ISDIR(value.st_mode),
                reparse=bool(attributes & 0x400) if type(attributes) is int else UNKNOWN)


def _unknown_security():
    return dict(process=dict(token_role=UNKNOWN, integrity=UNKNOWN,
                             elevated=UNKNOWN, appcontainer=UNKNOWN),
                acl=dict(scope="DACL_POST_FAILURE_ONLY", source_delete=UNKNOWN,
                         target_delete=UNKNOWN, parent_delete_child=UNKNOWN))


def _windows_security(source, target):
    result = _unknown_security()
    if os.name != "nt":
        return result
    import ctypes as c
    from ctypes import wintypes as w
    k = c.WinDLL("kernel32", use_last_error=True)
    a = c.WinDLL("advapi32", use_last_error=True)
    p = c.c_void_p
    def bind(lib, name, args, returns):
        function = getattr(lib, name)
        function.argtypes, function.restype = args, returns
        return function
    bind(k, "GetCurrentProcess", [], w.HANDLE)
    bind(k, "CloseHandle", [w.HANDLE], w.BOOL)
    bind(a, "OpenProcessToken", [w.HANDLE, w.DWORD, c.POINTER(w.HANDLE)], w.BOOL)
    bind(a, "GetTokenInformation", [w.HANDLE, c.c_int, p, w.DWORD, c.POINTER(w.DWORD)], w.BOOL)
    bind(a, "DuplicateToken", [w.HANDLE, c.c_int, c.POINTER(w.HANDLE)], w.BOOL)
    bind(a, "GetSidSubAuthorityCount", [p], c.POINTER(c.c_ubyte))
    bind(a, "GetSidSubAuthority", [p, w.DWORD], c.POINTER(w.DWORD))
    bind(a, "GetFileSecurityW", [w.LPCWSTR, w.DWORD, p, w.DWORD, c.POINTER(w.DWORD)], w.BOOL)
    class Mapping(c.Structure):
        _fields_ = [(name, w.DWORD) for name in ("read", "write", "execute", "all")]
    bind(a, "AccessCheck", [p, w.HANDLE, w.DWORD, c.POINTER(Mapping), p,
                           c.POINTER(w.DWORD), c.POINTER(w.DWORD), c.POINTER(w.BOOL)], w.BOOL)
    token, impersonation = w.HANDLE(), w.HANDLE()
    if not a.OpenProcessToken(k.GetCurrentProcess(), 10, c.byref(token)):
        if not a.OpenProcessToken(k.GetCurrentProcess(), 8, c.byref(token)):
            return result
    try:
        def information(kind):
            size = w.DWORD()
            a.GetTokenInformation(token, kind, None, 0, c.byref(size))
            if not 0 < size.value <= 65536:
                raise OSError()
            buffer = c.create_string_buffer(size.value)
            if not a.GetTokenInformation(token, kind, buffer, size, c.byref(size)):
                raise OSError()
            return buffer
        def integer(kind):
            return c.cast(information(kind), c.POINTER(w.DWORD)).contents.value
        def integrity():
            buffer = information(25)
            sid = c.cast(buffer, c.POINTER(p)).contents
            count = a.GetSidSubAuthorityCount(sid)[0]
            rid = a.GetSidSubAuthority(sid, count - 1)[0]
            return {0: "UNTRUSTED", 0x1000: "LOW", 0x2000: "MEDIUM",
                    0x2100: "MEDIUM", 0x3000: "HIGH", 0x4000: "SYSTEM",
                    0x5000: "PROTECTED"}.get(rid, UNKNOWN)
        result["process"] = dict(
            token_role=_attempt(lambda: {1: "PRIMARY", 2: "IMPERSONATION"}.get(integer(8), UNKNOWN), UNKNOWN),
            integrity=_attempt(integrity, UNKNOWN),
            elevated=_attempt(lambda: bool(integer(20)), UNKNOWN),
            appcontainer=_attempt(lambda: bool(integer(29)), UNKNOWN))
        if not a.DuplicateToken(token, 2, c.byref(impersonation)):
            return result
        def access(path, desired):
            size = w.DWORD()
            a.GetFileSecurityW(str(path), 7, None, 0, c.byref(size))
            if not 0 < size.value <= 65536:
                return UNKNOWN
            descriptor = c.create_string_buffer(size.value)
            if not a.GetFileSecurityW(str(path), 7, descriptor, size, c.byref(size)):
                return UNKNOWN
            privileges = c.create_string_buffer(1024)
            length, granted, allowed = w.DWORD(1024), w.DWORD(), w.BOOL()
            mapping = Mapping(0x120089, 0x120116, 0x1200a0, 0x1f01ff)
            if not a.AccessCheck(descriptor, impersonation, desired, c.byref(mapping),
                                 privileges, c.byref(length), c.byref(granted), c.byref(allowed)):
                return UNKNOWN
            return "ALLOWED" if allowed.value else "DENIED"
        for key, path, desired in [("source_delete", source, 0x10000),
                                   ("target_delete", target, 0x10000),
                                   ("parent_delete_child", Path(target).parent, 0x40)]:
            result["acl"][key] = _attempt(lambda: access(path, desired), UNKNOWN)
        return result
    finally:
        if impersonation:
            k.CloseHandle(impersonation)
        k.CloseHandle(token)


def report_replace_failure(source, target, relative, error):
    """Called after replace failed, before existing staged-file cleanup.

    DACL checks use a duplicated process token, not an impersonating thread token.
    Results exclude sharing, mandatory integrity, and filesystem/filter policy.
    Observations can race after the failure and never prove the failure-time state.
    """
    try:
        observed = time.time_ns() // 1000000
        observed_monotonic = time.monotonic_ns() // 1000000
        empty = dict(exists=UNKNOWN, readonly=UNKNOWN, directory=UNKNOWN, reparse=UNKNOWN)
        security = _attempt(lambda: _windows_security(source, target), _unknown_security())
        record = dict(schema=1, stage="ATOMIC_REPLACE", operation="REPLACE",
                      target_role="WIKI_INDEX" if relative == "wiki/index.md" else "VAULT_OTHER",
                      operation_id=uuid.uuid4().hex, pid=os.getpid(),
                      failure_observed_utc_ms=observed,
                      monotonic_ms=observed_monotonic,
                      metadata_timing="POST_FAILURE", metadata_proves_failure_instant=False,
                      handle_occupancy=UNKNOWN, writer_closed=True,
                      error=dict(type="PermissionError" if isinstance(error, PermissionError) else
                                 "FileNotFoundError" if isinstance(error, FileNotFoundError) else "OSError",
                                 errno=_number(error.errno), winerror=_number(getattr(error, "winerror", None))),
                      source=_attempt(lambda: _file_metadata(source), empty.copy()),
                      target=_attempt(lambda: _file_metadata(target), empty.copy()),
                      process=security["process"], acl=security["acl"],
                      collected_utc_ms=time.time_ns() // 1000000,
                      collected_monotonic_ms=time.monotonic_ns() // 1000000)
        sys.stderr.write(PREFIX + json.dumps(record, separators=(",", ":")) + "\n")
        sys.stderr.flush()
    except BaseException:
        pass
