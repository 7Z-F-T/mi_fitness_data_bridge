"""Generate product icons for PyInstaller and AppImage builds.

Pure Python (no Pillow/cairo) so release builds need no native image tooling.
The icon is a neutral rounded square with an ECG line; it contains no user data.

    python scripts/generate_icons.py

Writes ``packaging/icons/icon.png``, ``icon.ico`` and ``icon.icns`` (gitignored).
"""

from __future__ import annotations

import argparse
import math
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MASTER_SIZE = 1024
ICON_SIZES = (16, 24, 32, 48, 64, 128, 256, 512, 1024)
ICNS_TYPES = {
    16: "icp4",
    32: "icp5",
    64: "icp6",
    128: "ic07",
    256: "ic08",
    512: "ic09",
    1024: "ic10",
}

_BG_TOP = (17, 26, 48)
_BG_BOTTOM = (7, 12, 24)
_ACCENT = (52, 211, 153)

# Fractions of the canvas: a heartbeat line across the tile.
_ECG_POINTS = (
    (0.185, 0.527),
    (0.342, 0.527),
    (0.410, 0.625),
    (0.488, 0.371),
    (0.571, 0.605),
    (0.664, 0.527),
    (0.814, 0.527),
)


def _rounded_rect_coverage(
    x: float, y: float, size: int, margin: float, radius: float
) -> float:
    half = (size - 2 * margin) / 2
    center = size / 2
    dx = abs(x - center) - (half - radius)
    dy = abs(y - center) - (half - radius)
    outside = math.hypot(max(dx, 0.0), max(dy, 0.0))
    inside = min(max(dx, dy), 0.0)
    distance = outside + inside - radius
    return max(0.0, min(1.0, 0.5 - distance))


def _segment_distance(
    px: float, py: float, x1: float, y1: float, x2: float, y2: float
) -> float:
    dx = x2 - x1
    dy = y2 - y1
    if dx == 0 and dy == 0:
        return math.hypot(px - x1, py - y1)
    t = ((px - x1) * dx + (py - y1) * dy) / (dx * dx + dy * dy)
    t = max(0.0, min(1.0, t))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def render_master(size: int = MASTER_SIZE) -> bytearray:
    """Render the icon at ``size`` pixels as straight-alpha RGBA bytes."""
    margin = size * 0.045
    radius = size * 0.215
    half_line = size * 0.034
    points = [(size * fx, size * fy) for fx, fy in _ECG_POINTS]

    background = bytearray(size * size)
    for y in range(size):
        row = y * size
        for x in range(size):
            coverage = _rounded_rect_coverage(
                x + 0.5, y + 0.5, size, margin, radius
            )
            background[row + x] = int(round(255 * coverage))

    line = bytearray(size * size)
    for (x1, y1), (x2, y2) in zip(points, points[1:], strict=False):
        min_x = max(0, int(min(x1, x2) - half_line - 2))
        max_x = min(size - 1, int(max(x1, x2) + half_line + 2))
        min_y = max(0, int(min(y1, y2) - half_line - 2))
        max_y = min(size - 1, int(max(y1, y2) + half_line + 2))
        for y in range(min_y, max_y + 1):
            row = y * size
            for x in range(min_x, max_x + 1):
                distance = _segment_distance(
                    x + 0.5, y + 0.5, x1, y1, x2, y2
                )
                coverage = max(0.0, min(1.0, half_line + 0.5 - distance))
                value = int(round(255 * coverage))
                index = row + x
                if value > line[index]:
                    line[index] = value

    rgba = bytearray(size * size * 4)
    for y in range(size):
        ratio = y / max(size - 1, 1)
        bg = tuple(
            int(_BG_TOP[channel] * (1 - ratio) + _BG_BOTTOM[channel] * ratio)
            for channel in range(3)
        )
        row = y * size
        for x in range(size):
            index = row + x
            alpha = background[index]
            line_alpha = line[index] / 255.0
            offset = index * 4
            rgba[offset] = int(bg[0] * (1 - line_alpha) + _ACCENT[0] * line_alpha)
            rgba[offset + 1] = int(
                bg[1] * (1 - line_alpha) + _ACCENT[1] * line_alpha
            )
            rgba[offset + 2] = int(
                bg[2] * (1 - line_alpha) + _ACCENT[2] * line_alpha
            )
            rgba[offset + 3] = alpha
    return rgba


def resize(src: bytes, src_size: int, dst_size: int) -> bytearray:
    """Alpha-weighted box downscale from ``src_size`` to ``dst_size``."""
    if src_size == dst_size:
        return bytearray(src)
    scale = src_size / dst_size
    out = bytearray(dst_size * dst_size * 4)
    for y in range(dst_size):
        y0 = int(y * scale)
        y1 = max(y0 + 1, int((y + 1) * scale))
        for x in range(dst_size):
            x0 = int(x * scale)
            x1 = max(x0 + 1, int((x + 1) * scale))
            red = green = blue = alpha = 0
            count = 0
            for source_y in range(y0, y1):
                base = source_y * src_size * 4
                for source_x in range(x0, x1):
                    index = base + source_x * 4
                    pixel_alpha = src[index + 3]
                    red += src[index] * pixel_alpha
                    green += src[index + 1] * pixel_alpha
                    blue += src[index + 2] * pixel_alpha
                    alpha += pixel_alpha
                    count += 1
            offset = (y * dst_size + x) * 4
            if alpha:
                out[offset] = red // alpha
                out[offset + 1] = green // alpha
                out[offset + 2] = blue // alpha
            out[offset + 3] = alpha // count
    return out


def _chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def png_bytes(size: int, rgba: bytes) -> bytes:
    stride = size * 4
    raw = bytearray()
    for y in range(size):
        raw.append(0)  # filter type: none
        raw.extend(rgba[y * stride : (y + 1) * stride])
    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return b"".join(
        (
            b"\x89PNG\r\n\x1a\n",
            _chunk(b"IHDR", header),
            _chunk(b"IDAT", zlib.compress(bytes(raw), 9)),
            _chunk(b"IEND", b""),
        )
    )


def ico_bytes(images: dict[int, bytes]) -> bytes:
    sizes = sorted(images)
    entries = bytearray()
    payload = bytearray()
    offset = 6 + 16 * len(sizes)
    for size in sizes:
        data = images[size]
        dimension = 0 if size >= 256 else size
        entries.extend(
            struct.pack(
                "<BBBBHHII", dimension, dimension, 0, 0, 1, 32, len(data), offset
            )
        )
        payload.extend(data)
        offset += len(data)
    return bytes(struct.pack("<HHH", 0, 1, len(sizes)) + entries + payload)


def icns_bytes(images: dict[int, bytes]) -> bytes:
    blocks = bytearray()
    for size, type_name in ICNS_TYPES.items():
        data = images.get(size)
        if data is None:
            continue
        blocks.extend(type_name.encode("ascii"))
        blocks.extend(struct.pack(">I", len(data) + 8))
        blocks.extend(data)
    return bytes(b"icns" + struct.pack(">I", len(blocks) + 8) + blocks)


def generate(output_dir: Path, master_size: int = MASTER_SIZE) -> dict[str, Path]:
    if master_size < 16:
        raise ValueError("master_size must be at least 16")
    output_dir.mkdir(parents=True, exist_ok=True)
    master = render_master(master_size)
    sizes = [size for size in ICON_SIZES if size <= master_size]
    images = {
        size: png_bytes(size, resize(master, master_size, size)) for size in sizes
    }
    png_size = max((size for size in sizes if size <= 512), default=sizes[-1])

    paths = {
        "png": output_dir / "icon.png",
        "ico": output_dir / "icon.ico",
        "icns": output_dir / "icon.icns",
    }
    paths["png"].write_bytes(images[png_size])
    paths["ico"].write_bytes(
        ico_bytes({size: data for size, data in images.items() if size <= 256})
    )
    paths["icns"].write_bytes(
        icns_bytes({size: data for size, data in images.items() if size in ICNS_TYPES})
    )
    return paths


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "packaging" / "icons",
        help="output directory (default: packaging/icons)",
    )
    parser.add_argument(
        "--master-size",
        type=int,
        default=MASTER_SIZE,
        help="render size before downscaling (default: 1024)",
    )
    args = parser.parse_args(argv)

    paths = generate(args.output, master_size=args.master_size)
    for label, path in paths.items():
        print(f"{label}: {path} ({path.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
