"""CPU-only cinematic still animation with deterministic time and no downloads."""
from .contracts import contained,file_hash
from .media import run

def render_motion(shot,spec,root,out):
    refs=shot.get("assets",[])
    if len(refs)!=1:raise ValueError("image-motion requires exactly one cleared still")
    asset=next(a for a in spec["assets"] if a["id"]==refs[0])
    path=contained(root,asset["path"])
    if path.suffix.lower() not in (".jpg",".jpeg",".png",".webp") or file_hash(path)!=asset["sha256"]:
        raise ValueError("image-motion reference invalid")
    fmt=spec["format"]; w,h,fps=fmt["width"],fmt["height"],fmt["fps"]
    n=shot["end"]-shot["start"]; denom=max(n-1,1)
    mode=shot.get("motion","push-in")
    # Use an oversized, center-cropped source for smooth subpixel crop movement.
    z={"push-in":f"1.0+0.12*on/{denom}","pull-out":f"1.12-0.12*on/{denom}",
       "pan-left":"1.12","pan-right":"1.12","hold":"1.0"}[mode]
    x={"pan-left":f"(iw-iw/zoom)*(1-on/{denom})","pan-right":f"(iw-iw/zoom)*on/{denom}"}.get(mode,"iw/2-iw/zoom/2")
    vf=(f"scale={w*2}:{h*2}:force_original_aspect_ratio=increase,crop={w*2}:{h*2},"
        f"zoompan=z='{z}':x='{x}':y='ih/2-ih/zoom/2':d={n}:s={w}x{h}:fps={fps},setsar=1")
    run(["ffmpeg","-y","-v","error","-i",path,"-vf",vf,"-frames:v",n,"-an","-c:v","libx264","-threads","1","-pix_fmt","yuv420p",out])
