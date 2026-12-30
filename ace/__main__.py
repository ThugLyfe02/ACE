import argparse
import json
from pathlib import Path
from .contracts import identifier,validate
from .store import Ledger
from .engine import work
from .feedback import record, insights
from .planner import compile_brief, revision_plan
from .world import temporal_graph
from .intelligence import genome, route, operational_report, grant_dataset, dataset, record_audience, audience_report
from .experiments import counterfactual, preregister, qualify
from .campaign import director,campaign,cost_estimate
from .images import validate_image,image_job
from .contracts import digest
from .semantic import evaluate,DIMENSIONS
from .qualification import frontier
from .hardware import inventory as host_inventory,strategy
from .assets import ingest,asset,identity_version,identity_get,visual_signature
from .production import accept,record_cost,economics,tournament,master_plan,repair_plan

from . import perceptual,continuity,calibration,refinement,governance,learning
from . import video_memory,embedding,vision,residency,benchmark,optimization

def main():
    parser=argparse.ArgumentParser(prog="ace")
    parser.add_argument("--root",type=Path,default=Path(".ace"))
    sub=parser.add_subparsers(dest="cmd",required=True)
    init=sub.add_parser("init"); init.add_argument("spec",type=Path)
    for cmd in ("approve","run","status","cancel","events"):
        s=sub.add_parser(cmd); s.add_argument("project",type=identifier)
        if cmd=="approve": s.add_argument("digest")
    review=sub.add_parser("review"); review.add_argument("project",type=identifier)
    review.add_argument("shot",type=identifier); review.add_argument("reviewer",type=identifier)
    review.add_argument("rating",type=int); review.add_argument("note")
    sub.add_parser("insights")
    plan=sub.add_parser("plan"); plan.add_argument("brief",type=Path)
    revision=sub.add_parser("revision"); revision.add_argument("old",type=Path); revision.add_argument("new",type=Path)
    def file_arg(command,name):
        command.add_argument(name,type=Path)
    world=sub.add_parser("world"); file_arg(world,"spec")
    edit=sub.add_parser("counterfactual"); file_arg(edit,"spec"); edit.add_argument("new_id"); edit.add_argument("order",nargs="+")
    exp=sub.add_parser("register-experiment"); file_arg(exp,"protocol")
    test=sub.add_parser("qualify-experiment"); file_arg(test,"registration"); file_arg(test,"observations")
    sub.add_parser("genome"); sub.add_parser("operations"); sub.add_parser("dataset")
    routing=sub.add_parser("route"); routing.add_argument("project"); routing.add_argument("shot"); file_arg(routing,"offers")
    grant=sub.add_parser("dataset-grant"); grant.add_argument("project"); grant.add_argument("digest"); grant.add_argument("decision",choices=["allow","revoke"])
    aud=sub.add_parser("audience-record"); aud.add_argument("project"); file_arg(aud,"event")
    report=sub.add_parser("audience-report"); report.add_argument("project")
    d=sub.add_parser("direct"); file_arg(d,"brief")
    c=sub.add_parser("campaign"); file_arg(c,"spec"); file_arg(c,"variants"); c.add_argument("budget",type=int)
    cost=sub.add_parser("cost"); cost.add_argument("watts",type=int); cost.add_argument("seconds",type=int)
    cost.add_argument("cents_kwh",type=int); cost.add_argument("--hardware-cents-hour",type=int,default=0)
    image=sub.add_parser("image-plan"); file_arg(image,"plan")
    image=sub.add_parser("image-run"); file_arg(image,"plan"); image.add_argument("approval")
    sem=sub.add_parser("semantic"); sem.add_argument("project"); sem.add_argument("shot"); sem.add_argument("revision"); sem.add_argument("dimensions",nargs="+",choices=DIMENSIONS)
    f=sub.add_parser("frontier"); file_arg(f,"candidates"); f.add_argument("quality_bp",type=int); f.add_argument("cost_cents",type=int)
    sub.add_parser("hardware")
    bank=sub.add_parser("asset-ingest");file_arg(bank,"record")
    bank=sub.add_parser("asset-show");bank.add_argument("id")
    identity=sub.add_parser("identity-create");file_arg(identity,"record")
    identity=sub.add_parser("identity-show");identity.add_argument("id");identity.add_argument("version",type=int)
    vis=sub.add_parser("asset-signature");vis.add_argument("id")
    ac=sub.add_parser("accept");ac.add_argument("project");ac.add_argument("task");ac.add_argument("reviewer");ac.add_argument("decision",choices=["accept","reject"]);ac.add_argument("note")
    ec=sub.add_parser("economics");ec.add_argument("project")
    costobs=sub.add_parser("record-cost");costobs.add_argument("project");costobs.add_argument("task");costobs.add_argument("attempt");file_arg(costobs,"cost")
    tour=sub.add_parser("tournament");tour.add_argument("parent");tour.add_argument("shot");tour.add_argument("children",nargs="+")
    master=sub.add_parser("master-plan");master.add_argument("parent");master.add_argument("new_id");file_arg(master,"bindings");master.add_argument("budget",type=int)
    repair=sub.add_parser("repair-plan");repair.add_argument("project");repair.add_argument("new_id");repair.add_argument("shot")
    for name in ("perceptual-index","perceptual-search","inference-recommend","inference-revision","refinement-plan","trial-register","training-consent","audience-compare"):
        file_arg(sub.add_parser(name),"record")
    continuity_cmd=sub.add_parser("continuity");continuity_cmd.add_argument("project");continuity_cmd.add_argument("shot")
    cuts=sub.add_parser("continuity-cuts");cuts.add_argument("project")
    measure=sub.add_parser("inference-observe");measure.add_argument("project");measure.add_argument("shot");file_arg(measure,"record")
    for name in ("refinement-crop","refinement-composite"):
        cmd=sub.add_parser(name);file_arg(cmd,"record");cmd.add_argument("approval")
    patch=sub.add_parser("refinement-composite-plan");file_arg(patch,"record");patch.add_argument("patch")
    for name in ("trial-evaluate","trial-status"):
        sub.add_parser(name).add_argument("trial")
    decision=sub.add_parser("trial-decide");decision.add_argument("trial");decision.add_argument("report_sha");decision.add_argument("reviewer");decision.add_argument("decision",choices=["approve","reject"])
    sub.add_parser("training-corpus")
    sub.add_parser("creative-genome")
    patchjob=sub.add_parser("refinement-patch-job");file_arg(patchjob,"registration");file_arg(patchjob,"record")
    for name in ("video-index","video-search","semantic-index","semantic-search","resident-schedule","benchmark-register","active-review","review-queue","optimize"):
        file_arg(sub.add_parser(name),"record")
    for name in ("semantic-continuity","learned-vision"):
        cmd=sub.add_parser(name);cmd.add_argument("project");cmd.add_argument("shot");file_arg(cmd,"record")
    for name in ("worker-inspect","worker-release-plan"):
        sub.add_parser(name)
    sub.add_parser("worker-release").add_argument("approval")
    for name in ("benchmark-run","benchmark-report"):
        cmd=sub.add_parser(name);cmd.add_argument("campaign")
        if name=="benchmark-run":cmd.add_argument("approval")
    ib=sub.add_parser("benchmark-image");file_arg(ib,"plan");ib.add_argument("approval")
    args=parser.parse_args()
    def read(path): return json.loads(path.read_text(encoding="utf-8"))
    def emit(value): print(json.dumps(value,indent=2))
    if args.cmd=="frontier": emit(frontier(read(args.candidates),args.quality_bp,args.cost_cents)); return
    if args.cmd=="direct": emit(director(read(args.brief))); return
    if args.cmd=="campaign": emit(campaign(read(args.spec),read(args.variants),args.budget)); return
    if args.cmd=="cost": emit(cost_estimate(args.watts,args.seconds,args.cents_kwh,args.hardware_cents_hour)); return
    if args.cmd=="image-plan": emit({"plan_sha256":digest(validate_image(read(args.plan)))}); return
    if args.cmd=="world": emit(temporal_graph(validate(read(args.spec)))); return
    if args.cmd=="counterfactual": emit(counterfactual(read(args.spec),args.new_id,args.order)); return
    if args.cmd=="register-experiment": emit(preregister(read(args.protocol))); return
    if args.cmd=="qualify-experiment": emit(qualify(read(args.registration),read(args.observations))); return
    if args.cmd=="plan":
        print(json.dumps(compile_brief(json.loads(args.brief.read_text())),indent=2)); return
    if args.cmd=="revision":
        print(json.dumps(revision_plan(json.loads(args.old.read_text()),json.loads(args.new.read_text())),indent=2)); return
    root=args.root.resolve(); root.mkdir(parents=True,exist_ok=True)
    if args.cmd=="image-run": emit(image_job(root,read(args.plan),args.approval)); return
    if args.cmd=="benchmark-image":emit(benchmark.image_benchmark(root,read(args.plan),args.approval));return
    if args.cmd=="hardware":emit(strategy(host_inventory(root)));return
    ledger=Ledger(root/"ledger.sqlite3")
    if args.cmd in ("worker-inspect","worker-release-plan","worker-release"):
        import os
        from .localgen import Loopback
        origin=os.environ.get("ACE_COMFY_URL","http://127.0.0.1:8188")
        client=Loopback(origin)
        if args.cmd=="worker-inspect":emit(residency.inspect(client))
        elif args.cmd=="worker-release-plan":emit(residency.release_plan(client,origin))
        else:emit(residency.release(root,client,origin,args.approval))
        return
    commands={
        "video-index":lambda:video_memory.index(ledger,root,read(args.record)),
        "video-search":lambda:video_memory.search(ledger,root,read(args.record)),
        "semantic-index":lambda:embedding.index(ledger,root,read(args.record)),
        "semantic-search":lambda:embedding.search(ledger,root,read(args.record)),
        "semantic-continuity":lambda:embedding.temporal(ledger,root,args.project,args.shot,read(args.record)),
        "learned-vision":lambda:vision.report(ledger,root,args.project,args.shot,read(args.record)),
        "resident-schedule":lambda:residency.schedule(ledger,root,read(args.record)),
        "benchmark-register":lambda:benchmark.register(ledger,root,read(args.record)),
        "benchmark-run":lambda:benchmark.execute(ledger,root,args.campaign,args.approval),
        "benchmark-report":lambda:benchmark.summary(ledger,root,args.campaign),
        "active-review":lambda:optimization.priority(ledger,root,read(args.record)),
        "review-queue":lambda:optimization.review_queue(ledger,root,read(args.record)),
        "optimize":lambda:optimization.optimize(ledger,root,read(args.record)),
        "perceptual-index":lambda:perceptual.index(ledger,root,read(args.record)),
        "perceptual-search":lambda:perceptual.search(ledger,root,read(args.record)),
        "continuity":lambda:continuity.inspect(ledger,root,args.project,args.shot),
        "continuity-cuts":lambda:continuity.cut_report(ledger,root,args.project),
        "inference-observe":lambda:calibration.observe(ledger,root,args.project,args.shot,read(args.record)),
        "inference-recommend":lambda:calibration.recommend(ledger,root,read(args.record)),
        "inference-revision":lambda:calibration.revision(ledger,root,read(args.record)),
        "refinement-plan":lambda:refinement.plan(ledger,root,read(args.record)),
        "refinement-crop":lambda:refinement.crop(ledger,root,read(args.record),args.approval),
        "refinement-composite-plan":lambda:refinement.composite_plan(ledger,root,read(args.record),args.patch),
        "refinement-composite":lambda:refinement.composite(ledger,root,read(args.record),args.approval),
        "trial-register":lambda:governance.register(ledger,read(args.record)),
        "trial-evaluate":lambda:governance.evaluate(ledger,root,args.trial),
        "trial-decide":lambda:governance.decide(ledger,root,args.trial,args.report_sha,args.reviewer,args.decision),
        "trial-status":lambda:governance.status(ledger,root,args.trial),
        "training-consent":lambda:learning.consent(ledger,root,read(args.record)),
        "creative-genome":lambda:learning.creative_genome(ledger,root),
        "refinement-patch-job":lambda:refinement.patch_job(ledger,root,read(args.registration),read(args.record)),
        "training-corpus":lambda:learning.corpus(ledger,root),
        "audience-compare":lambda:learning.audience_compare(ledger,root,read(args.record)),
    }
    if args.cmd in commands:emit(commands[args.cmd]());return
    if args.cmd=="asset-ingest":emit(ingest(ledger,root,read(args.record)));return
    if args.cmd=="asset-show":emit(asset(ledger,root,args.id));return
    if args.cmd=="identity-create":emit(identity_version(ledger,root,read(args.record)));return
    if args.cmd=="identity-show":emit(identity_get(ledger,root,args.id,args.version));return
    if args.cmd=="asset-signature":emit(visual_signature(ledger,root,args.id));return
    if args.cmd=="accept":accept(ledger,root,args.project,args.task,args.reviewer,args.decision,args.note);return
    if args.cmd=="economics":emit(economics(ledger,root,args.project));return
    if args.cmd=="record-cost":record_cost(ledger,args.project,args.task,args.attempt,read(args.cost));return
    if args.cmd=="tournament":emit(tournament(ledger,root,args.parent,args.children,args.shot));return
    if args.cmd=="master-plan":emit(master_plan(ledger,root,args.parent,args.new_id,read(args.bindings),args.budget));return
    if args.cmd=="repair-plan":emit(repair_plan(ledger,root,args.project,args.new_id,args.shot));return
    if args.cmd=="init":
        spec=validate(json.loads(args.spec.read_text(encoding="utf-8")))
        print(ledger.create(spec)); return
    if args.cmd=="insights":
        print(json.dumps(insights(ledger),indent=2)); return
    if args.cmd=="genome": emit(genome(ledger)); return
    if args.cmd=="operations": emit(operational_report(ledger)); return
    if args.cmd=="dataset": emit(dataset(ledger,root)); return
    p=args.project
    if args.cmd=="semantic": emit(evaluate(ledger,root,p,args.shot,args.revision,args.dimensions)); return
    if args.cmd=="route":
        project=ledger.project(p); spec=json.loads(project["spec"])
        shot=next(s for s in spec["shots"] if s["id"]==args.shot)
        emit(route(ledger,spec,shot,read(args.offers),project["budget"]-project["spent"])); return
    if args.cmd=="dataset-grant": grant_dataset(ledger,p,args.digest,args.decision=="allow"); return
    if args.cmd=="audience-record": record_audience(ledger,root,p,read(args.event)); return
    if args.cmd=="audience-report": emit(audience_report(ledger,p)); return
    if args.cmd=="review": record(ledger,root,p,args.shot,args.reviewer,args.rating,args.note)
    elif args.cmd=="approve": ledger.approve(p,args.digest)
    elif args.cmd=="cancel": ledger.cancel(p)
    elif args.cmd=="events":
        print(json.dumps([dict(r) for r in ledger.db.execute("SELECT * FROM events WHERE project=? ORDER BY seq",(p,))],indent=2))
    elif args.cmd=="run":
        rows=work(ledger,p,root)
        print(json.dumps(rows,indent=2))
        if any(r["status"]!="done" for r in rows): raise SystemExit(1)
    elif args.cmd=="status": print(json.dumps({"project":ledger.project(p),"tasks":ledger.tasks(p)},indent=2))

if __name__=="__main__": main()
