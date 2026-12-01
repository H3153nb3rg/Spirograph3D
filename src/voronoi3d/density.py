"""Dichtebild: ein Graustufenbild steuert, wie dicht die Punkte liegen.

Dunkle Stellen bekommen den Punktabstand ``points.min_distance_mm`` (kleine Zellen),
weiße Stellen den ``density_range``-fachen Abstand (große Zellen), dazwischen linear.
Das Bild wird auf das ganze Blatt gestreckt, oben im Bild ist oben auf dem Blatt.

Gelesen werden PNG-Dateien (Graustufen, RGB, Palette, mit oder ohne Alpha, 1 bis 16 bit,
ohne Interlacing) nur mit numpy und zlib, damit es auch im Python von Blender läuft.
Farbbilder werden nach Helligkeit umgerechnet, Transparenz zählt als Weiß.

Relative Pfade gelten relativ zu ``base_dir`` (Ordner der Parameterdatei bzw. der
Blender-Datei); ``//`` am Anfang (Blender-Schreibweise) bedeutet dasselbe.
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

import numpy as np

from .params import ParameterError, VoronoiDocument

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}  # Farbtyp -> Kanäle je Pixel


def _unfilter(raw: bytes, height: int, stride: int, bpp: int) -> np.ndarray:
    """PNG-Zeilenfilter rückgängig machen; Ergebnis (height, stride) uint8."""
    out = np.zeros((height, stride), dtype=np.uint8)
    prev = np.zeros(stride, dtype=np.int32)
    pos = 0
    for y in range(height):
        kind = raw[pos]
        line = np.frombuffer(raw, dtype=np.uint8, count=stride, offset=pos + 1).astype(np.int32)
        pos += stride + 1
        if kind == 0:
            cur = line
        elif kind == 1:  # Sub: je Kanal laufende Summe
            cur = line.copy()
            for k in range(bpp):
                cur[k::bpp] = np.cumsum(line[k::bpp]) & 0xFF
        elif kind == 2:  # Up
            cur = (line + prev) & 0xFF
        elif kind in (3, 4):  # Average, Paeth: hängen vom linken Nachbarn ab
            cur = line.tolist()
            up = prev.tolist()
            for x in range(stride):
                a = cur[x - bpp] if x >= bpp else 0
                b = up[x]
                if kind == 3:
                    cur[x] = (cur[x] + ((a + b) >> 1)) & 0xFF
                else:
                    c = up[x - bpp] if x >= bpp else 0
                    p = a + b - c
                    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                    pred = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                    cur[x] = (cur[x] + pred) & 0xFF
            cur = np.array(cur, dtype=np.int32)
        else:
            raise ParameterError(f"PNG: unbekannter Zeilenfilter {kind}")
        out[y] = cur
        prev = cur
    return out


def read_png_gray(path: str | Path) -> np.ndarray:
    """Helligkeit 0 (schwarz) bis 1 (weiß) als Feld (Höhe, Breite), Zeile 0 oben."""
    path = Path(path)
    data = path.read_bytes()
    if not data.startswith(PNG_SIGNATURE):
        raise ParameterError(f"{path.name}: keine PNG-Datei")
    pos, idat, palette, header = 8, [], None, None
    while pos + 8 <= len(data):
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if kind == b"IHDR":
            header = struct.unpack(">IIBBBBB", body)
        elif kind == b"PLTE":
            palette = np.frombuffer(body, dtype=np.uint8).reshape(-1, 3) / 255.0
        elif kind == b"IDAT":
            idat.append(body)
        elif kind == b"IEND":
            break
    if header is None:
        raise ParameterError(f"{path.name}: PNG ohne Kopf")
    width, height, depth, color, _, _, interlace = header
    if interlace:
        raise ParameterError(f"{path.name}: PNG mit Interlacing wird nicht unterstützt")
    if color not in CHANNELS or (color == 3 and palette is None):
        raise ParameterError(f"{path.name}: PNG-Farbtyp {color} wird nicht unterstützt")
    channels = CHANNELS[color]
    bits = depth * channels
    stride = (width * bits + 7) // 8
    raw = _unfilter(zlib.decompress(b"".join(idat)), height, stride, max(1, bits // 8))

    if depth == 16:
        values = raw.reshape(height, -1, 2).astype(np.uint16)
        values = ((values[..., 0] << 8) | values[..., 1]).reshape(height, width, channels)
        pixels = values / 65535.0
    elif depth == 8:
        pixels = raw.reshape(height, width, channels) / (255.0 if color != 3 else 1.0)
    else:  # 1, 2, 4 bit: nur Graustufen und Palette (ein Kanal)
        bitsplit = np.unpackbits(raw, axis=1).reshape(height, -1, depth)
        weights = 1 << np.arange(depth - 1, -1, -1)
        values = (bitsplit * weights).sum(axis=2)[:, :width]
        pixels = (values / ((1 << depth) - 1) if color != 3 else values)[..., None]

    if color == 3:
        rgb = palette[pixels[..., 0].astype(int)]
        alpha = None
    else:
        has_alpha = color in (4, 6)
        alpha = pixels[..., -1] if has_alpha else None
        rgb = pixels[..., :-1] if has_alpha else pixels
    gray = rgb[..., 0] if rgb.shape[-1] == 1 else rgb @ np.array([0.2126, 0.7152, 0.0722])
    if alpha is not None:
        gray = gray * alpha + (1.0 - alpha)  # Transparenz zählt als Weiß
    return np.clip(gray, 0.0, 1.0)


class DensityMap:
    """Faktor für den Punktabstand an jeder Stelle des Blatts (1 bis ``spread``)."""

    def __init__(self, gray: np.ndarray, width_mm: float, height_mm: float, spread: float):
        self.gray = np.asarray(gray, dtype=float)
        self.width_mm, self.height_mm = width_mm, height_mm
        self.spread = float(spread)

    def brightness(self, points: np.ndarray) -> np.ndarray:
        """Helligkeit bilinear an Blattpunkten (mm, y nach oben)."""
        points = np.atleast_2d(points)
        rows, cols = self.gray.shape
        u = np.clip(points[:, 0] / self.width_mm, 0, 1) * (cols - 1)
        v = np.clip(1.0 - points[:, 1] / self.height_mm, 0, 1) * (rows - 1)
        x0, y0 = np.floor(u).astype(int), np.floor(v).astype(int)
        x1, y1 = np.minimum(x0 + 1, cols - 1), np.minimum(y0 + 1, rows - 1)
        fx, fy = u - x0, v - y0
        g = self.gray
        top = g[y0, x0] * (1 - fx) + g[y0, x1] * fx
        bottom = g[y1, x0] * (1 - fx) + g[y1, x1] * fx
        return top * (1 - fy) + bottom * fy

    def factor(self, points: np.ndarray) -> np.ndarray:
        return 1.0 + (self.spread - 1.0) * self.brightness(points)

    def __call__(self, points: np.ndarray) -> np.ndarray:
        return self.factor(points)


def resolve_path(name: str, base_dir: str | Path | None) -> Path:
    if name.startswith("//"):
        name = name[2:]
    path = Path(name).expanduser()
    if not path.is_absolute() and base_dir is not None:
        path = Path(base_dir) / path
    return path


def load_density(doc: VoronoiDocument, base_dir: str | Path | None = None
                 ) -> DensityMap | None:
    """Dichtekarte des Dokuments oder None, wenn kein Dichtebild gesetzt ist."""
    p = doc.points
    if not p.density_image:
        return None
    path = resolve_path(p.density_image, base_dir)
    if not path.is_file():
        raise ParameterError(f"points.density_image: Datei {str(path)!r} nicht gefunden")
    w, h = doc.output.size_mm
    return DensityMap(read_png_gray(path), w, h, p.density_range)
