"""Grok Spot / NOIC Survival boot splash for the 480x480 round panel.

Stdlib renderer writes raw BGRA for /dev/fb0 so the TECHO5 host can brand the
screen before pygame in the grok-spot chroot starts. Optional PNG via pygame.
"""

from __future__ import annotations

from pathlib import Path

SIZE = 480
BG = (8, 12, 18)
RING = (20, 220, 255)
RING_DIM = (36, 70, 96)
TITLE = (110, 220, 255)
SUB = (180, 196, 210)
GOLD = (255, 176, 32)

# 5x7 caps for splash labels. 1 = pixel on.
_FONT: dict[str, list[str]] = {
    " ": ["00000"] * 7,
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "B": ["11110", "10001", "10001", "11110", "10001", "10001", "11110"],
    "C": ["01110", "10001", "10000", "10000", "10000", "10001", "01110"],
    "D": ["11110", "10001", "10001", "10001", "10001", "10001", "11110"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "G": ["01110", "10001", "10000", "10111", "10001", "10001", "01110"],
    "I": ["11111", "00100", "00100", "00100", "00100", "00100", "11111"],
    "K": ["10001", "10010", "10100", "11000", "10100", "10010", "10001"],
    "L": ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
    "N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    "P": ["11110", "10001", "10001", "11110", "10000", "10000", "10000"],
    "R": ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
    "S": ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
    "T": ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    "U": ["10001", "10001", "10001", "10001", "10001", "10001", "01110"],
    "V": ["10001", "10001", "10001", "10001", "10001", "01010", "00100"],
    "Y": ["10001", "10001", "01010", "00100", "00100", "00100", "00100"],
    "/": ["00001", "00010", "00100", "00100", "01000", "10000", "10000"],
    "-": ["00000", "00000", "00000", "11111", "00000", "00000", "00000"],
}


def _glyph(ch: str) -> list[str]:
    return _FONT.get(ch.upper(), _FONT[" "])


def _in_circle(x: int, y: int, cx: float, cy: float, radius: float) -> bool:
    dx = x + 0.5 - cx
    dy = y + 0.5 - cy
    return dx * dx + dy * dy <= radius * radius


def render_splash_pixels(
    *,
    size: int = SIZE,
    title: str = "GROK SPOT",
    subtitle: str = "NOIC SURVIVAL",
) -> list[list[tuple[int, int, int]]]:
    cx = cy = size / 2.0
    outer = size / 2.0 - 2
    ring_outer = size / 2.0 - 8
    ring_inner = ring_outer - 5
    pixels: list[list[tuple[int, int, int]]] = [[(0, 0, 0) for _ in range(size)] for _ in range(size)]
    for y in range(size):
        row = pixels[y]
        for x in range(size):
            if not _in_circle(x, y, cx, cy, outer):
                continue
            if _in_circle(x, y, cx, cy, ring_outer) and not _in_circle(x, y, cx, cy, ring_inner):
                row[x] = RING
            else:
                row[x] = BG
    # Inner cyan pip (bot visor hint)
    for y in range(size):
        for x in range(size):
            if _in_circle(x, y, cx, cy - 18, 28):
                pixels[y][x] = RING_DIM
            if _in_circle(x, y, cx - 10, cy - 22, 7) or _in_circle(x, y, cx + 10, cy - 22, 7):
                pixels[y][x] = RING
    _blit_text(pixels, title, cy=int(cy + 70), color=TITLE, scale=3)
    _blit_text(pixels, subtitle, cy=int(cy + 110), color=SUB, scale=2)
    return pixels


def _blit_text(
    pixels: list[list[tuple[int, int, int]]],
    text: str,
    *,
    cy: int,
    color: tuple[int, int, int],
    scale: int,
) -> None:
    glyphs = [_glyph(ch) for ch in text]
    width = (5 * scale + scale) * len(glyphs)
    size = len(pixels)
    x0 = max(0, (size - width) // 2)
    y0 = cy
    for index, glyph in enumerate(glyphs):
        gx = x0 + index * (5 * scale + scale)
        for row, bits in enumerate(glyph):
            for col, bit in enumerate(bits):
                if bit != "1":
                    continue
                for dy in range(scale):
                    yy = y0 + row * scale + dy
                    if yy < 0 or yy >= size:
                        continue
                    for dx in range(scale):
                        xx = gx + col * scale + dx
                        if 0 <= xx < size and pixels[yy][xx] != (0, 0, 0):
                            pixels[yy][xx] = color


def pixels_to_bgra(pixels: list[list[tuple[int, int, int]]]) -> bytes:
    out = bytearray()
    for row in pixels:
        for r, g, b in row:
            out.extend((b, g, r, 255))
    return bytes(out)


def render_splash_bgra(*, size: int = SIZE, title: str = "GROK SPOT", subtitle: str = "NOIC SURVIVAL") -> bytes:
    return pixels_to_bgra(render_splash_pixels(size=size, title=title, subtitle=subtitle))


def write_fb0(path: str | Path = "/dev/fb0", *, size: int = SIZE) -> None:
    data = render_splash_bgra(size=size)
    with open(path, "r+b", buffering=0) as fb:
        fb.write(data)


def save_png(path: str | Path, *, size: int = SIZE) -> Path:
    pixels = render_splash_pixels(size=size)
    dest = Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        from PIL import Image
    except ImportError:
        dest.write_bytes(render_splash_bgra(size=size))
        return dest
    img = Image.new("RGB", (size, size))
    img.putdata([px for row in pixels for px in row])
    img.save(dest)
    return dest


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Grok Spot / NOIC boot splash")
    parser.add_argument("--fb", help="Write raw BGRA to this framebuffer (e.g. /dev/fb0)")
    parser.add_argument("--png", help="Write a PNG preview")
    parser.add_argument("--bgra", help="Write raw BGRA to a file")
    parser.add_argument("--size", type=int, default=SIZE)
    args = parser.parse_args(argv)
    if args.fb:
        write_fb0(args.fb, size=args.size)
    if args.png:
        save_png(args.png, size=args.size)
    if args.bgra:
        Path(args.bgra).write_bytes(render_splash_bgra(size=args.size))
    if not (args.fb or args.png or args.bgra):
        save_png("assets/splash/grok-spot-boot.png", size=args.size)
        print("wrote assets/splash/grok-spot-boot.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
