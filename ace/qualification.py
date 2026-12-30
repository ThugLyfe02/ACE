"""Quality/cost frontier; never treats synthetic or proxy scores as production."""
from __future__ import annotations
from .contracts import digest,identifier,integer,keys,validate

def frontier(candidates,minimum_quality_bp,maximum_cost):
    integer(minimum_quality_bp,0,10000); integer(maximum_cost,0,100_000_000)
    if not isinstance(candidates,list) or len(candidates)>200:raise ValueError("candidate count")
    accepted=[]; rejected=[]; seen=set()
    for c in candidates:
        keys(c,("id","provider","quality_bp","cost_cents","latency_ms","reviewed_takes","qualification","evidence"))
        i=identifier(c["id"])
        if i in seen: raise ValueError("duplicate candidate")
        seen.add(i)
        from .localgen import sha
        sha(c["evidence"])
        for k,hi in (("quality_bp",10000),("cost_cents",100_000_000),("latency_ms",10**9),("reviewed_takes",10**6)):integer(c[k],0,hi)
        reason=None
        if c["provider"] in ("animatic","image-motion"):reason="not generative"
        elif c["qualification"]!="operator-qualified" or c["reviewed_takes"]<10:reason="insufficient qualified evidence"
        elif c["quality_bp"]<minimum_quality_bp:reason="quality floor"
        elif c["cost_cents"]>maximum_cost:reason="cost ceiling"
        if reason:rejected.append({"id":i,"reason":reason})
        else:accepted.append(c)
    def dominates(a,b):
        return (a["quality_bp"]>=b["quality_bp"] and a["cost_cents"]<=b["cost_cents"] and a["latency_ms"]<=b["latency_ms"]
                and (a["quality_bp"]>b["quality_bp"] or a["cost_cents"]<b["cost_cents"] or a["latency_ms"]<b["latency_ms"]))
    result=[a for a in accepted if not any(dominates(b,a) for b in accepted if b is not a)]
    return {"frontier":sorted(result,key=lambda x:(x["cost_cents"],-x["quality_bp"],x["latency_ms"],x["id"])),
            "rejected":rejected,"input_sha256":digest(candidates),"automatic_admission":False,
            "provenance":"operator-supplied qualification; independent evidence verification required"}
