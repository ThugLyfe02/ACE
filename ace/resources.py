"""Fail-closed local GPU admission and process-level exclusive execution."""
from __future__ import annotations
import csv
import os
from contextlib import contextmanager
from .media import run

def inventory():
    query="index,memory.total,memory.free"
    output=run(["nvidia-smi",f"--query-gpu={query}","--format=csv,noheader,nounits"],timeout=15).decode()
    rows=[]
    for row in csv.reader(output.splitlines()):
        if len(row)!=3: raise ValueError("malformed GPU inventory")
        index,total,free=(int(x.strip()) for x in row)
        if index<0 or not 0<=free<=total: raise ValueError("invalid GPU memory")
        rows.append({"index":index,"total_mib":total,"free_mib":free})
    if len({r["index"] for r in rows})!=len(rows): raise ValueError("duplicate GPU index")
    return rows

def admission(provider,rows,visible=None):
    if provider not in ("magi2","magi2-preview"): raise ValueError("not a GPU provider")
    if visible is not None:
        if not visible or len(set(visible))!=len(visible): raise ValueError("invalid visible GPU set")
        rows=[r for r in rows if r["index"] in visible]
    total,free=(230000,225000) if provider=="magi2" else (80000,75000)
    viable=sorted((r for r in rows if r["total_mib"]>=total and r["free_mib"]>=free),key=lambda r:(-r["free_mib"],r["index"]))
    if len(viable)<8: raise RuntimeError("insufficient free GPU resources for documented native inference")
    return [r["index"] for r in viable[:8]]

@contextmanager
def local_gpu_slot(root,provider):
    """POSIX advisory lock shared across projects in one ACE root.
    External GPU processes and independent ACE roots are not controlled."""
    import fcntl
    from pathlib import Path
    root=Path(root)
    with (root/".gpu-worker.lock").open("a") as f:
        try: fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError as exc: raise RuntimeError("local GPU worker already reserved") from exc
        try:
            raw=os.getenv("CUDA_VISIBLE_DEVICES")
            visible=[int(x) for x in raw.split(",")] if raw is not None else None
            yield admission(provider,inventory(),visible)
        finally: fcntl.flock(f,fcntl.LOCK_UN)
