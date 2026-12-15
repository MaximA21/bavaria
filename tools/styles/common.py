"""Inputs and outputs for the style scripts in tools/styles/ (used by tools/build_paintings.py).

The inputs come from environment variables, set by build_paintings.py:
    STYLE_BASE    the spring painting, 2400x800 PNG (paint_garden.py --png)
    STYLE_LABELS  its label map, 8-bit PNG (paint_garden.py --labels); the legend is the .json next to it
    STYLE_OUT     folder for the results

    img     float32 HxWx3 in 0..1
    labels  uint8   HxW, values index NAMES: 0 paper (torn border), 1 sky, 2 cloud, 3 far-mountains,
            4 near-mountains, 5 snow, 6 hills, 7 forest, 8 village, 9 lake, 10 meadow, 11 trees,
            12 irises, 13 branch
"""
import json
import os
import pathlib
import time

import numpy as np
from PIL import Image

BASE = pathlib.Path(os.environ["STYLE_BASE"])
LABELS = pathlib.Path(os.environ["STYLE_LABELS"])
OUT = pathlib.Path(os.environ["STYLE_OUT"])
PAPER = np.array([253, 252, 248], np.float32) / 255

NAMES = {int(k): v for k, v in json.loads(LABELS.with_suffix(".json").read_text()).items()}
ID = {v: k for k, v in NAMES.items()}


def load():
    img = np.asarray(Image.open(BASE).convert("RGB"), np.float32) / 255
    labels = np.asarray(Image.open(LABELS))
    assert img.shape[:2] == labels.shape == (800, 2400)
    return img, labels


def mask(labels, *names):
    return np.isin(labels, [ID[n] for n in names])


def keep_border(out, labels, color=PAPER):
    out = out.copy()
    out[labels == 0] = color
    return out


def save(out, slug, title, family, method, artists="", seconds=None, notes=""):
    """Write <STYLE_OUT>/<slug>.png (the other arguments are kept for compatibility with lab/)."""
    OUT.mkdir(parents=True, exist_ok=True)
    arr = out if out.dtype == np.uint8 else (np.clip(out, 0, 1) * 255 + 0.5).astype(np.uint8)
    assert arr.shape == (800, 2400, 3), arr.shape
    Image.fromarray(arr).save(OUT / f"{slug}.png")
    print(f"  {slug}: {seconds:.1f}s" if seconds else f"  {slug}")


class Timer:
    def __enter__(self):
        self.t0 = time.time()
        return self

    def __exit__(self, *a):
        self.seconds = time.time() - self.t0
