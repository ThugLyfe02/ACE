import copy
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from test_engine import spec
from ace.contracts import validate, digest
from ace.world import compile_world, temporal_graph
from ace.planner import revision_plan
from ace.critic import metrics, BYTES
from ace.resources import admission
from ace.experiments import preregister, qualify, counterfactual
from ace.intelligence import dataset, grant_dataset, record_audience, audience_report, genome, route, operational_report
from ace.store import Ledger
from ace.engine import work
from ace.feedback import record

def authored():
    p=spec()
    p["world"]={"style":"original abstract geometry","entities":[
        {"id":"orb","kind":"prop","identity":"blue sphere","initial":{"color":"blue","position":0},"locks":["color"]}]}
    p["shots"][0]["world"]={"visible":["orb"],"require":{"orb":{"position":0}},"updates":{"orb":{"position":1}}}
    p["shots"][1]["world"]={"visible":["orb"],"require":{"orb":{"position":1}}}
    return p

class World(unittest.TestCase):
    def test_persistent_state(self):
        p=authored(); validate(p); w=compile_world(p)
        self.assertEqual(w["s01"]["entities"][0]["after"]["position"],1)
        self.assertEqual(w["s02"]["entities"][0]["before"]["position"],1)
        self.assertEqual(len(temporal_graph(p)["edges"]),1)
    def test_precondition(self):
        p=authored(); p["shots"][1]["world"]["require"]["orb"]["position"]=2
        with self.assertRaises(ValueError): validate(p)
    def test_lock(self):
        p=authored(); p["shots"][0]["world"]["updates"]["orb"]["color"]="red"
        with self.assertRaises(ValueError): validate(p)
    def test_reorder_rejected_by_world(self):
        with self.assertRaises(ValueError): counterfactual(authored(),"alt",["s02","s01"])
    def test_dependency_cone(self):
        p=authored(); q=copy.deepcopy(p); q["id"]="alt"
        q["shots"][0]["world"]["updates"]["orb"]["position"]=2
        q["shots"][1]["world"]["require"]["orb"]["position"]=2
        self.assertEqual(revision_plan(p,q)["changed_shots"],["s01","s02"])
    def test_counterfactual(self):
        p=counterfactual(spec(),"alt",["s02","s01"])
        self.assertEqual(p["shots"][0]["id"],"s02")
        self.assertEqual(p["shots"][1]["end"],24)
        self.assertEqual(p["parent"],spec()["id"])

class ProxyTests(unittest.TestCase):
    def test_black_white(self):
        m=metrics([bytes(BYTES),bytes([255])*BYTES])
        self.assertEqual(m["min_luma"],0)
        self.assertEqual(m["max_luma"],1)
        self.assertEqual(m["max_sample_change"],1)
    def test_bad_sample(self):
        with self.assertRaises(ValueError): metrics([b"x"])
    def test_gpu_admission(self):
        g=[{"index":i,"total_mib":245760,"free_mib":240000} for i in range(8)]
        self.assertEqual(admission("magi2",g),list(range(8)))
        with self.assertRaises(RuntimeError): admission("magi2",g,[0,1])
        g[0]["free_mib"]=1
        with self.assertRaises(RuntimeError): admission("magi2",g)

class Qualification(unittest.TestCase):
    def protocol(self):
        return preregister({"id":"experiment","baseline":"base","challenger":"new",
                            "cases":[f"c{i}" for i in range(20)],"min_pairs":20,
                            "min_wins_bp":8000,"max_regression_bp":1000})
    def observation(self,i):
        return {"case":f"c{i}","baseline":"base","challenger":"new","rating_baseline":2,
                "rating_challenger":4,"split":"holdout","evidence":digest({"i":i})}
    def test_promotion_never_automatic(self):
        r=qualify(self.protocol(),[self.observation(i) for i in range(20)])
        self.assertTrue(r["eligible_for_operator_review"]); self.assertFalse(r["automatic_promotion"])
    def test_incomplete(self):
        self.assertFalse(qualify(self.protocol(),[self.observation(i) for i in range(19)])["eligible_for_operator_review"])
    def test_duplicate(self):
        with self.assertRaises(ValueError): qualify(self.protocol(),[self.observation(0)]*2)
    def test_leak(self):
        o=self.observation(0); o["split"]="train"
        with self.assertRaises(ValueError): qualify(self.protocol(),[o])
    def test_tampered_registration(self):
        p=self.protocol(); p["protocol"]["min_pairs"]=30
        with self.assertRaises(ValueError): qualify(p,[])

@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"ffmpeg required")
class Integrated(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)
        self.ledger=Ledger(self.root/"db")
        self.p=spec(); self.id=self.p["id"]
    def tearDown(self):
        self.ledger.db.close(); self.tmp.cleanup()
    def run_spec(self,p):
        h=self.ledger.create(p); self.ledger.approve(p["id"],h)
        rows=work(self.ledger,p["id"],self.root)
        self.assertTrue(all(r["status"]=="done" for r in rows),rows)
        return h
    def test_reuse_learning_dataset_and_audience(self):
        h=self.run_spec(self.p)
        original=self.ledger.evidence(self.id,"render:s01")
        child=copy.deepcopy(self.p); child.update(id="child",parent=self.id); child["shots"][1]["look"]="new look"
        self.run_spec(child)
        reuse=self.ledger.evidence("child","render:s01")
        self.assertEqual(reuse["reused_from"],self.id)
        self.assertEqual(reuse["sha256"],original["sha256"])
        self.assertNotEqual(reuse["path"],original["path"])
        self.assertNotIn("reused_from",self.ledger.evidence("child","render:s02"))
        record(self.ledger,self.root,self.id,"s01","reviewer",4,"good")
        record(self.ledger,self.root,"child","s01","reviewer",5,"good")
        self.assertEqual(genome(self.ledger)[0]["unique_takes"],1)
        self.assertEqual(dataset(self.ledger,self.root)["records"],[])
        grant_dataset(self.ledger,self.id,h,True)
        self.assertEqual(len(dataset(self.ledger,self.root)["records"]),1)
        grant_dataset(self.ledger,self.id,h,False)
        self.assertEqual(dataset(self.ledger,self.root)["records"],[])
        ev=self.ledger.evidence(self.id,"qc")
        event={"artifact":ev["sha256"],"cohort":"test","window":"window1","impressions":100,"starts":50,"completions":25,"watch_ms":50000}
        record_audience(self.ledger,self.root,self.id,event)
        self.assertEqual(audience_report(self.ledger,self.id)[0]["completion_rate"],0.5)
        with self.assertRaises(Exception): record_audience(self.ledger,self.root,self.id,event)
        self.assertEqual(operational_report(self.ledger)[0]["attempts"],4)
    def test_tamper_prevents_reuse(self):
        self.run_spec(self.p)
        Path(self.ledger.evidence(self.id,"render:s01")["path"]).write_bytes(b"broken")
        child=copy.deepcopy(self.p); child.update(id="child",parent=self.id)
        self.run_spec(child)
        self.assertNotIn("reused_from",self.ledger.evidence("child","render:s01"))
    def test_route_fail_closed(self):
        offer={"provider":"magi2","enabled":True,"authorized":False,"cost_cents":50,"gpu_count":8,"vram_mb":240000}
        r=route(self.ledger,self.p,self.p["shots"][0],[offer],100)
        self.assertFalse(r["offers"][0]["eligible"]); self.assertFalse(r["automatic_switch"])

if __name__=="__main__": unittest.main()
