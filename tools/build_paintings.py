#!/usr/bin/env python3
"""Build the garden header paintings: the spring watercolour, then Monet and Van Gogh versions of it.

    python3 tools/build_paintings.py

Steps (about 1 minute):
  1. paint_garden.py paints the spring scene (watercolour + gouache) and its label map
  2. styles/impressionist.py paints it again with short broken-colour strokes (Monet)
  3. styles/van_gogh.py paints it again with long swirling impasto strokes (Van Gogh)
  4. paint_garden.py --export writes the web files for each version:
     garden/painting-<style>-{2400,1200}.{avif,webp}, -1200.jpg, -m1000.{avif,webp} (mobile crop)
The garden page (build_garden.py) shows one of the versions at random on each visit.
"""
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
STYLES = ["monet", "van-gogh"]


def run(*args, env=None):
    subprocess.run([sys.executable, *map(str, args)], check=True, cwd=ROOT, env=env)


def main():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        spring, labels = tmp / "spring.png", tmp / "labels.png"
        print("spring")
        run(TOOLS / "paint_garden.py", "--png", spring, "--labels", labels)
        print("monet")
        run(TOOLS / "styles/impressionist.py", spring, tmp / "monet.png", "--seed", "7")
        print("van gogh")
        env = dict(os.environ, STYLE_BASE=str(spring), STYLE_LABELS=str(labels), STYLE_OUT=str(tmp))
        run(TOOLS / "styles/van_gogh.py", env=env)
        for style in STYLES:
            # brush texture hides compression artifacts: lower quality, half the bytes, no visible change
            run(TOOLS / "paint_garden.py", "--export", tmp / f"{style}.png", "--out", f"garden/painting-{style}",
                "--avif-q", "45", "--webp-q", "76")
        if os.environ.get("KEEP_PNG"):
            for name in ["spring", "monet", "van-gogh"]:
                (ROOT / os.environ["KEEP_PNG"]).mkdir(parents=True, exist_ok=True)
                (tmp / f"{name}.png").replace(ROOT / os.environ["KEEP_PNG"] / f"{name}.png")


if __name__ == "__main__":
    main()
