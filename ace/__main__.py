import argparse
import json
from pathlib import Path
from .contracts import identifier,validate
from .store import Ledger
from .engine import work
from .feedback import record, insights
from .planner import compile_brief, revision_plan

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
    args=parser.parse_args()
    if args.cmd=="plan":
        print(json.dumps(compile_brief(json.loads(args.brief.read_text())),indent=2)); return
    if args.cmd=="revision":
        print(json.dumps(revision_plan(json.loads(args.old.read_text()),json.loads(args.new.read_text())),indent=2)); return
    root=args.root.resolve(); root.mkdir(parents=True,exist_ok=True)
    ledger=Ledger(root/"ledger.sqlite3")
    if args.cmd=="init":
        spec=validate(json.loads(args.spec.read_text(encoding="utf-8")))
        print(ledger.create(spec)); return
    if args.cmd=="insights":
        print(json.dumps(insights(ledger),indent=2)); return
    p=args.project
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
