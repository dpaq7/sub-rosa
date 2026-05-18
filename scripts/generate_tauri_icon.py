"""Normalize the checked-in source icon used by `tauri icon`.

The final platform icon files are generated from this PNG via:

    npm run tauri icon src-tauri/icons/sub-rosa-source.png
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs" / "sub-rosa-icon.png"
OUT = ROOT / "src-tauri" / "icons" / "sub-rosa-source.png"
SIZE = 1024


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)

    image = Image.open(SOURCE).convert("RGBA")
    image.thumbnail((SIZE, SIZE), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    canvas.alpha_composite(
        image,
        ((SIZE - image.width) // 2, (SIZE - image.height) // 2),
    )
    canvas.save(OUT)
    print(OUT)


if __name__ == "__main__":
    main()
