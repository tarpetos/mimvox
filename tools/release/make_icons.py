#!/usr/bin/env python3
"""Generate the app icon set, its labeled variants for mimvox-server, mimvox-mcp and the API docs, and the icon of
license files into tools/release/icons/ (committed):
``uv run --with pillow python tools/release/make_icons.py``."""

from __future__ import annotations

import math
from collections.abc import Callable
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

OUT = Path(__file__).absolute().parent / "icons"
PNG_SIZES = (16, 32, 48, 64, 128, 256, 512, 1024)
FONT = Path(__file__).absolute().parents[2] / "crates" / "desktop" / "assets" / "fonts" / "NotoSans-Bold.ttf"
# name: (label, font size as a share of the side, whether an .ico is made)
LABELS = {"api": ("API", 0.24, False), "mcp": ("MCP", 0.24, True), "server": ("SERVER", 0.16, True)}
LABEL_SIZES = (16, 24, 32, 48, 64, 256)
# Below this the label cannot be read: the plain app icon instead.
LABEL_MIN = 32

TOP = (34, 52, 78)
BOTTOM = (7, 12, 21)
GLOW = (156, 210, 255)
BAR = (196, 228, 255)
FOLD = (112, 134, 166)
SEAL = (255, 210, 122)
SEAL_DARK = (217, 150, 46)
SEAL_EDGE = (92, 58, 0)
PAGE = (0.13, 0.04, 0.87, 0.96)
FOLD_SIDE = 0.2
LICENSE_SIZES = (16, 24, 32, 48, 64, 128, 256)


def lerp(a: tuple[int, ...], b: tuple[int, ...], t: float) -> tuple[int, ...]:
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def diagonal_mask(size: int) -> Image.Image:
    v = Image.linear_gradient("L").resize((size, size), Image.BILINEAR)
    h = v.rotate(90).transpose(Image.FLIP_LEFT_RIGHT)
    return Image.blend(v, h, 0.5)


def tile(s: int, inset: int) -> Image.Image:
    margin = round(s * 0.07)
    radius = round((s - 2 * margin) * 0.235)
    mask = Image.new("L", (s, s), 0)
    box = (margin + inset, margin + inset, s - margin - inset, s - margin - inset)
    ImageDraw.Draw(mask).rounded_rectangle(box, radius - inset, fill=255)
    return mask


def page(s: int, inset: int) -> Image.Image:
    """A sheet with its top right corner cut off."""
    left, top, right, bottom = (round(s * v) for v in PAGE)
    mask = Image.new("L", (s, s), 0)
    d = ImageDraw.Draw(mask)
    d.rounded_rectangle((left + inset, top + inset, right - inset, bottom - inset), round(s * 0.085) - inset, fill=255)
    # The cut runs at 45 degrees, so its inset is longer along the edges.
    cut = round(s * FOLD_SIDE + inset * 0.6)
    d.polygon([(right - cut, top), (right, top), (right, top + cut)], fill=0)
    return mask


def render(size: int, bars: int, outline: Callable[[int, int], Image.Image] = tile) -> Image.Image:
    s = size * 4
    shape = outline(s, 0)
    left, _, right, _ = shape.getbbox()
    width = right - left - 1

    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))

    shadow = Image.new("L", (s, s), 0)
    off = round(s * 0.018)
    shadow.paste(shape.point(lambda p: p * 120 // 255), (0, off))
    shadow = shadow.filter(ImageFilter.GaussianBlur(s * 0.022))
    img.paste(Image.new("RGBA", (s, s), (2, 4, 8, 255)), (0, 0), shadow)

    body = Image.composite(
        Image.new("RGBA", (s, s), (*TOP, 255)),
        Image.new("RGBA", (s, s), (*BOTTOM, 255)),
        diagonal_mask(s).point(lambda p: 255 - p),
    )
    img.paste(body, (0, 0), shape)

    fade = Image.linear_gradient("L").transpose(Image.FLIP_TOP_BOTTOM).resize((s, s), Image.BILINEAR)
    fade = fade.point(lambda p: int(p * 0.12 if p > 128 else p * 0.12 * (p / 128) ** 2))
    fade = ImageChops.multiply(fade, shape)
    img = Image.alpha_composite(
        img,
        Image.merge(
            "RGBA", (Image.new("L", (s, s), 255), Image.new("L", (s, s), 255), Image.new("L", (s, s), 255), fade)
        ),
    )

    bloom = Image.new("L", (s, s), 0)
    ImageDraw.Draw(bloom).ellipse((s * 0.45, s * 0.55, s * 1.05, s * 1.15), fill=38)
    bloom = ImageChops.multiply(bloom.filter(ImageFilter.GaussianBlur(s * 0.09)), shape)
    img = Image.alpha_composite(
        img,
        Image.merge(
            "RGBA",
            (Image.new("L", (s, s), GLOW[0]), Image.new("L", (s, s), GLOW[1]), Image.new("L", (s, s), GLOW[2]), bloom),
        ),
    )

    rim_w = max(2, round(s * 0.014))
    ring = ImageChops.subtract(shape, outline(s, rim_w))
    vgrad = Image.linear_gradient("L").transpose(Image.FLIP_TOP_BOTTOM).resize((s, s), Image.BILINEAR)
    ring = ImageChops.multiply(ring, vgrad.point(lambda p: 25 + int(p * 0.45)))
    img = Image.alpha_composite(
        img,
        Image.merge(
            "RGBA", (Image.new("L", (s, s), 255), Image.new("L", (s, s), 255), Image.new("L", (s, s), 255), ring)
        ),
    )

    cx, cy = s / 2, s / 2
    span = width * 0.58
    pitch = span / (bars - 1)
    bar_w = pitch * 0.52
    heights = []
    for i in range(bars):
        t = (i / (bars - 1)) * 2 - 1
        env = math.cos(t * math.pi / 2) ** 1.2  # 0 at the edges, 1 at the center
        ripple = 0.82 + 0.18 * math.cos(i * 2.1)
        heights.append(max(0.16, env * ripple) * width * 0.52)

    wave = Image.new("L", (s, s), 0)
    d = ImageDraw.Draw(wave)
    for i, h in enumerate(heights):
        x = cx - span / 2 + i * pitch
        d.rounded_rectangle((x - bar_w / 2, cy - h / 2, x + bar_w / 2, cy + h / 2), bar_w / 2, fill=255)

    glow = wave.filter(ImageFilter.GaussianBlur(s * 0.03)).point(lambda p: min(255, int(p * 1.1)))
    img = Image.alpha_composite(
        img,
        Image.merge(
            "RGBA",
            (Image.new("L", (s, s), GLOW[0]), Image.new("L", (s, s), GLOW[1]), Image.new("L", (s, s), GLOW[2]), glow),
        ),
    )

    shade = Image.linear_gradient("L").transpose(Image.FLIP_TOP_BOTTOM).resize((s, s), Image.BILINEAR)
    bar_alpha = ImageChops.multiply(wave, shade.point(lambda p: 215 + int(p * 40 / 255)))
    img = Image.alpha_composite(
        img,
        Image.merge(
            "RGBA",
            (Image.new("L", (s, s), BAR[0]), Image.new("L", (s, s), BAR[1]), Image.new("L", (s, s), BAR[2]), bar_alpha),
        ),
    )

    return img.resize((size, size), Image.LANCZOS)


def labeled(icon: Image.Image, label: str, font_size: float) -> Image.Image:
    s = icon.width
    font = ImageFont.truetype(str(FONT), int(s * font_size))
    text = Image.new("RGBA", icon.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(text)
    left, top, right, bottom = draw.textbbox((0, 0), label, font=font)
    pos = ((s - (right - left)) / 2 - left, int(s * 0.74) - (bottom - top) / 2 - top)
    draw.text(pos, label, font=font, fill=(255, 255, 255, 255))
    glow = Image.new("RGBA", icon.size, (0, 0, 0, 0))
    ImageDraw.Draw(glow).text(pos, label, font=font, fill=(120, 180, 255, 200))
    out = icon.copy()
    out.alpha_composite(glow.filter(ImageFilter.GaussianBlur(s * 22 / 1024)))
    out.alpha_composite(text)
    return out


def license_icon(size: int) -> Image.Image:
    """The app icon as a page with a seal: the icon of a .mvxlic file."""
    small = size <= 32
    img = render(size * 4, 7 if size > 48 else 5 if size > 24 else 3, page)
    s = img.width
    draw = ImageDraw.Draw(img)
    x, y, f = round(s * PAGE[2]), round(s * PAGE[1]), round(s * FOLD_SIDE)
    draw.polygon([(x - f, y), (x, y + f), (x - f, y + f)], fill=(*FOLD, 255))

    cx, cy, r = s * 0.77, s * 0.77, s * (0.18 if small else 0.135)
    edge = max(3, round(s * 0.013))
    if not small:
        for side in (-1, 1):
            tail = [(0.02, 0.0), (0.105, 0.0), (0.122, 0.215), (0.068, 0.18), (0.02, 0.215)]
            points = [(cx + side * u * s, cy + v * s) for u, v in tail]
            draw.polygon(points, fill=(*SEAL_DARK, 255), outline=(*SEAL_EDGE, 255), width=edge)
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(*SEAL, 255), outline=(*SEAL_EDGE, 255), width=edge)
    if not small:
        ring = r * 0.68
        draw.ellipse((cx - ring, cy - ring, cx + ring, cy + ring), outline=(*SEAL_DARK, 255), width=edge)
        check = [(cx - r * 0.34, cy + r * 0.02), (cx - r * 0.08, cy + r * 0.28), (cx + r * 0.36, cy - r * 0.26)]
        draw.line(check, fill=(*SEAL_EDGE, 255), width=round(r * 0.17), joint="curve")
    return img.resize((size, size), Image.LANCZOS)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    images: dict[int, Image.Image] = {}
    for n in PNG_SIZES:
        # Fewer, fatter bars stay legible when tiny.
        images[n] = render(n, bars=5 if n <= 48 else 7)
        images[n].save(OUT / f"icon_{n}x{n}.png")
    images[1024].save(OUT / "icon.png")

    images[256].save(OUT / "icon.ico", sizes=[(n, n) for n in (16, 32, 48, 64, 128, 256)])
    images[1024].save(OUT / "icon.icns", sizes=[(n, n) for n in (16, 32, 64, 128, 256, 512, 1024)])

    for name, (label, font_size, ico) in LABELS.items():
        big = labeled(images[1024], label, font_size)
        sized = {
            n: big.resize((n, n), Image.LANCZOS) if n >= LABEL_MIN else images.get(n) or render(n, bars=5)
            for n in LABEL_SIZES
        }
        for n, image in sized.items():
            image.save(OUT / f"{name}_{n}x{n}.png")
        if ico:
            sized[256].save(
                OUT / f"{name}.ico",
                sizes=[(n, n) for n in LABEL_SIZES],
                append_images=[sized[n] for n in LABEL_SIZES if n != 256],
            )

    files = {n: license_icon(n) for n in (*LICENSE_SIZES, 512, 1024)}
    files[256].save(OUT / "license_256x256.png")
    files[256].save(
        OUT / "license.ico",
        sizes=[(n, n) for n in LICENSE_SIZES],
        append_images=[files[n] for n in LICENSE_SIZES if n != 256],
    )
    files[1024].save(OUT / "license.icns", append_images=[files[n] for n in (32, 64, 128, 256, 512)])
    print(f"wrote {len(list(OUT.iterdir()))} files to {OUT}")


if __name__ == "__main__":
    main()
