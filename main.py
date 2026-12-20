#!/usr/bin/env python3
"""Caught Red-Handed: The Guilty Cat.

Draws one wordless, funny scene from scratch -- a dramatically guilty
orange cat sitting beside a freshly knocked-over coffee mug, pretending
it had nothing to do with it -- and writes it as a 1024x1024 PNG.

Everything is hand-rolled with the Python standard library only:
a tiny supersampling rasterizer (ellipses, polygons, capsules, rings)
plus a minimal PNG encoder built on zlib/struct. No image libraries,
no network, no fonts (the picture is deliberately wordless).
"""

import math
import os
import struct
import zlib

# ---------------------------------------------------------------- canvas

SIZE = 1024          # final image is SIZE x SIZE
SS = 2               # supersampling factor for anti-aliasing
W = SIZE * SS        # working canvas edge


class Canvas:
    """An RGB pixel buffer with a handful of filled-shape primitives.

    All coordinates are given in final-image (1024) space and scaled
    internally, so the scene code below reads like the picture.
    """

    def __init__(self):
        self.px = bytearray(W * W * 3)

    # -- low level -----------------------------------------------------
    def _blend(self, x, y, color, alpha):
        i = (y * W + x) * 3
        if alpha >= 255:
            self.px[i] = color[0]
            self.px[i + 1] = color[1]
            self.px[i + 2] = color[2]
        else:
            inv = 255 - alpha
            self.px[i] = (color[0] * alpha + self.px[i] * inv) // 255
            self.px[i + 1] = (color[1] * alpha + self.px[i + 1] * inv) // 255
            self.px[i + 2] = (color[2] * alpha + self.px[i + 2] * inv) // 255

    def _bbox(self, x0, y0, x1, y1):
        return (max(0, int(x0 * SS)), max(0, int(y0 * SS)),
                min(W - 1, int(x1 * SS) + 1), min(W - 1, int(y1 * SS) + 1))

    # -- primitives ----------------------------------------------------
    def vertical_gradient(self, y_top, y_bottom, top, bottom):
        """Fill full-width rows between two y values with a gradient."""
        ya, yb = int(y_top * SS), int(y_bottom * SS)
        span = max(1, yb - ya)
        for y in range(max(0, ya), min(W, yb)):
            t = (y - ya) / span
            row = bytes((
                int(top[0] + (bottom[0] - top[0]) * t),
                int(top[1] + (bottom[1] - top[1]) * t),
                int(top[2] + (bottom[2] - top[2]) * t),
            )) * W
            start = y * W * 3
            self.px[start:start + W * 3] = row

    def ellipse(self, cx, cy, rx, ry, color, alpha=255, rot=0.0):
        """Filled ellipse, optionally rotated (rot in radians)."""
        reach = max(rx, ry)
        x0, y0, x1, y1 = self._bbox(cx - reach, cy - reach,
                                    cx + reach, cy + reach)
        cos_r, sin_r = math.cos(rot), math.sin(rot)
        for y in range(y0, y1 + 1):
            dy = (y / SS) - cy
            for x in range(x0, x1 + 1):
                dx = (x / SS) - cx
                u = dx * cos_r + dy * sin_r
                v = -dx * sin_r + dy * cos_r
                if (u / rx) ** 2 + (v / ry) ** 2 <= 1.0:
                    self._blend(x, y, color, alpha)

    def ring(self, cx, cy, rx, ry, thickness, color, alpha=255,
              rot=0.0, a0=0.0, a1=math.tau):
        """Elliptical ring segment (for the mug handle, tail curl...)."""
        reach = max(rx, ry) + thickness
        x0, y0, x1, y1 = self._bbox(cx - reach, cy - reach,
                                    cx + reach, cy + reach)
        cos_r, sin_r = math.cos(rot), math.sin(rot)
        inner = 1.0 - thickness / max(rx, ry)
        for y in range(y0, y1 + 1):
            dy = (y / SS) - cy
            for x in range(x0, x1 + 1):
                dx = (x / SS) - cx
                u = dx * cos_r + dy * sin_r
                v = -dx * sin_r + dy * cos_r
                r2 = (u / rx) ** 2 + (v / ry) ** 2
                if inner * inner <= r2 <= 1.0:
                    ang = math.atan2(v / ry, u / rx) % math.tau
                    lo, hi = a0 % math.tau, a1 % math.tau
                    inside = lo <= ang <= hi if lo <= hi else (ang >= lo or ang <= hi)
                    if inside:
                        self._blend(x, y, color, alpha)

    def polygon(self, points, color, alpha=255):
        """Filled polygon via even-odd scanline tests in its bbox."""
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        x0, y0, x1, y1 = self._bbox(min(xs), min(ys), max(xs), max(ys))
        n = len(points)
        for y in range(y0, y1 + 1):
            py = y / SS
            for x in range(x0, x1 + 1):
                px_ = x / SS
                inside = False
                j = n - 1
                for i in range(n):
                    xi, yi = points[i]
                    xj, yj = points[j]
                    if (yi > py) != (yj > py):
                        if px_ < (xj - xi) * (py - yi) / (yj - yi) + xi:
                            inside = not inside
                    j = i
                if inside:
                    self._blend(x, y, color, alpha)

    def capsule(self, x1, y1, x2, y2, width, color, alpha=255):
        """Thick round-capped line segment (arms, whiskers, stripes)."""
        r = width / 2.0
        x0, y0, x1b, y1b = self._bbox(min(x1, x2) - r, min(y1, y2) - r,
                                      max(x1, x2) + r, max(y1, y2) + r)
        dx, dy = x2 - x1, y2 - y1
        length2 = dx * dx + dy * dy or 1.0
        for y in range(y0, y1b + 1):
            py = y / SS
            for x in range(x0, x1b + 1):
                px_ = x / SS
                t = max(0.0, min(1.0, ((px_ - x1) * dx + (py - y1) * dy) / length2))
                qx, qy = x1 + t * dx, y1 + t * dy
                if (px_ - qx) ** 2 + (py - qy) ** 2 <= r * r:
                    self._blend(x, y, color, alpha)

    def blob(self, cx, cy, rx, ry, wobble, seed, color, alpha=255):
        """An organic puddle shape: radius modulated by a few sines."""
        reach = max(rx, ry) * (1.0 + wobble)
        x0, y0, x1, y1 = self._bbox(cx - reach, cy - reach,
                                    cx + reach, cy + reach)
        for y in range(y0, y1 + 1):
            dy = (y / SS) - cy
            for x in range(x0, x1 + 1):
                dx = (x / SS) - cx
                ang = math.atan2(dy, dx)
                w = 1.0 + wobble * (0.55 * math.sin(3 * ang + seed)
                                    + 0.30 * math.sin(5 * ang + seed * 2.7)
                                    + 0.15 * math.sin(8 * ang + seed * 5.1))
                if (dx / (rx * w)) ** 2 + (dy / (ry * w)) ** 2 <= 1.0:
                    self._blend(x, y, color, alpha)

    # -- output --------------------------------------------------------
    def downsample(self):
        """Box-average SSxSS blocks down to the final SIZE x SIZE RGB."""
        out = bytearray(SIZE * SIZE * 3)
        src = self.px
        for y in range(SIZE):
            for x in range(SIZE):
                r = g = b = 0
                for sy in range(SS):
                    base = ((y * SS + sy) * W + x * SS) * 3
                    for sx in range(SS):
                        i = base + sx * 3
                        r += src[i]
                        g += src[i + 1]
                        b += src[i + 2]
                o = (y * SIZE + x) * 3
                n = SS * SS
                out[o] = r // n
                out[o + 1] = g // n
                out[o + 2] = b // n
        return bytes(out)


def write_png(path, rgb):
    """Minimal truecolor PNG encoder (filter 0 rows, zlib IDAT)."""
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    raw = bytearray()
    stride = SIZE * 3
    for y in range(SIZE):
        raw.append(0)
        raw.extend(rgb[y * stride:(y + 1) * stride])
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)


# ---------------------------------------------------------------- palette

WALL_TOP = (250, 222, 168)
WALL_BOT = (238, 183, 116)
FLOOR_TOP = (196, 116, 72)
FLOOR_BOT = (150, 78, 48)
FLOOR_LINE = (128, 64, 40)
RUG = (172, 62, 58)
RUG_RIM = (222, 170, 96)
SHADOW = (90, 45, 30)

FUR = (240, 148, 56)
FUR_DARK = (205, 106, 32)
FUR_LIGHT = (252, 183, 102)
CREAM = (255, 240, 214)
PINK = (244, 130, 140)
PINK_DARK = (214, 92, 108)
EYE_WHITE = (255, 252, 244)
PUPIL = (38, 28, 30)
NOSE = (226, 96, 110)
MOUTH = (120, 58, 44)
WHISKER = (255, 246, 226)

MUG = (38, 150, 158)
MUG_DARK = (24, 108, 118)
MUG_LIGHT = (96, 196, 200)
COFFEE = (74, 42, 26)
COFFEE_LIGHT = (116, 72, 40)
COFFEE_DARK = (52, 30, 18)


# ---------------------------------------------------------------- scene

def draw_background(c):
    c.vertical_gradient(0, 716, WALL_TOP, WALL_BOT)
    c.vertical_gradient(716, SIZE, FLOOR_TOP, FLOOR_BOT)
    # skirting board where wall meets floor
    c.polygon([(0, 700), (SIZE, 700), (SIZE, 724), (0, 724)], (226, 160, 104))
    # floor planks receding to the skirting board
    for i, x in enumerate(range(-160, SIZE + 200, 170)):
        c.capsule(x, SIZE, x + 90, 724, 5, FLOOR_LINE, alpha=110)
    for y in (792, 878, 962):
        c.capsule(0, y, SIZE, y, 4, FLOOR_LINE, alpha=80)
    # a soft window-light patch on the wall, upper left
    c.ellipse(180, 190, 300, 210, (255, 240, 196), alpha=70)
    c.ellipse(180, 190, 200, 140, (255, 246, 214), alpha=60)
    # hanging pan silhouettes, kept quiet in the background
    for cx, cy, r in ((858, 150, 62), (956, 268, 44)):
        c.capsule(cx, cy - r - 66, cx, cy - r + 6, 12, (168, 104, 66), alpha=150)
        c.ellipse(cx, cy, r, r, (186, 118, 74), alpha=150)
        c.ellipse(cx, cy, r - 14, r - 14, (204, 140, 92), alpha=150)
    # rug under the scene of the crime
    c.ellipse(512, 872, 470, 128, RUG_RIM)
    c.ellipse(512, 872, 438, 112, RUG)
    c.ellipse(512, 872, 360, 84, (188, 76, 68))


def draw_puddle(c):
    # the spreading coffee puddle, reaching from the mug toward the cat
    c.blob(700, 862, 252, 62, 0.16, 1.3, COFFEE)
    c.blob(640, 848, 170, 42, 0.20, 4.1, COFFEE_LIGHT, alpha=150)
    c.blob(742, 874, 120, 30, 0.22, 2.2, COFFEE_DARK, alpha=160)
    # stray splashes
    for cx, cy, rx, ry in ((486, 828, 26, 9), (520, 896, 34, 11),
                           (930, 812, 22, 8), (888, 918, 40, 12),
                           (604, 922, 26, 9), (968, 872, 16, 6)):
        c.blob(cx, cy, rx, ry, 0.3, cx * 0.01, COFFEE)
    # a guilty trail of paw prints in the coffee, leading to the cat
    for cx, cy, s, rot in ((806, 846, 1.0, -0.4), (726, 872, 1.05, 0.3),
                           (648, 842, 1.0, -0.3), (572, 868, 1.05, 0.35)):
        c.ellipse(cx, cy, 17 * s, 13 * s, (205, 140, 88), alpha=215, rot=rot)
        for ox, oy in ((-20, -13), (-7, -19), (7, -19), (20, -13)):
            c.ellipse(cx + ox * s, cy + oy * s, 6.5 * s, 8.5 * s,
                      (205, 140, 88), alpha=215, rot=rot)
    # gentle steam curls rising off the spill
    for base_x, phase in ((660, 0.0), (756, 2.1), (848, 4.0)):
        pts = [(base_x + 16 * math.sin(phase + t * 2.4), 806 - t * 96)
               for t in (i / 14 for i in range(15))]
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            c.capsule(x1, y1, x2, y2, 12, (255, 248, 232), alpha=135)


def draw_mug(c):
    """The victim: a teal mug on its side, mouth toward the cat."""
    # soft shadow
    c.ellipse(846, 848, 150, 34, SHADOW, alpha=110)
    # body: a tapered cylinder lying on its side
    c.polygon([(742, 682), (952, 706), (946, 828), (748, 812)], MUG)
    c.polygon([(742, 682), (952, 706), (950, 748), (744, 724)], MUG_LIGHT)
    c.polygon([(746, 776), (948, 792), (946, 828), (748, 812)], MUG_DARK)
    # a cheerful stripe, now sideways like everything else
    c.polygon([(826, 692), (862, 696), (860, 820), (824, 816)], (250, 214, 120))
    # base rim on the right
    c.ellipse(950, 767, 26, 62, MUG_DARK)
    c.ellipse(946, 767, 20, 54, MUG)
    # open mouth on the left, dark with the last of the coffee
    c.ellipse(744, 747, 34, 66, MUG_LIGHT)
    c.ellipse(742, 747, 27, 58, COFFEE_DARK)
    c.ellipse(738, 730, 16, 34, COFFEE, alpha=200)
    # handle loop arching up from the top side, unmistakably a mug
    c.ring(884, 690, 56, 62, 30, MUG_DARK,
           a0=math.radians(168), a1=math.radians(372))
    c.ring(884, 690, 56, 62, 18, MUG,
           a0=math.radians(168), a1=math.radians(372))
    c.ring(884, 690, 56, 62, 7, MUG_LIGHT,
           a0=math.radians(195), a1=math.radians(330))
    # coffee still dribbling from the lip into the puddle
    c.polygon([(726, 786), (752, 792), (742, 856), (716, 852)], COFFEE)
    c.ellipse(730, 856, 22, 10, COFFEE)


def draw_cat(c):
    """The suspect. Wide eyes looking anywhere but at the mug."""
    # ground shadow
    c.ellipse(392, 902, 268, 46, SHADOW, alpha=120)

    # tail curling around the front, tip dipped in the evidence
    c.ring(402, 818, 268, 92, 66, FUR, a0=math.radians(8),
           a1=math.radians(196))
    for ang_deg in (28, 58, 88, 118, 150):
        a = math.radians(ang_deg)
        x, y = 402 + 268 * math.cos(a), 818 + 92 * math.sin(a)
        c.capsule(x - 3, y - 13, x + 3, y + 13, 15, FUR_DARK, alpha=200)
    # tail tip, stained brown from the puddle
    c.ellipse(662, 852, 40, 26, FUR, rot=-0.25)
    c.ellipse(680, 858, 26, 17, COFFEE, alpha=190, rot=-0.25)

    # body: a big round loaf, sitting up very innocently
    c.ellipse(392, 668, 232, 222, FUR)
    c.ellipse(392, 700, 150, 168, CREAM)
    # tabby stripes down the sides
    for sx, sy, ex, ey in ((196, 600, 252, 624), (188, 672, 248, 688),
                           (204, 744, 258, 750), (588, 600, 532, 624),
                           (596, 672, 536, 688)):
        c.capsule(sx, sy, ex, ey, 20, FUR_DARK, alpha=190)
    # the second gag: a coffee paw-print stamped right on the belly
    c.ellipse(420, 742, 30, 24, COFFEE, alpha=205, rot=0.35)
    for ox, oy in ((-36, -24), (-13, -34), (12, -34), (35, -23)):
        c.ellipse(420 + ox, 742 + oy, 11, 15, COFFEE, alpha=205, rot=0.35)

    # hind feet splayed at the base, toe beans up
    for cx, rot in ((216, 0.5), (568, -0.5)):
        c.ellipse(cx, 872, 84, 44, FUR, rot=rot)
        c.ellipse(cx, 866, 52, 27, CREAM, rot=rot)
        for ox in (-30, 0, 30):
            c.ellipse(cx + ox, 852, 11, 14, PINK, alpha=230)

    # left foreleg planted primly on the floor
    c.capsule(300, 700, 282, 852, 74, FUR)
    c.ellipse(282, 862, 52, 30, FUR)
    for ox in (-26, 0, 26):
        c.capsule(282 + ox, 846, 282 + ox, 876, 6, FUR_DARK, alpha=170)

    # right foreleg raised mid-pretence: "who, me?" -- paw still wet
    c.capsule(520, 664, 636, 548, 72, FUR)
    c.capsule(556, 626, 600, 580, 20, FUR_DARK, alpha=180)
    c.ellipse(656, 522, 58, 66, FUR, rot=0.5)
    c.ellipse(656, 530, 34, 40, CREAM, rot=0.5)
    c.ellipse(656, 544, 19, 15, PINK)
    for ox, oy in ((-34, -26), (-12, -38), (13, -38), (34, -24)):
        c.ellipse(656 + ox, 522 + oy, 10, 13, PINK)
    # coffee dripping off the raised paw -- caught red-handed indeed
    c.ellipse(640, 606, 9, 15, COFFEE)
    c.ellipse(668, 648, 7, 12, COFFEE)
    c.ellipse(652, 692, 6, 10, COFFEE)

    # flattened ears, pressed sideways in pure guilt
    c.polygon([(258, 300), (118, 356), (150, 452), (272, 420)], FUR)
    c.polygon([(526, 300), (666, 356), (634, 452), (512, 420)], FUR)
    c.polygon([(246, 330), (162, 372), (182, 428), (262, 402)], PINK)
    c.polygon([(538, 330), (622, 372), (602, 428), (522, 402)], PINK)

    # head
    c.ellipse(392, 402, 198, 178, FUR)
    c.ellipse(392, 470, 128, 96, CREAM)          # muzzle / cheeks
    c.ellipse(392, 330, 150, 96, FUR_LIGHT, alpha=120)
    # forehead stripes
    for ox, tilt in ((-58, -14), (0, 0), (58, 14)):
        c.capsule(392 + ox, 244, 392 + ox + tilt, 306, 17, FUR_DARK, alpha=200)
    # cheek stripes
    for sx, sy, ex, ey in ((214, 430, 272, 444), (222, 478, 276, 482),
                           (570, 430, 512, 444), (562, 478, 508, 482)):
        c.capsule(sx, sy, ex, ey, 15, FUR_DARK, alpha=180)
    # blush of shame
    c.ellipse(258, 492, 42, 24, PINK, alpha=110)
    c.ellipse(526, 492, 42, 24, PINK, alpha=110)

    # huge guilty eyes, pupils slid hard away from the mug (to the left)
    for cx in (312, 472):
        c.ellipse(cx, 402, 56, 66, EYE_WHITE)
        c.ring(cx, 402, 56, 66, 7, FUR_DARK, alpha=160)
        c.ellipse(cx - 26, 384, 25, 34, PUPIL)
        c.ellipse(cx - 34, 368, 9, 12, (255, 255, 255))
        c.ellipse(cx - 16, 400, 5, 7, (255, 255, 255), alpha=200)
    # raised, slanted worry-brows
    c.capsule(258, 322, 352, 300, 15, FUR_DARK)
    c.capsule(526, 322, 432, 300, 15, FUR_DARK)

    # nose and a tiny, tight, "I know nothing" mouth
    c.polygon([(368, 478), (416, 478), (392, 502)], NOSE)
    c.capsule(392, 502, 392, 516, 7, MOUTH)
    c.ring(372, 516, 22, 16, 7, MOUTH, a0=math.radians(10),
           a1=math.radians(170))
    c.ring(412, 516, 22, 16, 7, MOUTH, a0=math.radians(10),
           a1=math.radians(170))
    # one bead of nervous sweat
    c.ellipse(574, 330, 13, 20, (140, 205, 235), alpha=220)
    c.polygon([(562, 322), (586, 322), (574, 292)], (140, 205, 235))

    # whiskers, stiff with innocence
    for sx, sy, ex, ey in ((300, 478, 168, 452), (298, 502, 172, 508),
                           (304, 524, 196, 556), (484, 478, 616, 452),
                           (486, 502, 612, 508), (480, 524, 588, 556)):
        c.capsule(sx, sy, ex, ey, 6, WHISKER, alpha=230)


def main():
    canvas = Canvas()
    draw_background(canvas)
    draw_puddle(canvas)
    draw_mug(canvas)
    draw_cat(canvas)

    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "entry.png")
    write_png(out_path, canvas.downsample())
    print(f"wrote {out_path} ({SIZE}x{SIZE})")


if __name__ == "__main__":
    main()
