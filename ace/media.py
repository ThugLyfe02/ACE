"""Real ffmpeg render and verification, isolated optional MAGI processes."""
from __future__ import annotations
import json
import os
import subprocess
import signal
import sys
from fractions import Fraction
from pathlib import Path
from .contracts import file_hash, contained

def run(args, timeout=1200, cwd=None, env=None):
    command=[str(a) for a in args]
    with subprocess.Popen(command,stdout=subprocess.PIPE,stderr=subprocess.PIPE,cwd=cwd,env=env,
                          start_new_session=os.name=="posix") as process:
        try:
            stdout,stderr=process.communicate(timeout=timeout)
        except BaseException:
            if os.name=="posix":
                try: os.killpg(process.pid,signal.SIGKILL)
                except ProcessLookupError: pass
            else: process.kill()
            process.wait()
            raise
        if process.returncode: raise subprocess.CalledProcessError(process.returncode,command,stdout,stderr)
        return stdout

VALIDATION_VERSION="strict-decode-v2"

def probe(path, fmt, frames):
    """Header and actual strict decoder frame count in one decode pass."""
    path=Path(path)
    if not path.is_file() or not path.stat().st_size: raise ValueError("missing media")
    before=file_hash(path)
    data=json.loads(run(["ffprobe","-v","error","-show_streams","-of","json",path]))
    videos=[s for s in data["streams"] if s["codec_type"]=="video"]
    if len(videos)!=1: raise ValueError("expected exactly one video stream")
    v=videos[0]
    actual=(v["width"],v["height"],Fraction(v["avg_frame_rate"]))
    expected=(fmt["width"],fmt["height"],Fraction(fmt["fps"]))
    if actual!=expected: raise ValueError(f"format mismatch {actual} != {expected}")
    if any(s["codec_type"]=="audio" for s in data["streams"]): raise ValueError("silent workflow only")
    progress=run(["ffmpeg","-v","error","-xerror","-threads","1","-i",path,"-map","0:v:0",
                  "-fps_mode","passthrough","-nostats","-progress","pipe:1","-f","null","-"]).decode()
    counts=[int(line.split("=",1)[1]) for line in progress.splitlines() if line.startswith("frame=")]
    if not counts or counts[-1]!=frames or "progress=end" not in progress:
        raise ValueError(f"decoded frame count mismatch: {counts[-1] if counts else None} != {frames}")
    if before!=file_hash(path): raise ValueError("media changed during decode")
    return {"path":str(path.resolve()),"sha256":before,"frames":frames,"width":actual[0],"height":actual[1],
            "fps":fmt["fps"],"codec":v["codec_name"],"validation":VALIDATION_VERSION}

def checked_evidence(result,root,fmt,frames):
    """Reuse strict full-decode evidence only after checking the exact bytes."""
    path=verified(result,root)
    if result.get("validation")==VALIDATION_VERSION and all(result.get(k)==v for k,v in
        (("frames",frames),("width",fmt["width"]),("height",fmt["height"]),("fps",fmt["fps"]))):
        return {k:result[k] for k in ("path","sha256","frames","width","height","fps","codec","validation")}
    return probe(path,fmt,frames)

def verified(result,root):
    path=contained(root,result["path"])
    if not path.is_file() or file_hash(path)!=result["sha256"]: raise ValueError("artifact changed")
    return path

def render_animatic(shot,fmt,out):
    # Deliberately synthetic, silent motion proxy; not an AI model output.
    import hashlib
    key=hashlib.sha256((shot["look"]+str(shot.get("seed",42))).encode()).hexdigest()
    color="0x"+key[:6]
    n=shot["end"]-shot["start"]; w=fmt["width"]; h=fmt["height"]; fps=fmt["fps"]
    source=f"color=c={color}:s={w}x{h}:r={fps}"
    # A moving geometric marker makes frame timing visible without an AI model.
    filt=f"drawgrid=w={max(16,w//12)}:h={max(16,h//12)}:t=1:c=white@0.22,drawbox=x={w//5}:y={h//3}:w={w*3//5}:h={h//3}:color=black@0.35:t=fill"
    run(["ffmpeg","-y","-v","error","-f","lavfi","-i",source,"-f","lavfi","-i",f"color=c=white:s={max(2,w//20//2*2)}x{max(2,h//20//2*2)}:r={fps}","-filter_complex_threads","1","-filter_complex",f"[0:v]{filt}[base];[base][1:v]overlay=x=\'main_w*0.15+main_w*0.65*n/{max(1,n-1)}\':y=main_h*0.48", "-frames:v",n,"-an","-c:v","libx264","-threads","1","-pix_fmt","yuv420p",out])

def render_magi(shot,spec,root,out):
    provider=shot["provider"]
    # The operator explicitly provisions an upstream checkout and approves its terms.
    if os.getenv("ACE_ENABLE_MAGI")!="1": raise RuntimeError("MAGI disabled")
    if os.getenv("ACE_MAGI_LICENSE_ACCEPTED")!="1": raise RuntimeError("MAGI licensing approval required")
    if provider=="magi2" and os.getenv("ACE_MAGI_USE") not in ("noncommercial","commercial-authorized"):
        raise RuntimeError("declare noncommercial use or obtained commercial authorization")
    env_name="ACE_MAGI2_REPO" if provider=="magi2" else "ACE_MAGI_PREVIEW_REPO"
    if not os.getenv(env_name): raise RuntimeError(f"{env_name} missing")
    repo=Path(os.environ[env_name]).resolve()
    entry=repo/"inference/pipeline/entry.py"
    if not entry.is_file(): raise RuntimeError("missing upstream entrypoint")
    expected=os.getenv(env_name+"_REVISION")
    if not expected or len(expected)!=40: raise RuntimeError("pinned upstream revision required")
    actual=run(["git","rev-parse","HEAD"],cwd=repo).decode().strip()
    if actual!=expected or run(["git","status","--porcelain","--untracked-files=no"],cwd=repo).strip():
        raise RuntimeError("upstream checkout differs from pinned clean revision")
    fmt=spec["format"]; seconds=(shot["end"]-shot["start"])/fmt["fps"]
    if provider=="magi2-preview" and seconds!=10: raise ValueError("preview supports 10 seconds only")
    if provider=="magi2" and not (seconds.is_integer() and 1<=seconds<=30): raise ValueError("ACE limits MAGI clips to 1–30 seconds")
    if len(shot.get("assets",[]))>1: raise ValueError("first release supports one image reference")
    raw=out.parent/"raw"; raw.mkdir()
    prompt=out.parent/"prompt.txt"; prompt.write_text(shot["prompt"]+"\nLook: "+shot["look"]+"\nCamera: "+shot["camera"],encoding="utf-8")
    args=[sys.executable,"-m","torch.distributed.run","--standalone","--nproc_per_node=8",entry,"--prompt-file",prompt,"--seed",shot.get("seed",42),"--output",raw]
    if provider=="magi2":
        args+=["--seconds",str(int(seconds) if seconds.is_integer() else seconds),"--aspect-ratio",shot.get("aspect","16:9"),"--resolution","540p","--fps","25","--no-enhance"]
    if shot.get("assets"):
        a=next(x for x in spec["assets"] if x["id"]==shot["assets"][0])
        ref=contained(root,a["path"])
        if ref.suffix.lower() not in (".png",".jpg",".jpeg",".webp"): raise ValueError("only image references supported")
        args+=["--image",ref]
    from .resources import local_gpu_slot
    with local_gpu_slot(root,provider) as devices:
        worker_env=dict(os.environ,CUDA_VISIBLE_DEVICES=",".join(map(str,devices)))
        run(args,timeout=3300,cwd=repo,env=worker_env)
    choices=list(raw.rglob("*.mp4"))
    if len(choices)!=1: raise ValueError("expected exactly one upstream clip")
    # Normalize timeline format and strip generated audio. Never pad a short take.
    w,h,fps=fmt["width"],fmt["height"],fmt["fps"]
    filters=f"fps={fps},scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1"
    run(["ffmpeg","-y","-v","error","-i",choices[0],"-vf",filters,"-frames:v",shot["end"]-shot["start"],"-an","-c:v","libx264","-threads","1","-pix_fmt","yuv420p",out])

def boundary(a,b,fmt,left,right):
    # Grounded first/last-frame color difference; not identity or semantic review.
    def pixels(path,index):
        return run(["ffmpeg","-v","error","-i",path,"-vf",f"select=eq(n\\,{index}),scale=32:32","-frames:v","1","-pix_fmt","rgb24","-f","rawvideo","-"])
    x,y=pixels(a,left["end"]-left["start"]-1),pixels(b,0)
    if len(x)!=3072 or len(y)!=3072: raise ValueError("missing boundary frame")
    return boundary_pixels(x,y,left,right)

def boundary_pixels(x,y,left,right):
    if len(x)!=3072 or len(y)!=3072: raise ValueError("missing boundary frame")
    diff=sum(abs(i-j) for i,j in zip(x,y))/(len(x)*255)
    if right.get("transition")=="match" and diff>0.25: raise ValueError(f"match cut color-distance {diff:.3f} exceeds 0.25")
    return {"normalized_rgb_distance":round(diff,6),"left_frame":left["end"]-1,"right_frame":right["start"],"semantic_review":"not performed"}

def assemble(paths,fmt,out):
    # Use explicit inputs, no unsafe concat file path escaping.
    args=["ffmpeg","-y","-v","error"]
    for p in paths: args+=["-i",p]
    if len(paths)>1:
        args+=["-filter_complex","".join(f"[{i}:v]" for i in range(len(paths)))+f"concat=n={len(paths)}:v=1:a=0[v]","-map","[v]"]
    else: args+=["-map","0:v:0"]
    args+=["-an","-c:v","libx264","-threads","1","-pix_fmt","yuv420p","-r",fmt["fps"],out]
    run(args)
