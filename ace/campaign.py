"""Deterministic director, budgeted creative variants and cost accounting."""
from __future__ import annotations
import copy
import re
from .contracts import digest,integer,identifier,string,keys,validate
from .planner import allocate

def director(brief):
    keys(brief,("id","brief","format","budget_cents"),("max_shots",))
    identifier(brief["id"]); text=string(brief["brief"])
    count=integer(brief.get("max_shots",6),1,12)
    # Conservative segmentation preserves authored content, not an invented LLM.
    lines=[s.strip() for s in re.split(r"[\n]+|(?<=[.!?])\s+",text) if s.strip()]
    if len(lines)>count:
        lines=lines[:count-1]+[" ".join(lines[count-1:])]
    cameras=("wide establishing","medium action","detail","wide resolution")
    frames=allocate(brief["format"]["frames"],[max(1,min(100,len(x.split()))) for x in lines])
    shots=[]; start=0
    for i,(line,n) in enumerate(zip(lines,frames)):
        shots.append({"id":f"shot-{i+1:02d}","start":start,"end":start+n,"prompt":line,
                      "look":"coherent original cinematic treatment","camera":cameras[min(i,len(cameras)-1)],"provider":"animatic"})
        start+=n
    spec={k:v for k,v in brief.items() if k!="max_shots"};spec["shots"]=shots
    return validate(spec)

def campaign(spec,variants,max_budget):
    validate(spec); integer(max_budget,0,100_000_000)
    if not isinstance(variants,list) or not 1<=len(variants)<=20: raise ValueError("variant count")
    projects=[]; ids=set(); total=0
    for v in variants:
        keys(v,("id","camera","look","seed"))
        i=identifier(v["id"])
        if i in ids or i==spec["id"]: raise ValueError("duplicate variant")
        ids.add(i); string(v["camera"],200); string(v["look"],200)
        integer(v["seed"],0,2**32-1)
        child=copy.deepcopy(spec); child.update(id=i,parent=spec["id"])
        for shot in child["shots"]:
            shot.update(camera=v["camera"],look=v["look"],seed=v["seed"])
        cost=sum(s.get("cost_cents",0) for s in child["shots"])
        total+=cost; child["budget_cents"]=cost
        projects.append({"spec":validate(child),"estimated_cents":cost,"approval_sha256":digest(child)})
    if total>max_budget: raise ValueError("campaign exceeds estimated budget")
    return {"variants":projects,"total_estimated_cents":total,"publication":"disabled","approval":"each variant independently"}

def cost_estimate(power_w,seconds,electricity_cents_kwh,hardware_cents_hour=0):
    for v,lo,hi in ((power_w,0,100000),(seconds,0,10**8),(electricity_cents_kwh,0,100000),(hardware_cents_hour,0,10**7)):
        integer(v,lo,hi)
    kwh=power_w*seconds/3_600_000
    return {"kwh":kwh,"electricity_cents":kwh*electricity_cents_kwh,
            "hardware_amortization_cents":hardware_cents_hour*seconds/3600,
            "total_estimated_cents":kwh*electricity_cents_kwh+hardware_cents_hour*seconds/3600,
            "api_fee_cents":0,"basis":"operator assumptions, not measured power or billed cost"}
