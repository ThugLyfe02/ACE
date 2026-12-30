"""Evidence-backed creative genome, routing, dataset and outcome analytics.

All observations remain local. Technical proxy scores are not quality labels.
A provider's performance is conditional on the authored task cohort, not a claim
of causal superiority. Exports are opt-in and exclude source paths and prompts.
"""
from __future__ import annotations
import json
import math
import time
from collections import defaultdict
from .contracts import canonical, digest, identifier, integer, keys, string
from .media import verified
from .feedback import SCHEMA as REVIEW_SCHEMA
from .world import compile_world

SCHEMA="""
CREATE TABLE IF NOT EXISTS executions(
 project TEXT NOT NULL,task TEXT NOT NULL,attempt TEXT NOT NULL,
 provider TEXT NOT NULL,elapsed_ms INTEGER NOT NULL,estimated_cents INTEGER NOT NULL,
 status TEXT NOT NULL,artifact TEXT, PRIMARY KEY(project,task,attempt));
CREATE TABLE IF NOT EXISTS audience(
 project TEXT NOT NULL, artifact TEXT NOT NULL, cohort TEXT NOT NULL, window TEXT NOT NULL,
 impressions INTEGER NOT NULL, starts INTEGER NOT NULL, completions INTEGER NOT NULL,
 watch_ms INTEGER NOT NULL, PRIMARY KEY(project,artifact,cohort,window));
CREATE TABLE IF NOT EXISTS dataset_grants(
 project TEXT PRIMARY KEY,spec_hash TEXT NOT NULL, granted INTEGER NOT NULL,ts REAL NOT NULL);
"""

def install(ledger):
    ledger.db.executescript(SCHEMA+REVIEW_SCHEMA)

def cohort(spec,shot):
    n=shot["end"]-shot["start"]; fps=spec["format"]["fps"]
    length="short" if n<=5*fps else "medium" if n<=15*fps else "long"
    shape="portrait" if spec["format"]["height"]>spec["format"]["width"] else "landscape"
    snapshot=compile_world(spec).get(shot["id"],{})
    return {"duration":length,"shape":shape,
            "reference":bool(shot.get("assets") or snapshot.get("references"))}

def genome(ledger):
    install(ledger)
    data=defaultdict(dict)
    query="""SELECT project,task,artifact,provider,avg(rating) AS rating
             FROM reviews GROUP BY project,task,artifact,provider"""
    for row in ledger.db.execute(query):
        p=json.loads(ledger.project(row["project"])["spec"])
        shot=next((s for s in p["shots"] if "inspect:"+s["id"]==row["task"]),None)
        if shot is None: continue
        k=(row["provider"],canonical(cohort(p,shot)))
        # A copied take is still one independent artifact; don't inflate confidence.
        data[k].setdefault(row["artifact"],[]).append(row["rating"])
    records=[]
    for (provider,context), artifacts in sorted(data.items()):
        ratings=[sum(v)/len(v) for v in artifacts.values()]
        records.append({"provider":provider,"cohort":json.loads(context),"unique_takes":len(ratings),
                        "rating_mean":round(sum(ratings)/len(ratings),4),
                        "shrunk_rating":round((sum(ratings)+15)/(len(ratings)+5),4),
                        "independent_experiment_required":True})
    return records

def route(ledger,spec,shot,offers,remaining_cents):
    """Recommend only; never replace an approved provider or initiate spend."""
    integer(remaining_cents,0,100_000_000)
    observed={(r["provider"],canonical(r["cohort"])):r for r in genome(ledger)}
    out=[]
    for offer in offers:
        keys(offer,("provider","enabled","authorized","cost_cents","gpu_count","vram_mb"),("max_cost_cents",))
        p=offer["provider"]
        if p not in ("animatic","magi2","magi2-preview","comfy-wan","comfy-ltx","lightx2v-wan","image-motion"): raise ValueError("unknown offer")
        if type(offer["enabled"]) is not bool or type(offer["authorized"]) is not bool: raise ValueError("invalid authorization")
        for k in ("cost_cents","gpu_count","vram_mb"): integer(offer[k],0,100_000_000)
        n=shot["end"]-shot["start"]; fps=spec["format"]["fps"]
        refs=set(shot.get("assets",[])+compile_world(spec).get(shot["id"],{}).get("references",[]))
        if not offer["enabled"] or not offer["authorized"]: reason="not enabled/authorized"
        elif offer["cost_cents"]>remaining_cents: reason="budget"
        elif p in ("magi2","magi2-preview") and offer["cost_cents"]<=0: reason="missing cost estimate"
        elif p=="image-motion" and len(refs)!=1: reason="one still required"
        elif p!="animatic" and len(refs)>1: reason="unsupported references"
        elif p in ("comfy-wan","comfy-ltx","lightx2v-wan") and not offer["gpu_count"]: reason="local GPU not declared"
        elif p=="magi2-preview" and (n!=10*fps or offer["gpu_count"]<8 or offer["vram_mb"]<80000): reason="preview resource/duration"
        elif p=="magi2" and (n%fps or not fps<=n<=30*fps or offer["gpu_count"]<8 or offer["vram_mb"]<240000): reason="full model resource/duration"
        else: reason=None
        obs=observed.get((p,canonical(cohort(spec,shot))))
        out.append({"provider":p,"eligible":reason is None,"reason":reason,
                    "estimated_cents":offer["cost_cents"],"evidence":obs,
                    "mode":"technical proxy" if p=="animatic" else "still animation" if p=="image-motion" else "generative video"})
    # Do not compare proxy to generative providers as though equivalent.
    for r in out:
        r["qualified_for_experiment"]=bool(r["eligible"] and r["evidence"] and r["evidence"]["unique_takes"]>=10)
    return {"offers":out,"automatic_switch":False,"approved_provider":shot["provider"]}

def operational_report(ledger):
    install(ledger)
    rows=[]
    for r in ledger.db.execute("""SELECT provider,count(*) AS attempts,sum(status='done') AS completed,
          sum(estimated_cents) AS reserved_estimate,avg(elapsed_ms) AS mean_ms
          FROM executions GROUP BY provider ORDER BY provider"""):
        rows.append(dict(r))
    return rows

def grant_dataset(ledger,p,approved_hash,allow):
    install(ledger)
    if type(allow) is not bool: raise ValueError("explicit grant required")
    with ledger.tx():
        row=ledger.project(p)
        if allow and ledger.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='trial_cases'").fetchone():
            from .governance import lineage
            if ledger.db.execute("SELECT 1 FROM trial_cases WHERE lineage=?",(lineage(ledger,p),)).fetchone():
                raise ValueError("holdout lineage reserved; dataset export forbidden")
        if row["spec_hash"]!=approved_hash or row["approved"]!=approved_hash or row["cancelled"]:
            raise ValueError("grant requires exact active approved spec")
        ledger.db.execute("INSERT INTO dataset_grants VALUES(?,?,?,?) ON CONFLICT(project) DO UPDATE SET spec_hash=excluded.spec_hash,granted=excluded.granted,ts=excluded.ts",
                          (p,approved_hash,int(allow),time.time()))
        ledger.event(p,None,"dataset_grant",{"allowed":allow,"spec_hash":approved_hash})

def dataset(ledger,root):
    """Opt-in, deduplicated manifest of verified technical evidence and human labels."""
    install(ledger); result=[]; seen=set()
    for grant in ledger.db.execute("SELECT * FROM dataset_grants WHERE granted=1 ORDER BY project"):
        p=grant["project"]; row=ledger.project(p)
        if row["cancelled"] or row["spec_hash"]!=grant["spec_hash"]: continue
        spec=json.loads(row["spec"])
        for shot in spec["shots"]:
            task="inspect:"+shot["id"]
            try:
                ev=ledger.evidence(p,task); verified(ev,root)
                critic=json.loads(verified(ev["critic"],root).read_text())
            except (RuntimeError,ValueError,OSError,KeyError): continue
            sha=ev["sha256"]
            if critic.get("artifact")!=sha or sha in seen: continue
            labels=[r[0] for r in ledger.db.execute("SELECT rating FROM reviews WHERE project=? AND task=? AND artifact=?",(p,task,sha))]
            if not labels: continue
            seen.add(sha)
            # Deterministic split grouped by project to reduce leakage across shots.
            lineage=p
            while True:
                parent=json.loads(ledger.project(lineage)["spec"]).get("parent")
                if not parent: break
                lineage=parent
            split="holdout" if int(digest({"project":lineage})[:8],16)%5==0 else "train"
            result.append({"artifact":sha,"provider":shot["provider"],"context":cohort(spec,shot),
                           "features":critic["metrics"],"labels":{"count":len(labels),"mean":sum(labels)/len(labels)},
                           "split":split,"grant_spec":grant["spec_hash"],"rights":"operator-authorized metadata"})
    return {"schema":"ace-dataset-v1","records":result,"digest":digest(result),
            "contains_media":False,"contains_prompts":False}

def record_audience(ledger,root,p,event):
    install(ledger)
    keys(event,("artifact","cohort","window","impressions","starts","completions","watch_ms"))
    identifier(event["cohort"]); string(event["window"],128)
    for k in ("impressions","starts","completions","watch_ms"): integer(event[k],0,10**15)
    if not 0<=event["completions"]<=event["starts"]<=event["impressions"]: raise ValueError("inconsistent funnel")
    ev=ledger.evidence(p,"qc"); verified(ev,root)
    if event["artifact"]!=ev["sha256"]: raise ValueError("audience artifact mismatch")
    duration_ms=1000*ev["frames"]/ev["fps"]
    if event["watch_ms"]>event["starts"]*duration_ms+1: raise ValueError("watch duration exceeds cohort bounds")
    with ledger.tx():
        ledger.db.execute("INSERT INTO audience VALUES(?,?,?,?,?,?,?,?)",
                          (p,ev["sha256"],event["cohort"],event["window"],event["impressions"],event["starts"],event["completions"],event["watch_ms"]))

def audience_report(ledger,p):
    install(ledger)
    output=[]
    for r in ledger.db.execute("SELECT * FROM audience WHERE project=? ORDER BY cohort,window",(p,)):
        # Never link user-level records; small groups are suppressed.
        if r["impressions"]<20: continue
        output.append({"cohort":r["cohort"],"window":r["window"],"impressions":r["impressions"],
                       "start_rate":r["starts"]/r["impressions"],
                       "completion_rate":r["completions"]/r["starts"] if r["starts"] else None,
                       "mean_watch_ms":r["watch_ms"]/r["starts"] if r["starts"] else None})
    return output
