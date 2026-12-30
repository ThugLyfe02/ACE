"""Local-only ComfyUI API integration with approved, content-addressed workflows.

An operator must provision a dedicated worker in offline mode. ACE never sends
API keys, installs nodes, downloads models, or retries ambiguous submissions.
The worker and installed nodes remain part of the trusted computing base.
"""
from __future__ import annotations
import copy
import json
import os
import time
import uuid
from pathlib import Path, PurePosixPath
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler
from .contracts import canonical,digest,file_hash,identifier,integer,keys,string,contained
from .media import run

LOCAL_VIDEO={"comfy-wan","comfy-ltx","lightx2v-wan"}
LOCAL_IMAGE={"comfy-zimage"}
MODELS={
 "comfy-wan":("video","Wan2.2"),
 "comfy-ltx":("video","LTX-2"),
 "comfy-zimage":("image","Z-Image-Turbo"),
 "lightx2v-wan":("video","Wan/LightX2V"),
}

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): raise RuntimeError("redirect blocked")

class Loopback:
    def __init__(self,base):
        parts=urlsplit(base)
        if parts.scheme!="http" or parts.hostname not in ("127.0.0.1","::1") or parts.username or parts.password or parts.path not in ("","/") or parts.query or parts.fragment or not parts.port:
            raise ValueError("explicit HTTP loopback origin required")
        self.base=base.rstrip("/")
        self.opener=build_opener(ProxyHandler({}),NoRedirect())
    def request(self,path,body=None,limit=4*1024*1024,timeout=30,content_type="application/json"):
        if not path.startswith("/") or path.startswith("//"): raise ValueError("invalid API path")
        data=canonical(body).encode() if isinstance(body,dict) else body
        req=Request(self.base+path,data=data,headers={"Content-Type":content_type} if data is not None else {})
        with self.opener.open(req,timeout=timeout) as resp:
            data=resp.read(limit+1)
        if len(data)>limit: raise RuntimeError("worker response exceeds bound")
        return data
    def json(self,path,body=None,timeout=30):
        value=json.loads(self.request(path,body,timeout=timeout))
        if not isinstance(value,dict): raise ValueError("worker JSON must be object")
        return value

def sha(value):
    if not isinstance(value,str) or len(value)!=64 or any(c not in "0123456789abcdef" for c in value):
        raise ValueError("SHA-256 required")
    return value

def validate_profile(p):
    keys(p,("provider","runtime_revision","weights","workflow","bindings","output","native","license_review","offline_attested"))
    if p["provider"] not in LOCAL_VIDEO|LOCAL_IMAGE or p["provider"]=="lightx2v-wan": raise ValueError("Comfy profile provider")
    string(p["runtime_revision"],200); string(p["license_review"],1000)
    if p["offline_attested"] is not True: raise ValueError("offline worker attestation required")
    if not isinstance(p["weights"],dict) or not p["weights"]: raise ValueError("weight manifest required")
    for k,v in p["weights"].items(): string(k,512); sha(v)
    graph=p["workflow"]
    if not isinstance(graph,dict) or not 1<=len(graph)<=250: raise ValueError("API graph size")
    for node_id,node in graph.items():
        if not isinstance(node_id,str) or not node_id.isdecimal(): raise ValueError("numeric node ID expected")
        keys(node,("class_type","inputs"),("_meta",))
        string(node["class_type"],128)
        if not isinstance(node["inputs"],dict): raise ValueError("node input map")
    bindings=p["bindings"]
    keys(bindings,("prompt","seed"),("reference",))
    for name,pair in bindings.items():
        if not isinstance(pair,list) or len(pair)!=2 or not all(isinstance(x,str) for x in pair):
            raise ValueError("binding must be [node,input]")
        node,field=pair
        if node not in graph or field not in graph[node]["inputs"] or isinstance(graph[node]["inputs"][field],(list,dict)):
            raise ValueError("binding must target existing scalar")
    if len({tuple(v) for v in bindings.values()})!=len(bindings): raise ValueError("duplicate binding")
    output=p["output"]; keys(output,("node","field"))
    if output["node"] not in graph or output["field"] not in ("images","gifs","videos"): raise ValueError("invalid output")
    if p["provider"] in LOCAL_IMAGE and output["field"]!="images": raise ValueError("image output required")
    native=p["native"]; keys(native,("width","height"),("fps","frames"))
    for k in ("width","height"): integer(native[k],64,4096)
    if p["provider"] in LOCAL_VIDEO:
        integer(native.get("fps"),1,60); integer(native.get("frames"),1,21600)
    return p

def load_profile(root,reference,provider):
    keys(reference,("path","sha256"))
    path=contained(root,reference["path"])
    if file_hash(path)!=sha(reference["sha256"]): raise ValueError("profile digest mismatch")
    profile=validate_profile(json.loads(path.read_text()))
    if profile["provider"]!=provider: raise ValueError("profile/provider mismatch")
    return profile

def bind(profile,prompt,seed,reference=None):
    validate_profile(profile); string(prompt,60000); integer(seed,0,2**32-1)
    graph=copy.deepcopy(profile["workflow"])
    values={"prompt":prompt,"seed":seed}
    if "reference" in profile["bindings"]:
        if reference is None: raise ValueError("reference required by profile")
        values["reference"]=reference
    elif reference is not None: raise ValueError("profile lacks reference binding")
    for k,v in values.items():
        node,field=profile["bindings"][k]; graph[node]["inputs"][field]=v
    return graph

def _filename(value,allow_empty=False):
    if not isinstance(value,str) or len(value)>256: raise ValueError("invalid worker path")
    if not value and allow_empty: return value
    p=PurePosixPath(value)
    if p.is_absolute() or ".." in p.parts or "\\" in value or not p.parts: raise ValueError("unsafe worker path")
    return value

def upload(client,path):
    path=Path(path)
    if path.suffix.lower() not in (".png",".jpg",".jpeg",".webp") or path.stat().st_size>20*1024*1024:
        raise ValueError("unsupported reference")
    boundary="ACE"+uuid.uuid4().hex
    name=uuid.uuid4().hex+path.suffix.lower()
    body=(f"--{boundary}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{name}\"\r\nContent-Type: application/octet-stream\r\n\r\n".encode()
          +path.read_bytes()+f"\r\n--{boundary}--\r\n".encode())
    r=json.loads(client.request("/upload/image",body,content_type="multipart/form-data; boundary="+boundary))
    if r.get("type")!="input": raise ValueError("unexpected upload type")
    n=_filename(r["name"]); folder=_filename(r.get("subfolder",""),True)
    return (folder+"/" if folder else "")+n

def execute_comfy(profile,prompt,seed,out,reference=None,*,client=None,timeout=1800,poll=1):
    validate_profile(profile)
    if client is None:
        if os.getenv("ACE_OFFLINE_WORKER")!="1": raise RuntimeError("offline worker opt-in missing")
        client=Loopback(os.environ.get("ACE_COMFY_URL","http://127.0.0.1:8188"))
    graph=bind(profile,prompt,seed,upload(client,reference) if reference else None)
    submitted=client.json("/prompt",{"prompt":graph,"client_id":uuid.uuid4().hex})
    prompt_id=string(submitted.get("prompt_id"),128)
    if not all(c.isalnum() or c in "-_" for c in prompt_id): raise ValueError("invalid receipt")
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        history=client.json("/history/"+prompt_id)
        rec=history.get(prompt_id)
        if rec:
            status=rec.get("status",{})
            if status.get("status_str")=="error": raise RuntimeError("worker reported failure")
            if status.get("completed") is True:
                node=profile["output"]
                files=rec.get("outputs",{}).get(node["node"],{}).get(node["field"],[])
                if len(files)!=1: raise ValueError("expected exactly one selected output")
                f=files[0]
                if f.get("type")!="output": raise ValueError("worker output type rejected")
                name=_filename(f["filename"]); folder=_filename(f.get("subfolder",""),True)
                ext=PurePosixPath(name).suffix.lower()
                allowed=(".png",".jpg",".jpeg",".webp") if profile["provider"] in LOCAL_IMAGE else (".mp4",".webm",".mov")
                if ext not in allowed: raise ValueError("unexpected output format")
                raw=client.request("/view?"+urlencode({"filename":name,"subfolder":folder,"type":"output"}),limit=256*1024*1024,timeout=120)
                if not raw: raise ValueError("empty output")
                out.write_bytes(raw)
                return {"receipt":prompt_id,"workflow_sha256":digest(graph),"profile_sha256":digest(profile),"raw_sha256":file_hash(out)}
        time.sleep(poll)
    raise RuntimeError("worker timeout; submission may still be running; reconcile before retry")

def normalize_video(raw,out,fmt,frames):
    w,h,fps=fmt["width"],fmt["height"],fmt["fps"]
    filters=f"fps={fps},scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1"
    run(["ffmpeg","-y","-v","error","-i",raw,"-vf",filters,"-frames:v",frames,"-an","-c:v","libx264","-threads","1","-pix_fmt","yuv420p",out])

def _reference(shot,spec,root):
    refs=shot.get("assets",[])
    if len(refs)>1: raise ValueError("one reference supported")
    if not refs:return None
    asset=next(a for a in spec["assets"] if a["id"]==refs[0])
    path=contained(root,asset["path"])
    if file_hash(path)!=asset["sha256"]: raise ValueError("reference changed")
    return path

def render_local(shot,spec,root,out):
    profile=load_profile(root,shot["profile"],shot["provider"])
    native=profile["native"]; fmt=spec["format"]; frames=shot["end"]-shot["start"]
    if native["frames"]*fmt["fps"]<frames*native["fps"]: raise ValueError("native workflow too short")
    raw=out.parent/"worker-output"
    from .residency import worker_slot
    with worker_slot(root):
        receipt=execute_comfy(profile,shot["prompt"]+"\nLook: "+shot["look"]+"\nCamera: "+shot["camera"],shot.get("seed",42),raw,_reference(shot,spec,root))
    normalize_video(raw,out,fmt,frames)
    return receipt
