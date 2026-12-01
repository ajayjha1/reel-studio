"""FFmpeg rendering engine: timeline JSON -> MP4.

Pass 1: every clip -> normalized segment (exact frame count, WxH, fps, 48k stereo) with
        reframe, speed, zoom and grade applied.
Pass 2: one graph joins segments (xfade/acrossfade or concat), overlays the caption layer,
        mixes source audio + beat-matched music (ducked under speech) + SFX, and loudness-normalizes.
"""
from __future__ import annotations

import random
import shutil
from pathlib import Path
from typing import Callable

from core import ffmpeg, log
from functools import lru_cache

from core.config import IS_MAC, resolution, resolve, settings
from rendering import captions, sfx

logger = log.get("render")

TONES = {
    "teal_orange": "colorbalance=rs=-0.06:gs=-0.01:bs=0.08:rh=0.08:gh=0.02:bh=-0.07",
    "warm": "colorbalance=rm=0.06:gm=0.01:bm=-0.06:rh=0.04:bh=-0.04",
    "cool": "colorbalance=rm=-0.05:bm=0.06:rs=-0.03:bs=0.05",
    "vivid": "vibrance=intensity=0.35",
    "mono": "hue=s=0",
    "faded": "curves=all='0/0.07 1/0.93'",
    "neutral": None,
}


def _esc_path(p: Path) -> str:
    return p.resolve().as_posix().replace(":", r"\:").replace("'", r"\'")


def grade_filters(g: dict) -> list[str]:
    f = []
    if g.get("lut"):
        lut = resolve(g["lut"])
        if lut.exists():
            f.append(f"lut3d=file='{_esc_path(lut)}'")
    f.append(f"eq=contrast={g.get('contrast', 1)}:saturation={g.get('saturation', 1)}"
             f":brightness={g.get('brightness', 0)}:gamma={g.get('gamma', 1)}")
    if TONES.get(g.get("tone", "neutral")):
        f.append(TONES[g["tone"]])
    if g.get("sharpen"):
        f.append(f"unsharp=5:5:{g['sharpen']}:5:5:0")
    if g.get("vignette"):
        f.append("vignette=angle=PI/5")
    if g.get("grain"):
        f.append(f"noise=alls={int(g['grain'])}:allf=t+u")
    if g.get("bars"):
        b = g["bars"]
        f.append(f"drawbox=x=0:y=0:w=iw:h=ih*{b}:color=black:t=fill")
        f.append(f"drawbox=x=0:y=ih-ih*{b}:w=iw:h=ih*{b}:color=black:t=fill")
    return f


@lru_cache
def _encoder() -> str:
    """settings.render.encoder: auto -> Apple VideoToolbox hardware H.264 on macOS when available, else libx264."""
    want = settings()["render"].get("encoder", "auto")
    if want == "auto":
        return "h264_videotoolbox" if IS_MAC and ffmpeg.has_encoder("h264_videotoolbox") else "libx264"
    return want


def video_codec(q: dict, intermediate: bool = False) -> list[str]:
    enc = _encoder()
    if enc == "h264_videotoolbox":
        quality = min(95, q.get("vt_quality", 65) + (10 if intermediate else 0))
        return ["-c:v", enc, "-q:v", str(quality), "-allow_sw", "1", "-tag:v", "avc1", "-pix_fmt", "yuv420p"]
    crf = max(12, q["crf"] - 4) if intermediate else q["crf"]  # intermediates better: limits generation loss
    return ["-c:v", "libx264", "-preset", q["preset"], "-crf", str(crf), "-pix_fmt", "yuv420p"]


def _atempo(speed: float) -> str:
    parts, s = [], speed
    while s > 2.0:
        parts.append("atempo=2.0")
        s /= 2.0
    while s < 0.5:
        parts.append("atempo=0.5")
        s /= 0.5
    parts.append(f"atempo={s:.5f}")
    return ",".join(parts)


def segment_graph(c: dict, W: int, H: int, fps: int, grade: dict, final: bool, has_audio: bool,
                  active: dict | None = None) -> str:
    dur = c["render_duration"]
    frames = max(1, round(dur * fps))
    a = W / H
    r = c["reframe"]
    pre = f"[0:v]setpts=(PTS-STARTPTS)/{c['speed']:.5f},fps={fps}"
    if active:  # drop baked-in letterbox/pillarbox bars before reframing
        pre += f",crop={active['w']}:{active['h']}:{active['x']}:{active['y']}"
    if r["mode"] == "blur_fill":
        v = (f"{pre},split[bg0][fg0];"
             f"[bg0]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},gblur=sigma=30,"
             f"eq=brightness=-0.08[bg];[fg0]scale={W}:{H}:force_original_aspect_ratio=decrease[fg];"
             f"[bg][fg]overlay=(W-w)/2:(H-h)/2")
    elif r["mode"] == "fit":
        v = f"{pre},scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:black"
    else:
        v = (f"{pre},crop=w='min(iw,ih*{a:.6f})':h='min(ih,iw/{a:.6f})'"
             f":x='max(0,min(iw-ow,iw*{r['fx']:.4f}-ow/2))':y='max(0,min(ih-oh,ih*{r['fy']:.4f}-oh/2))',"
             f"scale={W}:{H}:flags=lanczos")
    z = c["zoom"]
    if z["type"] == "punch" and z["amount"] > 0:
        v += f",crop=iw/{1 + z['amount']:.4f}:ih/{1 + z['amount']:.4f},scale={W}:{H}:flags=lanczos"
    elif z["type"] in ("slow_in", "slow_out") and z["amount"] > 0:
        prog = f"on/{frames}" if z["type"] == "slow_in" else f"(1-on/{frames})"
        up = f",scale={W * 2}:{H * 2}:flags=bicubic" if final else ""  # supersample = smoother zoom
        v += (f"{up},zoompan=z='1+{z['amount']:.4f}*{prog}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
              f":d=1:s={W}x{H}:fps={fps}")
    v += "," + ",".join(grade_filters(grade)) + ",setsar=1,format=yuv420p[v]"
    ain = "[0:a]" if has_audio else "[1:a]"
    aud = (f"{ain}asetpts=PTS-STARTPTS,{_atempo(c['speed'])},aresample=48000,"
           f"aformat=sample_fmts=fltp:channel_layouts=stereo,apad,atrim=0:{dur:.4f}[a]")
    return v + ";" + aud


def _fix_loudness(out: Path, work: Path, lcfg: dict) -> None:
    """Single-pass loudnorm undershoots on short clips; measure and apply an exact gain (video is copied)."""
    import re
    err = ffmpeg.run(["-i", str(out), "-vn", "-af", "ebur128=framelog=quiet", "-f", "null", "-"], desc="measure")
    found = re.findall(r"I:\s+(-?[\d.]+) LUFS", err)
    if not found or float(found[-1]) < -60:
        return
    gain = float(lcfg["I"]) - float(found[-1])
    if abs(gain) < 0.7:
        return
    limit = round(10 ** (float(lcfg["TP"]) / 20), 3)
    tmp = work / f"loud_{out.name}"
    ffmpeg.run(["-i", str(out), "-c:v", "copy", "-af", f"volume={gain:.2f}dB,alimiter=limit={limit}:level=false",
                "-c:a", "aac", "-b:a", settings()["render"]["audio_bitrate"], "-ar", "48000",
                "-movflags", "+faststart", str(tmp)], desc="loudness fix")
    shutil.move(str(tmp), str(out))


def render(tl: dict, out: Path, quality: str = "draft", progress: Callable[[float, str], None] | None = None,
           keep_work: bool = False) -> Path:
    from analysis.analyze import load

    report = progress or (lambda p, m: None)
    rcfg = settings()["render"]
    q = rcfg[quality]
    final = quality == "final"
    W, H = resolution(tl["aspect"], q["scale"])
    fps = tl["fps"]
    out = Path(out)
    work = out.parent / f".work_{out.stem}"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    total = tl["duration"]
    clips = tl["clips"]
    seg_total = sum(c["render_duration"] for c in clips)
    done = 0.0
    segs = []
    for c in clips:
        meta = load(c["source"])["metadata"]
        seg = work / f"seg_{c['id']:03d}.mp4"
        span = c["src_out"] - c["src_in"]
        args = ["-ss", f"{c['src_in']:.3f}", "-t", f"{span + 0.1:.3f}", "-i", str(resolve(c["source"]))]
        if not meta["has_audio"]:
            args += ["-f", "lavfi", "-t", f"{c['render_duration'] + 0.1:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
        args += ["-filter_complex", segment_graph(c, W, H, fps, tl["grade"], final, meta["has_audio"],
                                                           meta.get("active_area")),
                 "-map", "[v]", "-map", "[a]", "-frames:v", str(max(1, round(c["render_duration"] * fps))),
                 *video_codec(q, intermediate=True),
                 "-r", str(fps), "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-ac", "2", str(seg)]
        base = done
        ffmpeg.run(args, duration=c["render_duration"],
                   progress=lambda p, base=base, d=c["render_duration"]: report(0.75 * (base + p * d) / seg_total,
                                                                               f"clip {c['id'] + 1}/{len(clips)}"),
                   desc=f"segment {c['id']}")
        done += c["render_duration"]
        segs.append(seg)

    report(0.76, "captions")
    overlay = captions.build_overlay(tl, W, H, work / "overlay")

    # ---- assembly graph
    inputs: list[str] = []
    for s in segs:
        inputs += ["-i", str(s)]
    idx = len(segs)
    # Common timebase on every input, otherwise xfade refuses to mix concat output with raw inputs.
    g = [f"[{i}:v]settb=AVTB,setpts=PTS-STARTPTS[sv{i}]" for i in range(len(segs))]
    g += [f"[{i}:a]asetpts=PTS-STARTPTS[sa{i}]" for i in range(len(segs))]
    vcur, acur = "[sv0]", "[sa0]"
    for i in range(1, len(segs)):
        tr = clips[i - 1]["transition"]
        if tr["type"] != "cut" and tr["duration"] > 0:
            g.append(f"{vcur}[sv{i}]xfade=transition={tr['type']}:duration={tr['duration']:.4f}"
                     f":offset={clips[i]['start']:.4f}[vj{i}]")
            g.append(f"{acur}[sa{i}]acrossfade=d={tr['duration']:.4f}:c1=tri:c2=tri[aj{i}]")
        else:
            g.append(f"{vcur}[sv{i}]concat=n=2:v=1:a=0[vj{i}]")
            g.append(f"{acur}[sa{i}]concat=n=2:v=0:a=1[aj{i}]")
        vcur, acur = f"[vj{i}]", f"[aj{i}]"
    if overlay:
        inputs += ["-f", "concat", "-safe", "0", "-i", str(overlay)]
        g.append(f"[{idx}:v]fps={fps},format=rgba[ov]")
        g.append(f"{vcur}[ov]overlay=0:0:eof_action=pass:format=auto,format=yuv420p[vout]")
        idx += 1
    else:
        g.append(f"{vcur}format=yuv420p[vout]")

    mix = []
    src_vol = float(tl.get("source_audio", 1.0))
    g.append(f"{acur}volume={src_vol:.3f}[src]")
    m = tl.get("music")
    if m:
        inputs += ["-stream_loop", "-1", "-ss", f"{m['start']:.3f}", "-i", str(resolve(m["path"]))]
        fo = min(float(m.get("fade_out", 1.5)), total / 3)
        g.append(f"[{idx}:a]atrim=0:{total:.4f},asetpts=PTS-STARTPTS,aresample=48000,"
                 f"aformat=sample_fmts=fltp:channel_layouts=stereo,volume={m['volume']:.3f},"
                 f"afade=t=in:d=0.25,afade=t=out:st={max(0, total - fo):.3f}:d={fo:.3f}[mus0]")
        idx += 1
        if m.get("duck") and src_vol > 0.05:
            g.append("[src]asplit=2[src1][sc]")
            g.append("[mus0][sc]sidechaincompress=threshold=0.02:ratio=6:attack=15:release=350[mus]")
            mix += ["[src1]", "[mus]"]
        else:
            mix += ["[src]", "[mus0]"]
    else:
        mix.append("[src]")
    rng = random.Random(tl.get("seed", 7))
    for k, s in enumerate(tl.get("sfx", [])):
        inputs += ["-i", str(sfx.get(s["type"], rng))]
        ms = int(s["time"] * 1000)
        g.append(f"[{idx}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                 f"volume={s['volume']:.3f},adelay={ms}:all=1[fx{k}]")
        mix.append(f"[fx{k}]")
        idx += 1
    lcfg = rcfg["loudness"]
    mix_f = f"{''.join(mix)}amix=inputs={len(mix)}:normalize=0:duration=first," if len(mix) > 1 else f"{mix[0]}"
    g.append(f"{mix_f}{'' if len(mix) > 1 else 'anull,'}"
             f"loudnorm=I={lcfg['I']}:TP={lcfg['TP']}:LRA={lcfg['LRA']},aresample=48000,"
             f"atrim=0:{total:.4f}[aout]")

    graph = ";".join(g)
    (work / "assemble_graph.txt").write_text(graph.replace(";", ";\n"), encoding="utf-8")  # for debugging
    report(0.8, "assembling")
    ffmpeg.run(inputs + ["-filter_complex", graph, "-map", "[vout]", "-map", "[aout]",
                         *video_codec(q),
                         "-r", str(fps), "-c:a", "aac", "-b:a", rcfg["audio_bitrate"], "-ar", "48000",
                         "-movflags", "+faststart", "-t", f"{total:.4f}", str(out)],
               duration=total, progress=lambda p: report(0.8 + 0.2 * p, "assembling"), desc="assemble")
    _fix_loudness(out, work, lcfg)
    if not keep_work:
        shutil.rmtree(work, ignore_errors=True)
    logger.info("Rendered %s (%s, %dx%d, %.1fs)", out.name, quality, W, H, total)
    return out
