#!/usr/bin/env python3
"""Paint the header of the digital garden with code.

A Bavarian lake in spring: the Alps, forested foothills, a village with an
onion-dome church, a lake with reflections, a meadow full of flowers and a
blossoming apple branch.

How it paints (no input images, no models; only geometry and noise):
- Watercolour washes: Tyler Hobbs' method. A polygon is deformed recursively
  (random midpoint displacement), then drawn as 20-40 transparent layers, each
  deformed again and masked with noise. Pigment pools at the wet edge, and
  colour is glazed with Beer-Lambert absorption (canvas *= colour ** density),
  so layers darken each other like real transparent paint.
- Paper grain modulates the pigment (granulation).
- Details (trees, village, flowers, blossoms, grass) are opaque gouache dabs and
  tapered strokes.

    python3 tools/paint_garden.py --width 2400 --seed 11 --branch 1 --out garden/painting
"""
import argparse
import json
import pathlib
import math
import time
import zlib

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import gaussian_filter, gaussian_filter1d

DW, DH = 2400, 800  # design units; every coordinate below is in these
SHORE = 520         # design y of the far lake shore

SPRING = dict(
    sky=[("#5d9ad3", 0.8), ("#7db4e0", 0.35), ("#3f7dc4", 0.35)], glow=1.0, warm_col="#f3d9a4",
    cloud_shade="#aeb9d6", cloud_warm=0.10, cloud_warm_col="#f8e7c2", rim_base=0.0,
    far=("#b3bfdd", "#9ba8cc"), near=("#97a9cf", "#8193bd"), snow=1.0,
    hill_far="#8aa69a", hill_near="#6e9670",
    forest_far=["#56786a", "#4c6b5f", "#6d8c7a"], forest_near=["#3f6a4a", "#35593f", "#55804f", "#6f9a5c"],
    winter=False, water=("#a9d0e6", "#5f97c2"), lilies=True,
    meadow="#bcd170", meadow_low="#79a84c", crest="#e9e38f",
    crown=["#4f7d3c", "#6d9a45", "#94b955", "#bcd36c"], crown_big=["#4d7a3a", "#6c9944", "#93b852", "#c1d670"],
    crown_small=["#5a8640", "#7aa64a", "#a5c35a", "#d0e07e"], willow=["#68863a", "#86a446", "#a7c158", "#c9dc7a"],
    grass=["#5f8f3c", "#86ad4c", "#a9c55b", "#4c7a37"], grass_dabs=["#6f9a42", "#8fb54e", "#a9c75c", "#5c8a3c", "#c3d470"],
    flowers="spring", irises=True, branch="blossom", extra=None, grade=None)

# label map (--labels): which scene element each pixel belongs to
LABELS = ["paper", "sky", "cloud", "far-mountains", "near-mountains", "snow", "hills", "forest", "village",
          "lake", "meadow", "trees", "irises", "branch"]
TRACK = {"far alps": 3, "near alps": 4, "far hills": 6, "near hills": 6, "far forest": 7, "near forest": 7,
         "village": 8, "lake": 9, "meadow": 10, "ripples": 9, "trees": 11, "meadow details": 10,
         "irises": 12, "blossoms": 13}

THEMES = {
    "spring": SPRING,
    # A: the same spring day in warm, golden light
    "golden": dict(SPRING, sky=[("#4f8fd0", 0.85), ("#78b0e0", 0.3), ("#2f6fbf", 0.5)], glow=1.9, warm_col="#f2c983",
                   cloud_shade="#b2acd0", cloud_warm=0.65, cloud_warm_col="#f5d08e", rim_base=0.4,
                   meadow="#c9d362", crest="#f5d46e", grade=dict(sat=1.15, warm=1.45, cool=0.8, glow=0.45, sx=2000, sy=220)),
    "summer": dict(SPRING, sky=[("#4f92d4", 0.9), ("#78b2e2", 0.35), ("#2f6dbd", 0.45)], snow=0.55,
                   hill_far="#7f9e8a", hill_near="#5c8a5c", meadow="#a8c95c", meadow_low="#5d9140", crest="#dfe282",
                   crown=["#3c6b31", "#55853a", "#78a646", "#9fc15a"], crown_big=["#3a682f", "#528338", "#75a344", "#9cbf58"],
                   crown_small=["#44743a", "#5f8f40", "#86ae4c", "#abc85e"], willow=["#557a33", "#6f963f", "#8db14c", "#aec962"],
                   grass=["#4f8336", "#6f9e43", "#8fb84f", "#3f6e30"], grass_dabs=["#5c8c3a", "#78a646", "#93bb52", "#4c7d36", "#aac95e"],
                   flowers="summer", branch="apples", grade=dict(sat=1.1, warm=0.35, cool=0.3)),
    "autumn": dict(SPRING, sky=[("#6a9fd0", 0.75), ("#8dbbe0", 0.3), ("#4f84c0", 0.3)], glow=1.5, warm_col="#f0c98e",
                   cloud_warm=0.3, cloud_warm_col="#f3d6a6", rim_base=0.3, snow=0.85,
                   hill_far="#9aa38a", hill_near="#8c9560",
                   forest_near=["#3f6a4a", "#35593f", "#b8763a", "#d39a45", "#a65a32", "#55804f"],
                   meadow="#d6c46a", meadow_low="#a29a48", crest="#f3d98a", lilies=False,
                   crown=["#9c4a2a", "#c2672f", "#de923c", "#efc05a"], crown_big=["#8e3f27", "#b5562c", "#d27a35", "#e9a947"],
                   crown_small=["#a8762c", "#c99a3a", "#e0bd52", "#f1d978"], willow=["#9c8a34", "#bba343", "#d2bd5a", "#e6d688"],
                   grass=["#8c8440", "#a99c4c", "#c2b15d", "#76723a"], grass_dabs=["#9a8f45", "#b7a24f", "#c9b660", "#7d7a3a", "#d6c77a"],
                   flowers="autumn", irises=False, branch="autumn", extra="leaves",
                   grade=dict(sat=1.05, warm=0.8, cool=0.5, glow=0.18, sx=2150, sy=260)),
    "winter": dict(SPRING, sky=[("#7aa6d4", 0.75), ("#a8c5e6", 0.3), ("#5a86c0", 0.3)], glow=0.5, warm_col="#f1dcc0",
                   cloud_shade="#b6c0d8", cloud_warm=0.05, snow=4.0,
                   hill_far="#c4cfd8", hill_near="#b2c0c9",
                   forest_far=["#5d6f6c", "#4f625f", "#7a8783"], forest_near=["#344c43", "#2c4239", "#46604f", "#7d7468"],
                   winter=True, water=("#c0d4e1", "#7f9fba"), lilies=False,
                   meadow="#e9eff6", meadow_low="#c1cee0", crest="#fbf0d8",
                   flowers="winter", irises=False, branch="snow", extra="snowfall",
                   grade=dict(sat=0.88, warm=-0.3, cool=0.45)),
}


def hexc(h):
    h = h.lstrip("#")
    return np.array([int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)], np.float32)


def smoothstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


class Painter:
    def __init__(self, width, seed, branch_seed=1, theme="spring"):
        self.branch_seed = branch_seed
        self.T = THEMES[theme]
        self.W, self.H = width, width * DH // DW
        self.k = width / DW
        self.seed = seed
        self.rng = np.random.default_rng(seed)
        self.paper = hexc("#fdfcf8")
        self.c = np.empty((self.H, self.W, 3), np.float32)
        self.c[:] = self.paper
        self.grain = self.fbm(self.H, self.W, [3, 9, 30], [0.45, 0.35, 0.2])
        self.ys = (np.arange(self.H, dtype=np.float32) / self.k)[:, None]  # design y per row
        self.xs = (np.arange(self.W, dtype=np.float32) / self.k)[None, :]  # design x per column
        self.stamps = self.make_stamps(24)
        self.luts = [[int(v * a / 16) for v in range(256)] for a in range(17)]

    def make_stamps(self, n, size=64):
        """Brush dabs: an irregular soft-edged blob with bristle streaks along x."""
        out = []
        yy, xx = np.mgrid[-1:1:size * 1j, -1:1:size * 1j]
        ang, r = np.arctan2(yy, xx), np.hypot(xx, yy)
        for _ in range(n):
            rr = 0.86 + sum(self.rng.uniform(0, 0.07) * np.cos(j * ang + self.rng.uniform(0, 6.3)) for j in range(2, 6))
            edge = smoothstep(rr, rr - 0.22, r)
            streak = np.asarray(Image.fromarray(self.rng.standard_normal((size // 3, 6)).astype(np.float32))
                                .resize((size, size), Image.BICUBIC))
            streak = (streak - streak.min()) / (np.ptp(streak) + 1e-6)
            dry = 1 - 0.35 * smoothstep(0.2, 1.0, xx * self.rng.choice([-1, 1]))   # one end runs dry
            a = edge * (0.55 + 0.45 * streak) * dry
            out.append(Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8)))
        return out

    def use(self, name, extra=0):
        """Give each element its own random stream, so editing one element never changes another."""
        self.rng = np.random.default_rng([self.seed, zlib.crc32(name.encode()), extra])

    # ------------------------------------------------------------------ noise
    def noise(self, h, w, cell):
        cell = max(float(cell), 1.0)
        gh, gw = int(h / cell) + 3, int(w / cell) + 3
        g = self.rng.standard_normal((gh, gw)).astype(np.float32)
        big = Image.fromarray(g).resize((int((gw - 1) * cell), int((gh - 1) * cell)), Image.BICUBIC)
        return np.asarray(big)[:h, :w]

    def fbm(self, h, w, cells, weights):
        out = np.zeros((h, w), np.float32)
        for cell, wt in zip(cells, weights):
            n = self.noise(h, w, cell * self.k)
            out += wt * n / (n.std() + 1e-6)
        lo, hi = np.percentile(out, [1, 99])
        return np.clip((out - lo) / (hi - lo), 0, 1)

    def n1(self, n, cell):
        g = self.rng.standard_normal(int(n / cell) + 4)
        v = np.interp(np.arange(n) / cell, np.arange(len(g)), g)
        v = gaussian_filter1d(v, max(cell / 3, 1))
        return v / (v.std() + 1e-9)

    def region(self, x0, y0, w, h):
        cx0, cy0 = max(x0, 0), max(y0, 0)
        cx1, cy1 = min(x0 + w, self.W), min(y0 + h, self.H)
        if cx1 <= cx0 or cy1 <= cy0:
            return None
        return ((slice(cy0, cy1), slice(cx0, cx1)),
                (slice(cy0 - y0, cy1 - y0), slice(cx0 - x0, cx1 - x0)))

    def glaze(self, alpha, color, x0=0, y0=0, gran=0.6):
        r = self.region(x0, y0, alpha.shape[1], alpha.shape[0])
        if r is None:
            return
        cs, ps = r
        a = alpha[ps] * (1 - gran * 0.5 + gran * self.grain[cs])
        self.c[cs] *= np.power(np.clip(color, 0.02, 1), a[..., None])

    def deform(self, pts, var, depth, spread=0.5):
        for _ in range(depth):
            nxt, vn = np.roll(pts, -1, 0), np.roll(var, -1)
            d = np.linalg.norm(nxt - pts, axis=1)[:, None]
            vm = (var + vn) / 2
            mid = (pts + nxt) / 2 + self.rng.standard_normal(pts.shape) * d * spread * vm[:, None]
            out = np.empty((len(pts) * 2, 2))
            out[0::2], out[1::2] = pts, mid
            v = np.empty(len(pts) * 2)
            v[0::2], v[1::2] = var, vm * self.rng.uniform(0.7, 1.3, len(vm))
            pts, var = out, v
        return pts, var

    def wash(self, pts, color, layers=30, opacity=0.06, var=0.3, var_pts=None, base_depth=2, depth=3,
             tex_cell=24, tex=0.6, edge=0.9, blur=1.0, gran=0.6, mod=None):
        """One watercolour shape: many deformed, noise-masked, transparent layers."""
        k = self.k
        pts = np.asarray(pts, np.float64) * k
        v0 = np.asarray(var_pts, float) if var_pts is not None else self.rng.uniform(0.5, 1.5, len(pts)) * var
        base, bv = self.deform(pts, v0, base_depth)
        x0, y0 = np.floor(base.min(0) - 30 * k).astype(int)
        x1, y1 = np.ceil(base.max(0) + 30 * k).astype(int)
        x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, self.W), min(y1, self.H)
        w, h = x1 - x0, y1 - y0
        if w <= 0 or h <= 0:
            return
        acc = np.zeros((h, w), np.float32)
        for _ in range(layers):
            p, _ = self.deform(base, bv, depth)
            im = Image.new("L", (w, h), 0)
            ImageDraw.Draw(im).polygon([tuple(q) for q in (p - (x0, y0))], fill=255)
            m = np.asarray(im, np.float32) / 255
            if tex:
                t = self.noise(h, w, tex_cell * k)
                m *= (1 - tex) + tex * np.clip(t * 1.6 + 0.55, 0, 1)
            acc += m * opacity
        sm = gaussian_filter(acc, 5 * k)
        acc += edge * np.clip(acc - sm, 0, None)
        if blur:
            acc = gaussian_filter(acc, blur * k)
        if mod is not None:
            acc *= np.broadcast_to(mod, (self.H, self.W))[y0:y1, x0:x1]
        self.glaze(acc, hexc(color) if isinstance(color, str) else color, x0, y0, gran)

    # gouache (opaque) phase works on a PIL image with alpha blending
    def to_pil(self):
        self.img = Image.fromarray((np.clip(self.c, 0, 1) * 255).astype(np.uint8))
        self.d = ImageDraw.Draw(self.img, "RGBA")

    def from_pil(self):
        self.c = np.asarray(self.img, np.float32) / 255
        self.img = self.d = None

    def rgba(self, col, alpha, jitter=0.035):
        c = (hexc(col) if isinstance(col, str) else np.asarray(col)) + self.rng.normal(0, jitter, 3)
        v = self.rng.normal(0, jitter)
        c = np.clip(c + v, 0, 1)
        return (int(c[0] * 255), int(c[1] * 255), int(c[2] * 255), int(np.clip(alpha, 0, 1) * 255))

    def dab(self, x, y, rx, ry, ang, col, alpha=0.85, irr=0.25, n=9, jitter=0.035, flat=False):
        k = self.k
        w, h = max(2, int(2 * rx * k)), max(2, int(2 * ry * k))
        if flat or (w < 4 and h < 4):
            t = np.linspace(0, 2 * math.pi, n, endpoint=False) + self.rng.uniform(0, 1)
            r = 1 + irr * self.rng.uniform(-1, 1, n)
            px, py = rx * r * np.cos(t), ry * r * np.sin(t)
            ca, sa = math.cos(ang), math.sin(ang)
            qx, qy = (x + px * ca - py * sa) * k, (y + px * sa + py * ca) * k
            self.d.polygon(list(zip(qx.tolist(), qy.tolist())), fill=self.rgba(col, alpha, jitter))
            return
        st = self.stamps[self.rng.integers(len(self.stamps))].resize((w, h), Image.BILINEAR)
        if ang:
            st = st.rotate(-math.degrees(ang), resample=Image.BILINEAR, expand=True)
        st = st.point(self.luts[int(np.clip(alpha, 0, 1) * 16)])
        c = self.rgba(col, 1, jitter)[:3]
        self.img.paste(c, (int(x * k - st.width / 2), int(y * k - st.height / 2)), st)

    def ribbon(self, pts, w0, w1, col, alpha=0.9, jitter=0.03):
        """Tapered stroke along a polyline (design units)."""
        p = np.asarray(pts, float)
        if len(p) < 2:
            return
        tang = np.gradient(p, axis=0)
        tang /= np.linalg.norm(tang, axis=1, keepdims=True) + 1e-9
        nrm = np.stack([-tang[:, 1], tang[:, 0]], 1)
        wid = np.linspace(w0, w1, len(p))[:, None] / 2
        poly = np.concatenate([p + nrm * wid, (p - nrm * wid)[::-1]]) * self.k
        self.d.polygon([tuple(q) for q in poly.tolist()], fill=self.rgba(col, alpha, jitter))

    def curve(self, x0, y0, length, ang, bend, n=12):
        pts, a = [], ang
        x, y = x0, y0
        for _ in range(n):
            pts.append((x, y))
            x += math.cos(a) * length / (n - 1)
            y += math.sin(a) * length / (n - 1)
            a += bend / n
        return pts

    # ------------------------------------------------------------------ scene
    def sky(self, mask):
        H, W = self.H, self.W
        cloud, cshade = self.clouds()
        cloud, cshade = cloud * mask, cshade * mask
        self.cloud_field = cloud
        y = self.ys / DH
        g = np.clip(1 - y / 0.64, 0, 1)
        sun = np.exp(-(((self.xs - 2050) / 520) ** 2 + ((self.ys - 120) / 260) ** 2))
        open_sky = (1 - cloud) * (1 - 0.55 * sun) * mask
        T = self.T
        for (col, dens), cells in zip(T["sky"], [[420, 130, 40], [260, 70, 22], [520, 160, 60]]):
            n = self.fbm(H, W, cells, [0.55, 0.3, 0.15])
            self.glaze(dens * g ** 0.85 * (0.5 + 0.8 * n) * open_sky, hexc(col))
        # warm light near the horizon and around the sun
        warm = (smoothstep(0.30, 0.62, y) * 0.25 + sun * 0.18 * T["glow"]) * (1 - cloud) * mask
        self.glaze(warm, hexc(T["warm_col"]), gran=0.3)
        # clouds: shaded undersides, warm tops
        self.glaze(cshade * 0.5, hexc(T["cloud_shade"]), gran=0.5)
        rim = cloud * (1 - cshade) * (T["rim_base"] + (1 - T["rim_base"]) * sun)
        self.glaze(rim * T["cloud_warm"], hexc(T["cloud_warm_col"]), gran=0.3)

    def clouds(self):
        k, W, H = self.k, self.W, self.H
        field = np.zeros((H, W), np.float32)
        shade = np.zeros((H, W), np.float32)
        specs = [(330, 250, 460, 150), (980, 175, 600, 175), (1530, 300, 420, 120),
                 (1990, 150, 640, 215), (2330, 335, 340, 110), (700, 360, 260, 70)]
        for cx, by, cw, ch in specs:
            cx += self.rng.normal(0, 30)
            by += self.rng.normal(0, 8)
            ox, oy = cx - cw / 2 - 70, by - ch * 1.7 - 40
            w, h = int((cw + 140) * k), int((ch * 1.7 + 70) * k)
            im = Image.new("L", (w, h), 0)
            dr = ImageDraw.Draw(im)
            for _ in range(int(cw / 4)):
                u = float(np.clip(self.rng.normal(0, 0.3), -0.5, 0.5))
                env = 1 - (2 * abs(u)) ** 2
                r = self.rng.uniform(0.12, 0.34) * ch * (0.3 + 0.7 * env)
                x = cx + u * cw
                y = by - r * 0.85 - self.rng.uniform(0, 1) ** 0.7 * ch * env * 0.85
                dr.ellipse([(x - r - ox) * k, (y - r - oy) * k, (x + r - ox) * k, (y + r - oy) * k], fill=255)
            m = np.asarray(im, np.float32) / 255
            yy = (np.arange(h, dtype=np.float32)[:, None] / k) + oy
            m *= smoothstep(by + 8, by - 16, yy)
            m = gaussian_filter(m, 3.5 * k)
            m = smoothstep(0.3, 0.6, m + 0.12 * self.noise(h, w, 18 * k))
            dx, dy = max(1, int(0.10 * ch * k)), max(1, int(0.16 * ch * k))
            lit = gaussian_filter(np.roll(np.roll(m, -dy, 0), dx, 1), 5 * k)
            inner = smoothstep(0.35, 0.9, gaussian_filter(m, 5 * k))
            ramp = np.clip((yy - (by - ch * 1.2)) / (ch * 1.2), 0, 1)
            sh = inner * np.maximum((1 - lit) * 0.6, ramp ** 3.0 * 0.9)
            r = self.region(int(ox * k), int(oy * k), w, h)
            if r:
                cs, ps = r
                field[cs] = np.maximum(field[cs], m[ps])
                shade[cs] = np.maximum(shade[cs], sh[ps])
        return field, gaussian_filter(shade, 2 * k)

    def ridge(self, peaks, base_y, rough, step=3.0):
        xs = np.arange(-40, DW + 41, step)
        y = np.full_like(xs, base_y + 80.0)
        top = max(p[1] for p in peaks)
        for xp, hgt, wl, wr in peaks:
            t = np.where(xs < xp, 1 - (xp - xs) / wl, 1 - (xs - xp) / wr)
            y = np.minimum(y, base_y - hgt * np.clip(t, 0, 1) ** self.rng.uniform(1.1, 1.6))
        height = np.clip((base_y - y) / top, 0, 1)
        y += rough * (0.3 + 0.9 * height) * (0.5 * self.n1(len(xs), 30) + 0.35 * self.n1(len(xs), 10)
                                             + 0.15 * self.n1(len(xs), 4))
        return xs, y

    def peaks(self, xs_peaks, base_heights, spread):
        out = []
        for x, h in zip(xs_peaks, base_heights):
            out.append((x + self.rng.normal(0, 15), h * self.rng.uniform(0.92, 1.08),
                        spread * self.rng.uniform(0.8, 1.3), spread * self.rng.uniform(0.8, 1.3)))
        return out

    def mountains(self, rg, peaks, base_y, color, shadow, snow, haze, layers=26):
        k = self.k
        xs, ry = rg
        pts = [(xs[0], base_y + 150)] + list(zip(xs, ry)) + [(xs[-1], base_y + 150)]
        ridge_c = np.interp(self.xs[0], xs, ry)[None, :]
        top = base_y - max(p[1] for p in peaks)
        height = np.clip((base_y - ridge_c) / (base_y - top), 0, 1)
        fine = 0.7 * self.n1(self.W, max(14 * k, 1.5)) + 0.3 * self.n1(self.W, max(5 * k, 1.5))
        fine = np.clip(0.5 + 0.25 * fine, 0, 1)[None, :]
        depth = snow * height ** 1.2 * (0.45 + 0.55 * fine)
        below = self.ys - ridge_c
        snowm = smoothstep(depth + 2, depth - 5, below) * (below > -3)
        fade = (1 - haze * smoothstep(base_y - 150, base_y + 30, self.ys)) * self.not_meadow
        self.wash(pts, color, layers=layers, opacity=0.05, var_pts=np.full(len(pts), 0.015), depth=2,
                  tex_cell=30, tex=0.45, edge=0.45, mod=(1 - 0.97 * snowm) * fade)
        for xp, hgt, wl, wr in peaks:
            ax = xp + self.rng.normal(0, 4)
            ay = float(np.interp(ax, xs, ry))
            foot = xp - wl * self.rng.uniform(0.5, 0.8)
            left = [(x, float(np.interp(x, xs, ry))) for x in np.linspace(ax, foot, 30)]
            n = 10
            spur_x = (np.linspace(ax, xp + self.rng.uniform(-0.25, 0.3) * wl, n)
                      + self.rng.normal(0, 9, n) * np.linspace(0, 1, n))
            spur = list(zip(spur_x, np.linspace(ay, base_y + 40, n)))
            poly = left + [(foot, base_y + 60)] + spur[::-1]
            self.wash(poly, shadow, layers=12, opacity=0.05, var_pts=np.full(len(poly), 0.015), depth=2,
                      tex_cell=18, tex=0.4, edge=0.5, mod=fade)

    def hills(self, y_mid, amp, cell, color, x0, x1, bottom, layers=24, opacity=0.06):
        xs = np.arange(x0, x1 + 1, 6.0)
        y = y_mid + amp * self.n1(len(xs), cell / 6)
        pts = [(x0, bottom)] + list(zip(xs, y)) + [(x1, bottom)]
        v = np.full(len(pts), 0.05)
        self.wash(pts, color, layers=layers, opacity=opacity, var_pts=v, tex_cell=26, tex=0.5, edge=0.7,
                  mod=self.not_meadow)
        return xs, y

    def forest(self, xs, ys, depth, scale, cols, n, alpha=(0.55, 0.85), deciduous=0.35):
        dens = self.n1(len(xs), 18)
        for _ in range(n):
            i = self.rng.integers(len(xs))
            if dens[i] < -0.6 and self.rng.uniform() < 0.8:
                continue  # clearings
            x = xs[i] + self.rng.uniform(-3, 3)
            y = ys[i] + 3 + self.rng.uniform(0, 1) ** 1.6 * depth
            if self.meadow_mask[min(int(y * self.k), self.H - 1), min(max(int(x * self.k), 0), self.W - 1)] > 0.2:
                continue
            s = scale * self.rng.uniform(0.75, 1.3)
            col = cols[self.rng.integers(len(cols))]
            a = self.rng.uniform(*alpha)
            if self.rng.uniform() < deciduous:
                self.dab(x, y - 4 * s, 4.5 * s, 4 * s, 0, col, a, irr=0.3)
                if self.T["winter"]:
                    self.dab(x + 1 * s, y - 6 * s, 3 * s, 1.6 * s, 0, "#f6f8fb", 0.8, flat=True, jitter=0.01)
            else:
                h, w = 16 * s, 4.5 * s
                k = self.k
                tri = [(x * k, (y - h) * k), ((x - w) * k, y * k), ((x + w) * k, y * k)]
                self.d.polygon(tri, fill=self.rgba(col, a))
                if self.T["winter"]:
                    cap = [(x * k, (y - h) * k), ((x - w * 0.45) * k, (y - h * 0.55) * k), ((x + w * 0.6) * k, (y - h * 0.5) * k)]
                    self.d.polygon(cap, fill=self.rgba("#f6f8fb", 0.85, 0.01))

    def village(self):
        houses = [(1430, 30, 17), (1475, 26, 15), (1515, 34, 18), (1700, 28, 16), (1740, 36, 19),
                  (1790, 24, 14), (1835, 30, 16), (1385, 22, 13), (1880, 26, 14)]
        base = SHORE + 1
        for x, w, h in houses:
            x += self.rng.normal(0, 3)
            self.d.rectangle([x * self.k, (base - h) * self.k, (x + w) * self.k, base * self.k],
                             fill=self.rgba("#f1ebde", 0.95, 0.02))
            self.d.rectangle([x * self.k, (base - h) * self.k, (x + w * 0.3) * self.k, base * self.k],
                             fill=self.rgba("#cfc6bb", 0.9, 0.02))
            roof = [((x - 3) * self.k, (base - h) * self.k), ((x + w / 2) * self.k, (base - h - w * 0.45) * self.k),
                    ((x + w + 3) * self.k, (base - h) * self.k)]
            self.d.polygon(roof, fill=self.rgba(["#b9573a", "#a54b34", "#c4694a"][self.rng.integers(3)], 0.95))
            for wx in np.arange(x + w * 0.45, x + w - 3, 7):
                self.d.rectangle([wx * self.k, (base - h * 0.62) * self.k, (wx + 2.4) * self.k, (base - h * 0.62 + 3.4) * self.k],
                                 fill=self.rgba("#6d6a72", 0.7, 0.01))
        # church: nave, tower, onion dome
        cx = 1610
        self.d.rectangle([(cx - 46) * self.k, (base - 24) * self.k, (cx + 4) * self.k, base * self.k], fill=self.rgba("#f4efe4", 0.97, 0.01))
        self.d.polygon([((cx - 50) * self.k, (base - 24) * self.k), ((cx - 21) * self.k, (base - 40) * self.k),
                        ((cx + 7) * self.k, (base - 24) * self.k)], fill=self.rgba("#a8513a", 0.95, 0.02))
        self.d.rectangle([cx * self.k, (base - 70) * self.k, (cx + 15) * self.k, base * self.k], fill=self.rgba("#f6f1e6", 0.98, 0.01))
        self.d.rectangle([cx * self.k, (base - 70) * self.k, (cx + 5) * self.k, base * self.k], fill=self.rgba("#d3cbc2", 0.9, 0.01))
        self.d.rectangle([(cx + 5) * self.k, (base - 58) * self.k, (cx + 10) * self.k, (base - 52) * self.k], fill=self.rgba("#5d5a62", 0.8, 0.01))
        R, Hd, y0, mx = 10.5, 30, base - 70, cx + 7.5
        prof = [(0.5, 0), (0.92, -0.14), (1.0, -0.3), (0.86, -0.5), (0.5, -0.66), (0.2, -0.8), (0.07, -0.9), (0, -1)]
        left = [(mx - R * a, y0 + Hd * b) for a, b in prof]
        right = [(mx + R * a, y0 + Hd * b) for a, b in prof[::-1]]
        self.d.polygon([(x * self.k, y * self.k) for x, y in left + right], fill=self.rgba("#5d8a76", 0.97, 0.015))
        self.d.polygon([(x * self.k, y * self.k) for x, y in left + [(mx, y0 + Hd * b) for a, b in prof[::-1]]],
                       fill=self.rgba("#3f6556", 0.9, 0.01))
        self.d.line([((cx + 7.5) * self.k, (base - 100) * self.k), ((cx + 7.5) * self.k, (base - 110) * self.k)],
                    fill=self.rgba("#3a3a3a", 0.9, 0.01), width=max(1, int(1.6 * self.k)))
        # boats and a jetty
        for x in (1300, 1980):
            self.dab(x, SHORE + 22, 11, 2.2, 0.02, "#7a5136", 0.9, irr=0.1, flat=True)
            self.dab(x + 2, SHORE + 20.5, 7, 1.2, 0.02, "#e9e2d2", 0.9, irr=0.1, flat=True)

    def lake(self):
        k, H, W = self.k, self.H, self.W
        top = int(SHORE * k)
        rh = int(150 * k)
        src = self.c[top - rh:top][::-1].copy()
        shifts = (self.n1(rh, 5) * 4 * k).astype(int)
        for i in range(rh):
            src[i] = np.roll(src[i], shifts[i] + int(self.rng.normal(0, 0.6 * k)), axis=0)
        src = gaussian_filter(src, (0.8 * k, 3.5 * k, 0))
        bottom = int(760 * k)
        rows = bottom - top
        water = np.empty((rows, W, 3), np.float32)
        t = np.linspace(0, 1, rows)[:, None, None]
        water[:] = hexc(self.T["water"][0]) * (1 - t) + hexc(self.T["water"][1]) * t
        refl = np.ones((rows, W, 3), np.float32)
        refl[:rh] = src
        wgt = np.zeros((rows, 1, 1), np.float32)
        wgt[:rh, 0, 0] = 0.72 * (1 - np.linspace(0, 1, rh)) ** 0.7
        comp = (refl * 0.9) * wgt + water * (1 - wgt)
        comp *= 0.97 + 0.03 * self.grain[top:bottom, :, None]
        under = smoothstep(0.55, 0.95, gaussian_filter(self.meadow_mask, 3 * k))
        mask = (1 - under[top:bottom]) * (self.xs > 540)
        mask = gaussian_filter(mask.astype(np.float32), 1.2 * k)[..., None]
        self.c[top:bottom] = self.c[top:bottom] * (1 - mask) + comp * mask
        self.lake_mask = np.zeros((H, W), np.float32)
        self.lake_mask[top:bottom] = mask[..., 0]
        self.glaze(gaussian_filter(((self.ys > SHORE - 1) & (self.ys < SHORE + 2.5)).astype(np.float32)
                                   * (self.xs > 560) * self.not_meadow, 0.8 * k) * 0.5, hexc("#55705e"))

    def meadow_poly(self):
        return [(-30, 440), (120, 424), (300, 418), (450, 440), (600, 492), (760, 560), (920, 622),
                (1100, 655), (1400, 668), (1700, 662), (2000, 652), (2250, 648), (2440, 646), (2440, 830), (-30, 830)]

    def meadow(self):
        poly = self.meadow_poly()
        self.wash(poly, self.T["meadow"], layers=30, opacity=0.06, var=0.04, tex_cell=40, tex=0.4, edge=0.5)
        lower = smoothstep(560, 800, self.ys) * (0.55 + 0.6 * self.fbm(self.H, self.W, [180, 50], [0.7, 0.3]))
        self.wash(poly, self.T["meadow_low"], layers=24, opacity=0.06, var=0.04, tex_cell=50, tex=0.5, edge=0.3, mod=lower)
        crest = np.exp(-(((self.xs - 330) / 260) ** 2 + ((self.ys - 445) / 40) ** 2))
        self.glaze(crest * 0.35, hexc(self.T["crest"]), gran=0.3)

    def meadow_shape(self):
        im = Image.new("L", (self.W, self.H), 0)
        ImageDraw.Draw(im).polygon([(x * self.k, y * self.k) for x, y in self.meadow_poly()], fill=255)
        self.meadow_mask = np.asarray(im, np.float32) / 255

    def tree(self, x, base, height, width, cols, trunk="#5b4636", lean=0.0, n=420):
        if self.T["winter"]:
            self.bare_tree(x, base, height, width, trunk)
            return
        self.ribbon(self.curve(x, base, height * 0.62, -math.pi / 2 + lean, self.rng.normal(0, 0.25)),
                    width * 0.09, width * 0.04, trunk, 0.95)
        cy = base - height * 0.6
        clumps = [(self.rng.normal(0, 0.22), self.rng.normal(0, 0.18), self.rng.uniform(0.28, 0.42)) for _ in range(5)]
        for _ in range(n * 2):
            cu, cv, cr = clumps[self.rng.integers(len(clumps))]
            u, v = cu + self.rng.normal(0, cr * 0.55), cv + self.rng.normal(0, cr * 0.5)
            px = x + lean * height * 0.4 + u * width * 0.55
            py = cy + v * height * 0.5
            light = np.clip(0.55 + 0.9 * u - 0.8 * v + self.rng.normal(0, 0.15), 0, 1)
            col = cols[min(int(light * len(cols)), len(cols) - 1)]
            r = width * self.rng.uniform(0.022, 0.045)
            self.dab(px, py, r * 1.5, r, self.rng.uniform(-0.6, 0.6), col, self.rng.uniform(0.75, 0.97))

    def bare_tree(self, x, base, height, width, col="#4e4038"):
        """A winter tree: recursive branches with snow resting on the thicker ones."""
        def grow(x0, y0, length, ang, w, depth):
            pts = self.gnarl(x0, y0, length, ang, self.rng.normal(0, 0.3), n=max(4, int(length / 12)), wobble=0.09)
            self.ribbon(pts, w, max(w * 0.5, 0.7), col, 0.95)
            if w > 2.2:
                self.ribbon([(px, py - w * 0.42) for px, py in pts], w * 0.5, 0.4, "#fbfcfd", 0.85, jitter=0.005)
            if depth == 0:
                return
            step = max(1, len(pts) // 3)
            for i in range(len(pts) // 3, len(pts), step):
                px, py = pts[i]
                for side in (-1, 1):
                    if self.rng.uniform() < 0.85:
                        grow(px, py, length * self.rng.uniform(0.5, 0.72), ang + side * self.rng.uniform(0.3, 0.75),
                             w * 0.62, depth - 1)
        grow(x, base, height * 0.42, -math.pi / 2 + self.rng.normal(0, 0.05), width * 0.085, 4)

    def spruce(self, x, base, height, width, cols):
        self.ribbon([(x, base), (x, base - height * 0.15)], width * 0.08, width * 0.06, "#4b3a2e", 0.95)
        snow = self.T["winter"]
        tiers = 14
        for i in range(tiers):
            f = i / (tiers - 1)
            y = base - height * (0.12 + 0.88 * f)
            w = width * (1 - f) ** 0.9 * 0.5 + 2
            for side in (-1, 1):
                pts = [(x, y - 6), (x + side * w, y + height * 0.06), (x + side * w * 0.3, y + height * 0.03)]
                self.d.polygon([(px * self.k, py * self.k) for px, py in pts],
                               fill=self.rgba(cols[0 if side < 0 else 1], 0.92))
                if snow:
                    cap = [(x, y - 5), (x + side * w * 0.85, y + height * 0.045), (x + side * w * 0.3, y + height * 0.01)]
                    self.d.polygon([(px * self.k, py * self.k) for px, py in cap], fill=self.rgba("#f7f9fc", 0.9, 0.01))

    def willow(self, x, base, height, width):
        trunk = self.curve(x, base, height * 0.5, -math.pi / 2 - 0.05, 0.12)
        self.ribbon(trunk, width * 0.07, width * 0.04, "#5a4a3a", 0.95)
        top = base - height
        bare = self.T["winter"]
        cols = ["#9c8a58", "#b5a36c", "#c9b984", "#d8cba0"] if bare else self.T["willow"]
        for _ in range(380 if bare else 650):
            u = self.rng.uniform(-1, 1)
            sx = x + u * width * 0.42
            sy = top + height * 0.32 * (u ** 2) + self.rng.normal(0, height * 0.04)
            ln = height * self.rng.uniform(0.25, 0.7) * (1 - 0.5 * u ** 2)
            pts = self.curve(sx, sy, ln, math.pi / 2 + 0.35 * u + self.rng.normal(0, 0.05), -0.4 * u, n=9)
            light = np.clip(0.45 + 0.6 * u + self.rng.normal(0, 0.18), 0, 1)
            col = cols[min(int(light * 4), 3)]
            self.ribbon(pts, 1.4 if bare else 2.6, 0.4 if bare else 0.5, col, self.rng.uniform(0.3, 0.65))
        if bare:
            return
        for _ in range(260):
            u = self.rng.uniform(-1, 1)
            px = x + u * width * 0.45
            py = top + height * 0.3 * u ** 2 + self.rng.uniform(0, height * 0.3)
            light = np.clip(0.45 + 0.6 * u - 0.3 * (py - top) / height + self.rng.normal(0, 0.15), 0, 1)
            col = cols[min(int(light * 4), 3)]
            self.dab(px, py, 5, 12, self.rng.normal(0, 0.15), col, self.rng.uniform(0.5, 0.85))

    def meadow_details(self):
        k = self.k
        mm = self.meadow_mask
        drift = self.fbm(self.H, self.W, [140, 45], [0.7, 0.3])

        def sample(n, y_min, power, lo=0.0, hi=1.0):
            out, tries = [], 0
            while len(out) < n and tries < n * 60:
                tries += 1
                x = self.rng.uniform(-10, DW + 10)
                y = y_min + (DH + 10 - y_min) * self.rng.uniform(0, 1) ** power
                xi, yi = int(np.clip(x * k, 0, self.W - 1)), int(np.clip(y * k, 0, self.H - 1))
                y2 = min(yi + int(4 * k), self.H - 1)
                if mm[yi, xi] > 0.5 and mm[y2, xi] > 0.5 and lo <= drift[yi, xi] <= hi:
                    out.append((x, y))
            return out

        def persp(y):
            return 0.25 + 2.2 * smoothstep(430, 820, y) ** 1.6

        T = self.T
        if T["winter"]:
            # snow: soft blue shadows, a few dry stalks
            for x, y in sample(int(1400 * k + 300), 430, 0.8):
                sc = persp(y)
                self.dab(x, y, self.rng.uniform(10, 24) * sc, 2.0 * sc, self.rng.normal(0, 0.1), "#c6d3e5", self.rng.uniform(0.25, 0.5))
            for x, y in sample(int(700 * k + 150), 480, 0.7, 0.45, 1.0):
                sc = persp(y)
                pts = self.curve(x, y, sc * self.rng.uniform(8, 20), -math.pi / 2 + self.rng.normal(0, 0.3), self.rng.normal(0, 0.6), n=5)
                self.ribbon(pts, 1.1 * sc, 0.2, ["#a8966c", "#8d7c58", "#c2b183"][self.rng.integers(3)], self.rng.uniform(0.5, 0.85))
            return
        # painterly grass: horizontal dabs, then blades
        for x, y in sample(int(5000 * k + 800), 420, 0.8):
            sc = persp(y)
            col = T["grass_dabs"][self.rng.integers(len(T["grass_dabs"]))]
            self.dab(x, y, self.rng.uniform(5, 10) * sc, 2.2 * sc, self.rng.normal(0, 0.2), col, self.rng.uniform(0.35, 0.7))
        for x, y in sample(int(4500 * k + 800), 440, 0.7):
            sc = persp(y)
            ln = sc * self.rng.uniform(6, 16) * (1.3 if T["flowers"] == "summer" else 1)
            col = T["grass"][self.rng.integers(len(T["grass"]))]
            pts = self.curve(x, y, ln, -math.pi / 2 + self.rng.normal(0, 0.25), self.rng.normal(0, 0.5), n=5)
            self.ribbon(pts, 1.4 * sc, 0.2, col, self.rng.uniform(0.3, 0.65))

        def daisies(n, lo, hi):
            for x, y in sample(n, 560, 0.7, lo, hi):
                sc = persp(y)
                self.dab(x, y, 3.4 * sc, 2.2 * sc, self.rng.normal(0, 0.25), "#fbfaf4", 0.95, jitter=0.015)
                if sc > 0.7:
                    self.dab(x + 0.3 * sc, y + 0.2 * sc, 1.0 * sc, 0.9 * sc, 0, "#e6b62b", 0.95, flat=True)

        def specks(n, y_min, lo, hi, col, rx, ry, alpha=0.9, power=0.85, tilt=0.3):
            for x, y in sample(n, y_min, power, lo, hi):
                sc = persp(y)
                ang = self.rng.normal(0, tilt) if tilt else 0
                self.dab(x, y, rx * sc, ry * sc, ang, col, alpha)

        mode = T["flowers"]
        if mode == "spring":
            specks(int(500 * k + 120), 430, 0.0, 0.38, "#f2cf3a", 2.4, 2.0, power=0.9, tilt=0)
            specks(int(160 * k + 40), 520, 0.4, 0.6, "#c788b6", 2.6, 2.6, 0.8, power=0.8, tilt=0)
            daisies(int(900 * k + 160), 0.62, 1.0)
        elif mode == "summer":
            specks(int(260 * k + 60), 430, 0.4, 1.0, "#f2cf3a", 2.2, 1.9)
            specks(int(420 * k + 100), 470, 0.0, 0.3, "#d83a2a", 3.4, 2.8, 0.92)
            specks(int(260 * k + 60), 500, 0.34, 0.55, "#4b6fd0", 2.8, 2.4, 0.9)
            daisies(int(600 * k + 120), 0.66, 1.0)
        elif mode == "autumn":
            specks(int(700 * k + 160), 470, 0.0, 1.0, "#c8642e", 3.2, 1.6, 0.85)
            specks(int(400 * k + 100), 470, 0.0, 1.0, "#e2a23e", 3.0, 1.5, 0.85)
            specks(int(200 * k + 50), 520, 0.6, 1.0, "#8f6cc4", 2.6, 2.4, 0.85)
            specks(int(300 * k + 80), 450, 0.3, 0.7, "#ddd0a4", 2.0, 2.0, 0.8)

    def irises(self):
        if not self.T["irises"]:
            return
        for i in range(9):
            x = 40 + i * 42 + self.rng.normal(0, 14)
            base = 812
            h = self.rng.uniform(110, 175)
            for _ in range(5):
                pts = self.curve(x + self.rng.normal(0, 6), base, h * self.rng.uniform(0.6, 1.0),
                                 -math.pi / 2 + self.rng.normal(0, 0.18), self.rng.normal(0, 0.25), n=10)
                self.ribbon(pts, 6.5, 0.5, ["#4f7d4a", "#6c9a55", "#3d6845"][self.rng.integers(3)], 0.9)
            fx, fy = x + self.rng.normal(0, 4), base - h * 0.95
            for a in np.linspace(0, 2 * math.pi, 5, endpoint=False) + self.rng.uniform(0, 1):
                self.dab(fx + math.cos(a) * 7, fy + math.sin(a) * 5, 8.5, 4.2, a, "#6c55b8", 0.92, irr=0.25)
            for a in np.linspace(0, 2 * math.pi, 3, endpoint=False):
                self.dab(fx + math.cos(a) * 3, fy - 6 + math.sin(a) * 3, 6, 3, a - 1.2, "#9a86dc", 0.9, irr=0.25)
            self.dab(fx, fy, 2.4, 2.0, 0, "#f0c64a", 0.95)

    def gnarl(self, x, y, length, ang, bend, n=20, wobble=0.12):
        pts = []
        for i in range(n):
            pts.append((x, y))
            x += math.cos(ang) * length / (n - 1)
            y += math.sin(ang) * length / (n - 1)
            ang += bend / n + self.rng.normal(0, wobble)
        return pts

    def blossom_branch(self):
        clusters = []
        mode = self.T["branch"]

        def grow(x, y, length, ang, width, depth):
            pts = self.gnarl(x, y, length, ang, self.rng.normal(0.05, 0.2), n=max(6, int(length / 22)))
            self.ribbon(pts, width, max(width * 0.25, 1.2), "#4a3c35", 0.96)
            self.ribbon([(px, py - width * 0.18) for px, py in pts], width * 0.35, 0.6, "#7d6a5e", 0.5)
            if mode == "snow":
                self.ribbon([(px, py - width * 0.45) for px, py in pts], width * 0.55, 0.5, "#fbfcfd", 0.92, jitter=0.005)
            if depth == 0 or length < 50:
                clusters.extend(pts[len(pts) // 3::2])
                clusters.append(pts[-1])
                return
            for i in range(2, len(pts) - 1, max(2, len(pts) // 4)):
                px, py = pts[i]
                da = self.rng.uniform(0.3, 0.9) * (1 if self.rng.uniform() < 0.45 else -1)
                grow(px, py, length * self.rng.uniform(0.35, 0.6), ang + da, width * 0.5, depth - 1)
            clusters.append(pts[-1])

        grow(-40, 100, 820, -0.12, 30, 2)
        grow(-40, 215, 360, -0.05, 12, 1)
        if mode == "snow":
            return
        if mode in ("apples", "autumn"):
            leaf = (["#4f8236", "#6a9c40", "#8ab64e", "#3f6e30"] if mode == "apples"
                    else ["#d88a32", "#c8642e", "#e8b84a", "#a8452a", "#b99a3c"])
            for cx, cy in clusters:
                if cx < -10 or cy > 330:
                    continue
                for _ in range(self.rng.integers(30, 50) if mode == "apples" else self.rng.integers(10, 22)):
                    px, py = cx + self.rng.normal(0, 22), cy + self.rng.normal(0, 15)
                    self.dab(px, py, self.rng.uniform(7, 11), self.rng.uniform(3, 4.5), self.rng.uniform(0, math.pi),
                             leaf[self.rng.integers(len(leaf))], 0.92)
                if self.rng.uniform() < (0.45 if mode == "apples" else 0.3):
                    ax, ay = cx + self.rng.normal(0, 10), cy + self.rng.uniform(6, 16)
                    self.dab(ax, ay, 8, 7.5, 0, "#c43c2c", 0.97, flat=True, jitter=0.02)
                    self.dab(ax + 2.5, ay - 2.5, 2.6, 2.0, 0, "#f29a76", 0.9, flat=True, jitter=0.01)
            return
        for cx, cy in clusters:
            if cx < -10 or cy > 330:
                continue
            for _ in range(self.rng.integers(55, 85)):
                px, py = cx + self.rng.normal(0, 24), cy + self.rng.normal(0, 17)
                if self.rng.uniform() < 0.14:
                    self.dab(px, py, 8, 3.4, self.rng.uniform(0, math.pi), ["#8fb24a", "#a9c45a"][self.rng.integers(2)], 0.9)
                    continue
                col = ["#fffdf8", "#fcf4f2", "#f7e2e6", "#fdf9ee", "#f3d6de"][self.rng.integers(5)]
                r = self.rng.uniform(5, 10)
                self.dab(px, py, r, r * 0.85, self.rng.uniform(0, 3), col, 0.95, jitter=0.012)
                if self.rng.uniform() < 0.3:
                    self.dab(px - r * 0.4, py + r * 0.45, r * 0.6, r * 0.4, 0, "#d7cfdb", 0.55, jitter=0.01)
                if self.rng.uniform() < 0.3:
                    self.dab(px, py, 1.2, 1.2, 0, "#d9a93f", 0.95, flat=True)
        for _ in range(45):
            self.dab(self.rng.uniform(150, 1300), self.rng.uniform(120, 560), 2.8, 1.7,
                     self.rng.uniform(0, math.pi), "#fbf1f1", 0.85, jitter=0.01)

    def ripples(self):
        lm = self.lake_mask > 0.9
        n, tries = 0, 0
        while n < 420 and tries < 20000:
            tries += 1
            x = self.rng.uniform(560, DW)
            y = SHORE + 6 + (660 - SHORE) * self.rng.uniform(0, 1) ** 1.2
            xi, yi = int(x * self.k), int(y * self.k)
            if yi >= self.H or xi >= self.W or not lm[yi, xi]:
                continue
            n += 1
            s = 0.5 + 1.5 * (y - SHORE) / 140
            glint = np.exp(-((x - 1960) / 170) ** 2)
            if self.rng.uniform() < 0.12 + 0.75 * glint:
                self.dab(x, y, self.rng.uniform(6, 20) * s, 1.1 * s, 0, "#fbfcf6", self.rng.uniform(0.45, 0.9), jitter=0.01)
            else:
                self.dab(x, y, self.rng.uniform(10, 34) * s, 1.0 * s, 0, "#4e83ad", self.rng.uniform(0.12, 0.3))
        for _ in range(60):
            x, y = self.rng.uniform(1650, 2300), self.rng.uniform(598, 650)
            yi, xi = min(int(y * self.k), self.H - 1), min(int(x * self.k), self.W - 1)
            if not lm[yi, xi] or not self.T["lilies"]:
                continue
            s = 0.6 + (y - 598) / 50
            self.dab(x, y, 11 * s, 3.2 * s, 0, ["#6f9a52", "#8db265", "#557f43"][self.rng.integers(3)], 0.9)
            if self.rng.uniform() < 0.35:
                self.dab(x + 2, y - 2.5 * s, 3.6 * s, 2.2 * s, 0, "#fbf8f2", 0.95, jitter=0.01)

    def extras(self):
        mode = self.T["extra"]
        if mode == "leaves":
            for _ in range(150):
                x, y = self.rng.uniform(0, DW), self.rng.uniform(40, 760)
                self.dab(x, y, self.rng.uniform(3, 6), self.rng.uniform(1.6, 2.8), self.rng.uniform(0, math.pi),
                         ["#c8642e", "#e2a23e", "#a8452a", "#d88a32"][self.rng.integers(4)], 0.9)
        elif mode == "snowfall":
            for _ in range(2200):
                x, y = self.rng.uniform(0, DW), self.rng.uniform(0, DH)
                r = self.rng.uniform(0.8, 2.2) * (1 + 1.2 * self.rng.uniform() ** 6)
                self.dab(x, y, r, r, 0, "#ffffff", self.rng.uniform(0.55, 0.95), flat=True, jitter=0.0)

    def grade(self):
        g = self.T["grade"]
        if not g:
            return
        c = self.c
        lum = (c @ np.array([0.299, 0.587, 0.114], np.float32))[..., None]
        c = lum + (c - lum) * g["sat"]
        c = c * (1 + g["warm"] * lum ** 1.5 * np.array([0.10, 0.04, -0.08], np.float32))
        c = c + g["cool"] * (1 - lum) ** 2 * np.array([-0.03, -0.005, 0.04], np.float32)
        if g.get("glow"):
            sun = np.exp(-(((self.xs - g.get("sx", 2050)) / 700) ** 2 + ((self.ys - g.get("sy", 150)) / 420) ** 2))[..., None]
            c = 1 - (1 - c) * (1 - g["glow"] * sun * np.array([1.0, 0.82, 0.5], np.float32))
        self.c = np.clip(c, 0, 1).astype(np.float32)

    def cirrus(self):
        for _ in range(14):
            x, y = self.rng.uniform(300, 2400), self.rng.uniform(30, 160)
            pts = self.curve(x, y, self.rng.uniform(120, 300), -0.25 + self.rng.normal(0, 0.06), self.rng.normal(0, 0.15), n=10)
            self.ribbon(pts, self.rng.uniform(3, 7), 0.5, "#f7f9fb", self.rng.uniform(0.18, 0.35), jitter=0.005)

    def finish(self, edge):
        fine = self.fbm(self.H, self.W, [1.5, 4], [0.6, 0.4])
        self.c *= (0.955 + 0.045 * fine)[..., None]
        if edge == "deckle":
            n = self.fbm(self.H, self.W, [60, 18, 5], [0.5, 0.35, 0.15])
            inset = (14 + 22 * n)
            dist = np.minimum.reduce([self.xs + 0 * self.ys, DW - self.xs + 0 * self.ys,
                                      self.ys + 0 * self.xs, DH - self.ys + 0 * self.xs])
            m = smoothstep(inset - 3, inset + 3, dist)[..., None]
            self.deckle_m = m[..., 0]
            self.c = self.c * m + self.paper * (1 - m)

    # ------------------------------------------------------------------ run
    def track(self, name):
        """Label the pixels that this step changed (no RNG use, so the painting is unchanged)."""
        if self.labels is None:
            return
        img = getattr(self, "img", None)
        cur = np.asarray(img, np.float32)[..., :3] / 255 if img is not None else self.c.copy()
        if name == "sky":
            sky = self.sky_mask > 0.5
            self.labels[sky] = 1
            self.labels[sky & (self.cloud_field > 0.5)] = 2
        elif name in TRACK:
            changed = np.abs(cur - self.prev).max(2) > 0.02
            if name == "meadow":      # the crest glaze also tints the sky above the hill
                changed &= self.meadow_mask > 0.5
            self.labels[changed] = TRACK[name]
            if name == "near alps":   # snow is paper the mountain washes left white
                self.labels[(self.labels == 0) & (np.broadcast_to(self.ys, self.labels.shape) < 545)] = 5
        elif name == "finish" and getattr(self, "deckle_m", None) is not None:
            self.labels[self.deckle_m < 0.5] = 0
        self.prev = cur

    def paint(self, edge="deckle", log=print, labels=False):
        t0 = time.time()
        self.labels = np.zeros((self.H, self.W), np.uint8) if labels else None
        self.prev = self.c.copy()

        def step(name):
            log(f"  {time.time() - t0:5.1f}s  {name}")
            self.track(name)
        self.use("meadow-shape")
        self.meadow_shape()
        self.not_meadow = 1 - smoothstep(0.4, 0.9, gaussian_filter(self.meadow_mask, 2 * self.k))
        self.use("peaks")
        far_p = self.peaks([90, 420, 560, 690, 1000, 1330, 1450, 1570, 1960, 2150, 2260],
                           [120, 175, 220, 185, 125, 205, 250, 200, 140, 205, 175], 170)
        far_p += [(260, 95, 260, 260), (850, 105, 300, 260), (1780, 110, 260, 300), (2440, 130, 260, 200)]
        near_p = self.peaks([200, 760, 1150, 1700, 2030, 2420],
                            [70, 95, 80, 85, 105, 75], 260)
        far = self.ridge(far_p, 470, 10)
        near = self.ridge(near_p, 505, 7)
        env = np.minimum(np.interp(self.xs[0], *far), np.interp(self.xs[0], *near))[None, :]
        self.use("sky")
        self.sky_mask = smoothstep(env + 4, env - 3, self.ys)
        self.sky(self.sky_mask); step("sky")
        self.use("far-alps")
        self.mountains(far, far_p, 470, *self.T["far"], 95 * self.T["snow"], 0.6); step("far alps")
        self.use("near-alps")
        self.mountains(near, near_p, 505, *self.T["near"], 55 * self.T["snow"], 0.5, layers=24); step("near alps")
        self.use("hills")
        fx1, fy1 = self.hills(478, 9, 220, self.T["hill_far"], 380, 2440, 560); step("far hills")
        fx2, fy2 = self.hills(500, 7, 160, self.T["hill_near"], 520, 2440, 560, opacity=0.065); step("near hills")
        self.to_pil()
        self.use("forest")
        self.forest(fx1, fy1, 24, 0.55, self.T["forest_far"], 1400, (0.45, 0.75)); step("far forest")
        self.forest(fx2, fy2, 18, 0.8, self.T["forest_near"], 1300); step("near forest")
        self.use("village")
        self.village(); step("village")
        self.from_pil()
        self.use("lake")
        self.lake(); step("lake")
        self.use("meadow")
        self.meadow(); step("meadow")
        self.to_pil()
        self.use("ripples")
        self.ripples(); step("ripples")
        self.use("trees")
        for x, b, h, w in [(210, 452, 175, 150), (395, 446, 150, 125)]:
            self.tree(x, b, h, w, self.T["crown"])
        self.spruce(300, 455, 160, 60, ["#2f5140", "#456c4f"])
        self.tree(2000, 658, 230, 170, self.T["crown_small"], n=550)
        self.tree(2170, 662, 360, 290, self.T["crown_big"], lean=0.03, n=1100)
        self.willow(2340, 672, 380, 260)
        step("trees")
        self.use("meadow-details")
        self.meadow_details(); step("meadow details")
        self.use("irises")
        self.irises(); step("irises")
        self.use("blossoms", self.branch_seed)
        self.blossom_branch(); step("blossoms")
        self.use("extras")
        self.extras()
        self.from_pil()
        self.grade()
        self.use("finish")
        self.finish(edge); step("finish")

    def save(self, path_base, widths=(2400, 1200), arr=None, avif_q=60, webp_q=82):
        """Write the web files. arr: another 2400x800 picture (float 0..1) to export instead of the painting."""
        src = self.c if arr is None else arr
        img = Image.fromarray((np.clip(src, 0, 1) * 255).astype(np.uint8))
        out = []

        def write(im, name):
            for ext, kw in (("avif", {"quality": avif_q}), ("webp", {"quality": webp_q, "method": 6}), ("jpg", {"quality": 85})):
                if ext == "jpg" and name != "1200":
                    continue  # one JPEG is enough as the fallback for old browsers
                path = f"{path_base}-{name}.{ext}"
                im.save(path, **kw)
                out.append(path)

        for w in widths:
            if w <= self.W:
                write(img if w == self.W else img.resize((w, w * DH // DW), Image.LANCZOS), str(w))
        # mobile: the right part of the painting (church, lake, trees) at about 5:3
        k = self.k
        x0 = int(1080 * k)
        arr = src[:, x0:].copy()
        self.use("mobile-edge")
        n = self.n1(self.H, max(20 * k, 2)) * 0.6 + self.n1(self.H, max(6 * k, 1.5)) * 0.4
        inset = (24 + 9 * n)[:, None] * k
        m = smoothstep(inset - 3 * k, inset + 3 * k, np.arange(arr.shape[1], dtype=np.float32)[None, :])[..., None]
        arr = arr * m + self.paper * (1 - m)
        crop = Image.fromarray((np.clip(arr, 0, 1) * 255).astype(np.uint8))
        write(crop.resize((1000, int(1000 * crop.height / crop.width)), Image.LANCZOS), "m1000")
        return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--width", type=int, default=2400)
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--edge", choices=["deckle", "full"], default="deckle")
    ap.add_argument("--out", default="garden/painting")
    ap.add_argument("--theme", choices=sorted(THEMES), default="spring")
    ap.add_argument("--branch", type=int, default=1, help="variant of the blossom branch")
    ap.add_argument("--png", help="also write a PNG preview here")
    ap.add_argument("--export", help="do not paint: export this 2400x800 PNG (e.g. a style render) as web files to --out")
    ap.add_argument("--avif-q", type=int, default=60)
    ap.add_argument("--webp-q", type=int, default=82)
    ap.add_argument("--labels", help="also write the label map here (8-bit PNG, values index LABELS) + .json legend")
    a = ap.parse_args()
    p = Painter(a.width, a.seed, a.branch, a.theme)
    if a.export:
        arr = np.asarray(Image.open(a.export).convert("RGB"), np.float32) / 255
        assert arr.shape == (p.H, p.W, 3), (arr.shape, p.H, p.W)
        for f in p.save(a.out, widths=(a.width, a.width // 2), arr=arr, avif_q=a.avif_q, webp_q=a.webp_q):
            print("wrote", f)
        return
    p.paint(a.edge, labels=bool(a.labels))
    if a.labels:
        Image.fromarray(p.labels).save(a.labels)
        pathlib.Path(a.labels).with_suffix(".json").write_text(json.dumps(dict(enumerate(LABELS)), indent=1))
        print("labels", a.labels)
    if a.png:
        Image.fromarray((np.clip(p.c, 0, 1) * 255).astype(np.uint8)).save(a.png)
        print("preview", a.png)
    else:
        for f in p.save(a.out, widths=(a.width, a.width // 2)):
            print("wrote", f)


if __name__ == "__main__":
    main()
