#!/usr/bin/env python3
"""Generate every SVG asset and the README for the Geek-MJ GitHub profile.

Standard library only. Text is converted to vector outlines from SIL Open Font
License fonts (downloaded once into .cache/fonts), so the SVGs render identically
everywhere and need no web fonts.

    python3 scripts/generate-assets.py           # build assets + README
    python3 scripts/generate-assets.py --check   # build, then validate output
    python3 scripts/generate-assets.py --texts   # also list every text run per asset
"""

from __future__ import annotations

import math
import random
import re
import struct
import sys
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

LINKEDIN_URL = "https://www.linkedin.com/in/mahijgosai"
# TODO(owner): replace with the address you want visitors to use.
EMAIL = "gosaimahij@gmail.com"
GAME_URL = "https://fulscreenmario.github.io/"

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
FONT_CACHE = ROOT / ".cache" / "fonts"
FONT_BASE = "https://raw.githubusercontent.com/google/fonts/main/ofl/"

FONTS = {  # key -> path inside google/fonts (all SIL OFL 1.1)
    "serif": "instrumentserif/InstrumentSerif-Regular.ttf",
    "serif-i": "instrumentserif/InstrumentSerif-Italic.ttf",
    "mincho": "shipporiminchob1/ShipporiMinchoB1-ExtraBold.ttf",
    "brush": "yujiboku/YujiBoku-Regular.ttf",
    "mono": "ibmplexmono/IBMPlexMono-Medium.ttf",
    "mono-b": "ibmplexmono/IBMPlexMono-SemiBold.ttf",
    "pixel": "pressstart2p/PressStart2P-Regular.ttf",
    "term": "vt323/VT323-Regular.ttf",
}

CREAM = "#F5F0E6"
INK = "#151515"
ORANGE = "#FF6B35"
OBSIDIAN = "#0D1117"
OFFWHITE = "#E8E6E3"

THEMES = {
    "light": {"name": "light", "paper": CREAM, "ink": INK, "accent": ORANGE, "page": "#FFFFFF"},
    "dark": {"name": "dark", "paper": INK, "ink": OFFWHITE, "accent": ORANGE, "page": OBSIDIAN},
}

QUOTES = [
    "I don't play the odds. I play the man.",
    "I don't have dreams. I have goals.",
    "Work until you no longer have to introduce yourself.",
    "You want to lose small, I want to win big.",
    "I'm against having emotions, not using them.",
    "Loyalty is a two-way street.",
    "Anyone can do my job, but no one can be me.",
    "When you're backed against the wall, break the goddamn thing down.",
]

INTRO = (
    "A taste for the finer details, a mind that never stops questioning, "
    "and an ambition that rarely takes a day off. I value loyalty."
)

INVENTORY = [
    ("PRIMARY", ["Python", "Java", "JavaScript", "SQL"]),
    ("SPECIAL", ["Machine Learning", "Deep Learning", "Data Engineering", "AI Workflows"]),
    ("EQUIPMENT", ["React", "Spring Boot", "PostgreSQL", "Node.js"]),
    ("POWER-UPS", ["Docker", "GitHub Actions", "MongoDB Atlas", "Cloud Deployment"]),
]

REDUCED_MOTION = "@media (prefers-reduced-motion: reduce)"


# ---------------------------------------------------------------------------
# Minimal TrueType reader (glyf outlines -> SVG path data)
# ---------------------------------------------------------------------------


class Font:
    def __init__(self, key: str, path: Path):
        self.key = key
        self.data = data = path.read_bytes()
        n = struct.unpack_from(">H", data, 4)[0]
        self.tables = {}
        for i in range(n):
            tag, _, off, length = struct.unpack_from(">4sIII", data, 12 + 16 * i)
            self.tables[tag.decode("latin1")] = (off, length)
        head = self.tables["head"][0]
        self.upm = struct.unpack_from(">H", data, head + 18)[0]
        loc_fmt = struct.unpack_from(">h", data, head + 50)[0]
        num_glyphs = struct.unpack_from(">H", data, self.tables["maxp"][0] + 4)[0]
        n_hm = struct.unpack_from(">H", data, self.tables["hhea"][0] + 34)[0]
        hmtx = self.tables["hmtx"][0]
        adv = [struct.unpack_from(">H", data, hmtx + 4 * i)[0] for i in range(n_hm)]
        self.advances = adv + [adv[-1]] * (num_glyphs - n_hm)
        loca = self.tables["loca"][0]
        if loc_fmt == 0:
            self.loca = [2 * v for v in struct.unpack_from(f">{num_glyphs + 1}H", data, loca)]
        else:
            self.loca = list(struct.unpack_from(f">{num_glyphs + 1}I", data, loca))
        self.glyf = self.tables["glyf"][0]
        self.cmap = self._read_cmap()
        self.scale = 1000 / self.upm
        self._paths: dict[int, str] = {}

    def _read_cmap(self) -> dict[int, int]:
        data = self.data
        base = self.tables["cmap"][0]
        count = struct.unpack_from(">H", data, base + 2)[0]
        subs = {}
        for i in range(count):
            pid, eid, off = struct.unpack_from(">HHI", data, base + 4 + 8 * i)
            subs[(pid, eid)] = base + off
        mapping: dict[int, int] = {}
        for key in [(3, 10), (0, 4), (3, 1), (0, 3), (0, 1)]:
            if key not in subs:
                continue
            off = subs[key]
            fmt = struct.unpack_from(">H", data, off)[0]
            if fmt == 12:
                groups = struct.unpack_from(">I", data, off + 12)[0]
                for g in range(groups):
                    start, end, gid = struct.unpack_from(">III", data, off + 16 + 12 * g)
                    for c in range(start, end + 1):
                        mapping.setdefault(c, gid + c - start)
            elif fmt == 4:
                seg2 = struct.unpack_from(">H", data, off + 6)[0]
                seg = seg2 // 2
                ends = struct.unpack_from(f">{seg}H", data, off + 14)
                starts = struct.unpack_from(f">{seg}H", data, off + 16 + seg2)
                deltas = struct.unpack_from(f">{seg}h", data, off + 16 + 2 * seg2)
                ro_base = off + 16 + 3 * seg2
                ranges = struct.unpack_from(f">{seg}H", data, ro_base)
                for s in range(seg):
                    for c in range(starts[s], ends[s] + 1):
                        if c == 0xFFFF:
                            continue
                        if ranges[s] == 0:
                            gid = (c + deltas[s]) & 0xFFFF
                        else:
                            addr = ro_base + 2 * s + ranges[s] + 2 * (c - starts[s])
                            gid = struct.unpack_from(">H", data, addr)[0]
                            if gid:
                                gid = (gid + deltas[s]) & 0xFFFF
                        if gid:
                            mapping.setdefault(c, gid)
        return mapping

    def gid(self, ch: str) -> int:
        g = self.cmap.get(ord(ch))
        if g is None:
            raise KeyError(f"font {self.key!r} has no glyph for {ch!r}")
        return g

    def advance(self, ch: str) -> float:
        return self.advances[self.gid(ch)] * self.scale

    def _contours(self, gid: int) -> list[list[tuple[float, float, bool]]]:
        data = self.data
        start, end = self.loca[gid], self.loca[gid + 1]
        if start == end:
            return []
        off = self.glyf + start
        n = struct.unpack_from(">h", data, off)[0]
        if n >= 0:
            p = off + 10
            ends = struct.unpack_from(f">{n}H", data, p)
            p += 2 * n
            total = ends[-1] + 1 if n else 0
            p += 2 + struct.unpack_from(">H", data, p)[0]
            flags = []
            while len(flags) < total:
                fl = data[p]
                p += 1
                flags.append(fl)
                if fl & 8:
                    flags.extend([fl] * data[p])
                    p += 1
            def coords(short_bit, same_bit):
                nonlocal p
                out, v = [], 0
                for fl in flags:
                    if fl & short_bit:
                        d = data[p]
                        p += 1
                        v += d if fl & same_bit else -d
                    elif not fl & same_bit:
                        v += struct.unpack_from(">h", data, p)[0]
                        p += 2
                    out.append(v)
                return out
            xs = coords(2, 16)
            ys = coords(4, 32)
            contours, s = [], 0
            for e in ends:
                contours.append([(xs[i], ys[i], bool(flags[i] & 1)) for i in range(s, e + 1)])
                s = e + 1
            return contours
        contours = []
        p = off + 10
        while True:
            fl, comp = struct.unpack_from(">HH", data, p)
            p += 4
            if fl & 1:
                a1, a2 = struct.unpack_from(">hh", data, p)
                p += 4
            else:
                a1, a2 = struct.unpack_from(">bb", data, p)
                p += 2
            a = d = 1.0
            b = c = 0.0
            if fl & 8:
                a = d = struct.unpack_from(">h", data, p)[0] / 16384
                p += 2
            elif fl & 0x40:
                a, d = (v / 16384 for v in struct.unpack_from(">hh", data, p))
                p += 4
            elif fl & 0x80:
                a, b, c, d = (v / 16384 for v in struct.unpack_from(">hhhh", data, p))
                p += 8
            dx, dy = (a1, a2) if fl & 2 else (0, 0)
            for cont in self._contours(comp):
                contours.append([(a * x + c * y + dx, b * x + d * y + dy, on) for x, y, on in cont])
            if not fl & 0x20:
                break
        return contours

    def path(self, ch: str) -> str:
        gid = self.gid(ch)
        if gid in self._paths:
            return self._paths[gid]
        k = self.scale
        out = []
        P = lambda x, y: f"{round(x * k)} {round(-y * k)}"
        for cont in self._contours(gid):
            if not cont:
                continue
            pts = list(cont)
            if not pts[0][2]:
                if pts[-1][2]:
                    pts = [pts[-1]] + pts[:-1]
                else:
                    x0, y0, _ = pts[0]
                    x1, y1, _ = pts[-1]
                    pts = [((x0 + x1) / 2, (y0 + y1) / 2, True)] + pts
            out.append("M" + P(pts[0][0], pts[0][1]))
            i, n = 1, len(pts)
            seq = pts[1:] + [pts[0]]
            prev_off = None
            for x, y, on in seq:
                if on:
                    if prev_off:
                        out.append("Q" + P(*prev_off) + " " + P(x, y))
                    else:
                        out.append("L" + P(x, y))
                    prev_off = None
                else:
                    if prev_off:
                        mx, my = (prev_off[0] + x) / 2, (prev_off[1] + y) / 2
                        out.append("Q" + P(*prev_off) + " " + P(mx, my))
                    prev_off = (x, y)
            if prev_off:
                out.append("Q" + P(*prev_off) + " " + P(pts[0][0], pts[0][1]))
            out.append("Z")
        d = "".join(out)
        self._paths[gid] = d
        return d


_font_objs: dict[str, Font] = {}


def font(key: str) -> Font:
    if key not in _font_objs:
        rel = FONTS[key]
        local = FONT_CACHE / Path(rel).name
        if not local.exists():
            FONT_CACHE.mkdir(parents=True, exist_ok=True)
            print(f"  downloading {rel}")
            with urllib.request.urlopen(FONT_BASE + rel, timeout=60) as r:
                local.write_bytes(r.read())
        _font_objs[key] = Font(key, local)
    return _font_objs[key]


# ---------------------------------------------------------------------------
# SVG document helpers
# ---------------------------------------------------------------------------


def n(v: float) -> str:
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


class Doc:
    def __init__(self, w: int, h: int, title: str, desc: str):
        self.w, self.h = w, h
        self.title, self.desc = title, desc
        self.defs: list[str] = []
        self.css: list[str] = []
        self.body: list[str] = []
        self.glyphs: dict[str, str] = {}
        self.strings: list[str] = []

    def add(self, *parts: str) -> None:
        self.body.extend(parts)

    def measure(self, fkey: str, s: str, size: float, track: float = 0) -> float:
        f = font(fkey)
        return sum(f.advance(c) for c in s) * size / 1000 + track * size * max(len(s) - 1, 0)

    def text(self, fkey: str, s: str, x: float, y: float, size: float, fill: str | None = None,
             anchor: str = "start", track: float = 0, attrs: str = "") -> str:
        """Return a group of glyph <use>s; track is extra spacing in em."""
        f = font(fkey)
        self.strings.append(s)
        width = self.measure(fkey, s, size, track)
        if anchor == "middle":
            x -= width / 2
        elif anchor == "end":
            x -= width
        k = size / 1000
        uses, cx = [], 0.0
        for ch in s:
            if not ch.isspace():
                gid = f"{fkey}-{ord(ch):x}"
                if gid not in self.glyphs:
                    self.glyphs[gid] = f.path(ch)
                uses.append(f'<use href="#{gid}" x="{n(cx)}"/>')
            cx += f.advance(ch) + track * 1000
        fill_attr = f' fill="{fill}"' if fill else ""
        scale = f"{k:.5f}".rstrip("0").rstrip(".")
        return (f'<g transform="translate({n(x)} {n(y)}) scale({scale})"'
                f'{fill_attr}{" " + attrs if attrs else ""}>{"".join(uses)}</g>')

    def render(self) -> str:
        glyph_defs = "".join(f'<path id="{k}" d="{v}"/>' for k, v in sorted(self.glyphs.items()))
        style = f"<style>{''.join(self.css)}</style>" if self.css else ""
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
            f'viewBox="0 0 {self.w} {self.h}" role="img" aria-labelledby="t d">'
            f'<title id="t">{esc(self.title)}</title><desc id="d">{esc(self.desc)}</desc>'
            f"{style}<defs>{glyph_defs}{''.join(self.defs)}</defs>{''.join(self.body)}</svg>\n"
        )


def write(path: Path, doc: Doc) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(doc.render(), encoding="utf-8")
    print(f"  {path.relative_to(ROOT)}  {path.stat().st_size / 1024:.1f} KB")
    if "--texts" in sys.argv:
        for s in dict.fromkeys(doc.strings):
            print(f"      | {s}")


# ---------------------------------------------------------------------------
# Drawing primitives
# ---------------------------------------------------------------------------


def dot(x: float, y: float, r: float) -> str:
    f = lambda v: f"{v:.1f}".rstrip("0").rstrip(".")
    return f"M{f(x - r)} {f(y)}a{f(r)} {f(r)} 0 1 0 {f(2 * r)} 0a{f(r)} {f(r)} 0 1 0 {f(-2 * r)} 0"


def halftone(x0, y0, x1, y1, step, radius, angle=45) -> str:
    """Screen-printed dot field; radius(x, y) returns the dot radius at a point."""
    out = []
    a = math.radians(angle)
    ca, sa = math.cos(a), math.sin(a)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    reach = math.hypot(x1 - x0, y1 - y0) / 2 + step
    steps = int(reach / step) + 1
    for i in range(-steps, steps + 1):
        for j in range(-steps, steps + 1):
            u, v = i * step, j * step
            x = cx + u * ca - v * sa
            y = cy + u * sa + v * ca
            if x0 <= x <= x1 and y0 <= y <= y1:
                r = radius(x, y)
                if r >= 0.35:
                    out.append(dot(x, y, min(r, step * 0.62)))
    return "".join(out)


def focus_lines(cx, cy, r_in, r_out, count, rng, width=(2.0, 7.0), jitter=0.55) -> str:
    """Manga concentration lines: tapered wedges pointing at (cx, cy)."""
    out = []
    for i in range(count):
        ang = (i + rng.uniform(-jitter, jitter)) / count * math.tau
        ri = r_in * rng.uniform(0.85, 1.6)
        w = rng.uniform(*width)
        dx, dy = math.cos(ang), math.sin(ang)
        px, py = -dy, dx
        ix, iy = cx + dx * ri, cy + dy * ri
        ox, oy = cx + dx * r_out, cy + dy * r_out
        out.append(f"M{n(ix)} {n(iy)}L{n(ox + px * w)} {n(oy + py * w)}L{n(ox - px * w)} {n(oy - py * w)}Z")
    return "".join(out)


def pixels(grid: list[str], x: float, y: float, px: float, palette: dict[str, str]) -> str:
    """Render an ASCII pixel grid as one merged path per colour."""
    paths: dict[str, list[str]] = {}
    for r, row in enumerate(grid):
        c = 0
        while c < len(row):
            ch = row[c]
            if ch in palette:
                s = c
                while c < len(row) and row[c] == ch:
                    c += 1
                paths.setdefault(ch, []).append(
                    f"M{n(x + s * px)} {n(y + r * px)}h{n((c - s) * px)}v{n(px)}h{n(-(c - s) * px)}z")
            else:
                c += 1
    out = []
    for ch, parts in paths.items():
        fill = palette[ch]
        op = ""
        if isinstance(fill, tuple):
            fill, alpha = fill
            op = f' fill-opacity="{alpha}"'
        out.append(f'<path fill="{fill}"{op} d="{"".join(parts)}"/>')
    return "".join(out)


def poly(points) -> str:
    return "M" + "L".join(f"{n(x)} {n(y)}" for x, y in points) + "Z"


class Grid:
    """Tiny raster canvas for authoring pixel art procedurally."""

    def __init__(self, w: int = 16, h: int = 16):
        self.w, self.h = w, h
        self.c = [["."] * w for _ in range(h)]

    def set(self, x: int, y: int, ch: str) -> None:
        if 0 <= x < self.w and 0 <= y < self.h:
            self.c[y][x] = ch

    def line(self, x0: int, y0: int, x1: int, y1: int, ch: str) -> None:
        dx, dy = abs(x1 - x0), -abs(y1 - y0)
        sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
        err = dx + dy
        while True:
            self.set(x0, y0, ch)
            if (x0, y0) == (x1, y1):
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x0 += sx
            if e2 <= dx:
                err += dx
                y0 += sy

    def rect(self, x: int, y: int, w: int, h: int, ch: str, fill: bool = False) -> None:
        for j in range(y, y + h):
            for i in range(x, x + w):
                if fill or i in (x, x + w - 1) or j in (y, y + h - 1):
                    self.set(i, j, ch)

    def shape(self, inside, ch: str, outline: str | None = None, thick: int = 1) -> None:
        """Fill the pixels whose centres satisfy inside(x, y); optionally outline them."""
        mask = [[inside(x + 0.5, y + 0.5) for x in range(self.w)] for y in range(self.h)]
        for y in range(self.h):
            for x in range(self.w):
                if not mask[y][x]:
                    continue
                edge = False
                if outline:
                    for dx in range(-thick, thick + 1):
                        for dy in range(-thick, thick + 1):
                            if abs(dx) + abs(dy) > thick:
                                continue
                            xx, yy = x + dx, y + dy
                            if not (0 <= xx < self.w and 0 <= yy < self.h) or not mask[yy][xx]:
                                edge = True
                if edge:
                    self.set(x, y, outline)
                elif ch != ".":
                    self.set(x, y, ch)

    def rows(self) -> list[str]:
        return ["".join(r) for r in self.c]


def pixel_frame(x: float, y: float, w: float, h: float, th: float) -> str:
    """Rectangle outline with stepped (pixel-rounded) corners, as path data."""
    r = lambda a, b, c, d: f"M{n(a)} {n(b)}h{n(c)}v{n(d)}h{n(-c)}z"
    return (r(x + 2 * th, y, w - 4 * th, th) + r(x + 2 * th, y + h - th, w - 4 * th, th)
            + r(x, y + 2 * th, th, h - 4 * th) + r(x + w - th, y + 2 * th, th, h - 4 * th)
            + r(x + th, y + th, th, th) + r(x + w - 2 * th, y + th, th, th)
            + r(x + th, y + h - 2 * th, th, th) + r(x + w - 2 * th, y + h - 2 * th, th, th))


def pixel_block(x: float, y: float, w: float, h: float, th: float) -> str:
    """Solid rectangle with stepped corners, as path data."""
    return poly([(x + th, y), (x + w - th, y), (x + w - th, y + th), (x + w, y + th),
                 (x + w, y + h - th), (x + w - th, y + h - th), (x + w - th, y + h),
                 (x + th, y + h), (x + th, y + h - th), (x, y + h - th), (x, y + th), (x + th, y + th)])


def hatch(x0, y0, x1, y1, step, angle) -> str:
    """Parallel lines covering a box at the given angle (degrees); clip them afterwards."""
    a = math.radians(angle)
    dx, dy = math.cos(a), math.sin(a)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    reach = math.hypot(x1 - x0, y1 - y0) / 2 + step
    out = []
    k = -reach
    while k <= reach:
        px, py = cx - dy * k, cy + dx * k
        out.append(f"M{n(px - dx * reach)} {n(py - dy * reach)}L{n(px + dx * reach)} {n(py + dy * reach)}")
        k += step
    return "".join(out)


def keytimes(times: list[float], total: float) -> str:
    return ";".join(f"{t / total:.5f}".rstrip("0").rstrip(".") if t else "0" for t in times)


def discrete(attr: str, events: list[tuple[float, str]], total: float) -> str:
    """SMIL discrete animation from (time, value) events; consecutive repeats collapse."""
    clean: list[tuple[float, str]] = []
    for t, v in events:
        if clean and clean[-1][1] == v:
            continue
        if clean and abs(clean[-1][0] - t) < 1e-6:
            clean[-1] = (t, v)
            continue
        clean.append((t, v))
    if clean[0][0] != 0:
        clean.insert(0, (0, clean[0][1]))
    if len(clean) == 1:
        return ""
    return (f'<animate attributeName="{attr}" dur="{n(total)}s" repeatCount="indefinite" '
            f'calcMode="discrete" keyTimes="{keytimes([t for t, _ in clean], total)}" '
            f'values="{";".join(v for _, v in clean)}"/>')


# ---------------------------------------------------------------------------
# Shared composition: every asset shares the same outer frame and header system
# ---------------------------------------------------------------------------


def page_frame(d: Doc, t: dict, h: int, fill: str | None = None, stroke: str | None = None) -> None:
    d.add(f'<rect x="6" y="6" width="988" height="{h - 12}" fill="{fill or t["paper"]}" '
          f'stroke="{stroke or t["ink"]}" stroke-width="3"/>')


def chapter_header(d: Doc, t: dict, numeral: str, title: str, jp: str, ink: str | None = None) -> None:
    I, A = ink or t["ink"], t["accent"]
    d.add(f'<rect x="40" y="37" width="11" height="11" fill="{A}"/>')
    d.add(d.text("mono-b", f"CHAPTER {numeral}", 63, 48, 16.5, I, track=0.24))
    d.add(d.text("serif", title, 37, 113, 72, I, track=0.012))
    d.add(d.text("mincho", jp, 961, 110, 40, I, anchor="end", track=0.06))
    d.add(f'<rect x="40" y="129" width="920" height="3" fill="{I}"/>'
          f'<rect x="40" y="137" width="920" height="1" fill="{I}"/>')


def reduced_motion_css(extra: str = "") -> str:
    return (".still{display:none}"
            f"{REDUCED_MOTION}{{.anim{{display:none}}.still{{display:inline}}"
            f"*{{animation:none!important}}{extra}}}")


# ---------------------------------------------------------------------------
# Hero banner
# ---------------------------------------------------------------------------


def mix(a: str, b: str, t: float) -> str:
    """Blend two #RRGGBB colours."""
    pa = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    pb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02X}" for x, y in zip(pa, pb))


def smil(attr: str, values: list[str], kt: str, total: float, transform: str | None = None) -> str:
    """Looping linear SMIL animation sharing one keyTimes track."""
    vals = ";".join(values)
    head = (f'<animateTransform attributeName="transform" type="{transform}"' if transform
            else f'<animate attributeName="{attr}"')
    return f'{head} dur="{n(total)}s" repeatCount="indefinite" keyTimes="{kt}" values="{vals}"/>'


def print_head(P: str, I: str, A: str) -> str:
    """Hotend carriage drawn with the nozzle tip at the origin."""
    fins = "".join(f"M-14 {y}H14" for y in range(-49, -27, 4))
    blades = "M0 -77q8 -3 9 -12M0 -77q3 8 12 9M0 -77q-8 3 -9 12M0 -77q-3 -8 -12 -9"
    return "".join([
        f'<path fill="{I}" d="M20 -54H34L27 -16H19Z"/>',
        f'<rect x="-14" y="-53" width="28" height="26" fill="{P}" stroke="{I}" stroke-width="2"/>',
        f'<path stroke="{I}" stroke-width="1.6" d="{fins}"/>',
        f'<rect x="-3.5" y="-28" width="7" height="8" fill="{I}"/>',
        f'<rect x="-13" y="-21" width="26" height="12" fill="{A}" stroke="{I}" stroke-width="2"/>',
        f'<path fill="{I}" d="M-6 -10H6L2 -1H-2Z"/>',
        f'<rect x="-38" y="-102" width="76" height="50" rx="3" fill="{I}"/>',
        f'<circle cy="-77" r="16" fill="none" stroke="{P}" stroke-width="2"/>',
        f'<path fill="none" stroke="{P}" stroke-width="1.6" stroke-linecap="round" d="{blades}"/>',
        f'<circle cy="-77" r="3" fill="{P}"/>',
        f'<rect x="25" y="-96" width="6" height="4" fill="{A}"/>',
        f'<path fill="{P}" d="M-34 -98h3v42h-3z"/>',
    ])


def build_hero(t: dict) -> Doc:
    P, I, A = t["paper"], t["ink"], t["accent"]
    W, H = 1000, 566
    rng = random.Random(3)
    d = Doc(W, H, "MAHIJ GOSAI // マヒジ・ゴーサイ",
            "The story is still being written. Original manga-style illustration of a 3D printer "
            "manufacturing the name layer by layer: the print head sweeps over the bed, orange "
            "filament feeds from a spool, and the dimensional title rises on an orange plinth.")
    page_frame(d, t, H)
    d.defs.append(f'<clipPath id="page"><rect x="7.5" y="7.5" width="985" height="{H - 15}"/></clipPath>')

    # Atmosphere: screen-tone corners and concentration lines that only reach the edges.
    tone = halftone(6, 6, 994, H - 6, 9,
                    lambda x, y: 2.9 * max(0, 1 - math.hypot(x, y - H) / 400) ** 1.5
                    + 2.3 * max(0, 1 - math.hypot(x - 1000, y) / 260) ** 1.5)
    rays = focus_lines(490, 300, 470, 900, 150, rng, (0.5, 2.6), 0.45)
    d.add(f'<g clip-path="url(#page)" fill="{I}"><path d="{tone}"/><path d="{rays}"/></g>')

    # The printed object: dimensional letters on an orange plinth, engraved with the katakana.
    S, name = 108, "MAHIJ GOSAI"
    cx, pb, ptop = 490, 406, 330
    dx, dy = 6, -8
    nw = d.measure("serif", name, S)
    lx0 = cx - nw / 2
    px0, px1 = lx0 - 28, lx0 + nw + 28
    d.defs.append(f'<g id="nm">{d.text("serif", name, lx0, ptop, S)}</g>')
    copies = "".join(f'<use href="#nm" x="{n(dx * k / 8)}" y="{n(dy * k / 8)}"/>' for k in range(8, 0, -1))
    d.defs.append(f'<g id="nms">{copies}<use href="#nm"/></g>')
    sil = poly([(px0, pb), (px1, pb), (px1 + dx, pb + dy), (px1 + dx, ptop + dy), (px0 + dx, ptop + dy), (px0, ptop)])
    plinth = [
        f'<path fill="{mix(A, "#FFFFFF", 0.32)}" d="{poly([(px0, ptop), (px1, ptop), (px1 + dx, ptop + dy), (px0 + dx, ptop + dy)])}"/>',
        f'<path fill="{mix(A, "#000000", 0.32)}" d="{poly([(px1, ptop), (px1, pb), (px1 + dx, pb + dy), (px1 + dx, ptop + dy)])}"/>',
        f'<rect x="{n(px0)}" y="{ptop}" width="{n(px1 - px0)}" height="{pb - ptop}" fill="{A}"/>',
        f'<path d="{sil}" fill="none" stroke="{I}" stroke-width="2" stroke-linejoin="round"/>',
        f'<path fill="none" stroke="{I}" stroke-width="1.2" d="M{n(px0)} {ptop}H{n(px1)}L{n(px1 + dx)} {ptop + dy}M{n(px1)} {ptop}V{pb}"/>',
    ]
    js, gap = 30, 14
    sl = d.measure("mincho", "//", js)
    kw = d.measure("mincho", "マヒジ・ゴーサイ", js, 0.08)
    kx, ky = cx - (sl + gap + kw) / 2, pb - 14
    plinth.append(d.text("mincho", "//", kx, ky, js, CREAM))
    plinth.append(d.text("mincho", "マヒジ・ゴーサイ", kx + sl + gap, ky, js, INK, track=0.08))

    N = 20
    top = ptop - 0.735 * S + dy
    Lh = (pb - top) / N
    region = f'x="{n(px0 - 4)}" y="{n(top - 4)}" width="{n(px1 - px0 + dx + 8)}" height="{n(pb - top + 8)}"'
    full = f'x="0" y="0" width="{W}" height="{H}"'
    d.defs.append(
        f'<pattern id="llL" width="10" height="{n(Lh)}" y="{pb}" patternUnits="userSpaceOnUse">'
        f'<rect width="10" height="1" fill="{P}" fill-opacity="0.2"/></pattern>'
        f'<pattern id="llP" width="10" height="{n(Lh)}" y="{pb}" patternUnits="userSpaceOnUse">'
        f'<rect width="10" height="1.1" fill="{INK}" fill-opacity="0.18"/></pattern>'
        f'<mask id="mL" maskUnits="userSpaceOnUse" {full}><use href="#nms" fill="#fff"/></mask>'
        f'<mask id="mP" maskUnits="userSpaceOnUse" {full}><path d="{sil}" fill="#fff"/></mask>')
    d.defs.append(
        f'<g id="obj">{"".join(plinth)}<rect {region} fill="url(#llP)" mask="url(#mP)"/>'
        f'<use href="#nms" fill="{mix(I, P, 0.4)}"/><use href="#nm" fill="{I}"/>'
        f'<rect {region} fill="url(#llL)" mask="url(#mL)"/></g>')
    d.defs.append(f'<g id="hot"><path d="{sil}" fill="{mix(A, "#FFFFFF", 0.62)}"/><use href="#nms" fill="{A}"/></g>')

    # Printer: extrusion-profile frame, lead screws, extruder, spool, base and heated bed.
    sx, sy = 930, 236
    spool = [
        f'<path fill="{I}" d="M860 226H930V234H860Z"/>',
        f'<circle cx="{sx}" cy="{sy}" r="48" fill="{P}" stroke="{I}" stroke-width="2.5"/>',
        f'<circle cx="{sx}" cy="{sy}" r="40" fill="{A}" stroke="{I}" stroke-width="1.5"/>',
        f'<g fill="none" stroke="{I}" stroke-opacity="0.35">'
        + "".join(f'<circle cx="{sx}" cy="{sy}" r="{r}"/>' for r in (35, 30, 25)) + "</g>",
        f'<circle cx="{sx}" cy="{sy}" r="18" fill="{P}" stroke="{I}" stroke-width="2"/>',
        f'<path fill="none" stroke="{A}" stroke-width="2.4" d="M{sx} {sy - 40}C{sx} 120 880 20 668 28"/>',
    ]
    spokes = (f'<path stroke="{I}" stroke-width="3" stroke-linecap="round" '
              f'd="M{sx} {sy - 14}V{sy + 14}M{sx - 14} {sy}H{sx + 14}"/><circle cx="{sx}" cy="{sy}" r="5" fill="{I}"/>')
    frame = []
    for x in (120, 834):
        frame.append(f'<rect x="{x}" y="72" width="26" height="368" fill="{P}" stroke="{I}" stroke-width="2.5"/>'
                     f'<path stroke="{I}" stroke-width="1.2" d="M{x + 10} 80V432M{x + 14} 80V432"/>'
                     f'<rect x="{x + 20}" y="73" width="6" height="366" fill="{I}"/>')
    frame.append(f'<rect x="108" y="46" width="764" height="26" fill="{P}" stroke="{I}" stroke-width="2.5"/>'
                 f'<path stroke="{I}" stroke-width="1.2" d="M114 56H866M114 60H866"/>'
                 f'<rect x="109" y="66" width="762" height="6" fill="{I}"/>'
                 f'<path fill="{I}" d="M146 72H176L146 102ZM834 72H804L834 102Z"/>')
    ticks = "".join(f"M{x - 3} {y + 3}L{x + 3} {y}" for x in (160, 820) for y in range(80, 410, 6))
    frame.append(f'<path stroke="{I}" stroke-width="2" d="M160 72V414M820 72V414"/>'
                 f'<path stroke="{I}" stroke-width="1" d="{ticks}"/>')
    frame.append(f'<rect x="616" y="20" width="52" height="26" rx="2" fill="{I}"/>'
                 f'<circle cx="636" cy="33" r="7" fill="none" stroke="{P}" stroke-width="2"/>'
                 f'<rect x="652" y="26" width="10" height="14" fill="{P}"/>')
    bed_top = [(196, 414), (784, 414), (806, 390), (218, 390)]
    d.defs.append(f'<pattern id="pei" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(30)">'
                  f'<circle cx="3" cy="3" r="0.9" fill="{I}" fill-opacity="0.45"/></pattern>')
    vents = "".join(f"M{x} 452V476" for x in range(706, 850, 9))
    base = [
        f'<rect x="100" y="440" width="780" height="48" rx="3" fill="{I}"/>',
        f'<rect x="120" y="488" width="44" height="8" fill="{I}"/><rect x="816" y="488" width="44" height="8" fill="{I}"/>',
        f'<rect x="150" y="451" width="152" height="26" fill="none" stroke="{P}" stroke-width="2"/>',
        f'<circle cx="332" cy="464" r="9" fill="none" stroke="{P}" stroke-width="2"/><circle cx="332" cy="464" r="2.5" fill="{P}"/>',
        f'<path stroke="{P}" stroke-width="2.5" d="{vents}"/>',
        f'<rect x="262" y="428" width="28" height="12" fill="{I}"/><rect x="690" y="428" width="28" height="12" fill="{I}"/>',
        f'<path d="{poly(bed_top)}" fill="{P}" stroke="{I}" stroke-width="2"/><path d="{poly(bed_top)}" fill="url(#pei)"/>',
        f'<rect x="196" y="414" width="588" height="14" fill="{I}"/><rect x="206" y="420" width="568" height="2" fill="{A}"/>',
    ]

    # One shared timeline: idle, 20 layers swept left/right, park, hold, fade, loop.
    T, t_s, dt, eps = 16.0, 0.9, 0.36, 0.012
    t_e = t_s + N * dt
    X0, X1 = px0 - 14, px1 + dx + 14
    clip_x, clip_w = px0 - 6, px1 - px0 + dx + 12
    tip = lambda k: pb - (k + 1) * Lh
    home, park = (X0, pb - Lh - 40), (X1, top - 46)
    frames = [(0.0, *home, 0, 0, clip_x, 0)]
    for k in range(N):
        a, b = t_s + k * dt, t_s + (k + 1) * dt - eps
        sx_, ex_ = (X0, X1) if k % 2 == 0 else (X1, X0)
        frames.append((a, sx_, tip(k), k, k, clip_x if k % 2 == 0 else clip_x + clip_w, 0))
        frames.append((b, ex_, tip(k), k, k, clip_x, clip_w))
    frames += [(t_e, frames[-1][1], tip(N - 1), N, N - 1, clip_x, 0),
               (t_e + 0.9, *park, N, N - 1, clip_x, 0),
               (T - 0.9, *park, N, N - 1, clip_x, 0),
               (T - 0.004, *home, N, 0, clip_x, 0),
               (T, *home, 0, 0, clip_x, 0)]
    times = [f[0] for f in frames]
    assert all(b > a for a, b in zip(times, times[1:]))
    kt = ";".join(f"{v / T:.5f}" for v in times)
    ktf = lambda *ts: ";".join(f"{v / T:.5f}" for v in ts)

    def tube(hx, hy):
        return f"M642 72C642 132 {n(hx)} {n(hy - 162)} {n(hx)} {n(hy - 102)}"

    rail = ('<rect x="160" y="-84" width="660" height="14" fill="{P}" stroke="{I}" stroke-width="2"/>'
            '<path stroke="{I}" stroke-width="1.2" d="M164 -79H816M164 -75H816"/>'
            '<rect x="110" y="-93" width="62" height="32" rx="2" fill="{I}"/>'
            '<rect x="808" y="-93" width="62" height="32" rx="2" fill="{I}"/>'
            '<path fill="{P}" d="M115 -88h3v22h-3zM813 -88h3v22h-3z"/>').format(P=P, I=I)
    head = print_head(P, I, A)
    glow = (f'<g opacity="0">{smil("opacity", ["0", "1", "1", "0", "0"], ktf(0, t_s, t_e, t_e + 0.3, T), T)}'
            f'<circle cy="1" r="6" fill="{A}" fill-opacity="0.45"/><circle cy="0.5" r="2.6" fill="{A}"/></g>')
    vals = lambda fn: [fn(f) for f in frames]

    d.add("".join(spool))
    d.add(f'<g class="anim">{spokes}{smil("", vals(lambda f: f"{n(f[3] / N * 360)} {sx} {sy}"), kt, T, "rotate")}</g>'
          f'<g class="still">{spokes}</g>')
    d.add("".join(frame), "".join(base))
    d.add(f'<rect class="anim" x="156" y="457" width="140" height="14" fill="{A}">'
          f'{smil("width", vals(lambda f: n(f[3] / N * 140)), kt, T)}</rect>'
          f'<rect class="still" x="156" y="457" width="140" height="14" fill="{A}"/>')

    d.defs.append(
        f'<clipPath id="done"><rect x="{n(clip_x)}" y="{n(top)}" width="{n(clip_w)}" height="{n(pb - top)}">'
        f'{smil("y", vals(lambda f: n(pb - f[3] * Lh)), kt, T)}'
        f'{smil("height", vals(lambda f: n(f[3] * Lh)), kt, T)}</rect></clipPath>'
        f'<clipPath id="layer"><rect x="{n(clip_x)}" y="{n(tip(N - 1) - 0.3)}" width="0" height="{n(Lh + 0.6)}">'
        f'{smil("x", vals(lambda f: n(f[5])), kt, T)}'
        f'{smil("y", vals(lambda f: n(tip(f[4]) - 0.3)), kt, T)}'
        f'{smil("width", vals(lambda f: n(f[6])), kt, T)}</rect></clipPath>')
    fade = smil("opacity", ["1", "1", "0", "0"], ktf(0, T - 0.9, T - 0.3, T), T)
    d.add(f'<g class="anim"><g>{fade}<use href="#obj" clip-path="url(#done)"/></g>'
          f'<use href="#hot" clip-path="url(#layer)"/></g><use class="still" href="#obj"/>')

    tubes = vals(lambda f: tube(f[1], f[2]))
    moving = (f'<path fill="none" stroke="{I}" stroke-width="7" d="{tube(*park)}">{smil("d", tubes, kt, T)}</path>'
              f'<path fill="none" stroke="{A}" stroke-width="2.4" d="{tube(*park)}">{smil("d", tubes, kt, T)}</path>'
              f'<g transform="translate(0 {n(park[1])})">'
              f'{smil("", vals(lambda f: f"0 {n(f[2])}"), kt, T, "translate")}{rail}</g>'
              f'<g transform="translate({n(park[0])} {n(park[1])})">'
              f'{smil("", vals(lambda f: f"{n(f[1])} {n(f[2])}"), kt, T, "translate")}{head}{glow}</g>')
    resting = (f'<path fill="none" stroke="{I}" stroke-width="7" d="{tube(*park)}"/>'
               f'<path fill="none" stroke="{A}" stroke-width="2.4" d="{tube(*park)}"/>'
               f'<g transform="translate(0 {n(park[1])})">{rail}</g>'
               f'<g transform="translate({n(park[0])} {n(park[1])})">{head}</g>')
    d.add(f'<g class="anim">{moving}</g><g class="still">{resting}</g>')

    tag = d.text("serif-i", "The story is still being written.", cx, 536, 34, I, anchor="middle")
    reveal = smil("opacity", ["0", "0", "1", "1", "0", "0"],
                  ktf(0, t_e + 0.5, t_e + 1.3, T - 0.9, T - 0.3, T), T)
    d.add(f'<g class="anim">{reveal}{tag}</g><g class="still">{tag}</g>')
    d.css.append(reduced_motion_css())
    original = d.body[1:]
    d.h = 454
    d.body = []
    page_frame(d, t, d.h)
    d.add('<g transform="translate(82 -10) scale(0.836)">' + "".join(original) + "</g>")
    return d

# ---------------------------------------------------------------------------
# Typewriter quotes
# ---------------------------------------------------------------------------


def wrap_chars(s: str, maxc: int) -> list[str]:
    """One line if it fits, otherwise the most balanced two-line break, favouring punctuation."""
    if len(s) <= maxc:
        return [s]
    words = s.split(" ")
    best = None
    for i in range(1, len(words)):
        a, b = " ".join(words[:i]), " ".join(words[i:])
        if len(a) > maxc or len(b) > maxc:
            continue
        score = max(len(a), len(b)) - (8 if a[-1] in ",.;" else 0)
        if best is None or score < best[0]:
            best = (score, [a, b])
    if best is None:
        raise ValueError(f"quote too long for two lines: {s!r}")
    return best[1]


def build_quotes(t: dict) -> Doc:
    P, I, A = t["paper"], t["ink"], t["accent"]
    W, H = 1000, 144
    size, fkey = 34, "mono"
    adv = font(fkey).advance("M") * size / 1000
    x0 = 104
    maxc = int((960 - x0) // adv)
    listing = " ".join(f"{i}. {q}" for i, q in enumerate(QUOTES, 1))
    d = Doc(W, H, "Rotating quotes", f"Typewriter animation cycling through eight quotes. {listing}")
    page_frame(d, t, H)

    # The loop opens on quote 1 fully typed (so a frozen first frame is readable),
    # then deletes it, types quotes 2-8, and finally re-types quote 1 to close the loop.
    TYPE, DELETE, LEAD, HOLD, GAP = 0.055, 0.02, 0.4, 3.6, 0.35

    def typing(t0, total):
        return [(t0, 0)] + [(t0 + LEAD + k * TYPE, k) for k in range(1, total + 1)]

    def deleting(t1, total):
        return [(t1 + (total - k) * DELETE, k) for k in range(total - 1, -1, -1)]

    layouts, cursor_ev = [], []
    clock = 0.0
    for qi, q in enumerate(QUOTES):
        lines = wrap_chars(q, maxc)
        base = [H / 2 + 12] if len(lines) == 1 else [H / 2 - 13, H / 2 + 37]
        offs = [sum(len(l) for l in lines[:j]) for j in range(len(lines))]
        total = sum(len(l) for l in lines)
        ev = [(clock, total)] if qi == 0 else typing(clock, total)
        ev += deleting(ev[-1][0] + HOLD, total)
        end = ev[-1][0] + GAP
        layouts.append([lines, base, offs, ev, [(clock, end)]])
        clock = end
    first = layouts[0]
    tail = typing(clock, sum(len(l) for l in first[0]))
    first[3] += tail
    T = tail[-1][0] + TYPE
    first[4].append((clock, T))

    def visibility(intervals):
        ev = [(0.0, "0")]
        for s, e in intervals:
            ev += [(s, "1"), (e, "0") if e < T - 1e-9 else (T, "1")]
        return [(tt, v) for tt, v in ev if tt < T - 1e-9]

    def caret(lines, base, offs, shown):
        j = 0
        for idx, o in enumerate(offs):
            if shown > o or idx == 0:
                j = idx
        col = shown - offs[j]
        return x0 + col * adv, base[j]

    groups, squares, still, timeline = [], [], [], []
    for qi, (lines, base, offs, ev, intervals) in enumerate(layouts):
        vis = visibility(intervals)
        parts = []
        for j, line in enumerate(lines):
            cid = f"q{qi}l{j}"
            widths = [(tt, n(max(0, min(len(line), k - offs[j])) * adv + (4 if k - offs[j] > 0 else 0)))
                      for tt, k in ev]
            if ev[0][0] > 0:
                widths.insert(0, (0, "0"))
            full = n(len(line) * adv + 4)
            d.defs.append(f'<clipPath id="{cid}"><rect x="{x0 - 2}" y="{n(base[j] - size)}" '
                          f'width="{full}" height="{n(size * 1.45)}">{discrete("width", widths, T)}'
                          f"</rect></clipPath>")
            parts.append(f'<g clip-path="url(#{cid})">{d.text(fkey, line, x0, base[j], size, I)}</g>')
        groups.append(f'<g opacity="{1 if qi == 0 else 0}">{discrete("opacity", vis, T)}{"".join(parts)}</g>')
        for tt, k in ev:
            cursor_ev.append((tt, caret(lines, base, offs, k)))
        timeline.append(vis)
        if qi == 0:
            still.extend(d.text(fkey, line, x0, base[j], size, I) for j, line in enumerate(lines))
            still_caret = caret(lines, base, offs, sum(len(l) for l in lines))

    # Chapter-marker column: eight bricks, the active quote lit in orange.
    sq, gap = 8, 5
    top = (H - (8 * sq + 7 * gap)) / 2
    d.add(f'<rect x="7.5" y="7.5" width="66" height="{H - 15}" fill="{I}"/>'
          f'<rect x="73.5" y="7.5" width="1.5" height="{H - 15}" fill="{I}"/>')
    for qi, vis in enumerate(timeline):
        y = top + qi * (sq + gap)
        squares.append(f'<rect x="36.5" y="{n(y + 0.5)}" width="{sq - 1}" height="{sq - 1}" fill="none" '
                       f'stroke="{P}" stroke-width="1.5"/>')
        squares.append(f'<rect class="anim" x="36" y="{n(y)}" width="{sq}" height="{sq}" fill="{A}" '
                       f'opacity="{1 if qi == 0 else 0}">{discrete("opacity", vis, T)}</rect>')
    squares.append(f'<rect class="still" x="36" y="{n(top)}" width="{sq}" height="{sq}" fill="{A}"/>')
    d.add("".join(squares))

    d.add(f'<g class="anim">{"".join(groups)}</g>')
    cx, cy = still_caret
    cursor_ev.sort(key=lambda e: e[0])
    xs = [(tt, n(x + 3)) for tt, (x, _) in cursor_ev]
    ys = [(tt, n(y - 27)) for tt, (_, y) in cursor_ev]
    d.add(f'<g class="anim"><rect class="cur" x="{n(cx + 3)}" y="{n(cy - 27)}" width="{n(adv - 3)}" '
          f'height="33" fill="{A}">{discrete("x", xs, T)}{discrete("y", ys, T)}</rect></g>')
    d.add(f'<g class="still" fill="{I}">{"".join(still)}'
          f'<rect x="{n(cx + 3)}" y="{n(cy - 27)}" width="{n(adv - 3)}" height="33" fill="{A}"/></g>')
    d.css.append(".cur{animation:blink 1.06s steps(1,end) infinite}"
                 "@keyframes blink{0%{opacity:1}50%{opacity:0}}")
    d.css.append(reduced_motion_css())
    return d


# ---------------------------------------------------------------------------
# Chapter I: THE ENGINEER (manga panel)
# ---------------------------------------------------------------------------


def wrap_width(d: Doc, fkey: str, s: str, size: float, width: float) -> list[str]:
    lines, cur = [], ""
    for w in s.split(" "):
        cand = f"{cur} {w}" if cur else w
        if d.measure(fkey, cand, size) <= width:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines


def eye(P: str, I: str, A: str) -> str:
    """One manga eye in local coordinates, outer corner towards +x."""
    almond = "M-92 6C-62 -26 34 -40 98 -10C62 26 -26 40 -92 6Z"
    stri = "".join(
        f"M{n(6 + math.cos(a) * 17)} {n(-2 + math.sin(a) * 17)}L{n(6 + math.cos(a) * 35)} {n(-2 + math.sin(a) * 35)}"
        for a in (math.radians(k * 14) for k in range(26)))
    return "".join([
        f'<path d="{almond}" fill="{P}"/>',
        f'<g clip-path="url(#almond)">',
        f'<circle cx="6" cy="-2" r="38" fill="{I}"/>',
        f'<path stroke="{P}" stroke-width="1.1" stroke-opacity="0.55" d="{stri}"/>',
        f'<circle cx="6" cy="-2" r="26.5" fill="none" stroke="{A}" stroke-width="2.6"/>',
        f'<circle cx="6" cy="-2" r="14" fill="{I}"/>',
        f'<ellipse cx="-9" cy="-16" rx="9.5" ry="7.5" fill="{P}"/>',
        f'<circle cx="21" cy="12" r="3.6" fill="{P}"/>',
        f'<path fill="url(#tone)" d="M-94 6C-62 -27 34 -41 99 -10L99 2C34 -26 -62 -14 -94 14Z"/>',
        "</g>",
        f'<path fill="{I}" d="M-100 9C-70 -33 30 -53 104 -17L121 -26L112 -13L126 -9L106 -4C36 -38 -62 -24 -92 11Z"/>',
        f'<path fill="none" stroke="{I}" stroke-width="2.4" stroke-linecap="round" d="M-60 27C-20 40 40 36 84 14"/>',
        f'<path fill="none" stroke="{I}" stroke-width="1.6" stroke-linecap="round" d="M84 14L92 18M70 21L76 27"/>',
        f'<path fill="none" stroke="{I}" stroke-width="1.8" stroke-linecap="round" d="M-66 -28C-20 -52 50 -58 96 -36"/>',
    ])


def brow(I: str) -> str:
    return f'<path fill="{I}" d="M-106 -50C-46 -84 38 -100 124 -90L126 -79C40 -84 -40 -68 -100 -38Z"/>'


def build_engineer(t: dict) -> Doc:
    P, I, A = t["paper"], t["ink"], t["accent"]
    W, H = 1000, 676
    rng = random.Random(42)
    d = Doc(W, H, "Chapter I — THE ENGINEER — エンジニア",
            f"{INTRO} Monochrome manga page: a close-up of determined eyes beneath ink-drawn hair, "
            "and a chess king silhouetted against an orange sun.")
    page_frame(d, t, H)
    chapter_header(d, t, "I", "THE ENGINEER", "エンジニア")
    d.defs.append(f'<pattern id="tone" width="5" height="5" patternUnits="userSpaceOnUse" '
                  f'patternTransform="rotate(45)"><circle cx="2.5" cy="2.5" r="1.05" fill="{I}"/></pattern>')
    d.defs.append('<clipPath id="almond"><path d="M-92 6C-62 -26 34 -40 98 -10C62 26 -26 40 -92 6Z"/></clipPath>')

    # Panel A: the gaze.
    ax0, ay0, ax1, ay1 = 40, 160, 960, 350
    d.defs.append(f'<clipPath id="pa"><rect x="{ax0}" y="{ay0}" width="{ax1 - ax0}" height="{ay1 - ay0}"/></clipPath>')
    strip = [f'<rect x="{ax0}" y="{ay0}" width="{ax1 - ax0}" height="{ay1 - ay0}" fill="{P}"/>']
    speed = []
    for i in range(46):
        y = rng.uniform(ay0 + 40, ay1 - 6)
        side = i % 2
        ln = rng.uniform(70, 210)
        w = rng.uniform(0.6, 2.2)
        if side:
            speed.append(poly([(ax0, y - w), (ax0 + ln, y), (ax0, y + w)]))
        else:
            speed.append(poly([(ax1, y - w), (ax1 - ln, y), (ax1, y + w)]))
    strip.append(f'<path fill="{I}" d="{"".join(speed)}"/>')
    shade = halftone(ax0, ay0, ax1, ay1, 6,
                     lambda x, y: 1.7 * max(0, (y - 300) / 50) * (0.35 + 0.65 * abs(x - 500) / 460))
    strip.append(f'<path fill="{I}" d="{shade}"/>')
    # Nose bridge.
    strip.append(f'<path fill="none" stroke="{I}" stroke-width="2.2" stroke-linecap="round" '
                 f'd="M512 296C520 316 522 332 512 348"/>')
    strip.append(f'<path stroke="{I}" stroke-width="1.2" d="M520 304L530 312M522 314L532 322M522 324L532 332M520 334L528 340"/>')
    for cx, mirror in ((330, True), (670, False)):
        tr = f"translate({cx} 272){' scale(-1 1)' if mirror else ''}"
        strip.append(f'<g transform="{tr}">{brow(I)}</g>')
        strip.append(f'<g class="blink"><g transform="{tr}">{eye(P, I, A)}</g></g>')
    # Hair: layered, curved ink strands falling from the top edge, parted around the eyes.
    def reach_at(x):
        if 250 < x < 410 or 590 < x < 750:
            return rng.uniform(14, 30)
        if 410 <= x <= 590:
            return rng.uniform(40, 66) - abs(x - 500) * 0.12
        return rng.uniform(44, 92)
    strands = [f"M{ax0} {ay0}H{ax1}V{ay0 + 9}H{ax0}Z"]
    x = ax0 - 10
    while x < ax1 + 10:
        w = rng.uniform(16, 34)
        reach = reach_at(x + w / 2)
        bend = (x + w / 2 - 500) / 460 * 16 + rng.uniform(-7, 7)
        tx, ty = x + w / 2 + bend, ay0 + 6 + reach
        strands.append(f"M{n(x)} {ay0}Q{n(x + bend * 0.4)} {n(ay0 + reach * 0.6)} {n(tx)} {n(ty)}"
                       f"Q{n(x + w + bend * 0.2)} {n(ay0 + reach * 0.45)} {n(x + w)} {ay0}Z")
        x += w * rng.uniform(0.55, 0.85)
    strip.append(f'<path fill="{I}" d="{"".join(strands)}"/>')
    shine = []
    for x in range(64, 950, 23):
        if 250 < x < 410 or 590 < x < 750:
            continue
        ln = rng.uniform(8, 20)
        b = (x - 500) / 460 * 5
        shine.append(f"M{x} {ay0 + 5}q{n(b)} {n(ln * 0.5)} {n(b * 1.6)} {n(ln)}")
    strip.append(f'<path fill="none" stroke="{P}" stroke-width="1.4" stroke-linecap="round" d="{"".join(shine)}"/>')
    d.add(f'<g clip-path="url(#pa)">{"".join(strip)}</g>')
    d.add(f'<rect x="{ax0}" y="{ay0}" width="{ax1 - ax0}" height="{ay1 - ay0}" fill="none" stroke="{I}" stroke-width="3"/>')

    # Panel B: the introduction, set like a narration page.
    tb = [(40, 366), (664, 366), (630, 636), (40, 636)]
    d.add(f'<path d="{poly(tb)}" fill="{P}" stroke="{I}" stroke-width="3"/>')
    body_size, lead = 34, 47
    body, last = INTRO.rsplit(" I value loyalty.", 1)[0], "I value loyalty."
    lines = wrap_width(d, "serif", body, body_size, 540)
    y = 366 + (270 - (len(lines) + 1) * lead) / 2 + body_size * 0.82
    for line in lines:
        d.add(d.text("serif", line, 72, y, body_size, I))
        y += lead
    d.add(d.text("serif-i", last, 72, y, body_size, I))
    lw = d.measure("serif-i", last, body_size)
    d.add(f'<rect x="72" y="{n(y + 10)}" width="{n(lw)}" height="2.5" fill="{A}"/>')

    # Panel C: the king.
    kc = [(680, 366), (960, 366), (960, 636), (646, 636)]
    d.defs.append(f'<clipPath id="pc"><path d="{poly(kc)}"/></clipPath>')
    kx = 812
    king = [
        f'<rect x="640" y="360" width="330" height="290" fill="{P}"/>',
        f'<path fill="{I}" d="{halftone(640, 360, 970, 646, 7, lambda x, y: 2.2 * max(0, (y - 500) / 146) ** 1.3)}"/>',
        '<g transform="translate(0 26)">',
        f'<circle cx="{kx}" cy="468" r="76" fill="{A}"/>',
        f'<path fill="{I}" d="{focus_lines(kx, 468, 98, 420, 64, rng, (0.7, 3.4), 0.3)}"/>',
    ]
    body_path = (f"M{kx - 60} 584H{kx + 60}V566H{kx + 50}V552H{kx + 38}"
                 f"C{kx + 26} 526 {kx + 18} 494 {kx + 20} 462H{kx + 30}V452H{kx + 22}"
                 f"L{kx + 32} 420H{kx - 32}L{kx - 22} 452H{kx - 30}V462H{kx - 20}"
                 f"C{kx - 18} 494 {kx - 26} 526 {kx - 38} 552H{kx - 50}V566H{kx - 60}Z"
                 f"M{kx - 5} 420V404H{kx - 15}V394H{kx - 5}V384H{kx + 5}V394H{kx + 15}V404H{kx + 5}V420Z")
    king += [
        f'<path fill="{I}" stroke="{P}" stroke-width="3" stroke-linejoin="round" d="{body_path}"/>',
        f'<path fill="none" stroke="{P}" stroke-width="2.2" stroke-linecap="round" '
        f'd="M{kx - 11} 468C{kx - 12} 500 {kx - 17} 528 {kx - 26} 548M{kx - 22} 428L{kx - 16} 448M{kx - 44} 574H{kx - 30}"/>',
        "</g>",
    ]
    d.add(f'<g clip-path="url(#pc)">{"".join(king)}</g>')
    d.add(f'<path d="{poly(kc)}" fill="none" stroke="{I}" stroke-width="3"/>')

    d.css.append(".blink{animation:blink 7s ease-in-out infinite;transform-box:fill-box;transform-origin:center}"
                 "@keyframes blink{0%,95%,100%{transform:scaleY(1)}97%{transform:scaleY(0.08)}}")
    d.css.append(reduced_motion_css())
    return d


# ---------------------------------------------------------------------------
# Chapter II: THE PLAYBOOK (retro inventory)
# ---------------------------------------------------------------------------


def _mirror_rows(left: list[str], centre: list[str]) -> list[str]:
    return [l + c + l[::-1] for l, c in zip(left, centre)]


def icon_grids() -> dict[str, list[str]]:
    icons: dict[str, list[str]] = {}
    icons["Python"] = [
        "................", "..........####..", ".........######.", ".........##o###.",
        ".........######o", "..........####.o", "...........##...", "....#########...",
        "...##########...", "...##...........", "...##...........", "...###########..",
        "....###########.", ".............##.", "...###########..", "..#########.....",
    ]
    icons["Java"] = [
        "................", ".....o...o......", "......o...o.....", ".....o...o......",
        "......o...o.....", "................", "..###########...", "..##+++++++##...",
        "..##.......#####", "..##.......##.##", "..##.......#####", "..##.......##...",
        "...##.....##....", "....#######.....", ".#############..", "................",
    ]
    left = ["......", "...###", "..##..", "..##..", "..##..", "..##..", ".##...", "##....",
            "##....", ".##...", "..##..", "..##..", "..##..", "..##..", "...###", "......"]
    centre = ["...."] * 7 + [".oo.", ".oo."] + ["...."] * 7
    icons["JavaScript"] = _mirror_rows(left, centre)
    icons["SQL"] = [
        "................", "....########....", "..##........##..", "..#.########.#..",
        "..#..........#..", "..##........##..", "..#.oooooooo.#..", "..#..........#..",
        "..##........##..", "..#.########.#..", "..#..........#..", "..#..........#..",
        "..##........##..", "....########....", "................", "................",
    ]
    icons["Machine Learning"] = [
        "................", ".#..........##..", ".#..........##..", ".#.......##..oo.",
        ".#.......##.oo..", ".#.........oo...", ".#.....##.oo....", ".#.....##oo.....",
        ".#......oo.##...", ".#.....oo..##...", ".#....oo........", ".#.##oo.........",
        ".#.##o..........", ".#..............", ".##############.", "................",
    ]
    icons["Deep Learning"] = [
        "................", "................", ".......##.......", ".....##oo##.....",
        "...##oooooo##...", ".##oooooooooo##.", "...##oooooo##...", ".#...##oo##...#.",
        "..##...##...##..", "....##....##....", ".#....####....#.", "..##........##..",
        "....##....##....", "......####......", "................", "................",
    ]
    icons["Data Engineering"] = [
        "................", ".##############.", "..#.+..+..+..#..", "...#..+..+..#...",
        "....#..++..#....", ".....#....#.....", "......#..#......", "......#..#......",
        "......#oo#......", "......####......", "................", ".oo..oo..oo..oo.",
        ".oo..oo..oo..oo.", "................", ".##############.", "................",
    ]
    g = Grid()
    g.rect(1, 1, 5, 5, "#")
    g.rect(2, 2, 3, 3, "o", True)
    g.line(3, 6, 3, 11, "#")
    g.line(3, 11, 8, 11, "#")
    g.rect(9, 9, 5, 5, "#")
    g.rect(10, 10, 3, 3, "#", True)
    g.line(12, 1, 12, 6, "o")
    g.line(10, 3, 14, 3, "o")
    g.set(12, 3, "#")
    icons["AI Workflows"] = g.rows()
    g = Grid()
    for rot in (0, 60, 120):
        r = math.radians(rot)
        for k in range(360):
            a = math.radians(k)
            ex, ey = 7.2 * math.cos(a), 2.7 * math.sin(a)
            g.set(int(round(7.5 + ex * math.cos(r) - ey * math.sin(r) - 0.5)),
                  int(round(7.5 + ex * math.sin(r) + ey * math.cos(r) - 0.5)), "#")
    g.rect(7, 7, 2, 2, "o", True)
    icons["React"] = g.rows()
    g = Grid()
    c, h = (8.2, 7.4), 5.2
    p = (1 / math.sqrt(2), 1 / math.sqrt(2))
    R = math.sqrt(6.6 ** 2 + h ** 2)
    c1 = (c[0] + p[0] * h, c[1] + p[1] * h)
    c2 = (c[0] - p[0] * h, c[1] - p[1] * h)
    g.shape(lambda x, y: math.dist((x, y), c1) < R and math.dist((x, y), c2) < R, ".", "#")
    g.line(4, 11, 12, 3, "o")
    g.line(1, 14, 4, 11, "#")
    icons["Spring Boot"] = g.rows()
    icons["PostgreSQL"] = [
        "................", "................", ".###..####..###.", "####.######.####",
        "####.#o##o#.####", "####.######.####", "####.######.####", ".###..####..###.",
        "..##.+####+.##..", "......####......", ".......##.......", ".......##.......",
        ".......##.#.....", "........###.....", "................", "................",
    ]

    def hexa(r):
        return lambda x, y: (abs(x - 8) * 0.866 + abs(y - 8) * 0.5 <= r * 0.866 and abs(x - 8) <= r * 0.866)
    g = Grid()
    g.shape(lambda x, y: hexa(7.6)(x, y) and not hexa(5.4)(x, y), "#")
    g.shape(hexa(2.6), "o")
    icons["Node.js"] = g.rows()
    icons["Docker"] = [
        "................", "................", "........oo......", "....oo..oo......",
        ".oo.oo..oo...#.#", ".oo.oo..oo...###", "##############..", "###############.",
        "##o############.", ".##############.", "..############..", "....########....",
        "................", "..+..+..+..+..+.", "................", "................",
    ]
    g = Grid()
    g.shape(lambda x, y: 5.6 <= math.dist((x, y), (8, 8)) <= 7.6, "#")
    g.shape(lambda x, y: x >= 6 and abs(y - 8) <= (x - 6) * -0.62 + 3.4 and x <= 11.5, "o")
    icons["GitHub Actions"] = g.rows()
    g = Grid()
    g.shape(lambda x, y: 6.4 <= math.dist((x, y), (8, 8)) <= 7.6, "#")
    g.shape(lambda x, y: math.dist((x, y), (8, 8)) < 6.4 and abs(((x - 8) / 3.2) ** 2 + ((y - 8) / 6.6) ** 2 - 1) < 0.28, "o")
    g.shape(lambda x, y: math.dist((x, y), (8, 8)) < 6.4 and 7 <= y < 9, "#")
    g.shape(lambda x, y: math.dist((x, y), (8, 8)) < 6.4 and (3.5 <= y < 4.5 or 11.5 <= y < 12.5), "+")
    icons["MongoDB Atlas"] = g.rows()
    icons["Cloud Deployment"] = [
        "................", "................", "......####......", ".....#....#.....",
        "...###.....##...", "..#..........#..", ".#............#.", ".#.....oo.....#.",
        "..###.oooo.###..", ".....oooooo.....", ".......oo.......", ".......oo.......",
        ".......oo.......", ".......oo.......", "................", "................",
    ]
    return icons


def build_playbook(t: dict) -> Doc:
    P, I, A = t["paper"], t["ink"], t["accent"]
    W, H = 1000, 930
    flat = [item for _, items in INVENTORY for item in items]
    d = Doc(W, H, "Chapter II — THE PLAYBOOK — プレイブック",
            "Retro game inventory screen. THE PLAYBOOK. PLAYER 01 — MAHIJ GOSAI. "
            + " ".join(f"[ {cat} ] {', '.join(items)}." for cat, items in INVENTORY))
    page_frame(d, t, H)
    chapter_header(d, t, "II", "THE PLAYBOOK", "プレイブック")
    icons = icon_grids()
    pal = {"#": I, "o": A, "+": (I, 0.4)}

    sx, sy, sw, sh = 40, 162, 920, 728
    d.defs.append(f'<pattern id="lcd" width="6" height="6" patternUnits="userSpaceOnUse">'
                  f'<rect width="1.5" height="1.5" fill="{I}" fill-opacity="0.09"/></pattern>')
    d.add(f'<rect x="{sx + 10}" y="{sy + 10}" width="{sw - 20}" height="{sh - 20}" fill="url(#lcd)"/>')
    d.add(f'<g fill="{I}" shape-rendering="crispEdges"><path d="{pixel_frame(sx, sy, sw, sh, 4)}"/>'
          f'<path d="{pixel_frame(sx + 10, sy + 10, sw - 20, sh - 20, 2)}"/></g>')

    cx = sx + sw / 2
    d.add(d.text("pixel", "THE PLAYBOOK", cx, sy + 64, 28, I, anchor="middle", track=0.06))
    sub = 16
    left, right = "PLAYER 01", "MAHIJ GOSAI"
    lw, rw = d.measure("pixel", left, sub), d.measure("pixel", right, sub)
    dash, gap = 2 * sub, sub
    total = lw + gap + dash + gap + rw
    x = cx - total / 2
    d.add(d.text("pixel", left, x, sy + 100, sub, A))
    d.add(f'<rect x="{n(x + lw + gap)}" y="{sy + 100 - sub * 0.5 - 1}" width="{dash}" height="2.5" fill="{I}"/>')
    d.add(d.text("pixel", right, x + lw + 2 * gap + dash, sy + 100, sub, I))
    d.add(f'<g fill="{I}" shape-rendering="crispEdges"><rect x="{sx + 10}" y="{sy + 124}" width="{sw - 20}" height="4"/>'
          f'<rect x="{sx + 10}" y="{sy + 132}" width="{sw - 20}" height="2"/></g>')

    mx0, my0, mw, mh, mg = 72, sy + 160, 414, 252, 28
    slots = []
    for idx, (cat, items) in enumerate(INVENTORY):
        mx = mx0 + (idx % 2) * (mw + mg)
        my = my0 + (idx // 2) * (mh + mg - 4)
        d.add(f'<path fill="{P}" d="{pixel_block(mx, my, mw, mh, 3)}"/>')
        d.add(f'<path fill="{I}" shape-rendering="crispEdges" d="{pixel_frame(mx, my, mw, mh, 3)}'
              f'M{mx + 3} {my + 3}h{mw - 6}v40h{-(mw - 6)}z"/>')
        lab = 18
        bx = mx + 20
        d.add(d.text("pixel", "[", bx, my + 31, lab, A))
        word = f" {cat} "
        d.add(d.text("pixel", word, bx + d.measure("pixel", "[", lab), my + 31, lab, P))
        d.add(d.text("pixel", "]", bx + d.measure("pixel", "[" + word, lab), my + 31, lab, A))
        studs = "".join(f"M{n(mx + mw - 26 - k * 16)} {my + 17}h8v8h-8z" for k in range(4))
        d.add(f'<path fill="none" stroke="{P}" stroke-width="1.5" d="{studs}"/>')
        for k, item in enumerate(items):
            ry = my + 58 + k * 47
            tile = pixel_frame(mx + 14, ry, 42, 42, 2)
            d.add(f'<path fill="{I}" shape-rendering="crispEdges" d="{tile}"/>')
            art = pixels(icons[item], mx + 17, ry + 3, 2.25, pal)
            if cat == "POWER-UPS":
                art = f'<g class="bob b{k}">{art}<path class="spark s{k}" fill="{A}" d="M{mx + 51} {ry - 5}h3v3h-3zM{mx + 48} {ry - 2}h3v3h-3zM{mx + 54} {ry - 2}h3v3h-3zM{mx + 51} {ry + 1}h3v3h-3z"/></g>'
            d.add(f'<g shape-rendering="crispEdges">{art}</g>')
            d.add(d.text("term", item, mx + 74, ry + 31, 35, I))
            slots.append((mx + 8, ry - 4))

    # Selection cursor: blinking orange corner brackets that step through every slot.
    sw_, sh_ = mw - 16, 50
    c = 12
    br = (f"M0 0h{c}v3h{-c + 3}v{c - 3}h-3zM{sw_} 0h{-c}v3h{c - 3}v{c - 3}h3z"
          f"M0 {sh_}h{c}v-3h{-c + 3}v{-c + 3}h-3zM{sw_} {sh_}h{-c}v-3h{c - 3}v{-c + 3}h3z")
    step = 1.6
    T = step * len(slots)
    vals = ";".join(f"{n(x)} {n(y)}" for x, y in slots)
    kt = ";".join(f"{i / len(slots):.4f}".rstrip("0").rstrip(".") if i else "0" for i in range(len(slots)))
    sel = (f'<rect width="{sw_}" height="{sh_}" fill="{A}" fill-opacity="0.12"/>'
           f'<path class="sel" fill="{A}" d="{br}"/>')
    d.add(f'<g class="anim" transform="translate({n(slots[0][0])} {n(slots[0][1])})">'
          f'<animateTransform attributeName="transform" type="translate" dur="{n(T)}s" '
          f'repeatCount="indefinite" calcMode="discrete" keyTimes="{kt}" values="{vals}"/>{sel}</g>')
    d.add(f'<g class="still" transform="translate({n(slots[0][0])} {n(slots[0][1])})">{sel}</g>')
    d.css.append(".sel{animation:sel 0.8s steps(1,end) infinite}"
                 "@keyframes sel{0%{opacity:1}50%{opacity:0.25}}"
                 ".bob{animation:bob 2.4s steps(2,jump-none) infinite}"
                 "@keyframes bob{0%,100%{transform:translateY(0)}50%{transform:translateY(-3px)}}"
                 ".spark{opacity:0;animation:spark 2.4s steps(1,end) infinite}"
                 "@keyframes spark{0%{opacity:0}40%{opacity:1}60%{opacity:0}}"
                 + "".join(f".b{k},.s{k}{{animation-delay:{k * 0.6:.1f}s}}" for k in range(4)))
    d.css.append(reduced_motion_css())
    assert len(flat) == 16
    return d


# ---------------------------------------------------------------------------
# Chapter III: THE ARCADE (theme-neutral, the whole banner is a link)
# ---------------------------------------------------------------------------

NES = {
    "k": INK, "b": "#C84C0C", "h": "#FCBCB0", "q": "#FC9838", "y": "#FCC33C", "w": "#FFF4D6",
    "d": "#8C2A04", "G": "#00A800", "L": "#80D010", "D": "#005800", "c": "#FCFCFC", "s": "#A4E4FC",
}
SKY = "#5C94FC"


def brick_tile() -> list[str]:
    rows = []
    for r in range(16):
        band, rr = divmod(r, 4)
        if rr == 3:
            rows.append("k" * 16)
            continue
        joints = (7, 15) if band % 2 == 0 else (3, 11)
        rows.append("".join("k" if c in joints else ("h" if rr == 0 else "b") for c in range(16)))
    return rows


def ground_tile() -> list[str]:
    """Original staggered stone course: bevelled blocks, half-offset on alternate rows."""
    rows = []
    for r in range(16):
        course, rr = divmod(r, 8)
        joint = 15 if course == 0 else 7
        row = ""
        for c in range(16):
            cc = (c - joint - 1) % 16
            if rr == 7 or c == joint:
                row += "k"
            elif rr == 0 or cc == 0:
                row += "h"
            elif rr == 6 or cc == 14:
                row += "d"
            else:
                row += "b"
        rows.append(row)
    return rows


QBLOCK = [
    ".kkkkkkkkkkkkkk.", "kqqqqqqqqqqqqqqk", "kqkqqqqqqqqqqkqk", "kqqqqqbbbbqqqqqk",
    "kqqqqbbkkbbqqqqk", "kqqqqbbkqbbkqqqk", "kqqqqqkkqbbkqqqk", "kqqqqqqqbbkkqqqk",
    "kqqqqqqbbkkqqqqk", "kqqqqqqbbkqqqqqk", "kqqqqqqqkkqqqqqk", "kqqqqqqbbqqqqqqk",
    "kqqqqqqbbkqqqqqk", "kqkqqqqqkkqqqkqk", "kqqqqqqqqqqqqqqk", ".kkkkkkkkkkkkkk.",
]
COIN = [
    "..kkkk..", ".kyyyyk.", "kyywdyyk", "kyywdyyk", "kyywdyyk", "kyywdyyk",
    "kyywdyyk", "kyywdyyk", "kyywdyyk", "kyywdyyk", ".kyyyyk.", "..kkkk..",
]


def pipe(height: int) -> list[str]:
    head = ["k"] + ["G", "L", "L"] + ["G"] * 2 + ["L"] + ["G"] * 19 + ["D"] * 5 + ["k"]
    body = ["k"] + ["G", "L", "L"] + ["G"] + ["L"] + ["G"] * 17 + ["D"] * 4 + ["k"]
    rows = ["k" * 32] + ["".join(head)] * 12 + ["k" * 32]
    rows += ["." * 2 + "".join(body) + "." * 2] * (height - 14)
    return rows


def blob(w: int, h: int, circles, flat: tuple[int, int, int, int] | None, fill: str, shade: str,
         shade_from: float) -> list[str]:
    def inside(x, y):
        if flat and flat[0] <= x <= flat[2] and flat[1] <= y <= flat[3]:
            return True
        return any((x - cx) ** 2 + (y - cy) ** 2 <= r * r for cx, cy, r in circles)
    g = Grid(w, h)
    g.shape(inside, fill, "k")
    rows = g.rows()
    return [row.replace(fill, shade) if i >= h * shade_from else row for i, row in enumerate(rows)]


def build_arcade() -> Doc:
    W, H = 1000, 740
    d = Doc(W, H, "Chapter III — THE ARCADE — ゲームセンター",
            "SUPER MARIO BROS. Because growing up doesn't mean growing out of the classics. "
            "CLICK TO PLAY. Original pixel-art arcade scene with blue sky, clouds, green pipes, "
            "brick platforms, mystery blocks and coins.")
    t = {"paper": INK, "ink": CREAM, "accent": ORANGE}
    page_frame(d, t, H, fill=INK, stroke=INK)
    d.add(f'<rect x="16" y="16" width="968" height="{H - 32}" fill="none" stroke="{ORANGE}" stroke-width="1.5"/>')
    chapter_header(d, t, "III", "THE ARCADE", "ゲームセンター")

    sx, sy, sw, sh, u = 40, 160, 918, 540, 3
    L = 640
    gy = 148
    d.defs.append(f'<clipPath id="screen"><rect x="{sx}" y="{sy}" width="{sw}" height="{sh}"/></clipPath>')
    d.defs.append(f'<pattern id="ground" width="16" height="16" patternUnits="userSpaceOnUse">'
                  f'{pixels(ground_tile(), 0, 0, 1, NES)}</pattern>')
    d.defs.append(f'<pattern id="scan" width="4" height="4" patternUnits="userSpaceOnUse">'
                  f'<rect width="4" height="1.2" fill="#000" fill-opacity="0.08"/></pattern>')
    brick = brick_tile()

    cloud = blob(48, 24, [(13, 14, 8), (23, 10, 9.5), (33, 12, 8.5), (41, 16, 5.5), (7, 17, 5)],
                 (6, 14, 43, 21), "c", "s", 0.78)
    small_cloud = blob(32, 20, [(10, 12, 6.5), (18, 9, 7.5), (26, 13, 5)], (5, 11, 29, 17), "c", "s", 0.75)
    hill_big = blob(80, 36, [(40, 40, 38)], None, "G", "G", 2)
    hill_small = blob(48, 20, [(24, 24, 22)], None, "G", "G", 2)
    bush = blob(40, 14, [(9, 10, 6), (19, 7, 8), (30, 10, 6.5)], (4, 9, 36, 13), "L", "G", 0.7)

    def layer(items: list[str]) -> str:
        inner = "".join(items)
        return f'{inner}<g transform="translate({L} 0)">{inner}</g>'

    def spot(grid, x, y, pal=NES):
        return pixels(grid, x, y, 1, pal)

    clouds = [spot(cloud, 24, 18), spot(small_cloud, 150, 40), spot(cloud, 250, 10),
              spot(small_cloud, 395, 28), spot(cloud, 500, 44), spot(small_cloud, 600, 14)]
    hills = [spot(hill_big, 10, gy - 36), spot(hill_small, 200, gy - 20), spot(hill_big, 330, gy - 36),
             spot(hill_small, 520, gy - 20)]
    spots = "".join(f"M{x} {y}h2v1h-2z" for x, y in [(36, 128), (50, 134), (44, 120), (226, 140), (356, 128), (370, 134), (544, 140)])
    hills.append(f'<path fill="{NES["D"]}" d="{spots}"/>')

    world = [f'<rect x="0" y="{gy}" width="{L}" height="32" fill="url(#ground)"/>']
    world.append(spot(pipe(32), 54, gy - 32))
    world.append(spot(bush, 112, gy - 14))
    for i, kind in enumerate("bqbqb"):
        world.append(f'<g class="qb">{spot(QBLOCK, 150 + 16 * i, 104)}</g>' if kind == "q"
                     else spot(brick, 150 + 16 * i, 104))
    coins = [(258, 124), (274, 118), (290, 124), (456, 82 + 10), (476, 88), (496, 92)]
    world.append(spot(pipe(42), 330, gy - 42))
    world.append(f'<g class="qb">{spot(QBLOCK, 404, 98)}</g>')
    for i in range(3):
        world.append(spot(brick, 450 + 16 * i, 108))
    world.append(spot(bush, 530, gy - 14))
    world.append(spot(pipe(24), 590, gy - 24))
    for i, (x, y) in enumerate(coins):
        world.append(f'<g class="coin c{i % 3}">{spot(COIN, x, y)}</g>')

    scene = [
        f'<rect x="{sx}" y="{sy}" width="{sw}" height="{sh}" fill="{SKY}"/>',
        f'<g class="pan p3"><g transform="translate({sx} {sy}) scale({u})" shape-rendering="crispEdges">{layer(clouds)}</g></g>',
        f'<g class="pan p2"><g transform="translate({sx} {sy}) scale({u})" shape-rendering="crispEdges">{layer(hills)}</g></g>',
        f'<g class="pan p1"><g transform="translate({sx} {sy}) scale({u})" shape-rendering="crispEdges">{layer(world)}</g></g>',
    ]

    # Title plate.
    pcx = sx + sw / 2
    pw, ph = 704, 262
    px_, py_ = pcx - pw / 2, sy + 22
    plate = [
        f'<path fill="{INK}" d="{pixel_block(px_ + 9, py_ + 9, pw, ph, 6)}"/>',
        f'<path fill="{ORANGE}" d="{pixel_block(px_, py_, pw, ph, 6)}"/>',
        f'<path fill="{CREAM}" fill-opacity="0.55" d="M{n(px_ + 10)} {n(py_ + 8)}h{n(pw - 20)}v4h{n(-(pw - 20))}z'
        f'M{n(px_ + 8)} {n(py_ + 10)}h4v{n(ph - 20)}h-4z"/>',
        f'<path fill="{INK}" fill-opacity="0.28" d="M{n(px_ + 10)} {n(py_ + ph - 12)}h{n(pw - 20)}v4h{n(-(pw - 20))}z'
        f'M{n(px_ + pw - 12)} {n(py_ + 10)}h4v{n(ph - 20)}h-4z"/>',
        f'<path fill="{INK}" shape-rendering="crispEdges" d="{pixel_frame(px_, py_, pw, ph, 4)}"/>',
    ]
    title = "SUPER MARIO BROS."
    ty = py_ + 72
    plate.append(d.text("pixel", title, pcx + 3, ty + 3, 35, CREAM, anchor="middle"))
    plate.append(d.text("pixel", title, pcx, ty, 35, INK, anchor="middle"))
    desc = ["Because growing up doesn't mean", "growing out of the classics."]
    for i, line in enumerate(desc):
        plate.append(d.text("term", line, pcx, ty + 54 + i * 34, 38, INK, anchor="middle"))
    bw, bh = 476, 60
    bx, by = pcx - bw / 2, py_ + ph - bh - 24
    cta = "CLICK TO PLAY"
    cs = 25
    tw = d.measure("pixel", cta, cs)
    tri_w = 20
    start = pcx - (tri_w + 20 + tw) / 2
    plate += [
        f'<path fill="{INK}" d="{pixel_block(bx, by, bw, bh, 4)}"/>',
        f'<path class="ring" fill="{CREAM}" shape-rendering="crispEdges" d="{pixel_frame(bx + 5, by + 5, bw - 10, bh - 10, 3)}"/>',
        f'<path class="arrow" fill="{ORANGE}" d="M{n(start)} {n(by + 18)}h5v24h-5zM{n(start + 5)} {n(by + 21)}h5v18h-5z'
        f'M{n(start + 10)} {n(by + 24)}h5v12h-5zM{n(start + 15)} {n(by + 27)}h5v6h-5z"/>',
        d.text("pixel", cta, start + tri_w + 20, by + bh / 2 + cs / 2, cs, CREAM),
    ]
    d.add(f'<g clip-path="url(#screen)">{"".join(scene)}{"".join(plate)}'
          f'<rect x="{sx}" y="{sy}" width="{sw}" height="{sh}" fill="url(#scan)"/></g>')
    d.add(f'<path fill="{CREAM}" shape-rendering="crispEdges" d="{pixel_frame(sx - 6, sy - 6, sw + 12, sh + 12, 4)}"/>')

    span = L * u
    d.css.append(
        ".pan{animation:pan linear infinite}.p1{animation-duration:64s}.p2{animation-duration:128s}"
        ".p3{animation-duration:200s}"
        f"@keyframes pan{{from{{transform:translateX(0)}}to{{transform:translateX(-{span}px)}}}}"
        ".coin{animation:coin 1.2s steps(4,end) infinite;transform-box:fill-box;transform-origin:center}"
        ".c1{animation-delay:-0.3s}.c2{animation-delay:-0.6s}"
        "@keyframes coin{0%{transform:scaleX(1)}25%{transform:scaleX(0.55)}50%{transform:scaleX(0.15)}75%{transform:scaleX(0.55)}}"
        ".qb{animation:qb 1.6s steps(1,end) infinite}"
        "@keyframes qb{0%,60%{opacity:1}70%{opacity:0.78}85%{opacity:0.9}}"
        ".arrow{animation:arrow 1s steps(1,end) infinite}"
        "@keyframes arrow{0%{opacity:1}50%{opacity:0}}"
        ".ring{animation:ring 1s steps(1,end) infinite}"
        f"@keyframes ring{{0%{{fill:{CREAM}}}50%{{fill:{ORANGE}}}}}"
    )
    d.css.append(f"{REDUCED_MOTION}{{*{{animation:none!important}}}}")
    return d



# Compact profile variants. Keep the full-size artwork as a separate archive.
def build_engineer_compact(t: dict) -> Doc:
    d = build_engineer(t)
    old = d.body[:]
    gaze = next(x for x in old if 'clip-path="url(#pa)"' in x)
    king = next(x for x in old if 'clip-path="url(#pc)"' in x)
    P, I, A = t["paper"], t["ink"], t["accent"]
    d.h = 362
    d.body = []
    page_frame(d, t, d.h)
    chapter_header(d, t, "I", "THE ENGINEER", "エンジニア")
    d.add(f'<rect x="40" y="156" width="920" height="180" fill="{P}" stroke="{I}" stroke-width="2"/>')
    body = INTRO.rsplit(" I value loyalty.", 1)[0]
    lines = wrap_width(d, "serif", body, 37, 590)
    assert len(lines) <= 3
    for i, line in enumerate(lines):
        d.add(d.text("serif", line, 62, 195 + i * 40, 37, I))
    last_y = 195 + len(lines) * 40
    d.add(d.text("serif-i", "I value loyalty.", 62, last_y, 37, I))
    d.add(f'<rect x="62" y="{last_y+8}" width="{n(d.measure("serif-i","I value loyalty.",37))}" height="2.5" fill="{A}"/>')
    # Both original manga panels remain visible, scaled uniformly in the right column.
    d.add(f'<g transform="translate(668 165) scale(.307) translate(-40 -160)">{gaze}</g>')
    d.add(f'<rect x="668" y="165" width="282.44" height="58.33" fill="none" stroke="{I}" stroke-width="1.5"/>')
    d.add(f'<g transform="translate(754 229) scale(.35) translate(-640 -366)">{king}</g>')
    d.add(f'<rect x="753" y="229" width="112" height="94.5" fill="none" stroke="{I}" stroke-width="1.5"/>')
    return d


def build_playbook_compact(t: dict) -> Doc:
    P, I, A = t["paper"], t["ink"], t["accent"]
    d = Doc(1000, 420, "Chapter II — THE PLAYBOOK — プレイブック",
            "PLAYER 01 — MAHIJ GOSAI. " + " ".join(f"[ {c} ] {', '.join(items)}." for c, items in INVENTORY))
    page_frame(d, t, d.h)
    chapter_header(d, t, "II", "THE PLAYBOOK", "プレイブック")
    icons = icon_grids()
    pal = {"#": I, "o": A, "+": (I, 0.4)}
    d.add(d.text("pixel", "PLAYER 01", 42, 166, 15, A))
    d.add(d.text("pixel", "MAHIJ GOSAI", 958, 166, 15, I, anchor="end"))
    for idx, (cat, items) in enumerate(INVENTORY):
        x, y = 40 + (idx % 2)*468, 180 + (idx // 2)*112
        w, h = 452, 104
        d.add(f'<path fill="{P}" d="{pixel_block(x,y,w,h,3)}"/>')
        d.add(f'<path fill="{I}" d="{pixel_frame(x,y,w,h,3)}M{x+3} {y+3}h{w-6}v29h-{w-6}z"/>')
        d.add(d.text("pixel", f"[ {cat} ]", x+14, y+23, 15, P))
        for j, item in enumerate(items):
            ix, iy = x+12+(j%2)*220, y+39+(j//2)*30
            d.add(f'<g shape-rendering="crispEdges">{pixels(icons[item],ix,iy,1.05,pal)}</g>')
            sz = 32
            while d.measure("term",item,sz) > 189:
                sz -= 1
            assert sz >= 26, item
            d.add(d.text("term",item,ix+23,iy+20,sz,I))
    return d


def build_arcade_compact() -> Doc:
    d = build_arcade()
    scene = next(x for x in d.body if 'clip-path="url(#screen)"' in x)
    d.h = 274
    d.body = []
    t = {"paper":INK, "ink":CREAM, "accent":ORANGE}
    page_frame(d,t,d.h,fill=INK,stroke=INK)
    d.add(f'<rect x="16" y="16" width="968" height="242" fill="none" stroke="{ORANGE}" stroke-width="1.5"/>')
    d.add(f'<rect x="40" y="37" width="11" height="11" fill="{ORANGE}"/>')
    d.add(d.text("mono-b","CHAPTER III",63,48,16.5,CREAM,track=.24))
    d.add(d.text("serif","THE ARCADE",38,108,66,CREAM))
    d.add(d.text("pixel","SUPER MARIO BROS.",42,151,23,ORANGE))
    d.add(d.text("term","Because growing up doesn't mean",42,183,28,CREAM))
    d.add(d.text("term","growing out of the classics.",42,207,28,CREAM))
    d.add(d.text("pixel","CLICK TO PLAY",42,244,20,CREAM))
    d.add(f'<g transform="translate(572 26) scale(.412) translate(-40 -160)">{scene}</g>')
    d.add(f'<rect x="571" y="25" width="380.2" height="224.5" fill="none" stroke="{CREAM}" stroke-width="2"/>')
    return d


# ---------------------------------------------------------------------------
# Closing
# ---------------------------------------------------------------------------


def build_closing(t: dict) -> Doc:
    P, I, A = t["paper"], t["ink"], t["accent"]
    W, H = 1000, 300
    rng = random.Random(7)
    d = Doc(W, H, "つづく", "つづく")
    page_frame(d, t, H)
    d.defs.append('<clipPath id="pg"><rect x="7.5" y="7.5" width="985" height="285"/></clipPath>')
    k = 1.0 if t["name"] == "light" else 0.78
    tone = halftone(6, 6, 994, 294, 8,
                    lambda x, y: k * 3.2 * max(0, 1 - math.hypot(x - 0, y - 300) / 520) ** 1.4)
    tone2 = halftone(6, 6, 994, 294, 8,
                     lambda x, y: k * 2.4 * max(0, 1 - math.hypot(x - 1000, y - 0) / 360) ** 1.4)
    d.add(f'<g clip-path="url(#pg)"><path fill="{I}" d="{tone}{tone2}"/></g>')
    size = 168
    word = "つづく"
    w = d.measure("brush", word, size)
    x = 500 - w / 2
    d.add(f'<g transform="rotate(-4 500 160)">{d.text("brush", word, x, 212, size, I)}</g>')
    splats = "".join(dot(x + w + rng.uniform(4, 40), 224 + rng.uniform(-12, 22), rng.uniform(1.2, 3.2))
                     for _ in range(5))
    d.add(f'<path fill="{I}" d="{splats}"/>')
    d.add(f'<circle class="drop" cx="{n(x + w + 22)}" cy="214" r="8" fill="{A}"/>')
    d.css.append(".drop{animation:drop 3.2s ease-in-out infinite;transform-box:fill-box;transform-origin:center}"
                 "@keyframes drop{0%,100%{transform:scale(1)}50%{transform:scale(1.3)}}")
    d.css.append(f"{REDUCED_MOTION}{{*{{animation:none!important}}}}")
    return d


# ---------------------------------------------------------------------------
# README
# ---------------------------------------------------------------------------


def picture(base: str, alt: str) -> str:
    return (f'<picture>\n  <source media="(prefers-color-scheme: dark)" srcset="{base}-dark.svg">\n'
            f'  <img src="{base}-light.svg" width="720" alt="{esc(alt)}">\n</picture>')


def build_readme() -> str:
    quotes = " ".join(f"{i}. {q}" for i, q in enumerate(QUOTES, 1))
    inventory = " ".join(f"[ {c} ] {', '.join(items)}." for c, items in INVENTORY)
    blocks = [
        '<div align="center">',
        picture("assets/hero/banner", "MAHIJ GOSAI // マヒジ・ゴーサイ. The story is still being written."),
        picture("assets/typography/quotes", f"Rotating quotes: {quotes}"),
        picture("assets/engineer/manga-compact", f"Chapter I — THE ENGINEER — エンジニア. {INTRO}"),
        picture("assets/playbook/inventory-compact",
                f"Chapter II — THE PLAYBOOK — プレイブック. THE PLAYBOOK. PLAYER 01 — MAHIJ GOSAI. {inventory}"),
        f'<a href="{GAME_URL}"><img src="assets/arcade/arcade-compact.svg" width="720" '
        f'alt="Chapter III — THE ARCADE — ゲームセンター. SUPER MARIO BROS. Because growing up doesn\'t mean '
        f'growing out of the classics. CLICK TO PLAY."></a>',
        ('<details><summary>Full-size artwork</summary>\n\n'
         + picture("assets/engineer/manga", f"Chapter I — THE ENGINEER — エンジニア. {INTRO}") + "\n\n"
         + picture("assets/playbook/inventory", f"Chapter II — THE PLAYBOOK — プレイブック. {inventory}") + "\n\n"
         + f'<a href="{GAME_URL}"><img src="assets/arcade/arcade-banner.svg" width="720" alt="Play Super Mario Bros."></a>\n\n</details>'),
        "</div>",
    ]
    return "\n\n".join(blocks) + "\n"


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def validate() -> list[str]:
    problems = []
    for svg in sorted(ASSETS.rglob("*.svg")):
        rel = svg.relative_to(ROOT)
        text = svg.read_text(encoding="utf-8")
        try:
            ET.fromstring(text)
        except ET.ParseError as e:
            problems.append(f"{rel}: invalid XML ({e})")
            continue
        ids = set(re.findall(r'\bid="([^"]+)"', text))
        refs = set(re.findall(r'href="#([^"]+)"', text)) | set(re.findall(r"url\(#([^)]+)\)", text))
        for r in sorted(refs - ids):
            problems.append(f"{rel}: dangling reference #{r}")
        if re.search(r"<script|\son\w+=|<foreignObject|https?://(?!www\.w3\.org)", text):
            problems.append(f"{rel}: contains scripts, event handlers or external URLs")
        if svg.stat().st_size > 400_000:
            problems.append(f"{rel}: larger than 400 KB")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for path in re.findall(r'(?:src|srcset)="([^"]+)"', readme):
        if not path.startswith("http") and not (ROOT / path).exists():
            problems.append(f"README.md: missing asset {path}")
    if "<script" in readme or "<iframe" in readme:
        problems.append("README.md: contains script or iframe")
    return problems


def main() -> None:
    print("Generating assets")
    for name, t in THEMES.items():
        write(ASSETS / "hero" / f"banner-{name}.svg", build_hero(t))
        write(ASSETS / "typography" / f"quotes-{name}.svg", build_quotes(t))
        write(ASSETS / "engineer" / f"manga-{name}.svg", build_engineer(t))
        write(ASSETS / "playbook" / f"inventory-{name}.svg", build_playbook(t))
        write(ASSETS / "closing" / f"ending-{name}.svg", build_closing(t))
        write(ASSETS / "engineer" / f"manga-compact-{name}.svg", build_engineer_compact(t))
        write(ASSETS / "playbook" / f"inventory-compact-{name}.svg", build_playbook_compact(t))
    write(ASSETS / "arcade" / "arcade-banner.svg", build_arcade())
    write(ASSETS / "arcade" / "arcade-compact.svg", build_arcade_compact())
    (ROOT / "README.md").write_text(build_readme(), encoding="utf-8")
    print("  README.md")
    if "--check" in sys.argv:
        problems = validate()
        for p in problems:
            print(f"  FAIL {p}")
        print("Validation passed" if not problems else f"{len(problems)} problem(s)")
        sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
