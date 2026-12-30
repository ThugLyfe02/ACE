"""Compile an original structured story brief into a deterministic shot plan.

No LLM is implied: the user or a separately authorized creative system supplies
the beats. Allocation uses exact integer arithmetic and reproducible tie breaks.
"""
from .contracts import integer, keys, validate

def allocate(total, weights):
    integer(total,1,216000)
    if not isinstance(weights,list) or not weights or len(weights)>total: raise ValueError("not enough frames")
    for w in weights: integer(w,1,100000)
    available=total-len(weights); weight_sum=sum(weights)
    pairs=[divmod(available*w,weight_sum) for w in weights]
    frames=[1+q for q,_ in pairs]
    remaining=total-sum(frames)
    for i in sorted(range(len(weights)),key=lambda i:(-pairs[i][1],i))[:remaining]:
        frames[i]+=1
    return frames

def compile_brief(brief):
    keys(brief,("id","brief","format","budget_cents","beats"),("assets","max_attempts","world","parent"))
    beats=brief["beats"]
    if not isinstance(beats,list) or not 1<=len(beats)<=200: raise ValueError("beat count")
    for b in beats:
        keys(b,("id","weight","prompt","look","camera","provider"),("assets","seed","cost_cents","aspect","transition","world","profile","motion"))
    frames=allocate(brief["format"]["frames"],[b["weight"] for b in beats])
    pos=0; shots=[]
    for b,n in zip(beats,frames):
        shot={k:v for k,v in b.items() if k!="weight"}
        shot.update(start=pos,end=pos+n)
        shots.append(shot); pos+=n
    return validate(dict({k:v for k,v in brief.items() if k!="beats"},shots=shots))

def revision_plan(old,new):
    """Explain the smallest affected production cone. No evidence reuse yet."""
    validate(old); validate(new)
    if old["id"]==new["id"]: raise ValueError("revision needs new project id")
    old_shots={s["id"]:s for s in old["shots"]}
    globals_changed=any(old.get(k)!=new.get(k) for k in ("format","assets","brief"))
    from .world import compile_world
    before,after=compile_world(old),compile_world(new)
    changed=[s["id"] for s in new["shots"] if globals_changed or old_shots.get(s["id"])!=s or before.get(s["id"])!=after.get(s["id"])]
    boundaries=[f"{a['id']}:{b['id']}" for a,b in zip(new["shots"],new["shots"][1:]) if a["id"] in changed or b["id"] in changed]
    removed=sorted(old_shots.keys()-{s["id"] for s in new["shots"]})
    return {"parent":old["id"],"revision":new["id"],"changed_shots":changed,"removed_shots":removed,
            "affected_boundaries":boundaries,"invalidate_edit_qc":bool(changed or removed),
            "reuse_performed":False}
