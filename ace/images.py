"""Standalone approved image production; output can become an owned asset."""
import json
import time
from pathlib import Path
from .contracts import canonical,digest,file_hash,keys,identifier,integer,string,contained
from .localgen import load_profile,execute_comfy,sha
from .media import run

def validate_image(plan):
    keys(plan,("id","provider","prompt","seed","profile","width","height"),("reference",))
    identifier(plan["id"]); string(plan["prompt"],12000)
    if plan["provider"]!="comfy-zimage": raise ValueError("image provider")
    integer(plan["seed"],0,2**32-1)
    for k in ("width","height"): integer(plan[k],64,4096)
    keys(plan["profile"],("path","sha256")); sha(plan["profile"]["sha256"])
    if "reference" in plan:
        keys(plan["reference"],("path","sha256","rights"))
        sha(plan["reference"]["sha256"])
        if plan["reference"]["rights"] not in ("owned","licensed","public-domain"): raise ValueError("reference rights")
    return plan

def image_job(root,plan,approval,client=None):
    validate_image(plan)
    if digest(plan)!=approval: raise ValueError("image approval mismatch")
    p=load_profile(root,plan["profile"],plan["provider"])
    if (p["native"]["width"],p["native"]["height"])!=(plan["width"],plan["height"]):
        raise ValueError("image dimensions/profile mismatch")
    ref=None
    if "reference" in plan:
        ref=contained(root,plan["reference"]["path"])
        if file_hash(ref)!=plan["reference"]["sha256"]: raise ValueError("reference changed")
    folder=contained(root,Path("images")/plan["id"])
    # Never resubmit an ambiguous job. A new ID requires a new explicit approval.
    folder.mkdir(parents=True,exist_ok=False)
    (folder/"plan.json").write_text(canonical(plan))
    raw=folder/"raw"; out=folder/"image.png"
    from .residency import worker_slot
    with worker_slot(root):
        receipt=execute_comfy(p,plan["prompt"],plan["seed"],raw,ref,client=client)
    details=json.loads(run(["ffprobe","-v","error","-show_streams","-of","json",raw]))
    streams=details["streams"]
    if len(streams)!=1 or (streams[0].get("width"),streams[0].get("height"))!=(plan["width"],plan["height"]):
        raise ValueError("invalid image dimensions")
    run(["ffmpeg","-v","error","-i",raw,"-frames:v","1","-threads","1",out])
    report={"plan_sha256":approval,"path":str(out),"sha256":file_hash(out),"worker":receipt,"review":"pending human approval"}
    (folder/"result.json").write_text(canonical(report))
    return report
