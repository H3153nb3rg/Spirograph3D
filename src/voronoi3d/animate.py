"""Organische Animation in den Schichten: Punkte wandern, Zellen entstehen und vergehen,
Löcher wachsen, schrumpfen und atmen. Kamera und Licht stehen still.

Modell (Einzelheiten der Parameter in ``AnimationParams``):

* Vorrat: Für jede Punktquelle (Grundzellen, eigene oder geteilte Zellen einer Ebene)
  gibt es einen festen Vorrat an Punkten im kleinsten Abstand, über das Blatt hinaus.
  Jeder Punkt hat einen Rang ``q`` 0..1 aus einer Ordnung „weitester Punkt zuerst“:
  Jede Teilmenge mit kleinem Rang ist für sich gleichmäßig verteilt.
* Anzahl: Ein Punkt ist aktiv, wenn ``q`` kleiner als ``1 / Faktor²`` des Dichtefelds an
  seiner Stelle ist. Ändert sich das Feld, werden Punkte aktiv oder inaktiv; die
  Aktivität ``a`` geht dabei über die Breite ``fade`` stetig von 0 nach 1.
* Stetigkeit: Die Zellen sind gewichtete Voronoi-Zellen (Power-Diagramm). Ein Punkt mit
  kleiner Aktivität hat ein kleines Gewicht und eine kleine Zelle; sie wächst mit ``a``.
  Sein Loch wird zusätzlich mit ``a²`` verkleinert. So springen weder die eigenen noch
  die benachbarten Löcher, wenn ein Punkt kommt oder geht.
* Position: Jeder Punkt wandert um ``drift_mm`` in einem glatten Feld aus Wellen;
  benachbarte Punkte bewegen sich gemeinsam.
* Größe: ``breathe`` verkleinert jedes Loch periodisch, mit eigener Phase je Punkt.

Alle Zeitabläufe laufen ganzzahlig oft durch: Bild ``frames + 1`` wäre wieder Bild 1.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .cells import area, centroid, clip_to_rect, contains, dedupe, inset, intersect, \
    power_cells, rectangle, round_corners
from .density import load_density
from .layers import LayerOutline, Sheet
from .params import AnimationParams, VoronoiDocument
from .pipeline import Geometry, LayerGeometry
from .plate import plate_mesh
from .points import poisson_disk, weighted_centroid

DRIFT_WAVES = 4
MIN_SCALE = 0.03  # kleinere Löcher werden weggelassen (unsichtbar)


# --------------------------------------------------------------------------- Video-Blatt


def video_sheet_mm(doc: VoronoiDocument) -> tuple[float, float]:
    """Blatt im Video: lange Seite wie im Druck, kurze nach dem Seitenverhältnis des Videos."""
    a = doc.animation
    long_mm = max(doc.output.size_mm)
    if a.width_px >= a.height_px:
        return long_mm, long_mm * a.height_px / a.width_px
    return long_mm * a.width_px / a.height_px, long_mm


def video_document(doc: VoronoiDocument) -> VoronoiDocument:
    """Kopie, deren ``output`` dem Video entspricht: genau ``width_px`` x ``height_px``,
    Blattgröße nach ``video_sheet_mm``, Renderer und Samples aus ``animation``.

    Ein Video hat keinen transparenten Hintergrund; ``transparent`` wird zur Farbe.
    """
    a = doc.animation
    video = copy.deepcopy(doc)
    w_mm, h_mm = video_sheet_mm(doc)
    o = video.output
    o.paper = "custom"
    o.orientation = "landscape" if a.width_px >= a.height_px else "portrait"
    # dpi so, dass die Pixel genau stimmen: Maße aus den Pixeln zurückrechnen
    o.dpi = max(10, round(a.width_px * 25.4 / w_mm))
    o.width_mm = a.width_px * 25.4 / o.dpi
    o.height_mm = a.height_px * 25.4 / o.dpi
    o.engine = a.engine
    o.render_samples = a.render_samples
    o.file = "png8"
    o.preview_jpeg = False
    o.validate()
    assert o.pixels == (a.width_px, a.height_px), (o.pixels, a.width_px, a.height_px)
    if video.background.mode == "transparent":
        video.background.mode = "color"
    return video


def video_paths(doc: VoronoiDocument, directory) -> dict:
    from .storage import export_basename

    directory = Path(directory)
    base = export_basename(doc)
    return {
        "video": directory / f"{base}.mp4",
        "frames": directory / f"{base}_bilder",
        "params": directory / f"{base}.json",
    }


def phase(anim: AnimationParams, frame: int) -> float:
    """Zeitpunkt 0..1 von Bild ``frame`` (ab 1); das Bild nach dem letzten wäre wieder 0."""
    return (frame - 1) / anim.frames


def smooth(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)


# --------------------------------------------------------------------------- Punktvorrat


def farthest_order(points: np.ndarray, start: int = 0) -> np.ndarray:
    """Reihenfolge „weitester Punkt zuerst“: jeder nächste Punkt hat den größten Abstand
    zu allen bisherigen. Gibt den Rang je Punkt zurück (0 = zuerst)."""
    n = len(points)
    rank = np.empty(n, dtype=int)
    dist = np.full(n, np.inf)
    current = start
    for k in range(n):
        rank[current] = k
        d = ((points - points[current]) ** 2).sum(axis=1)
        dist = np.minimum(dist, d)
        dist[current] = -1.0
        current = int(np.argmax(dist))
    return rank


@dataclass
class Pool:
    """Fester Punktvorrat einer Punktquelle."""

    sites: np.ndarray  # (n, 2) Ruhelage, mm
    q: np.ndarray  # Rang 0..1-fade, klein = immer zuerst aktiv
    hole_u: np.ndarray  # Zufallswert je Punkt für die Lochauswahl
    phase: np.ndarray  # Phase des Atmens je Punkt
    spacing: float  # kleinster Abstand (mm)


def make_pool(width_mm: float, height_mm: float, spacing: float, border: float, fade: float,
              rng: np.random.Generator) -> Pool:
    region = rectangle(-border, -border, width_mm + border, height_mm + border)
    sites = poisson_disk(region, spacing, rng)
    order = farthest_order(sites, start=int(rng.integers(len(sites))))
    q = order / max(1, len(sites)) * (1.0 - fade)
    return Pool(sites=sites, q=q, hole_u=rng.random(len(sites)), phase=rng.random(len(sites)),
                spacing=spacing)


# --------------------------------------------------------------------------- Bewegung


class Drift:
    """Glattes Verschiebungsfeld aus einigen Wellen; periodisch in der Zeit."""

    def __init__(self, anim: AnimationParams, rng: np.random.Generator):
        self.amp = anim.drift_mm
        self.cycles = anim.drift_cycles
        k = 2 * math.pi / anim.drift_scale_mm
        ang = rng.uniform(0, 2 * math.pi, DRIFT_WAVES)
        self.wave = k * np.c_[np.cos(ang), np.sin(ang)] * rng.uniform(0.7, 1.3, (DRIFT_WAVES, 1))
        direction = rng.uniform(0, 2 * math.pi, DRIFT_WAVES)
        self.dir = np.c_[np.cos(direction), np.sin(direction)]
        self.offset = rng.uniform(0, 2 * math.pi, DRIFT_WAVES)
        self.sign = np.where(np.arange(DRIFT_WAVES) % 2 == 0, 1.0, -1.0)

    def __call__(self, sites: np.ndarray, t: float) -> np.ndarray:
        if not self.amp or not self.cycles:
            return sites
        arg = sites @ self.wave.T + self.offset + self.sign * 2 * math.pi * self.cycles * t
        return sites + self.amp * (np.sin(arg) @ self.dir) / math.sqrt(DRIFT_WAVES / 2)


# --------------------------------------------------------------------------- Bilder


class Animator:
    """Berechnet die Schichten für jedes Bild eines Videos.

    ``doc`` ist das normale Dokument; Blattgröße und Zeitablauf kommen aus
    ``doc.animation``. Vorrat, Dichtefeld und Bewegung werden einmal angelegt.
    """

    def __init__(self, doc: VoronoiDocument, base_dir: str | Path | None = None):
        self.doc = video_document(doc)
        self.anim = self.doc.animation
        w, h = self.doc.output.size_mm
        self.sheet = Sheet(w, h)
        self.density = load_density(self.doc, base_dir, size_mm=(w, h))
        self.spread = self.density.spread if self.density is not None else 1.0
        self.drift = Drift(self.anim, np.random.default_rng([self.doc.seed, 104729]))
        self.pools: dict = {}

    # ------------------------------------------------------------------ Vorrat je Quelle

    def pool(self, key: int, spacing: float) -> Pool:
        if key not in self.pools:
            border = self.anim.drift_mm + 2.0 * spacing * self.spread
            rng = np.random.default_rng([self.doc.seed, 31, key])
            self.pools[key] = make_pool(self.sheet.width_mm, self.sheet.height_mm, spacing,
                                        border, self.anim.fade, rng)
        return self.pools[key]

    def field_at(self, t: float):
        if self.density is None:
            return None
        return self.density.at(t, self.anim.density_move, self.anim.density_cycles)

    def active_cells(self, pool: Pool, t: float, shift=(0.0, 0.0)):
        """Zellen der aktiven Punkte: (Zellen, Punkt-Index je Zelle, Aktivität je Zelle)."""
        field = self.field_at(t)
        pos = self.drift(pool.sites, t)
        if any(shift):
            lo = pool.sites.min(axis=0)
            size = pool.sites.max(axis=0) - lo + pool.spacing / 2
            pos = np.mod(pos + np.asarray(shift, float) - lo, size) + lo
        factor = field(pos) if field is not None else np.ones(len(pos))
        tau = 1.0 / factor**2
        a = smooth((tau - pool.q) / (self.anim.fade * tau))
        live = np.nonzero(a > 0)[0]
        sites, act = pos[live], a[live]
        region = self.sheet.polygon
        # Gewicht: bei a = 0 negativer als der Abstand zum Nachbarn im Quadrat, dann ist
        # die Zelle leer; sie wächst stetig mit a.
        spacing = pool.spacing * factor[live]
        weights = -(1.0 - act) * (1.5 * spacing) ** 2
        for _ in range(self.doc.points.relax):
            cells = power_cells(sites, weights, region)
            sites = np.array([
                (weighted_centroid(c, field) if field is not None else centroid(c))
                if len(c) >= 3 and area(c) > 1e-9 else s
                for c, s in zip(cells, sites)])
        cells = power_cells(sites, weights, region)
        keep = [k for k, c in enumerate(cells) if len(c) >= 3 and area(c) > 1e-9]
        return ([dedupe(cells[k]) for k in keep], live[keep], act[keep])

    # ------------------------------------------------------------------ eine Ebene

    def _hole(self, cell, lp, scale: float, inner):
        """Loch wie im Standbild, aber stetig: Ein gerade entstehender Kern (zu kleine
        Zelle) hat noch kein rundes Loch vom Radius r, sondern wächst aus dem Nichts."""
        c = self.doc.cells
        r = lp.corner_radius_mm
        core = inset(cell, lp.web_mm / 2 + r)
        if core is None:
            return None
        hp = dedupe(round_corners(core, r, c.segment_mm)) if r > 0 else dedupe(core)
        size = math.sqrt(area(core))
        if r > 0:
            scale *= float(smooth(size / r))
        min_area = c.min_hole_area_mm2
        if min_area > 0:  # statt hartem Wegfallen: unter der Mindestfläche ausblenden
            scale *= float(smooth(area(hp) / min_area - 1.0))
        if scale < MIN_SCALE:
            return None
        if scale < 1.0:
            mid = centroid(hp)
            hp = mid + (hp - mid) * scale
        if not contains(rectangle(*inner), hp, eps=1e-9).all():
            if c.edge_holes == "drop":
                return None
            hp = dedupe(clip_to_rect(hp, inner))
            if len(hp) < 3 or area(hp) < 1e-6:
                return None
        return hp

    def outlines(self, frame: int) -> tuple[Sheet, list[LayerOutline]]:
        doc, anim = self.doc, self.anim
        t = phase(anim, frame)
        w, h = self.sheet.width_mm, self.sheet.height_mm
        m = doc.cells.margin_mm
        inner = (m, m, w - m, h - m)
        has_inner = inner[2] > inner[0] and inner[3] > inner[1]
        base = self.pool(0, doc.points.min_distance_mm)
        cache: dict = {}
        outlines: list[LayerOutline] = []
        previous = None  # (Zellen, Punkt-Index, Aktivität) der Ebene darunter
        for i, lp in enumerate(doc.layers):
            shift = (float(lp.shift_mm[0]), float(lp.shift_mm[1]))
            if lp.cells == "base":
                pool = base
                key = ("base", shift)
                if key not in cache:
                    cache[key] = self.active_cells(pool, t, shift)
                cells, ids, act = cache[key]
                u = pool.hole_u[ids]
                if lp.hole_choice == "own":
                    u = np.random.default_rng([doc.seed, i + 1, 3]).random(len(pool.sites))[ids]
            else:
                pool = self.pool(i + 1, doc.points.min_distance_mm * lp.point_scale)
                cells, ids, act = self.active_cells(pool, t, shift if lp.cells == "own" else (0, 0))
                u = pool.hole_u[ids]
                if lp.cells == "split" and previous is not None:
                    cells, ids, act, u = self._split(previous, cells, ids, act, u)
            ph = pool.phase[ids]
            breathe = 1.0 - anim.breathe * (0.5 - 0.5 * np.cos(
                2 * math.pi * (anim.breathe_cycles * t + ph)))
            scale = act**2 * breathe
            holes: list = [None] * len(cells)
            if lp.has_holes and has_inner:
                for k, cell in enumerate(cells):
                    if u[k] < lp.hole_share:
                        holes[k] = self._hole(cell, lp, float(scale[k]), inner)
            outlines.append(LayerOutline(index=i, params=lp, cells=cells, holes=holes))
            previous = (cells, ids, act)
        return self.sheet, outlines

    @staticmethod
    def _split(parent, cells, ids, act, u):
        """Zellen der eigenen Punkte mit den Zellen der Ebene darunter schneiden."""
        p_cells, _p_ids, p_act = parent
        p_box = np.array([[c.min(axis=0), c.max(axis=0)] for c in p_cells])
        out_c, out_i, out_a, out_u = [], [], [], []
        for c, i, a, uu in zip(cells, ids, act, u):
            lo, hi = c.min(axis=0), c.max(axis=0)
            near = np.nonzero(np.all(p_box[:, 0] <= hi, axis=1) & np.all(p_box[:, 1] >= lo, axis=1))[0]
            for k in near:
                piece = intersect(c, p_cells[k])
                if len(piece) >= 3 and area(piece) > 1e-9:
                    out_c.append(dedupe(piece))
                    out_i.append(i)
                    out_a.append(min(a, p_act[k]))
                    out_u.append((uu + 0.618034 * k) % 1.0)
        return out_c, np.array(out_i, dtype=int), np.array(out_a), np.array(out_u)

    def geometry(self, frame: int, meshes: bool = True) -> Geometry:
        sheet, outlines = self.outlines(frame)
        layers = []
        for o in outlines:
            z = self.doc.stack.z_bottom(o.index)
            mesh = (plate_mesh(o.cells, o.holes, sheet.width_mm, sheet.height_mm, z,
                               self.doc.stack.thickness_mm) if meshes else None)
            layers.append(LayerGeometry(outline=o, z_bottom=z, mesh=mesh))
        return Geometry(sheet=sheet, layers=layers)
