"""Voruvi Local. Isolated SQLite workspace, independent from the provider runtime."""
import base64
from contextlib import closing, contextmanager
import json
from pathlib import Path
import re
import sqlite3
import sys

from desktop_engine.personal_workspace import exact, text, uid, now, fresh_work
from .preflight import inspect

PAGE = 20
SCHEMA = (
    """CREATE TABLE tasks(
        id TEXT PRIMARY KEY, title TEXT NOT NULL, goal TEXT NOT NULL,
        created TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1,
        origin TEXT UNIQUE, batch TEXT, archived INTEGER NOT NULL DEFAULT 0)""",
    """CREATE TABLE runs(
        seq INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE,
        task TEXT NOT NULL REFERENCES tasks(id), revision INTEGER NOT NULL,
        title TEXT NOT NULL, created TEXT NOT NULL, state TEXT NOT NULL,
        files INTEGER NOT NULL, summary TEXT NOT NULL, acknowledged TEXT)""",
    "CREATE INDEX task_runs ON runs(task,seq DESC)",
    "CREATE INDEX needs_review ON runs(seq DESC) WHERE state!='READY' AND acknowledged IS NULL",
)


def check(ok, message="INVALID"):
    if not ok:
        raise ValueError(message)


def ident(value):
    check(isinstance(value, str) and re.fullmatch(r"[a-f0-9]{32}", value))
    return value


def insert(db, title, goal, origin=None, batch=None):
    item = fresh_work(text(title, 150), text(goal))
    db.execute("INSERT INTO tasks(id,title,goal,created,origin,batch) VALUES(?,?,?,?,?,?)",
               (item['id'], item['title'], item['goal'], item['createdAt'], origin, batch))
    return item['id']


def load_works(db, works):
    # Only port the human-authored fields. Do not transfer grants or execution state.
    check(isinstance(works, list) and 1 <= len(works) <= 100, "IMPORT")
    batch = uid()
    ids = []
    for work in works:
        check(isinstance(work, dict), "IMPORT")
        key = ident(work.get("id"))
        check(not db.execute("SELECT 1 FROM tasks WHERE origin=?", (key,)).fetchone(), "DUPLICATE")
        ids.append(insert(db, work.get("title"), work.get("goal"), key, batch))
    return dict(id=ids[0], count=len(ids), batch=batch)


def migrate_copy(target, snapshot):
    """Developer migration check on a closed, explicit QA copy. No auto-discovery."""
    check(snapshot.resolve() != target.resolve() and snapshot.is_file(), "IMPORT")
    with closing(sqlite3.connect(snapshot.resolve().as_uri()+"?mode=ro&immutable=1", uri=True)) as old:
        old.execute("PRAGMA trusted_schema=OFF")
        row = old.execute("SELECT data FROM personal_workspace WHERE id=1 AND length(data)<=4194304").fetchone()
        check(row and isinstance(row[0], str), "IMPORT")
        data = json.loads(row[0])
    with connection(target) as db:
        return load_works(db, data["works"])


def task(db, key, revision=None):
    found = db.execute("SELECT * FROM tasks WHERE id=?", (ident(key),)).fetchone()
    check(found is not None, "MISSING")
    if revision is not None:
        check(type(revision) is int and revision == found["revision"], "STALE")
    return found


def listing(db, body):
    exact(body, ("view", "page", "task"))
    view, page, focus = body["view"], body["page"], body["task"]
    check(view in ("tasks", "archive", "inbox", "history"))
    check(type(page) is int and 0 <= page <= 100000)
    if focus is not None:
        check(view == 'history')
        task(db, focus)
    pending = "state!='READY' AND acknowledged IS NULL"
    total, archived = db.execute("SELECT COUNT(*),coalesce(sum(archived),0) FROM tasks").fetchone()
    counts = dict(tasks=total-archived, archive=archived,
                  inbox=db.execute("SELECT count(*) FROM runs WHERE "+pending).fetchone()[0],
                  history=db.execute("SELECT count(*) FROM runs").fetchone()[0])
    args = []
    size = counts[view]
    if view in ("tasks", "archive"):
        sql = """SELECT id,title,substr(goal,1,180) AS goal,revision,created,batch,
                 (SELECT count(*) FROM runs WHERE task=t.id) AS executions,
                 (SELECT state FROM runs WHERE task=t.id ORDER BY seq DESC LIMIT 1) AS lastState
                 FROM tasks t WHERE archived=? ORDER BY rowid DESC"""
        args.append(int(view == "archive"))
    else:
        sql = "SELECT id,title,task,created,state,files,acknowledged,summary,revision FROM runs"
        if view == "inbox":
            sql += " WHERE "+pending
        elif focus:
            sql += " WHERE task=?"
            args.append(focus)
            size = db.execute("SELECT count(*) FROM runs WHERE task=?", (focus,)).fetchone()[0]
        sql += " ORDER BY seq DESC"
    page = min(page, max(0, (size-1)//PAGE))
    rows = [dict(r) for r in db.execute(sql+" LIMIT ? OFFSET ?", (*args, PAGE, page*PAGE))]
    for row in rows:
        if "summary" in row:
            row["summary"] = json.loads(row["summary"])
    return dict(counts=counts, items=rows, page=page, more=(page+1)*PAGE < size, size=size)


def dispatch(db, op, body):
    if op == "list":
        return listing(db, body)
    if op == "get":
        exact(body, ("id",))
        item = dict(task(db, body["id"]))
        item.pop("origin")
        return item
    if op == "create":
        exact(body, ("title", "goal"))
        return dict(id=insert(db, body["title"], body["goal"]))
    if op in ("edit", "archive"):
        keys = ("title", "goal") if op == "edit" else ("archived",)
        exact(body, ("id", "revision", *keys))
        check(type(body["revision"]) is int)
        record = task(db, body["id"], body["revision"])
        if op == "edit":
            check(not record["archived"])
            db.execute("UPDATE tasks SET title=?,goal=?,revision=revision+1 WHERE id=?",
                       (text(body["title"],150), text(body["goal"]), record["id"]))
        else:
            check(type(body["archived"]) is bool)
            db.execute("UPDATE tasks SET archived=?,revision=revision+1 WHERE id=?",
                       (int(body["archived"]), record["id"]))
        return dict(id=record["id"])
    if op == "ack":
        exact(body, ("id",))
        changed = db.execute("""UPDATE runs SET acknowledged=? WHERE id=?
                             AND acknowledged IS NULL AND state!='READY'""", (now(), ident(body['id'])))
        check(changed.rowcount == 1, "STALE")
        return dict(id=body["id"])
    if op == "import":
        exact(body, ("record",))
        doc = body["record"]
        check(isinstance(doc,dict) and doc.get("schema") == "voruvi-personal-work-v1", "IMPORT")
        return load_works(db, [doc.get("work")])
    if op == "undo":
        exact(body, ("batch",))
        key = ident(body["batch"])
        rows = db.execute("""SELECT revision, EXISTS(SELECT 1 FROM runs WHERE task=t.id)
                          FROM tasks t WHERE batch=?""", (key,)).fetchall()
        check(rows and all(r[0] == 1 and not r[1] for r in rows), "USED")
        db.execute("DELETE FROM tasks WHERE batch=?", (key,))
        return dict(count=len(rows))
    if op == "inspect":
        exact(body, ("files", "task"))
        values = body["files"]
        check(type(values) is list and 1 <= len(values) <= 8)
        result = inspect([base64.b64decode(v, validate=True) for v in values])
        if body["task"] is not None:
            ref = body["task"]
            exact(ref, ("id", "revision"))
            check(type(ref["revision"]) is int)
            item = task(db, ref["id"], ref["revision"])
            check(not item["archived"], "STALE")
            # No input names, paths, raw cells, renderer-provided results or model output.
            db.execute("""INSERT INTO runs(id,task,revision,title,created,state,files,summary)
                       VALUES (?,?,?,?,?,?,?,?)""",
                       (uid(),item["id"],item["revision"],item["title"],now(),result["state"],
                        len(values),json.dumps(result)))
        return result
    raise ValueError("INVALID")


@contextmanager
def connection(path):
    check(not path.is_symlink(), "STORAGE")
    with closing(sqlite3.connect(path, timeout=4)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN IMMEDIATE")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        check(version in (0, 1), "VERSION")
        if version == 0:
            for ddl in SCHEMA:
                db.execute(ddl)
            db.execute("PRAGMA user_version=1")
        yield db


def action(path, op, body):
    with connection(path) as db:
        return dispatch(db, op, body)


if __name__ == "__main__":
    try:
        payload = sys.stdin.buffer.read(3 * 1024 * 1024 + 1)
        check(len(payload) <= 3 * 1024 * 1024)
        request = json.loads(payload)
        exact(request, ("op","body"))
        output = dict(ok=True, data=action(Path(sys.argv[1]), request["op"], request["body"]))
    except (ValueError, TypeError, RecursionError) as e:
        safe = {"INVALID","STALE","DUPLICATE","IMPORT","USED","VERSION","STORAGE","MISSING"}
        output = dict(ok=False, code=str(e) if str(e) in safe else "INVALID")
    except (sqlite3.Error, OSError):
        output = dict(ok=False, code="STORAGE")
    print(json.dumps(output,ensure_ascii=True))
