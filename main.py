#!/usr/bin/env python3
"""It Only Soaked Itself -- World's Worst Alarm Clock: Wake the Cat.

Final-round entry. The program draws one caption-free 1024x1024 PNG to
$MAKEFUN_OUTPUT_DIR/entry.png using only the Python standard library:
a tiny rasteriser (scanline polygon fills, stroked polylines, alpha
spans) renders the scene at 2x and box-downsamples it, then a hand
written PNG encoder (zlib + struct) writes the file. No text, letters
or numerals appear anywhere in the picture.

Candidate concepts drafted for this round, and why two were dropped:

1. "It Rang Itself Apart" -- the clock vibrates so hard its bells,
   gears and springs fly off while the cat sleeps on. Dropped: the
   shaking-apart gag is a crowded cluster, and the cat is only a
   passive bystander, so the joke has just one beat.
2. "Breakfast Bribery" -- the clock waves the 47th fish under the
   cat's nose beside a huge pile of rejected fish. Dropped: the bribe
   reads slowly at thumbnail size, the fish pile clutters the frame,
   and a drooling cat looks half-awake rather than impossibly asleep.
3. "It Only Soaked Itself" (chosen) -- the clock has climbed a ladder
   to dump a whole bucket of water on the cat, but the cat is asleep
   under a glass dome: the water sheets harmlessly off the glass,
   pools on the floor, and splashes back over the clock, which stands
   dripping and defeated. One instantly readable mechanism (ladder,
   bucket, dome), a clear cause and a humiliating effect, and the
   orange cat utterly dry and unbothered at the centre of it.
"""

import math
import os
import struct
import zlib

SS = 2                 # supersampling factor
SIZE = 1024            # final image is SIZE x SIZE
W = SIZE * SS          # internal canvas width/height

INK = (74, 44, 32)     # warm dark brown used for every outline


class Canvas:
    """A tiny RGB rasteriser working in 1024-space coordinates."""

    def __init__(self):
        self.px = bytearray(W * W * 3)

    # -- low level span fills -------------------------------------------
    def _span(self, y, x0, x1, color, alpha=1.0):
        """Fill one horizontal run on internal row y from x0 to x1."""
        if y < 0 or y >= W:
            return
        x0 = max(0, int(x0))
        x1 = min(W - 1, int(x1))
        if x1 < x0:
            return
        base = (y * W + x0) * 3
        n = x1 - x0 + 1
        if alpha >= 1.0:
            self.px[base:base + n * 3] = bytes(color) * n
        else:
            keep = 1.0 - alpha
            r, g, b = color
            buf = self.px
            for i in range(base, base + n * 3, 3):
                buf[i] = int(buf[i] * keep + r * alpha)
                buf[i + 1] = int(buf[i + 1] * keep + g * alpha)
                buf[i + 2] = int(buf[i + 2] * keep + b * alpha)

    def gradient(self, top, bottom, y0=0, y1=SIZE):
        """Vertical two-colour gradient between two 1024-space rows."""
        rows = max(1, int((y1 - y0) * SS))
        for i in range(rows):
            t = i / rows
            color = tuple(int(top[c] + (bottom[c] - top[c]) * t)
                          for c in range(3))
            self._span(int(y0 * SS) + i, 0, W - 1, color)

    # -- filled shapes ----------------------------------------------------
    def polygon(self, points, color, alpha=1.0):
        """Scanline-fill a polygon given in 1024-space points."""
        pts = [(x * SS, y * SS) for x, y in points]
        ys = [p[1] for p in pts]
        y_lo, y_hi = int(min(ys)), int(max(ys))
        edges = []
        for i in range(len(pts)):
            x1, y1 = pts[i]
            x2, y2 = pts[(i + 1) % len(pts)]
            if y1 != y2:
                edges.append((x1, y1, x2, y2))
        for y in range(y_lo, y_hi + 1):
            yc = y + 0.5
            hits = []
            for x1, y1, x2, y2 in edges:
                if (y1 <= yc < y2) or (y2 <= yc < y1):
                    hits.append(x1 + (yc - y1) * (x2 - x1) / (y2 - y1))
            hits.sort()
            for i in range(0, len(hits) - 1, 2):
                self._span(y, hits[i], hits[i + 1], color, alpha)

    def ellipse(self, cx, cy, rx, ry, color, alpha=1.0, rot=0.0,
                a0=0.0, a1=360.0):
        """Fill an (optionally rotated / partial) ellipse via polygon."""
        steps = max(24, int(max(rx, ry) * 0.9))
        sweep = a1 - a0
        pts = []
        cr, sr = math.cos(math.radians(rot)), math.sin(math.radians(rot))
        for i in range(steps + 1):
            t = math.radians(a0 + sweep * i / steps)
            ex, ey = rx * math.cos(t), ry * math.sin(t)
            pts.append((cx + ex * cr - ey * sr, cy + ex * sr + ey * cr))
        if sweep < 360.0:
            pts.append((cx, cy))
        self.polygon(pts, color, alpha)

    def rect(self, x, y, w, h, color, alpha=1.0):
        self.polygon([(x, y), (x + w, y), (x + w, y + h), (x, y + h)],
                     color, alpha)

    # -- stroked shapes ---------------------------------------------------
    def line(self, p1, p2, width, color, alpha=1.0):
        """One thick segment: a rotated rectangle plus round caps."""
        x1, y1 = p1
        x2, y2 = p2
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / length * width / 2, dx / length * width / 2
        self.polygon([(x1 + nx, y1 + ny), (x2 + nx, y2 + ny),
                       (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)],
                      color, alpha)
        self.ellipse(x1, y1, width / 2, width / 2, color, alpha)
        self.ellipse(x2, y2, width / 2, width / 2, color, alpha)

    def polyline(self, points, width, color, alpha=1.0, closed=False):
        pts = list(points) + ([points[0]] if closed else [])
        for i in range(len(pts) - 1):
            self.line(pts[i], pts[i + 1], width, color, alpha)

    def arc(self, cx, cy, rx, ry, a0, a1, width, color, alpha=1.0,
            rot=0.0):
        """Stroke an elliptical arc, angles in degrees (0 = right)."""
        steps = max(12, int(abs(a1 - a0) / 4))
        cr, sr = math.cos(math.radians(rot)), math.sin(math.radians(rot))
        pts = []
        for i in range(steps + 1):
            t = math.radians(a0 + (a1 - a0) * i / steps)
            ex, ey = rx * math.cos(t), ry * math.sin(t)
            pts.append((cx + ex * cr - ey * sr, cy + ex * sr + ey * cr))
        self.polyline(pts, width, color, alpha)

    def outline_ellipse(self, cx, cy, rx, ry, width=7, color=INK,
                        alpha=1.0, rot=0.0):
        self.arc(cx, cy, rx, ry, 0, 360, width, color, alpha, rot)

    def drop(self, cx, cy, size, color, alpha=1.0, tilt=0.0):
        """A teardrop: round bottom, pointed top, optionally tilted."""
        pts = []
        cr, sr = math.cos(math.radians(tilt)), math.sin(math.radians(tilt))
        for i in range(25):
            t = i / 24 * 2 * math.pi
            # radius swells near the bottom, pinches at the top
            r = size * (0.55 + 0.45 * math.sin(t / 2 + math.pi / 2))
            ex = r * math.sin(t) * 0.72
            ey = -size * math.cos(t) * (1.25 if math.cos(t) > 0 else 0.8)
            pts.append((cx + ex * cr - ey * sr, cy + ex * sr + ey * cr))
        self.polygon(pts, color, alpha)

    # -- output -------------------------------------------------------------
    def downsample(self):
        """Box-downsample the SS canvas to SIZE x SIZE RGB bytes."""
        src, out = self.px, bytearray(SIZE * SIZE * 3)
        step = W * 3
        for y in range(SIZE):
            r0 = (2 * y) * step
            r1 = r0 + step
            o = y * SIZE * 3
            for x in range(SIZE):
                i = x * 6
                j = o + x * 3
                out[j] = (src[r0 + i] + src[r0 + i + 3] +
                          src[r1 + i] + src[r1 + i + 3]) >> 2
                out[j + 1] = (src[r0 + i + 1] + src[r0 + i + 4] +
                              src[r1 + i + 1] + src[r1 + i + 4]) >> 2
                out[j + 2] = (src[r0 + i + 2] + src[r0 + i + 5] +
                              src[r1 + i + 2] + src[r1 + i + 5]) >> 2
        return bytes(out)


def write_png(path, rgb):
    """Write SIZE x SIZE RGB bytes as a PNG file."""
    raw = bytearray()
    stride = SIZE * 3
    for y in range(SIZE):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        body = tag + data
        return (struct.pack(">I", len(data)) + body +
                struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n" +
           chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2,
                                      0, 0, 0)) +
           chunk(b"IDAT", zlib.compress(bytes(raw), 9)) +
           chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)


# ----------------------------------------------------------------------
# Scene: "It Only Soaked Itself"
# Layout (1024 space): ladder + clock + bucket on the left third, the
# glass dome with the sleeping orange cat on the right two thirds, the
# bucket's water arcing between them and splashing back onto the clock.
# ----------------------------------------------------------------------

WALL_TOP = (250, 231, 199)
WALL_BOT = (243, 205, 159)
FLOOR = (176, 101, 69)
FLOOR_DARK = (146, 79, 52)
RUG = (122, 74, 140)
RUG_RING = (232, 176, 92)
CAT = (244, 141, 52)
CAT_DARK = (214, 102, 33)
CAT_CREAM = (255, 226, 188)
CAT_PINK = (244, 150, 160)
CLOCK_RED = (203, 55, 48)
CLOCK_FACE = (255, 248, 230)
BELL = (246, 190, 74)
WOOD = (150, 98, 58)
WOOD_DARK = (112, 69, 38)
BUCKET = (96, 138, 168)
BUCKET_DARK = (66, 102, 132)
WATER = (74, 168, 224)
WATER_LIGHT = (168, 220, 248)
GLASS = (190, 226, 242)


def draw_room(c):
    c.gradient(WALL_TOP, WALL_BOT, 0, 812)
    # pale dawn sun disc, top right, kept quiet behind the action
    c.ellipse(902, 128, 74, 74, (252, 214, 140), alpha=0.55)
    c.ellipse(902, 128, 52, 52, (253, 226, 164), alpha=0.7)
    # skirting board and floor
    c.rect(0, 788, SIZE, 26, (255, 240, 214))
    c.rect(0, 810, SIZE, 4, INK, alpha=0.35)
    c.rect(0, 814, SIZE, SIZE - 814, FLOOR)
    for i, y in enumerate((852, 894, 940, 990)):
        c.line((0, y), (SIZE, y), 4, FLOOR_DARK, alpha=0.55)
    for x in (140, 430, 720, 950):
        c.line((x, 814), (x - 46, SIZE), 4, FLOOR_DARK, alpha=0.4)
    # round rug under the dome
    c.ellipse(688, 888, 348, 92, RUG)
    c.outline_ellipse(688, 888, 348, 92, 6, INK, alpha=0.55)
    c.ellipse(688, 888, 292, 72, (140, 90, 156))
    c.arc(688, 888, 320, 82, 0, 360, 7, RUG_RING, alpha=0.85)


def draw_cat(c):
    """The impossibly sleepy orange cat, curled up inside the dome."""
    # soft shadow the cat sleeps on
    c.ellipse(692, 852, 238, 44, (70, 40, 80), alpha=0.30)
    # curled body: big loaf with a haunch bump on the right
    c.ellipse(716, 758, 212, 112, CAT)
    c.ellipse(820, 722, 104, 96, CAT)
    c.outline_ellipse(716, 758, 212, 112, 8)
    c.arc(820, 722, 104, 96, -80, 80, 8, INK)
    # cream chest patch peeking out at the front
    c.ellipse(596, 792, 96, 58, CAT_CREAM)
    c.arc(596, 792, 96, 58, 15, 175, 6, INK, alpha=0.75)
    # back stripes: short curved strokes following the loaf
    for x, y, r in ((706, 682, 34), (768, 674, 38), (830, 682, 32)):
        c.arc(x, y + r, r, r, 222, 318, 12, CAT_DARK)
    # tail wrapped around the front, striped, tip tucked by the paws
    tail = [(884, 788), (828, 832), (716, 852), (612, 846), (540, 820)]
    c.polyline(tail, 44, CAT)
    for p in ((812, 828), (724, 846), (640, 844)):
        c.line((p[0] - 8, p[1] - 19), (p[0] + 8, p[1] + 19), 13,
               CAT_DARK)
    c.arc(540, 820, 23, 21, 90, 300, 7, INK)
    # front paws stretched out under the chin
    c.ellipse(560, 838, 74, 30, CAT)
    c.outline_ellipse(560, 838, 74, 30, 7)
    c.line((512, 824), (512, 850), 6, INK, alpha=0.7)
    c.line((540, 822), (540, 852), 6, INK, alpha=0.7)
    # head resting low on the left, cheek squashed on the paws
    c.ellipse(548, 716, 112, 96, CAT)
    c.outline_ellipse(548, 716, 112, 96, 8)
    # ears: one up, one flopped sideways in deep sleep
    c.polygon([(472, 656), (452, 566), (540, 622)], CAT)
    c.polyline([(472, 656), (452, 566), (540, 622)], 8, INK)
    c.polygon([(484, 640), (472, 592), (520, 624)], CAT_PINK)
    c.polygon([(606, 634), (700, 586), (652, 682)], CAT)
    c.polyline([(606, 634), (700, 586), (652, 682)], 8, INK)
    c.polygon([(622, 636), (674, 606), (648, 660)], CAT_PINK)
    # forehead stripes
    for x in (516, 548, 580):
        c.line((x, 630), (x, 660), 11, CAT_DARK)
    # cream muzzle, pink nose, one contented closed eye
    c.ellipse(512, 762, 62, 42, CAT_CREAM)
    c.polygon([(486, 736), (518, 736), (502, 756)], CAT_PINK)
    c.polyline([(486, 736), (518, 736), (502, 756)], 5, INK, closed=True)
    c.arc(502, 762, 20, 14, 15, 165, 6, INK)          # tiny smile
    c.arc(540, 706, 34, 24, 20, 160, 9, INK)          # shut eye curve
    c.arc(452, 700, 26, 18, 25, 155, 8, INK)          # other shut eye
    # whiskers drooping with sleep
    for dy in (-8, 6, 20):
        c.line((462, 748 + dy), (410, 744 + dy * 2), 5, INK, alpha=0.65)
        c.line((548, 750 + dy), (610, 756 + dy * 2), 5, INK, alpha=0.5)
    # sleep bubbles drifting up from the nose (no letters, ever)
    for x, y, r in ((566, 602, 13), (592, 544, 18), (578, 472, 24)):
        c.ellipse(x, y, r, r, WATER_LIGHT, alpha=0.5)
        c.outline_ellipse(x, y, r, r, 4, (120, 180, 215), alpha=0.8)
        c.ellipse(x - r * 0.35, y - r * 0.35, r * 0.28, r * 0.28,
                  (255, 255, 255), alpha=0.9)


def draw_dome(c, front=True):
    """Glass bell dome over the cat. Back pass tints, front pass shines."""
    cx, base, rx, ry = 688, 856, 292, 448
    if not front:
        c.ellipse(cx, base, rx, ry, GLASS, alpha=0.16, a0=180, a1=360)
        return
    # water sheeting down the outside of the glass
    for side in (-1, 1):
        pts = []
        for i in range(21):
            t = math.radians(270 + side * (8 + i * 3.6))
            pts.append((cx + (rx + 4) * math.cos(t),
                        base + (ry + 4) * math.sin(t)))
        c.polyline(pts, 12, WATER, alpha=0.75)
        c.polyline(pts, 5, WATER_LIGHT, alpha=0.8)
    # glass outline and a long highlight streak (a filled band, so the
    # alpha does not bead up where stroked segments overlap)
    c.arc(cx, base, rx, ry, 180, 360, 9, (110, 168, 198))
    for (hx, hy, hrx, hry, a0, a1, band) in (
            (cx - 38, base - 26, rx - 66, ry - 70, 202, 258, 17),
            (cx + 96, base - 10, rx - 130, ry - 120, 296, 328, 10)):
        outer, inner = [], []
        for i in range(25):
            t = math.radians(a0 + (a1 - a0) * i / 24)
            outer.append((hx + hrx * math.cos(t), hy + hry * math.sin(t)))
            inner.append((hx + (hrx - band) * math.cos(t),
                          hy + (hry - band) * math.sin(t)))
        c.polygon(outer + inner[::-1], (255, 255, 255), alpha=0.5)
    # brass base ring the dome sits in: a slim lip, so the cat's paws
    # and wrapped tail stay visible above it
    c.ellipse(cx, base + 16, rx + 16, 20, BELL)
    c.outline_ellipse(cx, base + 16, rx + 16, 20, 7)
    c.ellipse(cx, base + 12, rx - 10, 13, (214, 158, 52))
    # little knob handle on top, getting splashed
    c.ellipse(cx, base - ry - 16, 26, 22, BELL)
    c.outline_ellipse(cx, base - ry - 16, 26, 22, 6)


def draw_ladder(c):
    """Wooden step ladder the clock climbed, leaning toward the dome."""
    top_l, bot_l = (196, 356), (108, 884)
    top_r, bot_r = (330, 356), (300, 884)
    # rungs first, rails over them
    for i in range(6):
        t = i / 5
        y = 420 + t * 420
        xl = top_l[0] + (bot_l[0] - top_l[0]) * (y - 356) / 528
        xr = top_r[0] + (bot_r[0] - top_r[0]) * (y - 356) / 528
        c.line((xl, y), (xr, y), 30, WOOD)
        c.line((xl, y - 13), (xr, y - 13), 5, INK, alpha=0.6)
    c.line(bot_l, top_l, 34, WOOD_DARK)
    c.line(bot_r, top_r, 34, WOOD_DARK)
    c.line(bot_l, top_l, 22, WOOD)
    c.line(bot_r, top_r, 22, WOOD)
    # top platform the clock stands on, already puddled
    c.polygon([(176, 356), (356, 356), (366, 388), (166, 388)], WOOD)
    c.polyline([(176, 356), (356, 356), (366, 388), (166, 388)], 7, INK,
               closed=True)
    c.ellipse(268, 360, 84, 12, WATER, alpha=0.8)
    c.ellipse(268, 358, 52, 8, WATER_LIGHT, alpha=0.85)



def draw_bucket(c):
    """The huge bucket, tipped toward the dome, mid-pour."""
    # handle arc from the clock's hands to the bucket rim
    c.arc(452, 196, 92, 78, 150, 392, 10, INK, alpha=0.85)
    # body: a trapezoid leaning right, rim at the top
    body = [(392, 196), (548, 238), (516, 392), (408, 362)]
    c.polygon(body, BUCKET)
    c.polyline(body, 8, INK, closed=True)
    # metal bands and a rivet row
    c.line((398, 252), (540, 292), 12, BUCKET_DARK)
    c.line((404, 314), (528, 350), 12, BUCKET_DARK)
    for x, y in ((436, 272), (478, 282), (516, 292)):
        c.ellipse(x, y, 7, 7, (220, 236, 246))
    # open mouth of the bucket with water sloshing out of it
    c.ellipse(470, 216, 84, 30, BUCKET_DARK, rot=15)
    c.ellipse(478, 212, 74, 24, WATER, rot=15)
    c.ellipse(512, 204, 34, 13, WATER_LIGHT, rot=15)
    c.arc(470, 216, 84, 30, 0, 360, 7, INK, rot=15)


def draw_clock(c):
    """The alarm clock character: panicked, straining, already soaked."""
    cx, cy, r = 262, 238, 104
    # legs braced on the ladder platform, feet in the puddle
    c.line((cx - 44, cy + 88), (cx - 58, 352), 20, INK)
    c.line((cx + 46, cy + 86), (cx + 74, 352), 20, INK)
    c.ellipse(cx - 66, 356, 34, 14, CLOCK_RED)
    c.outline_ellipse(cx - 66, 356, 34, 14, 6)
    c.ellipse(cx + 84, 356, 34, 14, CLOCK_RED)
    c.outline_ellipse(cx + 84, 356, 34, 14, 6)
    # bells on top, hammer between them, both dripping
    for bx, tilt in ((cx - 74, -32), (cx + 76, 32)):
        c.line((cx + (bx - cx) * 0.45, cy - r + 16), (bx, cy - r - 34),
               13, INK)
        c.ellipse(bx, cy - r - 44, 52, 34, BELL, rot=tilt)
        c.outline_ellipse(bx, cy - r - 44, 52, 34, 7, rot=tilt)
        c.ellipse(bx - 14, cy - r - 58, 18, 10, (255, 228, 150),
                  rot=tilt)
    c.line((cx, cy - r - 6), (cx + 6, cy - r - 52), 11, INK)
    c.ellipse(cx + 8, cy - r - 60, 17, 17, CLOCK_RED)
    c.outline_ellipse(cx + 8, cy - r - 60, 17, 17, 6)
    # round red body and cream face
    c.ellipse(cx, cy, r, r, CLOCK_RED)
    c.outline_ellipse(cx, cy, r, r, 9)
    c.ellipse(cx, cy, r - 20, r - 20, CLOCK_FACE)
    c.outline_ellipse(cx, cy, r - 20, r - 20, 6)
    # tick dots instead of numerals: no text of any kind in the picture
    for i in range(12):
        t = math.radians(i * 30)
        x, y = cx + 66 * math.sin(t), cy - 66 * math.cos(t)
        big = 7 if i % 3 == 0 else 4
        c.ellipse(x, y, big, big, INK)
    # arms straining up to the bucket handle
    c.line((cx + 82, cy + 26), (392, 236), 22, INK)
    c.line((cx + 74, cy + 58), (404, 300), 22, INK)
    c.ellipse(396, 234, 17, 17, CLOCK_FACE)
    c.outline_ellipse(396, 234, 17, 17, 6)
    c.ellipse(408, 302, 17, 17, CLOCK_FACE)
    c.outline_ellipse(408, 302, 17, 17, 6)
    # wide panicked eyes, both locked on the cat
    for ex in (cx - 34, cx + 34):
        c.ellipse(ex, cy - 26, 24, 30, (255, 255, 255))
        c.outline_ellipse(ex, cy - 26, 24, 30, 6)
        c.ellipse(ex + 11, cy - 20, 10, 13, INK)
        c.ellipse(ex + 14, cy - 26, 4, 5, (255, 255, 255))
    # raised brows and a small horrified open mouth
    c.arc(cx - 34, cy - 62, 26, 16, 200, 340, 8, INK)
    c.arc(cx + 34, cy - 62, 26, 16, 200, 340, 8, INK)
    c.ellipse(cx + 6, cy + 44, 20, 26, (120, 44, 40))
    c.outline_ellipse(cx + 6, cy + 44, 20, 26, 6)
    c.ellipse(cx + 6, cy + 58, 12, 10, CAT_PINK)
    # clock hands doubling as a worried nose: minute up, hour down-left
    c.line((cx, cy + 2), (cx + 4, cy - 44), 9, INK)
    c.line((cx, cy + 2), (cx - 34, cy + 26), 11, INK)
    c.ellipse(cx, cy + 2, 9, 9, CLOCK_RED)
    # cheeks flushed with effort
    c.ellipse(cx - 58, cy + 30, 17, 11, CAT_PINK, alpha=0.75)
    c.ellipse(cx + 62, cy + 30, 17, 11, CAT_PINK, alpha=0.75)
    # splash-back soaking: drips running down the face and body
    for x, y, s in ((cx - 62, cy - 44, 15), (cx + 70, cy - 30, 17),
                    (cx - 84, cy + 30, 14), (cx + 30, cy + 82, 15),
                    (cx - 30, cy + 88, 13)):
        c.drop(x, y, s, WATER, alpha=0.9)
        c.ellipse(x - 3, y + 2, 4, 6, WATER_LIGHT, alpha=0.9)
    for x in (cx - 70, cx + 84):
        c.line((x, cy - 10), (x - 4, cy + 52), 7, WATER, alpha=0.65)


def draw_water(c):
    """The pour: bucket to dome, splash crown, run-off, splash-back."""
    # main arc of water from the bucket lip to the top of the dome
    p0, p1, p2 = (536, 232), (640, 268), (688, 398)
    pts = []
    for i in range(31):
        t = i / 30
        x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t ** 2 * p2[0]
        y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t ** 2 * p2[1]
        pts.append((x, y))
    for i in range(len(pts) - 1):
        width = 40 - 14 * (i / len(pts))
        c.line(pts[i], pts[i + 1], width, WATER)
    for i in range(len(pts) - 1):
        width = 15 - 6 * (i / len(pts))
        c.line((pts[i][0] - 7, pts[i][1] - 6),
               (pts[i + 1][0] - 7, pts[i + 1][1] - 6), width,
               WATER_LIGHT, alpha=0.9)
    # stray droplets flying off the stream
    for x, y, s, tilt in ((566, 252, 13, 30), (606, 272, 11, 20),
                          (648, 306, 12, 10), (676, 352, 10, 0),
                          (548, 300, 10, 40)):
        c.drop(x, y, s, WATER, alpha=0.9, tilt=tilt)
    # splash crown where the water hits the glass
    for x, y, s, tilt in ((640, 392, 17, -38), (672, 368, 20, -14),
                          (706, 366, 19, 14), (740, 390, 16, 38),
                          (688, 356, 15, 0)):
        c.drop(x, y, s, WATER, tilt=tilt)
        c.ellipse(x - 4, y + 3, 5, 7, WATER_LIGHT)
    c.ellipse(688, 404, 74, 20, WATER, alpha=0.85)
    c.ellipse(688, 398, 46, 13, WATER_LIGHT, alpha=0.9)
    # splash-back arc: droplets rebounding all the way onto the clock
    for x, y, s, tilt in ((612, 322, 15, -50), (566, 300, 13, -62),
                          (600, 366, 12, -40), (540, 348, 11, -55),
                          (632, 286, 12, -35)):
        c.drop(x, y, s, WATER, alpha=0.92, tilt=tilt)
    # run-off puddle spreading from the dome base across the rug
    c.ellipse(688, 918, 330, 52, WATER, alpha=0.55)
    c.ellipse(688, 912, 252, 38, WATER, alpha=0.6)
    c.ellipse(560, 904, 90, 16, WATER_LIGHT, alpha=0.75)
    c.ellipse(806, 926, 110, 15, WATER_LIGHT, alpha=0.7)
    for x, y in ((420, 896), (958, 902), (500, 946), (884, 952)):
        c.ellipse(x, y, 26, 8, WATER, alpha=0.7)
    # drips falling from the ladder platform edge
    for x, y, s in ((196, 420, 12), (338, 446, 13), (262, 486, 11)):
        c.drop(x, y, s, WATER, alpha=0.85)


def draw_scene(c):
    draw_room(c)
    draw_dome(c, front=False)
    draw_cat(c)
    draw_ladder(c)
    draw_bucket(c)
    draw_clock(c)
    draw_dome(c, front=True)
    draw_water(c)


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    canvas = Canvas()
    draw_scene(canvas)
    write_png(os.path.join(out_dir, "entry.png"), canvas.downsample())


if __name__ == "__main__":
    main()
