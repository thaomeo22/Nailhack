#!/usr/bin/env python3
"""Short-form video factory: turns an edit file (YAML) into a 9:16 reel.

Usage:
    python3 factory/render.py projects/<name>/edit.yaml [--preview]

Each segment in the edit file is cut from a source clip, sped up if asked,
cropped to 1080x1920, given its text overlays, then all segments are joined.
--preview renders at 540x960 for a fast check.
"""
import argparse
import os
import subprocess
import sys
import tempfile

import yaml

FONTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
MONT_XB = os.path.join(FONTS, "Montserrat-ExtraBold.ttf")
MONT_B = os.path.join(FONTS, "Montserrat-Bold.ttf")
OPEN_SBI = os.path.join(FONTS, "OpenSans-SemiboldItalic.ttf")
OPEN_SB = os.path.join(FONTS, "OpenSans-Semibold.ttf")
YELLOW = "0xFFD23F"

# Text styles (white/yellow text with a soft shadow, no boxes).
# Sizes are for a 1080-wide frame; y is the top of the first line.
STYLES = {
    "title":  {"font": MONT_XB, "size": 76, "y": 300, "color": "white", "gap": 14},
    "accent": {"font": OPEN_SBI, "size": 84, "y": 392, "color": YELLOW, "gap": 14},
    "label":  {"font": OPEN_SBI, "size": 54, "y": 250, "color": YELLOW, "gap": 10},
    "step":   {"font": MONT_XB, "size": 64, "y": 330, "color": "white", "gap": 14},
    "sub":    {"font": OPEN_SB, "size": 46, "y": 1400, "color": "white", "gap": 12},
    "cta":    {"font": MONT_B, "size": 54, "y": 1400, "color": "white", "gap": 14},
}


def drawtext_filters(overlays, seg_dur, scale, tmpdir, idx):
    """Build drawtext filters. Text goes through files so no escaping is needed."""
    out = []
    for j, ov in enumerate(overlays or []):
        st = dict(STYLES[ov.get("style", "step")])
        st.update({k: v for k, v in ov.items() if k in ("size", "y", "color")})
        t0 = ov.get("from", 0)
        t1 = ov.get("to", seg_dur)
        lines = str(ov["text"]).split("\n")
        size = int(st["size"] * scale)
        line_h = int(size * 1.18) + int(st["gap"] * scale)
        sh = max(1, int(4 * scale))
        y0 = int(st["y"] * scale)
        for k, line in enumerate(lines):
            path = os.path.join(tmpdir, f"t{idx}_{j}_{k}.txt")
            with open(path, "w", encoding="utf-8") as f:
                f.write(line)
            fade = 0.18
            alpha = (f"if(lt(t,{t0}+{fade}),(t-{t0})/{fade},"
                     f"if(gt(t,{t1}-{fade}),({t1}-t)/{fade},1))")
            out.append(
                f"drawtext=fontfile={st['font']}:textfile={path}:fontsize={size}:"
                f"fontcolor={st['color']}:shadowcolor=black@0.6:shadowx={sh}:shadowy={sh}:borderw={max(1, sh // 2 + 1)}:bordercolor=black@0.45:"
                f"x=(w-text_w)/2:y={y0 + k * line_h}:"
                f"enable='between(t,{t0},{t1})':alpha='{alpha}'"
            )
    return out


def render_segment(seg, src_dir, base_dir, out_path, w, h, fps, tmpdir, idx):
    src = os.path.join(src_dir, seg["clip"])
    start, end = float(seg["start"]), float(seg["end"])
    speed = float(seg.get("speed", 1.0))
    dur = (end - start) / speed
    scale = w / 1080
    zoom = float(seg.get("zoom", 1.0))  # >1 punches in (crop centre)
    vf = [
        f"setpts=(PTS-STARTPTS)/{speed}",
        f"scale={int(w * zoom)}:{int(h * zoom)}:force_original_aspect_ratio=increase",
        f"crop={w}:{h}",
        f"fps={fps}",
        "eq=saturation=1.08:contrast=1.03",
    ]
    inputs = ["-ss", str(start), "-t", str(end - start), "-i", src,
              "-f", "lavfi", "-t", f"{dur:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
    graph = [f"[0:v]{','.join(vf)}[v0]"]
    last = "v0"
    # Image cards (inspo photos): file, x, y, w (1080-frame px), from, to.
    for j, im in enumerate(seg.get("images") or []):
        path = im["file"] if os.path.isabs(im["file"]) else os.path.join(base_dir, im["file"])
        inputs += ["-loop", "1", "-t", f"{dur:.3f}", "-i", path]
        n = 2 + j
        t0 = float(im.get("from", 0)); t1 = float(im.get("to", dur))
        iw = int(im["w"] * scale) // 2 * 2
        x0, y0 = int(im["x"] * scale), int(im["y"] * scale)
        slide = int(im.get("slide", 60) * scale)
        graph.append(f"[{n}:v]scale={iw}:-2,format=rgba,fps={fps},"
                     f"fade=t=in:st={t0}:d=0.35:alpha=1[i{j}]")
        xexpr = f"{x0}-{slide}*(1-min(1,max(0,(t-{t0})/0.35)))"
        graph.append(f"[{last}][i{j}]overlay=x='{xexpr}':y={y0}:"
                     f"enable='between(t,{t0},{t1})':eval=frame[v{j + 1}]")
        last = f"v{j + 1}"
    post = drawtext_filters(seg.get("text"), dur, scale, tmpdir, idx)
    if seg.get("fade_in"):
        post.append(f"fade=t=in:st=0:d={seg['fade_in']}")
    if seg.get("fade_out"):
        post.append(f"fade=t=out:st={dur - seg['fade_out']:.3f}:d={seg['fade_out']}")
    graph.append(f"[{last}]{','.join(post) if post else 'null'}[vout]")
    cmd = [
        "ffmpeg", "-v", "error", "-y", *inputs,
        "-filter_complex", ";".join(graph),
        "-map", "[vout]", "-map", "1:a:0",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k", "-shortest",
        out_path,
    ]
    subprocess.run(cmd, check=True)
    return dur


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("edit")
    ap.add_argument("--preview", action="store_true")
    args = ap.parse_args()

    with open(args.edit, encoding="utf-8") as f:
        edit = yaml.safe_load(f)
    base = os.path.dirname(os.path.abspath(args.edit))
    src_dir = os.path.expanduser(edit.get("source_dir", os.path.join(base, "sources")))
    if not os.path.isabs(src_dir):
        src_dir = os.path.join(base, src_dir)
    w, h = (540, 960) if args.preview else (1080, 1920)
    fps = edit.get("fps", 30)
    out = os.path.join(base, "output", edit["name"] + ("_preview" if args.preview else "") + ".mp4")
    os.makedirs(os.path.dirname(out), exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        parts, total = [], 0.0
        for i, seg in enumerate(edit["segments"]):
            p = os.path.join(tmp, f"seg{i:02d}.mp4")
            total += render_segment(seg, src_dir, base, p, w, h, fps, tmp, i)
            parts.append(p)
            print(f"  segment {i + 1}/{len(edit['segments'])}: {seg.get('note', seg['clip'])}")
        lst = os.path.join(tmp, "list.txt")
        with open(lst, "w") as f:
            f.writelines(f"file '{p}'\n" for p in parts)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst,
                        "-c", "copy", "-movflags", "+faststart", out], check=True)
    print(f"done: {out} ({total:.1f}s)")


if __name__ == "__main__":
    sys.exit(main())
