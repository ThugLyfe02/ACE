"""Run a pinned VBench worker against exactly one verified artifact.

Results are model measurements, not certified truth. No quality threshold is
automatically applied, and no weights are downloaded by ACE.
"""
import json
import math
import os
import sys
import uuid
from pathlib import Path
from .contracts import canonical,digest,file_hash,contained
from .lightworker import pinned_repo,offline_env
from .media import run,verified

DIMENSIONS=("subject_consistency","background_consistency","motion_smoothness","dynamic_degree","aesthetic_quality","imaging_quality")

def scores(value,dimensions):
    if not isinstance(value,dict) or set(value)!=set(dimensions): raise ValueError("missing or extra benchmark dimension")
    result={}
    for dim in dimensions:
        entry=value[dim]
        score=entry[0] if isinstance(entry,list) and entry else entry
        if type(score) not in (float,int) or not math.isfinite(score) or score<0 or score>1:
            raise ValueError("unexpected VBench score")
        result[dim]=score
    return result

def evaluate(ledger,root,project,shot,revision,dimensions):
    if os.getenv("ACE_ENABLE_VBENCH")!="1": raise RuntimeError("VBench disabled")
    if not dimensions or len(set(dimensions))!=len(dimensions) or any(x not in DIMENSIONS for x in dimensions): raise ValueError("unsupported dimensions")
    ev=ledger.evidence(project,"inspect:"+shot); path=verified(ev,root)
    repo=pinned_repo("ACE_VBENCH_REPO",revision)
    out=contained(root,Path("semantic")/project/shot/uuid.uuid4().hex); out.mkdir(parents=True)
    run([sys.executable,repo/"evaluate.py","--videos_path",path,"--dimension",*dimensions,
         "--output_path",out,"--mode","custom_input","--load_ckpt_from_local","True"],cwd=repo,env=offline_env(),timeout=3300)
    result=list(out.glob("*_eval_results.json"))
    if len(result)!=1: raise ValueError("expected one evaluation result")
    report={"artifact":ev["sha256"],"revision":revision,"dimensions":scores(json.loads(result[0].read_text()),dimensions),
            "raw_hash":file_hash(result[0]),"qualification":"advisory"}
    (out/"ace-report.json").write_text(canonical(report))
    with ledger.tx(): ledger.event(project,"inspect:"+shot,"semantic_review",report)
    return report
