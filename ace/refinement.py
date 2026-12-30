"""Explicitly approved region refinement: crop, optionally generate patch externally,
then composite losslessly. No claim of in-process latent-tensor access.
"""
from __future__ import annotations
import json
from pathlib import Path
from .assets import asset
from .contracts import canonical,contained,digest,file_hash,identifier,integer,keys
from .media import run

def plan(ledger,root,record):
    keys(record,("id","asset","x","y","width","height","feather"))
    identifier(record["id"]);a=asset(ledger,root,record["asset"])
    if a["media_type"]!="image":raise ValueError("image refinement only")
    w,h=a["metadata"]["width"],a["metadata"]["height"]
    if w*h>4096*4096:raise ValueError("image too large")
    for k,hi in (("x",w-1),("y",h-1)):integer(record[k],0,hi)
    for k,hi in (("width",w),("height",h)):integer(record[k],1,hi)
    if record["x"]+record["width"]>w or record["y"]+record["height"]>h:raise ValueError("region outside image")
    integer(record["feather"],0,min(record["width"],record["height"])//2)
    body={"record":record,"source_sha":a["sha256"],"source_width":w,"source_height":h}
    return dict(body,sha256=digest(body))

def raw_rgb(path,w,h):
    buf=run(["ffmpeg","-v","error","-threads","1","-i",path,"-frames:v","1","-pix_fmt","rgb24","-threads","1","-f","rawvideo","-"])
    if len(buf)!=w*h*3:raise ValueError("unexpected image size")
    return buf

def png(buf,w,h,path):
    # PPM input avoids expanding a shell argument; temporary file kept in job root.
    ppm=path.with_suffix(".ppm")
    try:
        with ppm.open("xb") as out:out.write(f"P6\n{w} {h}\n255\n".encode()+buf)
        run(["ffmpeg","-v","error","-threads","1","-i",ppm,"-frames:v","1","-threads","1",path])
    finally:ppm.unlink(missing_ok=True)

def crop(ledger,root,registration,approval):
    p=plan(ledger,root,registration["record"])
    if p!=registration or p["sha256"]!=approval:raise ValueError("refinement approval mismatch")
    r=p["record"]; a=asset(ledger,root,r["asset"]);src=contained(root,a["path"])
    raw=raw_rgb(src,p["source_width"],p["source_height"])
    if file_hash(src)!=p["source_sha"]:raise ValueError("source changed")
    dest=contained(root,Path("refinements")/r["id"]);dest.mkdir(parents=True,exist_ok=False)
    sw=p["source_width"];x,y,w,h=(r[k] for k in ("x","y","width","height"))
    region=b"".join(raw[(j*sw+x)*3:(j*sw+x+w)*3] for j in range(y,y+h))
    path=dest/"crop.png";png(region,w,h,path)
    report={"plan":p,"crop_sha":file_hash(path),"path":str(path.relative_to(Path(root).resolve()))}
    (dest/"crop.json").write_text(canonical(report))
    return report

def composite_plan(ledger,root,registration,patch):
    p=plan(ledger,root,registration["record"])
    if p!=registration:raise ValueError("registration changed")
    a=asset(ledger,root,patch);r=p["record"]
    if a["media_type"]!="image" or (a["metadata"]["width"],a["metadata"]["height"])!=(r["width"],r["height"]):raise ValueError("patch dimensions")
    body={"refinement":p,"patch":patch,"patch_sha":a["sha256"]}
    return dict(body,sha256=digest(body))

def composite(ledger,root,registration,approval):
    p=composite_plan(ledger,root,registration["refinement"],registration["patch"])
    if p!=registration or p["sha256"]!=approval:raise ValueError("composite approval mismatch")
    rr=p["refinement"];r=rr["record"];a=asset(ledger,root,r["asset"]);b=asset(ledger,root,p["patch"])
    sw,sh=rr["source_width"],rr["source_height"]
    x,y,w,h=(r[k] for k in ("x","y","width","height"))
    source=contained(root,a["path"]);patch=contained(root,b["path"])
    original=raw_rgb(source,sw,sh);out=bytearray(original);patch_bytes=raw_rgb(patch,w,h)
    if file_hash(source)!=rr["source_sha"] or file_hash(patch)!=p["patch_sha"]:raise ValueError("input changed")
    f=r["feather"]
    for j in range(h):
        for i in range(w):
            weight=min(f,i,j,w-1-i,h-1-j) if f else 1;denom=f or 1
            target=((y+j)*sw+x+i)*3;pos=(j*w+i)*3
            for c in range(3):out[target+c]=(original[target+c]*(denom-weight)+patch_bytes[pos+c]*weight)//denom
    folder=contained(root,Path("refinements")/r["id"]/p["sha256"]);folder.mkdir(parents=True,exist_ok=False)
    dest=folder/"composite.png";png(out,sw,sh,dest)
    if raw_rgb(dest,sw,sh)!=out:raise ValueError("lossless composite failed")
    result={"approval":approval,"sha256":file_hash(dest),"path":str(dest.relative_to(Path(root).resolve())),
            "unchanged_outside_region":True,"review":"pending","rights":"source and patch declarations retained; review derivative rights before reuse"}
    (folder/"result.json").write_text(canonical(result));return result

def patch_job(ledger,root,registration,record):
    """Create an ordinary approved local image job using the validated crop.
    A pinned operator workflow may implement latent/inpaint processing internally.
    """
    from .images import validate_image
    from .localgen import load_profile
    keys(record,("id","prompt","seed","profile"))
    p=plan(ledger,root,registration["record"])
    if p!=registration:raise ValueError("registration changed")
    r=p["record"];folder=contained(root,Path("refinements")/r["id"])
    report=json.loads((folder/"crop.json").read_text())
    path=contained(root,report["path"])
    if report["plan"]!=p or path!=folder/"crop.png" or file_hash(path)!=report["crop_sha"]:raise ValueError("crop evidence changed")
    a=asset(ledger,root,r["asset"])
    job={"id":record["id"],"provider":"comfy-zimage","prompt":record["prompt"],"seed":record["seed"],
         "profile":record["profile"],"width":r["width"],"height":r["height"],
         "reference":{"path":report["path"],"sha256":report["crop_sha"],"rights":a["rights"]}}
    validate_image(job)
    profile=load_profile(root,record["profile"],"comfy-zimage")
    if "reference" not in profile["bindings"] or (profile["native"]["width"],profile["native"]["height"])!=(job["width"],job["height"]):
        raise ValueError("reference-conditioned patch profile required")
    return {"job":job,"approval":digest(job),"automatic_submission":False}
