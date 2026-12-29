import copy
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from ace.contracts import validate, digest, contained, graph
from ace.store import Ledger
from ace.engine import work
from ace.media import verified, probe
from ace.feedback import record, insights
from ace.planner import allocate,compile_brief,revision_plan

def spec():
    p=json.loads((Path(__file__).parents[1]/"examples/vertical.json").read_text())
    p["format"]={"width":128,"height":224,"fps":12,"frames":24}
    p["shots"]=p["shots"][:2]
    p["shots"][0].update(start=0,end=12)
    p["shots"][1].update(start=12,end=24)
    return p

class Contracts(unittest.TestCase):
    def test_gap(self):
        p=spec(); p["shots"][1]["start"]=13
        with self.assertRaises(ValueError): validate(p)
    def test_duplicate(self):
        p=spec(); p["shots"][1]["id"]=p["shots"][0]["id"]
        with self.assertRaises(ValueError): validate(p)
    def test_bool(self):
        p=spec(); p["budget_cents"]=True
        with self.assertRaises(ValueError): validate(p)
    def test_gpu_requires_cost(self):
        p=spec(); p["shots"][0]["provider"]="magi2"
        with self.assertRaises(ValueError): validate(p)
    def test_path(self):
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaises(ValueError): contained(t,"../escape")
    def test_graph(self):
        p=spec(); nodes=graph(p); seen=set()
        for i,_,deps,_ in nodes:
            self.assertTrue(set(deps)<=seen); seen.add(i)
        self.assertEqual(nodes[-1][0],"release")
    def test_rights(self):
        p=spec(); p["assets"]=[{"id":"a","path":"a.png","sha256":"a"*64,"rights":"unknown","source":"x"}]
        with self.assertRaises(ValueError): validate(p)

class Planner(unittest.TestCase):
    def test_exact_allocation_and_ties(self):
        self.assertEqual(allocate(8,[1,1,1]),[3,3,2])
        self.assertEqual(sum(allocate(432,[1,2,3,4])),432)
        with self.assertRaises(ValueError): allocate(2,[1,1,1])
    def test_compile(self):
        p=spec(); beats=[]
        for shot in p.pop("shots"):
            shot.pop("start"); shot.pop("end"); shot["weight"]=1; beats.append(shot)
        p["beats"]=beats
        s=compile_brief(p)
        self.assertEqual(s["shots"][1]["start"],12)
        self.assertEqual(s["shots"][1]["end"],24)
    def test_revision(self):
        p=spec(); n=copy.deepcopy(p); n["id"]="revision"; n["shots"][1]["look"]="new"
        r=revision_plan(p,n)
        self.assertEqual(r["changed_shots"],["s02"])
        self.assertEqual(r["affected_boundaries"],["s01:s02"])
        self.assertFalse(r["reuse_performed"])

class State(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)
        self.l=Ledger(self.root/"state.db"); self.p=spec(); self.pid=self.p["id"]
    def tearDown(self):
        self.l.db.close(); self.tmp.cleanup()
    def activate(self):
        h=self.l.create(self.p); self.l.approve(self.pid,h)
    def test_approval(self):
        h=self.l.create(self.p)
        self.assertIsNone(self.l.claim(self.pid))
        with self.assertRaises(ValueError): self.l.approve(self.pid,"a")
        self.l.approve(self.pid,h)
        self.assertEqual(self.l.claim(self.pid)["id"],"plan")
    def test_spec_immutable(self):
        self.l.create(self.p); self.p["brief"]="changed"
        with self.assertRaises(ValueError): self.l.create(self.p)
    def test_fencing(self):
        self.activate()
        a=self.l.claim(self.pid,lease=1,now=0)
        b=self.l.claim(self.pid,now=2)
        self.assertEqual(a["id"],b["id"])
        self.assertNotEqual(a["token"],b["token"])
        with self.assertRaises(RuntimeError): self.l.finish(self.pid,a["id"],a["token"],result={},now=2)
        self.l.finish(self.pid,b["id"],b["token"],result={},now=2)
    def test_concurrent_claim(self):
        self.activate(); a=self.l.claim(self.pid)
        other=Ledger(self.root/"state.db")
        try: self.assertIsNone(other.claim(self.pid))
        finally: other.db.close()
        self.assertEqual(a["id"],"plan")
    def test_cancel(self):
        self.activate(); a=self.l.claim(self.pid); self.l.cancel(self.pid)
        self.assertIsNone(self.l.claim(self.pid))
        with self.assertRaises(RuntimeError): self.l.finish(self.pid,a["id"],a["token"],result={})
    def test_budget_denies_before_gpu(self):
        self.p["shots"][0].update(provider="magi2",cost_cents=20)
        self.activate()
        a=self.l.claim(self.pid); self.l.finish(self.pid,a["id"],a["token"],result={})
        a=self.l.claim(self.pid); self.assertEqual(a["id"],"render:s02")
        self.assertEqual(self.l.project(self.pid)["spent"],0)
        self.assertEqual(self.l.tasks(self.pid)[1]["status"],"failed")
    def test_paid_timeout_no_retry(self):
        self.p["budget_cents"]=100; self.p["shots"][0].update(provider="magi2",cost_cents=20)
        self.activate()
        a=self.l.claim(self.pid,now=0); self.l.finish(self.pid,a["id"],a["token"],result={},now=0)
        a=self.l.claim(self.pid,lease=1,now=0); self.assertEqual(a["id"],"render:s01")
        self.l.claim(self.pid,now=2)
        self.assertEqual(self.l.tasks(self.pid)[1]["status"],"failed")
        self.assertEqual(self.l.project(self.pid)["spent"],20)
    def test_retry_then_block(self):
        self.activate()
        for _ in range(2):
            a=self.l.claim(self.pid); self.l.finish(self.pid,a["id"],a["token"],error="bad")
        self.assertIsNone(self.l.claim(self.pid))
        self.assertEqual(self.l.tasks(self.pid)[-1]["status"],"blocked")

@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"ffmpeg required")
class Media(unittest.TestCase):
    def test_end_to_end_and_tamper(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t); l=Ledger(root/"state.db"); p=spec(); pid=p["id"]
            l.approve(pid,l.create(p))
            rows=work(l,pid,root)
            self.assertTrue(all(r["status"]=="done" for r in rows),rows)
            manifest=json.loads(verified(l.evidence(pid,"release"),root).read_text())
            self.assertEqual(manifest["status"],"awaiting human creative approval")
            record(l,root,pid,"s01","alice",5,"consistent composition")
            self.assertEqual(insights(l)[0]["reviewed_takes"],1)
            self.assertFalse(insights(l)[0]["eligible_for_experiment"])
            with self.assertRaises(Exception): record(l,root,pid,"s01","alice",5,"duplicate")
            master=Path(manifest["master"])
            self.assertEqual(probe(master,p["format"],24)["frames"],24)
            master.write_bytes(b"corrupt")
            with self.assertRaises(ValueError): verified(l.evidence(pid,"qc"),root)
            l.db.close()

if __name__=="__main__": unittest.main()
