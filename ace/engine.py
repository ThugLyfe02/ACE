"""Execute a task DAG, check actual artifacts, and publish only local evidence."""
from __future__ import annotations
import json
import base64
import time
from pathlib import Path
from .contracts import canonical, contained, file_hash, validate_assets
from .world import compile_world, effective_shot, temporal_graph
from .critic import critique
from .reuse import reuse_take, render_key
from .localgen import render_local
from .media import assemble,boundary,boundary_pixels,probe,checked_evidence,render_animatic,render_magi,verified
from .fastedit import assemble_verified

def write_json(path,value):
    path.write_text(canonical(value)+"\n",encoding="utf-8")
    return {"path":str(path.resolve()),"sha256":file_hash(path)}

def process(ledger,p,task,root):
    spec=json.loads(ledger.project(p)["spec"]); fmt=spec["format"]
    shots={s["id"]:s for s in spec["shots"]}
    tid=task["id"]; stage,*ids=tid.split(":")
    # Every attempt has a private immutable-by-convention location; stale workers
    # cannot overwrite the paths selected by the ledger.
    out=contained(root,Path("runs")/p/tid.replace(":","_")/task["token"])
    out.mkdir(parents=True,exist_ok=False)
    validate_assets(spec,root)
    def ev(t): return ledger.evidence(p,t)
    if stage=="plan":
        for shot in spec["shots"]:
            if shot["provider"].startswith("comfy-"):
                from .localgen import load_profile
                load_profile(root,shot["profile"],shot["provider"])
            elif shot["provider"]=="lightx2v-wan":
                from .lightworker import validated_profile
                validated_profile(root,shot["profile"])
        return write_json(out/"plan.json",{"project":spec,"timing":"half-open","mode":"silent","world_graph":temporal_graph(spec)})
    if stage=="render":
        verified(ev("plan"),root)
        shot=shots[ids[0]]
        clip=out/"take.mp4"
        reused=reuse_take(ledger,spec,shot,root,clip)
        if reused: return reused
        effective=effective_shot(shot,compile_world(spec).get(shot["id"]))
        receipt=None
        if shot["provider"]=="animatic": render_animatic(effective,fmt,clip)
        elif shot["provider"]=="image-motion":
            from .motion import render_motion
            render_motion(effective,spec,root,clip)
        elif shot["provider"].startswith("comfy-"): receipt=render_local(effective,spec,root,clip)
        elif shot["provider"]=="lightx2v-wan":
            from .lightworker import render_light
            from .residency import worker_slot
            with worker_slot(root):
                receipt=render_light(effective,spec,root,clip)
        else: render_magi(effective,spec,root,clip)
        result=probe(clip,fmt,shot["end"]-shot["start"])
        if shot["provider"] in ("animatic","image-motion"): result["render_key"]=render_key(spec,shot)
        if receipt: result["worker"]=receipt
        return result
    if stage=="inspect":
        shot=shots[ids[0]]
        evidence=checked_evidence(ev("render:"+ids[0]),root,fmt,shot["end"]-shot["start"])
        report=critique(evidence,root,include_boundaries=True)
        evidence["critic"]=write_json(out/"critic.json",report)
        return evidence
    if stage=="boundary":
        a,b=(shots[i] for i in ids)
        records=[ev("inspect:"+i) for i in ids]
        left,right=(verified(r,root) for r in records)
        samples=[]
        for record,side in zip(records,("last","first")):
            artifact=record.get("critic")
            if not artifact: break
            report=json.loads(verified(artifact,root).read_text())
            if report.get("artifact")!=record["sha256"]: raise ValueError("critic artifact mismatch")
            if "boundary_pixels" not in report: break
            samples.append(base64.b64decode(report["boundary_pixels"][side],validate=True))
        result=boundary_pixels(*samples,a,b) if len(samples)==2 else boundary(left,right,fmt,a,b)
        return write_json(out/"boundary.json",result)
    if stage=="edit":
        paths=[verified(ev("inspect:"+s["id"]),root) for s in spec["shots"]]
        for s in spec["shots"]:
            evidence=ev("inspect:"+s["id"])
            if "critic" in evidence: verified(evidence["critic"],root)
        for a,b in zip(spec["shots"],spec["shots"][1:]):
            verified(ev("boundary:"+a["id"]+":"+b["id"]),root)
        master=out/"edit.mp4"; result=assemble_verified(paths,fmt,master)
        write_json(out/"timeline.json",{"fps":fmt["fps"],"shots":[{"id":s["id"],"start":s["start"],"end":s["end"],"take":ev("inspect:"+s["id"])["sha256"]} for s in spec["shots"]]})
        return result
    if stage=="qc":
        path=verified(ev("edit"),root)
        report=probe(path,fmt,fmt["frames"])
        report["visual_semantics"]="operator review required"
        write_json(out/"qc.json",report)
        return report
    if stage=="release":
        path=verified(ev("qc"),root)
        for t in ledger.tasks(p):
            if t["status"]!="done": continue
            artifact=json.loads(t["result"])
            verified(artifact,root)
            if "critic" in artifact: verified(artifact["critic"],root)
        # No external publishing. A candidate manifest is local, not a human sign-off.
        return write_json(out/"candidate.json",{"project":p,"spec_sha256":ledger.project(p)["spec_hash"],"master":str(path),"sha256":file_hash(path),"status":"awaiting human creative approval","tasks":[{"id":t["id"],"result":json.loads(t["result"])} for t in ledger.tasks(p) if t["status"]=="done"]})
    raise ValueError("unknown task")

def work(ledger,p,root):
    while (task:=ledger.claim(p)) is not None:
        started=time.monotonic_ns()
        try:
            result=process(ledger,p,task,root)
        except Exception as exc:
            # Do not store provider stderr or credentials in the event log.
            ledger.finish(p,task["id"],task["token"],error=type(exc).__name__+": "+(str(exc)[:400] if isinstance(exc,(ValueError,RuntimeError)) else "execution failed"),elapsed_ms=(time.monotonic_ns()-started)//1_000_000)
        else:
            ledger.finish(p,task["id"],task["token"],result=result,elapsed_ms=(time.monotonic_ns()-started)//1_000_000)
    return ledger.tasks(p)
