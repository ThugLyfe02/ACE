"""Host inventory and no-rental admission recommendations."""
from __future__ import annotations
import os
import hashlib
import uuid
import platform
import shutil
from pathlib import Path
from .media import run

def inventory(root):
    system=platform.system(); arch=platform.machine()
    try: cpus=len(os.sched_getaffinity(0))
    except AttributeError: cpus=os.cpu_count() or 1
    if system=="Darwin":
        try: ram=int(run(["sysctl","-n","hw.memsize"]).strip())
        except Exception: ram=None
    else:
        try: ram=os.sysconf("SC_PHYS_PAGES")*os.sysconf("SC_PAGE_SIZE")
        except (ValueError,OSError,AttributeError): ram=None
    if system=="Linux":
        try:
            raw=Path("/sys/fs/cgroup/memory.max").read_text().strip()
            if raw!="max": ram=min(ram,int(raw)) if ram else int(raw)
        except (ValueError,OSError): pass
    devices=[]
    if shutil.which("nvidia-smi"):
        try:
            from .resources import inventory as nvidia
            devices=nvidia()
            import csv
            raw=run(["nvidia-smi","--query-gpu=index,uuid,name","--format=csv,noheader,nounits"],timeout=15).decode()
            info={int(i.strip()):{"uuid":u.strip(),"name":n.strip()} for i,u,n in csv.reader(raw.splitlines())}
            for device in devices:device.update(info.get(device["index"],{}))
        except Exception: pass
    return {"host_id":hashlib.sha256(str(uuid.getnode()).encode()).hexdigest(),"os":system,"architecture":arch,"cpu_threads":cpus,"memory_mib":ram//2**20 if ram else None,
            "disk_free_mib":shutil.disk_usage(root).free//2**20,"nvidia":devices,
            "apple_unified_memory":system=="Darwin" and arch=="arm64"}

def strategy(host):
    """Conservative recommendations, not automatic installs or model qualification."""
    gpus=host["nvidia"]; total=max((g["total_mib"] for g in gpus),default=0)
    free=max((g["free_mib"] for g in gpus),default=0)
    memory=host["memory_mib"]; lanes=[{"mode":"cpu-animatic","status":"available","purpose":"storyboard, continuity, final assembly"},{"mode":"image-motion","status":"available","purpose":"animate cleared stills on CPU"}]
    if total>=15000 and free>=14000:
        lanes.append({"mode":"comfy-zimage","status":"benchmark-candidate","purpose":"draft keyframes; test quantization/offload"})
    if total>=22800 and free>=20000:
        lanes.append({"mode":"comfy-wan","status":"benchmark-candidate","purpose":"short clips using 5B model"})
    if host["apple_unified_memory"] and memory and memory>=16000:
        lanes.append({"mode":"local-apple-comfy","status":"experimental","purpose":"test supported MPS image workflows; unified memory is not dedicated VRAM"})
    if total and total<15000:
        lanes.append({"mode":"local-quantized-offload","status":"experimental","purpose":"small/quantized stills; test on actual hardware"})
    return {"host":host,"lanes":lanes,"rental":False,"automatic_download":False,
            "advice":"Use existing hardware. Benchmark real seconds, memory, quality and energy per accepted asset before promotion.",
            "limitations":"No inference or capacity guarantee. Non-NVIDIA discrete accelerators require operator verification."}
