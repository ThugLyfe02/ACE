"""Lossless packet concatenation only for exactly compatible CFR H.264 takes.
Otherwise fall back to the existing re-encode. Strict decode is never skipped
for the editorial output, and presentation timestamps are verified.
"""
from __future__ import annotations
import json
import tempfile
from pathlib import Path
from fractions import Fraction
from .media import run,probe,assemble

def packet_contract(path,fps):
    data=json.loads(run(["ffprobe","-v","error","-select_streams","v:0","-show_streams","-show_packets",
          "-show_data_hash","sha256","-show_entries",
          "stream=codec_name,profile,level,width,height,pix_fmt,time_base,extradata_hash,sample_aspect_ratio:packet=pts,dts,duration,flags",
          "-of","json",path]))
    streams=data.get("streams",[])
    if len(streams)!=1: raise ValueError("one video stream required")
    stream=streams[0]; packets=data.get("packets",[])
    if stream.get("codec_name")!="h264" or not stream.get("extradata_hash") or not packets or "K" not in packets[0]["flags"]:
        raise ValueError("not eligible for stream copy")
    scale=Fraction(stream["time_base"]); tick=Fraction(1,fps)/scale
    if tick.denominator!=1: raise ValueError("inexact timebase")
    pts=sorted(int(p["pts"]) for p in packets)
    if any(t!=i*tick for i,t in enumerate(pts)) or any(int(p["duration"])!=tick for p in packets):
        raise ValueError("noncontiguous presentation timestamps")
    if any(int(b["dts"])<=int(a["dts"]) for a,b in zip(packets,packets[1:])):
        raise ValueError("nonmonotonic decode timestamps")
    return stream,len(packets)

def assemble_verified(paths,fmt,out,fast=True):
    if fast:
        try:
            contracts=[packet_contract(p,fmt["fps"]) for p in paths]
            if not contracts or any(s!=contracts[0][0] for s,_ in contracts) or sum(n for _,n in contracts)!=fmt["frames"]:
                raise ValueError("incompatible stream contracts")
            with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
                root=Path(tmp); entries=[]
                for i,p in enumerate(paths):
                    filename=f"take{i:04d}.mp4"
                    (root/filename).symlink_to(Path(p).resolve())
                    entries.append(f"file '{filename}'")
                manifest=root/"concat.txt"; manifest.write_text("\n".join(entries)+"\n")
                run(["ffmpeg","-y","-v","error","-f","concat","-safe","1","-i",manifest,
                     "-map","0:v:0","-c:v","copy","-an",out])
            _,n=packet_contract(out,fmt["fps"])
            if n!=fmt["frames"]: raise ValueError("invalid concatenated timeline")
            return dict(probe(out,fmt,fmt["frames"]),assembly="stream_copy")
        except (ValueError,RuntimeError,OSError,KeyError,TypeError,ArithmeticError):
            out.unlink(missing_ok=True)
        except Exception:
            # subprocess failure: use proven fallback; never report a partial output.
            out.unlink(missing_ok=True)
    assemble(paths,fmt,out)
    return dict(probe(out,fmt,fmt["frames"]),assembly="reencode")
