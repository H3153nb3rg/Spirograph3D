"""Umwandlung zwischen Blender-Eigenschaften und SpiroDocument."""

from __future__ import annotations

import numpy as np

from .core import spiro3d
from .props import hex_to_rgb, rgb_to_hex


def f32(value: float) -> float:
    """Blender speichert Regler als 32-bit-Zahl. Kürzeste Dezimalzahl dazu, z. B. 0.012
    statt 0.012000000104308128, damit die Parameterdatei lesbar und stabil bleibt."""
    return float(np.format_float_positional(np.float32(value), unique=True, trim="-"))


def settings_to_dict(s) -> dict:
    """Blender-Eigenschaften -> Dictionary im Dateiformat (ohne Zeitstempel/Programmstand)."""
    output = {
        "paper": s.paper,
        "orientation": s.orientation,
        "dpi": s.dpi,
        "file": s.file,
        "engine": s.engine,
        "render_samples": s.render_samples,
        "preview_jpeg": s.preview_jpeg,
    }
    if s.paper == "custom":
        output["width_mm"], output["height_mm"] = f32(s.width_mm), f32(s.height_mm)
    return {
        "schema_version": spiro3d.SCHEMA_VERSION,
        "title": s.title,
        "seed": s.seed,
        "geometry": {
            "mode": "epicycles",
            "circles": [
                {
                    "radius": f32(c.radius),
                    "freq": c.freq.strip(),
                    "phase": f32(c.phase),
                    "axis": [f32(v) for v in c.axis],
                    "precession": c.precession.strip() or "0",
                }
                for c in s.circles
            ],
        },
        "sampling": {"points": s.points, "curvature_weight": s.curvature_weight},
        "body": {
            "profile": s.profile,
            "radius": f32(s.radius),
            "radius_mod": s.radius_mod,
            "radius_mod_amount": f32(s.radius_mod_amount),
            "band_aspect": f32(s.band_aspect),
            "segments": s.segments,
            "frame": s.frame,
            "twist": s.twist,
        },
        "material": {
            "color": rgb_to_hex(s.color),
            "color_mode": s.color_mode,
            "color_end": rgb_to_hex(s.color_end),
            "roughness": f32(s.roughness),
            "metallic": f32(s.metallic),
            "transmission": f32(s.transmission),
        },
        "lighting": {
            "key_azimuth_deg": f32(s.key_azimuth_deg),
            "key_elevation_deg": f32(s.key_elevation_deg),
            "key_size": f32(s.key_size),
            "key_strength": f32(s.key_strength),
            "fill_strength": f32(s.fill_strength),
            "ambient_strength": f32(s.ambient_strength),
            "shadow_catcher": s.shadow_catcher,
        },
        "camera": {
            "type": s.camera_type,
            "azimuth_deg": f32(s.azimuth_deg),
            "elevation_deg": f32(s.elevation_deg),
            "roll_deg": f32(s.roll_deg),
            "focal_length_mm": f32(s.focal_length_mm),
            "margin": f32(s.margin),
        },
        "background": {"mode": s.background_mode, "color": rgb_to_hex(s.background_color)},
        "output": output,
    }


def settings_to_document(s):
    """Blender-Eigenschaften -> geprüftes SpiroDocument (wirft ParameterError)."""
    return spiro3d.SpiroDocument.from_dict(settings_to_dict(s))


def document_to_settings(doc, s) -> None:
    """SpiroDocument -> Blender-Eigenschaften. Der Aufrufer unterdrückt die Live-Updates."""
    s.title, s.seed = doc.title, doc.seed

    s.circles.clear()
    for c in doc.geometry.circles:
        item = s.circles.add()
        data = c.to_dict()
        item.radius = c.radius
        item.freq = str(data["freq"])
        item.phase = c.phase
        item.axis = c.axis
        item.precession = str(data["precession"])
    s.active_circle = 0

    s.points, s.curvature_weight = doc.sampling.points, doc.sampling.curvature_weight

    b = doc.body
    s.profile, s.radius, s.radius_mod = b.profile, b.radius, b.radius_mod
    s.radius_mod_amount, s.band_aspect, s.segments = b.radius_mod_amount, b.band_aspect, b.segments
    s.frame, s.twist = b.frame, b.twist

    m = doc.material
    s.color, s.color_mode, s.color_end = hex_to_rgb(m.color), m.color_mode, hex_to_rgb(m.color_end)
    s.roughness, s.metallic, s.transmission = m.roughness, m.metallic, m.transmission

    lt = doc.lighting
    s.key_azimuth_deg, s.key_elevation_deg = lt.key_azimuth_deg, lt.key_elevation_deg
    s.key_size, s.key_strength = lt.key_size, lt.key_strength
    s.fill_strength, s.ambient_strength = lt.fill_strength, lt.ambient_strength
    s.shadow_catcher = lt.shadow_catcher

    c = doc.camera
    s.camera_type, s.azimuth_deg, s.elevation_deg = c.type, c.azimuth_deg, c.elevation_deg
    s.roll_deg, s.focal_length_mm, s.margin = c.roll_deg, c.focal_length_mm, c.margin

    s.background_mode, s.background_color = doc.background.mode, hex_to_rgb(doc.background.color)

    o = doc.output
    s.paper, s.orientation, s.dpi = o.paper, o.orientation, o.dpi
    if o.paper == "custom":
        s.width_mm, s.height_mm = o.width_mm, o.height_mm
    s.file, s.engine, s.render_samples, s.preview_jpeg = o.file, o.engine, o.render_samples, o.preview_jpeg
