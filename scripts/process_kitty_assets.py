"""Convert generated 3D Hello Kitty images into transparent sprites and multi-size .ico."""

from __future__ import annotations

from collections import deque
import math
import os
from PIL import Image


BRAIN_DIR = r"C:\Users\SUC VAT\.gemini\antigravity\brain\5bb7f196-23ec-461c-ae4e-3b49c9ca65de"
ICON_SRC = os.path.join(BRAIN_DIR, "raw_kitty_icon_1797257630906.jpg")
WAVE_SRC = os.path.join(BRAIN_DIR, "hello_kitty_3d_waving_1797257633585.jpg")
HAPPY_SRC = os.path.join(BRAIN_DIR, "hello_kitty_celebration_1797257637540.jpg")


def _color_dist(c1: tuple[int, int, int], c2: tuple[int, int, int]) -> float:
    return math.sqrt((c1[0] - c2[0]) ** 2 + (c1[1] - c2[1]) ** 2 + (c1[2] - c2[2]) ** 2)


def make_rounded_icon(src_path: str, assets_dir: str) -> None:
    img = Image.open(src_path).convert("RGBA")
    w, h = img.size
    px = img.load()

    # Flood-fill pure white outer corners outside the baby-pink rounded square
    visited = set()
    q = deque([(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)])
    for pt in q:
        visited.add(pt)

    while q:
        x, y = q.popleft()
        r, g, b, a = px[x, y]
        # White corner pixels have high R,G,B and low saturation
        if r > 240 and g > 240 and b > 240:
            px[x, y] = (r, g, b, 0)
            for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if 0 <= nx < w and 0 <= ny < h and (nx, ny) not in visited:
                    visited.add((nx, ny))
                    q.append((nx, ny))

    # Anti-alias 1px boundary between white corner and pink badge
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            r, g, b, a = px[x, y]
            if a > 0 and r > 235 and g > 228 and b > 232:
                has_trans = any(px[nx, ny][3] == 0 for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)))
                if has_trans:
                    px[x, y] = (r, g, b, 128)

    png_out = os.path.join(assets_dir, "hello_kitty.png")
    ico_out = os.path.join(assets_dir, "hello_kitty.ico")
    header_out = os.path.join(assets_dir, "kitty_header.png")

    img.resize((256, 256), Image.Resampling.LANCZOS).save(png_out, "PNG")
    img.resize((66, 66), Image.Resampling.LANCZOS).save(header_out, "PNG")
    img.save(
        ico_out,
        format="ICO",
        sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)],
    )


def remove_mint_bg(src_path: str, out_path: str, max_dim: int = 164) -> None:
    img = Image.open(src_path).convert("RGBA")
    w, h = img.size
    px = img.load()

    bg_sample = px[10, 10][:3]

    def is_mint_bg(rgb: tuple[int, int, int]) -> bool:
        r, g, b = rgb
        dist = _color_dist(rgb, bg_sample)
        # Strict mint-green check so neutral white fur is never eaten
        return (g - r >= 30 and g >= b + 10 and dist < 85) or (dist < 38 and g - r >= 22)

    visited = set()
    q = deque()
    for x in range(w):
        q.append((x, 0))
        q.append((x, h - 1))
        visited.add((x, 0))
        visited.add((x, h - 1))
    for y in range(h):
        q.append((0, y))
        q.append((w - 1, y))
        visited.add((0, y))
        visited.add((w - 1, y))

    while q:
        x, y = q.popleft()
        r, g, b, a = px[x, y]
        if is_mint_bg((r, g, b)):
            px[x, y] = (r, g, b, 0)
            for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if 0 <= nx < w and 0 <= ny < h and (nx, ny) not in visited:
                    visited.add((nx, ny))
                    q.append((nx, ny))

    # Also clear small trapped mint-green pockets (e.g., between raised paw and cheek)
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a > 0 and g - r >= 34 and g - b >= 14 and _color_dist((r, g, b), bg_sample) < 75:
                px[x, y] = (r, g, b, 0)

    # Soften & de-spill green fringe pixels bordering transparent background
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            r, g, b, a = px[x, y]
            if a == 0:
                continue
            trans_neighbors = sum(
                1 for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)) if px[nx, ny][3] == 0
            )
            if trans_neighbors > 0 and g > r + 10 and g > b:
                new_g = min(g, int((r + b) * 0.5))
                new_a = max(60, a - trans_neighbors * 38)
                px[x, y] = (r, new_g, b, new_a)

    bbox = img.getbbox()
    if bbox:
        img = img.crop(bbox)

    # Fit inside max_dim x max_dim preserving aspect ratio
    cw, ch = img.size
    scale = min(max_dim / float(cw), max_dim / float(ch))
    new_size = (max(1, int(cw * scale)), max(1, int(ch * scale)))
    img = img.resize(new_size, Image.Resampling.LANCZOS)
    img.save(out_path, "PNG")


def main() -> None:
    assets_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "assets"))
    os.makedirs(assets_dir, exist_ok=True)
    make_rounded_icon(ICON_SRC, assets_dir)
    remove_mint_bg(WAVE_SRC, os.path.join(assets_dir, "kitty_wave.png"), max_dim=156)
    remove_mint_bg(HAPPY_SRC, os.path.join(assets_dir, "kitty_happy.png"), max_dim=164)
    print("Processed all realistic 3D Hello Kitty assets in:", assets_dir)


if __name__ == "__main__":
    main()
