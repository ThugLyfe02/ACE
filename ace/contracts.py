"""Strict, frame-addressed production contracts; no implicit timing."""
from __future__ import annotations
import hashlib
import json
import re
from pathlib import Path

ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")

def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)

def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()

def file_hash(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()

def identifier(value):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise ValueError(f"invalid identifier: {value!r}")
    return value

def integer(value, lo, hi):
    if type(value) is not int or not lo <= value <= hi:
        raise ValueError(f"integer required in [{lo}, {hi}]")
    return value

def string(value, max_len=12000):
    if not isinstance(value, str) or not value.strip() or len(value) > max_len:
        raise ValueError("invalid text")
    return value

def keys(obj, required, optional=()):
    if not isinstance(obj, dict) or not set(required) <= obj.keys() or obj.keys() - set(required) - set(optional):
        raise ValueError(f"invalid fields; required={required}, optional={optional}")

def contained(root, path):
    root = Path(root).resolve()
    result = (root / path).resolve()
    if not result.is_relative_to(root):
        raise ValueError("path escapes project")
    return result

def validate(spec):
    keys(spec, ("id", "brief", "format", "budget_cents", "shots"), ("assets", "max_attempts", "world", "parent"))
    identifier(spec["id"]); string(spec["brief"])
    if "parent" in spec and identifier(spec["parent"])==spec["id"]: raise ValueError("self revision")
    integer(spec["budget_cents"], 0, 100_000_000)
    integer(spec.get("max_attempts", 2), 1, 5)
    fmt = spec["format"]
    keys(fmt, ("width", "height", "fps", "frames"))
    for k in ("width", "height"):
        integer(fmt[k], 64, 4096)
        if fmt[k] % 2: raise ValueError("dimensions must be even")
    integer(fmt["fps"], 1, 60); integer(fmt["frames"], 1, 60 * 3600)
    assets = spec.get("assets", [])
    if not isinstance(assets, list): raise ValueError("assets must be a list")
    asset_ids = set()
    for a in assets:
        keys(a, ("id", "path", "sha256", "rights", "source"))
        i = identifier(a["id"])
        if i in asset_ids: raise ValueError("duplicate asset")
        asset_ids.add(i)
        string(a["path"], 1024); string(a["source"], 1024)
        if not re.fullmatch("[0-9a-f]{64}", a["sha256"]): raise ValueError("asset hash")
        if a["rights"] not in ("owned", "licensed", "public-domain"): raise ValueError("unapproved rights")
    shots = spec["shots"]
    if not isinstance(shots, list) or not 1 <= len(shots) <= 200: raise ValueError("shot list")
    pos = 0; seen = set()
    for shot in shots:
        keys(shot, ("id", "start", "end", "prompt", "look", "camera", "provider"), ("assets", "seed", "cost_cents", "aspect", "transition", "world", "profile", "motion"))
        i = identifier(shot["id"])
        if i in seen: raise ValueError("duplicate shot")
        seen.add(i)
        integer(shot["start"], 0, fmt["frames"]-1)
        integer(shot["end"], 1, fmt["frames"])
        if shot["start"] != pos or shot["end"] <= pos: raise ValueError("noncontiguous half-open shot range")
        pos = shot["end"]
        for k in ("prompt", "look", "camera"): string(shot[k])
        if shot["provider"] not in ("animatic", "magi2", "magi2-preview", "comfy-wan", "comfy-ltx", "lightx2v-wan", "image-motion"): raise ValueError("unknown provider")
        integer(shot.get("seed", 42), 0, 2**32-1)
        integer(shot.get("cost_cents", 0), 0, 100_000_000)
        if shot["provider"] in ("magi2","magi2-preview") and shot.get("cost_cents", 0) <= 0: raise ValueError("GPU cost estimate required")
        if shot["provider"] in ("comfy-wan","comfy-ltx","lightx2v-wan"):
            from .localgen import sha
            keys(shot.get("profile"),("path","sha256"))
            string(shot["profile"]["path"],1024); sha(shot["profile"]["sha256"])
        elif "profile" in shot: raise ValueError("unexpected profile")
        refs = shot.get("assets", [])
        if not isinstance(refs, list) or any(x not in asset_ids for x in refs): raise ValueError("unknown asset")
        if shot["provider"]=="image-motion":
            if len(refs)!=1 or shot.get("motion","push-in") not in ("push-in","pull-out","pan-left","pan-right","hold"):
                raise ValueError("image-motion requires one still and valid motion preset")
        elif "motion" in shot: raise ValueError("unexpected motion preset")
        if shot.get("transition", "cut") not in ("cut", "match"): raise ValueError("unknown transition")
        if shot.get("aspect", "16:9") not in ("16:9","9:16","4:3","3:4","1:1","21:9"): raise ValueError("unsupported aspect")
    if pos != fmt["frames"]: raise ValueError("shot coverage does not equal master")
    from .world import compile_world
    compile_world(spec)
    return spec

def validate_assets(spec, root):
    for a in spec.get("assets", []):
        path = contained(root, a["path"])
        if not path.is_file() or file_hash(path) != a["sha256"]:
            raise ValueError(f"asset missing or changed: {a['id']}")

def graph(spec):
    """Each task has one owner and explicit dependencies."""
    nodes = [("plan", "architect", [], 0)]
    for s in spec["shots"]:
        i = s["id"]
        nodes.extend([(f"render:{i}", "motion", ["plan"], s.get("cost_cents", 0)),
                      (f"inspect:{i}", "continuity", [f"render:{i}"], 0)])
    checks = []
    for a,b in zip(spec["shots"],spec["shots"][1:]):
        i = f"boundary:{a['id']}:{b['id']}"
        nodes.append((i,"continuity",[f"inspect:{a['id']}",f"inspect:{b['id']}"],0))
        checks.append(i)
    nodes.extend([("edit","editor",[f"inspect:{s['id']}" for s in spec["shots"]]+checks,0),
                  ("qc","finishing",["edit"],0), ("release","producer",["qc"],0)])
    return nodes
