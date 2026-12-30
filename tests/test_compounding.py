import copy
import json
import tempfile
import shutil
import unittest
from pathlib import Path
from test_engine import spec
from test_localgen import profile as workflow_profile
from ace import perceptual,continuity,refinement,calibration,governance,learning
from ace.assets import ingest
from ace.contracts import file_hash,canonical
from ace.media import run,render_animatic,probe
from ace.store import Ledger
from ace.engine import work
from ace.feedback import record
from ace.production import accept
from ace.intelligence import record_audience,grant_dataset

@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"ffmpeg required")
class Compound(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.l=Ledger(self.root/"db")
    def tearDown(self):
        self.l.db.close();self.tmp.cleanup()
    def image(self,id,color="red",size="64x64"):
        path=self.root/(id+".png")
        run(["ffmpeg","-v","error","-f","lavfi","-i","color=c="+color+":s="+size,"-frames:v","1","-threads","1",path])
        return ingest(self.l,self.root,{"id":id,"path":path.name,"rights":"owned","source":"generated fixture"})
    def idx(self,id,scope):
        return perceptual.index(self.l,self.root,{"asset":id,"scope":scope,"tags":["product"]})
    def execute(self,p):
        self.l.approve(p["id"],self.l.create(p))
        self.assertTrue(all(t["status"]=="done" for t in work(self.l,p["id"],self.root)))
    def test_scope_and_corpus_revocation(self):
        for i,s,c in [("a","studio","red"),("b","studio","red"),("c","private","red"),("d","studio","blue")]:
            self.image(i,c);self.idx(i,s)
            learning.consent(self.l,self.root,{"asset":i,"group":i,"label":i,"authorization":"owner fixture","allow":True})
        r=perceptual.search(self.l,self.root,{"asset":"a","scope":"studio","max_distance_bp":0,"limit":10,"required_tags":["product"]})
        self.assertEqual([i["id"] for i in r["matches"]],["b"])
        self.assertFalse(r["automatic_reuse"])
        c=learning.corpus(self.l,self.root)
        self.assertEqual(len(c["records"]),2);self.assertEqual(c["groups"],2)
        for i in ("a","b","c"):
            learning.consent(self.l,self.root,{"asset":i,"group":i,"label":i,"authorization":"owner fixture","allow":False})
        self.assertEqual([x["id"] for x in learning.corpus(self.l,self.root)["records"]],["d"])
    def test_lossless_patch_and_approval(self):
        self.image("source");self.image("patch","blue","16x16")
        r=refinement.plan(self.l,self.root,{"id":"fix","asset":"source","x":8,"y":10,"width":16,"height":16,"feather":0})
        with self.assertRaises(ValueError):refinement.crop(self.l,self.root,r,"bad")
        crop=refinement.crop(self.l,self.root,r,r["sha256"])
        self.assertEqual(len(refinement.raw_rgb(self.root/crop["path"],16,16)),768)
        p=refinement.composite_plan(self.l,self.root,r,"patch")
        result=refinement.composite(self.l,self.root,p,p["sha256"])
        before=refinement.raw_rgb(self.root/"source.png",64,64)
        after=refinement.raw_rgb(self.root/result["path"],64,64)
        for y in range(64):
            for x in range(64):
                i=(y*64+x)*3
                if not (8<=x<24 and 10<=y<26):self.assertEqual(before[i:i+3],after[i:i+3])
        self.assertNotEqual(before,after)
        with self.assertRaises(FileExistsError):refinement.composite(self.l,self.root,p,p["sha256"])
    def test_patch_job_contract(self):
        self.image("source","red","128x128")
        r=refinement.plan(self.l,self.root,{"id":"region","asset":"source","x":16,"y":16,"width":64,"height":64,"feather":4})
        refinement.crop(self.l,self.root,r,r["sha256"])
        p=workflow_profile("comfy-zimage");p["native"]={"width":64,"height":64}
        p["workflow"]["4"]={"class_type":"LoadImage","inputs":{"image":"old.png"}}
        p["bindings"]["reference"]=["4","image"];path=self.root/"profile.json";path.write_text(canonical(p))
        result=refinement.patch_job(self.l,self.root,r,{"id":"patch","prompt":"repair original fixture","seed":1,"profile":{"path":path.name,"sha256":file_hash(path)}})
        self.assertFalse(result["automatic_submission"]);self.assertEqual(result["job"]["width"],64)
        (self.root/result["job"]["reference"]["path"]).write_bytes(b"bad")
        with self.assertRaises(ValueError):refinement.patch_job(self.l,self.root,r,{"id":"patch","prompt":"repair","seed":1,"profile":{"path":path.name,"sha256":file_hash(path)}})
    def test_motion_reuse_continuity_genome(self):
        a=self.image("still");p=spec()
        p["assets"]=[{k:a[k] for k in ("id","path","sha256","rights","source")}]
        p["shots"][0].update(provider="image-motion",assets=["still"],motion="push-in")
        self.execute(p)
        record(self.l,self.root,p["id"],"s01","one",4,"legitimate")
        n=copy.deepcopy(p);n.update(id="child",parent=p["id"]);self.execute(n)
        self.assertEqual(self.l.evidence("child","render:s01")["reused_from"],p["id"])
        c=continuity.inspect(self.l,self.root,n["id"],"s01");self.assertEqual(len(c["frames"]),9)
        self.assertEqual(len(c["transitions"][0]["grid_change_bp"]),16)
        self.assertEqual(len(continuity.cut_report(self.l,self.root,n["id"])["cuts"]),1)
        self.assertEqual(learning.creative_genome(self.l,self.root)["records"][0]["unique_artifacts"],1)
    def test_audience_matched(self):
        p=spec();self.execute(p)
        n=copy.deepcopy(p);n.update(id="child",parent=p["id"]);n["shots"][0]["seed"]=999;n["shots"][0]["prompt"]="different"
        self.execute(n)
        # Animatic renderer may ignore prompt; use changed camera/look or fixture.
        if self.l.evidence(p["id"],"qc")["sha256"]==self.l.evidence(n["id"],"qc")["sha256"]:
            with self.assertRaises(ValueError):learning.audience_compare(self.l,self.root,{"baseline":p["id"],"challenger":n["id"],"cohort":"group","window":"w","min_impressions":100})
            return
        for q,completions in [(p,20),(n,40)]:
            ev=self.l.evidence(q["id"],"qc")
            record_audience(self.l,self.root,q["id"],{"artifact":ev["sha256"],"cohort":"group","window":"w","impressions":200,"starts":100,"completions":completions,"watch_ms":100000})
        r=learning.audience_compare(self.l,self.root,{"baseline":p["id"],"challenger":n["id"],"cohort":"group","window":"w","min_impressions":100})
        self.assertEqual(r["completion_rate_delta_bp"],2000);self.assertFalse(r["causal"])
    def test_trial_enrollment_replay(self):
        cases=[]
        for i in range(20):
            p=spec();p["id"]="root"+str(i);self.l.create(p)
            for n,h in (("a","a"*64),("b","b"*64)):
                s=copy.deepcopy(p);s.update(id=n+str(i),parent=p["id"])
                s["shots"][0].update(provider="comfy-wan",profile={"path":n+".json","sha256":h})
                self.l.approve(s["id"],self.l.create(s))
            cases.append({"baseline":"a"+str(i),"challenger":"b"+str(i),"shot":"s01"})
        p={"id":"test","baseline_profile":"a"*64,"challenger_profile":"b"*64,"cases":cases,"min_wins_bp":6000,"max_losses_bp":1000,"min_latency_gain_bp":100}
        governance.register(self.l,p)
        with self.assertRaises(ValueError):
            grant_dataset(self.l,"a0",self.l.project("a0")["spec_hash"],True)
        out=governance.evaluate(self.l,self.root,"test");self.assertFalse(out["eligible"]);self.assertFalse(out["complete"])
        with self.assertRaises(ValueError):governance.decide(self.l,self.root,"test",out["sha256"],"alice","approve")
        # Synthetic provider completion fixture exercises the positive governance path.
        # No real inference or human study is represented by these test records.
        source=self.root/"fixture.mp4";fixture=spec()
        render_animatic(fixture["shots"][0],fixture["format"],source)
        for i,c in enumerate(cases):
            for key,ms,rating in (("baseline",1000,3),("challenger",700,5)):
                pid=c[key];path=self.root/(pid+".mp4")
                marker=pid.encode();path.write_bytes(source.read_bytes()+(8+len(marker)).to_bytes(4,"big")+b"free"+marker)
                ev={"path":str(path),"sha256":file_hash(path),"frames":12}
                with self.l.tx():
                    self.l.db.execute("UPDATE tasks SET status='done',result=? WHERE project=? AND id='inspect:s01'",(canonical(ev),pid))
                    self.l.db.execute("INSERT INTO executions VALUES(?,?,?,?,?,?,?,?)",(pid,"render:s01","fixture","comfy-wan",ms,0,"done",ev["sha256"]))
                for reviewer in ("one","two"):
                    record(self.l,self.root,pid,"s01",reviewer,rating,"synthetic test label")
                accept(self.l,self.root,pid,"inspect:s01","one","accept","synthetic fixture")
        out=governance.evaluate(self.l,self.root,"test");self.assertTrue(out["eligible"])
        first=governance.decide(self.l,self.root,"test",out["sha256"],"alice","approve")
        self.assertFalse(first["advisory_promotion"])
        second=governance.decide(self.l,self.root,"test",out["sha256"],"bob","approve")
        self.assertTrue(second["advisory_promotion"]);self.assertFalse(second["changes_runtime"])
        (self.root/"a0.mp4").write_bytes(b"tampered")
        self.assertFalse(governance.status(self.l,self.root,"test")["advisory_promotion"])
        p["id"]="duplicate"
        with self.assertRaises(Exception):governance.register(self.l,p)
    def test_no_unmeasured_inference(self):
        host={"os":"Linux","architecture":"x86_64","cpu_threads":8,"memory_mib":16000,"nvidia":[],"apple_unified_memory":False,"host_id":"fixture"}
        r=calibration.recommend(self.l,self.root,{"width":128,"height":224,"fps":12,"frames":12,"max_energy_mwh":100,"max_elapsed_ms":1000},host)
        self.assertEqual(r["results"],[]);self.assertFalse(r["rental"])
        changed=dict(host,host_id="other");self.assertNotEqual(calibration.host_key(host),calibration.host_key(changed))

    def test_measured_profile_candidate_and_tamper(self):
        # Synthetic successful worker observations, not measured GPU results.
        host={"os":"Linux","architecture":"x86_64","cpu_threads":8,"memory_mib":16000,"nvidia":[],"apple_unified_memory":False,"host_id":"fixture"}
        profile=self.root/"profile.json";profile.write_text(canonical(workflow_profile()));h=file_hash(profile)
        for i in range(3):
            p=spec();p["id"]="cal"+str(i)
            p["shots"][0].update(provider="comfy-wan",profile={"path":profile.name,"sha256":h},seed=i)
            self.l.approve(p["id"],self.l.create(p));path=self.root/(p["id"]+".mp4")
            render_animatic(p["shots"][0],p["format"],path);ev=probe(path,p["format"],12)
            with self.l.tx():
                self.l.db.execute("UPDATE tasks SET status='done',result=? WHERE project=? AND id='inspect:s01'",(canonical(ev),p["id"]))
                self.l.db.execute("INSERT INTO executions VALUES(?,?,?,?,?,?,?,?)",(p["id"],"render:s01","fixture","comfy-wan",500,0,"done",ev["sha256"]))
            accept(self.l,self.root,p["id"],"inspect:s01","one","accept","fixture")
            calibration.observe(self.l,self.root,p["id"],"s01",{"attempt":"fixture","device":"cpu","precision":"int4","steps":4,"peak_mib":0,"peak_ram_mib":4000,"energy_mwh":15,"basis":"operator-metered"},host)
        req={"width":128,"height":224,"fps":12,"frames":12,"max_energy_mwh":100,"max_elapsed_ms":1000}
        self.assertTrue(calibration.recommend(self.l,self.root,req,host)["results"][0]["candidate"])
        self.assertFalse(calibration.recommend(self.l,self.root,dict(req,max_energy_mwh=1),host)["results"][0]["candidate"])
        proposal=calibration.revision(self.l,self.root,{"project":"cal0","shot":"s01","new_id":"optimized","profile":{"path":profile.name,"sha256":h},"max_energy_mwh":100,"max_elapsed_ms":1000},host)
        self.assertTrue(proposal["requires_approval"]);self.assertEqual(proposal["spec"]["parent"],"cal0")
        self.assertIsNone(self.l.db.execute("SELECT id FROM projects WHERE id='optimized'").fetchone())
        profile.write_text("tampered");self.assertEqual(calibration.recommend(self.l,self.root,req,host)["results"],[])
