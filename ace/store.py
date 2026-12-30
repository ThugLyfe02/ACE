"""Transactional work ledger with durable leases, fencing and conservative spend."""
from __future__ import annotations
import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from .contracts import canonical, digest, graph, validate

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY,spec TEXT NOT NULL, spec_hash TEXT NOT NULL,
 budget INTEGER NOT NULL, spent INTEGER NOT NULL DEFAULT 0, approved TEXT, cancelled INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS tasks(project TEXT NOT NULL,id TEXT NOT NULL, role TEXT NOT NULL, deps TEXT NOT NULL,
 cost INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0,
 token TEXT, lease_until REAL, result TEXT, error TEXT, PRIMARY KEY(project,id));
CREATE TABLE IF NOT EXISTS executions(
 project TEXT NOT NULL,task TEXT NOT NULL,attempt TEXT NOT NULL,
 provider TEXT NOT NULL,elapsed_ms INTEGER NOT NULL,estimated_cents INTEGER NOT NULL,
 status TEXT NOT NULL,artifact TEXT, PRIMARY KEY(project,task,attempt));
CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY AUTOINCREMENT, project TEXT NOT NULL,
 task TEXT, kind TEXT NOT NULL, ts REAL NOT NULL, data TEXT NOT NULL);
"""

class Ledger:
    def __init__(self, path):
        self.db = sqlite3.connect(path, timeout=30, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript(SCHEMA)

    @contextmanager
    def tx(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise

    def event(self, p, task, kind, data=None):
        self.db.execute("INSERT INTO events(project,task,kind,ts,data) VALUES(?,?,?,?,?)",
                        (p,task,kind,time.time(),canonical(data or {})))

    def create(self, spec):
        validate(spec)
        p, h = spec["id"], digest(spec)
        with self.tx():
            existing = self.db.execute("SELECT spec_hash FROM projects WHERE id=?",(p,)).fetchone()
            if existing:
                if existing[0] != h: raise ValueError("project ID already bound to different spec")
                return h
            if "parent" in spec:
                self.project(spec["parent"])
            self.db.execute("INSERT INTO projects(id,spec,spec_hash,budget) VALUES(?,?,?,?)",(p,canonical(spec),h,spec["budget_cents"]))
            self.db.executemany("INSERT INTO tasks(project,id,role,deps,cost) VALUES(?,?,?,?,?)",
                                [(p,i,r,canonical(d),c) for i,r,d,c in graph(spec)])
            self.event(p,None,"created",{"spec_hash":h})
        return h

    def project(self,p):
        r=self.db.execute("SELECT * FROM projects WHERE id=?",(p,)).fetchone()
        if r is None: raise ValueError("unknown project")
        return dict(r)

    def tasks(self,p):
        return [dict(r) for r in self.db.execute("SELECT * FROM tasks WHERE project=? ORDER BY rowid",(p,))]

    def approve(self,p,h):
        with self.tx():
            row=self.project(p)
            if row["spec_hash"] != h or row["cancelled"]: raise ValueError("approval mismatch/cancelled")
            self.db.execute("UPDATE projects SET approved=? WHERE id=?",(h,p))
            self.event(p,None,"approved",{"spec_hash":h})

    def cancel(self,p):
        with self.tx():
            self.project(p)
            self.db.execute("UPDATE projects SET cancelled=1 WHERE id=?",(p,))
            self.db.execute("UPDATE tasks SET status='cancelled',token=NULL WHERE project=? AND status IN ('pending','running')",(p,))
            self.event(p,None,"cancelled")

    @staticmethod
    def external_render(spec,task):
        return task.startswith("render:") and any("render:"+s["id"]==task and s["provider"] not in ("animatic","image-motion") for s in spec["shots"])

    def claim(self,p,lease=3600,now=None):
        now=time.time() if now is None else now
        if lease <= 0: raise ValueError("invalid lease")
        with self.tx():
            row=self.project(p)
            if row["cancelled"] or row["approved"] != row["spec_hash"]: return None
            spec=json.loads(row["spec"]); limit=spec.get("max_attempts",2)
            for t in self.tasks(p):
                if t["status"]=="running" and t["lease_until"]<=now:
                    status="failed" if t["attempts"]>=limit or t["cost"] or self.external_render(spec,t["id"]) else "pending"
                    self.db.execute("UPDATE tasks SET status=?,token=NULL,error='lease expired' WHERE project=? AND id=?",(status,p,t["id"]))
                    self.event(p,t["id"],"expired",{"disposition":status})
            tasks=self.tasks(p); statuses={t["id"]:t["status"] for t in tasks}
            for t in tasks:
                if t["status"]!="pending": continue
                deps=json.loads(t["deps"])
                if any(statuses[d] in ("failed","blocked","cancelled") for d in deps):
                    self.db.execute("UPDATE tasks SET status='blocked',error='dependency failed' WHERE project=? AND id=?",(p,t["id"]))
                    statuses[t["id"]]="blocked"; self.event(p,t["id"],"blocked"); continue
                if not all(statuses[d]=="done" for d in deps): continue
                if row["spent"]+t["cost"]>row["budget"]:
                    self.db.execute("UPDATE tasks SET status='failed',error='budget exhausted' WHERE project=? AND id=?",(p,t["id"]))
                    statuses[t["id"]]="failed"; self.event(p,t["id"],"budget_denied"); continue
                token=uuid.uuid4().hex
                self.db.execute("UPDATE projects SET spent=spent+? WHERE id=?",(t["cost"],p))
                self.db.execute("UPDATE tasks SET status='running',attempts=attempts+1,token=?,lease_until=? WHERE project=? AND id=?",(token,now+lease,p,t["id"]))
                self.event(p,t["id"],"claimed",{"cost_cents":t["cost"],"attempt":t["attempts"]+1})
                return dict(t,token=token,attempts=t["attempts"]+1)
            return None

    def finish(self,p,task,token,*,result=None,error=None,now=None,elapsed_ms=None):
        now=time.time() if now is None else now
        with self.tx():
            project=self.project(p)
            row=self.db.execute("SELECT * FROM tasks WHERE project=? AND id=?",(p,task)).fetchone()
            if not row or project["cancelled"] or row["status"]!="running" or row["token"]!=token or row["lease_until"]<=now:
                raise RuntimeError("stale or cancelled worker")
            if error:
                limit=json.loads(project["spec"]).get("max_attempts",2)
                status="pending" if row["attempts"]<limit and not row["cost"] and not self.external_render(json.loads(project["spec"]),task) else "failed"
            elif result is not None: status="done"
            else: raise ValueError("completion requires result or error")
            self.db.execute("UPDATE tasks SET status=?,result=?,error=?,token=NULL WHERE project=? AND id=?",
                            (status,canonical(result) if result is not None else None,error,p,task))
            if elapsed_ms is not None and task.startswith("render:"):
                shot=next(s for s in json.loads(project["spec"])["shots"] if "render:"+s["id"]==task)
                self.db.execute("INSERT INTO executions VALUES(?,?,?,?,?,?,?,?)",
                    (p,task,token,shot["provider"],elapsed_ms,row["cost"],"error" if error else "done",
                     result.get("sha256") if result else None))
            self.event(p,task,status,{"error":error} if error else {"result":result})

    def evidence(self,p,task):
        r=self.db.execute("SELECT status,result FROM tasks WHERE project=? AND id=?",(p,task)).fetchone()
        if not r or r["status"]!="done": raise RuntimeError(f"dependency not complete: {task}")
        return json.loads(r["result"])
