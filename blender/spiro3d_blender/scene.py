"""Aus einem SpiroDocument wird eine Blender-Szene.

Alle Funktionen arbeiten nur mit dem Dokument, nicht mit der Oberfläche. Dadurch
nutzen Panel, Export und Kommandozeile (scripts/render.py) denselben Weg.

Benannte Objekte, die das Add-on anlegt und verwaltet:
    Spiro3D            das Netz
    Spiro3D Kamera     Kamera
    Spiro3D Hauptlicht / Spiro3D Fülllicht   Flächenleuchten
    Spiro3D Boden      Schattenfänger (nur Cycles)

Licht, Boden, Welt, Kamera und Render-Einstellungen sind für alle Generatoren gleich
und liegen in ``printcore_blender``; hier steht nur, was Spiro3D eigen ist (Netz, Material).
"""

from __future__ import annotations

import json
from pathlib import Path

import bpy
import numpy as np

from .core import printcore_blender, spiro3d

common = printcore_blender.scene
common_anim = printcore_blender.animation
NAMES = common.Names("Spiro3D")

OBJECT_NAME = "Spiro3D"
MATERIAL_NAME = "Spiro3D Material"
CAMERA_NAME = NAMES.camera
KEY_NAME = NAMES.key
FILL_NAME = NAMES.fill
FLOOR_NAME = NAMES.floor
WORLD_NAME = NAMES.world
COLLECTION_NAME = NAMES.collection

# Gemeinsame Hilfen (printcore_blender), unter den bisherigen Namen.
KEY_BASE_WATT = common.KEY_BASE_WATT
srgb_to_linear = common.srgb_to_linear
eevee_engine_id = common.eevee_engine_id
object_bounds = common.object_bounds
enable_gpu = common.enable_gpu
apply_render_settings = common.apply_render_settings
_direction = common.direction
_look_at = common.look_at
_socket = common.socket
_use_nodes = common.use_nodes


def _object(scene, name: str, data) -> bpy.types.Object:
    return common.get_object(scene, COLLECTION_NAME, name, data)


# --------------------------------------------------------------------------- Netz


def write_mesh(mesh: bpy.types.Mesh, geo) -> None:
    """Schreibt das Netz aus dem Kern schnell (foreach_set) in ein Blender-Mesh."""
    vertices = geo.mesh.vertices.astype(np.float32)
    faces = geo.mesh.faces.astype(np.int32)
    n_vert, n_face = len(vertices), len(faces)

    mesh.clear_geometry()
    mesh.vertices.add(n_vert)
    mesh.vertices.foreach_set("co", vertices.ravel())
    mesh.loops.add(n_face * 4)
    mesh.loops.foreach_set("vertex_index", faces.ravel())
    mesh.polygons.add(n_face)
    mesh.polygons.foreach_set("loop_start", np.arange(0, n_face * 4, 4, dtype=np.int32))
    if bpy.app.version < (4, 0, 0):
        mesh.polygons.foreach_set("loop_total", np.full(n_face, 4, dtype=np.int32))
    mesh.update(calc_edges=True)

    # Kurvenparameter 0..1 je Punkt, für Farbverläufe entlang der Kurve.
    t = geo.t / geo.t[-1] if geo.t[-1] > 0 else geo.t
    per_vertex = np.repeat(t, geo.mesh.segments).astype(np.float32)
    attr = mesh.attributes.get("spiro_t") or mesh.attributes.new("spiro_t", "FLOAT", "POINT")
    attr.data.foreach_set("value", per_vertex)
    # Zurückgelegte Länge 0..1 je Punkt, fürs gleichmäßige Zeichnen in der Animation.
    s_frac = np.repeat(spiro3d.arc_fraction(geo.points), geo.mesh.segments).astype(np.float32)
    attr = mesh.attributes.get("spiro_s") or mesh.attributes.new("spiro_s", "FLOAT", "POINT")
    attr.data.foreach_set("value", s_frac)

    if hasattr(mesh, "shade_smooth"):
        mesh.shade_smooth()
    else:
        mesh.polygons.foreach_set("use_smooth", np.ones(n_face, dtype=bool))


def build_object(doc, scene=None, points: int | None = None) -> bpy.types.Object:
    """Erzeugt oder aktualisiert das Objekt Spiro3D aus dem Dokument."""
    scene = scene or bpy.context.scene
    geo = spiro3d.build_geometry(doc, points=points)
    mesh = bpy.data.meshes.get(OBJECT_NAME) or bpy.data.meshes.new(OBJECT_NAME)
    write_mesh(mesh, geo)
    obj = _object(scene, OBJECT_NAME, mesh)
    # Standbild: keine Drehung, kein Zeichnen, kein Morphen aus einem früheren Video.
    stop_morph(scene)
    common_anim.clear_animation(obj)
    remove_draw_modifier(obj)
    obj.location = (0, 0, 0)
    obj.rotation_mode = "XYZ"
    obj.rotation_euler = (0, 0, 0)
    return obj


# --------------------------------------------------------------------------- Material


def apply_material(doc, obj: bpy.types.Object) -> bpy.types.Material:
    m = doc.material
    mat = bpy.data.materials.get(MATERIAL_NAME) or bpy.data.materials.new(MATERIAL_NAME)
    _use_nodes(mat)
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputMaterial")
    out.location = (400, 0)
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (100, 0)
    links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    _socket(bsdf, "Roughness").default_value = m.roughness
    _socket(bsdf, "Metallic").default_value = m.metallic
    transmission = _socket(bsdf, "Transmission Weight", "Transmission")
    if transmission is not None:
        transmission.default_value = m.transmission
    base = _socket(bsdf, "Base Color")

    if m.color_mode == "gradient":
        attr = nodes.new("ShaderNodeAttribute")
        attr.location = (-500, 0)
        attr.attribute_name = "spiro_t"
        ramp = nodes.new("ShaderNodeValToRGB")
        ramp.location = (-250, 0)
        ramp.color_ramp.elements[0].color = srgb_to_linear(m.color)
        ramp.color_ramp.elements[1].color = srgb_to_linear(m.color_end)
        links.new(attr.outputs["Fac"], ramp.inputs["Fac"])
        links.new(ramp.outputs["Color"], base)
    else:
        base.default_value = srgb_to_linear(m.color)

    if obj.data.materials:
        obj.data.materials[0] = mat
    else:
        obj.data.materials.append(mat)
    return mat


# --------------------------------------------------------------------------- Licht, Boden, Welt, Kamera


def apply_lighting(doc, scene, center: np.ndarray, radius: float) -> None:
    common.apply_lighting(doc, scene, NAMES, center, radius)


def apply_floor(doc, scene, center: np.ndarray, radius: float, z_min: float) -> None:
    """Unsichtbarer Boden, der nur Schatten zeigt (Cycles-Schattenfänger)."""
    common.apply_floor(doc, scene, NAMES, center, radius, z_min)


def apply_world(doc, scene) -> None:
    common.apply_world(doc, scene, NAMES)


def apply_camera(doc, scene, obj: bpy.types.Object, fit_points=None) -> bpy.types.Object:
    cam = bpy.data.objects.get(CAMERA_NAME)
    common_anim.clear_animation(cam)
    return common.apply_camera(doc, scene, NAMES, obj, fit_points=fit_points)


# --------------------------------------------------------------------------- Szene


def setup_scene(doc, scene=None, points: int | None = None, percentage: int = 100,
                samples: int | None = None, use_gpu: bool | None = True) -> bpy.types.Object:
    """Baut die komplette Szene aus einem Dokument."""
    scene = scene or bpy.context.scene
    obj = build_object(doc, scene, points=points)
    apply_material(doc, obj)
    center, radius = object_bounds(obj)
    z_min = common.object_z_min(obj)
    apply_lighting(doc, scene, center, radius)
    apply_floor(doc, scene, center, radius, z_min)
    apply_world(doc, scene)
    apply_camera(doc, scene, obj)
    apply_render_settings(doc, scene, percentage=percentage, samples=samples, use_gpu=use_gpu)
    for layer in scene.view_layers:
        layer.update()  # Matrizen für Viewport und Render aktualisieren
    return obj


# --------------------------------------------------------------------------- Animation

DRAW_MODIFIER = "Spiro3D Zeichnen"
DRAW_GROUP = "Spiro3D Zeichnen"
DRAW_VALUE = "Anteil"


def _draw_group(attribute: str) -> bpy.types.NodeTree:
    """Geometry Nodes: löscht alle Punkte, deren ``attribute`` größer als der Anteil ist.

    Der Anteil steht in einem Wert-Knoten der Gruppe und bekommt dort die
    Schlüsselbilder; das funktioniert in Blender 4.2 und 5 gleich.
    """
    group = bpy.data.node_groups.get(DRAW_GROUP)
    if group is None:
        group = bpy.data.node_groups.new(DRAW_GROUP, "GeometryNodeTree")
        group.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
        group.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    if group.animation_data is not None:
        group.animation_data_clear()
    nodes, links = group.nodes, group.links
    nodes.clear()
    gin = nodes.new("NodeGroupInput")
    gin.location = (-600, 0)
    gout = nodes.new("NodeGroupOutput")
    gout.location = (300, 0)
    named = nodes.new("GeometryNodeInputNamedAttribute")
    named.location = (-600, -200)
    named.data_type = "FLOAT"
    named.inputs["Name"].default_value = attribute
    value = nodes.new("ShaderNodeValue")
    value.name = value.label = DRAW_VALUE
    value.location = (-600, -350)
    compare = nodes.new("FunctionNodeCompare")
    compare.location = (-300, -150)
    compare.data_type = "FLOAT"
    compare.operation = "GREATER_THAN"
    delete = nodes.new("GeometryNodeDeleteGeometry")
    delete.location = (0, 0)
    delete.domain = "POINT"
    attr_out = named.outputs.get("Attribute") or named.outputs[0]
    links.new(attr_out, compare.inputs[0])
    links.new(value.outputs[0], compare.inputs[1])
    links.new(gin.outputs["Geometry"], delete.inputs["Geometry"])
    links.new(compare.outputs["Result"], delete.inputs["Selection"])
    links.new(delete.outputs["Geometry"], gout.inputs["Geometry"])
    return group


def remove_draw_modifier(obj: bpy.types.Object) -> None:
    mod = obj.modifiers.get(DRAW_MODIFIER)
    if mod is not None:
        obj.modifiers.remove(mod)


def apply_draw(doc, obj: bpy.types.Object, progress) -> None:
    """Zeichnen: Modifier, dessen Anteil je Bild ein Schlüsselbild bekommt."""
    remove_draw_modifier(obj)
    attribute = "spiro_s" if doc.animation.draw_speed == "even" else "spiro_t"
    group = _draw_group(attribute)
    mod = obj.modifiers.new(DRAW_MODIFIER, "NODES")
    mod.node_group = group
    socket = group.nodes[DRAW_VALUE].outputs[0]
    for frame, value in enumerate(progress, start=1):
        socket.default_value = float(value)
        socket.keyframe_insert("default_value", frame=frame)
    common_anim._linear(group)


# Morphen: Das Netz wird vor jedem Bild aus dem Kern neu gebaut (Handler). Was der
# Handler braucht, steht als JSON in der Szene, damit es auch nach Speichern und
# Laden der .blend-Datei weiterläuft; die abgetasteten Kurven liegen im Speicher.
MORPH_KEY = "spiro3d_morph"
_morph_cache: dict[str, dict] = {}


def stop_morph(scene) -> None:
    if MORPH_KEY in scene:
        del scene[MORPH_KEY]


def _morph_state(scene):
    text = scene.get(MORPH_KEY)
    if not text:
        return None
    state = _morph_cache.get(text)
    if state is None:
        data = json.loads(text)
        doc = spiro3d.from_json(data["doc"])
        pair = spiro3d.morph_pair(doc, data["points"])
        state = {"doc": doc, "pair": pair, "w": None}
        _morph_cache.clear()  # nur die aktuelle Animation behalten
        _morph_cache[text] = state
    return state


def update_morph(scene, frame: int | None = None) -> bool:
    """Baut das Netz für das aktuelle Bild, falls gemorpht wird. True, wenn neu gebaut."""
    state = _morph_state(scene)
    if state is None:
        return False
    doc = state["doc"]
    w = spiro3d.morph_weight(doc.animation, scene.frame_current if frame is None else frame)
    if state["w"] == w:
        return False
    mesh = bpy.data.meshes.get(OBJECT_NAME)
    if mesh is None:
        return False
    write_mesh(mesh, spiro3d.morph_geometry(doc, state["pair"], w))
    state["w"] = w
    return True


@bpy.app.handlers.persistent
def on_frame_change(scene, depsgraph=None) -> None:
    update_morph(scene)


def register_handlers() -> None:
    handlers = bpy.app.handlers.frame_change_pre
    for h in list(handlers):
        if getattr(h, "__name__", "") == "on_frame_change" and h.__module__ == __name__:
            handlers.remove(h)
    handlers.append(on_frame_change)


def unregister_handlers() -> None:
    handlers = bpy.app.handlers.frame_change_pre
    for h in list(handlers):
        if getattr(h, "__name__", "") == "on_frame_change" and h.__module__ == __name__:
            handlers.remove(h)


def setup_animation(doc, scene=None, points: int | None = None, percentage: int = 100,
                    samples: int | None = None, use_gpu: bool | None = True,
                    frame_end: int | None = None) -> bpy.types.Object:
    """Baut die Szene für das Video: Bildgröße, Drehung, Morphen, Zeichnen, Ausgabeformat.

    ``doc`` ist das normale Dokument; Bildgröße und Renderer kommen aus ``doc.animation``.
    """
    scene = scene or bpy.context.scene
    a = doc.animation
    video = spiro3d.video_document(doc)
    obj = setup_scene(video, scene, points=points, percentage=percentage, samples=samples,
                      use_gpu=use_gpu)

    # Alle Formen, die im Video vorkommen: Start und Ziel (Zwischenformen liegen dazwischen).
    states = common_anim.object_points(obj)
    if a.morph:
        n = points or doc.sampling.points
        pair = spiro3d.morph_pair(video, n)
        ends = [spiro3d.morph_geometry(video, pair, w).mesh.vertices for w in (0.0, 1.0)]
        states = np.vstack(ends)
        text = json.dumps({"doc": spiro3d.to_json(video), "points": n})
        _morph_cache.clear()
        _morph_cache[text] = {"doc": video, "pair": pair, "w": None}
        scene[MORPH_KEY] = text
        register_handlers()  # auch ohne Oberfläche (scripts/render.py)
        scene.render.use_lock_interface = True  # Netz ändert sich während des Renderns
        update_morph(scene, frame=1)
        center, radius = common.points_bounds(states)
        apply_lighting(video, scene, center, radius)
        apply_floor(video, scene, center, radius, float(states[:, 2].min()))
    center, _radius = common.points_bounds(states)

    angles = spiro3d.angle_table(a)
    fit = states
    if a.orbit != "none":
        # Ausschnitt so wählen, dass die Figur in jeder Lage ins Bild passt.
        seen = angles if a.orbit == "object" else -angles
        fit = common_anim.orbit_fit_points(states, center, seen)
    cam = apply_camera(video, scene, obj, fit_points=fit)
    if a.orbit == "object":
        common_anim.keyframe_object_orbit(obj, center, angles)
    elif a.orbit == "camera":
        common_anim.keyframe_camera_orbit(cam, center, angles)
    if a.draw:
        apply_draw(doc, obj, spiro3d.progress_table(a))
    common_anim.apply_video_settings(scene, a.frames, a.fps, a.file, a.quality,
                                     frame_end=frame_end)
    scene.frame_set(1)
    for layer in scene.view_layers:
        layer.update()
    return obj


def export_video(doc, directory: str | Path, scene=None, percentage: int = 100,
                 samples: int | None = None, points: int | None = None, use_gpu: bool = True,
                 frame_end: int | None = None) -> dict[str, Path]:
    """Rendert das Video (MP4 oder PNG-Bilder) und schreibt die Parameterdatei daneben.

    ``percentage``, ``samples``, ``points`` und ``frame_end`` sind für Probeläufe gedacht.
    """
    scene = scene or bpy.context.scene
    doc = spiro3d.stamp(doc)
    paths = spiro3d.video_paths(doc, directory)
    Path(directory).mkdir(parents=True, exist_ok=True)
    setup_animation(doc, scene, points=points, percentage=percentage, samples=samples,
                    use_gpu=use_gpu, frame_end=frame_end)
    kind = doc.animation.file
    target = paths["video"] if kind == "mp4" else paths["frames"]
    common_anim.render_animation(scene, target, kind)
    spiro3d.save_document(doc, paths["params"])
    out = {"params": paths["params"]}
    out["video" if kind == "mp4" else "frames"] = target
    return out


# --------------------------------------------------------------------------- Export


_write_preview_jpeg = common.write_preview_jpeg


def export_document(doc, directory: str | Path, scene=None, percentage: int = 100,
                    samples: int | None = None, points: int | None = None,
                    use_gpu: bool = True) -> dict[str, Path]:
    """Rendert das Bild in Druckgröße und schreibt Bild, Parameter und Vorschau.

    Gibt die Pfade zurück. ``percentage``, ``samples`` und ``points`` sind nur für
    schnelle Probeläufe gedacht; das gespeicherte Dokument bleibt unverändert.
    """
    scene = scene or bpy.context.scene
    doc = spiro3d.stamp(doc)
    paths = spiro3d.export_paths(doc, directory)
    for key in ("svg", "pdf"):  # Vektordateien schreibt ein eigener Knopf
        paths.pop(key)
    Path(directory).mkdir(parents=True, exist_ok=True)

    setup_scene(doc, scene, points=points, percentage=percentage, samples=samples,
                use_gpu=use_gpu)
    common.render_still(scene, paths["image"])

    spiro3d.save_document(doc, paths["params"])
    if paths["image"].suffix == ".png":
        spiro3d.embed_png_parameters(paths["image"], doc)
    else:
        # dpi passend zur tatsächlichen Pixelzahl, auch bei verkleinerten Probebildern
        spiro3d.embed_tiff_parameters(paths["image"], doc, dpi=doc.output.dpi * percentage / 100)
    if doc.output.preview_jpeg:
        _write_preview_jpeg(paths["image"], paths["preview"])
    else:
        paths.pop("preview")
    return paths
