"""Explicit training permissions and audience experiments without causal claims."""
from __future__ import annotations
import json
from collections import defaultdict
from .assets import asset
from .contracts import canonical,digest,identifier,integer,keys,string
from .perceptual import install as index_install,checked,distance
from .media import verified
from .intelligence import install as audience_install
from .governance import lineage
from .production import accepted

SCHEMA="""
CREATE TABLE IF NOT EXISTS training_consent(
 asset TEXT PRIMARY KEY, sha TEXT NOT NULL, group_id TEXT NOT NULL, label TEXT NOT NULL,
 authorization TEXT NOT NULL, active INTEGER NOT NULL);
"""
def consent(ledger,root,record):
    ledger.db.executescript(SCHEMA);keys(record,("asset","group","label","authorization","allow"))
    a=asset(ledger,root,record["asset"]);g=identifier(record["group"]);label=string(record["label"],2000)
    auth=string(record["authorization"],2000)
    if type(record["allow"]) is not bool:raise ValueError("explicit permission")
    if record["allow"] and a["rights"] not in ("owned","licensed","public-domain"):raise ValueError("training rights")
    with ledger.tx():
        ledger.db.execute("INSERT INTO training_consent VALUES(?,?,?,?,?,?) ON CONFLICT(asset) DO UPDATE SET sha=excluded.sha,group_id=excluded.group_id,label=excluded.label,authorization=excluded.authorization,active=excluded.active",
                          (a["id"],a["sha256"],g,label,auth,int(record["allow"])))
    return {"asset":a["id"],"allowed":record["allow"],"sha256":a["sha256"]}

def corpus(ledger,root):
    ledger.db.executescript(SCHEMA);index_install(ledger)
    rows=ledger.db.execute("SELECT * FROM training_consent WHERE active=1 ORDER BY asset LIMIT 2001").fetchall()
    if len(rows)>2000:raise ValueError("corpus exceeds local pairwise grouping bound")
    entries=[]
    for r in rows:
        a=asset(ledger,root,r["asset"])
        if a["sha256"]!=r["sha"]:raise ValueError("consent artifact changed")
        row=ledger.db.execute("SELECT * FROM perceptual_index WHERE asset=?",(a["id"],)).fetchone()
        if a["media_type"]!="image" or not row:raise ValueError("training corpus requires indexed stills")
        d=checked(ledger,root,row)
        entries.append((r,a,d))
    parents=list(range(len(entries)))
    def find(i):
        while parents[i]!=i:
            parents[i]=parents[parents[i]];i=parents[i]
        return i
    def union(i,j):
        x,y=find(i),find(j)
        if x!=y:parents[max(x,y)]=min(x,y)
    for i,(r,a,d) in enumerate(entries):
        for j in range(i):
            rr,aa,dd=entries[j]
            if r["group_id"]==rr["group_id"] or a["sha256"]==aa["sha256"] or distance(d["features"],dd["features"])<=800:
                union(i,j)
    groups=defaultdict(list)
    for i,e in enumerate(entries):groups[find(i)].append(e)
    result=[]
    for group in groups.values():
        g=digest(sorted({r["group_id"] for r,a,d in group}))
        split="holdout" if int(g[:8],16)%5==0 else "train";seen=set()
        for r,a,d in group:
            if a["sha256"] in seen:continue
            seen.add(a["sha256"])
            result.append({"id":a["id"],"sha256":a["sha256"],"label":r["label"],"rights":a["rights"],
                           "authorization_sha":digest(r["authorization"]),"split":split,"component":g})
    body={"records":result,"groups":len(groups),"contains_media":False,
          "limitations":"operator training-rights declarations; heuristic duplicate grouping; new snapshots may change splits"}
    return dict(body,sha256=digest(body))

def audience_compare(ledger,root,record):
    audience_install(ledger);keys(record,("baseline","challenger","cohort","window","min_impressions"))
    cohort=identifier(record["cohort"]);window=string(record["window"],128)
    minimum=integer(record["min_impressions"],100,10**12)
    ids=[identifier(record[k]) for k in ("baseline","challenger")]
    if ids[0]==ids[1] or lineage(ledger,ids[0])!=lineage(ledger,ids[1]):raise ValueError("paired lineage required")
    values=[]
    for p in ids:
        proj=ledger.project(p)
        if proj["cancelled"] or proj["approved"]!=proj["spec_hash"]:raise ValueError("active approval required")
        ev=ledger.evidence(p,"qc");verified(ev,root)
        r=ledger.db.execute("SELECT * FROM audience WHERE project=? AND artifact=? AND cohort=? AND window=?",
                            (p,ev["sha256"],cohort,window)).fetchone()
        if not r or r["impressions"]<minimum or not r["starts"]:raise ValueError("missing/sparse comparable audience")
        values.append({"artifact":ev["sha256"],"frames":ev["frames"],"fps":ev["fps"],"impressions":r["impressions"],
                       "starts":r["starts"],"completions":r["completions"],"watch_ms":r["watch_ms"],
                       "accepted":accepted(ledger,p,"qc",ev["sha256"])})
    a,b=values
    if a["artifact"]==b["artifact"] or a["frames"]*b["fps"]!=b["frames"]*a["fps"]:raise ValueError("noncomparable creative")
    return {"pair":ids,"cohort":cohort,"window":window,"evidence":values,
            "start_rate_delta_bp":round(10000*(b["starts"]/b["impressions"]-a["starts"]/a["impressions"])),
            "completion_rate_delta_bp":round(10000*(b["completions"]/b["starts"]-a["completions"]/a["starts"])),
            "causal":False,"automatic_promotion":False}

def creative_genome(ledger,root):
    """Profile-level verified review memory, with artifact-level deduplication."""
    from .intelligence import cohort
    from .production import install
    install(ledger)
    groups=defaultdict(dict)
    for r in ledger.db.execute("SELECT project,task,artifact,avg(rating) AS rating,count(*) AS reviewers FROM reviews GROUP BY project,task,artifact"):
        p=ledger.project(r["project"])
        if p["cancelled"] or p["approved"]!=p["spec_hash"]:continue
        s=json.loads(p["spec"]);shot=next((x for x in s["shots"] if "inspect:"+x["id"]==r["task"]),None)
        if not shot:continue
        try:
            e=ledger.evidence(r["project"],r["task"]);verified(e,root)
            if e["sha256"]!=r["artifact"]:continue
        except (ValueError,RuntimeError,OSError):continue
        context=cohort(s,shot)
        key=(shot["provider"],shot.get("profile",{}).get("sha256"),shot["camera"],shot["look"],canonical(context))
        group=groups[key].setdefault(r["artifact"],[])
        group.append((r["rating"],accepted(ledger,r["project"],r["task"],r["artifact"])))
    result=[]
    for key,artifacts in groups.items():
        provider,profile,camera,look,context=key
        means=[sum(x[0] for x in g)/len(g) for g in artifacts.values()]
        accepted_count=sum(all(x[1] for x in g) for g in artifacts.values())
        result.append({"provider":provider,"profile_sha":profile,"camera":camera,"look":look,"context":json.loads(context),
                       "unique_artifacts":len(means),"accepted_artifacts":accepted_count,
                       "shrunk_rating":(sum(means)+15)/(len(means)+5),"generative":provider not in ("animatic","image-motion")})
    return {"records":sorted(result,key=lambda r:(-r["unique_artifacts"],r["provider"],r["camera"],r["look"])),
            "automatic_learning":False,"scope":"local verified observational data; no causal model selection"}
