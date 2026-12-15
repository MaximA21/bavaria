"""Flat label shapes for the four icon subjects (768x768, Pillow).

Each subject returns (labels uint8 HxW, parts) where parts maps label -> dict with
  name, col (flat base colour), ramp (dark->light pure colours for Van Gogh), dir (direction mode).
dir: "flow" (strokes circle round the part's own shape), ("angle", radians), ("axis", x0, y0, x1, y1).
Label 0 is background.
"""
import math

import numpy as np
from PIL import Image, ImageDraw

S = 768


class Painter:
    def __init__(self):
        self.im = Image.new("L", (S, S), 0)
        self.d = ImageDraw.Draw(self.im)
        self.parts = {}
        self.n = 0

    def part(self, name, col, ramp, dir="flow"):
        self.n += 1
        self.parts[self.n] = dict(name=name, col=col, ramp=ramp, dir=dir)
        return self.n

    def done(self, margin=44):
        """Crop to the drawn shape and refit it (centred) into the square with a margin."""
        a = np.asarray(self.im)
        ys, xs = np.nonzero(a)
        box = (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)
        crop = self.im.crop(box)
        k = (S - 2 * margin) / max(crop.size)
        crop = crop.resize((round(crop.size[0] * k), round(crop.size[1] * k)), Image.NEAREST)
        out = Image.new("L", (S, S), 0)
        out.paste(crop, ((S - crop.size[0]) // 2, (S - crop.size[1]) // 2))
        return np.asarray(out).copy(), self.parts


def poly_curve(pts, n=14):
    """Catmull-Rom through points -> dense polyline."""
    p = [pts[0]] + list(pts) + [pts[-1]]
    out = []
    for i in range(1, len(p) - 2):
        p0, p1, p2, p3 = [np.array(q, float) for q in p[i - 1:i + 3]]
        for t in np.linspace(0, 1, n, endpoint=False):
            out.append(tuple(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t
                                    + (-p0 + 3 * p1 - 3 * p2 + p3) * t ** 3)))
    out.append(tuple(p[-2]))
    return out


def thick_line(d, pts, w, fill):
    d.line(pts, fill=fill, width=w, joint="curve")
    for x, y in (pts[0], pts[-1]):
        d.ellipse((x - w / 2, y - w / 2, x + w / 2, y + w / 2), fill=fill)


def circ(d, x, y, r, fill):
    d.ellipse((x - r, y - r, x + r, y + r), fill=fill)


def teardrop(d, x, y, r, fill):
    """Drop with its round part at (x, y), tip pointing up."""
    circ(d, x, y, r, fill)
    d.polygon([(x - r * 0.93, y - r * 0.35), (x, y - r * 2.4), (x + r * 0.93, y - r * 0.35)], fill=fill)


def lens(d, a, b, bulge, fill, bend=0.0, n=30):
    """Leaf shape from a to b with half-width bulge; bend shifts the midrib sideways."""
    a, b = np.array(a, float), np.array(b, float)
    v = b - a
    nrm = np.array([-v[1], v[0]]) / np.linalg.norm(v)
    up, dn = [], []
    for t in np.linspace(0, 1, n):
        w = bulge * math.sin(math.pi * t) ** 0.8
        c = a + v * t + nrm * bend * math.sin(math.pi * t)
        up.append(tuple(c + nrm * w))
        dn.append(tuple(c - nrm * w))
    d.polygon(up + dn[::-1], fill=fill)


# ----------------------------------------------------------------------------- gnome
def gnome():
    P = Painter()
    d = P.d
    boot = P.part("boot", "#5a3a22", ["#2a1a10", "#4a2e1a", "#6b4428", "#8a5a34"])
    coat = P.part("coat", "#2f62c4", ["#10206a", "#1c3a96", "#2f62c4", "#4f86e0", "#8dbbf0"])
    skin = P.part("hand", "#f0b894", ["#b8684a", "#d98c66", "#f0b894", "#fbd9bc"])
    belt = P.part("belt", "#7a4a22", ["#3a2210", "#5a3418", "#7a4a22", "#a06a30"], ("angle", 0.0))
    buckle = P.part("buckle", "#f4c63a", ["#b8801a", "#e0a620", "#f4c63a", "#fbe58a"])
    face = P.part("face", "#f2b896", ["#c06a4c", "#dc8c68", "#f2b896", "#fbd8bc"])
    beard = P.part("beard", "#f6f2ea", ["#7a8cc4", "#aab8e0", "#dfe4f4", "#f6f2ea", "#fffdf4"])
    nose = P.part("nose", "#e4705c", ["#a83a34", "#cc5848", "#e4705c", "#f49a84"])
    eye = P.part("eye", "#241a30", ["#10102a", "#241a30", "#3a2a50"])
    hat = P.part("hat", "#d8322a", ["#7a1424", "#a8202c", "#d8322a", "#ee5a3a", "#f88a58"],
                 ("axis", 215, 335, 500, 45))
    band = P.part("hatband", "#f4c63a", ["#b8801a", "#e0a620", "#f4c63a", "#fbe58a"], ("angle", 0.0))

    # boots
    d.ellipse((205, 690, 365, 750), fill=boot)
    d.ellipse((403, 690, 563, 750), fill=boot)
    # coat body and arms
    d.rounded_rectangle((225, 520, 543, 715), 70, fill=coat)
    d.ellipse((150, 545, 270, 690), fill=coat)
    d.ellipse((498, 545, 618, 690), fill=coat)
    circ(d, 168, 700, 36, skin)
    circ(d, 600, 700, 36, skin)
    # belt
    d.rectangle((232, 628, 536, 668), fill=belt)
    d.rectangle((356, 620, 412, 676), fill=buckle)
    d.rectangle((372, 637, 396, 659), fill=belt)
    # face, beard
    d.ellipse((268, 270, 500, 470), fill=face)
    d.ellipse((258, 400, 510, 600), fill=beard)
    d.polygon([(262, 440), (506, 440), (440, 600), (384, 640), (328, 600)], fill=beard)
    # moustache + nose
    d.ellipse((290, 410, 390, 470), fill=beard)
    d.ellipse((378, 410, 478, 470), fill=beard)
    circ(d, 384, 398, 44, nose)
    # eyes
    circ(d, 330, 346, 14, eye)
    circ(d, 438, 346, 14, eye)
    # hat: curved tall cone with a floppy tip
    left = [(212, 300), (250, 204), (310, 114), (390, 48), (470, 14), (548, 20)]
    right = [(548, 20), (535, 60), (506, 94), (490, 154), (500, 226), (548, 300)]
    pts = poly_curve(left, 10) + poly_curve(right, 10)
    d.polygon(pts, fill=hat)
    d.rounded_rectangle((205, 276, 556, 314), 18, fill=band)
    return P.done()


# ----------------------------------------------------------------------------- sprout
def sprout():
    P = Painter()
    d = P.d
    pot = P.part("pot", "#c4623a", ["#6a2a1a", "#9a4428", "#c4623a", "#e08a58", "#f2b484"], ("angle", 0.0))
    rim = P.part("rim", "#d97a48", ["#8a3a22", "#b85a34", "#d97a48", "#f0a470", "#f8c89c"], ("angle", 0.0))
    soil = P.part("soil", "#4a2c1c", ["#1c1008", "#3a2014", "#5a3822", "#7a5030"], ("angle", 0.0))
    stem = P.part("stem", "#4c9a2a", ["#1a4a1a", "#2f7a22", "#4c9a2a", "#76b52e"], ("angle", math.pi / 2))
    leaf = P.part("leaf", "#6cbc34", ["#1f5a22", "#3a8a26", "#6cbc34", "#a2d04a", "#d2e670"], "flow")
    eye = P.part("eye", "#2a1a24", ["#140c14", "#2a1a24", "#4a2c34"])
    eyew = P.part("eyewhite", "#fff6e8", ["#e8d8c0", "#fff6e8", "#ffffff"])
    mouth = P.part("mouth", "#5a1e1e", ["#2a0c10", "#5a1e1e", "#8a3030"])

    # pot body
    d.polygon([(235, 498), (533, 498), (498, 735), (270, 735)], fill=pot)
    d.rounded_rectangle((195, 440, 573, 515), 26, fill=rim)
    d.rounded_rectangle((225, 440, 543, 470), 14, fill=soil)
    # stem (curved)
    thick_line(d, poly_curve([(384, 455), (378, 380), (392, 310), (384, 240)], 12), 30, stem)
    # leaves
    lens(d, (386, 300), (160, 190), 66, leaf, bend=-26)
    lens(d, (386, 270), (620, 120), 72, leaf, bend=30)
    # face on the pot
    circ(d, 322, 600, 31, eyew)
    circ(d, 446, 600, 31, eyew)
    circ(d, 330, 606, 17, eye)
    circ(d, 438, 606, 17, eye)
    d.pieslice((344, 622, 424, 690), 0, 180, fill=mouth)
    return P.done()


# ----------------------------------------------------------------------------- watering can
def can():
    P = Painter()
    d = P.d
    handle = P.part("handle", "#2a7a3a", ["#0f3a22", "#1c5a2c", "#2a7a3a", "#4a9a44"])
    spout = P.part("spout", "#2a7a3a", ["#0f3a22", "#1c5a2c", "#2a7a3a", "#4a9a44", "#7cc060"],
                   ("axis", 300, 600, 112, 330))
    body = P.part("body", "#3a9a46", ["#10402a", "#1c6a34", "#3a9a46", "#6cbc54", "#a4d878"])
    band = P.part("band", "#f0c43a", ["#b8801a", "#e0a620", "#f0c43a", "#fbe58a"], ("angle", 0.0))
    rose = P.part("rose", "#d89a38", ["#7a4a14", "#a8701c", "#d89a38", "#f0c868"])
    hole = P.part("hole", "#4a3a20", ["#2a2010", "#4a3a20"])
    drop = P.part("drop", "#4aa8e8", ["#1c4aa0", "#2f78d0", "#4aa8e8", "#9ad4f4", "#e4f4fc"])

    # handle: big ring on the right + the top bar
    d.ellipse((460, 320, 660, 590), fill=handle)
    d.ellipse((502, 366, 618, 546), fill=0)
    d.rounded_rectangle((290, 300, 520, 346), 22, fill=handle)
    # spout: tube going up-left from the body, ending in a flared rose (sprinkler head)
    base, tip = np.array([300.0, 600.0]), np.array([112.0, 330.0])
    u = (tip - base) / np.linalg.norm(tip - base)
    n = np.array([-u[1], u[0]])
    d.polygon([tuple(base + n * 44), tuple(tip + n * 28), tuple(tip - n * 28), tuple(base - n * 44)], fill=spout)
    d.polygon([tuple(tip + n * 24 - u * 4), tuple(tip + u * 62 + n * 70), tuple(tip + u * 62 - n * 70),
               tuple(tip - n * 24 - u * 4)], fill=rose)
    for k in (-44, -22, 0, 22, 44):
        c = tip + u * 52 + n * k
        circ(d, c[0], c[1], 7, hole)
    # body
    d.rounded_rectangle((235, 335, 520, 670), 52, fill=body)
    d.rectangle((235, 450, 520, 490), fill=band)
    d.rectangle((235, 540, 520, 560), fill=band)
    # drops
    for (x, y, r) in [(58, 438, 22), (92, 515, 26), (36, 560, 18), (146, 600, 22), (86, 650, 17)]:
        teardrop(d, x, y, r, drop)
    return P.done()


# ----------------------------------------------------------------------------- snail
def snail():
    P = Painter()
    d = P.d
    body = P.part("body", "#e8b86a", ["#a8683a", "#c88a4a", "#e8b86a", "#f6d596", "#fff0c8"])
    shell = P.part("shell", "#b0603a", ["#5a2a1c", "#8a4228", "#b0603a", "#d48a52", "#ecb67a"])
    swirl = P.part("swirl", "#6a3220", ["#2a1010", "#4a2014", "#6a3220", "#8a4a2c"], "flow")
    eyew = P.part("eyewhite", "#fffaf0", ["#dcd0b8", "#fffaf0", "#ffffff"])
    eye = P.part("eye", "#241a20", ["#100c10", "#241a20", "#3c2a30"])
    stem = P.part("stem", "#4c9a2a", ["#1a4a1a", "#2f7a22", "#4c9a2a", "#76b52e"], ("angle", math.pi / 2))
    petal = P.part("petal", "#f4a0c0", ["#c85a88", "#e47aa4", "#f4a0c0", "#fcd0e0", "#fff0f4"], "flow")
    heart = P.part("heart", "#f6c42a", ["#c88a14", "#e8a820", "#f6c42a", "#fde680"])

    # foot / body: long rounded shape along the ground with a tail to the right
    d.rounded_rectangle((110, 560, 640, 655), 48, fill=body)
    d.polygon([(560, 565), (700, 650), (560, 655)], fill=body)
    # neck and head
    thick_line(d, [(205, 600), (165, 500), (160, 410)], 88, body)
    circ(d, 150, 392, 62, body)
    # eye stalks
    thick_line(d, [(128, 350), (100, 258)], 26, body)
    thick_line(d, [(178, 346), (206, 252)], 26, body)
    circ(d, 98, 238, 34, eyew)
    circ(d, 208, 232, 34, eyew)
    circ(d, 92, 240, 17, eye)
    circ(d, 202, 234, 17, eye)
    # shell
    cx, cy = 450, 420
    circ(d, cx, cy, 190, shell)
    # spiral band as concentric-ish arcs
    pts = []
    for t in np.linspace(0, 3.2 * math.pi, 120):
        r = 14 + 52 * t / math.pi
        pts.append((cx + 10 + r * math.cos(t + 0.6), cy + 4 + r * math.sin(t + 0.6)))
    d.line(pts, fill=swirl, width=24, joint="curve")
    # flower on top of the shell
    fx, fy = 478, 150
    thick_line(d, [(462, 258), (470, 210), (478, 160)], 18, stem)
    for k in range(5):
        a = k * 2 * math.pi / 5 - math.pi / 2
        circ(d, fx + 52 * math.cos(a), fy + 52 * math.sin(a), 34, petal)
    circ(d, fx, fy, 30, heart)
    # smile
    d.arc((118, 395, 178, 440), 20, 160, fill=eye, width=7)
    return P.done()


SUBJECTS = dict(gnome=gnome, sprout=sprout, can=can, snail=snail)

if __name__ == "__main__":
    import sys
    for k, f in SUBJECTS.items():
        L, parts = f()
        print(k, np.unique(L))
