#!/usr/bin/env python3
"""
Builds every graphic used by README.md into assets/, in dark and light.

    pip install uharfbuzz fonttools cairosvg pillow
    python scripts/build_assets.py

All words that appear in the graphics live in CONTENT below: edit there, re-run, commit
(or just push — .github/workflows/assets.yml rebuilds on changes to this file or /icons).
Fonts (SIL OFL) are fetched on first run from the Google Fonts repository.

Design language — "spec sheet":
  * one artboard width (1200), so every graphic scales alike
  * Inter Tight for display, Instrument Serif Italic for voice, JetBrains Mono for data
  * hairline rules with ruler ticks; a single signal colour (mint) used as "the dot"
"""
from __future__ import annotations

import base64
import datetime
import io
import json
import os
import re
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from svgkit import Svg, Typeface, num, shape, wrap  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets")
ICONS = os.path.join(ROOT, "icons")

# --------------------------------------------------------------------------- content
CONTENT = {
    "name": "Rahim Mammadov",
    "role": "Software Engineer",
    "city": "Baku",
    "coords": "40.41°N 49.87°E",
    "manifesto": ["Clean UI", "Scalable systems", "Continuous growth"],
    "facts": [
        ("STACK", "Next.js · NestJS · Docker + Kubernetes · AWS"),
        ("FOCUS", "Design systems · Testing · Performance"),
        ("STATUS", "Open to opportunities"),
    ],
    "sections": {
        "experience": ("01", "Experience", "5 ROLES · 2023 → 2026"),
        "stack": ("02", "Stack", "TOOLS I WORK WITH"),
        "process": ("03", "Process", "HOW I SHIP"),
        "activity": ("04", "Activity", "UPDATED BY GITHUB ACTIONS"),
    },
    # (company, role, start (year, month), end (year, month) or None for a current role) — most recent first
    "roles": [
        ("Nufuz AI", "Frontend Developer", (2026, 8), None),
        ("Qala Insurance", "Frontend Developer", (2025, 11), (2026, 7)),
        ("Qala Life Insurance", "Frontend Developer", (2024, 7), (2026, 7)),
        ("GoldenPay OJSC", "Frontend Developer", (2024, 2), (2024, 5)),
        ("Bamper Az", "Full-Stack Developer", (2023, 9), (2024, 2)),
    ],
    # Row labels for the stack icon rows in README.md (the icons themselves are <img> tags there)
    "toolbox": ["FRONTEND", "STATE & DATA", "STYLING & UI", "TESTING & QUALITY", "MOBILE",
                "BACKEND",
                "DATABASES", "DEVOPS & CLOUD", "WORKFLOW"],
    "pipelines": {
        "frontend": [("COMMIT", "Git"), ("LINT", "ESLint"), ("TYPE-CHECK", "TypeScript"), ("UNIT", "Jest · Vitest"),
                     ("E2E", "Playwright"), ("BUILD", "Docker"), ("DEPLOY", "Vercel")],
        "backend": [("COMMIT", "Git"), ("LINT", "ESLint"), ("TYPE-CHECK", "TypeScript"), ("UNIT", "Jest"),
                    ("BUILD", "Docker"), ("ORCHESTRATE", "Kubernetes"), ("DEPLOY", "AWS")],
    },
    "philosophy": "The best code is the code you never had to write — and the code you did write should be tested.",
    "footer": {
        "headline": "Let’s talk",
        "lines": ["rehim.m04@gmail.com", "BAKU, AZERBAIJAN · UTC+4"],
        "signoff": "BUILT WITH CARE · TESTED WITH INTENT · SHIPPED THROUGH CI",
    },
    "buttons": {"email": ("Email", True), "linkedin": ("LinkedIn", False), "portfolio": ("Portfolio", False)},
}

# --------------------------------------------------------------------------- tokens
THEMES = {
    "dark": SimpleNamespace(fg="#E6EDF3", fg2="#9198A1", fg3="#656C76", hair="#30363D",
                            acc="#2BDE98", ink="#2BDE98", on_acc="#0D1117", track="#21262D"),
    "light": SimpleNamespace(fg="#1F2328", fg2="#59636E", fg3="#8C959F", hair="#D1D9E0",
                             acc="#1FCB8A", ink="#0A7A52", on_acc="#0D1117", track="#EAEEF2"),
}
DESKTOP, PHONE = 1200, 600

INTER, MONO, SERIF = "InterTight[wght].ttf", "JetBrainsMono[wght].ttf", "InstrumentSerif-Italic.ttf"
F = SimpleNamespace(
    display=Typeface(INTER, 720),
    title=Typeface(INTER, 620),
    medium=Typeface(INTER, 520),
    mono=Typeface(MONO, 500),
    serif=Typeface(SERIF),
)

REDUCED_MOTION = "@media (prefers-reduced-motion:reduce){*{animation:none!important}}"
PING = ("@keyframes ping{0%{transform:scale(1);opacity:.5}75%,100%{transform:scale(2.6);opacity:0}}"
        ".ping{transform-box:fill-box;transform-origin:center;animation:ping 2.8s cubic-bezier(0,0,.2,1) infinite}")
MONTHS = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()


# --------------------------------------------------------------------------- helpers
def ruler(s: Svg, t, y: float, ticks: bool = True):
    """Full-width hairline with ruler ticks — the recurring 'spec sheet' rule."""
    s.line(0, y + .5, s.width, y + .5, t.hair)
    if ticks:
        d = "".join(f"M{x + .5} {y}v{10 if x % 120 == 0 else 5}" for x in range(0, int(s.width) + 1, 24))
        s.path(d, stroke=t.hair)


def mono(s: Svg, text: str, x: float, y: float, fill: str, anchor="start", size=17):
    return s.text(shape(F.mono, text, size, .1), x, y, fill, anchor=anchor)


def dotted(s: Svg, face, text: str, size: float, x: float, y: float, t, tracking=0.0, period="."):
    """Text followed by a mint full stop — the brand's signature.
    The text's ink (not its side bearing) is aligned to x, so big type sits flush with the grid."""
    run = shape(face, text + period, size, tracking)
    x -= run.ink_bounds()[0]
    body = shape(face, text, size, tracking)
    s.text(body, x, y, t.fg)
    s.text(shape(face, period, size), x + run.glyphs[-1][1] * run.k, y, t.acc)
    return body.width


def fit(face, text: str, width: float, tracking: float) -> float:
    """Font size at which the inked width of text equals width."""
    x0, x1 = shape(face, text, 100, tracking).ink_bounds()
    return 100 * width / (x1 - x0)


def tittle(face: Typeface, size: float):
    """Centre (x, y up) and radius, in px, of the dot on a lowercase i."""
    from fontTools.pens.recordingPen import RecordingPen
    rp = RecordingPen()
    face.font.draw_glyph_with_pen(face.glyph_id("i"), rp)
    contours, cur = [], []
    for op, pts in rp.value:
        cur += list(pts)
        if op in ("closePath", "endPath"):
            contours.append(cur)
            cur = []
    top = max(contours, key=lambda c: min(p[1] for p in c))
    xs, ys = [p[0] for p in top], [p[1] for p in top]
    k = size / face.upem
    return (min(xs) + max(xs)) / 2 * k, (min(ys) + max(ys)) / 2 * k, (max(xs) - min(xs)) / 2 * k


NOW = (datetime.date.today().year, datetime.date.today().month)  # where a current role's bar ends


def fmt(ym) -> str:
    return "PRESENT" if ym is None else f"{MONTHS[ym[1] - 1]} {ym[0]}"


_icon_cache: dict[tuple, str] = {}


def icon_href(name: str, px: int) -> str:
    """Embed an icon from /icons as a data URI (SVG when small, else a crisp PNG)."""
    key = (name, px)
    if key not in _icon_cache:
        raw = open(os.path.join(ICONS, f"{name}.svg"), encoding="utf-8").read()
        svg = re.sub(r"(\d+\.\d)\d+", r"\1", re.sub(r">\s+<", "><", raw.strip()))
        if len(svg) <= 10_000:
            href = "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()
        else:
            import cairosvg
            from PIL import Image
            png = cairosvg.svg2png(bytestring=raw.encode(), output_width=px * 3, output_height=px * 3)
            img = Image.open(io.BytesIO(png)).convert("RGBA")
            out = io.BytesIO()
            img.quantize(colors=128, method=Image.Quantize.FASTOCTREE).save(out, "PNG", optimize=True)
            href = "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()
        _icon_cache[key] = href
    return _icon_cache[key]


def ping_dot(s: Svg, x, y, r, t):
    s.circle(x, y, r, t.acc, ' class="ping"')
    s.circle(x, y, r, t.acc)


# --------------------------------------------------------------------------- graphics
W = DESKTOP


def hero(t) -> Svg:
    c = CONTENT
    s = Svg(W, 0, f"{c['name']} — {c['role']}")
    s.css = PING + REDUCED_MOTION
    mono(s, c["role"].upper(), 0, 20, t.fg2, size=15)
    mono(s, f"{c['city'].upper()} · {c['coords']}", W, 20, t.fg2, "end", 15)
    ruler(s, t, 40)
    # The name, set edge to edge; the dot of the i is the signal light.
    text = c["name"].replace("i", "ı", 1)  # dotless ı (an Azerbaijani letter), so the dot can be drawn in mint
    size = fit(F.display, text, W, -.035)
    run = shape(F.display, text, size, -.035)
    ink0 = run.ink_bounds()[0]
    base = 40 + 34 + size * .73
    s.text(run, -ink0, base, t.fg)
    cx, cy, r = tittle(F.display, size)
    ping_dot(s, -ink0 + run.x_of(text.index("ı")) + cx, base - cy, r * 1.05, t)
    rule = base + 36
    ruler(s, t, rule, ticks=False)
    # manifesto (left) and a three-row datasheet (right) on one baseline grid
    first, step = rule + 56, 50
    for i, line in enumerate(c["manifesto"]):
        dotted(s, F.serif, line, 44, 0, first + i * step, t)
    tx, vx = 680, 800
    for i, (label, value) in enumerate(c["facts"]):
        y = first + i * step
        mono(s, label, tx, y - 2, t.fg2, size=14)
        x = vx
        if label == "STATUS":
            ping_dot(s, x + 5, y - 6.5, 5, t)
            x += 18
        run = shape(F.medium, value, 18, -.005)
        if x + run.width > W:  # shrink long values to fit the column
            run = shape(F.medium, value, 18 * (W - x) / run.width, -.005)
        s.text(run, x, y, t.fg)
        if i < len(c["facts"]) - 1:
            s.line(tx, y + 19.5, W, y + 19.5, t.hair)
    bottom = first + 2 * step + 32
    ruler(s, t, bottom, ticks=False)
    s.height = bottom + 16
    return s


def section(t, key) -> Svg:
    no, title, note = CONTENT["sections"][key]
    s = Svg(W, 120, f"{no} — {title}")
    mono(s, no, 0, 20, t.ink, size=15)
    mono(s, note, W, 20, t.fg2, anchor="end", size=15)
    dotted(s, F.title, title, 52, 0, 86, t, tracking=-.02)
    ruler(s, t, 106)
    return s


def timeline(t) -> Svg:
    roles = CONTENT["roles"]
    start = min(r[2] for r in roles)
    end = max(r[3] or NOW for r in roles)
    total = (end[0] - start[0]) * 12 + end[1] - start[1] + 1
    cx0, cx1 = 300, W - 12
    pm = (cx1 - cx0) / total
    mx = lambda ym, eom=False: cx0 + ((ym[0] - start[0]) * 12 + ym[1] - start[1] + (1 if eom else 0)) * pm
    row_h, top = 68, 38
    h = top + row_h * len(roles) + 4
    s = Svg(W, h, "Career timeline, 2023 to 2026")
    mono(s, "TIMELINE", 0, 18, t.fg2, size=13)
    for y in range(start[0], end[0] + 1):
        a = mx((y, 1)) if y > start[0] else cx0
        b = mx((y, 12), True) if y < end[0] else cx1
        mono(s, str(y), (a + b) / 2, 18, t.fg2, anchor="middle", size=13)
        if y > start[0]:
            s.line(a, 28, a, h - 4, t.hair, extra=' stroke-dasharray="2 6"')
    s.line(0, top - .5, W, top - .5, t.hair)
    for i, (company, role, a, b) in enumerate(roles):
        y = top + i * row_h
        latest = i == 0
        s.text(shape(F.title, company, 20, -.01), 0, y + 30, t.fg)
        mono(s, role.upper(), 0, y + 52, t.fg2, size=12)
        x0, x1 = mx(a), mx(b or NOW, True)
        label = f"{fmt(a)} — {fmt(b)}"
        fits = x0 + shape(F.mono, label, 12, .1).width <= W
        mono(s, label, x0 if fits else W, y + 28, t.ink if latest else t.fg2, "start" if fits else "end", 12)
        by = y + 45
        s.line(cx0, by, cx1, by, t.track, sw=2)
        s.add(f'<path d="M{num(x0 + 5)} {by}H{num(x1 - 5)}" stroke="{t.acc if latest else t.fg2}" '
              f'stroke-width="10" stroke-linecap="round"/>')
        if latest:
            s.circle(x1 - 5, by, 9, t.acc)
            s.circle(x1 - 5, by, 3.5, t.on_acc)
        s.line(0, y + row_h - .5, W, y + row_h - .5, t.hair)
    return s


def toolbox_label(t, label: str) -> Svg:
    """Fixed-size row label (shown at 170×40 CSS px) that sits inline before a row of icons."""
    s = Svg(170, 40, label.title())
    s.circle(4, 20, 3.5, t.acc)
    s.text(shape(F.mono, label, 11.5, .08), 15, 24.5, t.fg2)
    return s


def pipeline(t, kind) -> Svg:
    stages = CONTENT["pipelines"][kind]
    n = len(stages)
    T, travel = 7.0, .78
    x0, x1, ty = 64, W - 64, 52
    xs = [x0 + i * (x1 - x0) / (n - 1) for i in range(n)]
    s = Svg(W, 124, f"{kind.title()} delivery pipeline: " + ", ".join(f"{a.lower()} ({b})" for a, b in stages))
    rules = [f"@keyframes go{{0%{{transform:translateX(0);opacity:1}}{travel*100:.0f}%{{transform:translateX({x1-x0:.0f}px);opacity:1}}"
             f"{travel*100+6:.0f}%,100%{{transform:translateX({x1-x0:.0f}px);opacity:0}}}}"
             f".pk{{animation:go {T}s cubic-bezier(.45,0,.55,1) infinite}}"]
    for i in range(n):
        at = travel * 100 * i / (n - 1)
        rules.append(f"@keyframes n{i}{{0%,{max(at-.5,0):.1f}%{{fill:transparent}}{at+.5:.1f}%,94%{{fill:{t.acc}}}100%{{fill:transparent}}}}"
                     f".n{i}{{animation:n{i} {T}s linear infinite}}")
    s.css = "".join(rules) + REDUCED_MOTION
    for i, (stage, tool) in enumerate(stages):
        mono(s, stage, xs[i], 18, t.fg2, anchor="middle", size=13)
        s.text(shape(F.medium, tool, 18, -.005), xs[i], 96, t.fg, anchor="middle")
        if i < n - 1:
            s.line(xs[i] + 14, ty, xs[i + 1] - 14, ty, t.hair, sw=1.5)
    for i in range(n):
        s.add(f'<circle class="n{i}" cx="{num(xs[i])}" cy="{ty}" r="8" fill="transparent" '
              f'stroke="{t.acc if i == n - 1 else t.fg2}" stroke-width="1.5"/>')
    s.add(f'<circle class="pk" cx="{x0}" cy="{ty}" r="4.5" fill="{t.acc}"/>')
    s.line(0, 123.5, W, 123.5, t.hair)
    return s


def quote(t) -> Svg:
    text = CONTENT["philosophy"]
    size, lh = 40, 50
    lines = wrap(F.serif, text, size, W - 20)
    top = 82
    s = Svg(W, top + (len(lines) - 1) * lh + 24, text)
    s.circle(5, 14, 5, t.acc)
    mono(s, "PHILOSOPHY", 18, 19, t.fg2, size=14)
    for i, line in enumerate(lines):
        y = top + i * lh
        if i == len(lines) - 1:
            head, last = line.rsplit(" ", 1)
            w = s.text(shape(F.serif, head + " ", size), 0, y, t.fg)
            s.text(shape(F.serif, last, size), w, y, t.ink)
        else:
            s.text(shape(F.serif, line, size), 0, y, t.fg)
    return s


def footer(t) -> Svg:
    f = CONTENT["footer"]
    s = Svg(W, 170, "Let's talk")
    ruler(s, t, 0)
    dotted(s, F.display, f["headline"], 110, 0, 146, t, tracking=-.035)
    for i, line in enumerate(f["lines"]):
        mono(s, line, W, 116 + i * 26, t.fg2, anchor="end", size=15)
    return s


def colophon(t) -> Svg:
    f = CONTENT["footer"]
    s = Svg(W, 36, f["signoff"].title())
    s.line(0, .5, W, .5, t.hair)
    mono(s, f["signoff"], 0, 26, t.fg3, size=13)
    mono(s, CONTENT["name"].upper(), W, 26, t.fg3, anchor="end", size=13)
    return s


def button(t, key) -> Svg:
    label, primary = CONTENT["buttons"][key]
    run = shape(F.title, label, 22, -.005)
    arrow = shape(F.title, "↗", 22)
    pad, gap, h = 26, 10, 56
    w = pad + run.width + gap + arrow.width + pad
    s = Svg(w, h, label)
    if primary:
        s.rect(0, 0, w, h, t.acc, rx=h / 2)
        fg, fg2 = t.on_acc, t.on_acc
    else:
        s.rect(.75, .75, w - 1.5, h - 1.5, "none", rx=(h - 1.5) / 2, stroke=t.hair, sw=1.5)
        fg, fg2 = t.fg, t.fg2
    s.text(run, pad, 36, fg)
    s.text(arrow, pad + run.width + gap, 37.5, fg2)
    return s


# --------------------------------------------------------------------------- atlas
def export_atlas(path: str):
    """Outlines + advances (+ kerning for the sans) of the ASCII range, so
    scripts/languages.mjs can typeset its daily chart in the same fonts without dependencies."""
    chars = [chr(c) for c in range(32, 127)] + ["·", "—", "→"]
    atlas = {}
    for key, face in (("sans", F.medium), ("mono", F.mono)):
        glyphs = {}
        for ch in chars:
            (info, pos), = face.shape(ch)
            glyphs[ch] = {"d": face.glyph_path(info.codepoint), "a": pos.x_advance}
        kern = {}
        if key == "sans":
            for a in chars:
                for b in chars:
                    shaped = face.shape(a + b)
                    if len(shaped) == 2 and shaped[0][1].x_advance != glyphs[a]["a"]:
                        kern[a + b] = shaped[0][1].x_advance - glyphs[a]["a"]
        atlas[key] = {"upem": face.upem, "glyphs": glyphs, "kern": kern}
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"_": "generated by scripts/build_assets.py, do not edit",
                   "themes": {k: vars(v) for k, v in THEMES.items()}, **atlas},
                  fh, separators=(",", ":"), ensure_ascii=False)


# --------------------------------------------------------------------------- build
def slug(label: str) -> str:
    return re.sub(r"[^a-z]+", "-", label.lower()).strip("-")


def main():
    os.makedirs(ASSETS, exist_ok=True)
    jobs = {"hero": hero, "timeline": timeline, "quote": quote, "footer": footer, "colophon": colophon,
            **{f"section-{k}": (lambda t, k=k: section(t, k)) for k in CONTENT["sections"]},
            **{f"pipeline-{k}": (lambda t, k=k: pipeline(t, k)) for k in CONTENT["pipelines"]},
            **{f"btn-{k}": (lambda t, k=k: button(t, k)) for k in CONTENT["buttons"]},
            **{f"tool-{slug(l)}": (lambda t, l=l: toolbox_label(t, l)) for l in CONTENT["toolbox"]}}
    wanted = set()
    for theme, t in THEMES.items():
        for name, fn in jobs.items():
            wanted.add(f"{name}-{theme}.svg")
            with open(os.path.join(ASSETS, f"{name}-{theme}.svg"), "w", encoding="utf-8") as fh:
                fh.write(fn(t).render())
    for stale in set(os.listdir(ASSETS)) - wanted:  # keep the folder in sync with CONTENT
        if stale.endswith(".svg"):
            os.remove(os.path.join(ASSETS, stale))
    size = sum(os.path.getsize(os.path.join(ASSETS, f)) for f in wanted)
    print(f"built {len(wanted)} graphics into assets/ ({size // 1024} KB)")
    export_atlas(os.path.join(ROOT, "scripts", "glyphs.json"))
    print("wrote scripts/glyphs.json (type atlas for languages.mjs)")


if __name__ == "__main__":
    main()