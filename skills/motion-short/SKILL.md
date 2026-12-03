---
name: motion-short
description: Use when making the YouTube Shorts / TikToks of a Génération IA episode in the current style (Figtree captions with the orange keyword pill, two-line Anton hook, animated cards, "Abonne-toi" end card, CC0 sound effects). Renders a youtube-to-viral-clips plan with HyperFrames 0.9.23.
---

# Motion Short

Rebuilt on 2026-12-03: the first version (Nov 2026) was never committed and was lost with the
folder. It was rebuilt from the compositions it had left in
`youtube-to-viral-clips/outputs/shorts_motion/*/work/hf/index.html`, same CSS, timings and sounds.
**Commit every change to this repo.**

## Run

```bash
cd ~/Documents/Projects/youtube-to-viral-clips
~/miniconda3/bin/python3 ~/Documents/Projects/video_studio/skills/motion-short/scripts/motion_short.py \
  plans/<ep>/<slug>.json outputs/shorts_motion/<ep>            # add --no-render to check the HTML first
```

- Needs `~/miniconda3/bin/python3` (PIL, numpy, cv2) and `npx` (HyperFrames is fetched by `npx -y hyperframes@0.9.23`).
- About 7–8 min of render per 70 s Short. On battery the Mac sleeps and kills the render: use `keep-awake`.
- Output: `<out>/<slug>/<slug>.mp4` (1080×1920, 30 fps), `<slug>.jpg` (cover), `<slug>.plan.json`
  (plan on the cut clock), `work/hf/index.html` (composition; open it with `npx hyperframes preview work/hf`).

## Plan (youtube-to-viral-clips format)

| Key | Meaning |
|---|---|
| `source`, `transcript` | episode video and its Whisper JSON with word timestamps (same clock) |
| `start`, `end` | in/out in the source (snapped to pauses) |
| `cuts` | `[[a, b], …]` ranges to drop (slips, asides). Pauses > `--tighten` (0.4 s) are also cut to 0.1 s; cuts closer than 0.3 s are merged (no slivers). |
| `framing` | per speaker (`guest`, `host`…): `wide`, `tight` ffmpeg crops (alternate on each shot), `caption_y` |
| `speakers` | `[[a, b, "host"], …]` source ranges where someone other than `guest` is on screen |
| `hook` | two lines, ≤ ~16 chars each, shown 2.4 s: white Anton line + orange band |
| `big` | words that get the pill **and** a bounce |
| `cards` | `{start, end, template, params}` in source time (see below) |
| `pops` | `{at, image, card, width, x, dur}` logo stickers |
| `fixes` | `{"wrong": "right"}` replacements in captions (Whisper slips) |
| `thumbnail_at` | source time of the cover frame |
| `cta` | `false` to drop the "Abonne-toi" end card |

During a card the video shrinks to a framed window at the top (scale 0.52) and the card fills the
orange bottom; captions move to y=1000 at 0.85 scale.

Native templates (params, times relative to card start):
- `statement`: `label?`, `lines[]`, `highlight` (index on the black band), `at[]` (one per line). Click on the highlighted line.
- `number`: `label`, `value` (counts up from `start`, default 0; years are not spaced), `unit`, `sub`, `at` (pulse).
- `timeline`: `label`, `points: [[at, "DATE", "Nom"], …]`, `highlight` (name).
- `icons`: `scenes: [{at, icons: [tabler names], label, hot?, arrows?, cross?}]`. Icons are cached in
  `assets/icons/`; unknown names are fetched from `@tabler/icons@3.19.0` on unpkg.
- `versus`: `label`, `before`, `before_unit`, `before_caption`, `after`, `after_unit`, `after_caption`, `strike_at`, `after_at`.
- `curve`: `label`, `peak_at`, `peak_label`, `end_at`, `end_label` (spike shape only).
- `portrait`: `image`, `name`, `role` (full-screen guest card, captions on a black plate).
- Any other `broll_cards` template is rendered with PIL and shown on a framed screen.

## Style rules (validated by Guillaume, 2026-12-03 on S3E8)

- **No sound effects** (`sfx` stays off): whooshes sounded like wind, clicks were "trop chelou".
- **No cards** (`"cards": []`): he dislikes the video shrinking onto the orange background. The card
  templates above stay in the code but are not used unless he asks again.
- Only: the two-line hook (2.4 s), the captions, the "Abonne-toi" end card.
- Captions: Figtree 850, mixed case, max 3 words / 22 chars, one orange pill per group (the longest
  non-stopword, or a `big` word). Never Impact, never all caps.
- Normal speed, `--tighten 0.4`. Start straight on a strong sentence.
- No "GÉNÉRATION IA" tag on the video, no music.
- Hook ≠ video title, punchy, ≤ 2 short lines.
- Two-person episodes (Riverside side by side): one crop per speaker in `framing`, `speakers` lists
  the host's ranges by hand (automatic mouth-motion detection was too noisy).

## Publish

Upload with `skills/publish` (YouTube, max 2 Shorts/day, 18:00 Paris for evergreen clips, 12:30 as the
second slot for news clips). Log every upload in `outputs/shorts_motion/<ep>/published.json`.
The related-video link to the full episode is a manual YouTube Studio step.
