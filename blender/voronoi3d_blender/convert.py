"""Umwandlung zwischen Blender-Eigenschaften und VoronoiDocument."""

from __future__ import annotations

import numpy as np

from .core import voronoi3d
from .props import hex_to_rgb, rgb_to_hex


def f32(value: float) -> float:
    """Blender speichert Regler als 32-bit-Zahl. Kürzeste Dezimalzahl dazu, z. B. 0.15
    statt 0.15000000596046448, damit die Parameterdatei lesbar und stabil bleibt."""
    return float(np.format_float_positional(np.float32(value), unique=True, trim="-"))


def _layer_dict(item) -> dict:
    return {
        "name": item.name,
        "solid": item.solid,
        "cells": item.cells,
        "point_scale": f32(item.point_scale),
        "web_mm": f32(item.web_mm),
        "corner_radius_mm": f32(item.corner_radius_mm),
        "hole_share": f32(item.hole_share),
        "hole_choice": item.hole_choice,
        "shift_mm": [f32(v) for v in item.shift_mm],
        "color": rgb_to_hex(item.color),
        "material": item.material,
        "roughness": f32(item.roughness),
        "metallic": f32(item.metallic),
        "subsurface": f32(item.subsurface),
    }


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
        "schema_version": voronoi3d.SCHEMA_VERSION,
        "title": s.title,
        "seed": s.seed,
        "points": {
            "distribution": s.distribution,
            "min_distance_mm": f32(s.min_distance_mm),
            "relax": s.relax,
            "density_image": s.density_image,
            "density_range": f32(s.density_range),
        },
        "cells": {
            "margin_mm": f32(s.margin_mm),
            "edge_holes": s.edge_holes,
            "min_hole_area_mm2": f32(s.min_hole_area_mm2),
            "segment_mm": f32(s.segment_mm),
        },
        "stack": {
            "spacing_mm": f32(s.spacing_mm),
            "thickness_mm": f32(s.thickness_mm),
            "bevel_mm": f32(s.bevel_mm),
        },
        "layers": [_layer_dict(item) for item in s.layers],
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
        "vector": {
            "style": s.vector_style,
            "stroke_mm": f32(s.vector_stroke_mm),
            "one_file_per_layer": s.vector_one_file_per_layer,
        },
    }


def settings_to_document(s):
    """Blender-Eigenschaften -> geprüftes VoronoiDocument (wirft ParameterError)."""
    return voronoi3d.VoronoiDocument.from_dict(settings_to_dict(s))


def layer_to_item(lp, item) -> None:
    # material zuerst: sein Update setzt Rauheit usw., die danach überschrieben werden
    item.material = lp.material
    item.name, item.solid, item.cells, item.point_scale = lp.name, lp.solid, lp.cells, lp.point_scale
    item.web_mm, item.corner_radius_mm, item.hole_share = lp.web_mm, lp.corner_radius_mm, lp.hole_share
    item.hole_choice, item.shift_mm = lp.hole_choice, lp.shift_mm
    item.color = hex_to_rgb(lp.color)
    item.roughness, item.metallic, item.subsurface = lp.roughness, lp.metallic, lp.subsurface


def document_to_settings(doc, s) -> None:
    """VoronoiDocument -> Blender-Eigenschaften. Der Aufrufer unterdrückt die Live-Updates."""
    s.title, s.seed = doc.title, doc.seed

    p = doc.points
    s.distribution, s.min_distance_mm, s.relax = p.distribution, p.min_distance_mm, p.relax
    s.density_image, s.density_range = p.density_image, p.density_range
    c = doc.cells
    s.margin_mm, s.edge_holes = c.margin_mm, c.edge_holes
    s.min_hole_area_mm2, s.segment_mm = c.min_hole_area_mm2, c.segment_mm
    st = doc.stack
    s.spacing_mm, s.thickness_mm, s.bevel_mm = st.spacing_mm, st.thickness_mm, st.bevel_mm

    s.layers.clear()
    for lp in doc.layers:
        layer_to_item(lp, s.layers.add())
    s.active_layer = min(s.active_layer, len(s.layers) - 1)

    lt = doc.lighting
    s.key_azimuth_deg, s.key_elevation_deg = lt.key_azimuth_deg, lt.key_elevation_deg
    s.key_size, s.key_strength = lt.key_size, lt.key_strength
    s.fill_strength, s.ambient_strength = lt.fill_strength, lt.ambient_strength
    s.shadow_catcher = lt.shadow_catcher

    cam = doc.camera
    s.camera_type, s.azimuth_deg, s.elevation_deg = cam.type, cam.azimuth_deg, cam.elevation_deg
    s.roll_deg, s.focal_length_mm, s.margin = cam.roll_deg, cam.focal_length_mm, cam.margin

    s.background_mode, s.background_color = doc.background.mode, hex_to_rgb(doc.background.color)

    o = doc.output
    s.paper, s.orientation, s.dpi = o.paper, o.orientation, o.dpi
    if o.paper == "custom":
        s.width_mm, s.height_mm = o.width_mm, o.height_mm
    s.file, s.engine, s.render_samples, s.preview_jpeg = o.file, o.engine, o.render_samples, o.preview_jpeg

    v = doc.vector
    s.vector_style, s.vector_stroke_mm = v.style, v.stroke_mm
    s.vector_one_file_per_layer = v.one_file_per_layer
