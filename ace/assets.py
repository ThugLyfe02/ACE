"""A rights-aware content-addressed cinematic asset bank.

Only user-provided or operator-produced materials are ingested. A record is an
operator rights assertion, not an independent legal determination. Content
deduplication never implies that two different rights records are interchangeable.
"""
from __future__ import annotations
import json
import os
import tempfile
import time
from pathlib import Path
from .contracts import canonical,digest,file_hash,identifier,string,keys,contained
from .media import run
from .critic import metrics,BYTES

SCHEMA="""
CREATE TABLE IF NOT EXISTS asset_bank(
 id TEXT PRIMARY KEY, sha256 TEXT NOT NULL, path TEXT NOT NULL,
 rights TEXT NOT NULL, source TEXT NOT NULL, media_type TEXT NOT NULL,
 metadata TEXT NOT NULL, ts REAL NOT NULL);
CREATE TABLE IF NOT EXISTS identity_versions(
 identity TEXT NOT NULL,version INTEGER NOT NULL,manifest TEXT NOT NULL,
 manifest_hash TEXT NOT NULL,ts REAL NOT NULL,PRIMARY KEY(identity,version));
"""

def install(ledger):
    ledger.db.executescript(SCHEMA)

def media_info(path):
    data=json.loads(run(["ffprobe","-v","error","-show_streams","-of","json",path]))
    streams=data.get("streams",[])
    if len(streams)!=1 or streams[0].get("codec_type")!="video": raise ValueError("silent image/video only")
    v=streams[0]; codec=v.get("codec_name")
    kind="image" if Path(path).suffix.lower() in (".png",".jpg",".jpeg",".webp") else "video"
    if kind=="image" and codec not in ("png","mjpeg","webp"): raise ValueError("unsupported image")
    if kind=="video" and Path(path).suffix.lower() not in (".mp4",".webm",".mov"): raise ValueError("unsupported video")
    run(["ffmpeg","-v","error","-xerror","-threads","1","-i",path,"-f","null","-"])
    return kind,{"width":v["width"],"height":v["height"],"codec":codec}

def ingest(ledger,root,record):
    install(ledger); keys(record,("id","path","rights","source"))
    i=identifier(record["id"]); string(record["source"],2000)
    if record["rights"] not in ("owned","licensed","public-domain"): raise ValueError("rights assertion required")
    src=contained(root,record["path"])
    if not src.is_file(): raise ValueError("source missing")
    if src.stat().st_size>1024**3: raise ValueError("asset exceeds 1 GiB ingestion bound")
    sha=file_hash(src); kind,meta=media_info(src)
    ext=src.suffix.lower(); dest=contained(root,Path("asset-bank")/sha[:2]/(sha+ext))
    dest.parent.mkdir(parents=True,exist_ok=True)
    # Copy into an exclusive temp file; atomic no-clobber publication.
    if not dest.exists():
        import shutil
        with tempfile.NamedTemporaryFile(dir=dest.parent,delete=False) as t:
            temp=Path(t.name)
            try:
                with src.open("rb") as f: shutil.copyfileobj(f,t)
                t.flush(); os.fsync(t.fileno())
                if file_hash(temp)!=sha: raise ValueError("asset changed")
                try: os.link(temp,dest)
                except FileExistsError: pass
            finally: temp.unlink(missing_ok=True)
    if file_hash(dest)!=sha: raise ValueError("asset bank corruption")
    rel=str(dest.relative_to(Path(root).resolve()))
    with ledger.tx():
        found=ledger.db.execute("SELECT * FROM asset_bank WHERE id=?",(i,)).fetchone()
        if found:
            if (found["sha256"],found["rights"],found["source"])!=(sha,record["rights"],record["source"]):
                raise ValueError("immutable asset ID")
        else:
            ledger.db.execute("INSERT INTO asset_bank VALUES(?,?,?,?,?,?,?,?)",
                (i,sha,rel,record["rights"],record["source"],kind,canonical(meta),time.time()))
    return asset(ledger,root,i)

def asset(ledger,root,i):
    install(ledger); identifier(i)
    row=ledger.db.execute("SELECT * FROM asset_bank WHERE id=?",(i,)).fetchone()
    if not row: raise ValueError("unknown asset")
    data=dict(row); data["metadata"]=json.loads(data["metadata"])
    if file_hash(contained(root,data["path"]))!=data["sha256"]: raise ValueError("asset changed")
    return data

def manifest_item(ledger,root,i):
    return {k:v for k,v in asset(ledger,root,i).items() if k in ("id","path","sha256","rights","source")}

def identity_version(ledger,root,record):
    install(ledger)
    keys(record,("id","description","references","locked_attributes"))
    i=identifier(record["id"]); string(record["description"],4000)
    refs=record["references"]
    if not isinstance(refs,list) or not 1<=len(refs)<=16 or len(set(refs))!=len(refs): raise ValueError("reference count")
    entries=[asset(ledger,root,r) for r in refs]
    if any(a["media_type"]!="image" for a in entries): raise ValueError("identity references must be images")
    locks=record["locked_attributes"]
    if not isinstance(locks,dict) or not locks or len(locks)>32: raise ValueError("lock attributes")
    for k,v in locks.items(): identifier(k); string(v,512)
    # Persist an immutable identity bible with the exact asset digests.
    body={"id":i,"description":record["description"],"references":[{k:a[k] for k in ("id","sha256")} for a in entries],"locked_attributes":locks}
    with ledger.tx():
        v=ledger.db.execute("SELECT coalesce(max(version),0)+1 FROM identity_versions WHERE identity=?",(i,)).fetchone()[0]
        ledger.db.execute("INSERT INTO identity_versions VALUES(?,?,?,?,?)",(i,v,canonical(body),digest(body),time.time()))
    return {"version":v,"manifest":body,"sha256":digest(body)}

def identity_get(ledger,root,i,version):
    install(ledger)
    r=ledger.db.execute("SELECT * FROM identity_versions WHERE identity=? AND version=?",(i,version)).fetchone()
    if not r: raise ValueError("identity version missing")
    m=json.loads(r["manifest"])
    if digest(m)!=r["manifest_hash"]: raise ValueError("identity manifest corrupted")
    for ref in m["references"]:
        if asset(ledger,root,ref["id"])["sha256"]!=ref["sha256"]: raise ValueError("identity asset changed")
    return {"version":version,"manifest":m,"sha256":r["manifest_hash"]}

def visual_signature(ledger,root,i):
    """Coarse visual signature for review, not human facial recognition."""
    a=asset(ledger,root,i)
    pixels=run(["ffmpeg","-v","error","-i",contained(root,a["path"]),"-vf","scale=32:32","-frames:v","1","-pix_fmt","rgb24","-f","rawvideo","-"])
    if len(pixels)!=BYTES: raise ValueError("invalid decoded image")
    bins=[0]*24
    for j,n in enumerate(pixels): bins[(j%3)*8+min(7,n//32)]+=1
    return {"asset":a["sha256"],"rgb_histogram":[round(x/1024,6) for x in bins],"metrics":metrics([pixels]),
            "identity_claim":"none; review only"}
