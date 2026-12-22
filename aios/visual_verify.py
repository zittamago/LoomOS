"""Pure-stdlib visual & geometric sanity verifiers for Blender/Unity renders.

Closes the gap between "file exists" and real 3D/visual sanity at 0 model
decodes and 0 external dependencies (no Pillow/OpenCV required):

1. ``decode_png_rgb``: full 8-bit PNG decoder supporting Grayscale/RGB/RGBA
   and all five PNG scanline filters (None/Sub/Up/Average/Paeth).
2. ``analyze_png_render`` / ``verify_render_visual``: catches pitch-black
   renders, blown-out white frames, flat/blank frames, and off-camera
   subjects where the foreground occupies < 1.5% of the image.
3. ``verify_scene_geometry``: catches sunken meshes below floor_z,
   zero-volume degenerate meshes, and collapsed/coincident multi-part
   objects (e.g., all table legs accidentally left at the same center).
"""
from __future__ import annotations

import math
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .verifier import Verdict


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def decode_png_rgb(path: Path) -> tuple[int, int, list[tuple[int, int, int]]]:
    """Decode an 8-bit non-interlaced PNG into (width, height, [(r,g,b)...])."""
    data = Path(path).read_bytes()
    if len(data) < 33 or data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG file")
    width = height = bit_depth = color_type = interlace = 0
    idat = bytearray()
    pos = 8
    while pos + 8 <= len(data):
        clen, ctype = struct.unpack_from(">I4s", data, pos)
        chunk = data[pos + 8:pos + 8 + clen]
        pos += 12 + clen
        if ctype == b"IHDR":
            width, height, bit_depth, color_type, _, _, interlace = \
                struct.unpack(">IIBBBBB", chunk)
        elif ctype == b"IDAT":
            idat.extend(chunk)
        elif ctype == b"IEND":
            break
    if bit_depth != 8 or interlace != 0:
        raise ValueError(
            f"unsupported PNG format bit_depth={bit_depth} interlace={interlace}")
    bpp_map = {0: 1, 2: 3, 4: 2, 6: 4}
    if color_type not in bpp_map:
        raise ValueError(f"unsupported PNG color_type={color_type}")
    bpp = bpp_map[color_type]
    raw = zlib.decompress(bytes(idat))
    stride = width * bpp
    expected = height * (1 + stride)
    if len(raw) < expected:
        raise ValueError("truncated PNG IDAT payload")

    prev = bytearray(stride)
    pixels: list[tuple[int, int, int]] = []
    idx = 0
    for _ in range(height):
        ftype = raw[idx]
        idx += 1
        row = bytearray(raw[idx:idx + stride])
        idx += stride
        if ftype == 1:  # Sub
            for i in range(bpp, stride):
                row[i] = (row[i] + row[i - bpp]) & 0xFF
        elif ftype == 2:  # Up
            for i in range(stride):
                row[i] = (row[i] + prev[i]) & 0xFF
        elif ftype == 3:  # Average
            for i in range(stride):
                left = row[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif ftype == 4:  # Paeth
            for i in range(stride):
                left = row[i - bpp] if i >= bpp else 0
                up = prev[i]
                ul = prev[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + _paeth(left, up, ul)) & 0xFF
        elif ftype != 0:
            raise ValueError(f"unknown PNG filter {ftype}")

        if color_type == 0:
            for i in range(0, stride, 1):
                v = row[i]
                pixels.append((v, v, v))
        elif color_type == 4:
            for i in range(0, stride, 2):
                v = row[i]
                pixels.append((v, v, v))
        elif color_type == 2:
            for i in range(0, stride, 3):
                pixels.append((row[i], row[i + 1], row[i + 2]))
        elif color_type == 6:
            for i in range(0, stride, 4):
                pixels.append((row[i], row[i + 1], row[i + 2]))
        prev = row

    return width, height, pixels


@dataclass(frozen=True)
class RenderVisualReport:
    width: int
    height: int
    mean_luma: float
    std_luma: float
    non_bg_ratio: float
    center_non_bg_ratio: float

    def to_dict(self) -> dict:
        return {
            "width": self.width,
            "height": self.height,
            "mean_luma": self.mean_luma,
            "std_luma": self.std_luma,
            "non_bg_ratio": self.non_bg_ratio,
            "center_non_bg_ratio": self.center_non_bg_ratio,
        }


def analyze_png_render(path: Path) -> RenderVisualReport:
    """Compute luma, contrast, and foreground-framing statistics on a PNG."""
    w, h, pixels = decode_png_rgb(path)
    n = max(1, len(pixels))
    lumas = [0.299 * r + 0.587 * g + 0.114 * b for r, g, b in pixels]
    mean_l = sum(lumas) / n
    var_l = sum((v - mean_l) ** 2 for v in lumas) / n
    std_l = math.sqrt(var_l)

    # Estimate background color from the 4 corners (median/average).
    corners = [
        pixels[0],
        pixels[w - 1],
        pixels[(h - 1) * w],
        pixels[h * w - 1],
    ]
    bg = (
        sum(c[0] for c in corners) / 4.0,
        sum(c[1] for c in corners) / 4.0,
        sum(c[2] for c in corners) / 4.0,
    )

    def _is_fg(px: tuple[int, int, int]) -> bool:
        return (abs(px[0] - bg[0]) + abs(px[1] - bg[1])
                + abs(px[2] - bg[2])) > 36.0

    non_bg = sum(1 for px in pixels if _is_fg(px))
    x0, x1 = w // 4, max(w // 4 + 1, (3 * w) // 4)
    y0, y1 = h // 4, max(h // 4 + 1, (3 * h) // 4)
    c_fg = 0
    c_tot = 0
    for y in range(y0, y1):
        row_off = y * w
        for x in range(x0, x1):
            c_tot += 1
            if _is_fg(pixels[row_off + x]):
                c_fg += 1

    return RenderVisualReport(
        width=w,
        height=h,
        mean_luma=round(mean_l, 2),
        std_luma=round(std_l, 2),
        non_bg_ratio=round(non_bg / n, 4),
        center_non_bg_ratio=round(c_fg / max(1, c_tot), 4),
    )


def verify_render_visual(
    path: Path,
    *,
    min_width: int = 64,
    min_height: int = 64,
    min_std_luma: float = 5.0,
    min_mean_luma: float = 3.0,
    max_mean_luma: float = 252.0,
    min_subject_ratio: float = 0.015,
) -> Verdict:
    """Deterministic visual sanity check on a rendered PNG (0 model decodes)."""
    p = Path(path)
    art = f"visual:{p.name}"
    if not p.exists():
        return Verdict(False, art, f"render missing: {p}")
    try:
        rep = analyze_png_render(p)
    except Exception as exc:
        return Verdict(False, art, f"PNG decode error: {exc}")
    if rep.width < min_width or rep.height < min_height:
        return Verdict(False, art,
                       f"render too small: {rep.width}x{rep.height}")
    if rep.mean_luma < min_mean_luma:
        return Verdict(False, art,
                       f"render too dark/black (mean_luma={rep.mean_luma})")
    if rep.mean_luma > max_mean_luma:
        return Verdict(False, art,
                       f"render blown out white (mean_luma={rep.mean_luma})")
    if rep.std_luma < min_std_luma:
        return Verdict(False, art,
                       f"render flat/no contrast (std_luma={rep.std_luma})")
    if rep.non_bg_ratio < min_subject_ratio:
        return Verdict(False, art,
                       f"subject missing/off-camera "
                       f"(non_bg_ratio={rep.non_bg_ratio})")
    return Verdict(
        True,
        f"{art}#{rep.width}x{rep.height},luma={rep.mean_luma},"
        f"std={rep.std_luma},fg={rep.non_bg_ratio}")


def verify_scene_geometry(
    report: Optional[dict],
    *,
    floor_z: float = 0.0,
    tolerance: float = 0.05,
    forbid_coincident_centers: bool = True,
    min_center_dist: float = 0.01,
) -> Verdict:
    """Deterministic 3D bounding-box sanity check on a Blender scene report.

    Catches meshes sunk below floor_z, zero-volume degenerate meshes, and
    multi-part models whose components were accidentally left overlapping at
    the exact same 3D center.
    """
    art = "geometry:scene"
    if not report:
        return Verdict(False, art, "no scene report")
    meshes = [o for o in report.get("objects", []) if o.get("type") == "MESH"]
    if not meshes:
        return Verdict(False, art, "scene contains 0 mesh objects")
    centers: list[tuple[str, tuple[float, float, float]]] = []
    for o in meshes:
        bb = o.get("bbox")
        if not bb:
            continue
        bmin, bmax = bb["min"], bb["max"]
        if bmin[2] < floor_z - tolerance:
            return Verdict(False, art,
                           f"{o['name']} sunk below floor "
                           f"(min_z={bmin[2]} < {floor_z - tolerance})")
        dx = bmax[0] - bmin[0]
        dy = bmax[1] - bmin[1]
        dz = bmax[2] - bmin[2]
        if dx <= 0 and dy <= 0 and dz <= 0:
            return Verdict(False, art, f"{o['name']} has zero volume")
        centers.append((
            o["name"],
            ((bmin[0] + bmax[0]) / 2.0,
             (bmin[1] + bmax[1]) / 2.0,
             (bmin[2] + bmax[2]) / 2.0),
        ))
    if forbid_coincident_centers:
        for i in range(len(centers)):
            n1, c1 = centers[i]
            for j in range(i + 1, len(centers)):
                n2, c2 = centers[j]
                dist = math.sqrt(sum((a - b) ** 2 for a, b in zip(c1, c2)))
                if dist < min_center_dist:
                    return Verdict(
                        False, art,
                        f"collapsed meshes: {n1} and {n2} share center "
                        f"(dist={dist:.4f})")
    return Verdict(True, f"{art}#meshes={len(meshes)}")
