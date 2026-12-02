"""Umwandlung zwischen Blender-Eigenschaften und SpiroDocument."""

from __future__ import annotations

import json

import numpy as np

from .core import spiro3d
from .props import hex_to_rgb, rgb_to_hex


def f32(value: float) -> float:
    """Blender speichert Regler als 32-bit-Zahl. Kürzeste Dezimalzahl dazu, z. B. 0.012
    statt 0.012000000104308128, damit die Parameterdatei lesbar und stabil bleibt."""
    return float(np.format_float_positional(np.float32(value), unique=True, trim="-"))


def _circles(s) -> list:
    return [
        {
            "radius": f32(c.radius),
            "freq": c.freq.strip(),
            "phase": f32(c.phase),
            "axis": [f32(v) for v in c.axis],
            "precession": c.precession.strip() or "0",
        }
        for c in s.circles
    ]


def _points_list(text: str) -> list[float]:
    parts = [p for p in text.replace(";", ",").split(",") if p.strip()]
    try:
        return [float(p) for p in parts]
    except ValueError as exc:
        raise spiro3d.ParameterError(f"Stützwerte: {text!r} sind keine Zahlen") from exc


def _profile_dict(p) -> dict:
    return {
        "start": f32(p.start),
        "end": f32(p.end),
        "shape": p.shape,
        "cycles": f32(p.cycles),
        "power": f32(p.power),
        "phase": f32(p.phase),
        "points": _points_list(p.points) if p.shape == "points" else [],
    }


def _set_profile(target, profile) -> None:
    target.start, target.end, target.shape = profile.start, profile.end, profile.shape
    target.cycles, target.power, target.phase = profile.cycles, profile.power, profile.phase
    target.points = ", ".join(f"{v:g}" for v in profile.points) if profile.points else "0, 1"


def _geometry_dict(s) -> dict:
    if s.geometry_mode == "epicycles":
        return {"mode": "epicycles", "circles": _circles(s)}
    if s.geometry_mode == "surface":
        return {
            "mode": "surface",
            "base": {"circles": _circles(s)},
            "rows": s.surface_rows,
            "height": f32(s.surface_height),
            "scale": _profile_dict(s.layers_scale),
            "rotation_deg": _profile_dict(s.layers_rotation),
            "ramps": [{"circle": r.circle, "value": r.value, **_profile_dict(r)}
                      for r in s.ramps],
            "s_closed": s.surface_s_closed,
            "t_start": f32(s.surface_t_start),
            "t_span": f32(s.surface_t_span),
            "display": s.surface_display,
            "thickness": f32(s.surface_thickness),
            "grid_curves": s.surface_grid_curves,
            "grid_lines": s.surface_grid_lines,
        }
    if s.geometry_mode == "layers":
        return {
            "mode": "layers",
            "base": {"circles": _circles(s)},
            "layers": s.layers,
            "height": f32(s.layers_height),
            "scale": _profile_dict(s.layers_scale),
            "rotation_deg": _profile_dict(s.layers_rotation),
            "ramps": [{"circle": r.circle, "value": r.value, **_profile_dict(r)}
                      for r in s.ramps],
            "verticals": s.layers_verticals,
        }
    if s.guide_type == "torus_knot":
        guide = {"type": "torus_knot", "p": s.knot_p, "q": s.knot_q,
                 "major": f32(s.knot_major), "minor": f32(s.knot_minor)}
    else:
        guide = {"type": "epicycles", "circles": _circles(s)}
    return {
        "mode": "rolling",
        "guide": guide,
        "turns": s.turns.strip(),
        "pen": f32(s.pen),
        "phase": f32(s.wheel_phase),
        "frame": s.wheel_frame,
        "twist": s.wheel_twist,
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
        "schema_version": spiro3d.SCHEMA_VERSION,
        "title": s.title,
        "seed": s.seed,
        "geometry": _geometry_dict(s),
        "sampling": {"points": s.points, "curvature_weight": f32(s.curvature_weight)},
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
        "animation": {
            "width_px": s.anim_width_px,
            "height_px": s.anim_height_px,
            "fps": s.anim_fps,
            "duration_s": f32(s.anim_duration_s),
            "orbit": s.anim_orbit,
            "orbit_deg": f32(s.anim_orbit_deg),
            "orbit_easing": s.anim_orbit_easing,
            "draw": s.anim_draw,
            "draw_start_s": f32(s.anim_draw_start_s),
            "draw_end_s": f32(s.anim_draw_end_s),
            "draw_easing": s.anim_draw_easing,
            "draw_speed": s.anim_draw_speed,
            "morph": s.anim_morph,
            "morph_to": json.loads(s.anim_morph_to) if s.anim_morph_to.strip() else None,
            "morph_start_s": f32(s.anim_morph_start_s),
            "morph_end_s": f32(s.anim_morph_end_s),
            "morph_easing": s.anim_morph_easing,
            "morph_return": s.anim_morph_return,
            "engine": s.anim_engine,
            "render_samples": s.anim_render_samples,
            "file": s.anim_file,
            "quality": s.anim_quality,
        },
        "vector": {
            "points": s.vector_points,
            "stroke_mm": f32(s.vector_stroke_mm),
            "depth_width": f32(s.vector_depth_width),
            "simplify_mm": f32(s.vector_simplify_mm),
            "pieces": s.vector_pieces,
            "color_mode": s.vector_color_mode,
            "order": s.vector_order,
            "halo_mm": f32(s.vector_halo_mm),
            "background": s.vector_background,
        },
    }


def settings_to_document(s):
    """Blender-Eigenschaften -> geprüftes SpiroDocument (wirft ParameterError)."""
    return spiro3d.SpiroDocument.from_dict(settings_to_dict(s))


def document_to_settings(doc, s) -> None:
    """SpiroDocument -> Blender-Eigenschaften. Der Aufrufer unterdrückt die Live-Updates."""
    s.title, s.seed = doc.title, doc.seed

    g = doc.geometry
    circles = []
    if isinstance(g, spiro3d.EpicycleParams):
        s.geometry_mode = "epicycles"
        circles = g.circles
    elif isinstance(g, spiro3d.LayeredParams):  # Modus E oder F (F erbt von E)
        circles = g.base.circles
        if isinstance(g, spiro3d.SurfaceParams):
            s.geometry_mode = "surface"
            s.surface_rows, s.surface_height = g.rows, g.height
            s.surface_s_closed, s.surface_display = g.s_closed, g.display
            s.surface_t_start, s.surface_t_span = g.t_start, g.t_span
            s.surface_thickness = g.thickness
            s.surface_grid_curves, s.surface_grid_lines = g.grid_curves, g.grid_lines
        else:
            s.geometry_mode = "layers"
            s.layers, s.layers_height, s.layers_verticals = g.layers, g.height, g.verticals
        _set_profile(s.layers_scale, g.scale)
        _set_profile(s.layers_rotation, g.rotation_deg)
        s.ramps.clear()
        for r in g.ramps:
            item = s.ramps.add()
            item.circle, item.value = r.circle, r.value
            _set_profile(item, r)
        s.active_ramp = 0
    else:
        s.geometry_mode = "rolling"
        s.turns = str(g.to_dict()["turns"])
        s.pen, s.wheel_phase, s.wheel_frame, s.wheel_twist = g.pen, g.phase, g.frame, g.twist
        if isinstance(g.guide, spiro3d.TorusKnot):
            s.guide_type = "torus_knot"
            k = g.guide
            s.knot_p, s.knot_q, s.knot_major, s.knot_minor = k.p, k.q, k.major, k.minor
        else:
            s.guide_type = "epicycles"
            circles = g.guide.circles

    # Bei Torusknoten bleibt die Kreisliste erhalten (für einen späteren Wechsel zu Modus D).
    if circles:
        s.circles.clear()
    for c in circles:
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

    v = doc.vector
    s.vector_points, s.vector_stroke_mm, s.vector_depth_width = v.points, v.stroke_mm, v.depth_width
    s.vector_simplify_mm, s.vector_pieces, s.vector_color_mode = v.simplify_mm, v.pieces, v.color_mode
    s.vector_order, s.vector_halo_mm, s.vector_background = v.order, v.halo_mm, v.background

    a = doc.animation
    s.anim_width_px, s.anim_height_px, s.anim_fps = a.width_px, a.height_px, a.fps
    s.anim_duration_s, s.anim_orbit, s.anim_orbit_deg = a.duration_s, a.orbit, a.orbit_deg
    s.anim_orbit_easing, s.anim_draw = a.orbit_easing, a.draw
    s.anim_draw_start_s, s.anim_draw_end_s = a.draw_start_s, a.draw_end_s
    s.anim_draw_easing, s.anim_draw_speed = a.draw_easing, a.draw_speed
    s.anim_engine, s.anim_render_samples = a.engine, a.render_samples
    s.anim_file, s.anim_quality = a.file, a.quality
    s.anim_morph, s.anim_morph_return = a.morph, a.morph_return
    s.anim_morph_to = json.dumps(a.morph_to) if a.morph_to is not None else ""
    s.anim_morph_start_s, s.anim_morph_end_s = a.morph_start_s, a.morph_end_s
    s.anim_morph_easing = a.morph_easing
