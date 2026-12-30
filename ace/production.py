"""Evidence-linked creative tournaments, draft-to-master, repairs and economics."""
from __future__ import annotations
import copy
import json
import time
from .contracts import canonical,digest,identifier,integer,keys,string,validate
from .media import verified
from .feedback import SCHEMA as REVIEW_SCHEMA
from .assets import manifest_item,identity_get

SCHEMA="""
CREATE TABLE IF NOT EXISTS production_acceptance(
 project TEXT NOT NULL,task TEXT NOT NULL,artifact TEXT NOT NULL,
 reviewer TEXT NOT NULL,decision TEXT NOT NULL,note TEXT NOT NULL,ts REAL NOT NULL,
 PRIMARY KEY(project,task,artifact,reviewer));
CREATE TABLE IF NOT EXISTS cost_observations(
 project TEXT NOT NULL,task TEXT NOT NULL,attempt TEXT NOT NULL,
 electricity_millicents INTEGER NOT NULL,hardware_millicents INTEGER NOT NULL,
 provider_millicents INTEGER NOT NULL,basis TEXT NOT NULL,
 PRIMARY KEY(project,task,attempt));
"""

def install(ledger):
    ledger.db.executescript(SCHEMA+REVIEW_SCHEMA)

def accept(ledger,root,p,task,reviewer,decision,note):
    install(ledger); identifier(reviewer); string(note,2000)
    if task!="qc" and not task.startswith("inspect:"): raise ValueError("inspect or qc task required")
    if decision not in ("accept","reject"): raise ValueError("decision required")
    ev=ledger.evidence(p,task); verified(ev,root)
    with ledger.tx():
        if ledger.project(p)["cancelled"]: raise ValueError("cancelled project")
        ledger.db.execute("INSERT INTO production_acceptance VALUES(?,?,?,?,?,?,?)",
                          (p,task,ev["sha256"],reviewer,decision,note,time.time()))
        ledger.event(p,task,"creative_decision",{"artifact":ev["sha256"],"reviewer":reviewer,"decision":decision})

def accepted(ledger,p,task,sha):
    install(ledger)
    decisions=[r[0] for r in ledger.db.execute("SELECT decision FROM production_acceptance WHERE project=? AND task=? AND artifact=?",
                                              (p,task,sha))]
    return bool(decisions) and all(d=="accept" for d in decisions)

def record_cost(ledger,p,task,attempt,cost):
    install(ledger);keys(cost,("electricity_millicents","hardware_millicents","provider_millicents","basis"))
    for k in ("electricity_millicents","hardware_millicents","provider_millicents"): integer(cost[k],0,10**12)
    if cost["basis"] not in ("metered","operator-estimated"): raise ValueError("cost basis required")
    with ledger.tx():
        row=ledger.db.execute("SELECT 1 FROM executions WHERE project=? AND task=? AND attempt=?",(p,task,attempt)).fetchone()
        if not row: raise ValueError("unknown execution attempt")
        ledger.db.execute("INSERT INTO cost_observations VALUES(?,?,?,?,?,?,?)",
                       (p,task,attempt,cost["electricity_millicents"],cost["hardware_millicents"],cost["provider_millicents"],cost["basis"]))

def economics(ledger,root,p):
    install(ledger); project=ledger.project(p)
    joins=list(ledger.db.execute("""SELECT e.*,c.electricity_millicents,c.hardware_millicents,c.provider_millicents,c.basis
        FROM executions e LEFT JOIN cost_observations c ON e.project=c.project AND e.task=c.task AND e.attempt=c.attempt
        WHERE e.project=?""",(p,)))
    known=[r for r in joins if r["basis"]]
    # Claimed but expired/crashed attempts may not have a completion row.
    claimed=ledger.db.execute("SELECT count(*) FROM events WHERE project=? AND kind='claimed' AND task LIKE 'render:%'",(p,)).fetchone()[0]
    total=sum(r["electricity_millicents"]+r["hardware_millicents"]+r["provider_millicents"] for r in known)
    shots=[]
    spec=json.loads(project["spec"])
    for s in spec["shots"]:
        task="inspect:"+s["id"]
        try:
            ev=ledger.evidence(p,task);verified(ev,root)
        except (RuntimeError,ValueError,OSError):continue
        if accepted(ledger,p,task,ev["sha256"]):shots.append(ev["sha256"])
    try:
        qc=ledger.evidence(p,"qc"); verified(qc,root); film=accepted(ledger,p,"qc",qc["sha256"])
    except (RuntimeError,ValueError,OSError):film=False
    complete=len(known)==claimed==len(joins) and claimed>0
    return {"project":p,"attempts_claimed":claimed,"attempts_recorded":len(joins),"attempts_with_cost":len(known),
            "estimated_reservation_cents":project["spent"],"observed_cost_millicents":total,
            "cost_coverage_complete":complete,"all_metered":complete and all(r["basis"]=="metered" for r in known),
            "accepted_shots":len(shots),"accepted_film":film,
            "cost_per_accepted_shot_millicents":total/len(shots) if complete and shots else None,
            "cost_per_accepted_film_millicents":total if complete and film else None,
            "scope":"render attempts only; excludes edit/QA and unrecorded energy"}

def tournament(ledger,root,parent,children,shot,min_reviewers=2):
    install(ledger);integer(min_reviewers,1,20)
    if not children or len(set(children))!=len(children):raise ValueError("unique children required")
    baseline=json.loads(ledger.project(parent)["spec"])
    original=next(s for s in baseline["shots"] if s["id"]==shot)
    results=[]; seen=set()
    for p in children:
        s=json.loads(ledger.project(p)["spec"])
        if s.get("parent")!=parent: raise ValueError("not direct experiment child")
        candidate=next(x for x in s["shots"] if x["id"]==shot)
        if candidate["end"]-candidate["start"]!=original["end"]-original["start"] or s["format"]!=baseline["format"]:
            raise ValueError("noncomparable shot contract")
        try: ev=ledger.evidence(p,"inspect:"+shot);verified(ev,root)
        except (ValueError,RuntimeError,OSError):continue
        sha=ev["sha256"]
        if sha in seen:continue
        seen.add(sha)
        ratings=[r[0] for r in ledger.db.execute("SELECT rating FROM reviews WHERE project=? AND task=? AND artifact=?",(p,"inspect:"+shot,sha))]
        eligible=(candidate["provider"] not in ("animatic","image-motion") and len(ratings)>=min_reviewers and accepted(ledger,p,"inspect:"+shot,sha))
        results.append({"project":p,"artifact":sha,"provider":candidate["provider"],"rating_mean":sum(ratings)/len(ratings) if ratings else None,
                        "reviewers":len(ratings),"eligible":eligible})
    ranked=sorted((r for r in results if r["eligible"]),key=lambda r:(-r["rating_mean"],r["project"]))
    return {"results":results,"recommendation":ranked[0] if ranked else None,"automatic_promotion":False,
            "qualification":"human reviewed, direct-lineage, same-duration candidates; not a blinded causal test"}

def master_plan(ledger,root,parent,new_id,bindings,budget):
    """Image-first production: a new, independently approved plan with asset bank references."""
    identifier(new_id);integer(budget,0,100_000_000)
    old=json.loads(ledger.project(parent)["spec"]); new=copy.deepcopy(old)
    new.update(id=new_id,parent=parent,budget_cents=budget)
    if not isinstance(bindings,list) or len(bindings)!=len(new["shots"]): raise ValueError("one binding per shot")
    by={}
    for b in bindings:
        keys(b,("shot","reference","provider","profile","cost_cents"),("identity",))
        if b["shot"] in by:raise ValueError("duplicate shot")
        if b["provider"] not in ("comfy-wan","comfy-ltx","lightx2v-wan"):raise ValueError("local video provider required")
        integer(b["cost_cents"],0,budget);by[b["shot"]]=b
    assets={a["id"]:a for a in new.get("assets",[])}
    for s in new["shots"]:
        b=by[s["id"]]; image=manifest_item(ledger,root,b["reference"])
        from .assets import asset
        if asset(ledger,root,b["reference"])["media_type"]!="image":raise ValueError("image reference expected")
        if image["id"] in assets and assets[image["id"]]!=image:raise ValueError("asset identity conflict")
        assets[image["id"]]=image
        if "identity" in b:
            keys(b["identity"],("id","version"))
            bible=identity_get(ledger,root,b["identity"]["id"],b["identity"]["version"])
            if not any(r["id"]==image["id"] and r["sha256"]==image["sha256"] for r in bible["manifest"]["references"]):
                raise ValueError("reference not in pinned identity version")
            s["prompt"]+="\nIdentity constraints: "+canonical(bible["manifest"]["locked_attributes"])
        s.pop("motion",None)
        s.update(provider=b["provider"],profile=b["profile"],assets=[image["id"]],cost_cents=b["cost_cents"])
    new["assets"]=list(assets.values())
    if sum(s["cost_cents"] for s in new["shots"])>budget:raise ValueError("master exceeds budget")
    validate(new)
    from .world import compile_world,effective_shot
    snapshots=compile_world(new)
    if any(len(effective_shot(s,snapshots.get(s["id"])).get("assets",[]))!=1 for s in new["shots"]):
        raise ValueError("master worker currently supports one reference per shot including world refs")
    return new

def repair_plan(ledger,root,project,new_id,shot):
    spec=json.loads(ledger.project(project)["spec"]); new=copy.deepcopy(spec)
    new.update(id=identifier(new_id),parent=project)
    s=next(s for s in new["shots"] if s["id"]==shot)
    ev=ledger.evidence(project,"inspect:"+shot);verified(ev,root)
    report=json.loads(verified(ev["critic"],root).read_text())
    if report["artifact"]!=ev["sha256"]:raise ValueError("critic mismatch")
    corrections={"near_black_samples":"Increase visible subject illumination while preserving intended mood.",
        "near_white_samples":"Preserve highlight detail and reduce clipping.",
        "very_low_spatial_contrast":"Improve subject-background separation while preserving style.",
        "near_static_samples":"Consider intended camera and subject motion; preserve intentional stillness."}
    instructions=[corrections[f] for f in report["flags"] if f in corrections]
    if not instructions:raise ValueError("no supported proxy defect; human diagnosis needed")
    s["prompt"]+="\nReview hypotheses: "+" ".join(instructions)
    s["seed"]=(s.get("seed",42)+1)%(2**32)
    # New proposal only. No paid work or self-rewriting.
    return {"spec":validate(new),"artifact":ev["sha256"],"hypotheses":instructions,"requires_approval":True}
