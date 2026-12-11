#!/usr/bin/env python3
"""One Image: The Fridge at 3 A.M.

A pure-standard-library cartoon renderer. It paints one 1024x1024 PNG:
inside an open fridge at 3 a.m. the milk stands guard with a flashlight,
the egg, pickle and carrot play cards around a cheese-wheel table, and
the cake glares at a strawberry wearing its missing frosting.

No third-party packages: shapes are rasterised into a 2x supersampled
buffer, box-downsampled, and encoded as PNG with zlib/struct only.
"""
import math
import os
import struct
import zlib

SS = 2                      # supersampling factor
SIZE = 1024
W = H = SIZE * SS
PIX = bytearray(W * H * 3)

INK = (24, 30, 52)          # cartoon outline
WHITE = (255, 255, 255)


# ---------------------------------------------------------------- raster core
def span(y, x0, x1, rgb):
    """Fill one horizontal run of supersampled pixels."""
    if y < 0 or y >= H:
        return
    x0 = max(0, int(round(x0)))
    x1 = min(W - 1, int(round(x1)))
    if x1 < x0:
        return
    base = y * W * 3
    PIX[base + x0 * 3: base + (x1 + 1) * 3] = bytes(rgb) * (x1 - x0 + 1)


def rect(x, y, w, h, rgb):
    for yy in range(int(y * SS), int((y + h) * SS)):
        span(yy, x * SS, (x + w) * SS - 1, rgb)


def rrect(x, y, w, h, r, rgb):
    """Rounded rectangle, row by row."""
    for yy in range(int(y * SS), int((y + h) * SS)):
        py = yy / SS
        dy = max(y + r - py, py - (y + h - r), 0.0)
        inset = r - math.sqrt(max(r * r - dy * dy, 0.0)) if dy else 0.0
        span(yy, (x + inset) * SS, (x + w - inset) * SS, rgb)


def ellipse(cx, cy, rx, ry, rgb):
    for yy in range(int((cy - ry) * SS), int((cy + ry) * SS) + 1):
        t = (yy / SS - cy) / ry
        if abs(t) >= 1.0:
            continue
        dx = rx * math.sqrt(1.0 - t * t)
        span(yy, (cx - dx) * SS, (cx + dx) * SS, rgb)


def poly(points, rgb):
    """Scanline polygon fill (even-odd)."""
    ys = [p[1] for p in points]
    for yy in range(int(min(ys) * SS), int(max(ys) * SS) + 1):
        y = yy / SS
        hits = []
        for i, (x1, y1) in enumerate(points):
            x2, y2 = points[(i + 1) % len(points)]
            if (y1 <= y < y2) or (y2 <= y < y1):
                hits.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
        hits.sort()
        for i in range(0, len(hits) - 1, 2):
            span(yy, hits[i] * SS, hits[i + 1] * SS, rgb)


def line(x1, y1, x2, y2, width, rgb):
    """Thick round-capped segment stamped along its length."""
    dist = math.hypot(x2 - x1, y2 - y1)
    steps = max(1, int(dist / max(width * 0.35, 1.0)))
    for i in range(steps + 1):
        t = i / steps
        ellipse(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t,
                width / 2, width / 2, rgb)


def arc(cx, cy, rx, ry, a0, a1, width, rgb):
    """Elliptical arc between two angles in degrees (0 = east, CW)."""
    steps = max(8, int(abs(a1 - a0) / 4))
    prev = None
    for i in range(steps + 1):
        a = math.radians(a0 + (a1 - a0) * i / steps)
        p = (cx + rx * math.cos(a), cy + ry * math.sin(a))
        if prev:
            line(prev[0], prev[1], p[0], p[1], width, rgb)
        prev = p


# ------------------------------------------------------- outlined cartoon bits
def o_ellipse(cx, cy, rx, ry, rgb, ow=5):
    ellipse(cx, cy, rx + ow, ry + ow, INK)
    ellipse(cx, cy, rx, ry, rgb)


def o_rrect(x, y, w, h, r, rgb, ow=5):
    rrect(x - ow, y - ow, w + 2 * ow, h + 2 * ow, r + ow, INK)
    rrect(x, y, w, h, r, rgb)


def o_poly(points, rgb, ow=5):
    cx = sum(p[0] for p in points) / len(points)
    cy = sum(p[1] for p in points) / len(points)
    grown = []
    for x, y in points:
        d = math.hypot(x - cx, y - cy) or 1.0
        grown.append((x + (x - cx) / d * ow, y + (y - cy) / d * ow))
    poly(grown, INK)
    poly(points, rgb)


def eye(cx, cy, r=11, look=(4, 0), lid=0.0):
    ellipse(cx, cy, r + 3, r * 1.18 + 3, INK)
    ellipse(cx, cy, r, r * 1.18, WHITE)
    ellipse(cx + look[0], cy + look[1], r * 0.46, r * 0.46, INK)
    ellipse(cx + look[0] - 2, cy + look[1] - 3, r * 0.16, r * 0.16, WHITE)
    if lid:  # sleepy upper lid
        rect(cx - r - 3, cy - r * 1.18 - 3, 2 * r + 6, lid, INK)


def closed_eye(cx, cy, r=11):
    arc(cx, cy - 4, r, r * 0.8, 15, 165, 5, INK)


def smile(cx, cy, r=14, flip=False):
    if flip:
        arc(cx, cy + r * 0.7, r, r * 0.75, 195, 345, 5, INK)
    else:
        arc(cx, cy - r * 0.4, r, r * 0.75, 20, 160, 5, INK)


def arm(x1, y1, x2, y2, rgb, width=11):
    line(x1, y1, x2, y2, width + 7, INK)
    line(x1, y1, x2, y2, width, rgb)
    o_ellipse(x2, y2, width * 0.62, width * 0.62, rgb, 3)


def sparkle(cx, cy, r, rgb=(255, 240, 170)):
    poly([(cx, cy - r), (cx + r * 0.28, cy - r * 0.28), (cx + r, cy),
          (cx + r * 0.28, cy + r * 0.28), (cx, cy + r),
          (cx - r * 0.28, cy + r * 0.28), (cx - r, cy),
          (cx - r * 0.28, cy - r * 0.28)], rgb)


def card(cx, cy, angle, pip):
    """One playing card rotated by angle degrees, one big pip."""
    a = math.radians(angle)
    pts = []
    for dx, dy in ((-21, -30), (21, -30), (21, 30), (-21, 30)):
        pts.append((cx + dx * math.cos(a) - dy * math.sin(a),
                    cy + dx * math.sin(a) + dy * math.cos(a)))
    o_poly(pts, WHITE, 4)
    ellipse(cx, cy, 8, 8, pip)


def chip_stack(cx, cy, colours, n=4):
    for i in range(n):
        y = cy - i * 9
        ellipse(cx, y, 24, 9, INK)
        ellipse(cx, y - 3, 22, 8, colours[i % len(colours)])
        ellipse(cx, y - 3, 9, 3.5, WHITE)


# ------------------------------------------------------------------- the room
def paint_room():
    for y in range(SIZE):                       # night wall gradient
        t = y / SIZE
        rect(0, y, SIZE, 1, (int(9 + 16 * t), int(13 + 20 * t),
                             int(36 + 34 * t)))
    rect(0, 918, SIZE, 106, (26, 30, 58))       # floor
    line(0, 918, SIZE, 918, 5, (52, 60, 98))
    for x in range(40, SIZE, 150):              # floor boards
        line(x, 1024, x + 70, 920, 4, (38, 44, 78))
    # cold light spilling from the fridge onto the floor
    poly([(300, 918), (700, 918), (830, 1024), (190, 1024)], (58, 92, 128))
    poly([(350, 918), (660, 918), (740, 1024), (280, 1024)], (84, 128, 164))
    # wall clock: hands at 3:00 sharp
    o_ellipse(128, 128, 78, 78, (238, 232, 212), 6)
    ellipse(128, 128, 66, 66, (252, 250, 242))
    for k in range(12):
        a = math.radians(k * 30)
        r0 = 52 if k % 3 else 46
        line(128 + r0 * math.sin(a), 128 - r0 * math.cos(a),
             128 + 60 * math.sin(a), 128 - 60 * math.cos(a), 5, INK)
    line(128, 128, 128, 76, 8, (214, 52, 64))   # minute hand on 12
    line(128, 128, 168, 128, 12, INK)           # hour hand on 3: 3 a.m.
    ellipse(128, 128, 8, 8, INK)
def paint_window():
    """Moon window on the left wall, painted over the fridge halo."""
    o_rrect(40, 300, 140, 190, 10, (18, 28, 66), 6)
    line(110, 304, 110, 486, 7, INK)
    line(44, 395, 176, 395, 7, INK)
    ellipse(76, 348, 22, 22, (250, 238, 180))
    ellipse(88, 340, 19, 19, (18, 28, 66))      # crescent bite
    for sx, sy in ((146, 336), (150, 440), (72, 446)):
        sparkle(sx, sy, 8, (210, 224, 255))


# ------------------------------------------------------------------ the fridge
def paint_fridge_shell():
    # halo of cold light behind the cabinet
    for rx, ry, c in ((452, 500, (30, 52, 92)), (424, 472, (44, 74, 118)),
                      (398, 446, (62, 100, 146))):
        ellipse(508, 512, rx, ry, c)
    # cabinet + interior
    o_rrect(226, 66, 548, 862, 26, (196, 222, 238), 7)
    rrect(258, 98, 484, 798, 18, (224, 242, 250))
    # interior glow rings around the bulb
    for r, c in ((238, (233, 248, 252)), (176, (241, 252, 253)),
                 (118, (248, 254, 254))):
        ellipse(500, 330, r, r * 0.8, c)
    # bulb + rays
    for ang in (-55, -28, 0, 28, 55):
        a = math.radians(90 + ang)
        line(500 + 40 * math.cos(a), 128 + 40 * math.sin(a),
             500 + 74 * math.cos(a), 128 + 74 * math.sin(a), 7,
             (250, 214, 110))
    o_ellipse(500, 128, 27, 27, (255, 238, 170), 5)
    ellipse(491, 119, 9, 9, WHITE)
    # shelves
    for sy in (336, 606, 838):
        rect(258, sy, 484, 15, (164, 200, 222))
        line(258, sy + 15, 742, sy + 15, 5, INK)
    # crisper drawer at the bottom
    rrect(282, 862, 436, 22, 8, (188, 216, 234))
    # open door, swung toward the viewer on the right
    o_poly([(774, 96), (946, 168), (946, 862), (774, 924)],
           (178, 210, 232), 7)
    poly([(798, 166), (920, 222), (920, 812), (798, 862)], (214, 238, 248))
    line(774, 96, 774, 924, 8, INK)
    # door handle
    line(928, 430, 928, 590, 13, INK)
    line(928, 430, 928, 590, 7, (150, 178, 200))


def door_jar(cx, cy, body, lid_c, look=(-4, 0)):
    """A jar on the door shelf, peeking at the poker game."""
    o_rrect(cx - 27, cy - 34, 54, 74, 12, body, 5)
    rrect(cx - 29, cy - 48, 58, 20, 6, lid_c)
    eye(cx - 12, cy - 2, 8, look)
    eye(cx + 13, cy - 2, 8, look)
    smile(cx, cy + 16, 9)


def paint_door():
    for sy in (330, 548, 764):                  # door shelf rails
        poly([(800, sy), (918, sy - 42), (918, sy - 26), (800, sy + 16)],
             (164, 200, 222))
    door_jar(862, 262, (244, 166, 64), (204, 58, 64))     # marmalade
    door_jar(862, 480, (196, 52, 70), (250, 214, 110))    # jam
    door_jar(862, 696, (110, 190, 90), (70, 130, 200))    # pickles jar


# ------------------------------------------------------------------ top shelf
def paint_top_shelf():
    # sleeping yoghurt cups, oblivious
    for cx, c in ((640, (250, 176, 196)), (706, (170, 210, 250))):
        o_poly([(cx - 30, 276), (cx + 30, 276), (cx + 23, 336),
                (cx - 23, 336)], c, 5)
        rect(cx - 32, 262, 64, 17, WHITE)
        closed_eye(cx - 12, 302, 9)
        closed_eye(cx + 13, 302, 9)
        ellipse(cx, 318, 6, 4, INK)
    sparkle(700, 238, 12)
    # MILK, standing guard: cap, badge stripe, flashlight
    mx, my = 372, 336                            # feet on the shelf
    arm(mx - 52, my - 92, mx - 88, my - 52, WHITE)         # left arm akimbo
    o_rrect(mx - 56, my - 158, 112, 158, 10, WHITE, 6)     # carton body
    o_poly([(mx - 56, my - 158), (mx, my - 208), (mx + 56, my - 158)],
           (84, 144, 222), 6)                               # gable top
    rect(mx - 56, my - 104, 112, 40, (84, 144, 222))       # label stripe
    ellipse(mx, my - 84, 17, 17, (255, 238, 170))          # badge
    sparkle(mx, my - 84, 11, (240, 170, 40))
    eye(mx - 24, my - 128, 12, (5, 1))
    eye(mx + 24, my - 128, 12, (5, 1))
    line(mx - 38, my - 150, mx - 12, my - 142, 7, INK)     # stern brows
    line(mx + 38, my - 150, mx + 12, my - 142, 7, INK)
    line(mx - 13, my - 116, mx + 13, my - 116, 6, INK)     # flat mouth
    # guard cap brim
    poly([(mx - 58, my - 166), (mx + 58, my - 166), (mx + 76, my - 150),
          (mx - 58, my - 150)], (40, 84, 160))
    # flashlight arm + beam toward the door (who goes there?)
    poly([(mx + 128, my - 118), (742, my - 196), (742, my - 30)],
         (252, 240, 186))
    poly([(mx + 128, my - 104), (742, my - 164), (742, my - 58)],
         (253, 247, 210))
    arm(mx + 52, my - 96, mx + 104, my - 104, WHITE)
    o_poly([(mx + 98, my - 122), (mx + 136, my - 128), (mx + 136, my - 84),
            (mx + 98, my - 88)], (250, 190, 60), 5)        # torch body
    ellipse(mx + 136, my - 106, 8, 22, (255, 250, 214))
    # guard boots
    o_rrect(mx - 52, my - 6, 42, 14, 6, INK, 3)
    o_rrect(mx + 12, my - 6, 42, 14, 6, INK, 3)


# ----------------------------------------------------------------- poker shelf
def paint_poker():
    # the dealer: a tall pickle in a green visor, behind the table
    px, py = 500, 606
    o_ellipse(px, py - 150, 44, 108, (86, 168, 74), 6)
    for bx, by in ((-22, -210), (16, -188), (-14, -140), (24, -112),
                   (-26, -84)):
        ellipse(px + bx, py + by, 7, 10, (64, 140, 58))
    ellipse(px, py - 246, 46, 15, (40, 110, 52))            # visor
    poly([(px - 46, py - 246), (px + 46, py - 246), (px + 70, py - 232),
          (px - 46, py - 232)], (52, 140, 66))
    eye(px - 18, py - 216, 11, (0, 4))
    eye(px + 18, py - 216, 11, (0, 4))
    smile(px, py - 192, 15)
    arm(px - 42, py - 130, px - 92, py - 84, (86, 168, 74))
    arm(px + 42, py - 130, px + 96, py - 92, (86, 168, 74))
    card(px + 104, py - 96, 18, (214, 52, 64))

    # EGG, left: nervous, sweating, clutching its cards
    ex, ey = 336, 606
    o_ellipse(ex, ey - 86, 56, 86, (252, 244, 226), 6)
    eye(ex - 20, ey - 116, 12, (5, 2))
    eye(ex + 20, ey - 116, 12, (5, 2))
    arc(ex, ey - 74, 13, 9, 200, 340, 5, INK)               # wobbly mouth
    o_poly([(ex + 66, ey - 150), (ex + 78, ey - 124), (ex + 54, ey - 124)],
           (120, 196, 240), 4)                              # sweat drop
    ellipse(ex + 66, ey - 122, 11, 9, (120, 196, 240))
    arm(ex + 48, ey - 84, ex + 92, ey - 64, (252, 244, 226))
    card(ex + 104, ey - 70, -16, INK)
    card(ex + 124, ey - 58, 10, (214, 52, 64))
    o_rrect(ex - 44, ey - 4, 36, 13, 6, (214, 52, 64), 3)   # shoes
    o_rrect(ex + 10, ey - 4, 36, 13, 6, (214, 52, 64), 3)

    # CARROT, right: smug, winning, leaning back
    cx, cy = 664, 606
    o_poly([(cx - 42, cy - 200), (cx + 42, cy - 200), (cx + 6, cy - 6),
            (cx - 10, cy - 6)], (242, 122, 42), 6)
    for ly, lw in ((-168, 30), (-132, 24), (-96, 17)):      # carrot rings
        line(cx - lw, cy + ly, cx + lw - 6, cy + ly + 6, 6, (206, 92, 30))
    for dx in (-30, 0, 30):                                 # leafy top
        line(cx, cy - 198, cx + dx, cy - 252, 14, INK)
        line(cx, cy - 198, cx + dx, cy - 252, 9, (70, 170, 82))
    eye(cx - 17, cy - 172, 11, (-4, 2))
    eye(cx + 17, cy - 172, 11, (-4, 2))
    arc(cx + 4, cy - 146, 16, 11, 15, 140, 6, INK)          # smirk
    arm(cx - 38, cy - 128, cx - 86, cy - 96, (242, 122, 42))
    card(cx - 96, cy - 100, 14, INK)
    card(cx - 112, cy - 84, -12, (214, 52, 64))

    # cheese-wheel table in front of them all
    rect(478, 556, 44, 50, (214, 152, 40))                  # pedestal
    o_ellipse(500, 548, 168, 52, (246, 192, 62), 6)
    ellipse(500, 540, 150, 42, (252, 208, 92))
    for hx, hy, hr in ((420, 532, 15), (576, 552, 12), (512, 562, 10),
                       (462, 560, 8)):
        ellipse(hx, hy, hr, hr * 0.55, (232, 172, 54))
    # the pot: chip stacks + loose cards on the felt of cheese
    chip_stack(452, 548, [(214, 52, 64), WHITE], 5)
    chip_stack(548, 552, [(64, 110, 220), WHITE], 6)
    chip_stack(500, 528, [(70, 170, 82), (250, 214, 110)], 4)
    card(500, 562, -8, (214, 52, 64))
    card(414, 560, 22, INK)
    card(588, 560, -20, INK)
    sparkle(500, 486, 16)
    sparkle(404, 500, 11)
    sparkle(600, 496, 11)


# ------------------------------------------------------------------ cake shelf
def paint_cake():
    # THE CAKE, one slice gone, pretending nothing happened
    kx, ky = 452, 838
    o_rrect(kx - 150, ky - 128, 300, 128, 14, (250, 196, 212), 6)
    rect(kx - 150, ky - 128, 300, 40, (255, 242, 246))      # frosting top
    for dx in range(-132, 140, 44):                         # frosting drips
        ellipse(kx + dx, ky - 88, 15, 13, (255, 242, 246))
    rect(kx - 150, ky - 58, 300, 17, (244, 150, 180))       # jam layer
    # the missing slice: interior-coloured wedge + crumb trail
    poly([(kx + 150, ky - 128), (kx + 150, ky), (kx + 44, ky)],
         (255, 231, 192))
    poly([(kx + 150, ky - 58), (kx + 150, ky - 41), (kx + 92, ky - 41)],
         (244, 150, 180))
    line(kx + 150, ky - 128, kx + 44, ky, 6, INK)
    for i, (dx, dy, r) in enumerate(((168, -16, 9), (196, -8, 7),
                                     (222, -14, 6), (246, -6, 5))):
        ellipse(kx + dx, ky + dy, r, r * 0.7, (244, 196, 150))
    # cherries, one conspicuously alone
    for dx in (-108, -36, 36):
        line(kx + dx, ky - 140, kx + dx + 10, ky - 164, 5, (90, 60, 40))
        o_ellipse(kx + dx, ky - 134, 17, 17, (214, 40, 62), 4)
        ellipse(kx + dx - 6, ky - 140, 5, 5, WHITE)
    # innocent side-glance toward the culprit
    eye(kx - 62, ky - 74, 13, (6, 0))
    eye(kx - 16, ky - 74, 13, (6, 0))
    arc(kx - 39, ky - 40, 12, 8, 25, 155, 5, INK)           # tiny whistle
    ellipse(kx - 96, ky - 52, 15, 9, (248, 160, 186))       # blush
    arm(kx - 150, ky - 66, kx - 192, ky - 30, (250, 196, 212))
    # THE STRAWBERRY, wearing the missing frosting as a moustache
    sx, sy = 712, 838
    o_poly([(sx - 40, sy - 92), (sx + 40, sy - 92), (sx + 26, sy - 34),
            (sx, sy - 4), (sx - 26, sy - 34)], (228, 52, 74), 6)
    for dx, dy in ((-20, -66), (14, -72), (-4, -44), (22, -40), (-24, -36)):
        ellipse(sx + dx, sy + dy, 4, 6, (255, 220, 190))
    for dx in (-24, 0, 24):                                 # leafy hair
        o_poly([(sx + dx - 13, sy - 90), (sx + dx + 13, sy - 90),
                (sx + dx, sy - 118)], (70, 170, 82), 4)
    eye(sx - 15, sy - 78, 9, (-4, 0))
    eye(sx + 15, sy - 78, 9, (-4, 0))
    ellipse(sx, sy - 52, 30, 13, (255, 242, 246))           # frosting 'tache
    ellipse(sx - 26, sy - 44, 12, 9, (255, 242, 246))
    ellipse(sx + 26, sy - 44, 12, 9, (255, 242, 246))
    arm(sx - 36, sy - 58, sx - 66, sy - 84, (228, 52, 74))  # hands up!
    arm(sx + 36, sy - 58, sx + 64, sy - 86, (228, 52, 74))



# ------------------------------------------------------------------------ save
def save_png(path):
    """Box-downsample the supersampled buffer and write a PNG."""
    out = bytearray(SIZE * SIZE * 3)
    row = W * 3
    for y in range(SIZE):
        top = (y * SS) * row
        for x in range(SIZE):
            i = top + x * SS * 3
            j = i + row
            o = (y * SIZE + x) * 3
            out[o] = (PIX[i] + PIX[i + 3] + PIX[j] + PIX[j + 3]) >> 2
            out[o + 1] = (PIX[i + 1] + PIX[i + 4] + PIX[j + 1] + PIX[j + 4]) >> 2
            out[o + 2] = (PIX[i + 2] + PIX[i + 5] + PIX[j + 2] + PIX[j + 5]) >> 2
    stride = SIZE * 3
    raw = b"".join(b"\x00" + bytes(out[y * stride:(y + 1) * stride])
                   for y in range(SIZE))

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)
    return len(png)


def main():
    paint_room()
    paint_fridge_shell()
    paint_window()
    paint_top_shelf()
    paint_poker()
    paint_cake()
    paint_door()            # door last: it swings in front of the shelves
    dest = "/output/entry.png" if os.path.isdir("/output") else "entry.png"
    size = save_png(dest)
    print(f"wrote {dest}: {SIZE}x{SIZE}, {size} bytes")


if __name__ == "__main__":
    main()
