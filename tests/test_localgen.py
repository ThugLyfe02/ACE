import json
import tempfile
import unittest
import shutil
from pathlib import Path
from unittest.mock import patch
from test_engine import spec
from ace.contracts import canonical,digest,file_hash,validate
from ace.localgen import Loopback,bind,execute_comfy,validate_profile,load_profile
from ace.images import image_job
from ace.semantic import scores
from ace.campaign import director,campaign,cost_estimate
from ace.store import Ledger
from ace.media import run
from ace.engine import work

def profile(provider="comfy-wan"):
    return {"provider":provider,"runtime_revision":"test-pinned","weights":{"checkpoint":"a"*64},
        "workflow":{"1":{"class_type":"Text","inputs":{"text":"old"}},"2":{"class_type":"Sampler","inputs":{"seed":0}},
                    "3":{"class_type":"Save","inputs":{}}},
        "bindings":{"prompt":["1","text"],"seed":["2","seed"]},"output":{"node":"3","field":"images" if provider=="comfy-zimage" else "videos"},
        "native":{"width":128,"height":224,"fps":12,"frames":12},"license_review":"operator reviewed","offline_attested":True}

class MockWorker:
    def __init__(self,raw,field="videos",ext="mp4"):
        self.raw=raw;self.field=field;self.ext=ext;self.calls=[]
    def json(self,path,body=None,timeout=30):
        self.calls.append(path)
        if path=="/prompt":
            self.graph=body["prompt"]
            return {"prompt_id":"test-id"}
        return {"test-id":{"status":{"completed":True,"status_str":"success"},
                      "outputs":{"3":{self.field:[{"filename":"test."+self.ext,"subfolder":"","type":"output"}]}}}}
    def request(self,path,body=None,**kw):
        self.calls.append(path);return self.raw

class Contracts(unittest.TestCase):
    def test_loopback_only(self):
        for address in ("https://127.0.0.1:8188","http://localhost:8188","http://192.168.0.1:8188","http://127.0.0.1:8188/x","http://127.0.0.1:8188@evil.org"):
            with self.assertRaises(ValueError): Loopback(address)
        Loopback("http://127.0.0.1:8188")
    def test_bind_immutable(self):
        p=profile(); result=bind(p,"new",42)
        self.assertEqual(result["1"]["inputs"]["text"],"new")
        self.assertEqual(p["workflow"]["1"]["inputs"]["text"],"old")
    def test_profile_attestation(self):
        p=profile();p["offline_attested"]=False
        with self.assertRaises(ValueError): validate_profile(p)
    def test_profile_digest(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t); p=root/"p.json";p.write_text(canonical(profile()))
            with self.assertRaises(ValueError):load_profile(root,{"path":"p.json","sha256":"a"*64},"comfy-wan")
    def test_single_submission(self):
        with tempfile.TemporaryDirectory() as t:
            client=MockWorker(b"data"); out=Path(t)/"out"
            receipt=execute_comfy(profile(),"new",12,out,client=client,poll=0)
            self.assertEqual(receipt["receipt"],"test-id")
            self.assertEqual(client.calls.count("/prompt"),1)
    def test_unsafe_output(self):
        class Evil(MockWorker):
            def json(self,path,body=None,timeout=30):
                r=super().json(path,body,timeout)
                if path.startswith("/history"): r["test-id"]["outputs"]["3"]["videos"][0]["filename"]="../secret.mp4"
                return r
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaises(ValueError): execute_comfy(profile(),"p",1,Path(t)/"out",client=Evil(b"x"),poll=0)
    def test_zero_cost_no_retry(self):
        with tempfile.TemporaryDirectory() as t:
            l=Ledger(Path(t)/"db");p=spec()
            p["shots"][0].update(provider="comfy-wan",profile={"path":"p.json","sha256":"a"*64})
            l.approve(p["id"],l.create(p))
            task=l.claim(p["id"]);l.finish(p["id"],task["id"],task["token"],result={})
            task=l.claim(p["id"]);l.finish(p["id"],task["id"],task["token"],error="unknown receipt")
            self.assertEqual(l.tasks(p["id"])[1]["status"],"failed")
            l.db.close()
    def test_dimensions(self):
        self.assertEqual(scores({"subject_consistency":[0.8,[]]},["subject_consistency"]),{"subject_consistency":0.8})
        with self.assertRaises(ValueError): scores({"subject_consistency":float("nan")},["subject_consistency"])
    def test_director_campaign(self):
        p=director({"id":"test","brief":"A sphere emerges. It fades.","format":{"width":128,"height":224,"fps":12,"frames":24},"budget_cents":0})
        self.assertEqual(len(p["shots"]),2)
        variants=campaign(p,[{"id":"v1","camera":"wide","look":"noir","seed":14}],0)
        self.assertEqual(variants["variants"][0]["spec"]["parent"],"test")
        self.assertEqual(cost_estimate(400,90,25)["electricity_cents"],0.25)

@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"ffmpeg required")
class Integration(unittest.TestCase):
    def test_video_and_image(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t); src=root/"source.mp4"; img=root/"source.png"
            run(["ffmpeg","-y","-v","error","-f","lavfi","-i","color=blue:s=128x224:r=12","-frames:v",12,"-c:v","libx264","-threads","1",src])
            run(["ffmpeg","-v","error","-f","lavfi","-i","color=red:s=128x224","-frames:v",1,"-threads","1",img])
            path=root/"profile.json";path.write_text(canonical(profile()))
            p=spec();p["shots"][0].update(provider="comfy-wan",profile={"path":"profile.json","sha256":file_hash(path)})
            ledger=Ledger(root/"state.db");ledger.approve(p["id"],ledger.create(p))
            client=MockWorker(src.read_bytes())
            from ace import localgen
            real=localgen.execute_comfy
            def execute(*args,**kwargs):return real(*args,**kwargs,client=client,poll=0)
            with patch("ace.localgen.execute_comfy",side_effect=execute):
                rows=work(ledger,p["id"],root)
            self.assertTrue(all(r["status"]=="done" for r in rows),rows)
            self.assertEqual(ledger.evidence(p["id"],"render:s01")["worker"]["receipt"],"test-id")
            profile_path=root/"image-profile.json";profile_path.write_text(canonical(profile("comfy-zimage")))
            plan={"id":"image","provider":"comfy-zimage","prompt":"original abstract geometry","seed":42,
                  "profile":{"path":"image-profile.json","sha256":file_hash(profile_path)},"width":128,"height":224}
            report=image_job(root,plan,digest(plan),client=MockWorker(img.read_bytes(),"images","png"))
            self.assertEqual(report["sha256"],file_hash(report["path"]))
            with self.assertRaises(FileExistsError): image_job(root,plan,digest(plan),client=MockWorker(img.read_bytes(),"images","png"))
            ledger.db.close()

class Frontier(unittest.TestCase):
    def test_quality_floor_and_dominance(self):
        from ace.qualification import frontier
        def c(i,q,cost,latency,provider="comfy-wan"):
            return {"id":i,"provider":provider,"quality_bp":q,"cost_cents":cost,"latency_ms":latency,
                    "reviewed_takes":12,"qualification":"operator-qualified","evidence":"a"*64}
        r=frontier([c("a",9000,1,100),c("b",8500,2,200),c("c",9500,5,100),c("d",7000,0,1),c("e",10000,0,1,"animatic")],8000,10)
        self.assertEqual([x["id"] for x in r["frontier"]],["a","c"])
        self.assertFalse(r["automatic_admission"])
