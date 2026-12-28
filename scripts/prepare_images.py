"""Crop high-quality section images from the marketing composite."""
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
IMG = ROOT / "static" / "images"
SOURCE = IMG / "marketing-source.png"
CARD_SIZE = (800, 450)
HERO_SIZE = (1920, 1080)
POSTER_WIDTH = 1024


def contain_width(image: Image.Image, width: int) -> Image.Image:
    ratio = width / image.width
    size = (width, max(1, round(image.height * ratio)))
    return image.convert("RGB").resize(size, Image.Resampling.LANCZOS)


def cover_crop(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    return ImageOps.fit(image.convert("RGB"), size, method=Image.Resampling.LANCZOS)


def save_jpeg(image: Image.Image, path: Path, quality: int = 92) -> None:
    image.convert("RGB").save(path, quality=quality, optimize=True)


def main() -> None:
    source = Image.open(SOURCE)
    width, height = source.size

    # Layout measured from marketing-source.png (1024x682).
    hero_box = (0, 0, width, 304)

    service_boxes = {
        "service-tables.jpg": (8, 315, 330, 458),
        "service-sound.jpg": (345, 315, 665, 434),
        # Bottom-right gallery panel — wider shot, full van visible.
        "service-van.jpg": (772, 532, 1022, 680),
    }

    hero = cover_crop(source.crop(hero_box), HERO_SIZE)
    save_jpeg(hero, IMG / "hero-bg.jpg", quality=90)
    print("hero-bg.jpg", hero.size, "<-", hero_box)

    for filename, box in service_boxes.items():
        card = cover_crop(source.crop(box), CARD_SIZE)
        save_jpeg(card, IMG / filename)
        print(filename, card.size, "<-", box)

    poster = contain_width(source, POSTER_WIDTH)
    save_jpeg(poster, IMG / "services-poster.jpg", quality=90)
    print("services-poster.jpg", poster.size, "<- full composite")


if __name__ == "__main__":
    main()
