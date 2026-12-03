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

FONT_BOLD = "/usr/share/fonts/opentype/inter/Inter-Bold.otf"
FONT_SEMI = "/usr/share/fonts/opentype/inter/Inter-SemiBold.otf"

# Text styles. Sizes are for a 1080-wide frame; y is the top of the first line.
STYLES = {
    "hook":  {"font": FONT_BOLD, "size": 78, "y": 470, "box": "black@0.55", "pad": 26, "gap": 18},
    "label": {"font": FONT_SEMI, "size": 46, "y": 250, "box": "0xB3122E@0.92", "pad": 16, "gap": 10},
    "step":  {"font": FONT_BOLD, "size": 62, "y": 330, "box": "black@0.55", "pad": 20, "gap": 14},
    "sub":   {"font": FONT_SEMI, "size": 44, "y": 1380, "box": "black@0.5", "pad": 16, "gap": 12},
    "cta":   {"font": FONT_BOLD, "size": 56, "y": 1380, "box": "0x1F6B3A@0.92", "pad": 20, "gap": 14},
}


def drawtext_filters(overlays, seg_dur, scale, tmpdir, idx):
    """Build drawtext filters. Text goes through files so no escaping is needed."""
    out = []
    for j, ov in enumerate(overlays or []):
        st = dict(STYLES[ov.get("style", "step")])
        st.update({k: v for k, v in ov.items() if k in ("size", "y")})
        t0 = ov.get("from", 0)
        t1 = ov.get("to", seg_dur)
        lines = str(ov["text"]).split("\n")
        size = int(st["size"] * scale)
        pad = int(st["pad"] * scale)
        line_h = size + 2 * pad + int(st["gap"] * scale)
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
                f"fontcolor=white:box=1:boxcolor={st['box']}:boxborderw={pad}:"
                f"x=(w-text_w)/2:y={y0 + k * line_h}:"
                f"enable='between(t,{t0},{t1})':alpha='{alpha}'"
            )
    return out


def render_segment(seg, src_dir, out_path, w, h, fps, tmpdir, idx):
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
    vf += drawtext_filters(seg.get("text"), dur, scale, tmpdir, idx)
    if seg.get("fade_in"):
        vf.append(f"fade=t=in:st=0:d={seg['fade_in']}")
    if seg.get("fade_out"):
        vf.append(f"fade=t=out:st={dur - seg['fade_out']:.3f}:d={seg['fade_out']}")
    cmd = [
        "ffmpeg", "-v", "error", "-y",
        "-ss", str(start), "-t", str(end - start), "-i", src,
        "-f", "lavfi", "-t", f"{dur:.3f}", "-i", "anullsrc=r=48000:cl=stereo",
        "-map", "0:v:0", "-map", "1:a:0",
        "-vf", ",".join(vf),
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
            total += render_segment(seg, src_dir, p, w, h, fps, tmp, i)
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
