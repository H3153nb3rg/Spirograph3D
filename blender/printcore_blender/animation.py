"""Gemeinsame Blender-Teile für Videos: Drehung von Figur oder Kamera, Video-Ausgabe.

Die Winkel je Bild berechnet der Generator-Kern (z. B. ``spiro3d.angle_table``);
hier werden sie als Schlüsselbilder gesetzt. Jedes Bild bekommt ein eigenes
Schlüsselbild mit linearer Überblendung, damit Blender genau die berechneten Werte
rendert und nichts selbst glättet.

Drehachse ist immer die senkrechte Achse (z) durch die Mitte der Figur.
"""

from __future__ import annotations

import math
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

FIT_ANGLES = 72  # Winkel, an denen der Bildausschnitt geprüft wird (alle 5 Grad bei 360)
FIT_POINTS = 20000  # höchstens so viele Ecken je Winkel


def rotate_z(points: np.ndarray, center: np.ndarray, angle_deg: float) -> np.ndarray:
    a = math.radians(angle_deg)
    c, s = math.cos(a), math.sin(a)
    rel = points - center
    out = rel.copy()
    out[:, 0] = c * rel[:, 0] - s * rel[:, 1]
    out[:, 1] = s * rel[:, 0] + c * rel[:, 1]
    return out + center


def object_points(obj: bpy.types.Object) -> np.ndarray:
    """Ecken des Netzes von ``obj`` als (n, 3)-Feld."""
    n = len(obj.data.vertices)
    co = np.empty(n * 3, dtype=np.float32)
    obj.data.vertices.foreach_get("co", co)
    return co.reshape(-1, 3).astype(float)


def orbit_fit_points(points, center: np.ndarray, angles_deg) -> np.ndarray:
    """Ecken der Figur in allen Lagen, die die Drehung durchläuft (für den Bildausschnitt).

    ``points`` sind Ecken (n, 3) oder ein Objekt. Dreht sich die Figur um +a, sieht die
    feste Kamera dasselbe wie eine Kamera, die sich um -a dreht; deshalb reicht in beiden
    Fällen ein Satz gedrehter Ecken.
    """
    co = object_points(points) if isinstance(points, bpy.types.Object) else np.asarray(points, float)
    if len(co) > FIT_POINTS:
        co = co[np.linspace(0, len(co) - 1, FIT_POINTS).astype(int)]
    angles = np.asarray(angles_deg, dtype=float)
    lo, hi = float(angles.min()), float(angles.max())
    if hi - lo >= 360:
        samples = np.linspace(0, 360, FIT_ANGLES, endpoint=False)
    else:
        steps = max(2, int(math.ceil((hi - lo) / 5)) + 1)
        samples = np.linspace(lo, hi, steps)
    return np.vstack([rotate_z(co, center, a) for a in samples])


def clear_animation(*objects) -> None:
    for obj in objects:
        if obj is not None and obj.animation_data is not None:
            obj.animation_data_clear()


def _linear(obj) -> None:
    ad = obj.animation_data
    if ad is None or ad.action is None:
        return
    fcurves = getattr(ad.action, "fcurves", None)
    if fcurves is None:  # Blender 5: Kanäle liegen in Ebenen/Streifen
        fcurves = []
        for layer in getattr(ad.action, "layers", []):
            for strip in layer.strips:
                for bag in getattr(strip, "channelbags", []):
                    fcurves.extend(bag.fcurves)
    for fc in fcurves:
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"


def keyframe_object_orbit(obj: bpy.types.Object, center: np.ndarray, angles_deg) -> None:
    """Dreht ``obj`` (ohne eigene Drehung, Ursprung beliebig) um z durch ``center``."""
    clear_animation(obj)
    obj.rotation_mode = "XYZ"
    c = Vector(center.tolist())
    base = Vector(obj.location)
    for frame, angle in enumerate(angles_deg, start=1):
        a = math.radians(float(angle))
        rot = Matrix.Rotation(a, 3, "Z")
        obj.rotation_euler = (0.0, 0.0, a)
        obj.location = c + rot @ (base - c)
        obj.keyframe_insert("rotation_euler", frame=frame)
        obj.keyframe_insert("location", frame=frame)
    _linear(obj)


def keyframe_camera_orbit(cam: bpy.types.Object, center: np.ndarray, angles_deg) -> None:
    """Fährt die Kamera auf einem Kreis um z durch ``center``; Blick und Rollen bleiben."""
    clear_animation(cam)
    cam.rotation_mode = "QUATERNION"
    c = Vector(center.tolist())
    base_loc = Vector(cam.location)
    base_rot = Quaternion(cam.rotation_quaternion)
    previous = None
    for frame, angle in enumerate(angles_deg, start=1):
        a = math.radians(float(angle))
        qz = Quaternion((0.0, 0.0, 1.0), a)
        q = qz @ base_rot
        if previous is not None and previous.dot(q) < 0:
            q.negate()  # kürzester Weg zwischen den Schlüsselbildern
        previous = q
        cam.location = c + qz @ (base_loc - c)
        cam.rotation_quaternion = q
        cam.keyframe_insert("location", frame=frame)
        cam.keyframe_insert("rotation_quaternion", frame=frame)
    _linear(cam)


# --------------------------------------------------------------------------- Ausgabe

QUALITY = {"high": "HIGH", "perceptually_lossless": "PERC_LOSSLESS", "medium": "MEDIUM"}


def apply_video_settings(scene, frames: int, fps: int, file: str, quality: str,
                         frame_end: int | None = None) -> None:
    """Bildbereich, Bildrate und Ausgabeformat: MP4 (H.264) oder PNG-Einzelbilder."""
    scene.frame_start = 1
    scene.frame_end = min(frames, frame_end) if frame_end else frames
    scene.render.fps = fps
    scene.render.fps_base = 1.0
    img = scene.render.image_settings
    if file == "mp4":
        if hasattr(img, "media_type"):  # ab Blender 5
            img.media_type = "VIDEO"
        img.file_format = "FFMPEG"
        ff = scene.render.ffmpeg
        ff.format = "MPEG4"
        ff.codec = "H264"
        ff.constant_rate_factor = QUALITY[quality]
        try:
            ff.ffmpeg_preset = "GOOD"
        except TypeError:
            pass
        ff.audio_codec = "NONE"
        img.color_mode = "RGB"
    else:
        if hasattr(img, "media_type"):
            img.media_type = "IMAGE"
        img.file_format = "PNG"
        img.color_depth = "8"
        img.color_mode = "RGB"


def render_animation(scene, target: Path, file: str) -> Path:
    """Rendert alle Bilder. MP4: ``target`` ist die Videodatei. PNG: ``target`` ist ein
    Ordner, die Bilder heißen bild_0001.png usw. Gibt den Pfad zurück."""
    target = Path(target)
    if file == "mp4":
        target.parent.mkdir(parents=True, exist_ok=True)
        scene.render.filepath = str(target)
        scene.render.use_file_extension = False
    else:
        target.mkdir(parents=True, exist_ok=True)
        scene.render.filepath = str(target / "bild_")
        scene.render.use_file_extension = True
    bpy.ops.render.render(animation=True)
    return target
