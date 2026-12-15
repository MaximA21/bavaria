#!/usr/bin/env python3
"""Paint the garden-link icons (4 subjects x 2 styles) with the garden painting's stroke engines.

    python3 paint_icons.py                 # all 8 icons + sheet.png
    python3 paint_icons.py gnome snail     # only some subjects (sheet is rebuilt from what exists)
    python3 paint_icons.py --flat          # flat label previews only (flat-<subject>.png)

Flat shapes come from icon_shapes.py (768x768 label maps). They are painted with the stroke
rasteriser, tracing and bristle code of tools/styles/_strokelib.py and impressionist.py (imported,
not modified). Output: <subject>-<monet|van-gogh>.png (RGBA, alpha from the brushed shape edge).
Deterministic: every (subject, style) has a fixed seed.
"""
import pathlib
import sys
import types

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage as ndi

HERE = pathlib.Path(__file__).resolve().parent
TOOLS = HERE.parent / "styles"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(TOOLS))
# _strokelib imports `common`, which wants env vars for the landscape; we never use its loaders.
sys.modules.setdefault("common", types.ModuleType("common"))

import _strokelib as sl  # noqa: E402
from _strokelib import Canvas, layer, ramp, jitter_hsv, saturate, compose  # noqa: E402
from impressionist import rgb2hsv, hsv2rgb, lum_of, smooth_noise  # noqa: E402
import icon_shapes  # noqa: E402

SIZE = 768
SUBJECTS = list(icon_shapes.SUBJECTS)
STYLES = ["monet", "van-gogh"]
SEEDS = {(s, st): 100 + 17 * i + 5 * j for i, s in enumerate(SUBJECTS) for j, st in enumerate(STYLES)}


def hex3(h):
    return np.array([int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)], np.float32)


# ----------------------------------------------------------------------------- scene
class IconScene:
    """Duck-types the pieces of _strokelib.Scene that Canvas / layer / trace use."""

    def __init__(self, L, parts, seed, warp=3.2):
        rng = np.random.default_rng(seed)
        self.H = self.W = SIZE
        yy, xx = np.mgrid[0:SIZE, 0:SIZE].astype(np.float32)
        self.xx, self.yy = xx, yy
        # brushed, slightly wobbly edges: warp the label map with smooth noise
        dx = warp * smooth_noise(L.shape, 9, rng) + 0.9 * smooth_noise(L.shape, 3, rng)
        dy = warp * smooth_noise(L.shape, 9, rng) + 0.9 * smooth_noise(L.shape, 3, rng)
        self.G = ndi.map_coordinates(L, [yy + dy, xx + dx], order=0, mode="nearest").astype(np.uint8)
        self.parts = parts
        self.inside = self.G > 0
        idx = ndi.distance_transform_edt(~self.inside, return_distances=False, return_indices=True)
        self.Gf = self.G[idx[0], idx[1]]  # nearest label everywhere (for the ground)
        # flat colours with top-left light: lit = blurred-mask gradient along the light direction
        flat = np.zeros((SIZE, SIZE, 3), np.float32)
        for lab, p in parts.items():
            m = (self.Gf == lab)
            flat[m] = hex3(p["col"])
            mb = ndi.gaussian_filter((self.G == lab).astype(np.float32), 13)
            gy, gx = np.gradient(mb)
            lit = (gx + gy) * 0.7071
            sc = np.percentile(np.abs(lit[self.G == lab]), 95) + 1e-6 if (self.G == lab).any() else 1
            lit = np.clip(lit / sc, -1, 1)
            flat[m] *= (1 + 0.26 * lit[m])[:, None]
        self.src = np.clip(flat, 0, 1)
        self.lum = lum_of(self.src)
        self.lo, self.hi, self.med = {}, {}, {}
        for lab in parts:
            v = self.lum[self.G == lab]
            if len(v):
                self.lo[lab], self.hi[lab], self.med[lab] = np.percentile(v, 4), np.percentile(v, 96), np.median(v)
        self._ref, self._clip = {}, {}

    def ref(self, sigma):
        k = round(sigma, 1)
        if k not in self._ref:
            self._ref[k] = ndi.gaussian_filter(self.src, (k, k, 0)).astype(np.float32)
        return self._ref[k]

    def clip(self, g):
        if g not in self._clip:
            m = ndi.gaussian_filter((self.G == g).astype(np.float32), 0.7)
            self._clip[g] = np.clip((m - 0.3) / 0.4, 0, 1).astype(np.float32)
        return self._clip[g]


# ----------------------------------------------------------------------------- direction field
def direction_field(S, rng, swirl, noise_amp):
    N = lambda s: smooth_noise((SIZE, SIZE), s, rng)
    per = {}
    for lab, p in S.parts.items():
        m = (S.G == lab)
        mode = p["dir"]
        if isinstance(mode, tuple) and mode[0] == "angle":
            th = np.full((SIZE, SIZE), mode[1], np.float32) + noise_amp * 0.5 * N(10)
        elif isinstance(mode, tuple) and mode[0] == "axis":
            ang = np.arctan2(mode[4] - mode[2], mode[3] - mode[1])
            th = np.full((SIZE, SIZE), ang, np.float32) + noise_amp * 0.5 * N(10)
        else:
            mb = ndi.gaussian_filter(m.astype(np.float32), 8)
            gy, gx = np.gradient(mb)
            th = np.arctan2(gx, -gy).astype(np.float32)       # tangent: rings round the shape
            th = th + swirl + noise_amp * N(7)
        per[lab] = th
    return compose(S, per, default=0.0, smooth=1.5)


# ----------------------------------------------------------------------------- colours
def label_rows(S, seeds):
    xi, yi = seeds[:, 0].astype(int), seeds[:, 1].astype(int)
    return S.G[yi, xi], xi, yi


def monet_cols(S, rng):
    violet = np.array([0.50, 0.38, 0.74], np.float32)
    yellow = np.array([1.00, 0.90, 0.52], np.float32)
    cyan = np.array([0.55, 0.85, 0.92], np.float32)

    def f(seeds, refs):
        lab, xi, yi = label_rows(S, seeds)
        c = refs.copy()
        n = len(c)
        c = jitter_hsv(c, rng, 0.022, 0.14, 0.07)
        lum = lum_of(c)
        med = np.array([S.med.get(int(l), 0.5) for l in lab])
        shadow = lum < med - 0.02
        tgt = np.where(shadow[:, None], violet, yellow)
        alt = rng.random(n) < 0.18
        tgt = np.where((alt & shadow)[:, None], cyan * 0.8, tgt)
        m = rng.uniform(0.12, 0.38, n)[:, None] * (rng.random(n) < 0.62)[:, None]
        return np.clip(c * (1 - m) + tgt * m, 0, 1).astype(np.float32)
    return f


def vg_cols(S, rng):
    accent_y = np.array([0.96, 0.83, 0.37], np.float32)
    accent_b = np.array([0.16, 0.30, 0.66], np.float32)

    def f(seeds, refs):
        lab, xi, yi = label_rows(S, seeds)
        out = refs.copy()
        lm = lum_of(refs)
        for l in np.unique(lab):
            sel = lab == l
            stops = np.array([hex3(h) for h in S.parts[int(l)]["ramp"]], np.float32)
            lo, hi = S.lo[int(l)], S.hi[int(l)]
            t = np.clip((lm[sel] - lo) / (hi - lo + 1e-6), 0, 1)
            out[sel] = ramp(stops, t, rng, 0.17)
        out = jitter_hsv(out, rng, 0.012, 0.08, 0.05)
        u = rng.random(len(out))
        acc = np.where((rng.random(len(out)) < 0.5)[:, None], accent_y, accent_b)
        out = np.where((u < 0.07)[:, None], out * 0.6 + acc * 0.4, out)
        return np.clip(out, 0, 1).astype(np.float32)
    return f


# ----------------------------------------------------------------------------- strokes around the edge
def edge_strokes(S, cv, rng, col_fn, radius, length, keep, outward=0.0, width_fn=None, tone=0.12,
                 dry=0.2, op=1.0, labels=None, outer_only=False):
    """Strokes along part boundaries (g=None so they cross the boundary). col_fn(label, n)->(n,3)."""
    bg = ndi.binary_dilation(~S.inside, iterations=2)
    for lab in (labels if labels is not None else S.parts):
        m = (S.G == lab)
        if not m.any():
            continue
        edge = m & ~ndi.binary_erosion(m, iterations=1)
        if outer_only:
            edge &= bg
        ys, xs = np.nonzero(edge)
        if len(ys) == 0:
            continue
        sel = rng.permutation(len(ys))[: max(1, int(len(ys) * keep))]
        mb = ndi.gaussian_filter(m.astype(np.float32), 2.5)
        gy, gx = np.gradient(mb)
        for i in sel:
            y, x = ys[i], xs[i]
            gxx, gyy = gx[y, x], gy[y, x]
            nn = np.hypot(gxx, gyy)
            if nn < 1e-4:
                continue
            nx_, ny_ = -gxx / nn, -gyy / nn          # outward normal
            tx_, ty_ = -ny_, nx_
            outer = bool(bg[y, x])
            rr = radius(outer) if callable(radius) else radius
            L = length * rng.uniform(0.6, 1.2) / 2
            off = (outward * rr if outer else 0.0) * rng.uniform(0.2, 1.0)
            cx, cy = x + nx_ * off, y + ny_ * off
            bend = rng.normal(0, 1.5)
            pts = np.array([[cx - tx_ * L, cy - ty_ * L], [cx + nx_ * bend, cy + ny_ * bend],
                            [cx + tx_ * L, cy + ty_ * L]], np.float32)
            col = col_fn(int(lab), x, y, outer)
            cv.stroke(pts, rr * rng.uniform(0.85, 1.15), col, op, int(rng.integers(0, 160)), dry, 0.5,
                      g=None, tone=tone, hgt=0.9)


# ----------------------------------------------------------------------------- painters
def paint(subject, style):
    seed = SEEDS[(subject, style)]
    rng = np.random.default_rng(seed)
    L, parts = icon_shapes.SUBJECTS[subject]()
    S = IconScene(L, parts, seed)
    all_labels = tuple(parts)

    if style == "monet":
        field = direction_field(S, rng, swirl=0.25, noise_amp=0.9)
        cf = monet_cols(S, rng)
        ground = sl.saturate(S.ref(6), 1.05) * 0.93
        cv = Canvas(S, ground, seed)
        P = dict(tone=0.14, hgt=1.0, ridge=1.0)
        layer(S, cv, all_labels, 14, 11.5, 52, field, cf, rng, ref_sigma=7, fc=0.7, dry=(0.1, 0.4), **P)
        layer(S, cv, all_labels, 8.5, 7.0, 30, field, cf, rng, ref_sigma=4, fc=0.7, p=0.95, dry=(0.1, 0.45), **P)
        layer(S, cv, all_labels, 6, 4.3, 16, field, cf, rng, ref_sigma=2.2, fc=0.7, p=0.8, dry=(0.1, 0.5), **P)

        def ecol(lab, x, y, outer):
            c = S.ref(4)[int(np.clip(y, 0, SIZE - 1)), int(np.clip(x, 0, SIZE - 1))]
            return np.clip(c * rng.uniform(0.92, 1.05, 3), 0, 1)
        edge_strokes(S, cv, rng, ecol, 5.2, 22, 0.2, outward=0.7, outer_only=True, dry=0.3)
        out = cv.finish(shade=0.10, weave=0.008)
    else:
        field = direction_field(S, rng, swirl=0.55, noise_amp=0.7)
        cf = vg_cols(S, rng)
        ground = sl.saturate(S.ref(6), 1.2) * 0.72
        cv = Canvas(S, ground, seed)
        P = dict(tone=0.2, hgt=1.0, ridge=1.0)
        layer(S, cv, all_labels, 12, 9.5, 120, field, cf, rng, ref_sigma=6, fc=0.8, dry=(0.1, 0.4), **P)
        layer(S, cv, all_labels, 8, 6.2, 64, field, cf, rng, ref_sigma=3.5, fc=0.8, p=0.95, dry=(0.1, 0.45), **P)
        layer(S, cv, all_labels, 6, 3.9, 28, field, cf, rng, ref_sigma=2, fc=0.8, p=0.8, dry=(0.1, 0.5), **P)

        def dark(lab, x, y, outer):
            return np.clip(np.array([0.07, 0.11, 0.38], np.float32) * rng.uniform(0.8, 1.25, 3), 0, 1)
        # inner boundaries: thin dark-blue lines; outer silhouette: chunkier, pushed slightly outward
        edge_strokes(S, cv, rng, dark, lambda outer: 6.0 if outer else 3.8, 30, 0.22, outward=0.55,
                     op=0.95, dry=0.15, tone=0.1)
        out = cv.finish(shade=0.15, weave=0.008)

    # alpha: brushed edge = footprint of the strokes (height map) joined with the warped shape
    soft = ndi.gaussian_filter(S.inside.astype(np.float32), 0.9)
    cov = np.clip(ndi.gaussian_filter(cv.h, 0.6) * 5.0, 0, 1)
    alpha = np.clip(np.maximum(soft, cov), 0, 1)
    alpha = np.where(alpha < 0.04, 0, alpha)
    rgba = np.concatenate([np.clip(out, 0, 1), alpha[..., None]], -1)
    return Image.fromarray((rgba * 255 + 0.5).astype(np.uint8))


def flat_preview(subject):
    L, parts = icon_shapes.SUBJECTS[subject]()
    rgb = np.full((SIZE, SIZE, 3), 255, np.uint8)
    for lab, p in parts.items():
        rgb[L == lab] = (hex3(p["col"]) * 255).astype(np.uint8)
    return Image.fromarray(rgb)


# ----------------------------------------------------------------------------- contact sheet
def load_font(size):
    for f in ("/System/Library/Fonts/Supplemental/Times New Roman.ttf", "/System/Library/Fonts/Times.ttc"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            pass
    return ImageFont.load_default()


def on_white(im, size):
    sm = im.resize((size, size), Image.LANCZOS)
    bg = Image.new("RGBA", sm.size, (255, 255, 255, 255))
    return Image.alpha_composite(bg, sm).convert("RGB")


def make_sheet(path):
    font = load_font(18)
    small = load_font(15)
    label = "Digital garden"
    tw = int(ImageDraw.Draw(Image.new("RGB", (1, 1))).textlength(label, font=font))
    col_w = 256 + 24 + 64 + 24 + 40 + 6 + tw + 24
    row_h = 256 + 36
    W = 24 + 2 * col_w + 24
    H = 20 + len(SUBJECTS) * row_h
    sheet = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(sheet)
    for r, sub in enumerate(SUBJECTS):
        y0 = 20 + r * row_h
        for c, st in enumerate(STYLES):
            p = HERE / f"{sub}-{st}.png"
            if not p.exists():
                continue
            im = Image.open(p).convert("RGBA")
            x = 24 + c * col_w
            sheet.paste(on_white(im, 256), (x, y0))
            d.text((x, y0 + 258), f"{sub} / {st}", font=small, fill=(120, 120, 120))
            x += 256 + 24
            sheet.paste(on_white(im, 64), (x, y0 + 96))
            x += 64 + 24
            # inline: icon 40 px, then the link text in 18 px Times, underlined
            sheet.paste(on_white(im, 40), (x, y0 + 106))
            tx, ty = x + 40 + 6, y0 + 106 + 20
            d.text((tx, ty), label, font=font, fill="black", anchor="lm")
            asc, desc = font.getmetrics()
            uy = ty + (asc - desc) // 2 + 4
            d.line((tx, uy, tx + tw, uy), fill="black", width=1)
    sheet.save(path)


def main():
    args = sys.argv[1:]
    if "--flat" in args:
        for s in SUBJECTS:
            flat_preview(s).save(HERE / f"flat-{s}.png")
        return
    subs = [a for a in args if a in SUBJECTS] or SUBJECTS
    for s in subs:
        for st in STYLES:
            im = paint(s, st)
            im.save(HERE / f"{s}-{st}.png")
            print("wrote", f"{s}-{st}.png", flush=True)
    make_sheet(HERE / "sheet.png")


if __name__ == "__main__":
    main()
