"""Render a Génération IA motion Short from a youtube-to-viral-clips plan.

    ~/miniconda3/bin/python3 motion_short.py PLAN.json OUT_DIR [--tighten 0.4] [--no-render]

Rebuilt on 2026-12-03 from the compositions the lost original left in
outputs/shorts_motion/*/work/hf/index.html (same CSS, timings and sounds).

Pipeline: short_composer snaps the in/out points and removes the plan's cuts (plus pauses
longer than --tighten); this script renders a face-only 1080x1920 base at 30 fps, writes a
HyperFrames composition (captions with the orange pill, hook, cards, pops, CTA, CC0 SFX)
and renders it with HyperFrames 0.9.23.
"""
import argparse
import html
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

CLIPS = Path.home() / "Documents/Projects/youtube-to-viral-clips"
sys.path.insert(0, str(CLIPS))
from modules import short_composer as sc  # noqa: E402

SKILL = Path(__file__).resolve().parent.parent
ASSETS = SKILL / "assets"
FPS, W, H = 30, 1080, 1920
HOOK_SECONDS, CTA_SECONDS = 2.4, 2.2
PANEL_CAP_TOP, PANEL_CAP_SCALE, PORTRAIT_CAP_TOP = 1000, 0.85, 1380
MAX_CAP_CHARS, MAX_CAP_WORDS = 22, 3
NATIVE = {"statement", "number", "timeline", "icons", "versus", "curve", "portrait"}
STOP = set("""a à au aux avec c ça ce ces cet cette d dans de des du elle elles en est et eh bien il ils
je j l la le les leur lui m ma mais me mes moi mon n ne nous on ou où par pas pour qu que qui s sa se
ses si son sur t ta te tes toi ton tu un une vos votre vous y fait faire fais plus très tout tous
toute alors donc voilà c'est j'ai qu'on qu'il n'y y'a ai as avait être été ont sont va vas vont
ok oui non euh ben hein bah quoi comme quand ici là""".split())

esc = lambda s: html.escape(str(s), quote=True)
f3 = lambda x: f"{x:.3f}"


# ---------------------------------------------------------------- cut ----
def merge_cuts(cuts, gap=0.3):
    """Merge cuts closer than `gap`: a sliver of 0.05-0.15 s between two cuts looks like a glitch."""
    out = []
    for a, b in sorted(cuts):
        if out and a - out[-1][1] < gap:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def pause_cuts(transcript, start, end, tighten):
    """Shorten every pause longer than `tighten` to 0.1 s."""
    words = [w for s in transcript["segments"] for w in s.get("words", []) if start <= w["start"] < end]
    cuts = []
    for w1, w2 in zip(words, words[1:]):
        if w2["start"] - w1["end"] > tighten:
            cuts.append([w1["end"] + 0.05, w2["start"] - 0.05])
    return cuts


def render_base(plan, start, end, shots, out):
    """Face-only vertical base. 30 fps with a 15-frame GOP: long GOPs make HyperFrames time out."""
    framing, tight, parts, labels = plan["framing"], False, [], []
    for k, (a, b, who, _card) in enumerate(shots):
        crop = framing[who]["tight" if tight else "wide"]
        tight = not tight
        parts.append(f"[0:v]trim=start={a:.3f}:end={b:.3f},setpts=PTS-STARTPTS,{crop},"
                     f"scale={W}:{H}:flags=lanczos,setsar=1[s{k}]")
        labels.append(f"[s{k}]")
    parts.append(f"{''.join(labels)}concat=n={len(labels)}:v=1:a=0,fps={FPS}[v]")
    dur = end - start
    sc.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{start}", "-t", f"{dur}", "-i", plan["source"],
            "-filter_complex", ";".join(parts), "-map", "[v]", "-map", "0:a",
            "-af", f"afade=t=out:st={dur - 0.12:.3f}:d=0.12",
            "-c:v", "libx264", "-crf", "16", "-g", "15", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", str(out)])
    sc.check_tracks(out)


# ----------------------------------------------------------- captions ----
def clean(word, fixes):
    """Fixes match a whole word (punctuation kept); keys of 5+ chars also match inside a word."""
    core = re.sub(r"^[^\w'’]+|[^\w'’-]+$", "", word.strip())
    for wrong, right in fixes.items():
        if core == wrong:
            word = word.replace(wrong, right)
        elif len(wrong) >= 5:
            word = word.replace(wrong, right)
    return re.sub(r"(?<=\w)([?!:;])", "\u00a0\\1", word.strip())


def group_words(words):
    groups, cur = [], []
    for w in words:
        text = w["word"]
        if cur and (len(cur) >= MAX_CAP_WORDS or len(" ".join(x["word"] for x in cur + [w])) > MAX_CAP_CHARS):
            groups.append(cur)
            cur = []
        cur.append(w)
        if text[-1:] in ".,?!:;…":
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    merged = []
    for g in groups:  # a group shown < 0.3 s is unreadable: glue it to the next one
        if merged and g[0]["start"] - merged[-1][0]["start"] < 0.3 and \
                len(" ".join(x["word"] for x in merged[-1] + g)) <= MAX_CAP_CHARS + 2:
            merged[-1] = merged[-1] + g
        else:
            merged.append(g)
    return merged


def keyword(group, big):
    """Index of the word that gets the pill: a 'big' word first, else the longest non-stopword."""
    norm = lambda t: re.sub(r"[^\w'’-]", "", t.lower()).replace("’", "'")
    for i, w in enumerate(group):
        if any(b.lower() in w["word"].lower() for b in big):
            return i, True
    best = [(len(norm(w["word"])), i) for i, w in enumerate(group)
            if norm(w["word"]) not in STOP and (len(norm(w["word"])) >= 4 or norm(w["word"]) in {"ia", "l'ia"})]
    return (max(best)[1], False) if best else (None, False)


# -------------------------------------------------------------- cards ----
def svg_icon(name, size, color):
    p = ASSETS / "icons" / f"{name}.svg"
    if not p.exists():
        url = f"https://unpkg.com/@tabler/icons@3.19.0/icons/outline/{name}.svg"
        svg = subprocess.run(["curl", "-sfL", url], capture_output=True, text=True).stdout
        if "<svg" not in svg:
            raise SystemExit(f"unknown icon {name}")
        p.write_text(re.sub(r'stroke="currentColor"', 'stroke="currentColor"', svg, count=1))
    svg = p.read_text().replace('stroke="currentColor"', f'stroke="{color}"', 1).replace('stroke-width="2"', 'stroke-width="1.7"')
    return svg.replace("<svg", f'<svg width="{size}" height="{size}"', 1)


def fmt_number(v, params):
    if isinstance(v, str):
        return v
    if params.get("raw") or 1800 <= v <= 2100:
        return str(int(v))
    return f"{int(v):,}".replace(",", " ")


class Comp:
    def __init__(self):
        self.els, self.js, self.sfx = [], [], []

    def sound(self, name, at, vol, media_start=0.0):
        if at >= 0:
            self.sfx.append((name, at, vol, media_start))

    def click(self, at):
        self.sound("click", at, 0.6)

    def shrink(self, s, e, keep_in=False, keep_out=False):
        if not keep_in:
            self.js.append(f'tl.to("#vwrap", {{ scale: 0.52, y: 140, borderRadius: 70, boxShadow: "0 0 0 10px #141414", '
                           f'duration: 0.5, ease: "power4.inOut" }}, {f3(s)});')
        if not keep_out:
            self.js.append(f'tl.to("#vwrap", {{ scale: 1, y: 0, borderRadius: 0, boxShadow: "0 0 0 0px rgba(0,0,0,0)", '
                           f'duration: 0.45, ease: "power4.inOut" }}, {f3(e)});')

    def panel(self, cid, s, e, inner, keep=(False, False)):
        self.els.append(f'<div id="{cid}" class="clip panel" data-start="{f3(s)}" data-duration="{f3(e - s)}" '
                        f'data-track-index="1">{inner}</div>')
        self.shrink(s, e, *keep)
        self.js.append(f'tl.fromTo("#{cid}", {{ y: 160, opacity: 0 }}, {{ y: 0, opacity: 1, duration: 0.5, '
                       f'ease: "power4.out" }}, {f3(s + 0.15)});')
        self.js.append(f'tl.to("#{cid}", {{ y: 60, opacity: 0, duration: 0.25, ease: "power3.in" }}, {f3(e - 0.05)});')
        if not keep[0]:
            self.sound("whoosh_a", s - 0.247, 0.5, 2.3)
        if not keep[1]:
            self.sound("whoosh_b", e - 0.077, 1.6)


def lbl(p):
    return f'<div class="lbl">{esc(p["label"])}</div>' if p.get("label") else ""


def card(comp, cid, c, workdir, assets_dir):
    s, e, p, t = c["start"], c["end"], c.get("params", {}), c["template"]
    J = comp.js.append
    if t == "statement":
        lines = p["lines"]
        size = min(110, int(880 / (0.449 * max(len(x) for x in lines))))
        rows = "".join(f'<div class="row"><span class="{"band" if i == p.get("highlight") else "line"}" '
                       f'style="font-size:{size}px">{esc(x)}</span></div>' for i, x in enumerate(lines))
        comp.panel(cid, s, e, keep=c.get('_keep', (False, False)), inner=lbl(p) + f'<div class="stack">{rows}</div>')
        ats = p.get("at") or [0.3 + 0.6 * i for i in range(len(lines))]
        for i, a in enumerate(ats):
            J(f'tl.fromTo("#{cid} .row:nth-child({i + 1}) > *", {{ y: 30, opacity: 0, scale: 0.9 }}, {{ y: 0, opacity: 1, '
              f'scale: 1, duration: 0.35, ease: "back.out(1.8)" }}, {f3(s + a)});')
        if p.get("highlight") is not None:
            comp.click(s + ats[p["highlight"]] + 0.033)
    elif t == "number":
        shown = fmt_number(p["value"], p)
        size = 210 if len(shown) >= 6 else 240
        inner = lbl(p) + f'<div class="num" style="font-size:{size}px">{esc(fmt_number(p.get("start", 0), p))}</div>'
        if p.get("unit"):
            inner += f'<div class="unit">{esc(p["unit"])}</div>'
        if p.get("sub"):
            inner += f'<div class="sub"><span>{esc(p["sub"])}</span></div>'
        comp.panel(cid, s, e, keep=c.get('_keep', (False, False)), inner=inner)
        at = s + p.get("at", 1.5)
        if isinstance(p["value"], (int, float)):
            sep = "" if (p.get("raw") or 1800 <= p["value"] <= 2100) else "\\u202f"
            J(f'{{ const o = {{ v: {p.get("start", 0)} }};\ntl.fromTo(o, {{ v: {p.get("start", 0)} }}, {{ v: {p["value"]}, '
              f'duration: 1.0, ease: "power2.out", onUpdate: () => {{\n  document.querySelector("#{cid} .num").textContent = '
              f'"" + Math.round(o.v).toString().replace(/\\B(?=(\\d{{3}})+(?!\\d))/g, "{sep}"); }} }}, {f3(s + 0.5)}); }}')
        else:
            J(f'document.querySelector("#{cid} .num").textContent = {json.dumps(shown)};')
        J(f'tl.fromTo("#{cid} .num", {{ opacity: 0 }}, {{ opacity: 1, duration: 0.15 }}, {f3(s + 0.5)});')
        J(f'tl.fromTo("#{cid} .num", {{ scale: 1 }}, {{ scale: 1.08, duration: 0.12, yoyo: true, repeat: 1, '
          f'ease: "power2.out" }}, {f3(at)});')
        if p.get("sub"):
            J(f'tl.fromTo("#{cid} .sub span", {{ scale: 0 }}, {{ scale: 1, duration: 0.35, ease: "back.out(2)" }}, {f3(at + 0.3)});')
        comp.click(at + 0.033)
    elif t == "timeline":
        pts, n = p["points"], len(p["points"])
        xs = [150 + i * (780 / max(1, n - 1)) for i in range(n)]
        tps = "".join(f'<div class="tp{" hot" if name == p.get("highlight") else ""}" id="{cid}p{i}" style="left:{x:.0f}px">'
                      f'<div class="date">{esc(date)}</div><div class="dot"></div><div class="name">{esc(name)}</div></div>'
                      for i, ((_, date, name), x) in enumerate(zip(pts, xs)))
        comp.panel(cid, s, e, keep=c.get('_keep', (False, False)), inner=lbl(p) + f'<div class="tl"><div class="track" style="left:150px;width:780px"></div>{tps}</div>')
        J(f'tl.fromTo("#{cid} .track", {{ scaleX: 0 }}, {{ scaleX: 1, duration: {pts[-1][0] - pts[0][0]:.2f}, ease: "none" }}, '
          f'{f3(s + pts[0][0])});')
        for i, (a, _, name) in enumerate(pts):
            J(f'tl.fromTo("#{cid}p{i}", {{ y: 20, opacity: 0 }}, {{ y: 0, opacity: 1, duration: 0.3, ease: "power3.out" }}, {f3(s + a)});')
            J(f'tl.fromTo("#{cid}p{i} .dot", {{ scale: 0 }}, {{ scale: 1, duration: 0.3, ease: "back.out(3)" }}, {f3(s + a)});')
            if name == p.get("highlight"):
                comp.click(s + a + 0.033)
    elif t == "icons":
        scenes, inner = p["scenes"], lbl(p)
        for k, sc_ in enumerate(scenes):
            size = {1: 260, 2: 210}.get(len(sc_["icons"]), 170)
            icos = []
            for i, name in enumerate(sc_["icons"]):
                hot = i == sc_.get("hot")
                if i and sc_.get("arrows"):
                    icos.append(f'<div class="ico">{svg_icon("arrow-narrow-right", 120, "#141414")}</div>')
                icos.append(f'<div class="ico{" hot" if hot else ""}">{svg_icon(name, size, "#FDB95A" if hot else "#141414")}</div>')
            cross = '<div class="cross"></div>' if "cross" in sc_ else ""
            inner += (f'<div class="scene" id="{cid}s{k}"><div class="icons">{"".join(icos)}{cross}</div>'
                      f'<div class="ilbl">{esc(sc_["label"])}</div></div>')
        comp.panel(cid, s, e, keep=c.get('_keep', (False, False)), inner=inner)
        for k, sc_ in enumerate(scenes):
            a = s + sc_["at"]
            J(f'tl.fromTo("#{cid}s{k} .ico", {{ scale: 0, y: 30 }}, {{ scale: 1, y: 0, duration: 0.4, stagger: 0.12, '
              f'ease: "back.out(2)" }}, {f3(a)});')
            J(f'tl.fromTo("#{cid}s{k} .ilbl", {{ opacity: 0, y: 30 }}, {{ opacity: 1, y: 0, duration: 0.35, '
              f'ease: "power3.out" }}, {f3(a + 0.15)});')
            if "cross" in sc_:
                J(f'tl.fromTo("#{cid}s{k} .cross", {{ scaleX: 0 }}, {{ scaleX: 1, duration: 0.25, ease: "power3.out" }}, '
                  f'{f3(s + sc_["cross"])});')
                comp.click(s + sc_["cross"] + 0.033)
            if k + 1 < len(scenes):
                J(f'tl.to("#{cid}s{k}", {{ opacity: 0, y: -50, duration: 0.25, ease: "power3.in" }}, '
                  f'{f3(s + scenes[k + 1]["at"] - 0.3)});')
            comp.click(a + 0.083)
    elif t == "versus":
        inner = lbl(p) + ('<div class="vsrow">'
                          f'<div class="vs before"><div class="vcap">{esc(p["before_caption"])}</div><div class="vval">'
                          f'{esc(p["before"])}</div><div class="vunit">{esc(p.get("before_unit", ""))}</div></div>'
                          f'<div class="vs after"><div class="vcap">{esc(p["after_caption"])}</div><div class="vval">'
                          f'{esc(p["after"])}</div><div class="vunit">{esc(p.get("after_unit", ""))}</div></div>'
                          '<div class="strike" data-layout-allow-overlap data-layout-allow-occlusion></div></div>')
        comp.panel(cid, s, e, keep=c.get('_keep', (False, False)), inner=inner)
        st, af = s + p.get("strike_at", 2.0), s + p.get("after_at", p.get("strike_at", 2.0) + 0.5)
        J(f'tl.fromTo("#{cid} .before", {{ opacity: 0, y: 20 }}, {{ opacity: 1, y: 0, duration: 0.35 }}, {f3(s + 0.3)});')
        J(f'tl.fromTo("#{cid} .strike", {{ scaleX: 0 }}, {{ scaleX: 1, duration: 0.25, ease: "power3.out" }}, {f3(st)});')
        J(f'tl.to("#{cid} .before", {{ opacity: 0.45, duration: 0.25 }}, {f3(st)});')
        J(f'tl.fromTo("#{cid} .after", {{ opacity: 0, y: 40, scale: 0.8 }}, {{ opacity: 1, y: 0, scale: 1, duration: 0.4, '
          f'ease: "back.out(2)" }}, {f3(af)});')
        comp.click(af + 0.033)
    elif t == "curve":
        inner = lbl(p) + ('<svg class="curve" viewBox="0 0 940 380">\n'
                          '<line x1="0" y1="350" x2="940" y2="350" stroke="#141414" stroke-width="4" opacity=".25"/>\n'
                          '<path class="cl" d="M0,300 C120,295 200,290 260,120 C300,20 340,30 380,90 C470,230 560,250 940,262" '
                          'fill="none" stroke="#141414" stroke-width="12" stroke-linecap="round"/>\n'
                          '<circle class="d1" cx="318" cy="48" r="16" fill="#fff" stroke="#141414" stroke-width="6"/>\n'
                          '<circle class="d2" cx="934" cy="262" r="16" fill="#fff" stroke="#141414" stroke-width="6"/></svg>'
                          f'<div class="tag t1" style="left:388px;top:168px">{esc(p["peak_label"])}</div>'
                          f'<div class="tag t2" style="right:40px;top:292px">{esc(p["end_label"])}</div>')
        comp.panel(cid, s, e, keep=c.get('_keep', (False, False)), inner=inner)
        pk, en = s + p["peak_at"], s + p["end_at"]
        J(f'{{ const L = document.querySelector("#{cid} .cl").getTotalLength();\n'
          f'tl.fromTo("#{cid} .cl", {{ strokeDasharray: L, strokeDashoffset: L }}, {{ strokeDashoffset: L * 0.55, duration: 0.9, '
          f'ease: "power2.out" }}, {f3(pk - 0.85)});\n'
          f'tl.to("#{cid} .cl", {{ strokeDashoffset: 0, duration: 1.0, ease: "power2.inOut" }}, {f3(en - 1.0)}); }}')
        for d, tg, a in (("d1", "t1", pk), ("d2", "t2", en)):
            J(f'tl.fromTo("#{cid} .{d}", {{ scale: 0, transformOrigin: "50% 50%" }}, {{ scale: 1, duration: 0.3, '
              f'ease: "back.out(3)" }}, {f3(a - 0.05)});')
            J(f'tl.fromTo("#{cid} .{tg}", {{ scale: 0 }}, {{ scale: 1, duration: 0.35, ease: "back.out(2)" }}, {f3(a)});')
            comp.click(a + 0.033)
    elif t == "portrait":
        img = Path(p["image"])
        shutil.copy(img, assets_dir / "img" / img.name)
        comp.els.append(f'<div id="{cid}" class="clip portrait" data-start="{f3(s)}" data-duration="{f3(e - s)}" '
                        f'data-track-index="2">\n<div class="pdisc"></div><div class="pphoto"><img src="assets/img/{esc(img.name)}"/>'
                        f'</div>\n<div class="pname">{esc(p["name"])}</div><div class="prole"><span>{esc(p["role"])}</span></div></div>')
        J(f'tl.fromTo("#{cid}", {{ yPercent: 100 }}, {{ yPercent: 0, duration: 0.45, ease: "power4.out" }}, {f3(s)});')
        J(f'tl.fromTo("#{cid} .pdisc", {{ scale: 0.3 }}, {{ scale: 1, duration: 0.7, ease: "power3.out" }}, {f3(s + 0.1)});')
        J(f'tl.fromTo("#{cid} .pphoto", {{ scale: 0.6, rotation: -8, opacity: 0 }}, {{ scale: 1, rotation: -3, opacity: 1, '
          f'duration: 0.55, ease: "back.out(1.8)" }}, {f3(s + 0.2)});')
        J(f'tl.fromTo("#{cid} .pname", {{ y: 60, opacity: 0 }}, {{ y: 0, opacity: 1, duration: 0.4, ease: "power4.out" }}, {f3(s + 0.4)});')
        J(f'tl.fromTo("#{cid} .prole span", {{ scaleX: 0 }}, {{ scaleX: 1, duration: 0.35, ease: "power4.out" }}, {f3(s + 0.7)});')
        J(f'tl.to("#{cid}", {{ yPercent: -100, duration: 0.45, ease: "power4.in" }}, {f3(e)});')
        J(f'tl.to("#capplate", {{ opacity: 1, duration: 0.2 }}, {f3(s + 0.2)});')
        J(f'tl.to("#capplate", {{ opacity: 0, duration: 0.2 }}, {f3(e + 0.1)});')
        comp.sound("whoosh_a", s - 0.197, 0.5, 2.3)
        comp.sound("whoosh_b", e - 0.077, 1.6)
    else:  # PIL card from broll_cards, shown on a framed screen
        from modules.broll_cards import render_card
        name = f"card_{t}_{s:.1f}.mp4"
        render_card(t, p, e - s, workdir / name)
        shutil.copy(workdir / name, assets_dir / "cards" / name)
        comp.els.append(f'<div id="{cid}w" class="screen"><video id="{cid}" class="clip" src="assets/cards/{name}" '
                        f'data-start="{f3(s)}" data-duration="{f3(e - s)}" data-track-index="7" muted playsinline></video></div>')
        comp.shrink(s, e)
        J(f'tl.fromTo("#{cid}w", {{ y: 160, opacity: 0 }}, {{ y: 0, opacity: 1, duration: 0.5, ease: "power4.out", '
          f'immediateRender: false }}, {f3(s + 0.1)});')
        J(f'tl.to("#{cid}w", {{ y: 60, opacity: 0, duration: 0.25, ease: "power3.in" }}, {f3(e - 0.05)});')
        comp.sound("whoosh_a", s - 0.247, 0.5, 2.3)
        comp.sound("whoosh_b", e - 0.077, 1.6)


# ------------------------------------------------------------ compose ----
def build_html(plan, words, dur, workdir, hf):
    assets = hf / "assets"
    for d in ("img", "cards"):
        (assets / d).mkdir(parents=True, exist_ok=True)
    comp = Comp()
    cards = sorted(plan["cards"], key=lambda c: c["start"])
    panel = lambda c: c and c["template"] != "portrait"
    for i, c in enumerate(cards):
        prev = cards[i - 1] if i else None
        nxt = cards[i + 1] if i + 1 < len(cards) else None
        c["_keep"] = (bool(panel(c) and panel(prev) and c["start"] - prev["end"] < 0.6),
                      bool(panel(c) and panel(nxt) and nxt["start"] - c["end"] < 0.6))
    for i, c in enumerate(cards):
        card(comp, f"c{i + 3}", c, workdir, assets)

    # Hook, pops, CTA
    hook = plan["hook"]
    comp.els.append(f'<div id="hook" class="clip" data-start="0" data-duration="{HOOK_SECONDS}" data-track-index="6">'
                    f'<div id="hook1">{esc(hook[0])}</div><div id="hook2"><span>{esc(hook[1])}</span></div></div>')
    comp.js += ['tl.fromTo("#hook1", { y: -40, opacity: 0 }, { y: 0, opacity: 1, duration: 0.35, ease: "power4.out" }, 0.05);',
                'tl.fromTo("#hook2 span", { scaleX: 0 }, { scaleX: 1, duration: 0.35, ease: "back.out(1.6)" }, 0.2);',
                f'tl.to("#hook", {{ opacity: 0, y: -30, duration: 0.2, ease: "power3.in" }}, {HOOK_SECONDS - 0.2:.2f});']
    comp.click(0.283)
    for i, pop in enumerate(plan.get("pops", [])):
        img = Path(pop["image"])
        shutil.copy(img, assets / "img" / img.name)
        pid, a, pd = f"pop{i}", pop["at"], pop.get("dur", 1.8)
        cls = "stk card" if pop.get("card") else "stk"
        comp.els.append(f'<div id="{pid}" class="clip pop" data-start="{f3(a - 0.02)}" data-duration="{f3(pd)}" '
                        f'data-track-index="3" style="left:{pop.get("x", 750)}px"><div class="{cls}">'
                        f'<img src="assets/img/{esc(img.name)}" style="width:{pop.get("width", 200)}px"/></div></div>')
        comp.js += [f'tl.fromTo("#{pid} .stk", {{ scale: 0, rotation: -24 }}, {{ scale: 1, rotation: -6, duration: 0.42, '
                    f'ease: "back.out(2.2)" }}, {f3(a)});',
                    f'tl.to("#{pid} .stk", {{ scale: 0, rotation: 8, duration: 0.18, ease: "power3.in" }}, {f3(a + pd - 0.2)});']
        comp.click(a + 0.133)
    if plan.get("cta", True):
        cs = dur - CTA_SECONDS
        comp.els.append(f'<div id="cta" class="clip" data-start="{f3(cs)}" data-duration="{CTA_SECONDS}" data-track-index="6">'
                        '<div id="ctain"><div id="cta1">Abonne-toi</div><div id="cta2">pour d\'autres épisodes de '
                        '<b>Génération IA</b></div></div></div>')
        comp.js.append(f'tl.fromTo("#ctain", {{ scale: 0.6, y: -30, opacity: 0 }}, {{ scale: 1, y: 0, opacity: 1, '
                       f'duration: 0.45, ease: "back.out(1.8)" }}, {f3(cs + 0.05)});')
        comp.click(cs + 0.233)

    # Captions: position follows what is on screen at each moment.
    cap_top = int(plan["framing"]["guest"].get("caption_y", 0.78) * H) - 50

    def place(t):
        for c in cards:
            if c["start"] <= t < c["end"]:
                return (PORTRAIT_CAP_TOP, 1.0) if c["template"] == "portrait" else (PANEL_CAP_TOP, PANEL_CAP_SCALE)
        return cap_top, 1.0

    bounds = sorted({x for c in cards for x in (c["start"], c["end"])})
    fixes, big = plan.get("fixes", {}), plan.get("big", [])
    words = [{**w, "word": clean(w["word"], fixes)} for w in words if clean(w["word"], fixes)]
    groups = group_words(words)
    caps, cap_js, n = [], [], 0
    for gi, g in enumerate(groups):
        gs = max(0.0, g[0]["start"])
        nxt = groups[gi + 1][0]["start"] if gi + 1 < len(groups) else dur
        ge = min(nxt, g[-1]["end"] + 0.25, dur)
        ge = max(ge, gs + 0.2)
        k, is_big = keyword(g, big)
        # Split a caption that spans a card edge so each part sits where the screen needs it.
        pieces = [gs, *[b for b in bounds if gs + 0.05 < b < ge - 0.05], ge]
        for ps, pe in zip(pieces, pieces[1:]):
            top, scale = place(ps + 0.01)
            gid = f"g{n}"
            n += 1
            spans = []
            for i, w in enumerate(g):
                if i == k:
                    spans.append(f'<span class="w kw{" big" if is_big else ""}"><span class="pill" id="{gid}p"></span>'
                                 f'<span class="t" id="{gid}t">{esc(w["word"])}</span></span>')
                else:
                    spans.append(f'<span class="w">{esc(w["word"])}</span>')
            caps.append(f'<div class="cap clip" id="{gid}" data-start="{f3(ps)}" data-duration="{f3(pe - ps)}" '
                        f'data-track-index="5" style="top:{top}px"><div class="capin" id="{gid}i" style="--s:{scale}">'
                        f'{" ".join(spans)}</div></div>')
            cap_js.append(f'capIn("#{gid}i",{f3(ps)},{f3(pe)},{scale});')
            if k is not None:
                at = max(ps, g[k]["start"]) + 0.05
                cap_js.append(f'pill("#{gid}p","#{gid}t",{f3(at)},{"true" if is_big else "false"});')

    if not plan.get("sfx", False):  # Guillaume 2026-12-03: no whooshes, no clicks
        comp.sfx = []
    audio = []
    for i, (name, at, vol, ms) in enumerate(sorted(comp.sfx, key=lambda x: x[1])):
        audio.append(f'<audio id="s{i + 1}" class="clip" src="assets/sfx/{name}.mp3" data-start="{f3(at)}" '
                     f'data-duration="{0.29 if name == "click" else 0.9}" data-media-start="{ms}" data-volume="{vol}" '
                     f'data-track-index="{9 + i % 3}"></audio>')

    css = (SKILL / "assets" / "composition.css").read_text()
    body = "\n".join([
        f'<div id="root" data-composition-id="main" data-start="0" data-duration="{f3(dur)}" data-width="{W}" data-height="{H}">',
        f'<div id="vwrap"><video id="base" class="clip" src="assets/base.mp4" data-start="0" data-duration="{f3(dur)}"\n'
        f'  data-has-audio="true" data-track-index="0" playsinline></video></div>',
        '<div id="capplate"></div>', *comp.els, '<div id="caps" data-track-kind="captions">', *caps, '</div>', *audio, '</div>'])
    js = "\n".join([
        "const tl = gsap.timeline({ paused: true });",
        'tl.set("#vwrap", { scale: 1, y: 0, borderRadius: 0, boxShadow: "0 0 0 0px rgba(0,0,0,0)" }, 0);',
        'tl.set("#capplate", { opacity: 0 }, 0);',
        "function capIn(sel, s, e, k) {",
        '  tl.fromTo(sel, { opacity: 0, y: 26, scale: 0.94 * k }, { opacity: 1, y: 0, scale: k, duration: 0.16, ease: "power3.out" }, s);',
        '  tl.to(sel, { opacity: 0, duration: 0.08, ease: "power2.in" }, e - 0.08);',
        "}",
        "function pill(p, t, at, big) {",
        '  tl.fromTo(p, { scaleX: 0 }, { scaleX: 1, duration: 0.2, ease: "back.out(2)" }, at - 0.03);',
        '  tl.fromTo(t, { color: "#ffffff", textShadow: "0 3px 0 rgba(0,0,0,.35), 0 0 18px rgba(0,0,0,.45)" },',
        '    { color: "#141414", textShadow: "0 0 0 rgba(0,0,0,0)", duration: 0.08 }, at + 0.03);',
        "  if (big) tl.fromTo(t, { scale: 1 }, { scale: 1.12, duration: 0.14, yoyo: true, repeat: 1 }, at);",
        "}", *comp.js, *cap_js, 'window.__timelines["main"] = tl;'])
    (hf / "index.html").write_text(
        '<!doctype html>\n<html lang="fr">\n<head>\n<meta charset="UTF-8" />\n'
        f'<meta name="viewport" content="width={W}, height={H}" />\n'
        '<script src="https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js"></script>\n'
        f"<style>\n{css}</style>\n</head>\n<body>\n{body}\n<script>\n{js}\n</script>\n</body>\n</html>\n")


def thumbnail(plan, base, start_rel, out):
    """Cover: a clean base frame with the two-line hook in the middle (Anton, orange band)."""
    from PIL import Image, ImageDraw, ImageFont
    frame = out.with_suffix(".frame.png")
    sc.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-ss", f"{max(0, start_rel):.3f}", "-i", str(base),
            "-frames:v", "1", str(frame)])
    im = Image.open(frame).convert("RGB")
    d = ImageDraw.Draw(im)
    f = ImageFont.truetype(str(ASSETS / "fonts/Anton-Regular.ttf"), 120)
    l1, l2 = plan["hook"]
    y = 230
    w1 = d.textlength(l1, font=f)
    d.text(((W - w1) / 2 + 6, y + 6), l1, font=f, fill="#141414")
    d.text(((W - w1) / 2, y), l1, font=f, fill="white")
    w2 = d.textlength(l2, font=f)
    y2 = y + 160
    d.rounded_rectangle(((W - w2) / 2 - 32, y2 - 6, (W + w2) / 2 + 32, y2 + 170), radius=22, fill="#FDB95A")
    d.text(((W - w2) / 2, y2), l2, font=f, fill="#141414")
    im.save(out, quality=92)
    frame.unlink()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("plan")
    ap.add_argument("out_dir")
    ap.add_argument("--tighten", type=float, default=0.4)
    ap.add_argument("--no-render", action="store_true")
    a = ap.parse_args()
    plan = json.load(open(a.plan))
    plan.setdefault("cards", [])
    plan.setdefault("thumbnail_at", plan["start"] + 3)
    out_dir = (Path(a.out_dir) / plan["slug"]).resolve()
    work = out_dir / "work"
    hf = work / "hf"
    if hf.exists():
        shutil.rmtree(hf)
    (hf / "assets").mkdir(parents=True)
    transcript = json.load(open(plan["transcript"]))
    start = sc.snap_cut(plan["source"], transcript, plan["start"], "in")
    end = sc.snap_cut(plan["source"], transcript, plan["end"], "out")
    cuts = [list(c) for c in plan.get("cuts", [])]
    if a.tighten:
        cuts += pause_cuts(transcript, start, end, a.tighten)
    plan["cuts"] = merge_cuts(cuts)
    if plan["cuts"]:
        plan, transcript, start, end = sc.cut_out(plan, transcript, start, end, work)
    plan = {**plan, "cards": [{**c, "start": start if c["start"] - start < 0.8 else c["start"],
                               "end": end if end - c["end"] < 0.8 else c["end"]} for c in plan["cards"]]}
    words = sc.words_in(transcript, start, end)
    shots = sc.build_shots(plan, start, end, words)
    base = hf / "assets" / "base.mp4"
    render_base(plan, start, end, shots, base)
    dur = float(sc.probe_streams(base)["video"])
    rel = lambda x: x - start
    rplan = {**plan, "cards": [{**c, "start": rel(c["start"]), "end": rel(c["end"])} for c in plan["cards"]],
             "pops": [{**p, "at": rel(p["at"])} for p in plan.get("pops", [])]}
    rwords = [{**w, "start": rel(w["start"]), "end": rel(w["end"])} for w in words]
    for sub in ("sfx", "fonts"):
        shutil.copytree(ASSETS / sub, hf / "assets" / sub)
    build_html(rplan, rwords, dur, work, hf)
    (out_dir / f"{plan['slug']}.plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1))
    thumbnail(plan, base, rel(plan.get("thumbnail_at", start + 3)), out_dir / f"{plan['slug']}.jpg")
    if a.no_render:
        print(hf / "index.html")
        return
    final = out_dir / f"{plan['slug']}.mp4"
    with open(out_dir.parent / f"{plan['slug']}.log", "w") as log:
        subprocess.run(["npx", "-y", "hyperframes@0.9.23", "render", str(hf), "-o", str(work / "motion.mp4")],
                       check=True, stdout=log, stderr=subprocess.STDOUT, cwd=hf)
    shutil.copy(work / "motion.mp4", final)
    sc.check_tracks(final)
    print(json.dumps({"video": str(final), "duration": round(dur, 2), "thumbnail": str(out_dir / f"{plan['slug']}.jpg")}))


if __name__ == "__main__":
    main()
