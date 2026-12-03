# Nailhack — short-form video factory

Turns raw nail-salon footage into 9:16 step-by-step reels (15–30s) with a hook, step labels and a CTA.

## Make a new video
1. Make `projects/<name>/` with a `fetch.sh` (Drive file ids) and an `edit.yaml` (copy `projects/red-green-christmas/`).
2. `bash projects/<name>/fetch.sh` downloads the footage to `projects/<name>/sources/`.
3. `python3 factory/render.py projects/<name>/edit.yaml --preview` renders a quick 540x960 check.
4. `python3 factory/render.py projects/<name>/edit.yaml` renders the final 1080x1920 file to `projects/<name>/output/`.

## Edit file
Each segment: `clip`, `start`, `end` (seconds in the source), optional `speed`, `zoom`, `fade_out`,
and `text` overlays with a `style`: `hook`, `label` ("Step 1" pill), `step`, `sub`, `cta`.
Use `\n` for a line break and `from`/`to` (seconds within the segment) to time a text.

## Formula
Hook (finished result, 0–2.5s) → steps 1…n (1.5–3s each, sped up) → reveal → CTA, ending on a shot that loops into the hook.
Videos are exported with a silent audio track; add trending audio in Instagram/TikTok.
