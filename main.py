#!/usr/bin/env python3
"""A friendly little robot proudly presenting its first loaf of bread.

Pure standard library. Draws the scene with hand-written raster
primitives on a 2x supersampled canvas, downsamples, and encodes a
1024x1024 PNG by hand (zlib + struct). Fully deterministic.
"""

import math
import os
import struct
import zlib

SIZE = 1024          # final image edge
SS = 2               # supersampling factor
W = SIZE * SS        # canvas width
H = SIZE * SS        # canvas height

# ---------------------------------------------------------------- canvas

class Canvas:
    def __init__(self, w, h):
        self.w = w
        self.h = h
        self.px = bytearray(w * h * 3)

    def _blend_row(self, y, x0, x1, color, alpha):
        """Blend color into row y between x0..x1 (canvas pixels)."""
        if y < 0 or y >= self.h:
            return
        x0 = max(0, x0)
        x1 = min(self.w - 1, x1)
        if x1 < x0:
            return
        base = (y * self.w + x0) * 3
        n = x1 - x0 + 1
        if alpha >= 0.999:
            self.px[base:base + n * 3] = bytes(color) * n
            return
        inv = 1.0 - alpha
        r, g, b = color
        px = self.px
        for i in range(base, base + n * 3, 3):
            px[i] = int(px[i] * inv + r * alpha)
            px[i + 1] = int(px[i + 1] * inv + g * alpha)
            px[i + 2] = int(px[i + 2] * inv + b * alpha)

    # -- primitives; coordinates are in final-image (1024) space ---------

    def rect(self, x0, y0, x1, y1, color, alpha=1.0):
        xa, xb = int(x0 * SS), int(x1 * SS)
        for y in range(int(y0 * SS), int(y1 * SS) + 1):
            self._blend_row(y, xa, xb, color, alpha)

    def vgradient(self, x0, y0, x1, y1, top, bottom):
        steps = max(1, int((y1 - y0) * SS))
        for i in range(steps + 1):
            t = i / steps
            c = tuple(int(top[k] + (bottom[k] - top[k]) * t) for k in range(3))
            self._blend_row(int(y0 * SS) + i, int(x0 * SS), int(x1 * SS), c, 1.0)

    def ellipse(self, cx, cy, rx, ry, color, alpha=1.0):
        y_lo, y_hi = int((cy - ry) * SS), int((cy + ry) * SS)
        for y in range(y_lo, y_hi + 1):
            dy = (y / SS - cy) / ry
            if abs(dy) > 1:
                continue
            half = rx * math.sqrt(1 - dy * dy)
            self._blend_row(y, int((cx - half) * SS), int((cx + half) * SS),
                            color, alpha)

    def circle(self, cx, cy, r, color, alpha=1.0):
        self.ellipse(cx, cy, r, r, color, alpha)

    def polygon(self, pts, color, alpha=1.0):
        ys = [p[1] for p in pts]
        y_lo, y_hi = int(min(ys) * SS), int(max(ys) * SS)
        n = len(pts)
        for y in range(y_lo, y_hi + 1):
            fy = y / SS
            nodes = []
            for i in range(n):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % n]
                if (y1 <= fy < y2) or (y2 <= fy < y1):
                    nodes.append(x1 + (fy - y1) * (x2 - x1) / (y2 - y1))
            nodes.sort()
            for i in range(0, len(nodes) - 1, 2):
                self._blend_row(y, int(nodes[i] * SS), int(nodes[i + 1] * SS),
                                color, alpha)

    def rounded_rect(self, x0, y0, x1, y1, r, color, alpha=1.0):
        self.rect(x0 + r, y0, x1 - r, y1, color, alpha)
        self.rect(x0, y0 + r, x1, y1 - r, color, alpha)
        for cx, cy in ((x0 + r, y0 + r), (x1 - r, y0 + r),
                       (x0 + r, y1 - r), (x1 - r, y1 - r)):
            self.circle(cx, cy, r, color, alpha)

    def line(self, x0, y0, x1, y1, width, color, alpha=1.0):
        dist = math.hypot(x1 - x0, y1 - y0)
        steps = max(1, int(dist * SS))
        for i in range(steps + 1):
            t = i / steps
            self.circle(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t,
                        width / 2, color, alpha)

    def polyline(self, pts, width, color, alpha=1.0):
        for i in range(len(pts) - 1):
            self.line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1],
                      width, color, alpha)

    def arc(self, cx, cy, r, a0, a1, width, color, alpha=1.0):
        steps = max(8, int(abs(a1 - a0) * r * SS / 2))
        prev = None
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            p = (cx + r * math.cos(a), cy + r * math.sin(a))
            if prev:
                self.line(prev[0], prev[1], p[0], p[1], width, color, alpha)
            prev = p

    def heart(self, cx, cy, s, color, alpha=1.0):
        """Heart of overall width ~2s centred at (cx, cy)."""
        pts = []
        for i in range(41):
            t = 2 * math.pi * i / 40
            x = 16 * math.sin(t) ** 3
            y = (13 * math.cos(t) - 5 * math.cos(2 * t)
                 - 2 * math.cos(3 * t) - math.cos(4 * t))
            pts.append((cx + x * s / 16, cy - y * s / 16))
        self.polygon(pts, color, alpha)

    def star4(self, cx, cy, r, color, alpha=1.0):
        pts = []
        for i in range(8):
            a = math.pi / 2 + i * math.pi / 4
            rad = r if i % 2 == 0 else r * 0.32
            pts.append((cx + rad * math.cos(a), cy - rad * math.sin(a)))
        self.polygon(pts, color, alpha)

    def downsample(self):
        """Box-average SSxSS blocks -> SIZE x SIZE RGB bytes."""
        out = bytearray(SIZE * SIZE * 3)
        px, w = self.px, self.w
        for y in range(SIZE):
            row0 = (y * SS) * w * 3
            row1 = (y * SS + 1) * w * 3
            obase = y * SIZE * 3
            for x in range(SIZE):
                i0 = row0 + x * SS * 3
                i1 = row1 + x * SS * 3
                o = obase + x * 3
                out[o] = (px[i0] + px[i0 + 3] + px[i1] + px[i1 + 3]) >> 2
                out[o + 1] = (px[i0 + 1] + px[i0 + 4] + px[i1 + 1] + px[i1 + 4]) >> 2
                out[o + 2] = (px[i0 + 2] + px[i0 + 5] + px[i1 + 2] + px[i1 + 5]) >> 2
        return bytes(out)


def write_png(path, rgb, size):
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw = bytearray()
    stride = size * 3
    for y in range(size):
        raw.append(0)  # filter: none
        raw += rgb[y * stride:(y + 1) * stride]
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


# ---------------------------------------------------------------- palette

CREAM = (255, 243, 219)
CREAM_D = (250, 226, 188)
WALL_LINE = (240, 210, 168)
SKY = (183, 226, 245)
SKY_D = (138, 198, 232)
SUN = (255, 214, 92)
WOOD = (176, 116, 66)
WOOD_D = (140, 86, 46)
WOOD_L = (205, 150, 94)
INK = (74, 52, 44)
METAL = (148, 196, 198)
METAL_D = (96, 148, 154)
METAL_L = (205, 235, 233)
FACE = (255, 250, 238)
BLUSH = (255, 158, 158)
PINK = (240, 96, 120)
PINK_D = (214, 66, 96)
WHITE = (255, 255, 255)
APRON = (255, 251, 242)
APRON_SH = (238, 226, 205)
BREAD = (232, 164, 76)
BREAD_L = (248, 196, 110)
BREAD_D = (196, 118, 44)
CRUST = (168, 92, 34)
SESAME = (255, 236, 190)
LEAF = (96, 168, 92)
LEAF_D = (66, 132, 66)
POT = (198, 104, 70)
GOLD = (255, 196, 64)
STEAM = (255, 255, 255)
SHADOW = (120, 78, 48)

# 5x7 pixel font for the speech bubble (only the glyphs we need)
FONT = {
    "T": ["#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."],
    "A": [".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "-": [".....", ".....", ".....", "#####", ".....", ".....", "....."],
    "D": ["####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####."],
    "!": ["..#..", "..#..", "..#..", "..#..", "..#..", ".....", "..#.."],
}


def draw_text(cv, text, cx, cy, scale, color):
    """Centred pixel-font text; scale = pixels per font cell."""
    cw = 6 * scale
    total = cw * len(text) - scale
    x = cx - total / 2
    y = cy - 3.5 * scale
    for ch in text:
        glyph = FONT[ch]
        for row, line in enumerate(glyph):
            for col, bit in enumerate(line):
                if bit == "#":
                    cv.rect(x + col * scale, y + row * scale,
                            x + (col + 1) * scale - 1,
                            y + (row + 1) * scale - 1, color)
        x += cw


# ---------------------------------------------------------------- scene

def background(cv):
    cv.vgradient(0, 0, SIZE, 900, CREAM, CREAM_D)
    # subtle wall tile lines
    for y in range(120, 900, 120):
        cv.line(0, y, SIZE, y, 3, WALL_LINE, 0.55)
    for x in range(128, SIZE, 128):
        cv.line(x, 0, x, 900, 3, WALL_LINE, 0.35)

    # window with morning light (upper left)
    cv.rounded_rect(52, 58, 348, 392, 26, WOOD_D)
    cv.rounded_rect(68, 74, 332, 376, 18, SKY)
    cv.vgradient(68, 74, 332, 376, (214, 240, 250), SKY_D)
    cv.circle(140, 150, 46, SUN)
    cv.circle(140, 150, 62, SUN, 0.25)
    # distant hills + a tiny house silhouette (kept inside the panes)
    cv.polygon([(68, 376), (68, 330), (150, 296), (240, 330), (332, 306),
                (332, 376)], (150, 205, 160))
    cv.polygon([(68, 376), (68, 352), (180, 322), (332, 348), (332, 376)],
               (120, 188, 138))
    cv.rect(238, 300, 292, 344, (255, 240, 214))
    cv.polygon([(230, 302), (265, 272), (300, 302)], PINK_D)
    cv.rect(256, 316, 274, 344, WOOD_D)
    # redraw frame edges so nothing spills outside the window
    cv.rect(52, 58, 68, 392, WOOD_D)
    cv.rect(332, 58, 348, 392, WOOD_D)
    cv.rect(52, 58, 348, 74, WOOD_D)
    cv.rect(52, 376, 348, 392, WOOD_D)
    # window cross bars + sill
    cv.rect(192, 74, 208, 376, WOOD_D)
    cv.rect(68, 216, 332, 232, WOOD_D)
    cv.rounded_rect(40, 386, 360, 412, 10, WOOD)
    # light rays spilling in
    cv.polygon([(90, 120), (330, 90), (640, 560), (330, 640)],
               (255, 232, 160), 0.16)
    cv.polygon([(90, 300), (330, 260), (560, 700), (300, 720)],
               (255, 232, 160), 0.12)

    # shelf with jars (right wall)
    cv.rounded_rect(700, 392, 978, 414, 8, WOOD)
    cv.rect(724, 414, 740, 448, WOOD_D)
    cv.rect(930, 414, 946, 448, WOOD_D)
    for jx, jc, jh in ((728, (244, 178, 92), 92), (806, (170, 214, 180), 72),
                       (876, (246, 164, 164), 84)):
        cv.rounded_rect(jx, 392 - jh, jx + 58, 392, 12, jc)
        cv.rounded_rect(jx + 6, 392 - jh - 16, jx + 52, 392 - jh + 4, 6, WOOD_D)
        cv.ellipse(jx + 20, 392 - jh + 26, 9, 20, WHITE, 0.45)

    # hanging utensils (far right, clear of the robot)
    cv.line(948, 470, 948, 540, 7, METAL_D)
    cv.ellipse(948, 562, 20, 28, METAL)
    cv.line(892, 470, 892, 528, 7, WOOD_D)
    cv.rounded_rect(876, 528, 908, 584, 14, WOOD_L)

    # wooden table
    cv.vgradient(0, 884, SIZE, SIZE, WOOD_L, WOOD)
    cv.rect(0, 884, SIZE, 902, WOOD_D)
    for x in range(90, SIZE, 170):
        cv.line(x, 906, x - 26, SIZE, 4, WOOD_D, 0.5)
    cv.line(0, 958, SIZE, 958, 4, WOOD_D, 0.35)


def book(cv, x0, y0, x1, y1, cover, tilt=0):
    """A cookbook lying flat; tilt shifts the top edge sideways."""
    cv.polygon([(x0 + tilt, y0), (x1 + tilt, y0), (x1, y1), (x0, y1)], cover)
    cv.polygon([(x0 + tilt + 14, y0 + 10), (x1 + tilt - 8, y0 + 10),
                (x1 - 8, y1 - 8), (x0 + 14, y1 - 8)], (255, 248, 228))
    for i in range(3):
        yy = y0 + 20 + i * 13
        cv.line(x0 + tilt + 34, yy, x1 + tilt - 40, yy, 5,
                (206, 188, 158), 0.9)
    cv.polygon([(x0 + tilt, y0), (x0 + tilt + 22, y0),
                (x0 + 22, y1), (x0, y1)], cover)
    cv.heart((x0 + x1) / 2 + tilt / 2, (y0 + y1) / 2 + 2, 13, WHITE, 0.85)


def props(cv):
    # soft shadow under everything on the table
    cv.ellipse(512, 902, 330, 34, SHADOW, 0.28)

    # stack of cookbooks the robot stands on
    book(cv, 318, 824, 712, 892, (196, 84, 84), tilt=-14)
    book(cv, 348, 766, 688, 828, (84, 140, 168), tilt=16)
    book(cv, 378, 712, 664, 770, (110, 172, 104), tilt=-10)
    # bookmark ribbon spilling out
    cv.polygon([(640, 770), (664, 770), (656, 852), (644, 834), (632, 852)],
               PINK)

    # flour sack (left)
    cv.ellipse(168, 896, 104, 20, SHADOW, 0.25)
    cv.rounded_rect(96, 764, 244, 896, 26, (244, 228, 196))
    cv.rounded_rect(104, 738, 236, 786, 18, (232, 208, 168))
    cv.line(104, 786, 236, 786, 6, (214, 190, 148))
    cv.rounded_rect(118, 812, 224, 878, 10, WHITE)
    cv.heart(171, 838, 17, BREAD_D)
    cv.line(138, 862, 204, 862, 6, (206, 188, 158))
    # spilled flour + scoop
    cv.ellipse(282, 904, 56, 13, WHITE, 0.9)
    cv.ellipse(258, 896, 26, 9, WHITE)
    cv.line(268, 884, 306, 856, 9, WOOD_D)
    cv.ellipse(312, 852, 20, 13, METAL)

    # rolling pin (right of books)
    cv.line(742, 884, 928, 884, 34, WOOD_L)
    cv.line(706, 884, 742, 884, 16, WOOD_D)
    cv.line(928, 884, 964, 884, 16, WOOD_D)

    # herb pot (right)
    cv.ellipse(866, 902, 78, 16, SHADOW, 0.25)
    for ang, ln in ((-0.9, 74), (-0.45, 96), (0.0, 108), (0.45, 96), (0.9, 74)):
        tipx = 866 + ln * math.sin(ang)
        tipy = 812 - ln * math.cos(ang)
        cv.line(866, 816, tipx, tipy, 7, LEAF_D)
        cv.ellipse(tipx, tipy, 17, 26, LEAF)
        cv.ellipse(tipx - 5, tipy - 8, 7, 12, (150, 214, 140))
    cv.polygon([(806, 812), (926, 812), (908, 900), (824, 900)], POT)
    cv.rounded_rect(798, 796, 934, 824, 9, (214, 124, 88))
    cv.heart(866, 858, 15, (255, 226, 200))


def robot(cv):
    cx = 512
    # legs + feet planted on the top cookbook (surface y=712)
    for lx in (462, 562):
        cv.rounded_rect(lx - 20, 648, lx + 20, 700, 16, METAL_D)
        cv.ellipse(lx, 706, 42, 17, INK)
        cv.ellipse(lx - 12, 700, 16, 7, (120, 96, 88))
    # raised left arm (behind tray): shoulder -> elbow -> hand up high
    cv.polyline([(428, 548), (336, 452), (352, 318)], 40, METAL)
    cv.circle(336, 452, 27, METAL_D)
    cv.circle(352, 312, 26, METAL_L)
    # waving right arm
    cv.polyline([(596, 548), (676, 600), (712, 512)], 40, METAL)
    cv.circle(676, 600, 27, METAL_D)
    cv.circle(716, 500, 28, METAL_L)
    for fx, fy in ((700, 466), (728, 458), (752, 472)):
        cv.line(716, 492, fx, fy, 13, METAL_L)

    # body
    cv.rounded_rect(408, 508, 616, 668, 56, METAL)
    cv.rounded_rect(408, 508, 616, 668, 56, METAL_L, 0.0)
    cv.ellipse(462, 560, 30, 62, WHITE, 0.28)
    # apron with pocket + heart
    cv.polygon([(452, 528), (572, 528), (596, 664), (428, 664)], APRON)
    cv.polygon([(452, 528), (572, 528), (578, 576), (446, 576)], APRON_SH)
    cv.line(452, 528, 428, 664, 6, APRON_SH)
    cv.line(572, 528, 596, 664, 6, APRON_SH)
    cv.rounded_rect(472, 606, 552, 652, 12, APRON_SH)
    cv.heart(512, 626, 19, PINK)
    # neckerchief
    cv.polygon([(462, 508), (562, 508), (512, 566)], PINK)
    cv.circle(512, 516, 15, PINK_D)

    # ears / side dials
    cv.circle(392, 438, 30, METAL_D)
    cv.circle(392, 438, 16, GOLD)
    cv.circle(632, 438, 30, METAL_D)
    cv.circle(632, 438, 16, GOLD)

    # head
    cv.rounded_rect(394, 330, 630, 528, 84, METAL)
    cv.ellipse(448, 392, 34, 56, WHITE, 0.30)
    cv.rounded_rect(420, 356, 604, 504, 66, FACE)
    # happy closed-arc eyes + sparkle dots
    cv.arc(472, 428, 21, math.pi * 1.08, math.pi * 1.92, 11, INK)
    cv.arc(552, 428, 21, math.pi * 1.08, math.pi * 1.92, 11, INK)
    # open smile with tongue
    cv.polygon([(482, 452), (542, 452), (536, 484), (512, 494), (488, 484)],
               (146, 74, 66))
    cv.ellipse(512, 484, 17, 9, (255, 150, 150))
    cv.arc(512, 446, 32, math.pi * 0.12, math.pi * 0.88, 9, INK)
    # blush
    cv.ellipse(448, 466, 24, 14, BLUSH, 0.85)
    cv.ellipse(576, 466, 24, 14, BLUSH, 0.85)
    cv.line(438, 460, 452, 472, 5, PINK, 0.7)
    cv.line(566, 460, 580, 472, 5, PINK, 0.7)

    # antenna with heart tip (pokes beside the chef hat)
    cv.line(606, 352, 648, 286, 9, METAL_D)
    cv.heart(656, 268, 21, PINK)
    cv.heart(650, 262, 8, (255, 190, 200))

    # chef hat: band + puffy top, slightly tilted
    cv.rounded_rect(428, 300, 596, 356, 20, WHITE)
    cv.rect(428, 336, 596, 356, APRON_SH)
    for hx, hy, hr in ((452, 292, 46), (512, 262, 58), (572, 292, 46),
                       (482, 276, 48), (544, 276, 48)):
        cv.circle(hx, hy, hr, WHITE)
    cv.ellipse(486, 252, 26, 16, (255, 255, 255), 0.9)
    cv.arc(512, 306, 66, math.pi * 1.15, math.pi * 1.85, 7, APRON_SH)


def bread_and_tray(cv):
    # tray held high in the left hand
    cv.ellipse(352, 300, 158, 27, METAL_D)
    cv.ellipse(352, 292, 158, 27, METAL_L)
    cv.ellipse(352, 290, 128, 19, METAL)

    # lopsided loaf: tall domed body + higher right peak, flat-ish base
    cv.ellipse(338, 222, 124, 76, BREAD)
    cv.ellipse(404, 196, 74, 62, BREAD)
    cv.ellipse(272, 216, 60, 52, BREAD)
    cv.ellipse(352, 284, 108, 13, BREAD_D, 0.65)
    cv.ellipse(356, 204, 110, 58, BREAD_L)
    cv.ellipse(404, 182, 56, 42, BREAD_L)
    cv.ellipse(272, 208, 44, 36, BREAD_L)
    # cracks
    for pts in ([(268, 208), (300, 222), (330, 214)],
                [(356, 188), (384, 204), (414, 196)],
                [(300, 244), (336, 254), (368, 246)]):
        cv.polyline(pts, 7, CRUST, 0.85)
    # sesame seeds
    for sx, sy in ((258, 226), (306, 200), (348, 228), (392, 176),
                   (436, 206), (322, 252), (414, 238), (282, 250)):
        cv.ellipse(sx, sy, 10, 6, SESAME)
    # glossy highlight
    cv.ellipse(318, 196, 52, 18, WHITE, 0.35)

    # victory flag planted in the peak
    cv.line(424, 180, 452, 82, 7, WOOD_D)
    cv.heart(492, 102, 34, PINK)
    cv.heart(480, 93, 12, (255, 190, 200))

    # three steam curls (kept clear of the flag)
    for sx, phase in ((238, 0.0), (316, 1.4), (556, 2.6)):
        pts = []
        for i in range(25):
            t = i / 24
            pts.append((sx + 22 * math.sin(phase + t * 4.2), 168 - t * 96))
        cv.polyline(pts, 13, STEAM, 0.55)
        cv.polyline(pts, 6, STEAM, 0.8)

    # sparkles around the loaf
    for sx, sy, sr in ((176, 196, 26), (548, 176, 22), (516, 268, 17),
                       (196, 300, 16), (596, 120, 18)):
        cv.star4(sx, sy, sr, GOLD)
        cv.circle(sx, sy, 5, (255, 240, 190))


def speech_bubble(cv):
    cv.polygon([(742, 196), (700, 262), (800, 204)], WHITE)
    cv.rounded_rect(664, 78, 988, 210, 42, WHITE)
    draw_text(cv, "TA-DA!", 826, 146, 9, INK)
    cv.heart(700, 112, 13, PINK)
    cv.star4(956, 182, 14, GOLD)


def main():
    cv = Canvas(W, H)
    background(cv)
    props(cv)
    robot(cv)
    bread_and_tray(cv)
    speech_bubble(cv)
    # a few confetti dots in the air
    for x, y, c in ((120, 520, PINK), (180, 620, GOLD), (880, 560, LEAF),
                    (930, 660, PINK), (640, 180, GOLD), (90, 700, METAL_D)):
        cv.circle(x, y, 9, c, 0.8)

    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR")
    if not out_dir:
        out_dir = "/output" if os.path.isdir("/output") else "output"
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "entry.png")
    n = write_png(path, cv.downsample(), SIZE)
    print(f"wrote {path}: {SIZE}x{SIZE}, {n} bytes")


if __name__ == "__main__":
    main()
