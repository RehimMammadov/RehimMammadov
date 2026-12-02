"""
svgkit — a tiny typesetting + SVG toolkit for the profile's generated graphics.

Text is shaped with HarfBuzz (kerning, ligatures) and converted to outlines,
so every visitor sees the exact typefaces without any font loading. Each
unique glyph is stored once in <defs> and placed with <use>, which keeps the
files small.
"""
from __future__ import annotations

import os
import urllib.request
from dataclasses import dataclass, field

import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen

HERE = os.path.dirname(os.path.abspath(__file__))
FONT_DIR = os.path.join(HERE, "fonts")

# Google Fonts repository, pinned so builds are reproducible (all fonts are SIL OFL 1.1).
GF_COMMIT = "38f49ace70adb7c6cfa5953562eba3fd59a01cb7"
GF = f"https://raw.githubusercontent.com/google/fonts/{GF_COMMIT}/ofl"
FONT_SOURCES = {
    "InterTight[wght].ttf": f"{GF}/intertight/InterTight%5Bwght%5D.ttf",
    "InstrumentSerif-Italic.ttf": f"{GF}/instrumentserif/InstrumentSerif-Italic.ttf",
    "JetBrainsMono[wght].ttf": f"{GF}/jetbrainsmono/JetBrainsMono%5Bwght%5D.ttf",
}


def font_path(name: str) -> str:
    path = os.path.join(FONT_DIR, name)
    if not os.path.exists(path):
        os.makedirs(FONT_DIR, exist_ok=True)
        print(f"  fetching {name}")
        urllib.request.urlretrieve(FONT_SOURCES[name], path)
    return path


def num(v: float) -> str:
    """Compact number formatting for SVG attributes."""
    r = round(v, 2)
    if r == int(r):
        return str(int(r))
    return f"{r:.2f}".rstrip("0").rstrip(".")


class Typeface:
    """One font file at one variation instance."""

    _counter = 0

    def __init__(self, file: str, wght: float | None = None):
        blob = hb.Blob.from_file_path(font_path(file))
        self.face = hb.Face(blob)
        self.font = hb.Font(self.face)
        if wght is not None:
            self.font.set_variations({"wght": wght})
        self.upem = self.face.upem
        Typeface._counter += 1
        self.key = "abcdefghijklmnop"[Typeface._counter - 1]
        self._paths: dict[int, str] = {}

    def glyph_path(self, gid: int) -> str:
        if gid not in self._paths:
            pen = SVGPathPen(None, ntos=lambda v: str(round(v)))
            self.font.draw_glyph_with_pen(gid, pen)
            self._paths[gid] = pen.getCommands()
        return self._paths[gid]

    def shape(self, text: str, features=None):
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        hb.shape(self.font, buf, features or {"kern": True, "liga": True})
        return list(zip(buf.glyph_infos, buf.glyph_positions))

    def glyph_id(self, char: str) -> int:
        return self.shape(char)[0][0].codepoint

    def extents(self, gid: int):
        return self.font.get_glyph_extents(gid)


@dataclass
class Run:
    """A shaped line of text, positioned in font units (before scaling)."""
    face: Typeface
    glyphs: list  # (gid, x, y) in font units
    advance: float  # font units
    size: float
    clusters: list = field(default_factory=list)  # source char index per glyph

    def x_of(self, char_index: int) -> float:
        """Pen position (px) of the glyph that renders text[char_index]."""
        for (gid, x, _), c in zip(self.glyphs, self.clusters):
            if c == char_index:
                return x * self.k
        raise ValueError(char_index)

    @property
    def k(self) -> float:
        return self.size / self.face.upem

    @property
    def width(self) -> float:
        return self.advance * self.k

    def ink_bounds(self):
        """(xmin, xmax) of the inked area in px relative to the run origin."""
        xs = []
        for gid, x, _ in self.glyphs:
            e = self.face.extents(gid)
            if e is None or e.width == 0:
                continue
            xs += [x + e.x_bearing, x + e.x_bearing + e.width]
        if not xs:
            return 0.0, 0.0
        return min(xs) * self.k, max(xs) * self.k


def shape(face: Typeface, text: str, size: float, tracking: float = 0.0, features=None) -> Run:
    """tracking is in em (e.g. 0.08 = +8%)."""
    glyphs, clusters, x = [], [], 0.0
    track = tracking * face.upem
    shaped = face.shape(text, features)
    for i, (info, pos) in enumerate(shaped):
        glyphs.append((info.codepoint, x + pos.x_offset, pos.y_offset))
        clusters.append(info.cluster)
        x += pos.x_advance + (track if i < len(shaped) - 1 else 0)
    return Run(face, glyphs, x, size, clusters)


def wrap(face: Typeface, text: str, size: float, max_width: float, tracking: float = 0.0) -> list[str]:
    """Greedy line breaking on spaces, measured with real glyph advances."""
    lines, cur = [], ""
    for word in text.split(" "):
        trial = f"{cur} {word}".strip()
        if cur and shape(face, trial, size, tracking).width > max_width:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines


@dataclass
class Svg:
    width: float
    height: float
    title: str = ""
    css: str = ""
    body: list = field(default_factory=list)
    _defs: dict = field(default_factory=dict)

    # ---- primitives -------------------------------------------------
    def add(self, s: str):
        self.body.append(s)

    def text(self, run: Run, x: float, y: float, fill: str, anchor: str = "start",
             cls: str = "", extra: str = "") -> float:
        """Place a run with its baseline at y. Returns the drawn width."""
        if anchor == "end":
            x -= run.width
        elif anchor == "middle":
            x -= run.width / 2
        k = run.k
        uses = []
        for gid, gx, gy in run.glyphs:
            d = run.face.glyph_path(gid)
            if not d:
                continue  # spaces
            gid_ref = f"{run.face.key}{gid}"
            self._defs[gid_ref] = d
            ystr = f' y="{num(gy)}"' if gy else ""
            uses.append(f'<use href="#{gid_ref}" x="{num(gx)}"{ystr}/>')
        c = f' class="{cls}"' if cls else ""
        self.add(f'<g{c} fill="{fill}" transform="matrix({k:.5f} 0 0 {-k:.5f} {num(x)} {num(y)})"{extra}>'
                 + "".join(uses) + "</g>")
        return run.width

    def rect(self, x, y, w, h, fill="none", rx=0, stroke=None, sw=1, extra=""):
        s = f' stroke="{stroke}" stroke-width="{num(sw)}"' if stroke else ""
        r = f' rx="{num(rx)}"' if rx else ""
        self.add(f'<rect x="{num(x)}" y="{num(y)}" width="{num(w)}" height="{num(h)}"{r} fill="{fill}"{s}{extra}/>')

    def line(self, x1, y1, x2, y2, stroke, sw=1, extra=""):
        self.add(f'<path d="M{num(x1)} {num(y1)}L{num(x2)} {num(y2)}" stroke="{stroke}" stroke-width="{num(sw)}"{extra}/>')

    def circle(self, cx, cy, r, fill, extra=""):
        self.add(f'<circle cx="{num(cx)}" cy="{num(cy)}" r="{num(r)}" fill="{fill}"{extra}/>')

    def image(self, x, y, w, h, href, extra=""):
        self.add(f'<image x="{num(x)}" y="{num(y)}" width="{num(w)}" height="{num(h)}" href="{href}"{extra}/>')

    def path(self, d, fill="none", stroke=None, sw=1, extra=""):
        s = f' stroke="{stroke}" stroke-width="{num(sw)}"' if stroke else ""
        self.add(f'<path d="{d}" fill="{fill}"{s}{extra}/>')

    # ---- output -----------------------------------------------------
    def render(self) -> str:
        defs = "".join(f'<path id="{k}" d="{d}"/>' for k, d in sorted(self._defs.items()))
        style = f"<style>{self.css}</style>" if self.css else ""
        title = f"<title>{escape(self.title)}</title>" if self.title else ""
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{num(self.width)}" height="{num(self.height)}" '
                f'viewBox="0 0 {num(self.width)} {num(self.height)}" fill="none" role="img">'
                f'{title}{style}<defs>{defs}</defs>{"".join(self.body)}</svg>')


def escape(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
