"""Pinned, optional LightX2V CLI; no package/weight installation."""
from __future__ import annotations
import json
import os
import sys
from pathlib import Path
from .contracts import contained,file_hash,digest,keys,string,integer
from .localgen import sha,normalize_video,_reference
from .media import run

def pinned_repo(env_name,revision):
    if not os.getenv(env_name): raise RuntimeError("worker checkout not configured")
    repo=Path(os.environ[env_name]).resolve()
    actual=run(["git","rev-parse","HEAD"],cwd=repo).decode().strip()
    if actual!=revision or run(["git","status","--porcelain","--untracked-files=no"],cwd=repo).strip():
        raise RuntimeError("worker checkout not pinned/clean")
    return repo

def offline_env():
    return dict(os.environ,HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",HF_DATASETS_OFFLINE="1")

def validated_profile(root,reference):
    path=contained(root,reference["path"])
    if file_hash(path)!=sha(reference["sha256"]): raise ValueError("profile changed")
    p=json.loads(path.read_text())
    keys(p,("revision","model_path","config","config_sha256","weights","model_cls","task","native","license_review"))
    if len(p["revision"])!=40 or any(x not in "0123456789abcdef" for x in p["revision"]): raise ValueError("git revision")
    for k in ("model_path","config","license_review"): string(p[k],1000)
    if p["model_cls"] not in ("wan2.1","wan2.2") or p["task"] not in ("t2v","i2v"): raise ValueError("unsupported model or task")
    keys(p["native"],("width","height","fps","frames"))
    for k in ("width","height"): integer(p["native"][k],64,4096)
    integer(p["native"]["fps"],1,60); integer(p["native"]["frames"],1,21600)
    if not isinstance(p["weights"],dict) or not p["weights"]: raise ValueError("weight manifest required")
    for k,v in p["weights"].items():
        if file_hash(contained(root,k))!=sha(v): raise ValueError("weight digest mismatch")
    if file_hash(contained(root,p["config"]))!=sha(p["config_sha256"]): raise ValueError("config hash mismatch")
    return p

def render_light(shot,spec,root,out):
    if os.getenv("ACE_ENABLE_LIGHTX2V")!="1": raise RuntimeError("LightX2V disabled")
    p=validated_profile(root,shot["profile"]); repo=pinned_repo("ACE_LIGHTX2V_REPO",p["revision"])
    n=p["native"]; fmt=spec["format"]; frames=shot["end"]-shot["start"]
    if n["frames"]*fmt["fps"]<frames*n["fps"]: raise ValueError("native clip too short")
    ref=_reference(shot,spec,root)
    if (p["task"]=="i2v") != bool(ref): raise ValueError("reference/task mismatch")
    raw=out.parent/"light-output.mp4"
    cmd=[sys.executable,"-m","lightx2v.infer","--model_cls",p["model_cls"],"--task",p["task"],
         "--model_path",contained(root,p["model_path"]),"--config_json",contained(root,p["config"]),
         "--prompt",shot["prompt"]+"\nLook: "+shot["look"]+"\nCamera: "+shot["camera"],
         "--num_frames",n["frames"],"--size",n["height"],n["width"],"--seed",shot.get("seed",42),"--save_result_path",raw]
    if ref: cmd+=["--image_path",ref]
    run(cmd,cwd=repo,env=offline_env(),timeout=3300)
    normalize_video(raw,out,fmt,frames)
    return {"profile_sha256":digest(p),"raw_sha256":file_hash(raw),"runtime_revision":p["revision"]}
