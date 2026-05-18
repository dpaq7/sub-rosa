"""Generate the source icon used by `tauri icon`.

The final platform icon files are generated from this PNG via:

    npm run tauri icon src-tauri/icons/sub-rosa-source.png
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "src-tauri" / "icons" / "sub-rosa-source.png"
SIZE = 1024


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/System/Library/Fonts/Supplemental/Helvetica.ttc",
        "/Library/Fonts/Arial Bold.ttf",
    ]
    for candidate in candidates:
        path = Path(candidate)
        if path.exists():
            return ImageFont.truetype(str(path), size=size)
    return ImageFont.load_default()


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)

    image = Image.new("RGB", (SIZE, SIZE), "#143142")
    draw = ImageDraw.Draw(image)

    margin = 112
    draw.rounded_rectangle(
        (margin, margin, SIZE - margin, SIZE - margin),
        radius=120,
        fill="#f4f7f5",
    )
    draw.rounded_rectangle(
        (margin + 38, margin + 38, SIZE - margin - 38, SIZE - margin - 38),
        radius=88,
        outline="#2e6f56",
        width=34,
    )

    font = _font(300)
    text = "SR"
    bbox = draw.textbbox((0, 0), text, font=font)
    text_width = bbox[2] - bbox[0]
    text_height = bbox[3] - bbox[1]
    position = ((SIZE - text_width) / 2, (SIZE - text_height) / 2 - 26)
    draw.text(position, text, font=font, fill="#143142")

    image.save(OUT)
    print(OUT)


if __name__ == "__main__":
    main()
