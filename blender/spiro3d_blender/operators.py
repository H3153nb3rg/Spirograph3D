"""Operatoren: Buttons der Oberfläche."""


import json
from pathlib import Path

import bpy
from bpy.props import StringProperty
from bpy_extras.io_utils import ExportHelper, ImportHelper

from . import live
from . import scene as spiro_scene
from .convert import document_to_settings, settings_to_document
from .core import spiro3d


def example_document():
    from .core import spiro3d as core

    return core.SpiroDocument(
        title="Rosette",
        geometry=core.EpicycleParams(
            circles=[
                core.Circle(1.0, 1),
                core.Circle(0.42, "-7/3", 0.3, (0.2, 0.0, 1.0)),
                core.Circle(0.15, 19, 1.1, (1.0, 0.0, 0.3), precession="1/5"),
            ]
        ),
    )


def load_into_settings(context, doc) -> None:
    with live.suspended():
        document_to_settings(doc, context.scene.spiro3d)
    live.refresh(context)


class SPIRO3D_OT_example(bpy.types.Operator):
    bl_idname = "spiro3d.example"
    bl_label = "Beispiel laden"
    bl_description = "Setzt alle Parameter auf die Beispiel-Rosette"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        load_into_settings(context, example_document())
        return {"FINISHED"}


class SPIRO3D_OT_refresh(bpy.types.Operator):
    bl_idname = "spiro3d.refresh"
    bl_label = "Vorschau aktualisieren"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        if not live.refresh(context, force=True):
            self.report({"ERROR"}, context.scene.spiro3d.last_error)
            return {"CANCELLED"}
        return {"FINISHED"}


class SPIRO3D_OT_circle_add(bpy.types.Operator):
    bl_idname = "spiro3d.circle_add"
    bl_label = "Kreis hinzufügen"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        s = context.scene.spiro3d
        with live.suspended():
            item = s.circles.add()
            item.radius, item.freq = 0.2, "5"
            s.active_circle = len(s.circles) - 1
        live.refresh(context)
        return {"FINISHED"}


class SPIRO3D_OT_circle_remove(bpy.types.Operator):
    bl_idname = "spiro3d.circle_remove"
    bl_label = "Kreis entfernen"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return len(context.scene.spiro3d.circles) > 1

    def execute(self, context):
        s = context.scene.spiro3d
        s.circles.remove(s.active_circle)
        s.active_circle = max(0, min(s.active_circle, len(s.circles) - 1))
        live.refresh(context)
        return {"FINISHED"}


class SPIRO3D_OT_ramp_add(bpy.types.Operator):
    bl_idname = "spiro3d.ramp_add"
    bl_label = "Verlauf hinzufügen"
    bl_description = ("Ein Wert eines Kreises wandert mit der Höhe; Start ist der "
                      "aktuelle Wert des Kreises")
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        s = context.scene.spiro3d
        used = {(r.circle, r.value) for r in s.ramps}
        free = [(i, v) for i in range(1, len(s.circles) + 1) for v in ("radius", "phase")
                if (i, v) not in used]
        if not free:
            self.report({"WARNING"}, "Jeder Kreiswert hat schon einen Verlauf")
            return {"CANCELLED"}
        # Bevorzugt den aktiven Kreis
        active = s.active_circle + 1
        circle, value = next((f for f in free if f[0] == active), free[0])
        with live.suspended():
            item = s.ramps.add()
            item.circle, item.value = circle, value
            c = s.circles[circle - 1]
            current = c.radius if value == "radius" else c.phase
            item.start = current
            item.end = current * 0.5 if value == "radius" else current + 1.0
            s.active_ramp = len(s.ramps) - 1
        live.refresh(context)
        return {"FINISHED"}


class SPIRO3D_OT_ramp_remove(bpy.types.Operator):
    bl_idname = "spiro3d.ramp_remove"
    bl_label = "Verlauf entfernen"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return len(context.scene.spiro3d.ramps) > 0

    def execute(self, context):
        s = context.scene.spiro3d
        s.ramps.remove(s.active_ramp)
        s.active_ramp = max(0, min(s.active_ramp, len(s.ramps) - 1))
        live.refresh(context)
        return {"FINISHED"}


class SPIRO3D_OT_load(bpy.types.Operator, ImportHelper):
    bl_idname = "spiro3d.load"
    bl_label = "Parameter laden"
    bl_description = "Lädt eine Parameterdatei (.json) oder die Parameter aus PNG, TIFF, SVG oder PDF"
    bl_options = {"REGISTER", "UNDO"}

    filter_glob: StringProperty(default="*.json;*.png;*.tif;*.tiff;*.svg;*.pdf", options={"HIDDEN"})

    def execute(self, context):
        try:
            doc = spiro3d.load_document(self.filepath)
        except (spiro3d.ParameterError, OSError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        load_into_settings(context, doc)
        self.report({"INFO"}, f"Geladen: {Path(self.filepath).name}")
        return {"FINISHED"}


class SPIRO3D_OT_save(bpy.types.Operator, ExportHelper):
    bl_idname = "spiro3d.save"
    bl_label = "Parameter speichern"
    bl_description = "Speichert alle Parameter als JSON (mit Zeitstempel und Programmstand)"

    filename_ext = ".json"
    filter_glob: StringProperty(default="*.json", options={"HIDDEN"})

    def execute(self, context):
        try:
            doc = settings_to_document(context.scene.spiro3d)
        except (spiro3d.ParameterError, ValueError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        spiro3d.save_document(spiro3d.stamp(doc), self.filepath)
        self.report({"INFO"}, f"Gespeichert: {Path(self.filepath).name}")
        return {"FINISHED"}


class SPIRO3D_OT_export(bpy.types.Operator):
    bl_idname = "spiro3d.export"
    bl_label = "Druckbild rendern und speichern"
    bl_description = (
        "Rendert in voller Druckgröße und schreibt Bild, Parameterdatei und Vorschau. "
        "Blender ist während des Renderns blockiert"
    )

    def execute(self, context):
        s = context.scene.spiro3d
        try:
            doc = settings_to_document(s)
        except (spiro3d.ParameterError, ValueError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        directory = Path(bpy.path.abspath(s.export_dir or "//spiro3d_export"))
        paths = spiro_scene.export_document(doc, directory, context.scene)
        # Danach wieder die leichte Vorschau zeigen.
        live.refresh(context, force=True)
        self.report({"INFO"}, f"Exportiert: {paths['image']}")
        return {"FINISHED"}


class SPIRO3D_OT_export_vector(bpy.types.Operator):
    bl_idname = "spiro3d.export_vector"
    bl_label = "Vektor exportieren"
    bl_description = "Schreibt die Linie als SVG und/oder PDF mit eingebetteten Parametern und das JSON"

    def execute(self, context):
        s = context.scene.spiro3d
        try:
            doc = settings_to_document(s)
        except (spiro3d.ParameterError, ValueError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        directory = Path(bpy.path.abspath(s.export_dir or "//spiro3d_export"))
        written = export_vector_files(doc, directory, s.vector_format)
        self.report({"INFO"}, "Exportiert: " + ", ".join(p.name for p in written))
        return {"FINISHED"}


def export_vector_files(doc, directory, fmt: str = "both") -> list:
    """SVG/PDF und JSON mit gemeinsamem Dateinamen in ``directory``."""
    doc = spiro3d.stamp(doc)
    paths = spiro3d.export_paths(doc, directory)
    drawing = spiro3d.build_drawing(doc)
    kinds = ("svg", "pdf") if fmt == "both" else (fmt,)
    written = [spiro3d.write_vector(doc, paths[k], drawing=drawing) for k in kinds]
    written.append(spiro3d.save_document(doc, paths["params"]))
    return written


class SPIRO3D_OT_animation_preview(bpy.types.Operator):
    bl_idname = "spiro3d.animation_preview"
    bl_label = "Animation vorbereiten"
    bl_description = (
        "Baut die Animation mit den Vorschau-Punkten in die Zeitleiste; mit Leertaste "
        "abspielen. Jede Änderung an einem Regler kehrt zum Standbild zurück"
    )
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        s = context.scene.spiro3d
        try:
            doc = settings_to_document(s)
        except (spiro3d.ParameterError, ValueError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        with live.suspended():
            spiro_scene.setup_animation(doc, context.scene, points=s.preview_points,
                                        percentage=s.preview_percent, use_gpu=None)
        self.report({"INFO"}, f"{doc.animation.frames} Bilder bereit")
        return {"FINISHED"}


class SPIRO3D_OT_morph_target_current(bpy.types.Operator):
    bl_idname = "spiro3d.morph_target_current"
    bl_label = "Aktuelle Form als Ziel"
    bl_description = (
        "Merkt sich die jetzige Geometrie als Zielfigur. Danach die Regler auf die "
        "Startfigur stellen (oder Tauschen)"
    )
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        s = context.scene.spiro3d
        try:
            doc = settings_to_document(s)
        except (spiro3d.ParameterError, ValueError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        s.anim_morph_to = json.dumps(doc.geometry.to_dict())
        s.anim_morph = True
        self.report({"INFO"}, "Zielfigur gemerkt")
        return {"FINISHED"}


class SPIRO3D_OT_morph_target_load(bpy.types.Operator, ImportHelper):
    bl_idname = "spiro3d.morph_target_load"
    bl_label = "Zielfigur laden"
    bl_description = "Nimmt die Geometrie aus einer Parameterdatei (JSON, PNG, TIFF, SVG, PDF) als Ziel"
    bl_options = {"REGISTER", "UNDO"}

    filter_glob: StringProperty(default="*.json;*.png;*.tif;*.tiff;*.svg;*.pdf",
                                options={"HIDDEN"})

    def execute(self, context):
        try:
            doc = spiro3d.load_document(self.filepath)
        except (spiro3d.ParameterError, OSError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        s = context.scene.spiro3d
        s.anim_morph_to = json.dumps(doc.geometry.to_dict())
        s.anim_morph = True
        self.report({"INFO"}, f"Zielfigur aus {Path(self.filepath).name}")
        return {"FINISHED"}


class SPIRO3D_OT_morph_swap(bpy.types.Operator):
    bl_idname = "spiro3d.morph_swap"
    bl_label = "Start und Ziel tauschen"
    bl_description = "Die Zielfigur wird zur angezeigten Figur und umgekehrt"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        s = context.scene.spiro3d
        try:
            doc = settings_to_document(s)
            target = doc.animation.morph_geometry()
        except (spiro3d.ParameterError, ValueError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        if target is None:
            self.report({"ERROR"}, "Noch keine Zielfigur")
            return {"CANCELLED"}
        doc.animation.morph_to = doc.geometry.to_dict()
        doc.geometry = target
        load_into_settings(context, doc)
        return {"FINISHED"}


class SPIRO3D_OT_export_video(bpy.types.Operator):
    bl_idname = "spiro3d.export_video"
    bl_label = "Video rendern und speichern"
    bl_description = (
        "Rendert alle Bilder in voller Videogröße und schreibt MP4 oder PNG-Bilder und die "
        "Parameterdatei. Blender ist währenddessen blockiert; lange Videos besser mit "
        "scripts/render.py --video ohne Oberfläche rendern"
    )

    def execute(self, context):
        s = context.scene.spiro3d
        try:
            doc = settings_to_document(s)
        except (spiro3d.ParameterError, ValueError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        directory = Path(bpy.path.abspath(s.export_dir or "//spiro3d_export"))
        with live.suspended():
            paths = spiro_scene.export_video(doc, directory, context.scene)
        self.report({"INFO"}, "Exportiert: " + ", ".join(p.name for p in paths.values()))
        return {"FINISHED"}


CLASSES = (
    SPIRO3D_OT_example,
    SPIRO3D_OT_refresh,
    SPIRO3D_OT_circle_add,
    SPIRO3D_OT_circle_remove,
    SPIRO3D_OT_ramp_add,
    SPIRO3D_OT_ramp_remove,
    SPIRO3D_OT_load,
    SPIRO3D_OT_save,
    SPIRO3D_OT_export,
    SPIRO3D_OT_export_vector,
    SPIRO3D_OT_animation_preview,
    SPIRO3D_OT_morph_target_current,
    SPIRO3D_OT_morph_target_load,
    SPIRO3D_OT_morph_swap,
    SPIRO3D_OT_export_video,
)


def register() -> None:
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister() -> None:
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
