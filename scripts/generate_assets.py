"""Generate supersampled Hello Kitty icon assets (.png and multi-size .ico)."""

from __future__ import annotations

import os
from PIL import Image, ImageDraw


def draw_hello_kitty_icon(out_dir: str) -> tuple[str, str]:
    os.makedirs(out_dir, exist_ok=True)
    size = 1024
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    outline = (45, 22, 34, 255)
    white = (255, 255, 255, 255)
    pink_bg = (255, 220, 235, 255)
    pink_border = (255, 133, 179, 255)
    bow_pink = (255, 59, 127, 255)
    bow_hi = (255, 122, 168, 255)
    nose_yellow = (255, 200, 44, 255)
    blush = (255, 182, 209, 210)
    stroke = 24

    # Soft rounded squircle badge so the icon pops on both dark and light desktops
    d.rounded_rectangle([40, 40, 984, 984], radius=240, fill=pink_bg, outline=pink_border, width=22)

    # Cat ears + head seamless silhouette (draw outer outline layer first, then inner white fill!)
    left_ear_outer = [(186, 445), (206, 152), (455, 306)]
    right_ear_outer = [(838, 445), (818, 152), (569, 306)]
    d.polygon(left_ear_outer, fill=outline)
    d.polygon(right_ear_outer, fill=outline)
    d.ellipse([156, 266, 868, 854], fill=outline)

    # Inner white fill (creates crisp uniform dark border with zero seams)
    left_ear_inner = [(212, 435), (228, 186), (438, 322)]
    right_ear_inner = [(812, 435), (796, 186), (586, 322)]
    d.polygon(left_ear_inner, fill=white)
    d.polygon(right_ear_inner, fill=white)
    d.ellipse([180, 290, 844, 830], fill=white)

    # Soft blush cheeks
    d.ellipse([245, 595, 345, 650], fill=blush)
    d.ellipse([679, 595, 779, 650], fill=blush)

    # Classic vertical-oval eyes
    d.ellipse([325, 515, 385, 595], fill=outline)
    d.ellipse([639, 515, 699, 595], fill=outline)
    # Tiny eye shine
    d.ellipse([342, 530, 360, 548], fill=white)
    d.ellipse([656, 530, 674, 548], fill=white)

    # Yellow oval nose
    d.ellipse([468, 588, 556, 646], fill=nose_yellow, outline=outline, width=16)

    # Whiskers (3 each side)
    whiskers = [
        ((120, 520), (248, 545)),
        ((105, 595), (244, 600)),
        ((128, 672), (255, 652)),
        ((904, 520), (776, 545)),
        ((919, 595), (780, 600)),
        ((896, 672), (769, 652)),
    ]
    for p1, p2 in whiskers:
        d.line([p1, p2], fill=outline, width=20)

    # Signature Hello Kitty pink bow on top-right ear
    # Left & right bow loops (rotated look via polygons + ellipses)
    bow_layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    bd = ImageDraw.Draw(bow_layer)
    # Left wing
    bd.ellipse([545, 195, 705, 345], fill=bow_pink, outline=outline, width=20)
    # Right wing
    bd.ellipse([695, 250, 865, 410], fill=bow_pink, outline=outline, width=20)
    # Inner creases
    bd.ellipse([605, 250, 665, 305], fill=bow_hi, outline=outline, width=14)
    bd.ellipse([735, 295, 800, 355], fill=bow_hi, outline=outline, width=14)
    # Center knot
    bd.ellipse([645, 245, 745, 345], fill=bow_pink, outline=outline, width=20)

    img = Image.alpha_composite(img, bow_layer)

    png_path = os.path.join(out_dir, "hello_kitty.png")
    ico_path = os.path.join(out_dir, "hello_kitty.ico")

    preview = img.resize((256, 256), Image.Resampling.LANCZOS)
    preview.save(png_path, format="PNG")
    img.save(
        ico_path,
        format="ICO",
        sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)],
    )
    return png_path, ico_path


if __name__ == "__main__":
    p, i = draw_hello_kitty_icon(os.path.join(os.path.dirname(__file__), "..", "assets"))
    print("Generated:", p, i)
