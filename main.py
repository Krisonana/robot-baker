#!/usr/bin/env python3
"""One Image: a tiny, earnest kitchen robot proudly holding a hilariously
lopsided sourdough loaf.

Pure-stdlib procedural illustration (no PIL / fonts / assets), so it runs in
any Python 3.13 sandbox. Draws at 2x supersampling, box-downsamples to
1024x1024 and writes a PNG to $MAKEFUN_OUTPUT_DIR/entry.png, else
/output/entry.png when that directory exists, else ./output/entry.png.

Scene, back to front:
  tiled kitchen wall + arched alcove with a sun halo, bunting, a hanging
  ladle; a wooden counter with a flour sack and an herb pot; three cookbooks
  the tiny robot stands on; the robot itself (oversized floppy chef hat,
  apron with a rolling pin and a flour handprint, one fist on its hip, the
  other arm raised like a waiter); and the payoff -- a tray held high with a
  mountainous lopsided loaf: crackled crust fissures, sesame seeds, a glossy
  butter sheen, scoring slashes, flour dusting, a victory flag planted in
  the peak, layered translucent steam wisps with aroma sparkles, and a
  hand-lettered "TA-DA!" speech bubble.
"""
import math
import os
import random
import struct
import zlib

SS = 2                 # supersampling factor
W = H = 1024
CW, CH = W * SS, H * SS
rng = random.Random(20261218)   # fixed seed: byte-identical output every run


def C(hexs):
    """'#rrggbb' -> (r, g, b) tuple."""
    return (int(hexs[1:3], 16), int(hexs[3:5], 16), int(hexs[5:7], 16))


# ---- palette -------------------------------------------------------------
INK      = C("#4a2b1e")   # warm storybook outline
CREAM    = C("#fff4de")
WALL_TOP = C("#f8e7c8")
WALL_BOT = C("#efc493")
ARCH     = C("#fdf3dc")
SUN      = C("#f7b955")
TILE     = C("#e8c491")
WOOD_TOP = C("#cf8a4e")
WOOD     = C("#a86434")
WOOD_D   = C("#8a4f27")
TEAL     = C("#2fa8a0")
TEAL_D   = C("#1f7a74")
TEAL_L   = C("#63c6bc")
FACE     = C("#fff6e3")
CHEEK    = C("#f6a08c")
RED      = C("#d94f3d")
RED_D    = C("#b23a2b")
APRON    = C("#fffaf0")
APRON_SH = C("#ead9bd")
HAT      = C("#fffdf6")
HAT_SH   = C("#e6d7ba")
CRUST    = C("#c97a2e")
CRUST_D  = C("#9c5518")
CRUMB    = C("#f3d9a4")
BREAD_L  = C("#e8a94e")
TRAY     = C("#8fa6b3")
TRAY_D   = C("#5f7684")
FLOUR    = C("#ffffff")
BOOT     = C("#c85a35")
BOOK1    = C("#b23a2b")
BOOK2    = C("#2e6f8e")
BOOK3    = C("#e0a83c")
GREEN    = C("#5d9c59")
GREEN_D  = C("#3f7a3c")
GLOW     = C("#ffc94d")


# ---- tiny software rasteriser (1024-space coords, SS supersampling) ------
class Canvas:
    def __init__(self):
        self.px = bytearray(CW * CH * 3)

    def _span(self, y, x0, x1, col, alpha=1.0):
        """Fill one horizontal run, optionally alpha-blended."""
        if y < 0 or y >= CH:
            return
        x0 = max(0, x0); x1 = min(CW - 1, x1)
        if x1 < x0:
            return
        i = (y * CW + x0) * 3
        n = x1 - x0 + 1
        if alpha >= 1.0:
            self.px[i:i + n * 3] = bytes(col) * n
        else:
            px = self.px
            r, g, b = col
            ia = 1.0 - alpha
            for k in range(i, i + n * 3, 3):
                px[k]     = int(r * alpha + px[k] * ia)
                px[k + 1] = int(g * alpha + px[k + 1] * ia)
                px[k + 2] = int(b * alpha + px[k + 2] * ia)

    def vgrad(self, top, bot):
        for y in range(CH):
            t = y / (CH - 1)
            col = tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3))
            self._span(y, 0, CW - 1, col)

    def ellipse(self, cx, cy, rx, ry, col, alpha=1.0):
        cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
        y0, y1 = int(cy - ry), int(cy + ry)
        for y in range(y0, y1 + 1):
            t = (y - cy) / ry
            if abs(t) > 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            self._span(y, int(cx - dx), int(cx + dx), col, alpha)

    def circle(self, cx, cy, r, col, alpha=1.0):
        self.ellipse(cx, cy, r, r, col, alpha)

    def poly(self, pts, col, alpha=1.0):
        """Even-odd scanline polygon fill."""
        p = [(x * SS, y * SS) for x, y in pts]
        ys = [q[1] for q in p]
        y0, y1 = int(min(ys)), int(max(ys))
        n = len(p)
        for y in range(y0, y1 + 1):
            xs = []
            for i in range(n):
                x1, yy1 = p[i]; x2, yy2 = p[(i + 1) % n]
                if (yy1 <= y < yy2) or (yy2 <= y < yy1):
                    xs.append(x1 + (y - yy1) / (yy2 - yy1) * (x2 - x1))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self._span(y, int(xs[i]), int(xs[i + 1]), col, alpha)

    def rrect(self, x0, y0, x1, y1, r, col, alpha=1.0):
        self.poly([(x0 + r, y0), (x1 - r, y0), (x1, y0 + r), (x1, y1 - r),
                   (x1 - r, y1), (x0 + r, y1), (x0, y1 - r), (x0, y0 + r)], col, alpha)
        for cx, cy in ((x0 + r, y0 + r), (x1 - r, y0 + r),
                       (x0 + r, y1 - r), (x1 - r, y1 - r)):
            self.circle(cx, cy, r, col, alpha)

    def capsule(self, a, b, w, col, alpha=1.0):
        """Thick round-capped segment a->b, width w (1024-space)."""
        ax, ay = a[0] * SS, a[1] * SS
        bx, by = b[0] * SS, b[1] * SS
        r = w * SS / 2
        length = math.hypot(bx - ax, by - ay)
        steps = max(2, int(length / max(1.0, r * 0.9)))
        for i in range(steps + 1):
            t = i / steps
            self.ellipse((ax + (bx - ax) * t) / SS, (ay + (by - ay) * t) / SS,
                         r / SS, r / SS, col, alpha)

    def path(self, pts, w, col, alpha=1.0, closed=False):
        seq = list(pts) + ([pts[0]] if closed else [])
        for a, b in zip(seq, seq[1:]):
            self.capsule(a, b, w, col, alpha)

    def outlined_ellipse(self, cx, cy, rx, ry, col, ow=5, alpha=1.0):
        self.ellipse(cx, cy, rx + ow / 2, ry + ow / 2, INK, alpha)
        self.ellipse(cx, cy, rx - ow / 2, ry - ow / 2, col, alpha)

    def outlined_poly(self, pts, col, ow=5, alpha=1.0):
        self.poly(pts, col, alpha)
        self.path(pts, ow, INK, alpha, closed=True)

    def outlined_rrect(self, x0, y0, x1, y1, r, col, ow=5):
        self.rrect(x0 - ow / 2, y0 - ow / 2, x1 + ow / 2, y1 + ow / 2, r + ow / 2, INK)
        self.rrect(x0 + ow / 2, y0 + ow / 2, x1 - ow / 2, y1 - ow / 2, max(1, r - ow / 2), col)


# ---- curve / shape helpers -----------------------------------------------
def chaikin(pts, iters=3, closed=True):
    """Corner-cutting smoothing; turns a few control points into a blob."""
    for _ in range(iters):
        out = []
        n = len(pts)
        rng_i = range(n) if closed else range(n - 1)
        if not closed:
            out.append(pts[0])
        for i in rng_i:
            a = pts[i]; b = pts[(i + 1) % n]
            out.append((a[0] * 0.75 + b[0] * 0.25, a[1] * 0.75 + b[1] * 0.25))
            out.append((a[0] * 0.25 + b[0] * 0.75, a[1] * 0.25 + b[1] * 0.75))
        if not closed:
            out.append(pts[-1])
        pts = out
    return pts


def bez(p0, p1, p2, p3, n=28):
    """Cubic Bezier sampled into n+1 points."""
    pts = []
    for i in range(n + 1):
        t = i / n; u = 1 - t
        pts.append((u**3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t**3 * p3[0],
                    u**3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t**3 * p3[1]))
    return pts


def blob(cv, cx, cy, r, col, alpha=1.0, squash=0.75, seed=1):
    """Irregular soft blob -- flour dustings, spills, smudges."""
    r_ = random.Random(seed)
    pts = []
    for i in range(11):
        a = i / 11 * 2 * math.pi
        rr = r * (0.65 + r_.random() * 0.55)
        pts.append((cx + math.cos(a) * rr, cy + math.sin(a) * rr * squash))
    cv.poly(chaikin(pts, 3), col, alpha)


def heart(cv, cx, cy, s, col, alpha=1.0):
    pts = []
    for i in range(41):
        t = i / 40 * 2 * math.pi
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        pts.append((cx + x * s / 16, cy - y * s / 16))
    cv.poly(pts, col, alpha)


def star(cv, cx, cy, r, col, alpha=1.0):
    """Four-point sparkle."""
    pts = []
    for i in range(8):
        a = i * math.pi / 4 - math.pi / 2
        rr = r if i % 2 == 0 else r * 0.32
        pts.append((cx + math.cos(a) * rr, cy + math.sin(a) * rr))
    cv.poly(pts, col, alpha)


# ---- scene ---------------------------------------------------------------
def draw():
    cv = Canvas()

    # tiled kitchen wall
    cv.vgrad(WALL_TOP, WALL_BOT)
    for x in range(64, 1024, 128):
        cv.capsule((x, 0), (x, 820), 3, TILE, 0.5)
    for y in range(64, 820, 128):
        cv.capsule((0, y), (1024, y), 3, TILE, 0.5)

    # arched alcove + sun halo behind robot and loaf
    arch = ([(150, 836), (150, 340)] +
            [(512 + 362 * math.cos(math.pi - i / 24 * math.pi),
              340 - 272 * math.sin(i / 24 * math.pi)) for i in range(25)] +
            [(874, 836)])
    cv.poly(arch, ARCH)
    cv.path(arch, 7, C("#d9a45f"), closed=True)
    cv.circle(560, 380, 262, SUN, 0.40)
    cv.circle(560, 380, 202, SUN, 0.33)

    # bunting in the top corners
    for (x0, y0, x1, y1, sag) in ((0, 24, 300, 4, 66), (724, 4, 1024, 28, 66)):
        pts = bez((x0, y0), (x0 + (x1 - x0) * 0.33, y0 + sag),
                  (x0 + (x1 - x0) * 0.66, y1 + sag), (x1, y1), 30)
        cv.path(pts, 4, INK, 0.7)
        cols = [RED, BOOK3, TEAL, C("#e8836b")]
        for i in range(1, 6):
            p = pts[int(i / 6 * 30)]
            cv.poly([(p[0] - 20, p[1]), (p[0] + 20, p[1]), (p[0], p[1] + 42)], cols[i % 4])

    # hanging ladle (left edge, quiet kitchen cue)
    cv.capsule((78, 330), (78, 452), 9, C("#b98a5a"))
    cv.ellipse(78, 484, 29, 35, C("#c99a68"))
    cv.ellipse(78, 480, 19, 25, C("#a87c4e"))

    # ---- counter ---------------------------------------------------------
    cv.poly([(0, 822), (1024, 822), (1024, 1024), (0, 1024)], WOOD)
    cv.poly([(0, 822), (1024, 822), (1024, 862), (0, 862)], WOOD_TOP)
    cv.capsule((0, 822), (1024, 822), 7, INK)
    cv.capsule((0, 862), (1024, 862), 5, WOOD_D)
    for x in (196, 540, 880):
        cv.capsule((x, 866), (x, 1024), 4, WOOD_D, 0.65)
    for (kx, ky) in ((330, 940), (720, 976), (96, 968)):
        cv.ellipse(kx, ky, 16, 9, WOOD_D, 0.5)
        cv.ellipse(kx, ky, 8, 4, WOOD_D, 0.5)

    # flour sack (far left) + spilled pile
    sack = chaikin([(66, 822), (58, 724), (80, 680), (112, 662), (156, 662),
                    (188, 680), (206, 724), (202, 822)], 2)
    cv.outlined_poly(sack, C("#e8d3ac"), 5)
    cv.ellipse(133, 670, 52, 16, FLOUR)
    cv.path(bez((84, 670), (120, 654), (152, 654), (184, 670), 16), 5, INK)
    cv.rrect(94, 728, 172, 788, 8, C("#f7ecd2"))
    cv.path([(108, 750), (158, 750)], 6, RED_D)
    cv.path([(108, 768), (144, 768)], 6, RED_D)
    blob(cv, 248, 816, 46, FLOUR, 0.95, squash=0.3, seed=7)

    # herb pot (right)
    cv.outlined_poly([(842, 822), (854, 744), (946, 744), (958, 822)], C("#c85a35"), 5)
    cv.rrect(846, 724, 954, 752, 8, C("#d96f45"))
    cv.path([(846, 724), (954, 724)], 5, INK)
    for (lx, ly, ang) in ((874, 682, -0.7), (902, 658, -0.25), (930, 682, 0.5),
                          (888, 706, -1.0), (920, 708, 0.9)):
        tip = (lx + math.sin(ang) * 34, ly - 30)
        cv.capsule((900, 730), (lx, ly), 6, GREEN_D)
        cv.poly(chaikin([(lx, ly), (lx - 17, ly - 22), tip, (lx + 17, ly - 22)], 2), GREEN)

    # ---- cookbooks the tiny robot stands on ------------------------------
    RX = 402
    cv.ellipse(RX, 828, 196, 20, WOOD_D, 0.45)
    for (x0, y0, x1, y1, col) in ((258, 788, 546, 822, BOOK1),
                                  (280, 758, 524, 790, BOOK2),
                                  (304, 730, 500, 760, BOOK3)):
        cv.outlined_rrect(x0, y0, x1, y1, 7, col, 5)
        cv.rrect(x0 + 14, y0 + 7, x1 - 14, y1 - 7, 4, CREAM)
        cv.path([(x0 + 30, (y0 + y1) / 2), (x1 - 30, (y0 + y1) / 2)], 5, col)

    # =====================================================================
    # ROBOT (left of centre; right arm holds the tray high like a waiter)
    # =====================================================================
    # legs + boots, one foot planted higher in a hero stance
    cv.capsule((RX - 48, 688), (RX - 62, 722), 32, TEAL_D)
    cv.capsule((RX + 48, 688), (RX + 74, 714), 32, TEAL_D)
    for (bx, by) in ((RX - 74, 722), (RX + 88, 714)):
        boot = chaikin([(bx - 32, by - 16), (bx + 24, by - 16), (bx + 42, by + 2),
                        (bx + 38, by + 14), (bx - 34, by + 14), (bx - 38, by)], 2)
        cv.outlined_poly(boot, BOOT, 5)
        cv.path([(bx - 34, by + 12), (bx + 38, by + 12)], 6, INK)

    # left arm: bent, fist on hip in proud pose, thumb up
    cv.path(bez((RX - 92, 572), (RX - 158, 596), (RX - 168, 640), (RX - 128, 664), 16), 40, INK)
    cv.path(bez((RX - 92, 572), (RX - 158, 596), (RX - 168, 640), (RX - 128, 664), 16), 30, TEAL)
    cv.path(bez((RX - 128, 664), (RX - 108, 652), (RX - 96, 640), (RX - 88, 628), 12), 40, INK)
    cv.path(bez((RX - 128, 664), (RX - 108, 652), (RX - 96, 640), (RX - 88, 628), 12), 30, TEAL)
    cv.circle(RX - 130, 662, 20, TEAL_D)
    cv.circle(RX - 130, 662, 8, GLOW)
    cv.outlined_ellipse(RX - 88, 618, 24, 20, TEAL_L, 5)   # fist on hip
    cv.capsule((RX - 96, 606), (RX - 104, 578), 15, TEAL_L)  # thumb up
    cv.circle(RX - 104, 576, 8, FLOUR, 0.9)
    blob(cv, RX - 84, 612, 12, FLOUR, 0.85, seed=51)

    # right arm raised to the tray
    sh, el, ha = (RX + 92, 566), (RX + 196, 492), (RX + 238, 384)
    cv.path(bez(sh, (RX + 150, 540), (RX + 190, 512), el, 16), 40, INK)
    cv.path(bez(sh, (RX + 150, 540), (RX + 190, 512), el, 16), 30, TEAL)
    cv.path(bez(el, (RX + 222, 430), (RX + 234, 394), ha, 16), 40, INK)
    cv.path(bez(el, (RX + 222, 430), (RX + 234, 394), ha, 16), 30, TEAL)
    cv.circle(el[0], el[1], 21, TEAL_D)
    cv.circle(el[0], el[1], 9, GLOW)
    cv.outlined_ellipse(ha[0], ha[1], 27, 21, TEAL_L, 5)
    for f in (-14, 0, 14):
        cv.capsule((ha[0] + f, ha[1] - 8), (ha[0] + f * 1.25, ha[1] - 30), 13, TEAL_L)
        cv.circle(ha[0] + f * 1.25, ha[1] - 30, 7, FLOUR, 0.9)

    # body, chest puffed, with a glowing heart light and neckerchief
    body = chaikin([(RX - 102, 552), (RX + 102, 552), (RX + 116, 636),
                    (RX + 90, 702), (RX - 90, 702), (RX - 116, 636)], 3)
    cv.outlined_poly(body, TEAL, 6)
    cv.ellipse(RX - 64, 606, 32, 56, TEAL_L, 0.55)
    cv.circle(RX, 600, 29, GLOW, 0.35)                     # heart light
    heart(cv, RX, 602, 20, GLOW)
    cv.outlined_poly([(RX - 44, 538), (RX + 44, 538), (RX, 582)], RED, 5)
    cv.circle(RX, 542, 12, RED_D)

    # apron: pocket with rolling pin, flour handprint
    apron = chaikin([(RX - 68, 640), (RX + 68, 640), (RX + 80, 700),
                     (RX + 58, 716), (RX - 58, 716), (RX - 94, 700)], 3)
    cv.outlined_poly(apron, APRON, 5)
    cv.path([(RX - 68, 644), (RX + 68, 644)], 7, APRON_SH)
    cv.capsule((RX - 52, 642), (RX - 30, 584), 11, APRON)  # apron straps
    cv.capsule((RX + 52, 642), (RX + 30, 584), 11, APRON)
    cv.capsule((RX - 94, 652), (RX - 124, 630), 10, RED)
    cv.capsule((RX + 94, 652), (RX + 124, 630), 10, RED)
    cv.capsule((RX + 42, 678), (RX + 72, 636), 17, C("#d9a45f"))
    cv.capsule((RX + 72, 636), (RX + 82, 620), 9, WOOD_D)
    cv.outlined_rrect(RX + 16, 666, RX + 76, 712, 8, APRON, 4)
    cv.path([(RX + 16, 678), (RX + 76, 678)], 4, APRON_SH)
    hx, hy = RX - 40, 682
    cv.ellipse(hx, hy, 17, 15, C('#e8d5a8'), 0.95)
    for i, dx in enumerate((-15, -6, 4, 13)):
        cv.capsule((hx + dx, hy - 8), (hx + dx * 1.3, hy - 26 - (i % 2) * 5), 8, C('#e8d5a8'), 0.95)
    blob(cv, RX + 56, 650, 15, FLOUR, 0.8, seed=11)
    blob(cv, RX - 86, 584, 14, FLOUR, 0.75, seed=12)

    # ---- head ------------------------------------------------------------
    HY = 446
    cv.capsule((RX, 544), (RX, 518), 34, TEAL_D)
    for side in (-1, 1):
        cv.outlined_ellipse(RX + side * 114, HY + 6, 22, 30, TEAL_D, 5)
        cv.circle(RX + side * 114, HY + 6, 9, GLOW)
    cv.outlined_rrect(RX - 116, HY - 94, RX + 116, HY + 94, 60, TEAL, 6)
    cv.ellipse(RX - 74, HY - 28, 29, 60, TEAL_L, 0.5)
    cv.outlined_rrect(RX - 90, HY - 68, RX + 90, HY + 72, 47, FACE, 5)
    # eyes gazing up-right at the loaf in adoration
    for side in (-1, 1):
        ex = RX + side * 41
        cv.ellipse(ex, HY - 16, 21, 27, INK)
        cv.circle(ex + 8, HY - 31, 8, FLOUR)
        cv.circle(ex - 5, HY - 4, 4, FLOUR)
        cv.path(bez((ex - 24, HY - 56), (ex - 8, HY - 70), (ex + 12, HY - 70),
                    (ex + 25, HY - 54), 14), 8, INK)
    cv.ellipse(RX - 66, HY + 27, 19, 13, CHEEK, 0.9)
    cv.ellipse(RX + 66, HY + 27, 19, 13, CHEEK, 0.9)
    blob(cv, RX + 72, HY + 19, 15, FLOUR, 0.9, seed=21)
    blob(cv, RX - 82, HY - 50, 12, FLOUR, 0.85, seed=22)
    mouth = bez((RX - 33, HY + 31), (RX - 25, HY + 66), (RX + 25, HY + 66),
                (RX + 33, HY + 31), 20)
    cv.poly(mouth + [(RX + 33, HY + 31)], INK)
    cv.ellipse(RX, HY + 53, 17, 10, C("#e8836b"))
    cv.path(bez((RX - 39, HY + 27), (RX - 14, HY + 39), (RX + 14, HY + 39),
                (RX + 39, HY + 27), 16), 7, INK)

    # chef hat, far too big, tip flopping down the left side
    hat_top = chaikin([(RX - 94, HY - 76), (RX - 126, HY - 148), (RX - 94, HY - 206),
                       (RX - 28, HY - 230), (RX + 46, HY - 226), (RX + 102, HY - 194),
                       (RX + 114, HY - 138), (RX + 94, HY - 82)], 3)
    cv.outlined_poly(hat_top, HAT, 6)
    cv.path(bez((RX - 68, HY - 194), (RX - 56, HY - 148), (RX - 58, HY - 110),
                (RX - 64, HY - 86), 16), 6, HAT_SH)
    cv.path(bez((RX + 56, HY - 202), (RX + 68, HY - 154), (RX + 66, HY - 114),
                (RX + 60, HY - 88), 16), 6, HAT_SH)
    flop = chaikin([(RX - 62, HY - 212), (RX - 148, HY - 198), (RX - 168, HY - 130),
                    (RX - 142, HY - 62), (RX - 104, HY - 74), (RX - 94, HY - 148)], 3)
    cv.outlined_poly(flop, HAT, 6)
    cv.path(bez((RX - 132, HY - 168), (RX - 142, HY - 122), (RX - 130, HY - 90),
                (RX - 116, HY - 78), 14), 6, HAT_SH)
    blob(cv, RX - 36, HY - 194, 20, FLOUR, 0.9, seed=31)
    blob(cv, RX - 130, HY - 118, 14, FLOUR, 0.85, seed=32)
    cv.outlined_rrect(RX - 100, HY - 102, RX + 100, HY - 60, 16, HAT, 6)
    cv.path([(RX - 94, HY - 72), (RX + 94, HY - 72)], 5, HAT_SH)

    # =====================================================================
    # TRAY + LOPSIDED LOAF, held high at the right
    # =====================================================================
    TX, TY = 652, 366
    cv.ellipse(TX, TY + 16, 226, 29, TRAY_D)
    cv.outlined_ellipse(TX, TY, 232, 33, TRAY, 5)
    cv.ellipse(TX, TY - 4, 190, 23, C("#b7c9d4"))
    cv.ellipse(TX, TY + 22, 58, 10, TRAY_D)
    cv.outlined_ellipse(TX - 12, TY + 26, 26, 19, TEAL_L, 5)  # hand under tray
    for f in (-16, 0, 16):
        cv.capsule((TX - 12 + f, TY + 18), (TX - 12 + f * 1.2, TY - 4), 13, TEAL_L)
        cv.circle(TX - 12 + f * 1.2, TY - 5, 7, FLOUR, 0.9)

    # the loaf: a gentle slope on the left rearing up into a peak on the right
    loaf = chaikin([
        (TX - 202, TY - 18), (TX - 210, TY - 64), (TX - 180, TY - 100),
        (TX - 122, TY - 114), (TX - 64, TY - 124), (TX - 2, TY - 146),
        (TX + 54, TY - 192), (TX + 104, TY - 240), (TX + 150, TY - 254),
        (TX + 192, TY - 224), (TX + 208, TY - 166), (TX + 202, TY - 92),
        (TX + 182, TY - 32), (TX + 114, TY - 12), (TX - 40, TY - 8),
        (TX - 154, TY - 10)], 3)
    cv.outlined_poly(loaf, BREAD_L, 6)
    base = chaikin([(TX - 198, TY - 34), (TX - 56, TY - 22), (TX + 106, TY - 26),
                    (TX + 186, TY - 44), (TX + 180, TY - 14), (TX + 106, TY - 4),
                    (TX - 56, TY - 2), (TX - 162, TY - 4)], 2)
    cv.poly(base, CRUST, 0.85)
    cv.ellipse(TX + 164, TY - 144, 33, 80, CRUST, 0.5)
    cv.ellipse(TX + 94, TY - 200, 72, 39, C("#f4c46a"), 0.8)
    cv.ellipse(TX - 134, TY - 88, 43, 19, C("#f4c46a"), 0.7)
    # diagonal scoring slashes opening pale along the slope
    for (sx, sy, ln) in ((TX - 146, TY - 82, 44), (TX - 72, TY - 102, 50),
                         (TX + 8, TY - 128, 54), (TX + 88, TY - 168, 50)):
        cv.path(bez((sx - ln / 2, sy + 20), (sx - ln / 6, sy - 8),
                    (sx + ln / 6, sy - 20), (sx + ln / 2, sy - 16), 16), 16, CRUMB)
        cv.path(bez((sx - ln / 2, sy + 26), (sx, sy + 2), (sx + ln / 2, sy - 10),
                    (sx + ln / 2, sy - 10), 16), 5, CRUST_D)
    # flour dusting + toasted speckles
    blob(cv, TX - 90, TY - 118, 29, FLOUR, 0.75, squash=0.45, seed=41)
    blob(cv, TX + 44, TY - 162, 33, FLOUR, 0.7, squash=0.45, seed=42)
    blob(cv, TX + 148, TY - 230, 23, FLOUR, 0.75, squash=0.5, seed=43)
    for _ in range(24):
        cv.circle(TX + rng.uniform(-186, 196), TY - rng.uniform(30, 204),
                  rng.uniform(2, 4.5), CRUST_D, 0.35)
    # crackled crust: short toasted fissures following the loaf's slope,
    # plus sesame seeds and a glossy butter sheen along the ridge
    for _ in range(46):
        t = rng.random()
        cx = TX - 180 + t * 360
        cy = TY - 78 - t * 138 + rng.uniform(-26, 30)
        ang = -0.38 + rng.uniform(-0.35, 0.35)
        ln = rng.uniform(9, 22)
        cv.capsule((cx - math.cos(ang) * ln / 2, cy - math.sin(ang) * ln / 2),
                   (cx + math.cos(ang) * ln / 2, cy + math.sin(ang) * ln / 2),
                   rng.uniform(2.2, 3.6), CRUST_D, rng.uniform(0.28, 0.5))
    for _ in range(38):
        t = rng.random()
        cx = TX - 168 + t * 336
        cy = TY - 88 - t * 128 + rng.uniform(-20, 24)
        cv.ellipse(cx, cy, rng.uniform(4.5, 7), rng.uniform(2.4, 3.4),
                   C("#f7e3b0"), 0.9)
        cv.ellipse(cx - 1.5, cy - 1, 2.2, 1.2, FLOUR, 0.8)
    sheen = bez((TX - 176, TY - 96), (TX - 60, TY - 132),
                (TX + 66, TY - 196), (TX + 148, TY - 238), 30)
    cv.path(sheen, 13, C("#ffd98a"), 0.45)
    cv.path(sheen, 5, FLOUR, 0.35)

    # victory flag planted in the peak, like a conquered mountain
    fx, fy = TX + 140, TY - 240
    cv.capsule((fx, fy + 18), (fx + 16, fy - 86), 7, WOOD_D)
    flag = chaikin([(fx + 16, fy - 86), (fx + 92, fy - 72), (fx + 104, fy - 50),
                    (fx + 24, fy - 38)], 2)
    cv.outlined_poly(flag, RED, 4)
    heart(cv, fx + 52, fy - 60, 13, CREAM)

    # steam curls + hearts: layered translucent wisps (wide soft halo under
    # a bright core) rising from three spots, dotted with aroma sparkles
    for (sx, sy, s, phase) in ((TX - 176, TY - 140, 1.0, 0.0),
                               (TX - 44, TY - 196, 1.2, 1.7),
                               (TX + 84, TY - 228, 0.85, 3.4)):
        pts = [(sx + math.sin(i / 24 * 5.2 + phase) * 17 * s
                + i / 24 * 14 * s, sy - i / 24 * 96 * s)
               for i in range(25)]
        cv.path(pts, 21, FLOUR, 0.28)
        cv.path(pts, 12, FLOUR, 0.5)
        cv.path(pts, 6, FLOUR, 0.9)
        for i in (6, 13, 20):
            px, py = pts[i]
            star(cv, px + 16 * s, py - 6, 7 * s, GLOW, 0.85)
    heart(cv, TX - 216, TY - 238, 15, C("#e8836b"), 0.9)
    heart(cv, 556, 96, 17, C("#e8836b"), 0.9)

    # sparkles + floating flour motes
    for (sx, sy, r) in ((TX - 252, TY - 176, 19), (TX + 256, TY - 120, 16),
                        (196, 548, 15), (884, 520, 15), (TX + 226, TY - 268, 13)):
        star(cv, sx, sy, r, GLOW)
        star(cv, sx, sy, r * 0.45, CREAM)
    for _ in range(60):
        cv.circle(rng.uniform(60, 964), rng.uniform(60, 790),
                  rng.uniform(1.6, 3.6), FLOUR, rng.uniform(0.35, 0.8))

    # ---- speech bubble: TA-DA! (hand-lettered stroke glyphs) -------------
    bx, by = 196, 150
    tail = [(bx + 78, by + 34), (bx + 138, by + 104), (bx + 104, by + 18)]
    cv.poly(tail, CREAM)
    cv.path([tail[0], tail[1]], 5, INK)
    cv.path([tail[1], tail[2]], 5, INK)
    cv.outlined_ellipse(bx, by, 122, 60, CREAM, 6)
    glyphs = {
        "T": [[(0, 0), (1, 0)], [(0.5, 0), (0.5, 1)]],
        "A": [[(0, 1), (0.5, 0), (1, 1)], [(0.24, 0.62), (0.76, 0.62)]],
        "-": [[(0.1, 0.5), (0.9, 0.5)]],
        "D": [[(0.1, 0), (0.1, 1)], [(0.1, 0), (0.55, 0), (0.95, 0.3),
                                      (0.95, 0.7), (0.55, 1), (0.1, 1)]],
    }
    word = "TA-DA!"
    gw, gh, gap = 28, 42, 7
    total = len(word) * gw + (len(word) - 1) * gap
    x = bx - total / 2
    for ch in word:
        if ch == "!":
            cv.path([(x + gw / 2, by - gh / 2), (x + gw / 2, by + gh * 0.18)], 9, RED)
            cv.circle(x + gw / 2, by + gh / 2 - 4, 6, RED)
        else:
            for stroke in glyphs[ch]:
                pts = [(x + px * gw, by - gh / 2 + py * gh) for px, py in stroke]
                cv.path(chaikin(pts, 1, closed=False) if len(pts) > 2 else pts, 8, INK)
        x += gw + gap

    # gentle vignette
    for i in range(14):
        inset = i * 9
        cv.path([(inset, inset), (1024 - inset, inset), (1024 - inset, 1024 - inset),
                 (inset, 1024 - inset)], 10, C("#7a4416"), 0.016, closed=True)
    return cv


# ---- output --------------------------------------------------------------
def downsample(cv):
    """2x2 box average -> 1024x1024 RGB bytes."""
    src = cv.px
    out = bytearray(W * H * 3)
    stride = CW * 3
    for y in range(H):
        r0 = (2 * y) * stride
        r1 = r0 + stride
        o = y * W * 3
        for x in range(W):
            i = r0 + x * 6
            j = r1 + x * 6
            out[o]     = (src[i]     + src[i + 3] + src[j]     + src[j + 3]) >> 2
            out[o + 1] = (src[i + 1] + src[i + 4] + src[j + 1] + src[j + 4]) >> 2
            out[o + 2] = (src[i + 2] + src[i + 5] + src[j + 2] + src[j + 5]) >> 2
            o += 3
    return bytes(out)


def write_png(path, rgb):
    """Minimal truecolour PNG writer (filter 0 rows, zlib IDAT)."""
    raw = bytearray()
    row = W * 3
    for y in range(H):
        raw.append(0)
        raw += rgb[y * row:(y + 1) * row]

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR")
    if not out_dir:
        out_dir = "/output" if os.path.isdir("/output") else "output"
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "entry.png")
    size = write_png(path, downsample(draw()))
    print(f"wrote {path} ({W}x{H}, {size} bytes)")


if __name__ == "__main__":
    main()
