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

from pathlib import Path

import bpy
import numpy as np

from .core import printcore_blender, spiro3d

common = printcore_blender.scene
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
    obj.location = (0, 0, 0)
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


def apply_camera(doc, scene, obj: bpy.types.Object) -> bpy.types.Object:
    return common.apply_camera(doc, scene, NAMES, obj)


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
