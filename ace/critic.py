"""Pixel-grounded review with bounded frame samples, no synthetic VLM claims."""
from __future__ import annotations
import math
import base64
from .media import run, verified
from .contracts import digest, integer

SIZE=32
BYTES=SIZE*SIZE*3
VERSION="pixel-critic-v1"

def sample_frames(path,n,limit=9):
    integer(n,1,216000); integer(limit,2,32)
    indexes=sorted({i*(n-1)//(min(n,limit)-1) for i in range(min(n,limit))}) if n>1 else [0]
    select="+".join(f"eq(n\\,{i})" for i in indexes)
    raw=run(["ffmpeg","-v","error","-threads","1","-i",path,"-vf",f"select={select},scale={SIZE}:{SIZE}","-fps_mode","passthrough","-pix_fmt","rgb24","-f","rawvideo","-"])
    if len(raw)!=len(indexes)*BYTES: raise ValueError("sample decode length mismatch")
    return indexes,[raw[i:i+BYTES] for i in range(0,len(raw),BYTES)]

def distance(a,b):
    if len(a)!=len(b) or not a: raise ValueError("invalid pixel samples")
    return sum(abs(x-y) for x,y in zip(a,b))/(255*len(a))

def metrics(frames):
    if not frames or any(len(f)!=BYTES for f in frames): raise ValueError("invalid frames")
    levels=[]; std=[]; clipped=[]
    for f in frames:
        luma=[(54*f[i]+183*f[i+1]+19*f[i+2])/256 for i in range(0,len(f),3)]
        mean=sum(luma)/len(luma)
        levels.append(mean/255)
        std.append(math.sqrt(sum((v-mean)**2 for v in luma)/len(luma))/255)
        clipped.append(sum(v<5 or v>250 for v in luma)/len(luma))
    diffs=[distance(a,b) for a,b in zip(frames,frames[1:])]
    return {"mean_luma":round(sum(levels)/len(levels),6),"min_luma":round(min(levels),6),
            "max_luma":round(max(levels),6),"mean_spatial_contrast":round(sum(std)/len(std),6),
            "mean_clipping":round(sum(clipped)/len(clipped),6),
            "mean_sample_change":round(sum(diffs)/len(diffs),6) if diffs else None,
            "max_sample_change":round(max(diffs),6) if diffs else None}

def critique(evidence,root,include_boundaries=False):
    path=verified(evidence,root); indexes,frames=sample_frames(path,evidence["frames"])
    m=metrics(frames); issues=[]
    if m["max_luma"]<0.025: issues.append("near_black_samples")
    if m["min_luma"]>0.975: issues.append("near_white_samples")
    if m["mean_spatial_contrast"]<0.012: issues.append("very_low_spatial_contrast")
    if m["mean_sample_change"] is not None and m["max_sample_change"]<0.002:
        issues.append("near_static_samples")
    report={"version":VERSION,"artifact":evidence["sha256"],"frames_sampled":indexes,"metrics":m,
            "flags":issues,"semantic_judgment":"not assessed","disposition":"human_review" if issues else "no_proxy_flags"}
    if include_boundaries:
        report["boundary_pixels"]={"first":base64.b64encode(frames[0]).decode(),"last":base64.b64encode(frames[-1]).decode()}
    return dict(report,report_hash=digest(report))
