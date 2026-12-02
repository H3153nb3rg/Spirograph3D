"""Szenenteile, die alle Generatoren gleich aufbauen: Licht, Boden, Welt, Kamera, Render.

Jeder Generator (Spiro3D, Voronoi3D) baut seine Objekte selbst und ruft für
den Rest diese Funktionen auf. Die Namen der angelegten Objekte beginnen mit dem
Präfix des Generators, z. B. ``Spiro3D Kamera``; so können mehrere Generatoren in
derselben Blender-Datei nebeneinander liegen.

Die Funktionen lesen nur die gemeinsamen Abschnitte des Dokuments
(``lighting``, ``camera``, ``background``, ``output``).
"""

from __future__ import annotations

import math
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

# Grundenergie des Hauptlichts in Watt für ein Objekt mit Radius 1.
KEY_BASE_WATT = 600.0


class Names:
    """Namen der Objekte, die ein Generator mit Präfix ``prefix`` anlegt."""

    def __init__(self, prefix: str):
        self.prefix = prefix
        self.collection = prefix
        self.camera = f"{prefix} Kamera"
        self.key = f"{prefix} Hauptlicht"
        self.fill = f"{prefix} Fülllicht"
        self.floor = f"{prefix} Boden"
        self.world = f"{prefix} Welt"


# --------------------------------------------------------------------------- Hilfen


def srgb_to_linear(hex_color: str) -> tuple[float, float, float, float]:
    """'#rrggbb' -> lineare RGBA-Werte, wie Blender-Shader sie erwarten."""
    rgb = [int(hex_color[i:i + 2], 16) / 255.0 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return (*lin, 1.0)


def eevee_engine_id() -> str:
    items = bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items.keys()
    return "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in items else "BLENDER_EEVEE"


def collection(scene: bpy.types.Scene, name: str) -> bpy.types.Collection:
    coll = bpy.data.collections.get(name)
    if coll is None:
        coll = bpy.data.collections.new(name)
    if coll.name not in scene.collection.children:
        scene.collection.children.link(coll)
    return coll


def get_object(scene, collection_name: str, name: str, data) -> bpy.types.Object:
    """Objekt ``name`` mit ``data`` anlegen oder wiederverwenden, in der Sammlung verlinkt."""
    obj = bpy.data.objects.get(name)
    if obj is not None and obj.data is not data and data is not None:
        obj.data = data
    if obj is None:
        obj = bpy.data.objects.new(name, data)
    coll = collection(scene, collection_name)
    if obj.name not in coll.objects:
        coll.objects.link(obj)
    return obj


def direction(azimuth_deg: float, elevation_deg: float) -> Vector:
    az, el = math.radians(azimuth_deg), math.radians(elevation_deg)
    return Vector((math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)))


def look_at(obj: bpy.types.Object, target: Vector, roll_deg: float = 0.0) -> None:
    dir_ = target - obj.location
    rot = dir_.to_track_quat("-Z", "Y")
    obj.rotation_mode = "QUATERNION"
    obj.rotation_quaternion = rot
    if roll_deg:
        from mathutils import Quaternion

        obj.rotation_quaternion = rot @ Quaternion((0, 0, 1), math.radians(roll_deg))


def socket(node, *names):
    for name in names:
        if name in node.inputs:
            return node.inputs[name]
    return None


def use_nodes(owner) -> None:
    # Ab Blender 5 sind Knoten immer aktiv; use_nodes ist dort veraltet.
    if bpy.app.version < (5, 0, 0) and hasattr(owner, "use_nodes"):
        owner.use_nodes = True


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


def points_bounds(co: np.ndarray) -> tuple[np.ndarray, float]:
    """Mittelpunkt und Radius der umschließenden Kugel einer Punktmenge."""
    if len(co) == 0:
        return np.zeros(3), 1.0
    center = (co.min(axis=0) + co.max(axis=0)) / 2
    radius = float(np.max(np.linalg.norm(co - center, axis=1)))
    return center, max(radius, 1e-6)


def object_z_min(obj: bpy.types.Object) -> float:
    co = np.empty(len(obj.data.vertices) * 3, dtype=np.float32)
    obj.data.vertices.foreach_get("co", co)
    return float(co.reshape(-1, 3)[:, 2].min()) if len(co) else 0.0


# --------------------------------------------------------------------------- Licht, Boden, Welt


def _light(scene, names: Names, name: str, kind: str = "AREA") -> bpy.types.Object:
    light = bpy.data.lights.get(name)
    if light is None or light.type != kind:
        if light is not None:
            light.name = name + " (alt)"  # Typwechsel: neuen Datenblock anlegen
        light = bpy.data.lights.new(name, kind)
    obj = get_object(scene, names.collection, name, light)
    # Leuchte selbst nicht im Bild zeigen, nur ihr Licht (Cycles).
    if hasattr(obj, "visible_camera"):
        obj.visible_camera = False
    return obj


def _area_light(scene, names: Names, name: str) -> bpy.types.Object:
    return _light(scene, names, name, "AREA")


def sun_strength(key_strength: float) -> float:
    """Sonnenstärke (W/m²): bei Stärke 1 wird eine weiße, matte Fläche, die senkrecht
    zum Licht steht, gerade weiß (Lambert: Strahldichte = Albedo · E / pi)."""
    return key_strength * math.pi


def apply_lighting(doc, scene, names: Names, center: np.ndarray, radius: float,
                   parallel: bool = False) -> None:
    """Haupt- und Fülllicht aus ``doc.lighting``.

    ``parallel=False``: Flächenleuchten im Abstand 5 r (Spiro3D, Objekt im Raum).
    ``parallel=True``: Sonnen mit parallelem Licht, gleich hell und gleiche Schattenlänge
    auf dem ganzen Blatt (Voronoi3D, flaches Bild). ``key_size`` bestimmt in beiden Fällen
    gleich die Weichheit: Winkeldurchmesser ``key_size / 5`` (Bogenmaß).
    """
    lt = doc.lighting
    target = Vector(center.tolist())
    distance = 5.0 * radius
    kind = "SUN" if parallel else "AREA"

    key = _light(scene, names, names.key, kind)
    key.location = target + direction(lt.key_azimuth_deg, lt.key_elevation_deg) * distance
    look_at(key, target)
    fill = _light(scene, names, names.fill, kind)
    fill.location = target + direction(lt.key_azimuth_deg + 150.0, 20.0) * distance
    look_at(fill, target)
    if parallel:
        key.data.angle = lt.key_size / 5.0
        key.data.energy = sun_strength(lt.key_strength)
        fill.data.angle = 2.0 * lt.key_size / 5.0
        fill.data.energy = lt.fill_strength * key.data.energy
    else:
        key.data.shape = "DISK"
        key.data.size = lt.key_size * radius
        key.data.energy = lt.key_strength * KEY_BASE_WATT * radius**2
        fill.data.shape = "DISK"
        fill.data.size = 2.0 * lt.key_size * radius
        fill.data.energy = lt.fill_strength * key.data.energy
    fill.hide_render = fill.hide_viewport = lt.fill_strength == 0


def apply_floor(doc, scene, names: Names, center: np.ndarray, radius: float,
                z_min: float) -> None:
    """Unsichtbarer Boden, der nur Schatten zeigt (Cycles-Schattenfänger)."""
    mesh = bpy.data.meshes.get(names.floor)
    if mesh is None:
        mesh = bpy.data.meshes.new(names.floor)
        s = 1.0
        mesh.from_pydata([(-s, -s, 0), (s, -s, 0), (s, s, 0), (-s, s, 0)], [], [(0, 1, 2, 3)])
    floor = get_object(scene, names.collection, names.floor, mesh)
    floor.location = (float(center[0]), float(center[1]), z_min - 0.02 * radius)
    floor.scale = (radius * 20, radius * 20, 1)
    floor.is_shadow_catcher = True
    floor.hide_render = floor.hide_viewport = not doc.lighting.shadow_catcher


def apply_world(doc, scene, names: Names) -> None:
    """Umgebungslicht für die Beleuchtung, Hintergrundfarbe nur für die Kamera."""
    world = bpy.data.worlds.get(names.world) or bpy.data.worlds.new(names.world)
    scene.world = world
    use_nodes(world)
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


def apply_camera(doc, scene, names: Names, obj: bpy.types.Object,
                 fit_points: np.ndarray | None = None) -> bpy.types.Object:
    """Kamera aus Blickrichtung; Ausschnitt so, dass das Objekt mit Rand ins Format passt.

    ``fit_points`` ersetzt beim Einpassen die Ecken des Objekts, z. B. alle Lagen einer
    drehenden oder sich verwandelnden Figur, damit der Ausschnitt für jedes Bild passt.
    """
    c = doc.camera
    cam_data = bpy.data.cameras.get(names.camera) or bpy.data.cameras.new(names.camera)
    cam = get_object(scene, names.collection, names.camera, cam_data)
    scene.camera = cam

    width_px, height_px = doc.output.pixels
    aspect_long = max(width_px, height_px) / min(width_px, height_px)
    if fit_points is None:
        center, radius = object_bounds(obj)
    else:
        center, radius = points_bounds(np.asarray(fit_points, dtype=float))
    target = Vector(center.tolist())
    view_dir = direction(c.azimuth_deg, c.elevation_deg)
    usable = 1.0 - 2.0 * c.margin

    cam_data.sensor_fit = "AUTO"
    cam_data.clip_start = radius * 0.01
    cam_data.clip_end = radius * 100

    if c.type == "orthographic":
        cam_data.type = "ORTHO"
        cam.location = target + view_dir * (radius * 10)
        look_at(cam, target, c.roll_deg)
        # Ecken in Kamerakoordinaten projizieren, um den Ausschnitt genau anzupassen.
        if fit_points is None:
            n = len(obj.data.vertices)
            co = np.empty(n * 3, dtype=np.float32)
            obj.data.vertices.foreach_get("co", co)
            co = co.reshape(-1, 3)
        else:
            co = np.asarray(fit_points, dtype=float)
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
        look_at(cam, target, c.roll_deg)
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
    if hasattr(img, "media_type"):  # ab Blender 5; nach einem Video wieder Einzelbild
        img.media_type = "IMAGE"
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


def render_still(scene, image_path: Path) -> None:
    """Rendert die Szene in voller eingestellter Größe nach ``image_path``."""
    scene.render.filepath = str(image_path)
    bpy.ops.render.render(write_still=True)


# --------------------------------------------------------------------------- Export


def write_preview_jpeg(image_path: Path, preview_path: Path, long_side: int = 1200) -> None:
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
