import copy
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from test_engine import spec
from test_localgen import profile,MockWorker
from ace import benchmark,embedding,vision,video_memory,residency,optimization,learning,perceptual
from ace.assets import ingest
from ace.contracts import canonical,digest,file_hash
from ace.engine import work
from ace.feedback import record
from ace.intelligence import record_audience
from ace.media import run,render_animatic
from ace.production import accept,record_cost
from ace.store import Ledger

class Worker:
    def __init__(self):self.busy=False;self.calls=[]
    def json(self,path):
        if path=="/queue":return {"queue_running":[1] if self.busy else [],"queue_pending":[]}
        return {"devices":[]}
    def request(self,path,body):self.calls.append((path,body));return b""

class FakeEmbedding:
    def __init__(self,record):self.identity=digest(record)
    def images(self,frames,size):return [[1,0,0] if f[0]>f[2] else [0,1,0] for f in frames]
    def text(self,texts):return [[1,0,0] if "red" in t else [0,1,0] for t in texts]

class FakeDetector:
    def __init__(self,record):self.identity=digest(record)
    def detect(self,frames,size,threshold):
        return [[{"label":"object","score":.9,"box":[.1,.1,.4,.4]}] for _ in frames]

class FakeFlow:
    def __init__(self,record):self.identity=digest(record)
    def motion(self,frames,size):
        return [{"median_dx":1.,"median_dy":0.,"mean_magnitude":1.,"mean_residual":0.} for _ in frames[1:]]

@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"ffmpeg required")
class Platform(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.l=Ledger(self.root/"db")
    def tearDown(self):self.l.db.close();self.tmp.cleanup()
    def bank(self,i,path):
        return ingest(self.l,self.root,{"id":i,"path":path.name,"rights":"owned","source":"original fixture"})
    def image(self,i,color):
        p=self.root/(i+".png");run(["ffmpeg","-v","error","-f","lavfi","-i","color=c="+color+":s=64x64","-frames:v","1","-threads","1",p])
        return self.bank(i,p)
    def video(self,i,color):
        p=self.root/(i+".mp4")
        run(["ffmpeg","-v","error","-f","lavfi","-i","color=c="+color+":s=64x64:r=12","-frames:v","12","-c:v","libx264","-threads","1",p])
        return self.bank(i,p)
    def create(self,p):
        self.l.approve(p["id"],self.l.create(p))
    def execute(self,p):
        self.create(p);self.assertTrue(all(t["status"]=="done" for t in work(self.l,p["id"],self.root)))
    def test_video_memory_and_scope(self):
        for i,c,scope in (("a","red","studio"),("b","red","studio"),("c","blue","studio"),("d","red","private")):
            self.video(i,c);video_memory.index(self.l,self.root,{"asset":i,"scope":scope})
        req={"asset":"a","scope":"studio","max_distance_bp":100,"max_duration_delta_bp":100,"limit":5}
        r=video_memory.search(self.l,self.root,req)
        self.assertEqual([x["asset"] for x in r["matches"]],["b"])
        self.assertFalse(r["automatic_reuse"])
        b=self.l.db.execute("SELECT path FROM asset_bank WHERE id='b'").fetchone()[0]
        (self.root/b).write_bytes(b"tampered")
        with self.assertRaises(ValueError):video_memory.search(self.l,self.root,req) # identical bank bytes also corrupt query
    def test_embedding_contract_and_scope(self):
        model={"fake":"contract only"};backend=FakeEmbedding(model)
        for i,c,scope in (("a","red","studio"),("b","blue","studio"),("c","red","private")):
            self.image(i,c);embedding.index(self.l,self.root,{"asset":i,"scope":scope,"model":model},backend)
        r=embedding.search(self.l,self.root,{"scope":"studio","model":model,"text":"red","limit":3},backend)
        self.assertEqual([x["asset"] for x in r["results"]],["a","b"])
        self.assertGreater(r["results"][0]["cosine"],r["results"][1]["cosine"])
        with self.assertRaises(ValueError):embedding.unit([float("nan")])
        with self.assertRaises(ValueError):embedding.model_dir(self.root,{"path":"missing","files":{},"runtime":{},"device":"cpu"})
    def test_learned_vision_contract(self):
        p=spec();self.execute(p);m={"fake":"fixture"}
        r=vision.report(self.l,self.root,p["id"],"s01",{"samples":4,"threshold_bp":5000,"detector":m,"flow":m},FakeDetector(m),FakeFlow(m))
        self.assertEqual(len(r["motion"]),3);self.assertEqual(r["associations"][0]["links"][0]["iou"],1)
        out=embedding.temporal(self.l,self.root,p["id"],"s01",{"model":m,"concepts":["red","blue"],"samples":4},FakeEmbedding(m))
        self.assertEqual(len(out["adjacent_similarity"]),3)
        self.assertFalse(out["automatic_rejection"])
    def test_residency_lock_and_busy(self):
        w=Worker();origin="http://127.0.0.1:8188"
        p=residency.release_plan(w,origin)
        with patch.dict(os.environ,{"ACE_DEDICATED_COMFY":"1"}):
            with residency.worker_slot(self.root):
                with self.assertRaises(RuntimeError):residency.release(self.root,w,origin,p["sha256"])
            w.busy=True
            with self.assertRaises(ValueError):residency.release(self.root,w,origin,p["sha256"])
            w.busy=False
            self.assertTrue(residency.release(self.root,w,origin,p["sha256"])["requested"])
        self.assertEqual(w.calls,[("/free",{"unload_models":True,"free_memory":True})])
        f=self.root/"p.json";f.write_text(canonical(profile()))
        s=spec();s["shots"][0].update(provider="comfy-wan",profile={"path":f.name,"sha256":file_hash(f)})
        self.create(s)
        self.assertEqual(residency.schedule(self.l,self.root,{"projects":[s["id"]],"limit":5})["ready_order"],[])
        task=self.l.claim(s["id"]);self.l.finish(s["id"],task["id"],task["token"],result={})
        self.assertEqual(residency.schedule(self.l,self.root,{"projects":[s["id"]],"limit":5})["ready_order"][0]["task"],"render:s01")
    def test_image_benchmark_mock_worker(self):
        p=self.root/"raw.png";run(["ffmpeg","-v","error","-f","lavfi","-i","color=c=red:s=128x224","-frames:v","1","-threads","1",p])
        f=self.root/"profile.json";f.write_text(canonical(profile("comfy-zimage")))
        plan={"id":"test-image","provider":"comfy-zimage","prompt":"original shape","seed":4,"profile":{"path":f.name,"sha256":file_hash(f)},"width":128,"height":224}
        r=benchmark.image_benchmark(self.root,plan,digest(plan),MockWorker(p.read_bytes(),"images","png"))
        self.assertEqual(r["creative_review"],"pending");self.assertTrue((self.root/"images/test-image/benchmark.json").exists())
        with self.assertRaises(FileExistsError):benchmark.image_benchmark(self.root,plan,digest(plan),MockWorker(p.read_bytes(),"images","png"))
    def test_real_cpu_benchmark(self):
        p=spec();self.create(p)
        r=benchmark.register(self.l,self.root,{"id":"cpu","projects":[p["id"]]})
        with self.assertRaises(ValueError):benchmark.execute(self.l,self.root,"cpu","wrong")
        out=benchmark.execute(self.l,self.root,"cpu",r["sha256"])
        self.assertTrue(out["runs"][0]["success"]);self.assertGreater(out["cohorts"][0]["median_ms"],0)
        self.assertEqual(benchmark.execute(self.l,self.root,"cpu",r["sha256"]),out)
        with self.assertRaises(ValueError):benchmark.register(self.l,self.root,{"id":"duplicate","projects":[p["id"]]})
    def test_active_training_and_review_queue(self):
        for i,color in (("a","red"),("b","blue"),("c","red")):
            self.image(i,color);perceptual.index(self.l,self.root,{"asset":i,"scope":"studio","tags":["product"]})
            learning.consent(self.l,self.root,{"asset":i,"group":i,"label":"product","authorization":"fixture","allow":True})
        c=learning.corpus(self.l,self.root);train={x["id"] for x in c["records"] if x["split"]=="train"}
        q=optimization.priority(self.l,self.root,{"scope":"studio","limit":10})
        self.assertTrue({x["asset"] for x in q["queue"]}<=train)
        p=spec();self.execute(p)
        q=optimization.review_queue(self.l,self.root,{"projects":[p["id"]],"limit":10})
        self.assertEqual(len(q["queue"]),2)
    def test_multiobjective_real_evidence(self):
        p=spec();self.execute(p)
        n=copy.deepcopy(p);n.update(id="variant",parent=p["id"]);n["shots"][0]["seed"]=889;self.execute(n)
        for s,rate,cost,comp in ((p,3,50,20),(n,5,10,60)):
            pid=s["id"]
            for sh in s["shots"]:
                i=sh["id"]
                for reviewer in ("a","b"):record(self.l,self.root,pid,i,reviewer,rate,"fixture")
                accept(self.l,self.root,pid,"inspect:"+i,"a","accept","fixture")
            accept(self.l,self.root,pid,"qc","a","accept","fixture")
            for e in self.l.db.execute("SELECT * FROM executions WHERE project=?",(pid,)).fetchall():
                record_cost(self.l,pid,e["task"],e["attempt"],{"electricity_millicents":cost,"hardware_millicents":0,"provider_millicents":0,"basis":"metered"})
            ev=self.l.evidence(pid,"qc")
            record_audience(self.l,self.root,pid,{"artifact":ev["sha256"],"cohort":"group","window":"w","impressions":200,"starts":100,"completions":comp,"watch_ms":100000})
        out=optimization.optimize(self.l,self.root,{"projects":[p["id"],n["id"]],"cohort":"group","window":"w","min_impressions":100,"max_cost_millicents":1000,"min_rating_bp":5000})
        self.assertEqual(len(out["eligible"]),2);self.assertIn("variant",[x["project"] for x in out["frontier"]]);self.assertFalse(out["automatic_promotion"])
