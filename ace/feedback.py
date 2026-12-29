"""Human-review memory. Never promotes a model from proxy QC alone."""
import json
import time
from collections import defaultdict
from .contracts import canonical, identifier, integer, string
from .media import verified

SCHEMA="""
CREATE TABLE IF NOT EXISTS reviews(
 project TEXT NOT NULL, task TEXT NOT NULL, artifact TEXT NOT NULL, reviewer TEXT NOT NULL,
 provider TEXT NOT NULL, rating INTEGER NOT NULL, note TEXT NOT NULL, ts REAL NOT NULL,
 PRIMARY KEY(project,task,artifact,reviewer));
"""

def record(ledger,root,project,shot,reviewer,rating,note):
    identifier(shot); identifier(reviewer); integer(rating,1,5); string(note,2000)
    task="inspect:"+shot
    ledger.db.executescript(SCHEMA)
    with ledger.tx():
        evidence=ledger.evidence(project,task)
        verified(evidence,root)
        spec=json.loads(ledger.project(project)["spec"])
        item=next(s for s in spec["shots"] if s["id"]==shot)
        ledger.db.execute("INSERT INTO reviews VALUES(?,?,?,?,?,?,?,?)",
                          (project,task,evidence["sha256"],reviewer,item["provider"],rating,note,time.time()))
        ledger.event(project,task,"human_review",{"artifact":evidence["sha256"],"reviewer":reviewer,"rating":rating})

def insights(ledger):
    ledger.db.executescript(SCHEMA)
    aggregate=defaultdict(list)
    # One average per artifact, not one observation per reviewer.
    for r in ledger.db.execute("SELECT provider,project,task,artifact,avg(rating) AS rating FROM reviews GROUP BY provider,project,task,artifact"):
        aggregate[r["provider"]].append(r["rating"])
    return [{"provider":p,"reviewed_takes":len(v),"mean_rating":round(sum(v)/len(v),3),
             "shrunk_rating":round((sum(v)+5*3)/(len(v)+5),3),
             "eligible_for_experiment":len(v)>=10,
             "caveat":"Observational; not causal, not automatic promotion."}
            for p,v in sorted(aggregate.items())]
