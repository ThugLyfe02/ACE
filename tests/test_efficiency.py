import copy
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from test_engine import spec
from ace.media import probe,run,render_animatic,checked_evidence
from ace.fastedit import assemble_verified,packet_contract
from ace.assets import ingest,asset,identity_version,identity_get,visual_signature
from ace.production import accept,record_cost,economics,master_plan,tournament
from ace.hardware import strategy
from ace.engine import work
from ace.store import Ledger
from ace.contracts import file_hash

class Hardware(unittest.TestCase):
    def test_cpu_and_apple(self):
        h={"nvidia":[],"memory_mib":32000,"apple_unified_memory":False}
        self.assertEqual([l["mode"] for l in strategy(h)["lanes"]],["cpu-animatic","image-motion"])
        h["apple_unified_memory"]=True
        self.assertIn("local-apple-comfy",[l["mode"] for l in strategy(h)["lanes"]])
        self.assertFalse(strategy(h)["rental"])

@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"ffmpeg required")
class Efficiency(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.root=Path(self.t.name);self.l=Ledger(self.root/"db")
    def tearDown(self):
        self.l.db.close();self.t.cleanup()
    def image(self):
        path=self.root/"source.png"
        run(["ffmpeg","-v","error","-f","lavfi","-i","testsrc2=s=128x224","-frames:v",1,"-threads","1",path])
        return ingest(self.l,self.root,{"id":"orb","path":"source.png","rights":"owned","source":"test fixture"})
    def execute(self,p):
        self.l.approve(p["id"],self.l.create(p))
        rows=work(self.l,p["id"],self.root)
        self.assertTrue(all(r["status"]=="done" for r in rows),rows)
    def test_strict_decode_and_tamper(self):
        p=spec();out=self.root/"one.mp4"
        render_animatic(p["shots"][0],p["format"],out)
        ev=probe(out,p["format"],12)
        self.assertEqual(checked_evidence(ev,self.root,p["format"],12)["sha256"],ev["sha256"])
        with self.assertRaises(ValueError):probe(out,p["format"],11)
        out.write_bytes(b"bad")
        with self.assertRaises(ValueError):checked_evidence(ev,self.root,p["format"],12)
    def test_lossless_assembly(self):
        p=spec();paths=[]
        for s in p["shots"]:
            path=self.root/(s["id"]+".mp4");render_animatic(s,p["format"],path);paths.append(path)
        out=self.root/"edit.mp4";r=assemble_verified(paths,p["format"],out)
        self.assertEqual(r["assembly"],"stream_copy")
        def frame_hashes(path):
            rows=run(["ffmpeg","-v","error","-i",path,"-f","framemd5","-"]).decode().splitlines()
            return [line.split(",")[-1].strip() for line in rows if not line.startswith("#")]
        self.assertEqual(frame_hashes(out),frame_hashes(paths[0])+frame_hashes(paths[1]))
        self.assertEqual(assemble_verified(paths,p["format"],self.root/"slow.mp4",fast=False)["assembly"],"reencode")
    def test_bank_identity_cpu_motion_and_economics(self):
        a=self.image(); path=self.root/a["path"]
        self.assertEqual(a["sha256"],file_hash(path))
        identity=identity_version(self.l,self.root,{"id":"character","description":"original geometric reference",
            "references":["orb"],"locked_attributes":{"palette":"blue"}})
        self.assertEqual(identity_get(self.l,self.root,"character",1)["sha256"],identity["sha256"])
        self.assertEqual(len(visual_signature(self.l,self.root,"orb")["rgb_histogram"]),24)
        p=spec();p["assets"]=[{k:a[k] for k in ("id","path","sha256","rights","source")}]
        p["shots"][0].update(provider="image-motion",assets=["orb"],motion="push-in")
        self.execute(p);pid=p["id"]
        accept(self.l,self.root,pid,"inspect:s01","reviewer","accept","clear motion")
        self.assertIsNone(economics(self.l,self.root,pid)["cost_per_accepted_shot_millicents"])
        for r in self.l.db.execute("SELECT * FROM executions WHERE project=?",(pid,)).fetchall():
            record_cost(self.l,pid,r["task"],r["attempt"],{"electricity_millicents":10,"hardware_millicents":0,"provider_millicents":0,"basis":"operator-estimated"})
        e=economics(self.l,self.root,pid)
        self.assertEqual(e["cost_per_accepted_shot_millicents"],20)
        self.assertFalse(e["all_metered"])
        bindings=[{"shot":s["id"],"reference":"orb","provider":"comfy-wan","profile":{"path":"p.json","sha256":"a"*64},"cost_cents":0,"identity":{"id":"character","version":1}} for s in p["shots"]]
        new=master_plan(self.l,self.root,pid,"master",bindings,0)
        self.assertEqual(new["shots"][0]["provider"],"comfy-wan")
        self.assertNotIn("motion",new["shots"][0])
        path.write_bytes(b"tampered")
        with self.assertRaises(ValueError):asset(self.l,self.root,"orb")
