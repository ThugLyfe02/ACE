"""Crash-conscious, explicit local benchmark campaigns using the real render graph."""
from __future__ import annotations
import json
import time
import statistics
from .contracts import canonical,digest,identifier,keys
from .media import verified
from .engine import work
from .hardware import inventory
from .calibration import host_key

SCHEMA="""
CREATE TABLE IF NOT EXISTS benchmark_campaign(
 id TEXT PRIMARY KEY, protocol TEXT NOT NULL, sha TEXT NOT NULL, host TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS benchmark_runs(
 campaign TEXT NOT NULL, project TEXT NOT NULL UNIQUE, status TEXT NOT NULL,
 started REAL NOT NULL, report TEXT, report_sha TEXT, PRIMARY KEY(campaign,project));
"""
def install(ledger):ledger.db.executescript(SCHEMA)

def register(ledger,root,record):
    install(ledger);keys(record,("id","projects"))
    i=identifier(record["id"]);projects=record["projects"]
    if not isinstance(projects,list) or not 1<=len(projects)<=30 or len(set(projects))!=len(projects):raise ValueError("unique projects")
    bindings=[]
    for name in projects:
        p=ledger.project(identifier(name));s=json.loads(p["spec"])
        if p["cancelled"] or p["approved"]!=p["spec_hash"] or any(t["attempts"] for t in ledger.tasks(name)):raise ValueError("fresh approved project required")
        if any(x["provider"] in ("magi2","magi2-preview") or x.get("cost_cents",0) for x in s["shots"]):raise ValueError("local zero-provider-fee workload only")
        bindings.append({"project":name,"spec_sha":p["spec_hash"],"format":s["format"],
                         "providers":sorted({x["provider"] for x in s["shots"]})})
    body={"id":i,"bindings":bindings,"host":host_key(inventory(root))}
    with ledger.tx():
        ledger.db.execute("INSERT INTO benchmark_campaign VALUES(?,?,?,?)",(i,canonical(body),digest(body),body["host"]))
        ledger.db.executemany("INSERT INTO benchmark_runs VALUES(?,?,?,0,NULL,NULL)",[(i,p,"pending") for p in projects])
    return dict(body,sha256=digest(body))

def registration(ledger,i):
    install(ledger);r=ledger.db.execute("SELECT * FROM benchmark_campaign WHERE id=?",(i,)).fetchone()
    if not r:raise ValueError("unknown benchmark")
    b=json.loads(r["protocol"])
    if digest(b)!=r["sha"] or b["host"]!=r["host"]:raise ValueError("benchmark registration changed")
    return b,r["sha"]

def execute(ledger,root,i,approval):
    b,h=registration(ledger,i)
    if h!=approval or b["host"]!=host_key(inventory(root)):raise ValueError("approval or hardware mismatch")
    # Pending work may proceed after a prior failed project, but a crash is an
    # ambiguous execution and deliberately blocks the remaining campaign.
    if ledger.db.execute("SELECT 1 FROM benchmark_runs WHERE campaign=? AND status='running'",(i,)).fetchone():raise ValueError("reconcile ambiguous campaign; never resubmit")
    for entry in b["bindings"]:
        p=entry["project"]
        status=ledger.db.execute("SELECT status FROM benchmark_runs WHERE campaign=? AND project=?",(i,p)).fetchone()[0]
        if status!="pending":continue
        row=ledger.project(p)
        if row["cancelled"] or row["spec_hash"]!=entry["spec_sha"] or row["approved"]!=row["spec_hash"] or any(t["attempts"] for t in ledger.tasks(p)):
            raise ValueError("project changed or already attempted")
        with ledger.tx():
            if ledger.db.execute("SELECT 1 FROM benchmark_runs WHERE campaign=? AND status='running'",(i,)).fetchone():raise RuntimeError("another campaign project running")
            n=ledger.db.execute("UPDATE benchmark_runs SET status='running',started=? WHERE campaign=? AND project=? AND status='pending'",(time.time(),i,p)).rowcount
            if n!=1:raise RuntimeError("concurrent campaign")
        start=time.monotonic()
        error=None;artifact=None
        try:
            ts=work(ledger,p,root)
            success=all(t["status"]=="done" for t in ts)
            if success:
                ev=ledger.evidence(p,"qc");verified(ev,root);artifact=ev["sha256"]
            else:error="incomplete task graph"
        except Exception as exc:
            success=False;error=type(exc).__name__
        report={"project":p,"spec_sha":entry["spec_sha"],"elapsed_ms":round((time.monotonic()-start)*1000),
                "artifact":artifact,"success":success,"error":error,
                "renders":[dict(r) for r in ledger.db.execute("SELECT task,provider,elapsed_ms,status,artifact FROM executions WHERE project=? ORDER BY task,attempt",(p,))],
                "task_status":{t["id"]:t["status"] for t in ledger.tasks(p)}}
        with ledger.tx():
            ledger.db.execute("UPDATE benchmark_runs SET status=?,report=?,report_sha=? WHERE campaign=? AND project=? AND status='running'",
                              ("done" if success else "failed",canonical(report),digest(report),i,p))
    return summary(ledger,root,i)

def summary(ledger,root,i):
    b,h=registration(ledger,i);reports=[];groups={}
    for r in ledger.db.execute("SELECT * FROM benchmark_runs WHERE campaign=? ORDER BY rowid",(i,)):
        if not r["report"]:
            reports.append({"project":r["project"],"status":r["status"]});continue
        report=json.loads(r["report"])
        if digest(report)!=r["report_sha"]:raise ValueError("benchmark report changed")
        if report["success"]:
            ev=ledger.evidence(r["project"],"qc");verified(ev,root)
            if ev["sha256"]!=report["artifact"]:raise ValueError("benchmark artifact mismatch")
        reports.append(report)
        entry=next(x for x in b["bindings"] if x["project"]==r["project"])
        key=canonical({"format":entry["format"],"providers":entry["providers"]})
        groups.setdefault(key,[]).append(report)
    cohorts=[]
    for key,rs in groups.items():
        time_ms=[r["elapsed_ms"] for r in rs if r["success"]]
        cohorts.append({"workload":json.loads(key),"runs":len(rs),"successes":len(time_ms),
                        "median_ms":statistics.median(time_ms) if time_ms else None,
                        "max_ms":max(time_ms) if time_ms else None})
    return {"campaign":i,"registration":h,"host":b["host"],"runs":reports,"cohorts":cohorts,
            "billing":"no external provider fees authorized; electricity/hardware not measured here",
            "limitation":"observed wall time; workload groups do not establish equivalent prompts or creative quality"}

def image_benchmark(root,plan,approval,client=None):
    """Actual single local image job; model quality remains pending review."""
    from .images import validate_image,image_job
    from .contracts import contained,file_hash
    validate_image(plan)
    if digest(plan)!=approval:raise ValueError("image benchmark approval mismatch")
    before=host_key(inventory(root));start=time.monotonic()
    result=image_job(root,plan,approval,client)
    elapsed=round((time.monotonic()-start)*1000)
    if file_hash(contained(root,result["path"]))!=result["sha256"]:raise ValueError("image changed")
    body={"artifact":result["sha256"],"plan":approval,"host":before,"elapsed_ms":elapsed,
          "worker":result["worker"],"creative_review":"pending","billing":"local worker; electricity and hardware not measured"}
    report=dict(body,sha256=digest(body))
    path=contained(root,"images/"+plan["id"]+"/benchmark.json")
    with path.open("x") as f:f.write(canonical(report))
    return report
