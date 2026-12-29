"""Execute a task DAG, check actual artifacts, and publish only local evidence."""
from __future__ import annotations
import json
from pathlib import Path
from .contracts import canonical, contained, file_hash, validate_assets
from .media import assemble,boundary,probe,render_animatic,render_magi,verified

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
        return write_json(out/"plan.json",{"project":spec,"timing":"half-open","mode":"silent"})
    if stage=="render":
        verified(ev("plan"),root)
        shot=shots[ids[0]]
        clip=out/"take.mp4"
        (render_animatic(shot,fmt,clip) if shot["provider"]=="animatic" else render_magi(shot,spec,root,clip))
        return probe(clip,fmt,shot["end"]-shot["start"])
    if stage=="inspect":
        shot=shots[ids[0]]
        media=verified(ev("render:"+ids[0]),root)
        return probe(media,fmt,shot["end"]-shot["start"])
    if stage=="boundary":
        a,b=(shots[i] for i in ids)
        left,right=(verified(ev("inspect:"+i),root) for i in ids)
        return write_json(out/"boundary.json",boundary(left,right,fmt,a,b))
    if stage=="edit":
        paths=[verified(ev("inspect:"+s["id"]),root) for s in spec["shots"]]
        for a,b in zip(spec["shots"],spec["shots"][1:]):
            verified(ev("boundary:"+a["id"]+":"+b["id"]),root)
        master=out/"edit.mp4"; assemble(paths,fmt,master)
        write_json(out/"timeline.json",{"fps":fmt["fps"],"shots":[{"id":s["id"],"start":s["start"],"end":s["end"],"take":ev("inspect:"+s["id"])["sha256"]} for s in spec["shots"]]})
        return probe(master,fmt,fmt["frames"])
    if stage=="qc":
        path=verified(ev("edit"),root)
        report=probe(path,fmt,fmt["frames"])
        report["visual_semantics"]="operator review required"
        write_json(out/"qc.json",report)
        return report
    if stage=="release":
        path=verified(ev("qc"),root)
        # No external publishing. A candidate manifest is local, not a human sign-off.
        return write_json(out/"candidate.json",{"project":p,"spec_sha256":ledger.project(p)["spec_hash"],"master":str(path),"sha256":file_hash(path),"status":"awaiting human creative approval","tasks":[{"id":t["id"],"result":json.loads(t["result"])} for t in ledger.tasks(p) if t["status"]=="done"]})
    raise ValueError("unknown task")

def work(ledger,p,root):
    while (task:=ledger.claim(p)) is not None:
        try:
            result=process(ledger,p,task,root)
        except Exception as exc:
            # Do not store provider stderr or credentials in the event log.
            ledger.finish(p,task["id"],task["token"],error=type(exc).__name__+": "+(str(exc)[:400] if isinstance(exc,(ValueError,RuntimeError)) else "execution failed"))
        else:
            ledger.finish(p,task["id"],task["token"],result=result)
    return ledger.tasks(p)
