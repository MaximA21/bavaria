"""Shared machinery for the STROKES family (van-gogh, seurat, cezanne, klimt, fauvism).

Scene     loads image + labels, a "filled" source (paper border replaced by the nearest painted
          colour so blurs do not bleed paper), merged region groups and soft clip masks.
Canvas    stroke rasteriser (tapered capsule + bristle profile, height map for impasto) and a
          fast stamp for flat dabs (discs, rotated rectangles).
layer()   Hertzmann-like pass: jittered seeds -> curved path along a direction field, stopping
          at the region boundary -> one stroke each, colour chosen by a style callback.
pick()    "palette snapping": choose a palette colour near the source colour (keeps form,
          changes the palette).
"""
import pathlib
import sys

import numpy as np
from scipy import ndimage as ndi

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import common  # noqa: E402
from impressionist import rgb2hsv, hsv2rgb, lum_of, smooth_noise, make_bristles  # noqa: E402

SKY, CLOUD, MTN, HILLS, FOREST, VILLAGE, LAKE, MEADOW, TREES, IRIS, BRANCH = 1, 2, 3, 6, 7, 8, 9, 10, 11, 12, 13
GROUP_LUT = np.arange(14, dtype=np.uint8)
GROUP_LUT[4] = 3
GROUP_LUT[5] = 3


class Scene:
    def __init__(self):
        self.img, self.L = common.load()
        self.H, self.W = self.L.shape
        self.inside = self.L != 0
        idx = ndi.distance_transform_edt(~self.inside, return_distances=False, return_indices=True)
        self.src = self.img[idx[0], idx[1]]
        self.Lf = self.L[idx[0], idx[1]]
        self.G = GROUP_LUT[self.Lf]
        self._clip = {}
        self._ref = {}
        self.lum = lum_of(self.src)
        yy, xx = np.mgrid[0:self.H, 0:self.W].astype(np.float32)
        self.yy, self.xx = yy, xx

    def ref(self, sigma):
        """Source blurred (colour sampled by strokes)."""
        k = round(sigma, 1)
        if k not in self._ref:
            self._ref[k] = ndi.gaussian_filter(self.src, (k, k, 0)).astype(np.float32)
        return self._ref[k]

    def clip(self, g):
        if g not in self._clip:
            m = ndi.gaussian_filter((self.G == g).astype(np.float32), 0.7)
            self._clip[g] = np.clip((m - 0.3) / 0.4, 0, 1).astype(np.float32)
        return self._clip[g]

    def gmask(self, *gs):
        return np.isin(self.G, gs)


# ----------------------------------------------------------------------------- colour helpers
def hexc(*cols):
    return np.array([[int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)] for c in cols], np.float32)


def pick(pal, target, rng, sigma=0.15, bias=None, lum_only=False):
    """Pick one palette colour per target colour. pal (K,3), target (N,3), bias (K,) or (N,K)."""
    if lum_only:
        d2 = (lum_of(pal)[None, :] - lum_of(target)[:, None]) ** 2
    else:
        d2 = ((pal[None, :, :] - target[:, None, :]) ** 2).sum(-1)
    w = np.exp(-d2 / (2 * sigma * sigma)) + 1e-9
    if bias is not None:
        w = w * bias
    w = w / w.sum(1, keepdims=True)
    c = w.cumsum(1)
    u = rng.random(len(target))[:, None]
    k = np.minimum((u > c).sum(1), len(pal) - 1)
    return pal[k]


def ramp(stops, t, rng, jitter=0.12):
    """Pure-colour ramp: stops (K,3) dark->light, t in 0..1 (N,). Chooses one stop (unmixed)."""
    K = len(stops)
    k = np.clip(np.round((t + rng.normal(0, jitter, len(t))) * (K - 1)), 0, K - 1).astype(int)
    return stops[k]


def jitter_hsv(c, rng, dh=0.02, ds=0.1, dv=0.05):
    hsv = rgb2hsv(c)
    n = len(c)
    hsv[:, 0] += rng.normal(0, dh, n)
    hsv[:, 1] *= 1 + rng.normal(0, ds, n)
    hsv[:, 2] *= 1 + rng.normal(0, dv, n)
    return np.clip(hsv2rgb(hsv), 0, 1).astype(np.float32)


def saturate(c, f):
    g = lum_of(c)[..., None]
    return np.clip(g + (c - g) * f, 0, 1)


# ----------------------------------------------------------------------------- direction fields
def to_field(theta):
    return np.stack([np.cos(2 * theta), np.sin(2 * theta)], -1).astype(np.float32)


def vec_to_field(vx, vy):
    """Signed vector field -> doubled-angle field."""
    th = np.arctan2(vy, vx)
    return to_field(th)


def compose(S, per_group, default=0.0, smooth=2.0):
    """per_group {group: theta array (HxW) or scalar}; returns doubled-angle field."""
    f = np.zeros((S.H, S.W, 2), np.float32)
    f[...] = to_field(np.full((S.H, S.W), default, np.float32))
    for g, th in per_group.items():
        m = S.G == g
        t = th if np.ndim(th) else np.full((S.H, S.W), th, np.float32)
        f[m] = to_field(t)[m]
    if smooth:
        f = ndi.gaussian_filter(f, (smooth, smooth, 0))
        f /= np.linalg.norm(f, axis=-1, keepdims=True) + 1e-6
    return f.astype(np.float32)


def structure_theta(img, sigma_g=1.5, sigma_t=6.0):
    """Angle along edges (perpendicular to the dominant gradient)."""
    gx = np.stack([ndi.gaussian_filter(img[..., c], sigma_g, order=(0, 1)) for c in range(3)], -1)
    gy = np.stack([ndi.gaussian_filter(img[..., c], sigma_g, order=(1, 0)) for c in range(3)], -1)
    jxx = ndi.gaussian_filter((gx * gx).sum(-1), sigma_t)
    jyy = ndi.gaussian_filter((gy * gy).sum(-1), sigma_t)
    jxy = ndi.gaussian_filter((gx * gy).sum(-1), sigma_t)
    th_grad = 0.5 * np.arctan2(2 * jxy, jxx - jyy)
    return (th_grad + np.pi / 2).astype(np.float32)


# ----------------------------------------------------------------------------- tracing
def trace(S, seeds, field, kmax, step, g_seed, fc=0.7):
    """Trace curved paths both ways. Returns P (N,2K+1,2), nb, nf, K. Stops at group change."""
    H, W = S.H, S.W
    N = len(seeds)
    K = int(kmax.max()) if N else 0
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
            ok = active & inb & (S.G[jy, jx] == g_seed) & (k < kmax)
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


def grid_seeds(S, group, spacing, rng, jitter=0.45, p=1.0, weight=None):
    """Jittered-grid seed points inside one group (or tuple of groups)."""
    gs = group if isinstance(group, (tuple, list)) else (group,)
    nx, ny = int(S.W / spacing) + 1, int(S.H / spacing) + 1
    gx, gy = np.meshgrid(np.arange(nx), np.arange(ny))
    x = (gx + 0.5 + rng.uniform(-jitter, jitter, gx.shape)) * spacing
    y = (gy + 0.5 + rng.uniform(-jitter, jitter, gy.shape)) * spacing
    x, y = x.ravel(), y.ravel()
    ok = (x >= 0) & (x < S.W) & (y >= 0) & (y < S.H)
    x, y = x[ok], y[ok]
    xi, yi = x.astype(int), y.astype(int)
    keep = np.isin(S.G[yi, xi], gs) & S.inside[yi, xi]
    if p < 1.0:
        keep &= rng.random(len(x)) < p
    if weight is not None:
        keep &= rng.random(len(x)) < weight[yi, xi]
    return np.stack([x[keep], y[keep]], -1).astype(np.float32)


# ----------------------------------------------------------------------------- canvas
class Canvas:
    def __init__(self, S, ground, seed=1):
        self.S = S
        self.c = np.array(ground, np.float32).copy()
        if self.c.ndim == 1:
            self.c = np.tile(self.c, (S.H, S.W, 1))
        self.h = np.zeros((S.H, S.W), np.float32)
        self.H, self.W = S.H, S.W
        self.xs = np.arange(self.W, dtype=np.float32)
        self.ys = np.arange(self.H, dtype=np.float32)
        self.bristles = make_bristles(np.random.default_rng(seed))

    def stroke(self, pts, r, col, op=1.0, brow=0, dry=0.0, taper=0.4, g=None, tone=0.13,
               hgt=1.0, ridge=1.0):
        pts = np.asarray(pts, np.float32)
        x0 = int(max(pts[:, 0].min() - r - 2, 0))
        x1 = int(min(pts[:, 0].max() + r + 3, self.W))
        y0 = int(max(pts[:, 1].min() - r - 2, 0))
        y1 = int(min(pts[:, 1].max() + r + 3, self.H))
        if x1 <= x0 or y1 <= y0:
            return
        px = self.xs[x0:x1][None, None, :]
        py = self.ys[y0:y1][None, :, None]
        a, b = pts[:-1], pts[1:]
        bx = (b[:, 0] - a[:, 0])[:, None, None]
        by = (b[:, 1] - a[:, 1])[:, None, None]
        L2 = np.maximum(bx * bx + by * by, 1e-6)
        ax = a[:, 0][:, None, None]
        ay = a[:, 1][:, None, None]
        t = np.clip(((px - ax) * bx + (py - ay) * by) / L2, 0, 1)
        dx = px - (ax + t * bx)
        dy = py - (ay + t * by)
        d2 = dx * dx + dy * dy
        crs = bx * (py - ay) - by * (px - ax)
        if len(a) == 1:
            k = np.zeros(d2.shape[1:], int)
            d2, tt, cr = d2[0], t[0], crs[0]
        else:
            k = d2.argmin(0)
            d2 = np.take_along_axis(d2, k[None], 0)[0]
            tt = np.take_along_axis(t, k[None], 0)[0]
            cr = np.take_along_axis(crs, k[None], 0)[0]
        seglen = np.sqrt(L2[:, 0, 0])
        cum = np.concatenate([[0.0], np.cumsum(seglen)])
        u = (cum[k] + tt * seglen[k]) / (cum[-1] + 1e-6)
        d = np.sqrt(d2)
        w = r * (taper + (1 - taper) * np.sqrt(np.sin(np.pi * np.clip(u, 0, 1))))
        w = np.maximum(w, 0.6)
        edge = np.clip(w - d + 0.5, 0, 1)
        if not edge.any():
            return
        v = np.clip(np.where(cr >= 0, d, -d) / w, -1, 1)
        idx = ((v + 1) * 0.5 * (self.bristles.shape[1] - 1)).astype(int)
        bri = self.bristles[brow % self.bristles.shape[0]][idx]
        alpha = edge * (1 - dry * (0.25 + 0.75 * u) * (1 - bri) ** 1.5)
        alpha = alpha * op
        if g is not None:
            alpha = alpha * self.S.clip(g)[y0:y1, x0:x1]
        al = alpha[..., None]
        tn = (1 + tone * (bri - 0.5))[..., None]
        cb = self.c[y0:y1, x0:x1]
        cb += (np.clip(col * tn, 0, 1) - cb) * al
        hb = self.h[y0:y1, x0:x1]
        hv = hgt * ((1 - ridge) + ridge * (0.45 + 0.55 * bri)) * np.sqrt(np.maximum(1 - v * v, 0))
        hb += (hv - hb) * alpha

    def finish(self, shade=0.07, weave=0.012, seed=3):
        out = self.c
        if shade:
            hm = ndi.gaussian_filter(self.h, 0.8)
            gy, gx = np.gradient(hm)
            sh = np.clip(-0.9 * (gx + gy) * 0.7071 * shade / 0.07, -shade, shade)
            out = out * (1 + sh)[..., None]
        if weave:
            rng = np.random.default_rng(seed)
            wv = weave * (np.sin(2 * np.pi * self.S.xx / 3.3) + np.sin(2 * np.pi * self.S.yy / 3.3 + 1))
            gr = 0.02 * ndi.gaussian_filter(rng.standard_normal((self.H, self.W)).astype(np.float32), 0.7)
            out = out * (1 + wv + gr)[..., None]
        return np.clip(out, 0, 1)


# ----------------------------------------------------------------------------- flat stamps
def disc_patch(r):
    n = int(np.ceil(r)) + 2
    y, x = np.mgrid[-n:n + 1, -n:n + 1].astype(np.float32)
    d = np.sqrt(x * x + y * y)
    return np.clip(r - d + 0.5, 0, 1)


def rect_patch(hw, hh, ang):
    n = int(np.ceil(np.hypot(hw, hh))) + 2
    y, x = np.mgrid[-n:n + 1, -n:n + 1].astype(np.float32)
    c, s = np.cos(ang), np.sin(ang)
    u = x * c + y * s
    v = -x * s + y * c
    return np.clip(np.minimum(hw - np.abs(u), hh - np.abs(v)) + 0.5, 0, 1)


def stamp(canvas, patch, x, y, col, op=1.0, clipmap=None):
    n = patch.shape[0] // 2
    x, y = int(round(x)), int(round(y))
    H, W = canvas.shape[:2]
    x0, y0, x1, y1 = x - n, y - n, x + n + 1, y + n + 1
    px0, py0 = max(0 - x0, 0), max(0 - y0, 0)
    x0c, y0c, x1c, y1c = max(x0, 0), max(y0, 0), min(x1, W), min(y1, H)
    if x1c <= x0c or y1c <= y0c:
        return
    p = patch[py0:py0 + (y1c - y0c), px0:px0 + (x1c - x0c)] * op
    if clipmap is not None:
        p = p * clipmap[y0c:y1c, x0c:x1c]
    cb = canvas[y0c:y1c, x0c:x1c]
    cb += (col - cb) * p[..., None]


# ----------------------------------------------------------------------------- generic layer
def layer(S, cv, group, spacing, radius, length, field, colfn, rng, ref_sigma=None, jitter=0.45,
          p=1.0, weight=None, op=(0.9, 1.0), dry=(0.1, 0.5), taper=(0.3, 0.55), fc=0.7,
          step=None, tone=0.13, hgt=1.0, ridge=1.0, rscale=(0.85, 1.15), lscale=(0.7, 1.2),
          seeds=None, clipg=True, straight=False):
    """Paint one pass of strokes in `group` (int or tuple).
    radius/length: scalar or fn(seeds)->array. colfn(seeds, refcols)->(N,3)."""
    gs = group if isinstance(group, (tuple, list)) else (group,)
    if seeds is None:
        seeds = grid_seeds(S, tuple(gs), spacing, rng, jitter, p, weight)
    N = len(seeds)
    if N == 0:
        return 0
    xi, yi = seeds[:, 0].astype(int), seeds[:, 1].astype(int)
    r0 = radius(seeds) if callable(radius) else np.full(N, radius, np.float32)
    ln = length(seeds) if callable(length) else np.full(N, length, np.float32)
    rad = r0 * rng.uniform(*rscale, N)
    ln = ln * rng.uniform(*lscale, N)
    refs = S.ref(ref_sigma if ref_sigma else max(1.0, float(np.median(rad)) * 0.6))[yi, xi]
    cols = colfn(seeds, refs)
    st = step if step else max(1.5, float(np.median(rad)) * 0.9)
    kmax = np.maximum(1, np.round(0.5 * ln / st)).astype(int)
    gseed = S.G[yi, xi]
    P = np.zeros((N, 0, 2))
    out_n = 0
    order = rng.permutation(N)
    brows = rng.integers(0, 160, N)
    ops = rng.uniform(*op, N)
    drys = rng.uniform(*dry, N)
    taps = rng.uniform(*taper, N)
    # trace per group (stop test needs the seed group)
    for g in np.unique(gseed):
        sel = np.nonzero(gseed == g)[0]
        Pg, nb, nf, K = trace(S, seeds[sel], field, kmax[sel], st, g, fc)
        order_g = rng.permutation(len(sel))
        for j in order_g:
            i = sel[j]
            pts = Pg[j, K - nb[j]: K + 1 + nf[j]]
            if straight and len(pts) > 2:
                pts = pts[[0, -1]]
            if len(pts) < 2:
                th = 0.5 * np.arctan2(field[yi[i], xi[i], 1], field[yi[i], xi[i], 0])
                dd = np.array([np.cos(th), np.sin(th)], np.float32) * max(rad[i], 1.5) * 0.7
                pts = np.stack([pts[0] - dd, pts[0] + dd])
            cv.stroke(pts, rad[i], cols[i], ops[i], brows[i], drys[i], taps[i],
                      g=int(g) if clipg else None, tone=tone, hgt=hgt, ridge=ridge)
            out_n += 1
    return out_n


def finalize(S, out):
    return common.keep_border(out, S.L)
