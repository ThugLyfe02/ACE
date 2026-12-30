"""Optional, pinned local CLIP embeddings; no automatic weights or remote code."""
from __future__ import annotations
import json
import math
from pathlib import Path
from .assets import asset
from .contracts import canonical,contained,digest,file_hash,identifier,integer,keys,string
from .media import run,verified
from .video_memory import sample

SCHEMA="""
CREATE TABLE IF NOT EXISTS semantic_index(
 asset TEXT NOT NULL, scope TEXT NOT NULL, model TEXT NOT NULL, source_sha TEXT NOT NULL,
 vector TEXT NOT NULL, vector_sha TEXT NOT NULL, PRIMARY KEY(asset,model,scope));
CREATE INDEX IF NOT EXISTS semantic_scope ON semantic_index(scope,model);
"""
def model_dir(root,record):
    keys(record,("path","files","runtime","device"))
    if record["device"] not in ("cpu","mps","cuda"):raise ValueError("device")
    path=contained(root,record["path"]);files=record["files"]
    if not path.is_dir() or not isinstance(files,dict) or not 1<=len(files)<=128:raise ValueError("model manifest")
    actual={}
    for f in path.rglob("*"):
        if f.is_symlink():raise ValueError("model directory symlink rejected")
        if f.is_file():actual[str(f.relative_to(path))]=f
    if set(actual)!=set(files) or not any(p.endswith(".safetensors") for p in files):raise ValueError("complete safetensors manifest required")
    for name,f in actual.items():
        if f.suffix not in (".json",".safetensors",".txt",".model",".tiktoken") or file_hash(f)!=files[name]:raise ValueError("model file rejected")
    if not isinstance(record["runtime"],dict) or set(record["runtime"])!={"torch","transformers","Pillow"}:raise ValueError("runtime pin set")
    for v in record["runtime"].values():string(v,100)
    return path

def unit(values):
    if not isinstance(values,(list,tuple)) or not 1<=len(values)<=4096:raise ValueError("embedding dimension")
    if any(type(x) not in (float,int) or not math.isfinite(x) or abs(x)>10**10 for x in values):raise ValueError("nonfinite embedding")
    n=math.sqrt(sum(x*x for x in values))
    if n<=1e-12:raise ValueError("zero embedding")
    return [round(x/n,9) for x in values]

def similarity(a,b):
    if len(a)!=len(b):raise ValueError("embedding dimension mismatch")
    return max(-1.,min(1.,sum(x*y for x,y in zip(a,b))))

class LocalClip:
    def __init__(self,root,record):
        from importlib.metadata import version
        path=model_dir(root,record)
        for k,v in record["runtime"].items():
            if version(k)!=v:raise ValueError("runtime version mismatch")
        import torch
        from transformers import CLIPModel,CLIPProcessor
        from PIL import Image
        self.torch=torch;self.Image=Image;self.device=record["device"]
        self.processor=CLIPProcessor.from_pretrained(path,local_files_only=True)
        self.model=CLIPModel.from_pretrained(path,local_files_only=True,use_safetensors=True).eval().to(self.device)
        self.identity=digest(record)
    def _features(self,method,inputs):
        with self.torch.inference_mode():
            result=method(**{k:v.to(self.device) for k,v in inputs.items()})
        # Transformers versions differ in whether the projected embedding is wrapped.
        if hasattr(result,"pooler_output"):result=result.pooler_output
        return [unit(v) for v in result.detach().cpu().float().tolist()]
    def images(self,frames,size):
        images=[self.Image.frombytes("RGB",(size,size),f) for f in frames]
        return self._features(self.model.get_image_features,self.processor(images=images,return_tensors="pt"))
    def text(self,texts):
        return self._features(self.model.get_text_features,self.processor(text=texts,padding=True,truncation=True,return_tensors="pt"))

def still(path,size=224):
    before=file_hash(path)
    raw=run(["ffmpeg","-v","error","-i",path,"-vf",f"scale={size}:{size}:force_original_aspect_ratio=decrease,pad={size}:{size}:(ow-iw)/2:(oh-ih)/2",
             "-frames:v","1","-pix_fmt","rgb24","-threads","1","-f","rawvideo","-"])
    if len(raw)!=size*size*3 or before!=file_hash(path):raise ValueError("invalid image")
    return raw

def install(ledger):ledger.db.executescript(SCHEMA)

def index(ledger,root,record,backend=None):
    install(ledger);keys(record,("asset","scope","model"))
    a=asset(ledger,root,record["asset"]);scope=identifier(record["scope"])
    path=contained(root,a["path"])
    backend=backend or LocalClip(root,record["model"]);model=digest(record["model"])
    if backend.identity!=model:raise ValueError("backend/profile mismatch")
    frames=[still(path)] if a["media_type"]=="image" else sample(path,8,224)["frames"]
    vectors=[unit(v) for v in backend.images(frames,224)]
    if len(vectors)!=len(frames) or any(len(v)!=len(vectors[0]) for v in vectors):raise ValueError("invalid feature batch")
    vec=unit([sum(v[i] for v in vectors) for i in range(len(vectors[0]))])
    if file_hash(path)!=a["sha256"]:raise ValueError("source changed")
    body={"asset":a["sha256"],"scope":scope,"model":model,"vector":vec}
    with ledger.tx():
        old=ledger.db.execute("SELECT vector_sha FROM semantic_index WHERE asset=? AND model=? AND scope=?",(a["id"],model,scope)).fetchone()
        if old and old[0]!=digest(body):raise ValueError("immutable embedding; pin a new runtime/profile")
        ledger.db.execute("INSERT OR IGNORE INTO semantic_index VALUES(?,?,?,?,?,?)",(a["id"],scope,model,a["sha256"],canonical(body),digest(body)))
    return {"asset":a["id"],"model":model,"dimension":len(vec),"samples":len(frames)}

def search(ledger,root,record,backend=None):
    install(ledger);keys(record,("scope","model","text","limit"))
    scope=identifier(record["scope"]);limit=integer(record["limit"],1,100);string(record["text"],1000)
    backend=backend or LocalClip(root,record["model"]);model=digest(record["model"])
    if backend.identity!=model:raise ValueError("backend/profile mismatch")
    query=unit(backend.text([record["text"]])[0]);out=[];skipped=0
    rows=ledger.db.execute("SELECT * FROM semantic_index WHERE scope=? AND model=? ORDER BY asset LIMIT 10001",(scope,model)).fetchall()
    for r in rows[:10000]:
        try:
            body=json.loads(r["vector"])
            if digest(body)!=r["vector_sha"] or (body["model"],body["scope"],body["asset"])!=(model,scope,r["source_sha"]):raise ValueError("index changed")
            score=similarity(query,unit(body["vector"]))
            if asset(ledger,root,r["asset"])["sha256"]!=r["source_sha"]:raise ValueError("asset changed")
            out.append({"asset":r["asset"],"sha256":r["source_sha"],"cosine":round(score,6)})
        except (ValueError,OSError,KeyError):skipped+=1
    return {"results":sorted(out,key=lambda x:(-x["cosine"],x["asset"]))[:limit],"model":model,"scope":scope,
            "truncated":len(rows)>10000,"invalid_skipped":skipped,"automatic_reuse":False}

def temporal(ledger,root,project,shot,record,backend=None):
    keys(record,("model","concepts","samples"))
    concepts=record["concepts"];n=integer(record["samples"],2,16)
    if not isinstance(concepts,list) or not 1<=len(concepts)<=16:raise ValueError("concept count")
    for c in concepts:string(c,300)
    if len(set(concepts))!=len(concepts):raise ValueError("duplicate concepts")
    ev=ledger.evidence(project,"inspect:"+shot);path=verified(ev,root)
    backend=backend or LocalClip(root,record["model"]);model=digest(record["model"])
    if backend.identity!=model:raise ValueError("backend/profile mismatch")
    data=sample(path,n,224)
    if data["sha"]!=ev["sha256"]:raise ValueError("artifact changed")
    frames=data["frames"];vectors=[unit(v) for v in backend.images(frames,224)]
    texts=[unit(v) for v in backend.text(concepts)]
    if len(vectors)!=len(frames) or len(texts)!=len(concepts):raise ValueError("invalid batch")
    verified(ev,root)
    return {"artifact":ev["sha256"],"model":model,"sample_count":len(frames),
            "adjacent_similarity":[round(similarity(a,b),6) for a,b in zip(vectors,vectors[1:])],
            "concept_similarity":[{"concept":c,"scores":[round(similarity(v,t),6) for v in vectors]} for c,t in zip(concepts,texts)],
            "limitation":"learned semantic similarity, not object tracking, probabilities or identity proof","automatic_rejection":False}
