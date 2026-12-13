"""Sea-glass apartment kit. Author in Blender Z-up, export one shared GLB."""

import sys
import bpy
from pathlib import Path
from math import cos, sin, pi, tau

sys.path.insert(0, str(Path(__file__).resolve().parent))
from geometry import (
    reset,
    group,
    begin,
    at,
    end,
    box,
    ball,
    disc,
    cyl,
    rod,
    export,
    save,
    cream,
    white,
    teal,
    gold,
    coral,
    wood,
    oak,
    dark,
    mint,
    green,
    rose,
    lime,
)

pine = "dab081"
honey = "e5b477"
ink = "32565b"
sea = "53b5af"


def flowerpot(x, y, z, s):
    cyl(x, y, z + 0.19 * s, 0.18 * s, 0.38 * s, "d96e53", 14, 0.25 * s)
    cyl(x, y, z + 0.36 * s, 0.27 * s, 0.09 * s, "fbad76", 14)
    cyl(x, y, z + 0.412 * s, 0.225 * s, 0.015 * s, oak, 14)
    for i in range(9):
        a = i * 2.4
        h = (0.48 + 0.29 * (i % 3)) * s
        tip = (x + 0.31 * s * cos(a), y + 0.31 * s * sin(a), z + 0.4 * s + h * 0.83)
        rod((x, y, z + 0.39 * s), tip, 0.022 * s, green)
        ball(
            *tip,
            0.135 * s,
            0.095 * s,
            h * 0.36,
            [green, "5aaa7d", lime][i % 3],
            10,
            (0, 0.67, a),
        )


def landscape(x, y, z, w, h):
    box(x, y, z, w, 0.11, h, wood, 0.04)
    box(x, y - 0.07, z, w - 0.12, 0.035, h - 0.12, cream)
    box(x, y - 0.095, z, w - 0.26, 0.025, h - 0.25, "97dede")
    disc(x + w * 0.15, y - 0.119, z + 0.1 * h, 0.135 * h, 0.02, "ffd571", 24)
    for dx, dz in ((-0.21, 0.13), (0.016, 0.21)):
        ball(x + dx * w, y - 0.14, z + dz * h, 0.092 * w, 0.024, 0.039 * h, white)
    for dx in (-0.15, 0.153):
        ball(x + w * dx, y - 0.13, z - 0.109 * h, 0.23 * w, 0.03, 0.136 * h, sea)
    box(x, y - 0.156, z - 0.2 * h, w - 0.26, 0.02, h * 0.18, "539ab6")


def wall(name, x, y, angle, w):
    begin(name)
    at((x, y, 0), (0, 0, angle))
    box(0, 0.1, 1.65, w, 0.2, 3.3, "fff1d7", 0.04)
    for i in range(int(w * 2)):
        box(-w / 2 + 0.25 + i * 0.5, -0.022, 0.49, 0.497, 0.06, 0.98, "8ac9b4", 0.014)
    for height, d, c in ((0.1, 0.2, teal), (1.01, 0.1, white), (3.28, 0.14, wood)):
        box(0, -0.05, height, w + 0.1, 0.16, d, c, 0.025)
    for side in (-1, 1):
        box(side * (w / 2 - 0.07), -0.06, 1.67, 0.16, 0.18, 3.27, pine, 0.02)
    if name == "Back":
        # Sea view, muntins and drawn curtains
        landscape(-0.9, -0.04, 2.08, 3.35, 1.96)
        for xx in (-2.49, -1.44, -0.36, 0.69):
            box(xx, -0.24, 2.12, 0.085, 0.11, 1.83, white, 0.018)
        box(-0.9, -0.24, 2.11, 3.24, 0.105, 0.08, white, 0.02)
        box(-0.9, -0.22, 1.15, 3.68, 0.43, 0.12, pine, 0.04)
        rod((-2.98, -0.3, 3.09), (1.18, -0.3, 3.09), 0.042, oak)
        for side in (-1, 1):
            for i in range(5):
                box(
                    -0.9 + side * (1.53 + i * 0.104),
                    -0.31 + 0.038 * (i % 2),
                    2.18,
                    0.16,
                    0.15,
                    1.84,
                    ["ff9f77", "ee8568"][i % 2],
                    0.075,
                    (0, 0.053 * side, 0),
                )
            box(-0.9 + side * 1.75, -0.375, 1.9, 0.56, 0.12, 0.125, gold, 0.033)
        for i in range(7):
            box(
                -0.9 + (i - 3) * 0.43,
                -0.295,
                2.972,
                0.465,
                0.16,
                0.31,
                coral if i % 2 == 0 else cream,
                0.07,
            )
        disc(1.93, -0.12, 2.41, 0.48, 0.2, teal, 32)
        disc(1.93, -0.23, 2.41, 0.409, 0.05, white, 32)
        for i in range(12):
            disc(
                1.93 + 0.332 * cos(i * pi / 6),
                -0.272,
                2.41 + 0.332 * sin(i * pi / 6),
                0.025,
                0.02,
                wood,
            )
        for dx, dz in ((0.2, 0.12), (-0.115, 0.22)):
            rod((1.93, -0.3, 2.41), (1.93 + dx, -0.3, 2.41 + dz), 0.028, dark)
        disc(1.93, -0.31, 2.41, 0.056, 0.04, coral)
        landscape(-4, -0.06, 2.11, 1.1, 1.4)
        landscape(3.68, -0.06, 2.13, 1.5, 1.35)
    else:
        landscape(-1.9, -0.02, 2.24, 2.05, 1.34)
        for i in range(3):
            landscape(0.48 + i * 1.08, -0.03, 2.13 + 0.14 * (i % 2), 0.9, 1.08)
    end()


def legs(x, y, h):
    for a in (x, -x):
        for b in (y, -y):
            cyl(a, b, h / 2, 0.068, h, oak, 8, 0.09)


def build():
    reset()
    group("Harbor Loft")
    begin("Floor")
    box(0, 0, -0.21, 10.45, 8.45, 0.38, oak, 0.14)
    for j in range(16):
        offsets = [-5, -3.75, -1.25, 1.25, 3.75, 5] if j % 2 else [-5, -2.5, 0, 2.5, 5]
        for i, (a, b) in enumerate(zip(offsets, offsets[1:])):
            box(
                (a + b) * 0.5,
                j * 0.5 - 3.75,
                -0.038,
                b - a - 0.008,
                0.492,
                0.076,
                ["eec995", "f8d5a6", "f3cc9f", "f8d2a2", "eac599"][(i + j * 2) % 5],
                0.009,
            )
    for d, c in ((2.44, sea), (2.32, cream), (2.23, "7fcac3"), (1.94, "97d8cc")):
        cyl(-0.85, 0.26, 0.01 + (2.45 - d) * 0.025, d, 0.012, c, 64)
    for i in range(32):
        a = i * tau / 32
        ball(
            -0.85 + 2.08 * cos(a),
            0.26 + 2.08 * sin(a),
            0.026,
            0.048,
            0.09,
            0.008,
            white,
            8,
            (0, 0, a),
        )
    box(0, -3.34, 0.024, 2.38, 0.96, 0.05, teal, 0.04)
    for i in range(7):
        box((i - 3) * 0.32, -3.34, 0.055, 0.16, 0.8, 0.01, "64b4a8", 0.004)
    for i in (-1, 1):
        rod((i * 0.2, -3.34, 0.07), (0, -3.54, 0.07), 0.035, cream)
    end()
    wall("Back", 0, 4, 0, 10.2)
    wall("West", -5, 0, pi / 2, 8.15)
    wall("East", 5, 0, -pi / 2, 8.15)

    begin("sofa")
    legs(1.05, 0.33, 0.25)
    box(0, 0, 0.39, 2.52, 1.15, 0.43, "b45a41", 0.14)
    box(0, 0.403, 0.79, 2.5, 0.395, 1.04, "e97f59", 0.18)
    for s in (-1, 1):
        box(1.117 * s, -0.035, 0.62, 0.31, 1.14, 0.7, coral, 0.14)
        box(0.48 * s, -0.163, 0.61, 0.96, 0.797, 0.25, "ffa17b", 0.115)
        box(0.48 * s, 0.21, 1, 0.98, 0.31, 0.65, "f78f65", 0.133, (-0.12, 0, 0))
        box(
            0.724 * s,
            -0.02,
            1,
            0.51,
            0.245,
            0.49,
            gold if s == 1 else cream,
            0.107,
            (-0.2, 0.24 * s, 0),
        )
    end()
    begin("table")
    legs(0.68, 0.312, 0.54)
    box(0, 0, 0.56, 1.69, 0.93, 0.15, honey, 0.074)
    box(0, 0, 0.64, 1.62, 0.89, 0.045, "f2c897", 0.02)
    box(-0.33, 0.073, 0.697, 0.52, 0.364, 0.063, teal, 0.02, (0, 0, 0.22))
    box(-0.33, 0.073, 0.742, 0.45, 0.32, 0.034, cream, 0.013, (0, 0, 0.22))
    cyl(0.362, -0.063, 0.687, 0.235, 0.035, white, 24)
    cyl(0.362, -0.063, 0.79, 0.124, 0.18, coral, 16, 0.149)
    cyl(0.362, -0.063, 0.885, 0.126, 0.012, oak, 20)
    ball(0.513, -0.063, 0.794, 0.08, 0.04, 0.062, coral)
    end()
    begin("bed")
    legs(0.72, 1, 0.32)
    box(0, 0, 0.34, 1.85, 2.4, 0.35, pine, 0.1)
    box(0, 1.09, 0.77, 1.87, 0.18, 1.24, wood, 0.08)
    box(0, 0, 0.63, 1.79, 2.29, 0.31, white, 0.14)
    box(0, 0.642, 0.834, 1.44, 0.61, 0.243, cream, 0.12)
    box(0, -0.389, 0.788, 1.848, 1.647, 0.225, "499599", 0.101)
    for j in range(5):
        box(0, -1 + j * 0.286, 0.901, 1.738, 0.13, 0.022, "7ac3bf", 0.009)
    box(0, 0.264, 0.905, 1.838, 0.332, 0.149, "9bd8d1", 0.073)
    end()
    begin("shelf")
    box(0, 0.249, 1.055, 1.66, 0.12, 2.11, oak, 0.034)
    for x in (-0.808, 0.808):
        box(x, 0, 1.061, 0.14, 0.659, 2.122, wood, 0.035)
    for i in range(4):
        z = 0.14 + i * 0.649
        box(0, 0, z, 1.775, 0.698, 0.128, pine, 0.032)
        if i < 3:
            for j in range(9):
                h = 0.29 + ((i * 7 + j) % 4) * 0.06
                box(
                    -0.639 + j * 0.159,
                    -0.033,
                    z + 0.068 + h / 2,
                    0.143,
                    0.382,
                    h,
                    [coral, gold, mint, white, sea, rose][(i * 4 + j) % 6],
                    0.015,
                )
                box(-0.639 + j * 0.159, -0.233, z + 0.17, 0.143, 0.02, 0.035, cream)
    flowerpot(0.388, 0, 2.152, 0.537)
    end()
    begin("plant")
    flowerpot(0, 0, 0, 1.07)
    end()
    begin("lamp")
    cyl(0, 0, 0.073, 0.318, 0.145, wood, 24)
    cyl(0, 0, 1.02, 0.051, 1.94, oak)
    cyl(0, 0, 1.795, 0.399, 0.521, "ffbd53", 20, 0.232)
    cyl(0, 0, 1.554, 0.395, 0.058, cream, 20)
    ball(0, 0, 2.1, 0.088, 0.088, 0.088, wood)
    end()
    begin("desk")
    legs(0.77, 0.326, 0.84)
    box(0, 0, 0.825, 1.874, 0.947, 0.149, pine, 0.07)
    box(0, 0.206, 1.263, 0.935, 0.176, 0.589, ink, 0.071)
    box(0, 0.108, 1.263, 0.852, 0.028, 0.501, "77cdc4", 0.014)
    box(0, 0.206, 0.95, 0.247, 0.135, 0.231, dark, 0.023)
    box(0, -0.2, 0.94, 0.729, 0.271, 0.065, cream, 0.022)
    flowerpot(-0.671, 0.05, 0.899, 0.373)
    end()
    begin("pouf")
    cyl(0, 0, 0.25, 0.498, 0.474, "dc8837", 20, 0.526)
    cyl(0, 0, 0.44, 0.531, 0.056, cream, 20)
    ball(0, 0, 0.48, 0.534, 0.534, 0.123, gold, 20)
    end()
    begin("board")
    box(0, 0, 0.09, 0.52, 1.05, 0.14, ink, 0.067)
    box(0, 0, 0.153, 0.547, 1.098, 0.066, sea, 0.032)
    for sign in (-1, 1):
        box(0, 0.44 * sign, 0.175, 0.532, 0.112, 0.044, gold, 0.021)
        box(0, 0.185 * sign, 0.193, 0.428, 0.272, 0.035, dark, 0.016)
        box(
            0,
            0.544 * sign,
            0.106,
            0.328,
            0.038,
            0.043,
            white if sign < 0 else coral,
            0.018,
        )
        for side in (-1, 1):
            box(side * 0.265, sign * 0.288, 0.072, 0.105, 0.267, 0.074, "77ffff", 0.032)
    end()
    export("interior", "harbor")
    for obj in bpy.context.scene.objects:
        loc = {
            "sofa": (-1, 2.5),
            "table": (-1, 0.5),
            "desk": (3.5, -1.5),
            "bed": (3.5, 2),
            "lamp": (1, 2.5),
            "shelf": (-4, 2.5),
            "plant": (-3.5, -2),
            "pouf": (1, -0.5),
            "board": (0, -3.25),
        }.get(obj.name)
        if loc:
            obj.location = (loc[0], loc[1], 0)
        if obj.name == "shelf":
            obj.rotation_euler.z = pi / 2
    save("harbor_loft", 13)


if __name__ == "__main__":
    build()
