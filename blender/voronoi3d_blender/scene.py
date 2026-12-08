"""Aus einem VoronoiDocument wird eine Blender-Szene.

Alle Funktionen arbeiten nur mit dem Dokument, nicht mit der Oberfläche. Dadurch
nutzen Panel, Export und Kommandozeile (scripts/render.py) denselben Weg.

Benannte Objekte, die das Add-on anlegt und verwaltet (Sammlung ``Voronoi3D``):
    Voronoi3D Ebene 01 …       je Ebene eine Platte, 01 unten
    Voronoi3D Rahmen           unsichtbarer Quader um den Stapel, für Kamera und Licht
    Voronoi3D Kamera           Kamera
    Voronoi3D Hauptlicht / Voronoi3D Fülllicht   Sonnen (paralleles Licht)
    Voronoi3D Boden            Schattenfänger (nur Cycles, normalerweise aus)

Einheit in Blender ist der Meter; der Kern rechnet in Millimetern (Faktor ``MM``).
Licht, Boden, Welt, Kamera und Render-Einstellungen kommen aus ``printcore_blender``.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import bpy
import numpy as np

from .core import printcore_blender, voronoi3d

common = printcore_blender.scene
common_anim = printcore_blender.animation
NAMES = common.Names("Voronoi3D")

MM = 0.001  # Millimeter in Blender-Einheiten (Meter)
FRAME_NAME = "Voronoi3D Rahmen"
BEVEL_NAME = "Voronoi3D Fase"
CAMERA_NAME = NAMES.camera
KEY_NAME = NAMES.key
FILL_NAME = NAMES.fill
FLOOR_NAME = NAMES.floor
COLLECTION_NAME = NAMES.collection
LAYER_PREFIX = "Voronoi3D Ebene "

_socket = common.socket


def layer_name(index: int) -> str:
    return f"{LAYER_PREFIX}{index + 1:02d}"


def _object(scene, name: str, data) -> bpy.types.Object:
    return common.get_object(scene, COLLECTION_NAME, name, data)


# --------------------------------------------------------------------------- Geometrie


# Letzte berechnete Geometrie. Farbe, Licht oder Kamera zu ändern baut sie nicht neu.
_cache: dict = {"key": None, "geo": None}


def blend_dir() -> str | None:
    """Ordner der Blender-Datei: relative Pfade (Dichtebild) gelten von dort aus."""
    return str(Path(bpy.data.filepath).parent) if bpy.data.filepath else None


def _density_stamp(doc, base_dir) -> list:
    """Pfad und Änderungszeit des Dichtebilds: ein neu gespeichertes Bild baut neu."""
    path = voronoi3d.density.image_path(doc, base_dir)
    if path is None:
        return []
    try:
        return [str(path), path.stat().st_mtime_ns]
    except OSError:
        return [str(path), None]


def geometry_key(doc, base_dir=None) -> str:
    """Alles, was die Form der Platten bestimmt (nicht Farbe, Material, Licht, Kamera)."""
    d = doc.to_dict()
    shape = ("solid", "cells", "point_scale", "web_mm", "corner_radius_mm", "hole_share",
             "hole_choice", "shift_mm")
    return json.dumps({
        "seed": d["seed"],
        "points": d["points"],
        "cells": d["cells"],
        "density": d["density"],
        "stack": {k: d["stack"][k] for k in ("spacing_mm", "thickness_mm")},
        "layers": [{k: layer[k] for k in shape} for layer in d["layers"]],
        "size_mm": list(doc.output.size_mm),
        "density_file": _density_stamp(doc, base_dir),
    }, sort_keys=True)


def geometry(doc, base_dir=None):
    """Geometrie des Dokuments, aus dem Zwischenspeicher, wenn sich die Form nicht änderte.

    ``base_dir``: Ordner für relative Pfade; Standard ist der Ordner der Blender-Datei.
    """
    base_dir = base_dir if base_dir is not None else blend_dir()
    key = geometry_key(doc, base_dir)
    if _cache["key"] != key:
        _cache["geo"] = voronoi3d.build_geometry(doc, base_dir=base_dir)
        _cache["key"] = key
    return _cache["geo"]


def clear_cache() -> None:
    _cache["key"] = _cache["geo"] = None


def write_mesh(mesh: bpy.types.Mesh, plate) -> None:
    """Dreiecksnetz aus dem Kern (mm) schnell (foreach_set) in ein Blender-Mesh (m)."""
    vertices = (plate.vertices * MM).astype(np.float32)
    faces = plate.faces.astype(np.int32)
    n_vert, n_face = len(vertices), len(faces)

    mesh.clear_geometry()
    mesh.vertices.add(n_vert)
    mesh.vertices.foreach_set("co", vertices.ravel())
    mesh.loops.add(n_face * 3)
    mesh.loops.foreach_set("vertex_index", faces.ravel())
    mesh.polygons.add(n_face)
    mesh.polygons.foreach_set("loop_start", np.arange(0, n_face * 3, 3, dtype=np.int32))
    if bpy.app.version < (4, 0, 0):
        mesh.polygons.foreach_set("loop_total", np.full(n_face, 3, dtype=np.int32))
    mesh.update(calc_edges=True)


def _remove_object(name: str) -> None:
    obj = bpy.data.objects.get(name)
    if obj is not None:
        data = obj.data
        bpy.data.objects.remove(obj)
        if isinstance(data, bpy.types.Mesh) and data.users == 0:
            bpy.data.meshes.remove(data)
    mat = bpy.data.materials.get(name)
    if mat is not None and mat.users == 0:
        bpy.data.materials.remove(mat)


def apply_bevel(obj: bpy.types.Object, bevel_mm: float) -> None:
    """Kantenfase als Modifikator: nur scharfe Kanten (Plattenober- und -unterkanten)."""
    mod = obj.modifiers.get(BEVEL_NAME)
    if bevel_mm <= 0:
        if mod is not None:
            obj.modifiers.remove(mod)
        return
    if mod is None:
        mod = obj.modifiers.new(BEVEL_NAME, "BEVEL")
    mod.width = bevel_mm * MM
    mod.segments = 2
    mod.limit_method = "ANGLE"
    mod.angle_limit = math.radians(30.0)
    mod.use_clamp_overlap = True
    if hasattr(mod, "harden_normals"):
        mod.harden_normals = True


def build_layers(doc, scene, geo, key: str | None = None) -> list[bpy.types.Object]:
    """Je Ebene ein Objekt ``Voronoi3D Ebene NN``; überzählige alte Ebenen verschwinden.

    Ein Netz wird nur neu geschrieben, wenn sich die Geometrie geändert hat (``key``,
    Standard: Schlüssel der zuletzt berechneten Geometrie).
    """
    key = key or hashlib.sha1(_cache["key"].encode("utf-8")).hexdigest()
    objects = []
    for layer in geo.layers:
        name = layer_name(layer.outline.index)
        mesh = bpy.data.meshes.get(name) or bpy.data.meshes.new(name)
        if mesh.get("voronoi3d_geometry") != key or len(mesh.vertices) != len(layer.mesh.vertices):
            write_mesh(mesh, layer.mesh)
            mesh["voronoi3d_geometry"] = key
        obj = _object(scene, name, mesh)
        obj.location = (0, 0, 0)
        apply_bevel(obj, doc.stack.bevel_mm)
        objects.append(obj)
    index = len(geo.layers)
    while bpy.data.objects.get(layer_name(index)) is not None:
        _remove_object(layer_name(index))
        index += 1
    return objects


def build_frame(scene, geo, doc) -> bpy.types.Object:
    """Quader um den ganzen Stapel. Kamera und Licht richten sich danach, nicht gerendert."""
    w, h = geo.sheet.width_mm * MM, geo.sheet.height_mm * MM
    top = (doc.stack.z_bottom(len(geo.layers) - 1) + doc.stack.thickness_mm) * MM
    mesh = bpy.data.meshes.get(FRAME_NAME) or bpy.data.meshes.new(FRAME_NAME)
    mesh.clear_geometry()
    corners = [(x, y, z) for z in (0.0, top) for x, y in ((0, 0), (w, 0), (w, h), (0, h))]
    mesh.from_pydata(corners, [(0, 1), (1, 2), (2, 3), (3, 0), (4, 5), (5, 6), (6, 7),
                               (7, 4), (0, 4), (1, 5), (2, 6), (3, 7)], [])
    obj = _object(scene, FRAME_NAME, mesh)
    obj.hide_render = True
    obj.display_type = "WIRE"
    obj.hide_select = True
    return obj


# --------------------------------------------------------------------------- Material


def _node(nodes, kind: str, x: float, y: float):
    node = nodes.new(kind)
    node.location = (x, y)
    return node


def _set(node, value, *names) -> None:
    sock = _socket(node, *names)
    if sock is not None:
        sock.default_value = value


def _bump(nodes, links, bsdf, height_output, strength: float, distance_mm: float) -> None:
    bump = _node(nodes, "ShaderNodeBump", -150, -350)
    bump.inputs["Strength"].default_value = strength
    bump.inputs["Distance"].default_value = distance_mm * MM
    links.new(height_output, bump.inputs["Height"])
    links.new(bump.outputs["Normal"], _socket(bsdf, "Normal"))


def _noise(nodes, links, coords, scale_mm: float, detail: float, x: float, y: float):
    """Rauschen mit Strukturgröße ``scale_mm`` auf dem Blatt."""
    noise = _node(nodes, "ShaderNodeTexNoise", x, y)
    noise.inputs["Scale"].default_value = 1.0 / (scale_mm * MM)
    noise.inputs["Detail"].default_value = detail
    links.new(coords.outputs["Object"], noise.inputs["Vector"])
    return noise


def build_material(mat: bpy.types.Material, lp) -> None:
    """Principled BSDF mit Farbe, Rauheit, Metall, Volumenstreuung und je Material
    einer feinen Oberflächenstruktur (Papierfasern, Filz, Holzmaserung)."""
    common.use_nodes(mat)
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    out = _node(nodes, "ShaderNodeOutputMaterial", 400, 0)
    bsdf = _node(nodes, "ShaderNodeBsdfPrincipled", 100, 0)
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    color = common.srgb_to_linear(lp.color)
    base = _socket(bsdf, "Base Color")
    base.default_value = color
    _set(bsdf, lp.roughness, "Roughness")
    _set(bsdf, lp.metallic, "Metallic")
    _set(bsdf, lp.subsurface, "Subsurface Weight", "Subsurface")
    _set(bsdf, 0.5 * MM, "Subsurface Scale")  # Licht dringt etwa 0.5 mm ein
    _set(bsdf, color, "Subsurface Color")  # nur Blender 3.x

    coords = _node(nodes, "ShaderNodeTexCoord", -900, -200)
    if lp.material == "paper":
        noise = _noise(nodes, links, coords, 0.4, 8.0, -600, -350)
        _bump(nodes, links, bsdf, noise.outputs["Fac"], 0.15, 0.05)
    elif lp.material == "felt":
        _set(bsdf, 1.0, "Sheen Weight", "Sheen")
        _set(bsdf, 0.5, "Sheen Roughness")
        noise = _noise(nodes, links, coords, 0.25, 12.0, -600, -350)
        _bump(nodes, links, bsdf, noise.outputs["Fac"], 0.35, 0.15)
    elif lp.material == "wood":
        wave = _node(nodes, "ShaderNodeTexWave", -600, -150)
        wave.inputs["Scale"].default_value = 1.0 / (6.0 * MM)
        wave.inputs["Distortion"].default_value = 6.0
        wave.inputs["Detail"].default_value = 4.0
        links.new(coords.outputs["Object"], wave.inputs["Vector"])
        mix = _node(nodes, "ShaderNodeMix", -300, 100)
        mix.data_type = "RGBA"
        mix.inputs["A"].default_value = color
        mix.inputs["B"].default_value = tuple(c * 0.55 for c in color[:3]) + (1.0,)
        # Maserung nur schwach: Faktor 0..1 der Welle mal 0.35
        scale = _node(nodes, "ShaderNodeMath", -450, -50)
        scale.operation = "MULTIPLY"
        scale.inputs[1].default_value = 0.35
        links.new(wave.outputs["Fac"], scale.inputs[0])
        links.new(scale.outputs["Value"], mix.inputs["Factor"])
        links.new(mix.outputs["Result"], base)
        _bump(nodes, links, bsdf, wave.outputs["Fac"], 0.1, 0.05)
    elif lp.material == "metal":
        noise = _noise(nodes, links, coords, 0.1, 4.0, -600, -350)
        _bump(nodes, links, bsdf, noise.outputs["Fac"], 0.05, 0.02)
    # matte_plastic: glatt, ohne Struktur


def apply_materials(doc, objects: list) -> None:
    for obj, lp in zip(objects, doc.layers):
        mat = bpy.data.materials.get(obj.name) or bpy.data.materials.new(obj.name)
        build_material(mat, lp)
        if obj.data.materials:
            obj.data.materials[0] = mat
        else:
            obj.data.materials.append(mat)


# --------------------------------------------------------------------------- Szene


def setup_scene(doc, scene=None, percentage: int = 100, samples: int | None = None,
                use_gpu: bool | None = True, base_dir=None):
    """Baut die komplette Szene aus einem Dokument; gibt die Geometrie zurück."""
    scene = scene or bpy.context.scene
    stop_animation(scene)
    geo = geometry(doc, base_dir)
    objects = build_layers(doc, scene, geo)
    apply_materials(doc, objects)
    frame = build_frame(scene, geo, doc)
    center, radius = common.object_bounds(frame)
    common.apply_lighting(doc, scene, NAMES, center, radius, parallel=True)
    common.apply_floor(doc, scene, NAMES, center, radius, 0.0)
    common.apply_world(doc, scene, NAMES)
    common.apply_camera(doc, scene, NAMES, frame)
    common.apply_render_settings(doc, scene, percentage=percentage, samples=samples,
                                 use_gpu=use_gpu)
    for layer in scene.view_layers:
        layer.update()
    return geo


# --------------------------------------------------------------------------- Animation

# Die Platten werden vor jedem Bild aus dem Kern neu gebaut (Handler). Was der Handler
# braucht, steht als JSON in der Szene, damit es auch nach Speichern und Laden der
# .blend-Datei weiterläuft; Punktvorrat und Dichtefeld liegen im Speicher.
ANIM_KEY = "voronoi3d_animation"
ANIM_GEOMETRY = "animation"  # Netz-Stempel: das Standbild schreibt danach neu
_anim_cache: dict[str, dict] = {}


def stop_animation(scene) -> None:
    if ANIM_KEY in scene:
        del scene[ANIM_KEY]


def _anim_state(scene):
    text = scene.get(ANIM_KEY)
    if not text:
        return None
    state = _anim_cache.get(text)
    if state is None:
        data = json.loads(text)
        doc = voronoi3d.from_json(data["doc"])
        animator = voronoi3d.animate.Animator(doc, data["base_dir"])
        state = {"animator": animator, "frame": None}
        _anim_cache.clear()  # nur die aktuelle Animation behalten
        _anim_cache[text] = state
    return state


def update_animation(scene, frame: int | None = None) -> bool:
    """Schreibt die Platten für das aktuelle Bild, falls animiert wird. True, wenn neu."""
    state = _anim_state(scene)
    if state is None:
        return False
    frame = scene.frame_current if frame is None else frame
    if state["frame"] == frame:
        return False
    geo = state["animator"].geometry(frame)
    for layer in geo.layers:
        mesh = bpy.data.meshes.get(layer_name(layer.outline.index))
        if mesh is not None:
            write_mesh(mesh, layer.mesh)
            mesh["voronoi3d_geometry"] = ANIM_GEOMETRY
    state["frame"] = frame
    return True


@bpy.app.handlers.persistent
def on_frame_change(scene, depsgraph=None) -> None:
    update_animation(scene)


def register_handlers() -> None:
    unregister_handlers()
    bpy.app.handlers.frame_change_pre.append(on_frame_change)


def unregister_handlers() -> None:
    handlers = bpy.app.handlers.frame_change_pre
    for h in list(handlers):
        if getattr(h, "__name__", "") == "on_frame_change" and h.__module__ == __name__:
            handlers.remove(h)


def setup_animation(doc, scene=None, percentage: int = 100, samples: int | None = None,
                    use_gpu: bool | None = True, frame_end: int | None = None,
                    base_dir=None):
    """Baut die Szene für das Video: Blatt und Bildgröße aus ``doc.animation``, die
    Platten je Bild aus ``voronoi3d.animate``. Gibt den Animator zurück.

    Kamera und Licht stehen still; nur die Löcher in den Schichten verändern sich.
    """
    scene = scene or bpy.context.scene
    base_dir = base_dir if base_dir is not None else blend_dir()
    animator = voronoi3d.animate.Animator(doc, base_dir)
    video = animator.doc
    geo = animator.geometry(1)
    objects = build_layers(video, scene, geo, key=ANIM_GEOMETRY)
    for obj, layer in zip(objects, geo.layers):  # Stempel gleich: build_layers schrieb evtl. nicht
        write_mesh(obj.data, layer.mesh)
    apply_materials(video, objects)
    frame = build_frame(scene, geo, video)
    center, radius = common.object_bounds(frame)
    common.apply_lighting(video, scene, NAMES, center, radius, parallel=True)
    common.apply_floor(video, scene, NAMES, center, radius, 0.0)
    common.apply_world(video, scene, NAMES)
    common.apply_camera(video, scene, NAMES, frame)
    common.apply_render_settings(video, scene, percentage=percentage, samples=samples,
                                 use_gpu=use_gpu)
    a = video.animation
    common_anim.apply_video_settings(scene, a.frames, a.fps, a.file, a.quality,
                                     frame_end=frame_end)

    text = json.dumps({"doc": voronoi3d.to_json(doc),
                       "base_dir": str(base_dir) if base_dir is not None else None})
    _anim_cache.clear()
    _anim_cache[text] = {"animator": animator, "frame": 1}
    scene[ANIM_KEY] = text
    register_handlers()  # auch ohne Oberfläche (scripts/render.py)
    scene.render.use_lock_interface = True  # Netze ändern sich während des Renderns
    scene.frame_set(1)
    for layer in scene.view_layers:
        layer.update()
    return animator


def export_video(doc, directory: str | Path, scene=None, percentage: int = 100,
                 samples: int | None = None, use_gpu: bool = True,
                 frame_end: int | None = None, base_dir=None) -> dict[str, Path]:
    """Rendert das Video (MP4 oder PNG-Bilder) und schreibt die Parameterdatei daneben.

    ``percentage``, ``samples`` und ``frame_end`` sind für Probeläufe gedacht.
    """
    scene = scene or bpy.context.scene
    doc = voronoi3d.stamp(doc)
    paths = voronoi3d.animate.video_paths(doc, directory)
    Path(directory).mkdir(parents=True, exist_ok=True)
    setup_animation(doc, scene, percentage=percentage, samples=samples, use_gpu=use_gpu,
                    frame_end=frame_end, base_dir=base_dir)
    kind = doc.animation.file
    target = paths["video"] if kind == "mp4" else paths["frames"]
    common_anim.render_animation(scene, target, kind)
    voronoi3d.save_document(doc, paths["params"])
    out = {"params": paths["params"]}
    out["video" if kind == "mp4" else "frames"] = target
    return out


def describe(doc, geo) -> str:
    holes = sum(layer.hole_count for layer in geo.layers)
    return (f"{len(geo.layers[0].outline.cells)} Zellen, {holes} Löcher, Schatten "
            f"{voronoi3d.shadow_offset_mm(doc):.1f} mm je Ebene")


# --------------------------------------------------------------------------- Export


def export_document(doc, directory: str | Path, scene=None, percentage: int = 100,
                    samples: int | None = None, use_gpu: bool = True,
                    base_dir=None) -> dict[str, Path]:
    """Rendert das Bild in Druckgröße und schreibt Bild, Parameter und Vorschau.

    ``percentage`` und ``samples`` sind nur für schnelle Probeläufe gedacht; das
    gespeicherte Dokument bleibt unverändert.
    """
    scene = scene or bpy.context.scene
    doc = voronoi3d.stamp(doc)
    paths = voronoi3d.export_paths(doc, directory)
    for key in ("svg", "pdf"):  # Vektordateien schreibt ein eigener Knopf
        paths.pop(key)
    Path(directory).mkdir(parents=True, exist_ok=True)

    setup_scene(doc, scene, percentage=percentage, samples=samples, use_gpu=use_gpu,
                base_dir=base_dir)
    common.render_still(scene, paths["image"])

    voronoi3d.save_document(doc, paths["params"])
    if paths["image"].suffix == ".png":
        voronoi3d.embed_png_parameters(paths["image"], doc)
    else:
        voronoi3d.embed_tiff_parameters(paths["image"], doc,
                                        dpi=doc.output.dpi * percentage / 100)
    if doc.output.preview_jpeg:
        common.write_preview_jpeg(paths["image"], paths["preview"])
    else:
        paths.pop("preview")
    return paths


def export_vector_files(doc, directory: str | Path, fmt: str = "both",
                        base_dir=None) -> list[Path]:
    """SVG/PDF (eine Datei oder eine je Ebene) und JSON mit gemeinsamem Dateinamen."""
    doc = voronoi3d.stamp(doc)
    paths = voronoi3d.export_paths(doc, directory)
    geo = geometry(doc, base_dir)
    kinds = ("svg", "pdf") if fmt == "both" else (fmt,)
    written = []
    for kind in kinds:
        written += voronoi3d.write_vector(doc, paths[kind], geo)
    written.append(voronoi3d.save_document(doc, paths["params"]))
    return written
