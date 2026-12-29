"""Deterministic event-sourced world state and reference closure.

This is an authored continuity contract, not inferred ground truth. All state
transitions occur at shot boundaries; observed media remains independently reviewed.
"""
from __future__ import annotations
from copy import deepcopy
from .contracts import digest, identifier, integer, keys, string

def _state(properties):
    if not isinstance(properties,dict) or len(properties)>64:
        raise ValueError("invalid entity state")
    for name,value in properties.items():
        identifier(name)
        if type(value) not in (str,int,bool) or isinstance(value,str) and len(value)>512:
            raise ValueError("state values must be bounded scalars")
    return properties

def compile_world(spec):
    if "world" not in spec:
        if any("world" in s for s in spec["shots"]): raise ValueError("shot world requires project world")
        return {}
    world=spec["world"]
    keys(world,("entities",),("style",))
    if "style" in world: string(world["style"],2000)
    if not isinstance(world["entities"],list) or len(world["entities"])>200:
        raise ValueError("invalid world entities")
    entities={}; state={}; snapshots={}
    asset_ids={a["id"] for a in spec.get("assets",[])}
    for e in world["entities"]:
        keys(e,("id","kind","identity","initial"),("assets","locks"))
        i=identifier(e["id"])
        if i in entities: raise ValueError("duplicate world entity")
        if e["kind"] not in ("character","environment","prop","light"): raise ValueError("invalid entity kind")
        string(e["identity"],2000); _state(e["initial"])
        refs=e.get("assets",[]); locks=e.get("locks",[])
        if not isinstance(refs,list) or any(not isinstance(a,str) or a not in asset_ids for a in refs):
            raise ValueError("unknown world references")
        if not isinstance(locks,list) or any(not isinstance(k,str) or k not in e["initial"] for k in locks):
            raise ValueError("invalid immutable state field")
        entities[i]=e; state[i]=deepcopy(e["initial"])
    for shot in spec["shots"]:
        contract=shot.get("world",{})
        keys(contract,(),("visible","require","updates"))
        visible=contract.get("visible",[])
        if not isinstance(visible,list) or any(not isinstance(i,str) or i not in entities for i in visible) or len(visible)!=len(set(visible)):
            raise ValueError("invalid visible entities")
        before=deepcopy(state)
        for phase in ("require","updates"):
            entries=contract.get(phase,{})
            if not isinstance(entries,dict): raise ValueError("invalid world operation")
            for entity,props in entries.items():
                if entity not in visible: raise ValueError("world operation requires visible entity")
                _state(props)
                for key,value in props.items():
                    if key not in state[entity]: raise ValueError("undeclared state field")
                    if phase=="require":
                        if state[entity][key]!=value: raise ValueError(f"world precondition failed: {shot['id']}:{entity}:{key}")
                    else:
                        if key in entities[entity].get("locks",[]) and state[entity][key]!=value:
                            raise ValueError("cannot change locked world attribute")
                        state[entity][key]=value
        refs=sorted({a for i in visible for a in entities[i].get("assets",[])})
        snapshot={"entities":[{"id":i,"kind":entities[i]["kind"],"identity":entities[i]["identity"],
                    "before":before[i],"after":state[i].copy(),"assets":entities[i].get("assets",[])} for i in visible],
                  "style":world.get("style",""),"references":refs}
        snapshots[shot["id"]]=dict(snapshot,sha256=digest(snapshot))
    return snapshots

def effective_shot(shot,snapshot):
    """Compile model-visible identity/state, preserving the original shot contract."""
    if not snapshot: return shot.copy()
    import json
    out=shot.copy()
    out["prompt"] += "\nAuthored continuity constraints: "+json.dumps(snapshot,sort_keys=True,ensure_ascii=False)
    out["assets"]=list(dict.fromkeys(shot.get("assets",[])+snapshot["references"]))
    return out

def temporal_graph(spec):
    snapshots=compile_world(spec)
    return {"shots":[{"id":s["id"],"frame_start":s["start"],"frame_end_exclusive":s["end"],
                       "snapshot":snapshots.get(s["id"])} for s in spec["shots"]],
            "edges":[{"from":a["id"],"to":b["id"],"kind":"next"} for a,b in zip(spec["shots"],spec["shots"][1:])],
            "semantics":"authored, not visual verification"}
