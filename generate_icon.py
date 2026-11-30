"""Regenerate the application icon (pbr_atlas/assets/icon.png and icon.ico)."""

from pathlib import Path

from PIL import Image, ImageDraw

SIZE = 256
OUT = Path(__file__).parent / "pbr_atlas" / "assets"


def draw_icon() -> Image.Image:
    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((8, 8, SIZE - 8, SIZE - 8), radius=44, fill=(34, 38, 46, 255))
    # An "atlas": four differently sized tiles packed in a square (like the sample materials).
    tiles = [
        ((28, 28, 148, 148), (220, 50, 50)),      # big tile
        ((156, 28, 228, 108), (50, 200, 80)),
        ((156, 116, 228, 228), (60, 100, 235)),
        ((28, 156, 148, 228), (235, 210, 50)),
    ]
    for box, color in tiles:
        d.rounded_rectangle(box, radius=10, fill=color + (255,), outline=(255, 255, 255, 235), width=3)
    # checker pattern on the big tile so it reads as a texture
    x0, y0, x1, y1 = 28, 28, 148, 148
    for i in range(4):
        for j in range(4):
            if (i + j) % 2 == 0:
                d.rectangle((x0 + 6 + i * 27, y0 + 6 + j * 27, x0 + 6 + i * 27 + 26, y0 + 6 + j * 27 + 26),
                            fill=(150, 30, 30, 255))
    return img


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    icon = draw_icon()
    icon.save(OUT / "icon.png")
    icon.save(OUT / "icon.ico", sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])
    print("icon written to", OUT)
