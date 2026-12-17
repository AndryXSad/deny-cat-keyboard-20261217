#!/usr/bin/env python3
"""Deny Everything: a cat caught on the keyboard, drawn procedurally.

Pure standard library. Renders a 1024x1024 cartoon at 2x supersampling
and writes it as a PNG to /output/entry.png (or MAKEFUN_OUTPUT_DIR).
"""
import math
import os
import struct
import zlib

W = 1024
SS = 2
S = W * SS
buf = bytearray(S * S * 3)

# palette
INK = (43, 26, 18)
ORANGE = (244, 141, 44)
ORANGE_D = (203, 98, 24)
ORANGE_L = (255, 178, 92)
CREAM = (255, 238, 205)
PINK = (255, 150, 160)
PINK_D = (232, 96, 116)
WHITE = (255, 255, 255)
CYAN = (168, 236, 255)
SCREEN = (214, 246, 255)
NAVY = (24, 34, 64)
RED = (226, 54, 54)
TEAL = (18, 92, 102)
KEY = (238, 240, 246)
KEY_D = (176, 184, 202)
GOLD = (255, 205, 66)


def px(x, y, c):
    if 0 <= x < S and 0 <= y < S:
        i = (y * S + x) * 3
        buf[i:i + 3] = bytes(c)


def span(y, x0, x1, c):
    if y < 0 or y >= S:
        return
    x0 = max(0, int(x0)); x1 = min(S - 1, int(x1))
    if x1 < x0:
        return
    i = (y * S + x0) * 3
    buf[i:i + (x1 - x0 + 1) * 3] = bytes(c) * (x1 - x0 + 1)


def rect(x0, y0, x1, y1, c):
    for y in range(int(y0 * SS), int(y1 * SS) + 1):
        span(y, x0 * SS, x1 * SS, c)


def ellipse(cx, cy, rx, ry, c):
    for yy in range(int((cy - ry) * SS), int((cy + ry) * SS) + 1):
        t = ((yy / SS) - cy) / ry
        if abs(t) > 1:
            continue
        dx = rx * math.sqrt(1 - t * t)
        span(yy, (cx - dx) * SS, (cx + dx) * SS, c)


def ellipse_ring(cx, cy, rx, ry, wdt, c):
    for yy in range(int((cy - ry) * SS), int((cy + ry) * SS) + 1):
        t = ((yy / SS) - cy) / ry
        if abs(t) > 1:
            continue
        dx = rx * math.sqrt(1 - t * t)
        ti = ((yy / SS) - cy) / max(1.0, ry - wdt)
        if abs(ti) < 1:
            di = (rx - wdt) * math.sqrt(1 - ti * ti)
            span(yy, (cx - dx) * SS, (cx - di) * SS, c)
            span(yy, (cx + di) * SS, (cx + dx) * SS, c)
        else:
            span(yy, (cx - dx) * SS, (cx + dx) * SS, c)


def poly(pts, c):
    ys = [p[1] for p in pts]
    for yy in range(int(min(ys) * SS), int(max(ys) * SS) + 1):
        y = yy / SS
        nodes = []
        n = len(pts)
        for i in range(n):
            x0, y0 = pts[i]
            x1, y1 = pts[(i + 1) % n]
            if (y0 <= y < y1) or (y1 <= y < y0):
                nodes.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
        nodes.sort()
        for i in range(0, len(nodes) - 1, 2):
            span(yy, nodes[i] * SS, nodes[i + 1] * SS, c)


def capsule(x0, y0, x1, y1, r, c):
    # thick line as a swept disc, scanline by scanline
    lo_y, hi_y = min(y0, y1) - r, max(y0, y1) + r
    dx, dy = x1 - x0, y1 - y0
    L2 = dx * dx + dy * dy or 1.0
    for yy in range(int(lo_y * SS), int(hi_y * SS) + 1):
        y = yy / SS
        # sample candidate x interval from the segment's projection band
        best = None
        steps = max(24, int(math.hypot(dx, dy) / 3))
        for k in range(steps + 1):
            t = k / steps
            cx, cy = x0 + dx * t, y0 + dy * t
            ddy = y - cy
            if abs(ddy) <= r:
                half = math.sqrt(r * r - ddy * ddy)
                lo, hi = cx - half, cx + half
                if best is None:
                    best = [lo, hi]
                else:
                    best[0] = min(best[0], lo)
                    best[1] = max(best[1], hi)
        if best:
            span(yy, best[0] * SS, best[1] * SS, c)


def poly_stroke(pts, wdt, c, close=True):
    n = len(pts)
    rng = range(n) if close else range(n - 1)
    for i in rng:
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        capsule(x0, y0, x1, y1, wdt / 2, c)


def rrect(x0, y0, x1, y1, r, c):
    rect(x0 + r, y0, x1 - r, y1, c)
    rect(x0, y0 + r, x1, y1 - r, c)
    for cx, cy in ((x0 + r, y0 + r), (x1 - r, y0 + r),
                   (x0 + r, y1 - r), (x1 - r, y1 - r)):
        ellipse(cx, cy, r, r, c)


def rrect_outline(x0, y0, x1, y1, r, wdt, c):
    pts = []
    for cx, cy, a0 in ((x1 - r, y0 + r, -90), (x1 - r, y1 - r, 0),
                       (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180)):
        for k in range(9):
            a = math.radians(a0 + k * 11.25)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    poly_stroke(pts, wdt, c)


def rot_pts(cx, cy, pts, deg):
    a = math.radians(deg)
    ca, sa = math.cos(a), math.sin(a)
    return [(cx + x * ca - y * sa, cy + x * sa + y * ca) for x, y in pts]


# --- tiny 5x7 bitmap font -------------------------------------------------
FONT = {
    'A': ".###./#...#/#...#/#####/#...#/#...#/#...#",
    'B': "####./#...#/#...#/####./#...#/#...#/####.",
    'C': ".####/#..../#..../#..../#..../#..../.####",
    'D': "####./#...#/#...#/#...#/#...#/#...#/####.",
    'E': "#####/#..../#..../####./#..../#..../#####",
    'F': "#####/#..../#..../####./#..../#..../#....",
    'G': ".####/#..../#..../#.###/#...#/#...#/.###.",
    'H': "#...#/#...#/#...#/#####/#...#/#...#/#...#",
    'I': ".###./..#../..#../..#../..#../..#../.###.",
    'J': "..###/...#./...#./...#./...#./#..#./.##..",
    'K': "#...#/#..#./#.#../##.../#.#../#..#./#...#",
    'L': "#..../#..../#..../#..../#..../#..../#####",
    'M': "#...#/##.##/#.#.#/#.#.#/#...#/#...#/#...#",
    'N': "#...#/##..#/#.#.#/#..##/#...#/#...#/#...#",
    'O': ".###./#...#/#...#/#...#/#...#/#...#/.###.",
    'P': "####./#...#/#...#/####./#..../#..../#....",
    'Q': ".###./#...#/#...#/#...#/#.#.#/#..#./.##.#",
    'R': "####./#...#/#...#/####./#.#../#..#./#...#",
    'S': ".####/#..../#..../.###./....#/....#/####.",
    'T': "#####/..#../..#../..#../..#../..#../..#..",
    'U': "#...#/#...#/#...#/#...#/#...#/#...#/.###.",
    'V': "#...#/#...#/#...#/#...#/#...#/.#.#./..#..",
    'W': "#...#/#...#/#...#/#.#.#/#.#.#/##.##/#...#",
    'X': "#...#/.#.#./..#../..#../..#../.#.#./#...#",
    'Y': "#...#/#...#/.#.#./..#../..#../..#../..#..",
    'Z': "#####/....#/...#./..#../.#.../#..../#####",
    '0': ".###./#..##/#.#.#/##..#/#...#/#...#/.###.",
    '1': "..#../.##../..#../..#../..#../..#../.###.",
    '2': ".###./#...#/....#/...#./..#../.#.../#####",
    '3': "#####/...#./..#../...#./....#/#...#/.###.",
    '4': "...#./..##./.#.#./#..#./#####/...#./...#.",
    '5': "#####/#..../####./....#/....#/#...#/.###.",
    '6': ".###./#..../#..../####./#...#/#...#/.###.",
    '7': "#####/....#/...#./..#../..#../..#../..#..",
    '8': ".###./#...#/#...#/.###./#...#/#...#/.###.",
    '9': ".###./#...#/#...#/.####/....#/....#/.###.",
    ',': "...../...../...../...../.##../.##../.#...",
    '?': ".###./#...#/....#/...#./..#../...../..#..",
    '!': "..#../..#../..#../..#../..#../...../..#..",
    ':': "...../.##../.##../...../.##../.##../.....",
    ';': "...../.##../.##../...../.##../.##../.#...",
    "'": "..#../..#../.#.../...../...../...../.....",
    '.': "...../...../...../...../...../.##../.##..",
    '-': "...../...../...../#####/...../...../.....",
    ' ': "...../...../...../...../...../...../.....",
}


def text(x, y, s, scale, c, bold=0):
    cx = x
    for ch in s.upper():
        glyph = FONT.get(ch, FONT[' ']).split('/')
        for row, line in enumerate(glyph):
            for col, bit in enumerate(line):
                if bit == '#':
                    rect(cx + col * scale - bold, y + row * scale - bold,
                         cx + (col + 1) * scale + bold,
                         y + (row + 1) * scale + bold, c)
        cx += 6 * scale
    return cx - x


def text_w(s, scale):
    return len(s) * 6 * scale - scale


def text_c(cx, y, s, scale, c, bold=0):
    text(cx - text_w(s, scale) / 2, y, s, scale, c, bold)


# --- scene ------------------------------------------------------------------
def background():
    for yy in range(S):
        t = yy / S
        c = (int(16 + 26 * t), int(28 + 30 * t), int(58 + 34 * t))
        span(yy, 0, S - 1, c)
    # warm spotlight pool behind the cat
    for r in range(560, 0, -40):
        t = r / 560
        ellipse(400, 470, r, r * 0.92,
                (int(42 + 60 * (1 - t)), int(52 + 52 * (1 - t)),
                 int(92 + 30 * (1 - t))))
    # desk
    poly([(0, 800), (1024, 740), (1024, 1024), (0, 1024)], (74, 48, 66))
    capsule(0, 800, 1024, 740, 4, (110, 76, 92))


def monitor():
    # stand
    poly([(742, 470), (812, 470), (848, 560), (706, 560)], (30, 36, 58))
    ellipse(777, 566, 110, 20, (30, 36, 58))
    # frame + screen
    rrect(540, 58, 996, 486, 26, (26, 32, 54))
    rrect_outline(540, 58, 996, 486, 26, 7, INK)
    rrect(566, 84, 970, 460, 14, SCREEN)
    # window header
    rrect(566, 84, 970, 140, 14, (120, 200, 235))
    rect(566, 120, 970, 140, (120, 200, 235))
    for i, c in enumerate((RED, GOLD, (84, 205, 120))):
        ellipse(596 + i * 42, 112, 13, 13, c)
        ellipse_ring(596 + i * 42, 112, 13, 13, 3, INK)
    text(730, 96, "NEW MAIL", 4.4, (20, 52, 84), bold=0.8)
    # the crime, typed
    text(648, 162, "TO: BOSS", 5.8, (24, 44, 80), bold=1.2)
    capsule(648, 216, 940, 216, 3, (150, 190, 215))
    text(640, 238, "ASDFGHJKL;", 5.0, (24, 44, 80), bold=1.4)
    text(664, 312, "QWERTY!!", 5.0, (24, 44, 80), bold=1.4)
    text(640, 386, "ZXCVBNM", 5.0, (24, 44, 80), bold=1.4)
    # red SENT stamp, slapped on crooked
    stamp = rot_pts(848, 408, [(-118, -40), (118, -40), (118, 40),
                               (-118, 40)], -13)
    poly(stamp, (255, 240, 238))
    poly_stroke(stamp, 9, RED)
    # stamp text drawn along the same tilt, letter by letter
    a = math.radians(-13)
    for i, ch in enumerate("SENT!"):
        lx = -96 + i * 42
        tx = 848 + lx * math.cos(a) - (-24) * math.sin(a)
        ty = 408 + lx * math.sin(a) + (-24) * math.cos(a)
        text(tx, ty, ch, 7.0, RED, bold=1.6)


def keyboard():
    # base, in slight perspective
    base = [(28, 806), (996, 752), (1024, 1006), (0, 1024)]
    poly(base, (52, 58, 86))
    poly_stroke(base, 8, INK)
    rows = [
        (806, 852, "QWERTYUIOP"),
        (862, 908, "ASDFGHJKL;"),
        (918, 968, "ZXCVBNM,."),
    ]
    for ri, (y0, y1, letters) in enumerate(rows):
        x = 56 + ri * 34
        for ch in letters:
            wdt = 78
            skew = (y0 - 806) * 0.10
            key = [(x + skew, y0), (x + wdt + skew, y0 - 4),
                   (x + wdt + 6 + skew, y1), (x + 6 + skew, y1 + 4)]
            poly(key, KEY)
            poly_stroke(key, 5, INK)
            text_c(x + wdt / 2 + skew, y0 + 8, ch, 4.6, (70, 80, 110),
                   bold=0.8)
            x += wdt + 12
    # spacebar
    bar = [(300, 976), (640, 962), (646, 1006), (306, 1018)]
    poly(bar, KEY)
    poly_stroke(bar, 5, INK)
    # the ENTER key, huge, red, being pressed right now
    enter = [(796, 856), (982, 846), (990, 940), (804, 952)]
    poly(enter, RED)
    poly_stroke(enter, 8, INK)
    text_c(906, 888, "ENTER", 5.7, WHITE, bold=1.3)
    # glow + impact starburst under the paw
    for r in range(120, 30, -18):
        ellipse_ring(700, 884, r, r * 0.55, 7, (255, 214, 90))


def keycap(cx, cy, ch, deg, c):
    pts = rot_pts(cx, cy, [(-34, -34), (34, -34), (34, 34), (-34, 34)], deg)
    poly(pts, c)
    poly_stroke(pts, 6, INK)
    text_c(cx, cy - 17, ch, 5.2, INK, bold=1.0)


def paw(cx, cy, rx, ry, beans=True):
    ellipse(cx, cy, rx, ry, ORANGE_L)
    ellipse_ring(cx, cy, rx, ry, 7, INK)
    for dx in (-0.62, -0.22, 0.22, 0.62):
        tx, ty = cx + dx * rx, cy - ry * 0.92
        ellipse(tx, ty, rx * 0.24, ry * 0.30, ORANGE_L)
        ellipse_ring(tx, ty, rx * 0.24, ry * 0.30, 5, INK)
    if beans:
        ellipse(cx, cy + ry * 0.28, rx * 0.42, ry * 0.34, PINK)
        for dx in (-0.58, -0.2, 0.2, 0.58):
            ellipse(cx + dx * rx, cy - ry * 0.30, rx * 0.16, ry * 0.17, PINK)


def cat():
    # tail curling round the left side, striped tip flicking up
    capsule(220, 830, 84, 760, 42, INK)
    capsule(220, 830, 84, 760, 34, ORANGE)
    capsule(84, 760, 66, 636, 40, INK)
    capsule(84, 760, 66, 636, 32, ORANGE)
    capsule(68, 664, 66, 636, 29, CREAM)
    for x, y in ((150, 792), (104, 756), (76, 706)):
        capsule(x - 26, y, x + 26, y + 10, 11, ORANGE_D)
    # body, sitting squarely on the keys
    ellipse(392, 712, 238, 208, ORANGE)
    ellipse_ring(392, 712, 238, 208, 8, INK)
    ellipse(392, 756, 140, 142, CREAM)
    # body stripes
    for x, y, ln in ((206, 640, 54), (196, 712, 60), (578, 640, 54),
                     (588, 712, 60)):
        capsule(x, y, x + (ln if x < 392 else -ln), y + 14, 12, ORANGE_D)
    # feet planted either side
    paw(196, 908, 86, 46, beans=False)
    paw(596, 922, 86, 46, beans=False)
    # raised left arm: the universal "wasn't me"
    capsule(238, 640, 142, 500, 52, INK)
    capsule(238, 640, 142, 500, 43, ORANGE)
    paw(128, 452, 74, 82, beans=True)
    # right arm reaching down to the ENTER key
    capsule(548, 664, 688, 824, 54, INK)
    capsule(548, 664, 688, 824, 45, ORANGE)
    capsule(596, 724, 640, 776, 13, ORANGE_D)
    # ears (left one folded flat in embarrassment)
    ear_r = [(520, 268), (612, 108), (640, 330)]
    poly(ear_r, ORANGE)
    poly_stroke(ear_r, 8, INK)
    poly([(548, 262), (600, 168), (614, 300)], PINK)
    ear_l = [(262, 268), (150, 150), (150, 356)]
    poly(ear_l, ORANGE)
    poly_stroke(ear_l, 8, INK)
    poly([(238, 272), (182, 200), (184, 322)], PINK)
    # head
    ellipse(392, 420, 224, 202, ORANGE)
    ellipse_ring(392, 420, 224, 202, 9, INK)
    # forehead stripes
    for dx in (-66, 0, 66):
        capsule(392 + dx, 232, 392 + dx, 292, 13, ORANGE_D)
    capsule(196, 420, 252, 434, 12, ORANGE_D)
    capsule(588, 420, 532, 434, 12, ORANGE_D)
    # cream muzzle
    ellipse(392, 512, 132, 88, CREAM)
    # huge innocent eyes, glancing sideways at the viewer
    for cx in (300, 484):
        ellipse(cx, 408, 62, 76, WHITE)
        ellipse_ring(cx, 408, 62, 76, 7, INK)
        ellipse(cx + 24, 420, 27, 40, (30, 22, 20))
        ellipse(cx + 34, 398, 11, 15, WHITE)
        ellipse(cx + 12, 442, 6, 8, WHITE)
    # raised, pleading eyebrows
    capsule(238, 318, 330, 296, 11, INK)
    capsule(446, 296, 538, 318, 11, INK)
    # nose + tiny denying mouth
    nose = [(368, 486), (416, 486), (392, 514)]
    poly(nose, PINK_D)
    poly_stroke(nose, 5, INK)
    ellipse(392, 552, 20, 26, (120, 40, 44))
    ellipse_ring(392, 552, 20, 26, 6, INK)
    ellipse(392, 564, 12, 10, PINK)
    # blush
    ellipse(238, 508, 40, 22, (255, 170, 150))
    ellipse(546, 508, 40, 22, (255, 170, 150))
    # whiskers
    for sgn in (-1, 1):
        for dy, tilt in ((-18, -16), (4, 0), (26, 16)):
            capsule(392 + sgn * 108, 500 + dy,
                    392 + sgn * 238, 500 + dy + tilt, 5, (90, 60, 44))
    # sweat drop of pure innocence
    drop = [(648, 300), (676, 356), (620, 356)]
    poly(drop, CYAN)
    ellipse(648, 356, 28, 30, CYAN)
    ellipse_ring(648, 356, 28, 30, 5, (40, 110, 160))
    ellipse(638, 348, 8, 12, WHITE)
    # the guilty paw, still planted on ENTER
    paw(694, 876, 84, 60, beans=False)
    for dx in (-44, 0, 44):
        capsule(700 + dx, 842, 700 + dx, 872, 6, INK)


def bubble():
    ellipse(238, 122, 222, 94, WHITE)
    ellipse_ring(238, 122, 222, 94, 9, INK)
    tail = [(300, 196), (368, 268), (252, 210)]
    poly(tail, WHITE)
    capsule(300, 196, 368, 268, 5, INK)
    capsule(368, 268, 252, 210, 5, INK)
    text_c(238, 70, "WHO, ME?", 7.3, INK, bold=1.8)
    text_c(238, 140, "NEVER.", 6.0, RED, bold=1.4)


def flying():
    keycap(880, 612, "Q", -18, GOLD)
    keycap(958, 700, "!", 22, CYAN)
    keycap(792, 560, "Z", 14, (255, 190, 205))
    for x0, y0, x1, y1 in ((812, 640, 852, 622), (896, 668, 930, 660),
                           (752, 596, 786, 584)):
        capsule(x0, y0, x1, y1, 6, GOLD)


def downscale():
    out = bytearray(W * W * 3)
    for y in range(W):
        r0 = (2 * y) * S * 3
        r1 = (2 * y + 1) * S * 3
        o = y * W * 3
        for x in range(W):
            i0 = r0 + 6 * x
            i1 = r1 + 6 * x
            j = o + 3 * x
            out[j] = (buf[i0] + buf[i0 + 3] + buf[i1] + buf[i1 + 3]) >> 2
            out[j + 1] = (buf[i0 + 1] + buf[i0 + 4] + buf[i1 + 1]
                          + buf[i1 + 4]) >> 2
            out[j + 2] = (buf[i0 + 2] + buf[i0 + 5] + buf[i1 + 2]
                          + buf[i1 + 5]) >> 2
    return bytes(out)


def write_png(path, raw):
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    scan = b"".join(b"\x00" + raw[y * W * 3:(y + 1) * W * 3]
                    for y in range(W))
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, W, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(scan, 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    background()
    monitor()
    keyboard()
    cat()
    bubble()
    flying()
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "entry.png")
    size = write_png(path, downscale())
    print(f"wrote {path} {W}x{W} {size} bytes")


if __name__ == "__main__":
    main()
