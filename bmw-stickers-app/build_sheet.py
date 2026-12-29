#!/usr/bin/env python3
"""Compose a sparse A4 BMW cake-sticker sheet with cutting margins."""

from PIL import Image, ImageDraw, ImageFont
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets"
OUT_PNG = ROOT / "bmw_cake_stickers_a4.png"
OUT_PDF = ROOT / "bmw_cake_stickers_a4.pdf"

DPI = 300
PAGE_W = round(210 / 25.4 * DPI)  # 2480
PAGE_H = round(297 / 25.4 * DPI)  # 3508


def mm(value: float) -> int:
    return round(value / 25.4 * DPI)


def flatten(im: Image.Image) -> Image.Image:
    if im.mode == "RGBA":
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.split()[-1])
        return bg
    return im.convert("RGB")


def trim_bbox(im: Image.Image, thresh: int = 246) -> Image.Image:
    px = im.load()
    w, h = im.size
    minx, miny, maxx, maxy = w, h, -1, -1
    for y in range(h):
        for x in range(w):
            r, g, b = px[x, y]
            if r < thresh or g < thresh or b < thresh:
                if x < minx:
                    minx = x
                if y < miny:
                    miny = y
                if x > maxx:
                    maxx = x
                if y > maxy:
                    maxy = y
    if maxx < 0:
        return im
    pad = 2
    return im.crop(
        (
            max(0, minx - pad),
            max(0, miny - pad),
            min(w, maxx + 1 + pad),
            min(h, maxy + 1 + pad),
        )
    )


def flood_cutout(im: Image.Image, thresh: int = 28) -> Image.Image:
    """Remove near-white background connected to the edges."""
    work = im.copy()
    marker = (255, 0, 255)
    for xy in ((0, 0), (work.width - 1, 0), (0, work.height - 1), (work.width - 1, work.height - 1)):
        ImageDraw.floodfill(work, xy, marker, thresh=thresh)
    px = work.load()
    w, h = work.size
    minx, miny, maxx, maxy = w, h, -1, -1
    for y in range(h):
        for x in range(w):
            if px[x, y] != marker:
                if x < minx:
                    minx = x
                if y < miny:
                    miny = y
                if x > maxx:
                    maxx = x
                if y > maxy:
                    maxy = y
    cropped = work.crop((minx, miny, maxx + 1, maxy + 1))
    out = Image.new("RGB", cropped.size, (255, 255, 255))
    src = cropped.load()
    dst = out.load()
    for y in range(cropped.height):
        for x in range(cropped.width):
            if src[x, y] != marker:
                dst[x, y] = src[x, y]
    return out


def fit(im: Image.Image, max_w: int, max_h: int) -> Image.Image:
    scale = min(max_w / im.width, max_h / im.height)
    size = (max(1, round(im.width * scale)), max(1, round(im.height * scale)))
    return im.resize(size, Image.Resampling.LANCZOS)


def draw_stripes(width: int, height: int) -> Image.Image:
    """Three M bars in the official M colors sampled from the Wikimedia logo."""
    im = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(im)
    colors = [(120, 168, 225), (25, 68, 109), (203, 41, 39)]
    bar_w = width * 0.18
    gap = width * 0.08
    slant = height * 0.42
    total = 3 * bar_w + 2 * gap
    x0 = (width - total) / 2
    for i, color in enumerate(colors):
        x = x0 + i * (bar_w + gap)
        draw.polygon(
            [
                (x + slant, height * 0.12),
                (x + slant + bar_w, height * 0.12),
                (x + bar_w, height * 0.88),
                (x, height * 0.88),
            ],
            fill=color,
        )
    return im


class Sheet:
    def __init__(self):
        self.im = Image.new("RGB", (PAGE_W, PAGE_H), (255, 255, 255))
        self.draw = ImageDraw.Draw(self.im)

    def card(self, art: Image.Image, x: int, y: int, card_w: int, card_h: int, pad: int):
        self.draw.rounded_rectangle(
            (x, y, x + card_w - 1, y + card_h - 1),
            radius=mm(2),
            outline=(196, 196, 196),
            width=max(2, mm(0.25)),
            fill=(255, 255, 255),
        )
        fitted = fit(art, card_w - 2 * pad, card_h - 2 * pad)
        px = x + (card_w - fitted.width) // 2
        py = y + (card_h - fitted.height) // 2
        self.im.paste(fitted, (px, py))


def load_cutout(name: str) -> Image.Image:
    return flood_cutout(flatten(Image.open(ASSETS / name)))


def load_trim(name: str) -> Image.Image:
    return trim_bbox(flatten(Image.open(ASSETS / name)))


def main():
    white_car = load_cutout("bmw_white_car.jpg")
    blue_car = load_cutout("bmw_blue_car.jpg")
    roundel = trim_bbox(flatten(Image.open(ASSETS / "bmw_roundel_official.png")), thresh=250)
    m_logo = load_cutout("bmw_m_logo_official.png")
    m4 = load_cutout("bmw_m4_text.jpg")
    wheel = load_cutout("bmw_wheel.jpg")
    flags = load_cutout("checkered_flags.jpg")
    tires = load_cutout("tire_stack.jpg")
    trophy = load_cutout("gold_trophy.jpg")
    band = load_trim("checkered_band.jpg")

    sheet = Sheet()
    margin = mm(10)
    gap = mm(9)
    pad = mm(4)
    inner_w = PAGE_W - 2 * margin

    y = margin

    # Cars: large, full width
    car_h = mm(56)
    sheet.card(white_car, margin, y, inner_w, car_h, pad)
    y += car_h + gap

    car2_h = mm(46)
    sheet.card(blue_car, margin, y, inner_w, car2_h, pad)
    y += car2_h + gap

    # Logos: large roundel, official M mark, medium roundel
    logo_h = mm(44)
    logo_w = mm(44)
    m_w = inner_w - 2 * logo_w - 2 * gap
    sheet.card(roundel, margin, y, logo_w, logo_h, pad)
    sheet.card(m_logo, margin + logo_w + gap, y, m_w, logo_h, pad)
    sheet.card(roundel, margin + logo_w + gap + m_w + gap, y, logo_w, logo_h, pad)
    y += logo_h + gap

    # Accessories
    acc_h = mm(42)
    acc_w = (inner_w - 3 * gap) // 4
    items = [wheel, flags, tires, trophy]
    for i, art in enumerate(items):
        sheet.card(art, margin + i * (acc_w + gap), y, acc_w, acc_h, pad)
    y += acc_h + gap

    # M4 wordmark, which already includes the M stripes
    row_h = mm(24)
    sheet.card(m4, margin, y, inner_w, row_h, pad)
    y += row_h + gap

    # Band
    band_h = mm(18)
    sheet.card(band, margin, y, inner_w, band_h, pad)
    y += band_h

    print(f"page {PAGE_W}x{PAGE_H}, content bottom {y}px, spare {PAGE_H - margin - y}px")
    if y > PAGE_H - margin:
        raise SystemExit("layout overflows the page")

    sheet.im.save(OUT_PNG, dpi=(DPI, DPI))
    sheet.im.save(OUT_PDF, "PDF", resolution=DPI)
    print("wrote", OUT_PNG, OUT_PDF)


if __name__ == "__main__":
    main()
