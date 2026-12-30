"""Bounded temporal perceptual retrieval for cleared video assets."""
from __future__ import annotations
import json
from fractions import Fraction
from .assets import asset
from .contracts import canonical,contained,digest,file_hash,identifier,integer,keys
from .media import run
from .perceptual import descriptor,distance

SCHEMA="""
CREATE TABLE IF NOT EXISTS video_memory(
 asset TEXT PRIMARY KEY, scope TEXT NOT NULL, sha TEXT NOT NULL, signature TEXT NOT NULL, signature_sha TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS video_memory_scope ON video_memory(scope);
"""
def install(ledger):ledger.db.executescript(SCHEMA)

def sample(path,count=12,size=32):
    integer(count,2,16);integer(size,32,384)
    before=file_hash(path)
    meta=json.loads(run(["ffprobe","-v","error","-select_streams","v:0","-show_streams","-show_format","-of","json",path]))
    stream=meta["streams"][0]
    try:duration=Fraction(stream.get("duration",meta["format"]["duration"]))
    except (KeyError,ValueError,ZeroDivisionError):raise ValueError("finite video duration required")
    if not 0<duration<=3600:raise ValueError("duration bound")
    # Uniform presentation-time sampling; bounded output, no all-frame retention.
    rate=Fraction(count,1)/duration
    raw=run(["ffmpeg","-v","error","-threads","1","-i",path,"-vf",
             f"fps={rate.numerator}/{rate.denominator},scale={size}:{size}",
             "-frames:v",count,"-pix_fmt","rgb24","-threads","1","-f","rawvideo","-"])
    n=size*size*3
    if len(raw)%n or not 1<=len(raw)//n<=count or file_hash(path)!=before:raise ValueError("invalid or changed sample")
    return {"duration_ms":round(duration*1000),"sha":before,"frames":[raw[i:i+n] for i in range(0,len(raw),n)]}

def signature(path):
    data=sample(path)
    return {"version":"video-memory-v1","duration_ms":data["duration_ms"],"sha":data["sha"],
            "frames":[descriptor(x) for x in data["frames"]]}

def compare(a,b):
    """Monotonic dynamic time warping, normalized by actual path length."""
    aa,bb=a["frames"],b["frames"];n,m=len(aa),len(bb)
    if not 1<=n<=16 or not 1<=m<=16:raise ValueError("signature length")
    dp={(0,0):(0,0)}
    for i in range(1,n+1):
        for j in range(1,m+1):
            options=[dp[k] for k in ((i-1,j),(i,j-1),(i-1,j-1)) if k in dp]
            cost,count=min(options,key=lambda x:(x[0],x[1]))
            dp[i,j]=(cost+distance(aa[i-1],bb[j-1]),count+1)
    cost,count=dp[n,m];dur=abs(a["duration_ms"]-b["duration_ms"])*10000//max(a["duration_ms"],b["duration_ms"],1)
    return {"visual_distance_bp":cost//count,"duration_delta_bp":dur,"aligned_samples":count}

def index(ledger,root,record):
    install(ledger);keys(record,("asset","scope"))
    a=asset(ledger,root,record["asset"]);scope=identifier(record["scope"])
    if a["media_type"]!="video":raise ValueError("video required")
    sig=signature(contained(root,a["path"]))
    if sig["sha"]!=a["sha256"]:raise ValueError("asset changed")
    body={"scope":scope,"signature":sig}
    with ledger.tx():
        old=ledger.db.execute("SELECT signature_sha FROM video_memory WHERE asset=?",(a["id"],)).fetchone()
        if old and old[0]!=digest(body):raise ValueError("immutable index")
        ledger.db.execute("INSERT OR IGNORE INTO video_memory VALUES(?,?,?,?,?)",(a["id"],scope,a["sha256"],canonical(body),digest(body)))
    return body

def checked(ledger,root,row,verify=True):
    b=json.loads(row["signature"])
    if digest(b)!=row["signature_sha"] or b["scope"]!=row["scope"] or b["signature"]["sha"]!=row["sha"]:raise ValueError("signature changed")
    if verify and asset(ledger,root,row["asset"])["sha256"]!=row["sha"]:raise ValueError("asset changed")
    return b["signature"]

def search(ledger,root,record):
    install(ledger);keys(record,("asset","scope","max_distance_bp","max_duration_delta_bp","limit"))
    scope=identifier(record["scope"]);maxd=integer(record["max_distance_bp"],0,10000)
    maxdur=integer(record["max_duration_delta_bp"],0,10000);limit=integer(record["limit"],1,100)
    q=ledger.db.execute("SELECT * FROM video_memory WHERE asset=? AND scope=?",(record["asset"],scope)).fetchone()
    if not q:raise ValueError("indexed query in scope required")
    a=checked(ledger,root,q);results=[];skipped=0
    rows=ledger.db.execute("SELECT * FROM video_memory WHERE scope=? ORDER BY asset LIMIT 2001",(scope,)).fetchall()
    for row in rows[:2000]:
        if row["asset"]==record["asset"]:continue
        try:
            b=checked(ledger,root,row,False);score=compare(a,b)
            if score["visual_distance_bp"]>maxd or score["duration_delta_bp"]>maxdur:continue
            checked(ledger,root,row)
            results.append(dict(score,asset=row["asset"],sha256=row["sha"],exact_bytes=row["sha"]==q["sha"]))
        except (OSError,ValueError,KeyError):skipped+=1
    return {"matches":sorted(results,key=lambda x:(x["visual_distance_bp"],x["duration_delta_bp"],x["asset"]))[:limit],
            "scope":scope,"invalid_skipped":skipped,"truncated":len(rows)>2000,"automatic_reuse":False,
            "limitation":"sampled visual similarity; short insertions, edits and semantics may be missed"}
