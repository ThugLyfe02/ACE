"""Pre-registered, paired, holdout-only evidence qualification.

Qualification is advisory; no automatic code, policy or model promotion.
Counterfactual edits create independent plans that still need approval.
"""
from __future__ import annotations
import copy
import math
from .contracts import digest, identifier, integer, keys, validate

def counterfactual(spec,new_id,order):
    validate(spec); identifier(new_id)
    if new_id==spec["id"]: raise ValueError("new ID required")
    by_id={s["id"]:s for s in spec["shots"]}
    if not isinstance(order,list) or len(order)!=len(by_id) or set(order)!=set(by_id): raise ValueError("order must be full permutation")
    new=copy.deepcopy(spec); new.update(id=new_id,parent=spec["id"])
    pos=0; shots=[]
    for i in order:
        shot=copy.deepcopy(by_id[i]); n=shot["end"]-shot["start"]
        shot.update(start=pos,end=pos+n); pos+=n; shots.append(shot)
    new["shots"]=shots
    return validate(new)

def preregister(experiment):
    keys(experiment,("id","baseline","challenger","cases","min_pairs","min_wins_bp","max_regression_bp"))
    identifier(experiment["id"]); identifier(experiment["baseline"]); identifier(experiment["challenger"])
    if experiment["baseline"]==experiment["challenger"]: raise ValueError("same variant")
    integer(experiment["min_pairs"],20,10000); integer(experiment["min_wins_bp"],5001,10000)
    integer(experiment["max_regression_bp"],0,10000)
    cases=experiment["cases"]
    if not isinstance(cases,list) or len(cases)<experiment["min_pairs"] or len(cases)>10000:
        raise ValueError("holdout case count")
    for case in cases: identifier(case)
    if len(set(cases))!=len(cases): raise ValueError("duplicate case")
    return {"protocol":experiment,"hash":digest(experiment)}

def qualify(registration,observations):
    protocol=registration["protocol"]
    if preregister(protocol)["hash"]!=registration["hash"]: raise ValueError("registration changed")
    seen=set(); wins=losses=ties=0
    for o in observations:
        keys(o,("case","baseline","challenger","rating_baseline","rating_challenger","split","evidence"))
        if o["case"] not in protocol["cases"] or o["case"] in seen or o["split"]!="holdout":
            raise ValueError("non-preregistered/duplicate/non-holdout case")
        if (o["baseline"],o["challenger"])!=(protocol["baseline"],protocol["challenger"]):
            raise ValueError("variant mismatch")
        # External labels are operator-supplied. Digests identify evidence but
        # this pure evaluator is not a cryptographic attestation of their origin.
        if not isinstance(o["evidence"],str) or len(o["evidence"])!=64 or any(c not in "0123456789abcdef" for c in o["evidence"]):
            raise ValueError("evidence digest required")
        seen.add(o["case"]); a=integer(o["rating_baseline"],1,5); b=integer(o["rating_challenger"],1,5)
        wins+=b>a; losses+=b<a; ties+=a==b
    n=len(seen); decisive=wins+losses
    p=sum(math.comb(decisive,j) for j in range(wins,decisive+1))/(2**decisive) if decisive else 1.0
    complete=n==len(protocol["cases"])
    qualified=(complete and n>=protocol["min_pairs"] and wins*10000>=protocol["min_wins_bp"]*n
               and losses*10000<=protocol["max_regression_bp"]*n and p<0.05)
    return {"registration":registration["hash"],"observations":n,"wins":wins,"losses":losses,"ties":ties,
            "one_sided_sign_p":p,"complete":complete,"eligible_for_operator_review":qualified,
            "automatic_promotion":False,"evidence_origin":"operator supplied; independent validation required"}
