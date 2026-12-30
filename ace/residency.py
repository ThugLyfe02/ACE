"""Cooperative residency policy for an explicitly dedicated loopback worker."""
from __future__ import annotations
import os
import json
from contextlib import contextmanager
from pathlib import Path
from .contracts import digest,identifier,integer,keys
from .localgen import load_profile

@contextmanager
def worker_slot(root):
    """Root-local process lock; external clients and other roots are not fenced."""
    import fcntl
    path=Path(root)/".comfy-worker.lock"
    with path.open("a") as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as exc:raise RuntimeError("Comfy worker already reserved") from exc
        try:yield
        finally:fcntl.flock(lock,fcntl.LOCK_UN)

def queue_state(client):
    q=client.json("/queue")
    if not isinstance(q.get("queue_running"),list) or not isinstance(q.get("queue_pending"),list):raise ValueError("unexpected queue response")
    return {"running":len(q["queue_running"]),"pending":len(q["queue_pending"])}

def inspect(client):
    return {"queue":queue_state(client),"system":client.json("/system_stats"),
            "resident_weights":"not exposed by a portable API"}

def release_plan(client,origin):
    if any(queue_state(client).values()):raise ValueError("worker busy")
    body={"origin":origin,"operation":"unload-models-and-free-memory","queue":{"running":0,"pending":0}}
    return dict(body,sha256=digest(body))

def release(root,client,origin,approval):
    if os.getenv("ACE_DEDICATED_COMFY")!="1":raise RuntimeError("dedicated worker attestation required")
    with worker_slot(root):
        plan=release_plan(client,origin)
        if plan["sha256"]!=approval:raise ValueError("release approval mismatch")
        client.request("/free",{"unload_models":True,"free_memory":True})
    return {"requested":True,"verified_memory_release":False,"automatic":False,
            "limitation":"asynchronous worker request; verify memory independently"}

def schedule(ledger,root,record):
    keys(record,("projects","limit"),("last_profile",))
    projects=record["projects"];lim=integer(record["limit"],1,100)
    if not isinstance(projects,list) or not 1<=len(projects)<=100 or len(set(projects))!=len(projects):raise ValueError("project list")
    jobs=[]
    for i in projects:
        p=ledger.project(identifier(i))
        if p["cancelled"] or p["approved"]!=p["spec_hash"]:continue
        s=json.loads(p["spec"]);tasks={t["id"]:t for t in ledger.tasks(i)}
        for shot in s["shots"]:
            t=tasks["render:"+shot["id"]]
            if shot["provider"] not in ("comfy-wan","comfy-ltx") or t["status"]!="pending":continue
            if any(tasks[d]["status"]!="done" for d in json.loads(t["deps"])):continue
            if t["cost"]>p["budget"]-p["spent"]:continue
            profile=load_profile(root,shot["profile"],shot["provider"])
            jobs.append({"project":i,"task":t["id"],"profile":shot["profile"]["sha256"],
                        "weight_set":digest(profile["weights"]),"weights":sorted(set(profile["weights"].values())),"estimated_cents":t["cost"]})
    current=record.get("last_profile")
    if current is not None:
        from .localgen import sha
        sha(current)
    ordered=[];reserved={}
    while jobs and len(ordered)<lim:
        previous=ordered[-1] if ordered else None
        def rank(j):
            # Exact profile match first, then overlap of pinned weight files.
            overlap=len(set(j["weights"])&set(previous["weights"])) if previous else 0
            return (j["profile"]!=current,-overlap,j["project"],j["task"])
        j=min(jobs,key=rank);jobs.remove(j)
        p=ledger.project(j["project"]);used=reserved.get(j["project"],0)
        if used+j["estimated_cents"]>p["budget"]-p["spent"]:continue
        reserved[j["project"]]=used+j["estimated_cents"]
        ordered.append(j);current=j["profile"]
    return {"ready_order":ordered,"automatic_execution":False,"resident_state":"unknown; last profile is operator-supplied",
            "scope":"approved ready render tasks only; no reservations or DAG changes"}
