"""Pixel-grounded spatiotemporal diagnostics and localized review candidates."""
from __future__ import annotations
import json
from .contracts import digest,integer
from .critic import sample_frames,distance
from .media import verified
from .world import compile_world

def local_changes(a,b):
    if len(a)!=3072 or len(b)!=3072:raise ValueError("RGB32")
    result=[]
    for y in range(0,32,8):
        for x in range(0,32,8):
            aa=b"".join(a[(r*32+x)*3:(r*32+x+8)*3] for r in range(y,y+8))
            bb=b"".join(b[(r*32+x)*3:(r*32+x+8)*3] for r in range(y,y+8))
            result.append(round(distance(aa,bb)*10000))
    return result

def translation(a,b):
    """Coarse translational alignment, not optical flow or subject tracking."""
    def value(dx,dy):
        total=0
        for y in range(4,28,2):
            for x in range(4,28,2):
                i=(y*32+x)*3;j=((y+dy)*32+x+dx)*3
                total+=sum(abs(a[i+k]-b[j+k]) for k in range(3))
        return total
    base=value(0,0)
    score,dx,dy=min((value(x,y),x,y) for x in range(-3,4) for y in range(-3,4))
    if score==base:dx=dy=0
    return {"dx_sample_px":dx,"dy_sample_px":dy,"unaligned_error_bp":base*10000//(144*3*255),
            "aligned_error_bp":score*10000//(144*3*255)}

def inspect(ledger,root,project,shot,limit=9):
    integer(limit,2,16)
    spec=json.loads(ledger.project(project)["spec"])
    s=next((x for x in spec["shots"] if x["id"]==shot),None)
    if not s:raise ValueError("unknown shot")
    ev=ledger.evidence(project,"inspect:"+shot);p=verified(ev,root)
    indices,frames=sample_frames(p,ev["frames"],limit)
    changes=[]
    for i,(a,b) in enumerate(zip(frames,frames[1:])):
        blocks=local_changes(a,b); motion=translation(a,b)
        changes.append({"from":indices[i],"to":indices[i+1],"motion":motion,"grid_change_bp":blocks})
    # Spike detections deliberately require context; ordinary movement is not a defect.
    hotspots=[]
    for i,c in enumerate(changes):
        neighbors=[changes[j]["grid_change_bp"] for j in (i-1,i+1) if 0<=j<len(changes)]
        if len(neighbors)<2:continue
        for k,v in enumerate(c["grid_change_bp"]):
            if v>=2500 and v>=2*max(1,*(n[k] for n in neighbors)):
                hotspots.append({"frame":c["to"],"x_bp":(k%4)*2500,"y_bp":(k//4)*2500,
                                 "width_bp":2500,"height_bp":2500,"change_bp":v})
    verified(ev,root)
    body={"project":project,"shot":shot,"artifact":ev["sha256"],"frames":indices,"transitions":changes,
          "review_regions":hotspots,"authored_world":compile_world(spec).get(shot),
          "status":"advisory","limitations":"coarse sampled pixel change; no identity, object or physics claim"}
    return dict(body,sha256=digest(body))

def cut_report(ledger,root,project):
    spec=json.loads(ledger.project(project)["spec"]); world=compile_world(spec)
    records=[]
    for a,b in zip(spec["shots"],spec["shots"][1:]):
        ea=ledger.evidence(project,"inspect:"+a["id"]);eb=ledger.evidence(project,"inspect:"+b["id"])
        _,fa=sample_frames(verified(ea,root),ea["frames"],2)
        _,fb=sample_frames(verified(eb,root),eb["frames"],2)
        records.append({"left":a["id"],"right":b["id"],"artifacts":[ea["sha256"],eb["sha256"]],
                        "pixel_change_bp":round(distance(fa[-1],fb[0])*10000),"alignment":translation(fa[-1],fb[0]),
                        "intention":b.get("transition","cut"),"world_before":world.get(a["id"]),"world_after":world.get(b["id"])})
    return {"project":project,"cuts":records,"automatic_rejection":False}
