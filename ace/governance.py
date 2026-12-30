"""Durable holdout enrollment, paired evaluation and explicit advisory promotion."""
from __future__ import annotations
import json
import time
import math
from fractions import Fraction
from .contracts import canonical,digest,identifier,integer,keys
from .media import verified
from .localgen import LOCAL_VIDEO,sha
from .production import install as install_production,accepted
from .world import compile_world

SCHEMA="""
CREATE TABLE IF NOT EXISTS trials(
 id TEXT PRIMARY KEY, protocol TEXT NOT NULL, protocol_sha TEXT NOT NULL, registered REAL NOT NULL);
CREATE TABLE IF NOT EXISTS trial_cases(
 trial TEXT NOT NULL, lineage TEXT NOT NULL UNIQUE, PRIMARY KEY(trial,lineage));
CREATE TABLE IF NOT EXISTS trial_decisions(
 trial TEXT NOT NULL, report_sha TEXT NOT NULL, reviewer TEXT NOT NULL, decision TEXT NOT NULL,
 created REAL NOT NULL, PRIMARY KEY(trial,report_sha,reviewer));
"""
def install(ledger):
    install_production(ledger);ledger.db.executescript(SCHEMA)
    from .intelligence import install as install_intelligence
    install_intelligence(ledger)

def lineage(ledger,p):
    seen=set()
    while True:
        if p in seen:raise ValueError("lineage cycle")
        seen.add(p);parent=json.loads(ledger.project(p)["spec"]).get("parent")
        if not parent:return p
        p=parent

def pair(ledger,case,baseline,challenger,preregister=False):
    keys(case,("baseline","challenger","shot"));i=identifier(case["shot"])
    projects=[ledger.project(identifier(case[k])) for k in ("baseline","challenger")]
    specs=[json.loads(p["spec"]) for p in projects]
    if any(p["cancelled"] or p["approved"]!=p["spec_hash"] for p in projects):raise ValueError("active approved pair required")
    if specs[0]["id"]==specs[1]["id"] or not specs[0].get("parent") or specs[0]["parent"]!=specs[1].get("parent"):
        raise ValueError("direct sibling plans required")
    if specs[0]["format"]!=specs[1]["format"]:raise ValueError("format mismatch")
    shots=[next((s for s in spec["shots"] if s["id"]==i),None) for spec in specs]
    if any(not s or s["provider"] not in LOCAL_VIDEO for s in shots):raise ValueError("generative shot required")
    if [s["profile"]["sha256"] for s in shots]!=[baseline,challenger]:raise ValueError("profile mismatch")
    # Compare all other shot fields, asset manifests and authored world context.
    if {k:v for k,v in shots[0].items() if k not in ("profile","cost_cents")}!={k:v for k,v in shots[1].items() if k not in ("profile","cost_cents")}:
        raise ValueError("confounded shot")
    if specs[0].get("assets",[])!=specs[1].get("assets",[]) or compile_world(specs[0]).get(i)!=compile_world(specs[1]).get(i):
        raise ValueError("reference/world mismatch")
    if preregister:
        for spec in specs:
            if any(t["attempts"] for t in ledger.tasks(spec["id"])):raise ValueError("register before execution")
    return projects,shots,lineage(ledger,specs[0]["id"])

def register(ledger,protocol):
    install(ledger);keys(protocol,("id","baseline_profile","challenger_profile","cases","min_wins_bp","max_losses_bp","min_latency_gain_bp"))
    trial=identifier(protocol["id"]);baseline=sha(protocol["baseline_profile"]);challenger=sha(protocol["challenger_profile"])
    if baseline==challenger:raise ValueError("distinct profile")
    integer(protocol["min_wins_bp"],5001,10000);integer(protocol["max_losses_bp"],0,10000);integer(protocol["min_latency_gain_bp"],0,10000)
    cases=protocol["cases"]
    if not isinstance(cases,list) or not 20<=len(cases)<=200:raise ValueError("20–200 independent holdout pairs")
    with ledger.tx():
        bindings=[];seen=set()
        previously_granted={lineage(ledger,r[0]) for r in ledger.db.execute("SELECT project FROM dataset_grants WHERE granted=1")}
        previously_granted.update(lineage(ledger,r["project"]) for r in ledger.db.execute("SELECT project,data FROM events WHERE kind='dataset_grant'") if json.loads(r["data"]).get("allowed"))
        for c in cases:
            projects,_,root=pair(ledger,c,baseline,challenger,True)
            if root in seen:raise ValueError("duplicate lineage")
            if root in previously_granted:raise ValueError("training-authorized lineage cannot enter holdout")
            seen.add(root);bindings.append({"case":c,"lineage":root,"spec_hashes":[p["spec_hash"] for p in projects]})
        body={"protocol":protocol,"bindings":bindings}
        ledger.db.execute("INSERT INTO trials VALUES(?,?,?,?)",(trial,canonical(body),digest(body),time.time()))
        ledger.db.executemany("INSERT INTO trial_cases VALUES(?,?)",[(trial,r) for r in seen])
    return dict(body,sha256=digest(body))

def evaluate(ledger,root,trial):
    install(ledger)
    row=ledger.db.execute("SELECT * FROM trials WHERE id=?",(trial,)).fetchone()
    if not row:raise ValueError("unknown trial")
    body=json.loads(row["protocol"])
    if digest(body)!=row["protocol_sha"]:raise ValueError("registration changed")
    p=body["protocol"];results=[];seen=set()
    for b in body["bindings"]:
        c=b["case"];i=c["shot"];task="inspect:"+i
        try:
            ps,_,line=pair(ledger,c,p["baseline_profile"],p["challenger_profile"])
            if line!=b["lineage"] or [x["spec_hash"] for x in ps]!=b["spec_hashes"]:raise ValueError("binding changed")
            ids=[x["id"] for x in ps];evs=[ledger.evidence(j,task) for j in ids]
            for ev in evs:verified(ev,root)
            hashes=[ev["sha256"] for ev in evs]
            if len(set(hashes))!=2 or seen.intersection(hashes):raise ValueError("duplicate artifact")
            reviews=[];times=[]
            for j,h in zip(ids,hashes):
                reviews.append({r["reviewer"]:r["rating"] for r in ledger.db.execute(
                    "SELECT reviewer,rating FROM reviews WHERE project=? AND task=? AND artifact=? AND ts>=?",
                    (j,task,h,row["registered"]))})
                rows=ledger.db.execute("SELECT elapsed_ms FROM executions WHERE project=? AND task=? AND status='done' AND artifact=?",
                                       (j,"render:"+i,h)).fetchall()
                if len(rows)!=1 or rows[0][0]<=0:raise ValueError("render timing missing")
                times.append(rows[0][0])
            common=sorted(set(reviews[0])&set(reviews[1]))
            if len(common)<2:raise ValueError("two common reviewers required")
            ratings=[sum(r[k] for k in common) for r in reviews]
            seen.update(hashes)
            results.append({"lineage":line,"artifacts":hashes,"reviewers":common,
                            "rating_sums":ratings,"ratings_by_reviewer":[[r[k] for k in common] for r in reviews],"elapsed_ms":times,
                            "challenger_accepted":accepted(ledger,ids[1],task,hashes[1])})
        except (ValueError,RuntimeError,OSError,KeyError) as exc:
            results.append({"lineage":b["lineage"],"incomplete":str(exc)})
    valid=[r for r in results if "artifacts" in r];n=len(valid)
    wins=sum(r["rating_sums"][1]>r["rating_sums"][0] for r in valid);losses=sum(r["rating_sums"][1]<r["rating_sums"][0] for r in valid)
    decisive=wins+losses
    probability=Fraction(sum(math.comb(decisive,j) for j in range(wins,decisive+1)),2**decisive) if decisive else Fraction(1)
    a=sum(r["elapsed_ms"][0] for r in valid);b=sum(r["elapsed_ms"][1] for r in valid)
    gain=(a-b)*10000//a if a else 0
    complete=n==len(p["cases"]);eligible=bool(complete and all(r["challenger_accepted"] for r in valid)
        and wins*10000>=p["min_wins_bp"]*n and losses*10000<=p["max_losses_bp"]*n
        and probability<Fraction(1,20) and gain>=p["min_latency_gain_bp"])
    report={"trial":trial,"registration":row["protocol_sha"],"cases":results,"complete":complete,"wins":wins,"losses":losses,
            "one_sided_p":float(probability),"aggregate_latency_gain_bp":gain,"eligible":eligible,"automatic_promotion":False,
            "limitations":"paired human reviews; no blinded or hardware-equivalence attestation"}
    return dict(report,sha256=digest(report))

def decide(ledger,root,trial,report_sha,reviewer,decision):
    identifier(reviewer);sha(report_sha)
    if decision not in ("approve","reject"):raise ValueError("invalid decision")
    report=evaluate(ledger,root,trial)
    if report["sha256"]!=report_sha or (decision=="approve" and not report["eligible"]):raise ValueError("report changed or ineligible")
    with ledger.tx():
        ledger.db.execute("INSERT INTO trial_decisions VALUES(?,?,?,?,?)",(trial,report_sha,reviewer,decision,time.time()))
    return status(ledger,root,trial)

def status(ledger,root,trial):
    r=evaluate(ledger,root,trial)
    decisions=[dict(d) for d in ledger.db.execute("SELECT reviewer,decision FROM trial_decisions WHERE trial=? AND report_sha=? ORDER BY reviewer",(trial,r["sha256"]))]
    return {"report":r,"decisions":decisions,"advisory_promotion":r["eligible"] and len(decisions)>=2 and all(d["decision"]=="approve" for d in decisions),
            "changes_runtime":False}
