"""Active review selection and multi-objective creative recommendations."""
from __future__ import annotations
import json
from fractions import Fraction
from .contracts import digest,identifier,integer,keys
from .media import verified
from .production import economics,accepted,install
from .intelligence import install as intelligence_install
from .governance import lineage
from .perceptual import distance,checked,install as perceptual_install
from .learning import SCHEMA as CONSENT_SCHEMA

def priority(ledger,root,record):
    """Diverse authorized asset label queue; never trains or exports raw media."""
    from .assets import asset
    keys(record,("scope","limit"))
    scope=identifier(record["scope"]);limit=integer(record["limit"],1,100)
    ledger.db.executescript(CONSENT_SCHEMA);perceptual_install(ledger)
    rows=ledger.db.execute("""SELECT p.*,c.label,c.authorization,c.group_id,c.sha AS consent_sha FROM perceptual_index p
        JOIN training_consent c ON p.asset=c.asset WHERE p.scope=? AND c.active=1 ORDER BY p.asset LIMIT 1001""",(scope,)).fetchall()
    # The existing corpus assigns duplicate components before splitting; never
    # choose a holdout asset for a training queue.
    from .learning import corpus
    train={r["id"] for r in corpus(ledger,root)["records"] if r["split"]=="train"}
    # Select underrepresented label/lineage groups, then maximize min visual separation.
    candidates=[];counts={}
    for r in rows[:1000]:
        if r["asset"] not in train:continue
        try:
            b=checked(ledger,root,r)
            if b["asset"]!=r["consent_sha"]:continue
            counts[r["label"]]=counts.get(r["label"],0)+1;candidates.append((r,b))
        except (ValueError,OSError,KeyError):continue
    chosen=[];seen=set();groups=set()
    while candidates and len(chosen)<limit:
        def score(item):
            r,b=item
            diversity=min((distance(b["features"],v["features"]) for _,v in chosen),default=10000)
            return (r["group_id"] in groups,counts[r["label"]],-diversity,r["asset"])
        item=min(candidates,key=score);candidates.remove(item);r,b=item
        if b["asset"] in seen or any(distance(b["features"],d["features"])<=800 for _,d in chosen):continue
        chosen.append(item);seen.add(b["asset"]);groups.add(r["group_id"])
    return {"queue":[{"asset":r["asset"],"sha256":b["asset"],"label":r["label"],"group":r["group_id"],
                      "reason":"underrepresented label and visual diversity"} for r,b in chosen],
            "truncated":len(rows)>1000,"automatic_training":False,"scope":scope,
            "limitation":"heuristic label coverage and diversity; not learned uncertainty"}

def optimize(ledger,root,record):
    """Pareto frontier of matched approved variants with complete observations."""
    intelligence_install(ledger);install(ledger)
    keys(record,("projects","cohort","window","min_impressions","max_cost_millicents","min_rating_bp"))
    ids=record["projects"]
    if not isinstance(ids,list) or not 2<=len(ids)<=100 or len(set(ids))!=len(ids):raise ValueError("unique variants")
    cohort=identifier(record["cohort"])
    if not isinstance(record["window"],str) or not record["window"] or len(record["window"])>128:raise ValueError("window")
    minimum=integer(record["min_impressions"],100,10**12);budget=integer(record["max_cost_millicents"],0,10**15)
    floor=integer(record["min_rating_bp"],0,10000)
    records=[];rejected=[];seen=set();base=None
    for pid in ids:
        p=ledger.project(identifier(pid));s=json.loads(p["spec"])
        context=(lineage(ledger,pid),s["format"])
        if base is None:base=context
        if context!=base:raise ValueError("same lineage and exact format required")
        try:
            if p["cancelled"] or p["approved"]!=p["spec_hash"]:raise ValueError("active approval required")
            qc=ledger.evidence(pid,"qc");verified(qc,root);sha=qc["sha256"]
            if sha in seen:raise ValueError("duplicate master")
            if not accepted(ledger,pid,"qc",sha):raise ValueError("master not accepted")
            ratings=[]
            for shot in s["shots"]:
                task="inspect:"+shot["id"];ev=ledger.evidence(pid,task);verified(ev,root)
                rr=[r[0] for r in ledger.db.execute("SELECT rating FROM reviews WHERE project=? AND task=? AND artifact=?",(pid,task,ev["sha256"]))]
                if len(rr)<2 or not accepted(ledger,pid,task,ev["sha256"]):raise ValueError("insufficient shot approval/reviews")
                ratings.append(Fraction(sum(rr)*2000,len(rr)))
            quality=sum(ratings)/len(ratings)
            if quality<floor:raise ValueError("quality floor")
            eco=economics(ledger,root,pid)
            if not eco["cost_coverage_complete"] or not eco["all_metered"]:raise ValueError("incomplete or estimated costs")
            if eco["observed_cost_millicents"]>budget:raise ValueError("cost ceiling")
            row=ledger.db.execute("SELECT * FROM audience WHERE project=? AND artifact=? AND cohort=? AND window=?",
                                  (pid,sha,cohort,record["window"])).fetchone()
            if not row or row["impressions"]<minimum or not row["starts"]:raise ValueError("audience evidence missing")
            elapsed=ledger.db.execute("SELECT sum(elapsed_ms) FROM executions WHERE project=?",(pid,)).fetchone()[0]
            if elapsed is None:raise ValueError("render elapsed missing")
            seen.add(sha)
            records.append({"project":pid,"sha256":sha,"quality_bp":int(quality),
                            "cost_millicents":eco["observed_cost_millicents"],"render_attempt_ms":elapsed,
                            "completion_rate_bp":row["completions"]*10000//row["starts"],
                            "impressions":row["impressions"],"attempts_claimed":eco["attempts_claimed"]})
        except (RuntimeError,ValueError,OSError,KeyError) as exc:rejected.append({"project":pid,"reason":str(exc)})
    def dominates(a,b):
        av=(a["quality_bp"],a["completion_rate_bp"],-a["cost_millicents"],-a["render_attempt_ms"])
        bv=(b["quality_bp"],b["completion_rate_bp"],-b["cost_millicents"],-b["render_attempt_ms"])
        return all(x>=y for x,y in zip(av,bv)) and av!=bv
    frontier=[b for b in records if not any(dominates(a,b) for a in records if a is not b)]
    return {"frontier":sorted(frontier,key=lambda x:(x["cost_millicents"],-x["quality_bp"],x["project"])),
            "eligible":records,"rejected":rejected,"automatic_promotion":False,
            "limitation":"observational matched cohort/window; costs and timings render-only; not causal"}

def review_queue(ledger,root,record):
    """Prioritize missing labels and disagreement on verified non-holdout takes."""
    intelligence_install(ledger);install(ledger);keys(record,("projects","limit"))
    ids=record["projects"];limit=integer(record["limit"],1,100)
    if not isinstance(ids,list) or not 1<=len(ids)<=100 or len(set(ids))!=len(ids):raise ValueError("project list")
    trial_table=ledger.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='trial_cases'").fetchone()
    reserved={r[0] for r in ledger.db.execute("SELECT lineage FROM trial_cases")} if trial_table else set()
    results=[];seen=set()
    for pid in sorted(ids):
        p=ledger.project(identifier(pid))
        if p["cancelled"] or p["approved"]!=p["spec_hash"] or lineage(ledger,pid) in reserved:continue
        s=json.loads(p["spec"])
        for x in s["shots"]:
            task="inspect:"+x["id"]
            try:
                ev=ledger.evidence(pid,task);verified(ev,root)
                if ev["sha256"] in seen:continue
                rows=[r[0] for r in ledger.db.execute("SELECT rating FROM reviews WHERE project=? AND task=? AND artifact=?",(pid,task,ev["sha256"]))]
                spread=max(rows)-min(rows) if rows else 0
                missing=max(0,2-len(rows))
                if not missing and not spread:continue
                seen.add(ev["sha256"])
                results.append({"project":pid,"shot":x["id"],"artifact":ev["sha256"],"ratings":len(rows),"rating_spread":spread,
                                "priority":missing*10+spread,"reason":"missing labels" if missing else "review disagreement"})
            except (ValueError,OSError,RuntimeError):continue
    return {"queue":sorted(results,key=lambda x:(-x["priority"],x["project"],x["shot"]))[:limit],
            "automatic_training":False,"heldout_excluded":True}
