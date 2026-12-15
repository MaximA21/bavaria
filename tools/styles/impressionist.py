#!/usr/bin/env python3
"""Impressionist stroke-based renderer (Monet-like oil painting) in pure numpy/scipy/Pillow.

Usage:
    python3 lab/paint/impressionist.py <in.png> <out.png> [--seed N] [-v]

Method (after Litwinowicz 1997 / Hertzmann 1998, "Painterly Rendering with Curved Brush Strokes"):
  1. Region maps (sky, cloud, water, grass, foliage, blossom) are found from colour and height.
     The paper border (flood-filled from the image edge, colour #fdfcf8) is masked out and kept clean.
  2. Passes from coarse to fine brush radius. Each pass blurs the source, measures where the
     canvas differs from it, and seeds one stroke in every cell with enough error. Strokes are
     traced both ways along a direction field (perpendicular to the smoothed image gradient,
     overridden per region: horizontal on water, tilted short dabs in grass, swirls in clouds
     and foliage) and stop when the source colour leaves the stroke colour (this keeps details).
  3. Broken colour: each stroke colour is jittered in hue/saturation/value; in shadows it is
     pushed toward violet, in lights toward warm yellow, blossoms get pink/white flecks, the
     water gets white and blue-violet glints.
  4. Each stroke is rasterised as a tapered capsule with a bristle profile (dry-brush towards
     its end) and writes a height map. The height map gives impasto shading (light from the
     top left). A faint canvas weave is added. Everything is clipped to the painted area.
Deterministic for a given --seed (default 7).
"""
import argparse
import sys
import time

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

PAPER = np.array([0xFD, 0xFC, 0xF8], np.uint8)

# (radius px, blur factor, cell-error threshold, colour-stop threshold, length factor, force)
PASSES = [
    (12.0, 0.50, 0.00, 0.36, 3.4, True),
    (7.0, 0.50, 0.060, 0.28, 3.3, False),
    (4.2, 0.50, 0.095, 0.22, 3.1, False),
    (2.5, 0.55, 0.125, 0.16, 3.0, False),
    (1.4, 0.6, 0.20, 0.11, 3.0, False),
]
MAX_STROKES = 70000


# ----------------------------------------------------------------------------- colour helpers
def rgb2hsv(c):
    r, g, b = c[..., 0], c[..., 1], c[..., 2]
    mx = c.max(-1)
    mn = c.min(-1)
    d = mx - mn
    h = np.zeros_like(mx)
    nz = d > 1e-6
    dd = np.where(nz, d, 1.0)
    h = np.where(nz & (mx == r), ((g - b) / dd) % 6, h)
    h = np.where(nz & (mx == g) & (mx != r), (b - r) / dd + 2, h)
    h = np.where(nz & (mx == b) & (mx != r) & (mx != g), (r - g) / dd + 4, h)
    s = np.where(mx > 1e-6, d / np.maximum(mx, 1e-6), 0.0)
    return np.stack([h / 6.0, s, mx], -1)


def hsv2rgb(c):
    h, s, v = c[..., 0] % 1.0, np.clip(c[..., 1], 0, 1), np.clip(c[..., 2], 0, 1)
    i = np.floor(h * 6).astype(int) % 6
    f = h * 6 - np.floor(h * 6)
    p, q, t = v * (1 - s), v * (1 - s * f), v * (1 - s * (1 - f))
    r = np.choose(i, [v, q, p, p, t, v])
    g = np.choose(i, [t, v, v, q, p, p])
    b = np.choose(i, [p, p, t, v, v, q])
    return np.stack([r, g, b], -1)


def lum_of(c):
    return 0.3 * c[..., 0] + 0.59 * c[..., 1] + 0.11 * c[..., 2]


def smooth_noise(shape, sigma, rng):
    n = ndi.gaussian_filter(rng.standard_normal(shape).astype(np.float32), sigma, mode="reflect")
    return n / (n.std() + 1e-8)


# ----------------------------------------------------------------------------- regions
def find_regions(src, outside):
    H, W, _ = src.shape
    sm = ndi.gaussian_filter(src, (3, 3, 0))
    r, g, b = sm[..., 0], sm[..., 1], sm[..., 2]
    yy = (np.arange(H, dtype=np.float32) / H)[:, None] * np.ones((1, W), np.float32)
    xx = (np.arange(W, dtype=np.float32) / W)[None, :] * np.ones((H, 1), np.float32)
    mx, mn = sm.max(-1), sm.min(-1)
    sat = (mx - mn) / np.maximum(mx, 1e-3)

    green = (g > r + 0.02) & (g > b + 0.08)
    grass = green & (yy > 0.52) & ~((xx > 0.78) & (yy < 0.80))
    foliage = green & ~grass
    water_c = (b > r + 0.04) & (b > g - 0.04) & (yy > 0.63) & (yy < 0.86)
    water_c = ndi.binary_closing(water_c, np.ones((9, 9)))
    water_c = ndi.binary_opening(water_c, np.ones((5, 5)))
    sky = (g - r > 0.07) & (b > g) & (yy < 0.64) & ~green
    cloud = (sat < 0.16) & (mx > 0.84) & (yy < 0.55)
    blossom = (mx > 0.82) & (r > g + 0.02) & (b > g - 0.02) & (yy < 0.55) & (xx < 0.55)
    out = {}
    for k, m in dict(grass=grass, foliage=foliage, water=water_c, sky=sky, cloud=cloud,
                     blossom=blossom).items():
        out[k] = np.clip(ndi.gaussian_filter(m.astype(np.float32), 3.0), 0, 1)
    out["water"] *= (1 - out["grass"])
    return out


def direction_field(ref, regions, noise, sigma_t, k):
    """Return per-pixel doubled-angle vector (H,W,2) (cos2t, sin2t) unit length."""
    H, W, _ = ref.shape
    gx = np.stack([ndi.gaussian_filter(ref[..., c], 1.2, order=(0, 1)) for c in range(3)], -1)
    gy = np.stack([ndi.gaussian_filter(ref[..., c], 1.2, order=(1, 0)) for c in range(3)], -1)
    jxx = ndi.gaussian_filter((gx * gx).sum(-1), sigma_t)
    jyy = ndi.gaussian_filter((gy * gy).sum(-1), sigma_t)
    jxy = ndi.gaussian_filter((gx * gy).sum(-1), sigma_t)
    tr = jxx + jyy
    ev = np.stack([-(jxx - jyy), -2 * jxy], -1) / (tr + k)[..., None]  # stroke runs along edge

    def vec(theta):
        return np.stack([np.cos(2 * theta), np.sin(2 * theta)], -1)

    # (region, angle field, override weight)
    spec = [
        ("sky", 0.22 * noise["a"], 0.55),
        ("cloud", 2.2 * noise["b"], 0.55),
        ("water", 0.03 * noise["c"], 0.92),
        ("grass", (np.pi / 2 - 0.55) + 0.7 * noise["d"], 0.65),
        ("foliage", 2.4 * noise["e"], 0.55),
    ]
    rv = np.zeros((H, W, 2), np.float32)
    beta = np.zeros((H, W), np.float32)
    wsum = np.zeros((H, W), np.float32)
    for name, ang, ov in spec:
        w = regions[name]
        rv += w[..., None] * vec(ang)
        beta += w * ov
        wsum += w
    wsum = np.minimum(wsum, 1.0)
    rv += (1 - wsum)[..., None] * np.array([1.0, 0.0], np.float32)
    rv /= np.linalg.norm(rv, axis=-1, keepdims=True) + 1e-6
    beta = np.clip(beta / np.maximum(wsum, 1e-3), 0, 1) * wsum
    emag = np.linalg.norm(ev, axis=-1, keepdims=True)
    tot = (1 - beta)[..., None] * ev + (1 - (1 - beta)[..., None] * emag) * rv
    tot /= np.linalg.norm(tot, axis=-1, keepdims=True) + 1e-6
    return tot.astype(np.float32), (tr / (tr + k)).astype(np.float32)


# ----------------------------------------------------------------------------- strokes
def make_bristles(rng, rows=160, cols=48):
    t = rng.standard_normal((rows, cols)).astype(np.float32)
    t = ndi.gaussian_filter1d(t, 1.1, axis=1, mode="wrap")
    t -= t.min(1, keepdims=True)
    t /= t.max(1, keepdims=True) + 1e-6
    return t


def trace_strokes(seeds, cols, field, ref, smask, r, kmax_i, step, t_stop, fc=0.7):
    """Vectorised curved path tracing in both directions. Returns (P, nb, nf, K)."""
    H, W = smask.shape
    N = len(seeds)
    K = int(kmax_i.max()) if N else 0
    P = np.repeat(seeds[:, None, :], 2 * K + 1, axis=1).astype(np.float32)
    nb = np.zeros(N, int)
    nf = np.zeros(N, int)
    ix = np.clip(seeds[:, 0].astype(int), 0, W - 1)
    iy = np.clip(seeds[:, 1].astype(int), 0, H - 1)
    v = field[iy, ix]
    th = 0.5 * np.arctan2(v[:, 1], v[:, 0])
    d0 = np.stack([np.cos(th), np.sin(th)], -1)
    for sgn in (1, -1):
        p = seeds.astype(np.float32).copy()
        dirv = d0 * sgn
        active = np.ones(N, bool)
        cnt = np.zeros(N, int)
        for k in range(K):
            ix = np.clip(p[:, 0].astype(int), 0, W - 1)
            iy = np.clip(p[:, 1].astype(int), 0, H - 1)
            v = field[iy, ix]
            th = 0.5 * np.arctan2(v[:, 1], v[:, 0])
            f = np.stack([np.cos(th), np.sin(th)], -1)
            f = np.where(((f * dirv).sum(-1) < 0)[:, None], -f, f)
            dirv = fc * f + (1 - fc) * dirv
            dirv /= np.linalg.norm(dirv, axis=-1, keepdims=True) + 1e-6
            pn = p + dirv * step
            jx = pn[:, 0].astype(int)
            jy = pn[:, 1].astype(int)
            inb = (jx >= 0) & (jx < W) & (jy >= 0) & (jy < H)
            jx = np.clip(jx, 0, W - 1)
            jy = np.clip(jy, 0, H - 1)
            dc = np.linalg.norm(ref[jy, jx] - cols, axis=-1)
            ok = active & inb & (smask[jy, jx] > 0.5) & (dc < t_stop) & (k < kmax_i)
            if not ok.any():
                break
            p = np.where(ok[:, None], pn, p)
            cnt += ok
            active = ok
            if sgn == 1:
                P[ok, K + 1 + k] = pn[ok]
            else:
                P[ok, K - 1 - k] = pn[ok]
        if sgn == 1:
            nf = cnt
        else:
            nb = cnt
    return P, nb, nf, K


def broken_colour(cols, base_mean, lum_mean, edge, region, rng, strength):
    """Vectorised hue/sat/value jitter + warm/cool/violet shifts. cols (N,3) in 0..1."""
    N = len(cols)
    hsv = rgb2hsv(cols)
    free = (1.0 - 0.75 * edge) * strength
    hsv[:, 0] += rng.normal(0, 0.02, N) * free
    hsv[:, 1] *= 1 + rng.normal(0, 0.13, N) * free
    hsv[:, 2] *= 1 + rng.normal(0, 0.06, N) * free
    c = hsv2rgb(hsv)
    lum = lum_of(c)
    rel = lum - lum_mean
    violet = np.array([0.50, 0.38, 0.74], np.float32)
    yellow = np.array([1.00, 0.90, 0.52], np.float32)
    pink = np.array([1.00, 0.78, 0.84], np.float32)
    cyan = np.array([0.45, 0.82, 0.90], np.float32)
    u = rng.random(N)
    p_br = 0.58 * free
    shadow = (rel < -0.015) | (lum < 0.35)
    light = ~shadow
    m = rng.uniform(0.15, 0.40, N)[:, None] * free[:, None]
    tgt = np.where(shadow[:, None], violet, yellow)
    white = (hsv[:, 1] < 0.18) & (lum > 0.8)
    m = np.where(white[:, None], m * 0.6, m)
    # sky: some strokes cool cyan or pinkish instead
    sky_alt = region["sky"] > 0.5
    tgt = np.where((sky_alt & (u > 0.5))[:, None], np.where((u > 0.78)[:, None], pink, cyan), tgt)
    use = (u < p_br)
    c = np.where(use[:, None], c * (1 - m) + tgt * m, c)
    # blossom flecks: white / pink
    bl = (region["blossom"] > 0.4) & (rng.random(N) < 0.35)
    wh = rng.random(N) < 0.5
    c = np.where(bl[:, None], np.where(wh[:, None], c * 0.4 + 0.6, c * 0.5 + pink * 0.5), c)
    # grass: occasional blue-green / warm yellow-green
    gr = (region["grass"] > 0.5) & (rng.random(N) < 0.22 * free)
    alt = np.where((rng.random(N) < 0.5)[:, None], np.array([0.62, 0.78, 0.35], np.float32),
                   np.array([0.35, 0.62, 0.40], np.float32))
    c = np.where(gr[:, None], c * 0.65 + alt * 0.35, c)
    return np.clip(c, 0, 1).astype(np.float32)


class Canvas:
    def __init__(self, canvas, smask, bristles):
        self.c = canvas
        self.h = np.zeros(canvas.shape[:2], np.float32)
        self.smask = smask
        self.H, self.W = smask.shape
        self.xs = np.arange(self.W, dtype=np.float32)
        self.ys = np.arange(self.H, dtype=np.float32)
        self.bristles = bristles

    def stroke(self, pts, r, col, opacity, brow, dry, pad_taper):
        x0 = int(max(pts[:, 0].min() - r - 2, 0))
        x1 = int(min(pts[:, 0].max() + r + 3, self.W))
        y0 = int(max(pts[:, 1].min() - r - 2, 0))
        y1 = int(min(pts[:, 1].max() + r + 3, self.H))
        if x1 <= x0 or y1 <= y0:
            return
        px = self.xs[x0:x1][None, None, :]
        py = self.ys[y0:y1][None, :, None]
        a = pts[:-1]
        b = pts[1:]
        bx = (b[:, 0] - a[:, 0])[:, None, None]
        by = (b[:, 1] - a[:, 1])[:, None, None]
        L2 = np.maximum(bx * bx + by * by, 1e-6)
        ax = a[:, 0][:, None, None]
        ay = a[:, 1][:, None, None]
        t = np.clip(((px - ax) * bx + (py - ay) * by) / L2, 0, 1)
        dx = px - (ax + t * bx)
        dy = py - (ay + t * by)
        d2 = dx * dx + dy * dy
        if len(a) == 1:
            k = np.zeros(d2.shape[1:], int)
            d2 = d2[0]
            tt = t[0]
            cr = (bx * (py - ay) - by * (px - ax))[0]
        else:
            k = d2.argmin(0)
            d2 = np.take_along_axis(d2, k[None], 0)[0]
            tt = np.take_along_axis(t, k[None], 0)[0]
            cr = np.take_along_axis(bx * (py - ay) - by * (px - ax), k[None], 0)[0]
        seglen = np.sqrt(L2[:, 0, 0])
        cum = np.concatenate([[0.0], np.cumsum(seglen)])
        total = cum[-1] + 1e-6
        u = (cum[k] + tt * seglen[k]) / total
        d = np.sqrt(d2)
        w = r * (pad_taper + (1 - pad_taper) * np.sqrt(np.sin(np.pi * np.clip(u, 0, 1))))
        w = np.maximum(w, 0.6)
        edge = np.clip(w - d + 0.5, 0, 1)
        if not edge.any():
            return
        v = np.clip(np.where(cr >= 0, d, -d) / w, -1, 1)
        idx = ((v + 1) * 0.5 * (self.bristles.shape[1] - 1)).astype(int)
        bri = self.bristles[brow][idx]
        alpha = edge * (1 - dry * (0.25 + 0.75 * u) * (1 - bri) ** 1.5)
        alpha = alpha * opacity * self.smask[y0:y1, x0:x1]
        al = alpha[..., None]
        tone = (1 + 0.13 * (bri - 0.5))[..., None]
        cb = self.c[y0:y1, x0:x1]
        cb += (np.clip(col * tone, 0, 1) - cb) * al
        hb = self.h[y0:y1, x0:x1]
        hv = (0.45 + 0.55 * bri) * np.sqrt(np.maximum(1 - v * v, 0))
        hb += (hv - hb) * alpha


def run(src_u8, seed=7, verbose=False):
    t0 = time.time()
    rng = np.random.default_rng(seed)
    H, W, _ = src_u8.shape
    src = src_u8.astype(np.float32) / 255.0
    paper = PAPER.astype(np.int16)
    d = np.abs(src_u8.astype(np.int16) - paper).max(-1)
    lab, n = ndi.label(d <= 6)
    sizes = np.bincount(lab.ravel())
    sizes[0] = 0
    # paper regions touching the border = outside
    border = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
    outside = np.isin(lab, border[border > 0])
    inside = ~outside
    inside = ndi.binary_fill_holes(inside)
    smask = ndi.binary_erosion(inside, iterations=7, border_value=0)
    smask = smask.astype(np.float32)

    # fill the paper area with nearest painted colour so blurs do not bleed paper in
    _, (iy, ix) = ndi.distance_transform_edt(~ndi.binary_erosion(inside, iterations=3),
                                             return_indices=True)
    srcf = src[iy, ix]

    regions = find_regions(srcf, outside)
    noise = {k: smooth_noise((H, W), s, rng) for k, s in
             dict(a=22, b=16, c=30, d=5, e=9).items()}
    lum_big = ndi.gaussian_filter(lum_of(srcf), 18)
    detail = ndi.gaussian_filter(
        np.sqrt(sum(ndi.gaussian_filter(srcf[..., c], 1.0, order=(0, 1)) ** 2 +
                    ndi.gaussian_filter(srcf[..., c], 1.0, order=(1, 0)) ** 2 for c in range(3))), 1.5)
    detail = np.clip(detail / 0.12, 0, 1).astype(np.float32)

    # underpainting: strongly blurred source
    canvas = ndi.gaussian_filter(srcf, (7, 7, 0)).astype(np.float32)
    cv = Canvas(canvas, smask, make_bristles(rng))
    if verbose:
        print("setup %.1fs" % (time.time() - t0))

    # per-region stroke length factor (long on water, short in grass/foliage/blossom)
    lenf = (1.0 + 0.7 * regions["water"] - 0.35 * regions["grass"] - 0.3 * regions["foliage"]
            - 0.2 * regions["blossom"] + 0.15 * regions["sky"]).astype(np.float32)

    for pi, (r, bf, thr, tstop, lenfac, force) in enumerate(PASSES):
        tp = time.time()
        ref = ndi.gaussian_filter(srcf, (bf * r, bf * r, 0)).astype(np.float32)
        field, coh = direction_field(ref, regions, noise, sigma_t=max(2.0, r * 0.9),
                                     k=0.0025 * (1.0 if r > 3 else 0.6))
        diff = np.linalg.norm(cv.c - ref, axis=-1) * smask
        if r < 5:  # keep clouds / sky soft: fewer tiny strokes there
            diff = diff / (1 + 1.6 * regions["cloud"] * (1 - detail) + 0.5 * regions["sky"])
        g = max(2, int(round(r * (1.1 if r > 3 else 1.0))))
        Hc, Wc = H // g, W // g
        dc = diff[: Hc * g, : Wc * g].reshape(Hc, g, Wc, g)
        cell_err = dc.mean((1, 3))
        flat = dc.transpose(0, 2, 1, 3).reshape(Hc, Wc, g * g)
        am = flat.argmax(-1)
        cy = np.arange(Hc)[:, None] * g + am // g
        cx = np.arange(Wc)[None, :] * g + am % g
        sel = (cell_err > thr) if not force else (smask[cy, cx] > 0.5)
        sel &= smask[cy, cx] > 0.5
        cy, cx, ce = cy[sel], cx[sel], cell_err[sel]
        if len(cy) > MAX_STROKES:
            keep = np.argsort(-ce)[:MAX_STROKES]
            cy, cx = cy[keep], cx[keep]
        N = len(cy)
        if N == 0:
            continue
        # jitter seed positions inside cell a bit (not the finest passes)
        jit = 0.0 if r < 2 else 0.35 * g
        sx = np.clip(cx + rng.uniform(-jit, jit, N), 0, W - 1).astype(np.float32)
        sy = np.clip(cy + rng.uniform(-jit, jit, N), 0, H - 1).astype(np.float32)
        sxi, syi = sx.astype(int), sy.astype(int)
        cols0 = ref[syi, sxi]
        reg_at = {k: v[syi, sxi] for k, v in regions.items()}
        strength = np.float32(1.0 if r > 3 else 0.8)
        cols = broken_colour(cols0, None, lum_big[syi, sxi], detail[syi, sxi], reg_at, rng, strength)
        step = max(1.6, 0.8 * r)
        kmax = np.maximum(1, np.round(0.5 * lenfac * r * lenf[syi, sxi] *
                                      rng.uniform(0.65, 1.2, N) / step)).astype(int)
        # trace against the colour the stroke was *sampled* from (not the jittered colour)
        P, nb, nf, K = trace_strokes(np.stack([sx, sy], -1), cols0, field, ref, smask, r, kmax,
                                     step, tstop)
        order = rng.permutation(N)
        brows = rng.integers(0, cv.bristles.shape[0], N)
        op = rng.uniform(0.86, 1.0, N)
        rad = r * rng.uniform(0.85, 1.15, N)
        drys = rng.uniform(0.2, 0.8, N) * (1.0 if r > 2 else 0.5)
        tap = rng.uniform(0.35, 0.6, N)
        for i in order:
            pts = P[i, K - nb[i]: K + 2 + nf[i] - 1]
            if len(pts) < 2:
                dvec = field[syi[i], sxi[i]]
                th = 0.5 * np.arctan2(dvec[1], dvec[0])
                dd = np.array([np.cos(th), np.sin(th)], np.float32) * rad[i] * 0.5
                pts = np.stack([pts[0] - dd, pts[0] + dd])
            cv.stroke(pts, rad[i], cols[i], op[i], brows[i], drys[i], tap[i])
        if verbose:
            print("pass %d r=%.1f strokes=%d  %.1fs" % (pi, r, N, time.time() - tp))

    # ------------------------------------------------------------ accents: water glints
    tp = time.time()
    wmask = (regions["water"] > 0.6) & (smask > 0.5)
    wy, wx = np.nonzero(wmask)
    nacc = int(len(wy) * 0.0045)
    if nacc:
        sel = rng.integers(0, len(wy), nacc)
        for j in sel:
            x, y = float(wx[j]), float(wy[j])
            ln = rng.uniform(5, 22)
            sag = rng.normal(0, 0.4)
            pts = np.array([[x - ln / 2, y + sag], [x, y], [x + ln / 2, y - sag]], np.float32)
            if rng.random() < 0.62:
                col = np.array([0.96, 0.98, 1.0], np.float32) * rng.uniform(0.9, 1.0)
                cv.stroke(pts, rng.uniform(0.8, 1.5), col, rng.uniform(0.5, 0.9),
                          rng.integers(0, 160), 0.5, 0.4)
            else:
                col = np.array([0.30, 0.42, 0.68], np.float32) + rng.normal(0, 0.03, 3).astype(np.float32)
                cv.stroke(pts, rng.uniform(1.0, 1.9), np.clip(col, 0, 1), rng.uniform(0.4, 0.7),
                          rng.integers(0, 160), 0.5, 0.4)
    if verbose:
        print("glints %.1fs" % (time.time() - tp))

    # ------------------------------------------------------------ accents: flower and blossom dabs
    tp = time.time()
    loc = ndi.gaussian_filter(srcf, (4, 4, 0))
    dev = np.linalg.norm(srcf - loc, axis=-1)
    peak = (dev == ndi.maximum_filter(dev, size=5)) & (dev > 0.20)
    want = np.clip(regions["grass"] + regions["blossom"], 0, 1) > 0.4
    py_, px_ = np.nonzero(peak & want & (smask > 0.5))
    for j in rng.permutation(len(py_)):
        y, x = int(py_[j]), int(px_[j])
        col = srcf[y, x]
        # sharpen: take the most extreme neighbour colour
        win = srcf[max(y - 1, 0):y + 2, max(x - 1, 0):x + 2].reshape(-1, 3)
        col = win[np.argmax(np.linalg.norm(win - loc[y, x], axis=-1))]
        if regions["blossom"][y, x] > 0.4 and rng.random() < 0.4:
            col = col * 0.55 + np.array([1.0, 0.8, 0.86], np.float32) * 0.45
        th = rng.uniform(0, np.pi)
        ln = rng.uniform(1.0, 2.4)
        dd = np.array([np.cos(th), np.sin(th)], np.float32) * ln
        pts = np.array([[x - dd[0], y - dd[1]], [x, y], [x + dd[0], y + dd[1]]], np.float32)
        cv.stroke(pts, rng.uniform(1.0, 1.6), np.clip(col, 0, 1), rng.uniform(0.85, 1.0),
                  rng.integers(0, 160), 0.2, 0.7)
    if verbose:
        print("dabs %d  %.1fs" % (len(py_), time.time() - tp))

    # ------------------------------------------------------------ impasto + canvas weave
    hmap = ndi.gaussian_filter(cv.h, 0.8)
    gy_, gx_ = np.gradient(hmap)
    shade = np.clip(-0.9 * (gx_ + gy_) * 0.7071, -0.07, 0.07)
    out = cv.c * (1 + shade)[..., None]
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    weave = 0.012 * (np.sin(2 * np.pi * xx / 3.3) + np.sin(2 * np.pi * yy / 3.3 + 1.0))
    grain = 0.014 * ndi.gaussian_filter(rng.standard_normal((H, W)).astype(np.float32), 0.7) * 2.2
    out = out * (1 + weave + grain)[..., None]
    out = np.clip(out, 0, 1)

    # composite: painting inside, source (torn edge ring) elsewhere, exact paper outside
    a = ndi.gaussian_filter(smask, 1.0)[..., None]
    res = out * a + src * (1 - a)
    res = np.clip(res * 255 + 0.5, 0, 255).astype(np.uint8)
    res[outside] = PAPER
    if verbose:
        print("total %.1fs" % (time.time() - t0))
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("inp")
    ap.add_argument("out")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()
    src = np.array(Image.open(a.inp).convert("RGB"))
    res = run(src, a.seed, a.verbose)
    Image.fromarray(res).save(a.out)


if __name__ == "__main__":
    sys.exit(main())
