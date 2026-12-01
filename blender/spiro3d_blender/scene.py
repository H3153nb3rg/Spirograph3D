"""Aus einem SpiroDocument wird eine Blender-Szene.

Alle Funktionen arbeiten nur mit dem Dokument, nicht mit der Oberfläche. Dadurch
nutzen Panel, Export und Kommandozeile (scripts/render.py) denselben Weg.

Benannte Objekte, die das Add-on anlegt und verwaltet:
    Spiro3D            das Netz
    Spiro3D Kamera     Kamera
    Spiro3D Hauptlicht / Spiro3D Fülllicht   Flächenleuchten
    Spiro3D Boden      Schattenfänger (nur Cycles)
"""

from __future__ import annotations

import math
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

from .core import spiro3d

OBJECT_NAME = "Spiro3D"
MATERIAL_NAME = "Spiro3D Material"
CAMERA_NAME = "Spiro3D Kamera"
KEY_NAME = "Spiro3D Hauptlicht"
FILL_NAME = "Spiro3D Fülllicht"
FLOOR_NAME = "Spiro3D Boden"
WORLD_NAME = "Spiro3D Welt"
COLLECTION_NAME = "Spiro3D"

# Grundenergie des Hauptlichts in Watt für ein Objekt mit Radius 1.
KEY_BASE_WATT = 600.0


# --------------------------------------------------------------------------- Hilfen


def srgb_to_linear(hex_color: str) -> tuple[float, float, float, float]:
    """'#rrggbb' -> lineare RGBA-Werte, wie Blender-Shader sie erwarten."""
    rgb = [int(hex_color[i:i + 2], 16) / 255.0 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return (*lin, 1.0)


def eevee_engine_id() -> str:
    items = bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items.keys()
    return "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in items else "BLENDER_EEVEE"


def _collection(scene: bpy.types.Scene) -> bpy.types.Collection:
    coll = bpy.data.collections.get(COLLECTION_NAME)
    if coll is None:
        coll = bpy.data.collections.new(COLLECTION_NAME)
    if coll.name not in scene.collection.children:
        scene.collection.children.link(coll)
    return coll


def _object(scene, name: str, data) -> bpy.types.Object:
    obj = bpy.data.objects.get(name)
    if obj is not None and obj.data is not data and data is not None:
        obj.data = data
    if obj is None:
        obj = bpy.data.objects.new(name, data)
    coll = _collection(scene)
    if obj.name not in coll.objects:
        coll.objects.link(obj)
    return obj


def _direction(azimuth_deg: float, elevation_deg: float) -> Vector:
    az, el = math.radians(azimuth_deg), math.radians(elevation_deg)
    return Vector((math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)))


def _look_at(obj: bpy.types.Object, target: Vector, roll_deg: float = 0.0) -> None:
    direction = target - obj.location
    rot = direction.to_track_quat("-Z", "Y")
    obj.rotation_mode = "QUATERNION"
    obj.rotation_quaternion = rot
    if roll_deg:
        from mathutils import Quaternion

        obj.rotation_quaternion = rot @ Quaternion((0, 0, 1), math.radians(roll_deg))


def _socket(node, *names):
    for name in names:
        if name in node.inputs:
            return node.inputs[name]
    return None


def _use_nodes(owner) -> None:
    # Ab Blender 5 sind Knoten immer aktiv; use_nodes ist dort veraltet.
    if bpy.app.version < (5, 0, 0) and hasattr(owner, "use_nodes"):
        owner.use_nodes = True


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


def object_bounds(obj: bpy.types.Object) -> tuple[np.ndarray, float]:
    """Mittelpunkt und Radius der umschließenden Kugel (aus den Ecken)."""
    n = len(obj.data.vertices)
    if n == 0:
        return np.zeros(3), 1.0
    co = np.empty(n * 3, dtype=np.float32)
    obj.data.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    center = (co.min(axis=0) + co.max(axis=0)) / 2
    radius = float(np.max(np.linalg.norm(co - center, axis=1)))
    return center, max(radius, 1e-6)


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


# --------------------------------------------------------------------------- Licht, Boden, Welt


def _area_light(scene, name: str) -> bpy.types.Object:
    light = bpy.data.lights.get(name)
    if light is None or light.type != "AREA":
        light = bpy.data.lights.new(name, "AREA")
    obj = _object(scene, name, light)
    # Leuchte selbst nicht im Bild zeigen, nur ihr Licht (Cycles).
    if hasattr(obj, "visible_camera"):
        obj.visible_camera = False
    return obj


def apply_lighting(doc, scene, center: np.ndarray, radius: float) -> None:
    lt = doc.lighting
    target = Vector(center.tolist())
    distance = 5.0 * radius

    key = _area_light(scene, KEY_NAME)
    key.location = target + _direction(lt.key_azimuth_deg, lt.key_elevation_deg) * distance
    _look_at(key, target)
    key.data.shape = "DISK"
    key.data.size = lt.key_size * radius
    key.data.energy = lt.key_strength * KEY_BASE_WATT * radius**2

    fill = _area_light(scene, FILL_NAME)
    fill.location = target + _direction(lt.key_azimuth_deg + 150.0, 20.0) * distance
    _look_at(fill, target)
    fill.data.shape = "DISK"
    fill.data.size = 2.0 * lt.key_size * radius
    fill.data.energy = lt.fill_strength * key.data.energy
    fill.hide_render = fill.hide_viewport = lt.fill_strength == 0


def apply_floor(doc, scene, center: np.ndarray, radius: float, z_min: float) -> None:
    """Unsichtbarer Boden, der nur Schatten zeigt (Cycles-Schattenfänger)."""
    mesh = bpy.data.meshes.get(FLOOR_NAME)
    if mesh is None:
        mesh = bpy.data.meshes.new(FLOOR_NAME)
        s = 1.0
        mesh.from_pydata([(-s, -s, 0), (s, -s, 0), (s, s, 0), (-s, s, 0)], [], [(0, 1, 2, 3)])
    floor = _object(scene, FLOOR_NAME, mesh)
    floor.location = (float(center[0]), float(center[1]), z_min - 0.02 * radius)
    floor.scale = (radius * 20, radius * 20, 1)
    floor.is_shadow_catcher = True
    floor.hide_render = floor.hide_viewport = not doc.lighting.shadow_catcher


def apply_world(doc, scene) -> None:
    """Umgebungslicht für die Beleuchtung, Hintergrundfarbe nur für die Kamera."""
    world = bpy.data.worlds.get(WORLD_NAME) or bpy.data.worlds.new(WORLD_NAME)
    scene.world = world
    _use_nodes(world)
    nodes, links = world.node_tree.nodes, world.node_tree.links
    nodes.clear()

    out = nodes.new("ShaderNodeOutputWorld")
    out.location = (400, 0)
    ambient = nodes.new("ShaderNodeBackground")
    ambient.location = (0, 120)
    ambient.inputs["Color"].default_value = (1, 1, 1, 1)
    ambient.inputs["Strength"].default_value = doc.lighting.ambient_strength
    seen = nodes.new("ShaderNodeBackground")
    seen.location = (0, -60)
    seen.inputs["Color"].default_value = srgb_to_linear(doc.background.color)
    seen.inputs["Strength"].default_value = 1.0
    path = nodes.new("ShaderNodeLightPath")
    path.location = (-250, 250)
    mix = nodes.new("ShaderNodeMixShader")
    mix.location = (220, 0)
    links.new(path.outputs["Is Camera Ray"], mix.inputs["Fac"])
    links.new(ambient.outputs["Background"], mix.inputs[1])
    links.new(seen.outputs["Background"], mix.inputs[2])
    links.new(mix.outputs["Shader"], out.inputs["Surface"])

    scene.render.film_transparent = doc.background.mode == "transparent"


# --------------------------------------------------------------------------- Kamera


def apply_camera(doc, scene, obj: bpy.types.Object) -> bpy.types.Object:
    """Kamera aus Blickrichtung; Ausschnitt so, dass das Objekt mit Rand ins Format passt."""
    c = doc.camera
    cam_data = bpy.data.cameras.get(CAMERA_NAME) or bpy.data.cameras.new(CAMERA_NAME)
    cam = _object(scene, CAMERA_NAME, cam_data)
    scene.camera = cam

    width_px, height_px = doc.output.pixels
    aspect_long = max(width_px, height_px) / min(width_px, height_px)
    center, radius = object_bounds(obj)
    target = Vector(center.tolist())
    view_dir = _direction(c.azimuth_deg, c.elevation_deg)
    usable = 1.0 - 2.0 * c.margin

    cam_data.sensor_fit = "AUTO"
    cam_data.clip_start = radius * 0.01
    cam_data.clip_end = radius * 100

    if c.type == "orthographic":
        cam_data.type = "ORTHO"
        cam.location = target + view_dir * (radius * 10)
        _look_at(cam, target, c.roll_deg)
        # Ecken in Kamerakoordinaten projizieren, um den Ausschnitt genau anzupassen.
        n = len(obj.data.vertices)
        co = np.empty(n * 3, dtype=np.float32)
        obj.data.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3)
        rot = np.array(cam.rotation_quaternion.to_matrix())
        local = (co - np.array(cam.location)) @ rot  # Spalten: x, y der Kamera
        x_min, x_max = local[:, 0].min(), local[:, 0].max()
        y_min, y_max = local[:, 1].min(), local[:, 1].max()
        # Kamera auf die Mitte des projizierten Rechtecks schieben.
        shift = rot @ np.array([(x_min + x_max) / 2, (y_min + y_max) / 2, 0.0])
        cam.location = Vector((np.array(cam.location) + shift).tolist())
        need_w = (x_max - x_min) / usable
        need_h = (y_max - y_min) / usable
        # ortho_scale gilt für die längere Bildseite.
        if width_px >= height_px:
            cam_data.ortho_scale = max(need_w, need_h * aspect_long)
        else:
            cam_data.ortho_scale = max(need_h, need_w * aspect_long)
    else:
        cam_data.type = "PERSP"
        cam_data.sensor_width = 36.0
        cam_data.lens = c.focal_length_mm
        half_long = math.atan(cam_data.sensor_width / 2 / cam_data.lens)
        half_short = math.atan(math.tan(half_long) / aspect_long)
        distance = (radius / usable) / math.sin(half_short)
        cam.location = target + view_dir * distance
        _look_at(cam, target, c.roll_deg)
    return cam


# --------------------------------------------------------------------------- Render


def enable_gpu() -> str:
    """Schaltet Cycles auf die Grafikkarte, falls eine nutzbar ist; gibt das Gerät zurück."""
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
    except (KeyError, AttributeError):
        return "CPU"
    for backend in ("OPTIX", "CUDA", "HIP", "ONEAPI", "METAL"):
        try:
            prefs.compute_device_type = backend
        except TypeError:
            continue
        prefs.get_devices()
        devices = [d for d in prefs.devices if d.type == backend]
        if devices:
            for d in prefs.devices:
                d.use = d.type == backend
            return backend
    prefs.compute_device_type = "NONE"
    return "CPU"


def apply_render_settings(doc, scene, percentage: int = 100, samples: int | None = None,
                          use_gpu: bool | None = True) -> None:
    """Auflösung, Engine, Samples und Dateiformat. ``use_gpu=None`` lässt das Gerät unverändert."""
    o = doc.output
    r = scene.render
    r.resolution_x, r.resolution_y = o.pixels
    r.resolution_percentage = percentage
    r.pixel_aspect_x = r.pixel_aspect_y = 1.0
    r.engine = "CYCLES" if o.engine == "cycles" else eevee_engine_id()

    if o.engine == "cycles":
        cycles = scene.cycles
        cycles.samples = samples or o.render_samples
        cycles.use_denoising = True
        if use_gpu is not None:
            cycles.device = "GPU" if use_gpu and enable_gpu() != "CPU" else "CPU"
    elif hasattr(scene, "eevee"):
        if hasattr(scene.eevee, "taa_render_samples"):
            scene.eevee.taa_render_samples = samples or o.render_samples

    # Für den Druck: neutrale Darstellung, Weiß bleibt Weiß.
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"

    img = r.image_settings
    if o.file == "tiff16":
        img.file_format = "TIFF"
        img.color_depth = "16"
        img.tiff_codec = "DEFLATE"
    else:
        img.file_format = "PNG"
        img.color_depth = "16" if o.file == "png16" else "8"
        img.compression = 15
    img.color_mode = "RGBA" if doc.background.mode == "transparent" else "RGB"
    r.dither_intensity = 1.0


def setup_scene(doc, scene=None, points: int | None = None, percentage: int = 100,
                samples: int | None = None, use_gpu: bool | None = True) -> bpy.types.Object:
    """Baut die komplette Szene aus einem Dokument."""
    scene = scene or bpy.context.scene
    obj = build_object(doc, scene, points=points)
    apply_material(doc, obj)
    center, radius = object_bounds(obj)
    co = np.empty(len(obj.data.vertices) * 3, dtype=np.float32)
    obj.data.vertices.foreach_get("co", co)
    z_min = float(co.reshape(-1, 3)[:, 2].min()) if len(co) else 0.0
    apply_lighting(doc, scene, center, radius)
    apply_floor(doc, scene, center, radius, z_min)
    apply_world(doc, scene)
    apply_camera(doc, scene, obj)
    apply_render_settings(doc, scene, percentage=percentage, samples=samples, use_gpu=use_gpu)
    for layer in scene.view_layers:
        layer.update()  # Matrizen für Viewport und Render aktualisieren
    return obj


# --------------------------------------------------------------------------- Export


def _write_preview_jpeg(image_path: Path, preview_path: Path, long_side: int = 1200) -> None:
    img = bpy.data.images.load(str(image_path), check_existing=False)
    try:
        w, h = img.size
        factor = long_side / max(w, h)
        if factor < 1:
            img.scale(max(1, round(w * factor)), max(1, round(h * factor)))
        img.filepath_raw = str(preview_path)
        img.file_format = "JPEG"
        img.save()
    finally:
        bpy.data.images.remove(img)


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
    scene.render.filepath = str(paths["image"])
    bpy.ops.render.render(write_still=True)

    spiro3d.save_document(doc, paths["params"])
    if paths["image"].suffix == ".png":
        spiro3d.embed_png_parameters(paths["image"], doc)
    if doc.output.preview_jpeg:
        _write_preview_jpeg(paths["image"], paths["preview"])
    else:
        paths.pop("preview")
    return paths
