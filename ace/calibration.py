"""Measured local inference profiles and fail-closed no-rental recommendations.

Memory observations are operator-supplied measurements, not process telemetry.
The actual render duration, provider, approved plan and artifact are ledger-bound.
"""
from __future__ import annotations
import json
from .contracts import canonical,contained,digest,file_hash,identifier,integer,keys,string
from .localgen import LOCAL_VIDEO
from .media import verified
from .production import accepted
from .hardware import inventory

SCHEMA="""
CREATE TABLE IF NOT EXISTS calibration(
 project TEXT NOT NULL, task TEXT NOT NULL, attempt TEXT NOT NULL,
 profile_sha TEXT NOT NULL, host_sha TEXT NOT NULL, record TEXT NOT NULL, record_sha TEXT NOT NULL,
 PRIMARY KEY(project,task,attempt));
CREATE INDEX IF NOT EXISTS calibration_profile ON calibration(profile_sha,host_sha);
"""

def install(ledger):ledger.db.executescript(SCHEMA)

def host_key(host):
    # Free memory and disk vary over time; name and capacity are stable.
    return digest({"host_id":host.get("host_id"),"os":host["os"],"architecture":host["architecture"],"cpu_threads":host["cpu_threads"],
                   "memory_mib":host["memory_mib"],"apple_unified_memory":host["apple_unified_memory"],
                   "gpus":[{k:g.get(k) for k in ("name","total_mib","uuid")} for g in host["nvidia"]]})

def shot_for(ledger,p,i):
    project=ledger.project(p)
    if project["cancelled"] or project["approved"]!=project["spec_hash"]:raise ValueError("active approval required")
    spec=json.loads(project["spec"]);s=next((s for s in spec["shots"] if s["id"]==i),None)
    if not s or s["provider"] not in LOCAL_VIDEO:raise ValueError("local generative shot required")
    return project,s,spec

def observe(ledger,root,p,i,record,host=None):
    install(ledger)
    keys(record,("attempt","device","precision","steps","peak_mib","peak_ram_mib","energy_mwh","basis"),
         ("notes",))
    string(record["attempt"],128)
    if record["device"] not in ("cuda","mps","cpu"):raise ValueError("device")
    if record["precision"] not in ("fp32","bf16","fp16","fp8","int8","int4","mixed"):raise ValueError("precision")
    for k,lo,hi in (("steps",1,1000),("peak_mib",0,10**7),("peak_ram_mib",1,10**7),("energy_mwh",0,10**9)):integer(record[k],lo,hi)
    if record["basis"] not in ("operator-metered","operator-estimated"):raise ValueError("measurement basis")
    if "notes" in record:string(record["notes"],1000)
    project,s,spec=shot_for(ledger,p,i)
    # Pin the actual profile at observation time, not an arbitrary offer.
    if not contained(root,s["profile"]["path"]).is_file() or file_hash(contained(root,s["profile"]["path"]))!=s["profile"]["sha256"]:raise ValueError("profile changed")
    task="render:"+i
    e=ledger.db.execute("SELECT * FROM executions WHERE project=? AND task=? AND attempt=?",(p,task,record["attempt"])).fetchone()
    if not e or e["status"]!="done" or e["provider"]!=s["provider"]:raise ValueError("successful observed attempt required")
    ev=ledger.evidence(p,"inspect:"+i);verified(ev,root)
    if e["artifact"]!=ev["sha256"]:raise ValueError("attempt artifact mismatch")
    host=inventory(root) if host is None else host
    if record["device"]=="cuda" and (not host["nvidia"] or record["peak_mib"]>max(g["total_mib"] for g in host["nvidia"])):raise ValueError("CUDA measurement incompatible")
    if record["device"]=="mps" and not host["apple_unified_memory"]:raise ValueError("MPS unavailable")
    if record["device"]=="cpu" and record["peak_mib"]:raise ValueError("CPU cannot claim GPU memory")
    if host["memory_mib"] and record["peak_ram_mib"]>host["memory_mib"]:raise ValueError("RAM measurement incompatible")
    body={"record":record,"artifact":ev["sha256"],"provider":s["provider"],"elapsed_ms":e["elapsed_ms"],
          "spec_sha":project["spec_hash"],"profile_sha":s["profile"]["sha256"],"host_sha":host_key(host),
          "format":spec["format"],"shot_frames":s["end"]-s["start"]}
    with ledger.tx():
        ledger.db.execute("INSERT INTO calibration VALUES(?,?,?,?,?,?,?)",
            (p,task,record["attempt"],body["profile_sha"],body["host_sha"],canonical(body),digest(body)))
    return body

def measurements(ledger,root,host):
    install(ledger)
    rows=ledger.db.execute("SELECT * FROM calibration WHERE host_sha=? ORDER BY project,task,attempt",(host_key(host),)).fetchall()
    for r in rows:
        try:
            b=json.loads(r["record"])
            if digest(b)!=r["record_sha"] or b["profile_sha"]!=r["profile_sha"] or b["host_sha"]!=r["host_sha"]:continue
            i=r["task"].split(":",1)[1];p,s,spec=shot_for(ledger,r["project"],i)
            if p["spec_hash"]!=b["spec_sha"] or s["profile"]["sha256"]!=b["profile_sha"]:continue
            if file_hash(contained(root,s["profile"]["path"]))!=b["profile_sha"]:continue
            ev=ledger.evidence(r["project"],"inspect:"+i);verified(ev,root)
            if ev["sha256"]!=b["artifact"]:continue
            if b["record"]["basis"]!="operator-metered" or not accepted(ledger,r["project"],"inspect:"+i,ev["sha256"]):continue
            yield b
        except (ValueError,OSError,RuntimeError,KeyError):continue

def recommend(ledger,root,request,host=None):
    keys(request,("width","height","fps","frames","max_energy_mwh","max_elapsed_ms"))
    for k,hi in (("width",4096),("height",4096),("fps",60),("frames",21600),("max_energy_mwh",10**9),("max_elapsed_ms",10**9)):integer(request[k],1,hi)
    host=inventory(root) if host is None else host
    groups={}
    for b in measurements(ledger,root,host):
        f=b["format"];r=b["record"]
        # Exact delivery workload; neither precision nor step count is extrapolated.
        if any(f[k]!=request[k] for k in ("width","height","fps")) or b["shot_frames"]!=request["frames"]:continue
        key=(b["profile_sha"],r["device"],r["precision"],r["steps"])
        groups.setdefault(key,{})[b["artifact"]]=b
    results=[]
    for (profile,device,precision,steps),by_sha in groups.items():
        bs=list(by_sha.values());rs=[b["record"] for b in bs]
        mem=max(r["peak_mib"] for r in rs); ram=max(r["peak_ram_mib"] for r in rs)
        energy=max(r["energy_mwh"] for r in rs); latency=max(b["elapsed_ms"] for b in bs)
        avail=max((g["free_mib"] for g in host["nvidia"]),default=0)
        reasons=[]
        if len(bs)<3:reasons.append("requires 3 distinct accepted measured artifacts")
        if not host["memory_mib"] or ram*125>host["memory_mib"]*100:reasons.append("RAM headroom")
        if device=="cuda" and mem*125>avail*100:reasons.append("GPU headroom")
        if device=="mps" and (not host["apple_unified_memory"] or (ram+mem)*125>(host["memory_mib"] or 0)*100):reasons.append("unified memory headroom")
        if energy>request["max_energy_mwh"]:reasons.append("energy limit")
        if latency>request["max_elapsed_ms"]:reasons.append("latency limit")
        results.append({"profile_sha":profile,"device":device,"precision":precision,"steps":steps,"distinct_artifacts":len(bs),
                        "max_elapsed_ms":latency,"max_energy_mwh":energy,"max_peak_mib":mem,"max_peak_ram_mib":ram,
                        "candidate":not reasons,"reasons":reasons})
    return {"host_sha":host_key(host),"results":sorted(results,key=lambda x:(not x["candidate"],x["max_energy_mwh"],x["max_elapsed_ms"],x["profile_sha"])),
            "rental":False,"automatic_switch":False,"scope":"same host/workload, accepted successes only; operator measurements, no guarantee"}

def revision(ledger,root,record,host=None):
    """Convert a qualified same-provider profile choice into a new approval proposal."""
    import copy
    from .contracts import validate
    from .localgen import load_profile
    keys(record,("project","shot","new_id","profile","max_energy_mwh","max_elapsed_ms"))
    identifier(record["new_id"])
    project,s,spec=shot_for(ledger,record["project"],record["shot"])
    if record["new_id"]==spec["id"]:raise ValueError("new project ID required")
    keys(record["profile"],("path","sha256"))
    if s["provider"]=="lightx2v-wan":
        from .lightworker import validated_profile
        validated_profile(root,record["profile"])
    else:
        load_profile(root,record["profile"],s["provider"])
    fmt=spec["format"]
    req={k:fmt[k] for k in ("width","height","fps")}
    req.update(frames=s["end"]-s["start"],max_energy_mwh=record["max_energy_mwh"],max_elapsed_ms=record["max_elapsed_ms"])
    result=recommend(ledger,root,req,host)
    if not any(r["profile_sha"]==record["profile"]["sha256"] and r["candidate"] for r in result["results"]):
        raise ValueError("profile not qualified on current host and workload")
    new=copy.deepcopy(spec);new.update(id=record["new_id"],parent=spec["id"])
    next(x for x in new["shots"] if x["id"]==s["id"])["profile"]=record["profile"]
    validate(new)
    return {"spec":new,"sha256":digest(new),"source_spec":project["spec_hash"],"evidence":result,"requires_approval":True}
