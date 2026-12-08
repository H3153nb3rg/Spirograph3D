"""Dichtefeld: wo die Punkte dicht liegen (kleine Zellen) und wo weit (große Zellen).

Jede Quelle (``density.mode``) liefert je Stelle des Blatts einen Wert 0 bis 1: 0 ergibt
den Punktabstand ``points.min_distance_mm``, 1 den ``density.range``-fachen Abstand.
Quellen: Graustufenbild, radialer oder linearer Verlauf, Rauschen, Flecken, Wellen
(Einzelheiten in ``DensityParams``).

Für Videos hängt das Feld zusätzlich von der Zeit ab (``DensityField.at``): Es wandert auf
einem Kreis, Rauschen verändert sich außerdem selbst; beides kehrt nach dem Video zum
Anfang zurück (Schleife).

Gelesen werden PNG-Dateien (Graustufen, RGB, Palette, mit oder ohne Alpha, 1 bis 16 bit,
ohne Interlacing) nur mit numpy und zlib, damit es auch im Python von Blender läuft.
Farbbilder werden nach Helligkeit umgerechnet, Transparenz zählt als Weiß.

Relative Bildpfade gelten relativ zu ``base_dir`` (Ordner der Parameterdatei bzw. der
Blender-Datei); ``//`` am Anfang (Blender-Schreibweise) bedeutet dasselbe.
"""

from __future__ import annotations

import copy
import math
import struct
import zlib
from pathlib import Path

import numpy as np

from .params import DensityParams, ParameterError, VoronoiDocument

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


def _smooth(x: np.ndarray) -> np.ndarray:
    return x * x * (3.0 - 2.0 * x)


def _lattice(ix, iy, iz, table: np.ndarray) -> np.ndarray:
    h = (ix * 73856093) ^ (iy * 19349663) ^ (iz * 83492791)
    return table[np.mod(h, len(table))]


def value_noise(x: np.ndarray, y: np.ndarray, z: float, table: np.ndarray,
                z_period: int = 0) -> np.ndarray:
    """Glattes Rauschen 0..1 im Gitter mit Abstand 1; in z periodisch, wenn ``z_period``."""
    ix, iy = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    iz = math.floor(z)
    fx, fy, fz = _smooth(x - ix), _smooth(y - iy), _smooth(np.array(z - iz))
    out = 0.0
    for dz, wz in ((0, 1 - fz), (1, fz)):
        kz = (iz + dz) % z_period if z_period else iz + dz
        v00 = _lattice(ix, iy, kz, table)
        v10 = _lattice(ix + 1, iy, kz, table)
        v01 = _lattice(ix, iy + 1, kz, table)
        v11 = _lattice(ix + 1, iy + 1, kz, table)
        layer = (v00 * (1 - fx) + v10 * fx) * (1 - fy) + (v01 * (1 - fx) + v11 * fx) * fy
        out = out + wz * layer
    return out


class DensityField:
    """Faktor für den Punktabstand an jeder Stelle des Blatts (1 bis ``spread``).

    Aufrufbar mit Blattpunkten (mm, y nach oben). ``at(phase, …)`` gibt das Feld zu einem
    Zeitpunkt des Videos (``phase`` 0 bis 1) zurück.
    """

    def __init__(self, params: DensityParams, width_mm: float, height_mm: float, seed: int,
                 gray: np.ndarray | None = None):
        self.params = params
        self.width_mm, self.height_mm = float(width_mm), float(height_mm)
        self.spread = float(params.range)
        self.gray = None if gray is None else np.asarray(gray, dtype=float)
        rng = np.random.default_rng([seed, 7919])
        self.table = rng.random(4096)
        self.spot_centers = rng.random((params.spots, 2)) * [self.width_mm, self.height_mm]
        self.phase, self.move, self.cycles = 0.0, 0.0, 0

    def at(self, phase: float, move: float = 0.0, cycles: int = 0) -> "DensityField":
        out = copy.copy(self)
        out.phase, out.move, out.cycles = float(phase), float(move), int(cycles)
        return out

    # ------------------------------------------------------------------ Quellen

    def _image(self, x, y):
        rows, cols = self.gray.shape
        u = np.clip(x / self.width_mm, 0, 1) * (cols - 1)
        v = np.clip(1.0 - y / self.height_mm, 0, 1) * (rows - 1)
        x0, y0 = np.floor(u).astype(int), np.floor(v).astype(int)
        x1, y1 = np.minimum(x0 + 1, cols - 1), np.minimum(y0 + 1, rows - 1)
        fx, fy = u - x0, v - y0
        g = self.gray
        top = g[y0, x0] * (1 - fx) + g[y0, x1] * fx
        bottom = g[y1, x0] * (1 - fx) + g[y1, x1] * fx
        return top * (1 - fy) + bottom * fy

    def _raw(self, x, y):
        p = self.params
        w, h = self.width_mm, self.height_mm
        if p.mode == "image":
            return self._image(x, y)
        if p.mode == "radial":
            cx, cy = p.center[0] * w, p.center[1] * h
            return np.hypot(x - cx, y - cy) / (p.radius * math.hypot(w, h))
        a = math.radians(p.angle_deg)
        d = (math.cos(a), math.sin(a))
        proj = (x - w / 2) * d[0] + (y - h / 2) * d[1]
        if p.mode == "linear":
            span = abs(w * d[0]) + abs(h * d[1])
            return proj / span + 0.5
        if p.mode == "waves":
            return 0.5 + 0.5 * np.sin(2 * math.pi * proj / p.scale_mm)
        if p.mode == "noise":
            # Zeit: Gitter in z periodisch, das Video kehrt zum Anfang zurück
            period = 2 * self.cycles
            z = period * self.phase
            total, amp, norm, freq = 0.0, 1.0, 0.0, 1.0 / p.scale_mm
            for octave in range(p.octaves):
                total = total + amp * value_noise(x * freq + 17.3 * octave,
                                                  y * freq - 5.1 * octave, z,
                                                  self.table, period)
                norm += amp
                amp *= 0.5
                freq *= 2.0
            return (total / norm - 0.5) * 2.2 + 0.5  # Kontrast: Werte nutzen 0..1
        if p.mode == "spots":
            sigma = p.spot_size_mm / 2
            g = np.zeros_like(x)
            for cx, cy in self.spot_centers:
                g = g + np.exp(-((x - cx) ** 2 + (y - cy) ** 2) / (2 * sigma**2))
            return 1.0 - g
        return np.zeros_like(x)

    def brightness(self, points: np.ndarray) -> np.ndarray:
        """Wert 0 (dicht) bis 1 (weit) nach invert und gamma."""
        points = np.atleast_2d(np.asarray(points, dtype=float))
        x, y = points[:, 0], points[:, 1]
        if self.move and self.cycles:
            ang = 2 * math.pi * self.cycles * self.phase
            x = x - self.move * self.width_mm * (math.cos(ang) - 1.0)
            y = y - self.move * self.height_mm * math.sin(ang)
        g = np.clip(self._raw(x, y), 0.0, 1.0)
        if self.params.invert:
            g = 1.0 - g
        return g ** self.params.gamma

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


def image_path(doc: VoronoiDocument, base_dir: str | Path | None) -> Path | None:
    if doc.density.mode != "image":
        return None
    return resolve_path(doc.density.image, base_dir)


def load_density(doc: VoronoiDocument, base_dir: str | Path | None = None,
                 size_mm: tuple[float, float] | None = None) -> DensityField | None:
    """Dichtefeld des Dokuments oder None bei ``mode: none`` (überall gleich dicht).

    ``size_mm``: Blattgröße, Standard ``output.size_mm`` (das Video hat eine eigene).
    """
    p = doc.density
    if p.mode == "none":
        return None
    w, h = size_mm or doc.output.size_mm
    gray = None
    if p.mode == "image":
        path = resolve_path(p.image, base_dir)
        if not path.is_file():
            raise ParameterError(f"density.image: Datei {str(path)!r} nicht gefunden")
        gray = read_png_gray(path)
    return DensityField(p, w, h, doc.seed, gray)


DensityMap = DensityField  # alter Name
