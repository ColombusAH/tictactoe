#!/usr/bin/env python3
"""Compose a free-cut A4 BMW cake-sticker sheet.

Each sticker keeps its own outline and sits on white paper.
There are no card frames and no cut boxes.
"""

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets"
OUT_PNG = ROOT / "bmw_cake_stickers_a4.png"
OUT_PDF = ROOT / "bmw_cake_stickers_a4.pdf"

DPI = 300
PAGE_W = round(210 / 25.4 * DPI)  # 2480
PAGE_H = round(297 / 25.4 * DPI)  # 3508
MIN_GAP_MM = 5.0
EDGE_MM = 5.5


def mm(value: float) -> int:
    return round(value / 25.4 * DPI)


def flatten(im: Image.Image) -> Image.Image:
    if im.mode == "RGBA":
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.split()[-1])
        return bg
    return im.convert("RGB")


def trim_bbox(im: Image.Image, thresh: int = 246) -> Image.Image:
    arr = np.asarray(im.convert("RGB"))
    ink = np.any(arr < thresh, axis=2)
    ys, xs = np.where(ink)
    if len(xs) == 0:
        return im
    pad = 2
    x0 = max(0, int(xs.min()) - pad)
    y0 = max(0, int(ys.min()) - pad)
    x1 = min(im.width, int(xs.max()) + 1 + pad)
    y1 = min(im.height, int(ys.max()) + 1 + pad)
    return im.crop((x0, y0, x1, y1))


def cutout_rgba(im: Image.Image, thresh: int = 28) -> Image.Image:
    """Remove near-white background connected to the edges. Keep enclosed white."""
    rgb = flatten(im)
    work = rgb.copy()
    marker = (255, 0, 255)
    w, h = work.size
    seeds = (
        (0, 0),
        (w - 1, 0),
        (0, h - 1),
        (w - 1, h - 1),
        (w // 2, 0),
        (w // 2, h - 1),
        (0, h // 2),
        (w - 1, h // 2),
    )
    for xy in seeds:
        if work.getpixel(xy) != marker:
            ImageDraw.floodfill(work, xy, marker, thresh=thresh)
    marked = np.asarray(work)
    src = np.asarray(rgb)
    bg = (marked[:, :, 0] == 255) & (marked[:, :, 1] == 0) & (marked[:, :, 2] == 255)
    alpha = np.where(bg, 0, 255).astype(np.uint8)
    ys, xs = np.where(alpha > 0)
    if len(xs) == 0:
        raise SystemExit("cutout removed the whole image")
    pad = 2
    x0 = max(0, int(xs.min()) - pad)
    y0 = max(0, int(ys.min()) - pad)
    x1 = min(w, int(xs.max()) + 1 + pad)
    y1 = min(h, int(ys.max()) + 1 + pad)
    # Drop isolated specks left by the photo background.
    labeled, count = ndimage.label(alpha > 0)
    if count > 1:
        sizes = ndimage.sum(alpha > 0, labeled, range(1, count + 1))
        keep = np.zeros(count + 1, dtype=bool)
        for index, size in enumerate(sizes, start=1):
            if size >= 40:
                keep[index] = True
        alpha = np.where(keep[labeled], alpha, 0)
        ys, xs = np.where(alpha > 0)
    rgba = np.dstack([src, alpha])[y0:y1, x0:x1]
    return Image.fromarray(rgba, "RGBA")


def connected_graphic(im: Image.Image, close_px: int) -> Image.Image:
    """Keep separate ink, such as letters, as one cuttable sticker."""
    rgb = trim_bbox(flatten(im), thresh=248)
    arr = np.asarray(rgb)
    ink = np.any(arr < 242, axis=2)
    if close_px % 2 == 0:
        close_px += 1
    # Bridge the gaps between letters, stripes, and the next word.
    bridge = np.ones((3, max(9, close_px)), dtype=bool)
    closed = ndimage.binary_closing(ink, structure=bridge, iterations=2)
    closed = ndimage.binary_dilation(closed, iterations=max(3, close_px // 4))
    filled = ndimage.binary_fill_holes(closed)
    labeled, count = ndimage.label(filled)
    if count != 1:
        # Last resort: join every piece into one cuttable sticker.
        filled = ndimage.binary_dilation(filled, iterations=close_px)
        filled = ndimage.binary_fill_holes(filled)
    # Keep a little white around the letters so the cut line is easy to follow.
    filled = ndimage.binary_dilation(filled, iterations=3)
    alpha = np.where(filled, 255, 0).astype(np.uint8)
    # Paint non-ink pixels inside the sticker white, so letter gaps stay solid.
    out = arr.copy()
    out[~ink & filled] = (255, 255, 255)
    ys, xs = np.where(alpha > 0)
    pad = 2
    x0 = max(0, int(xs.min()) - pad)
    y0 = max(0, int(ys.min()) - pad)
    x1 = min(rgb.width, int(xs.max()) + 1 + pad)
    y1 = min(rgb.height, int(ys.max()) + 1 + pad)
    rgba = np.dstack([out, alpha])[y0:y1, x0:x1]
    return Image.fromarray(rgba, "RGBA")


def fit_width(im: Image.Image, width_mm: float) -> Image.Image:
    width = max(1, mm(width_mm))
    height = max(1, round(im.height * width / im.width))
    return im.resize((width, height), Image.Resampling.LANCZOS)


def load_cutout(name: str, thresh: int = 28) -> Image.Image:
    cache = Path("/tmp/bmw-cutouts")
    cache.mkdir(exist_ok=True)
    cached = cache / f"{Path(name).stem}_{thresh}.png"
    src = ASSETS / name
    if cached.exists() and cached.stat().st_mtime >= src.stat().st_mtime:
        return Image.open(cached).convert("RGBA")
    cut = cutout_rgba(Image.open(src), thresh=thresh)
    cut.save(cached)
    return cut


class Sheet:
    def __init__(self):
        self.im = Image.new("RGB", (PAGE_W, PAGE_H), (255, 255, 255))
        self.ink = np.zeros((PAGE_H, PAGE_W), dtype=bool)
        self.labels = np.zeros((PAGE_H, PAGE_W), dtype=np.int32)
        self.placed = []

    def paste(self, name: str, art: Image.Image, x_mm: float, y_mm: float):
        art = art.convert("RGBA")
        x = mm(x_mm)
        y = mm(y_mm)
        if x < mm(EDGE_MM) or y < mm(EDGE_MM):
            raise SystemExit(f"{name} is closer than {EDGE_MM} mm to the page edge")
        if x + art.width > PAGE_W - mm(EDGE_MM) or y + art.height > PAGE_H - mm(EDGE_MM):
            raise SystemExit(
                f"{name} runs past the page edge at {x_mm},{y_mm} "
                f"size {art.width}x{art.height}px"
            )

        alpha = art.split()[-1]
        mask = alpha.point(lambda p: 255 if p > 20 else 0)
        shadow = mask.filter(ImageFilter.GaussianBlur(radius=max(1, mm(0.4))))
        shade = Image.new("RGB", art.size, (208, 208, 208))
        self.im.paste(
            shade,
            (x + mm(0.35), y + mm(0.55)),
            shadow.point(lambda p: int(p * 0.32)),
        )
        self.im.paste(art, (x, y), mask)

        piece = np.asarray(mask) > 0
        ident = len(self.placed) + 1
        self.ink[y : y + art.height, x : x + art.width] |= piece
        region = self.labels[y : y + art.height, x : x + art.width]
        region[piece] = ident
        self.placed.append((name, x, y, art.width, art.height, ident))
        print(
            f"{name:18} {x_mm:6.1f},{y_mm:5.1f} mm  "
            f"{art.width / DPI * 25.4:5.1f}x{art.height / DPI * 25.4:4.1f} mm"
        )

    def check_gaps(self):
        gap = mm(MIN_GAP_MM)
        # Distance between separate ink regions must stay at least the gap.
        _, count = ndimage.label(self.ink)
        if count != len(self.placed):
            raise SystemExit(
                f"expected {len(self.placed)} separate stickers, found {count} ink groups"
            )
        # For each sticker, the nearest other ink must be at least MIN_GAP_MM away.
        for name, x, y, w, h, ident in self.placed:
            pad = gap + mm(2)
            x0 = max(0, x - pad)
            y0 = max(0, y - pad)
            x1 = min(PAGE_W, x + w + pad)
            y1 = min(PAGE_H, y + h + pad)
            region = self.labels[y0:y1, x0:x1]
            mine = region == ident
            if not np.any(mine):
                raise SystemExit(f"{name} has no ink on the sheet")
            others = (region > 0) & ~mine
            if not np.any(others):
                continue
            dist = ndimage.distance_transform_edt(~others)
            nearest = float(dist[mine].min())
            if nearest + 0.5 < gap:
                raise SystemExit(
                    f"{name} is only {nearest / DPI * 25.4:.1f} mm from another sticker"
                )
            print(f"  gap {name:18} {nearest / DPI * 25.4:4.1f} mm")


def main():
    art = {
        "white": load_cutout("bmw_white_car.jpg"),
        "red": load_cutout("bmw_m4_real.jpg"),
        "m5": load_cutout("bmw_m5_photo.jpg"),
        "x5": load_cutout("bmw_x5_real.jpg"),
        "blue": load_cutout("bmw_blue_car.jpg"),
        "m3": load_cutout("bmw_m3_real.jpg"),
        "z4": load_cutout("bmw_z4_photo.jpg"),
        "wheel": load_cutout("bmw_wheel.jpg"),
        "flags": connected_graphic(Image.open(ASSETS / "checkered_flags.jpg"), close_px=24),
        "tires": load_cutout("tire_stack.jpg"),
        "trophy": load_cutout("gold_trophy.jpg"),
        "mlogo": load_cutout("bmw_m_logo_official.png", thresh=18),
        "roundel": load_cutout("bmw_roundel_official.png", thresh=18),
        "m4": connected_graphic(Image.open(ASSETS / "bmw_m4_text.jpg"), close_px=46),
        "band": connected_graphic(Image.open(ASSETS / "checkered_band.jpg"), close_px=18),
    }

    sheet = Sheet()

    def put(name, key, x, y, width):
        sheet.paste(name, fit_width(art[key], width), x, y)

    # Free silhouettes, mixed sizes, open white between them.
    put("white convertible", "white", 6.5, 6.4, 93.0)
    put("red M4", "red", 110.2, 6.8, 93.2)

    put("gray M5", "m5", 6.5, 56.2, 94.0)
    put("black X5", "x5", 109.8, 55.6, 93.6)

    put("blue sedan", "blue", 6.5, 111.2, 100.0)
    put("roundel large", "roundel", 115.0, 110.0, 33.0)
    put("roundel medium", "roundel", 153.5, 112.5, 27.0)
    put("roundel small", "roundel", 186.0, 114.0, 17.5)

    put("orange Z4", "z4", 6.5, 150.0, 104.0)
    put("M logo", "mlogo", 118.0, 150.4, 50.0)
    put("roundel 20", "roundel", 176.5, 149.6, 22.0)
    put("blue M3", "m3", 117.2, 174.4, 85.5)

    put("wheel", "wheel", 6.8, 207.2, 27.5)
    put("flags", "flags", 40.6, 209.6, 30.5)
    put("tires", "tires", 80.4, 208.6, 23.5)
    put("trophy", "trophy", 110.4, 208.4, 20.4)
    put("wheel small", "wheel", 138.0, 208.8, 25.5)
    put("roundel 22", "roundel", 176.0, 210.4, 22.0)

    put("M4 wordmark", "m4", 7.0, 240.8, 94.0)
    put("roundel 18", "roundel", 112.0, 240.2, 16.0)
    put("roundel 16", "roundel", 134.0, 240.6, 15.0)
    put("roundel 15", "roundel", 155.0, 240.8, 14.5)
    put("roundel 14", "roundel", 175.5, 241.0, 14.0)

    put("checkered band", "band", 8.0, 261.4, 120.0)
    put("roundel band", "roundel", 145.0, 261.0, 16.0)
    put("roundel band small", "roundel", 167.0, 261.4, 15.0)
    put("roundel band tiny", "roundel", 187.5, 261.8, 14.0)
    put("checkered band short", "band", 42.0, 279.6, 96.0)

    sheet.check_gaps()
    bottom = max(y + h for _, _, y, _, h, _ in sheet.placed)
    print(
        f"page {PAGE_W}x{PAGE_H}, stickers {len(sheet.placed)}, "
        f"content bottom {bottom}px, spare {PAGE_H - bottom}px"
    )

    sheet.im.save(OUT_PNG, dpi=(DPI, DPI))
    sheet.im.save(OUT_PDF, "PDF", resolution=DPI)
    print("wrote", OUT_PNG, OUT_PDF)


if __name__ == "__main__":
    main()
