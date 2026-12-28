"""Crop service photos from the services flyer."""
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
FLYER = ROOT / "static" / "images" / "services-flyer.png"
OUT_DIR = ROOT / "static" / "images"


def main() -> None:
    flyer = Image.open(FLYER)
    width, height = flyer.size
    column_width = width // 3

    # Photo band only — skip icons/text above each service photo.
    bottom = height - 6

    crops = [
        ("service-tables.jpg", (4, int(height * 0.76), column_width - 4, bottom)),
        ("service-sound.jpg", (column_width + 4, int(height * 0.785), column_width * 2 - 4, bottom)),
        ("service-van.jpg", (column_width * 2 + 4, int(height * 0.76), width - 4, bottom)),
    ]

    for filename, box in crops:
        image = flyer.crop(box).convert("RGB")
        output = OUT_DIR / filename
        image.save(output, quality=92)
        print(f"{filename}: box={box} size={image.size}")


if __name__ == "__main__":
    main()
