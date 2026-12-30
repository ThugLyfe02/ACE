"""Optional learned DETR observations and RAFT motion, with local pinned weights."""
from __future__ import annotations
import math
import statistics
from .contracts import contained,digest,file_hash,integer,keys,string
from .embedding import model_dir
from .media import verified
from .video_memory import sample

class LocalDetector:
    def __init__(self,root,record):
        from importlib.metadata import version
        path=model_dir(root,record)
        for k,v in record["runtime"].items():
            if version(k)!=v:raise ValueError("runtime version mismatch")
        import torch
        from PIL import Image
        from transformers import DetrImageProcessor,DetrForObjectDetection
        self.torch=torch;self.Image=Image;self.device=record["device"];self.identity=digest(record)
        self.processor=DetrImageProcessor.from_pretrained(path,local_files_only=True)
        self.model=DetrForObjectDetection.from_pretrained(path,local_files_only=True,use_safetensors=True).eval().to(self.device)
    def detect(self,frames,size,threshold):
        results=[]
        for frame in frames:
            image=self.Image.frombytes("RGB",(size,size),frame)
            inputs=self.processor(images=image,return_tensors="pt")
            with self.torch.inference_mode():
                output=self.model(**{k:v.to(self.device) for k,v in inputs.items()})
            obs=self.processor.post_process_object_detection(output,threshold=threshold,
                       target_sizes=self.torch.tensor([[size,size]],device=self.device))[0]
            items=[]
            for score,label,box in zip(obs["scores"].tolist(),obs["labels"].tolist(),obs["boxes"].tolist()):
                items.append({"label":str(self.model.config.id2label.get(label,label)),
                              "score":score,"box":[max(0,min(1,x/size)) for x in box]})
            results.append(items[:100])
        return results

class LocalFlow:
    def __init__(self,root,record):
        from importlib.metadata import version
        keys(record,("path","sha256","torch","torchvision","device"))
        if record["device"] not in ("cpu","mps","cuda"):raise ValueError("device")
        p=contained(root,record["path"])
        if file_hash(p)!=record["sha256"]:raise ValueError("flow weights changed")
        for k in ("torch","torchvision"):
            if version(k)!=record[k]:raise ValueError("runtime mismatch")
        import torch
        from torchvision.models.optical_flow import raft_small
        self.torch=torch;self.device=record["device"];self.identity=digest(record)
        self.model=raft_small(weights=None,progress=False)
        self.model.load_state_dict(torch.load(p,map_location="cpu",weights_only=True),strict=True)
        self.model.eval().to(self.device)
    def motion(self,frames,size):
        t=self.torch
        def tensor(raw):
            return t.frombuffer(bytearray(raw),dtype=t.uint8).reshape(size,size,3).permute(2,0,1).unsqueeze(0).to(self.device,dtype=t.float32)/127.5-1
        result=[]
        for a,b in zip(frames,frames[1:]):
            with t.inference_mode():
                flow=self.model(tensor(a),tensor(b))[-1][0].detach().cpu()
            x,y=flow[0],flow[1]
            mx,my=float(x.median()),float(y.median())
            magnitude=t.sqrt(x*x+y*y);residual=t.sqrt((x-mx)**2+(y-my)**2)
            result.append({"median_dx":mx,"median_dy":my,"mean_magnitude":float(magnitude.mean()),"mean_residual":float(residual.mean())})
        return result

def iou(a,b):
    left=max(a[0],b[0]);top=max(a[1],b[1]);right=min(a[2],b[2]);bottom=min(a[3],b[3])
    intersection=max(0,right-left)*max(0,bottom-top)
    union=(a[2]-a[0])*(a[3]-a[1])+(b[2]-b[0])*(b[3]-b[1])-intersection
    return intersection/union if union>0 else 0

def validate_detections(batch,n,threshold):
    if not isinstance(batch,list) or len(batch)!=n:raise ValueError("detector batch")
    out=[]
    for items in batch:
        if not isinstance(items,list) or len(items)>100:raise ValueError("detector count")
        clean=[]
        for d in items:
            keys(d,("label","score","box"));string(d["label"],120)
            b=d["box"];s=d["score"]
            if not isinstance(b,list) or len(b)!=4 or any(type(x) not in (float,int) or not math.isfinite(x) or not 0<=x<=1 for x in b):raise ValueError("box")
            if type(s) not in (float,int) or not math.isfinite(s) or not threshold<=s<=1:raise ValueError("score")
            if b[0]>=b[2] or b[1]>=b[3]:continue
            clean.append(d)
        out.append(clean)
    return out

def association(a,b,minimum=.15):
    """Greedy class+IoU links, not persistent person identity."""
    candidates=[(iou(x["box"],y["box"]),i,j) for i,x in enumerate(a) for j,y in enumerate(b) if x["label"]==y["label"]]
    used_a=set();used_b=set();links=[]
    for v,i,j in sorted(candidates,key=lambda k:(-k[0],k[1],k[2])):
        if v<minimum or i in used_a or j in used_b:continue
        used_a.add(i);used_b.add(j);links.append({"from":i,"to":j,"iou":round(v,6)})
    return {"links":links,"unmatched_before":len(a)-len(used_a),"unmatched_after":len(b)-len(used_b)}

def report(ledger,root,project,shot,record,detector=None,flow=None):
    keys(record,("samples","threshold_bp"),("detector","flow"))
    count=integer(record["samples"],2,8);threshold=integer(record["threshold_bp"],1,10000)/10000
    if not ("detector" in record or "flow" in record):raise ValueError("one model required")
    ev=ledger.evidence(project,"inspect:"+shot);path=verified(ev,root)
    data=sample(path,count,128)
    if data["sha"]!=ev["sha256"]:raise ValueError("artifact changed")
    frames=data["frames"]
    result={"artifact":ev["sha256"],"sample_count":len(frames),"automatic_rejection":False}
    if "detector" in record:
        detector=detector or LocalDetector(root,record["detector"])
        if detector.identity!=digest(record["detector"]):raise ValueError("model mismatch")
        batch=validate_detections(detector.detect(frames,128,threshold),len(frames),threshold)
        result.update(detector=detector.identity,observations=batch,associations=[association(a,b) for a,b in zip(batch,batch[1:])])
    if "flow" in record:
        flow=flow or LocalFlow(root,record["flow"])
        if flow.identity!=digest(record["flow"]):raise ValueError("model mismatch")
        m=flow.motion(frames,128)
        if len(m)!=len(frames)-1:raise ValueError("flow sample count")
        for r in m:
            keys(r,("median_dx","median_dy","mean_magnitude","mean_residual"))
            if any(type(v) not in (float,int) or not math.isfinite(v) or abs(v)>10**5 for v in r.values()) or min(r["mean_magnitude"],r["mean_residual"])<0:raise ValueError("invalid flow")
        result.update(flow=flow.identity,motion=m)
    verified(ev,root)
    return dict(result,sha256=digest(result),limitations="sampled square-resized frames; class/IoU links and optical flow are estimates, not identity or physics guarantees")
