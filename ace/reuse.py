"""Surgical revision reuse: exact render inputs + local reproducible toolchain.

Only offline animatics and still-motion renders are eligible. GPU weights / kernels require a stronger
execution identity, so GPU reuse fails closed. Copies isolate parent/child files.
"""
from __future__ import annotations
import json
import shutil
from .contracts import digest, file_hash
from .media import run, verified, probe, checked_evidence
from .world import compile_world, effective_shot

def toolchain(provider="animatic"):
    import inspect
    from .media import render_animatic, run as media_run
    from .motion import render_motion
    renderer=render_animatic if provider=="animatic" else render_motion
    return digest({"ffmpeg":run(["ffmpeg","-version"]).decode(),
                   "renderer":inspect.getsource(renderer),"executor":inspect.getsource(media_run),"schema":1})

def render_key(spec,shot,tool=None):
    snapshots=compile_world(spec)
    effective=effective_shot(shot,snapshots.get(shot["id"]))
    inputs={k:v for k,v in effective.items() if k not in ("id","start","end","cost_cents","transition","world")}
    refs=set(effective.get("assets",[]))
    return digest({"inputs":inputs,"assets":[a for a in spec.get("assets",[]) if a["id"] in refs],
                   "format":{k:v for k,v in spec["format"].items() if k!="frames"},
                   "frames":shot["end"]-shot["start"],"tool":tool or toolchain(shot["provider"])})

def reuse_take(ledger,spec,shot,root,out):
    parent=spec.get("parent")
    if not parent or shot["provider"] not in ("animatic","image-motion"): return None
    parent_row=ledger.project(parent)
    if parent_row["cancelled"]: return None
    old=json.loads(parent_row["spec"])
    old_shot=next((s for s in old["shots"] if s["id"]==shot["id"]),None)
    if not old_shot or old_shot["provider"] not in ("animatic","image-motion"): return None
    key=render_key(spec,shot)
    if key!=render_key(old,old_shot): return None
    try:
        ev=ledger.evidence(parent,"render:"+shot["id"])
        if ev.get("render_key")!=key: return None
        src=verified(ev,root)
        shutil.copyfile(src,out)
        copied=checked_evidence(dict(ev,path=str(out.resolve())),root,spec["format"],shot["end"]-shot["start"])
        if copied["sha256"]!=ev["sha256"]: raise ValueError("copy hash mismatch")
    except (ValueError,RuntimeError,OSError):
        out.unlink(missing_ok=True); return None
    return dict(copied,render_key=key,reused_from=parent)
