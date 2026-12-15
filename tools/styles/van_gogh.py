#!/usr/bin/env python3
"""Van Gogh (1888-90): swirling flow fields, long rhythmic impasto strokes, complementary
yellow/blue, dark contour accents."""
import numpy as np
from scipy import ndimage as ndi

import _strokelib as sl
from _strokelib import (Scene, Canvas, layer, pick, hexc, compose, structure_theta, smooth_noise,
                        saturate, jitter_hsv)
import common

rng = np.random.default_rng(1888)
with common.Timer() as T:
    S = Scene()
    H, W = S.H, S.W
    xx, yy = S.xx, S.yy
    N = lambda s, seed: smooth_noise((H, W), s, np.random.default_rng(seed))

    # ---------------------------------------------------------------- direction fields
    cl = S.G == sl.CLOUD
    lab, n = ndi.label(cl)
    dcl = ndi.distance_transform_edt(~cl).astype(np.float32)
    vx = np.cos(0.30 * np.sin(xx / 170 + yy / 140) + 0.25 * N(30, 1))
    vy = np.sin(0.30 * np.sin(xx / 170 + yy / 140) + 0.25 * N(30, 1))
    tx = np.zeros((H, W), np.float32)
    ty = np.zeros((H, W), np.float32)
    cx_in = np.zeros((H, W), np.float32)
    cy_in = np.zeros((H, W), np.float32)
    for i in range(1, n + 1):
        m = lab == i
        if m.sum() < 6000:
            continue
        ys, xs = np.nonzero(m)
        cx, cy = xs.mean(), ys.mean()
        spin = 1 if i % 2 else -1
        rx, ry = xx - cx, yy - cy
        d = np.sqrt(rx * rx + ry * ry) + 1
        # ellipse-aware tangent (clouds are wide): squash x
        ax = 1.0 / (xs.std() * 2 + 1)
        ay = 1.0 / (ys.std() * 2 + 1)
        ex, ey = rx * ax, ry * ay
        # tangent of the ellipse: (-ey/ay, ex/ax) direction
        ttx, tty = -ey / ay, ex / ax
        nn = np.sqrt(ttx ** 2 + tty ** 2) + 1e-6
        # proximity to this cloud
        dist_i = ndi.distance_transform_edt(~m).astype(np.float32)
        wgt = np.exp(-dist_i / 110.0) * 3.0
        tx += spin * wgt * ttx / nn
        ty += spin * wgt * tty / nn
    sky_vx, sky_vy = vx + tx, vy + ty
    sky_theta = np.arctan2(sky_vy, sky_vx).astype(np.float32) + 0.35 * N(14, 2)
    # smooth swirls inside the clouds: tangential flow only (re-using tx,ty) + curls
    cloud_theta = np.arctan2(ty + 0.3 * vy, tx + 0.3 * vx).astype(np.float32) + 0.5 * N(10, 3)
    mtn_theta = structure_theta(S.ref(2.0), 1.5, 9.0)
    lake_theta = 0.07 * np.sin(xx / 38 + 2 * np.sin(yy / 17)) + 0.05 * N(20, 4)
    meadow_theta = (-0.30 + 0.75 * np.sin(xx / 120 + yy / 48) + 0.35 * np.sin(xx / 47 - yy / 31)
                    + 0.25 * N(12, 5)).astype(np.float32)
    tree_theta = (np.pi / 2 + 0.55 * np.sin(yy / 17 + xx / 33) + 0.3 * N(9, 6)).astype(np.float32)
    fine_theta = structure_theta(S.ref(1.2), 1.0, 3.0)
    FIELD = compose(S, {sl.SKY: sky_theta, sl.CLOUD: cloud_theta, sl.MTN: mtn_theta,
                        sl.LAKE: lake_theta, sl.MEADOW: meadow_theta, sl.TREES: tree_theta,
                        sl.FOREST: (np.pi / 2 + 0.4 * N(5, 7)).astype(np.float32),
                        sl.HILLS: meadow_theta, sl.IRIS: np.pi / 2 + 0.2 * N(6, 8),
                        sl.VILLAGE: fine_theta, sl.BRANCH: fine_theta}, smooth=2.0)

    # ---------------------------------------------------------------- palettes
    sky_pal = hexc("#0b1a4f", "#16307a", "#2547a8", "#3568c8", "#4f8fdc", "#7db8ea", "#b9dcf2",
                   "#e9f1ef", "#f4d35e", "#f2b632", "#fbe9a0")
    sky_bias_halo = np.array([0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1], np.float32)
    cloud_pal = hexc("#fffdf2", "#f7ecc6", "#eef1e6", "#cfe0ee", "#a8c6e6", "#f6d977", "#ffffff")
    mtn_pal = hexc("#1d2a6b", "#2f3a86", "#4a4f9c", "#6a68b0", "#8b86c4", "#aeb0dc", "#d3d6ee",
                   "#f4f4fa", "#2d6a7a", "#5a8fa0", "#d9b96a")
    lake_pal = hexc("#0e2a78", "#1c4aa0", "#2f6fc0", "#4d92d4", "#7ab8e0", "#a9d6ea", "#dcefef",
                    "#2c8a8a", "#f1d06a")
    meadow_pal = hexc("#0f3a1c", "#1d5a22", "#2f7a22", "#4d9a24", "#76b52e", "#a2cc40", "#cfdc58",
                      "#f1d34a", "#2a7f6a", "#1f5f7a", "#f6efb8")
    tree_pal = hexc("#0a2a16", "#124a22", "#1f6a28", "#3f8a2c", "#6aa83a", "#9cc84a", "#d2dc5a",
                    "#1b4f6a", "#5a3a1a", "#2a2018")
    forest_pal = hexc("#0b2a22", "#143f33", "#1e5a3e", "#2f6f55", "#1a3f6a")
    village_pal = hexc("#fbf6e6", "#e8dcb8", "#c9482a", "#a8321c", "#2b4a7a", "#e9c25a", "#ffffff",
                       "#3a6a3a")

    MB = np.array([1, 1, 1, 1, 1, 1, 0.25, 0.25, 1, 1, 0.3], np.float32)
    SKB = np.array([0.3, 0.5, 1, 1, 1, 1, 1, 1, 1, 1, 1], np.float32)
    cloud_noise = N(18, 11)
    lum_noise = N(20, 12)

    def cf(pal, sigma, keep=0.25, nz=0.0, bias_fn=None, sbias=None, jit=(0.012, 0.08, 0.05), noise=None):
        def f(seeds, refs):
            xi, yi = seeds[:, 0].astype(int), seeds[:, 1].astype(int)
            t = refs.copy()
            if nz:
                t = np.clip(t * (1 + nz * (noise if noise is not None else lum_noise)[yi, xi][:, None]), 0, 1)
            b = bias_fn(xi, yi) if bias_fn else (sbias[None, :] if sbias is not None else None)
            c = pick(pal, t, rng, sigma, b)
            c = c * (1 - keep) + refs * keep
            return jitter_hsv(c, rng, *jit)
        return f

    halo = np.exp(-dcl / 45.0)
    def sky_bias(xi, yi):
        return (np.ones((len(xi), 1), np.float32) + halo[yi, xi][:, None] * 5.0 * sky_bias_halo[None]) * SKB[None]

    # ---------------------------------------------------------------- ground: darker blurred
    ground = saturate(S.ref(5.0), 1.25) * 0.72
    cv = Canvas(S, ground)

    # ---------------------------------------------------------------- pass 1: big strokes
    P = dict(tone=0.2, hgt=1.0, ridge=1.0)
    layer(S, cv, sl.SKY, 8.5, 6.5, 120, FIELD, cf(sky_pal, 0.16, 0.2, 0.3, sky_bias), rng, ref_sigma=6, fc=0.8, **P)
    layer(S, cv, sl.CLOUD, 6.5, 5.0, 70, FIELD, cf(cloud_pal, 0.2, 0.25), rng, ref_sigma=5, fc=0.8, **P)
    layer(S, cv, sl.MTN, 5.5, 4.2, 48, FIELD, cf(mtn_pal, 0.11, 0.45, 0.1), rng, ref_sigma=3.5, fc=0.7, **P)
    layer(S, cv, sl.LAKE, 5.5, 3.6, 70, FIELD, cf(lake_pal, 0.18, 0.2, 0.3), rng, ref_sigma=4, fc=0.8, **P)
    layer(S, cv, (sl.MEADOW, sl.HILLS), 6.5, 4.8, 75, FIELD, cf(meadow_pal, 0.14, 0.35, 0.2, sbias=MB), rng, ref_sigma=4, fc=0.8, **P)
    layer(S, cv, sl.FOREST, 3.0, 2.6, 18, FIELD, cf(forest_pal, 0.2, 0.3), rng, ref_sigma=2, **P)

    # ---------------------------------------------------------------- pass 2: medium, contrast
    layer(S, cv, sl.SKY, 11, 3.6, 55, FIELD, cf(sky_pal, 0.16, 0.15, 0.45, sky_bias), rng, ref_sigma=4, p=0.7, fc=0.8, **P)
    layer(S, cv, sl.CLOUD, 7, 3.0, 40, FIELD, cf(cloud_pal, 0.25, 0.3), rng, ref_sigma=3, p=0.8, fc=0.8, **P)
    layer(S, cv, sl.MTN, 3.6, 2.2, 22, FIELD, cf(mtn_pal, 0.1, 0.6, 0.1), rng, ref_sigma=1.2, **P)
    layer(S, cv, sl.LAKE, 7, 2.6, 36, FIELD, cf(lake_pal, 0.18, 0.2, 0.5), rng, ref_sigma=3, p=0.8, fc=0.8, **P)
    layer(S, cv, (sl.MEADOW, sl.HILLS), 5, 3.0, 40, FIELD, cf(meadow_pal, 0.14, 0.35, 0.3, sbias=MB), rng, ref_sigma=3, fc=0.8, **P)
    layer(S, cv, sl.TREES, 4.6, 4.2, 42, FIELD, cf(tree_pal, 0.18, 0.2, 0.2), rng, ref_sigma=3, fc=0.75, **P)
    layer(S, cv, sl.TREES, 4.0, 2.4, 24, FIELD, cf(tree_pal, 0.2, 0.2, 0.5), rng, ref_sigma=2, fc=0.75, **P)

    # ---------------------------------------------------------------- pass 3: details
    fin = dict(tone=0.12, hgt=0.7)
    layer(S, cv, sl.VILLAGE, 2.2, 1.5, 9, FIELD, cf(village_pal, 0.12, 0.45, 0, jit=(0.005, 0.03, 0.03)), rng, ref_sigma=0.8, jitter=0.4, **fin)
    layer(S, cv, sl.FOREST, 2.6, 1.5, 12, FIELD, cf(forest_pal, 0.18, 0.4), rng, ref_sigma=1.2, **fin)
    layer(S, cv, sl.BRANCH, 1.9, 1.5, 8, FIELD, cf(hexc("#ffffff", "#fbe3ea", "#f3b5c8", "#e98aa6", "#6a4a2a", "#3a2a1a", "#7aa83a", "#f4f0d8"), 0.2, 0.55, 0, jit=(0.005, 0.03, 0.03)), rng, ref_sigma=0.8, jitter=0.4, **fin)
    layer(S, cv, sl.IRIS, 2.6, 1.8, 14, FIELD, cf(hexc("#2a2a8a", "#4a3ab0", "#7a4ac0", "#c8a0e0", "#2a6a2a", "#4a9a30", "#f2d040"), 0.2, 0.4), rng, ref_sigma=1.0, **fin)
    layer(S, cv, sl.MEADOW, 6.5, 1.9, 7, FIELD, cf(hexc("#fff6c0", "#f6d84a", "#ffffff", "#f0a830", "#b070d0"), 0.3, 0.1), rng, ref_sigma=1.0, p=0.55, jitter=0.5, tone=0.1, hgt=1.2)

    # ---------------------------------------------------------------- dark contour accents
    def contours(group, col, spacing=5, width=1.8, length=18, op=0.9, against=None):
        m = (S.G == group)
        er = ndi.binary_erosion(m, iterations=1)
        edge = m & ~er
        if against is not None:
            edge &= ndi.binary_dilation(S.gmask(*against), iterations=2)
        ys, xs = np.nonzero(edge)
        sel = rng.permutation(len(ys))[: len(ys) // spacing]
        blur = ndi.gaussian_filter(m.astype(np.float32), 2.5)
        gy, gx = np.gradient(blur)
        for i in sel:
            y, x = ys[i], xs[i]
            ox, oy = gx[y, x], gy[y, x]
            nn = np.hypot(ox, oy)
            if nn < 1e-4:
                continue
            tx_, ty_ = -oy / nn, ox / nn
            L = length * rng.uniform(0.6, 1.2) / 2
            c = np.array(col, np.float32) * rng.uniform(0.8, 1.15)
            bend = rng.normal(0, 1.2)
            pts = np.array([[x - tx_ * L, y - ty_ * L], [x + ty_ * bend, y - tx_ * bend + 0.0], [x + tx_ * L, y + ty_ * L]], np.float32)
            cv.stroke(pts, width * rng.uniform(0.8, 1.2), np.clip(c, 0, 1), op, int(rng.integers(0, 160)), 0.2, 0.5, g=None, tone=0.1, hgt=0.8)

    contours(sl.MTN, (0.12, 0.16, 0.45), spacing=4, width=1.9, length=22, against=(sl.SKY, sl.CLOUD))
    contours(sl.TREES, (0.05, 0.14, 0.2), spacing=5, width=2.0, length=16)
    contours(sl.VILLAGE, (0.10, 0.12, 0.35), spacing=3, width=1.1, length=8)
    contours(sl.LAKE, (0.10, 0.2, 0.5), spacing=16, width=1.4, length=14, against=(sl.MEADOW, sl.FOREST, sl.HILLS))

    out = cv.finish(shade=0.14, weave=0.01)
    out = sl.finalize(S, out)

common.save(out, "van-gogh", "Van Gogh", family="strokes",
            method="Long curved strokes follow a hand-built flow field: swirls around each cloud, wavy rows in the meadow, "
                   "flame-like vertical strokes in the trees, horizontal ripples on the lake. Colours snap to a blue/yellow palette "
                   "by source tone, strokes stack three passes with a bristle height map for impasto, and dark blue contour strokes outline shapes.",
            artists="Vincent van Gogh, 1888-90 (Saint-Remy, Auvers)", seconds=T.seconds)
