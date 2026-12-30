"""Bounded local visual retrieval. Near matches are suggestions, never cache hits."""
from __future__ import annotations
import json
from .assets import asset
from .contracts import canonical, contained, digest, file_hash, identifier, integer, keys, string
from .media import run

VERSION="ace-perceptual-v1"
SCHEMA="""
CREATE TABLE IF NOT EXISTS perceptual_index(
 asset TEXT PRIMARY KEY, asset_sha TEXT NOT NULL, scope TEXT NOT NULL,
 descriptor TEXT NOT NULL, descriptor_sha TEXT NOT NULL, tags TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS perceptual_scope ON perceptual_index(scope);
"""

def descriptor(pixels):
    """32x32 RGB, horizontal and vertical gradient hashes plus color histogram."""
    if len(pixels)!=32*32*3: raise ValueError("expected RGB32")
    l=[(54*pixels[i]+183*pixels[i+1]+19*pixels[i+2])//256 for i in range(0,len(pixels),3)]
    small=[sum(l[(y*4+dy)*32+x*4+dx] for dy in range(4) for dx in range(4))//16
           for y in range(8) for x in range(8)]
    bits=[small[y*8+x]>small[y*8+x+1] for y in range(8) for x in range(7)]
    bits += [small[y*8+x]>small[(y+1)*8+x] for y in range(7) for x in range(8)]
    h=sum(int(v)<<i for i,v in enumerate(bits))
    bins=[0]*24
    for i,v in enumerate(pixels):bins[i%3*8+v//32]+=1
    return {"gradient":format(h,"028x"),"hist":bins,"mean":sum(l)//1024}

def distance(a,b):
    grad=(int(a["gradient"],16)^int(b["gradient"],16)).bit_count()
    hist=sum(abs(x-y) for x,y in zip(a["hist"],b["hist"]))
    # Integer distance in basis points; bound: gradient 112, histogram 6144.
    return (5500*grad//112+3500*hist//6144+1000*abs(a["mean"]-b["mean"])//255)

def describe(path):
    before=file_hash(path)
    raw=run(["ffmpeg","-v","error","-threads","1","-i",path,"-vf","scale=32:32",
             "-frames:v","1","-pix_fmt","rgb24","-threads","1","-f","rawvideo","-"])
    if file_hash(path)!=before:raise ValueError("file changed during indexing")
    return descriptor(raw)

def install(ledger):ledger.db.executescript(SCHEMA)

def index(ledger,root,record):
    install(ledger);keys(record,("asset","scope","tags"))
    scope=identifier(record["scope"]); a=asset(ledger,root,record["asset"])
    if a["media_type"]!="image":raise ValueError("image index only")
    tags=record["tags"]
    if not isinstance(tags,list) or len(tags)>32:raise ValueError("tag count")
    tags=sorted(set(string(t,100).strip().casefold() for t in tags))
    d=describe(contained(root,a["path"]))
    if asset(ledger,root,a["id"])["sha256"]!=a["sha256"]:raise ValueError("asset changed")
    body={"version":VERSION,"asset":a["sha256"],"scope":scope,"tags":tags,"features":d}
    with ledger.tx():
        old=ledger.db.execute("SELECT descriptor_sha FROM perceptual_index WHERE asset=?",(a["id"],)).fetchone()
        if old and old[0]!=digest(body):raise ValueError("index record immutable; use separate asset ID")
        ledger.db.execute("INSERT OR IGNORE INTO perceptual_index VALUES(?,?,?,?,?,?)",
                          (a["id"],a["sha256"],scope,canonical(body),digest(body),canonical(tags)))
    return body

def checked(ledger,root,row,verify=True):
    body=json.loads(row["descriptor"])
    if (digest(body)!=row["descriptor_sha"] or body["version"]!=VERSION or
        body["asset"]!=row["asset_sha"] or body["scope"]!=row["scope"] or
        body["tags"]!=json.loads(row["tags"])):raise ValueError("index integrity")
    if verify:
        a=asset(ledger,root,row["asset"])
        if a["sha256"]!=body["asset"]:raise ValueError("indexed asset changed")
    return body

def search(ledger,root,record):
    install(ledger);keys(record,("asset","scope","max_distance_bp","limit"),("required_tags",))
    scope=identifier(record["scope"]);limit=integer(record["limit"],1,100)
    threshold=integer(record["max_distance_bp"],0,10000)
    tags=record.get("required_tags",[])
    if not isinstance(tags,list) or len(tags)>32:raise ValueError("required tags")
    required={string(t,100).strip().casefold() for t in tags}
    query=ledger.db.execute("SELECT * FROM perceptual_index WHERE asset=? AND scope=?",(record["asset"],scope)).fetchone()
    if not query:raise ValueError("query must be explicitly indexed in scope")
    q=checked(ledger,root,query)
    candidates=[]; skipped=0
    # Bound CPU and filesystem work; a truncated scan is never called exhaustive.
    rows=ledger.db.execute("SELECT * FROM perceptual_index WHERE scope=? ORDER BY asset LIMIT 10001",(scope,)).fetchall()
    for row in rows[:10000]:
        if row["asset"]==record["asset"]:continue
        try:
            b=checked(ledger,root,row,False)
            if not required.issubset(b["tags"]):continue
            d=distance(q["features"],b["features"])
            if d>threshold:continue
            checked(ledger,root,row)
        except (ValueError,OSError,KeyError):skipped+=1;continue
        candidates.append({"id":row["asset"],"sha256":b["asset"],"distance_bp":d,
                           "exact_bytes":b["asset"]==q["asset"],"tags":b["tags"]})
    return {"scope":scope,"query":q["asset"],"matches":sorted(candidates,key=lambda c:(c["distance_bp"],c["id"]))[:limit],
            "truncated":len(rows)>10000,"invalid_skipped":skipped,"automatic_reuse":False,
            "semantics":"gradient/color similarity and operator tags; not learned embeddings"}
