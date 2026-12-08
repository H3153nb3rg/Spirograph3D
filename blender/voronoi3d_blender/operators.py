"""Operatoren: Buttons der Oberfläche."""

import random
from pathlib import Path

import bpy
from bpy.props import EnumProperty, StringProperty
from bpy_extras.io_utils import ExportHelper, ImportHelper

from . import live
from . import scene as voronoi_scene
from .convert import document_to_settings, layer_to_item, settings_to_document
from .core import voronoi3d

ERRORS = (voronoi3d.ParameterError, ValueError)


def example_document():
    """Sieben Ebenen auf A2 hochkant, wie ``python -m voronoi3d new``."""
    return voronoi3d.VoronoiDocument(title="Ozean", seed=4711)


def load_into_settings(context, doc) -> None:
    with live.suspended():
        document_to_settings(doc, context.scene.voronoi3d)
    live.refresh(context)


def _export_dir(s) -> Path:
    return Path(bpy.path.abspath(s.export_dir or "//voronoi3d_export"))


class VORONOI3D_OT_example(bpy.types.Operator):
    bl_idname = "voronoi3d.example"
    bl_label = "Beispiel laden"
    bl_description = "Setzt alle Parameter auf das Beispiel „Ozean“"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        load_into_settings(context, example_document())
        return {"FINISHED"}


class VORONOI3D_OT_refresh(bpy.types.Operator):
    bl_idname = "voronoi3d.refresh"
    bl_label = "Vorschau aktualisieren"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        voronoi_scene.clear_cache()
        if not live.refresh(context, force=True):
            self.report({"ERROR"}, context.scene.voronoi3d.last_error)
            return {"CANCELLED"}
        return {"FINISHED"}


class VORONOI3D_OT_new_seed(bpy.types.Operator):
    bl_idname = "voronoi3d.new_seed"
    bl_label = "Neuer Zufall"
    bl_description = "Neuer Seed: andere Zellen, gleiche Einstellungen"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        context.scene.voronoi3d.seed = random.randrange(100000)
        return {"FINISHED"}


class VORONOI3D_OT_layer_add(bpy.types.Operator):
    bl_idname = "voronoi3d.layer_add"
    bl_label = "Ebene hinzufügen"
    bl_description = "Kopie der aktiven Ebene darüber einfügen"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return len(context.scene.voronoi3d.layers) < voronoi3d.params.MAX_LAYERS

    def execute(self, context):
        s = context.scene.voronoi3d
        with live.suspended():
            try:
                source = settings_to_document(s).layers[s.active_layer]
            except (*ERRORS, IndexError):
                source = voronoi3d.LayerParams()
            source.name = f"Ebene {len(s.layers)}"
            source.solid = False
            layer_to_item(source, s.layers.add())
            target = min(s.active_layer + 1, len(s.layers) - 1)
            s.layers.move(len(s.layers) - 1, target)
            s.active_layer = target
        live.refresh(context)
        return {"FINISHED"}


class VORONOI3D_OT_layer_remove(bpy.types.Operator):
    bl_idname = "voronoi3d.layer_remove"
    bl_label = "Ebene entfernen"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return len(context.scene.voronoi3d.layers) > 1

    def execute(self, context):
        s = context.scene.voronoi3d
        s.layers.remove(s.active_layer)
        s.active_layer = max(0, min(s.active_layer, len(s.layers) - 1))
        live.refresh(context)
        return {"FINISHED"}


class VORONOI3D_OT_layer_move(bpy.types.Operator):
    bl_idname = "voronoi3d.layer_move"
    bl_label = "Ebene verschieben"
    bl_options = {"REGISTER", "UNDO"}

    direction: EnumProperty(items=[("UP", "Nach oben", ""), ("DOWN", "Nach unten", "")])

    def execute(self, context):
        s = context.scene.voronoi3d
        # In der Liste steht die oberste Ebene oben, im Dokument hinten.
        target = s.active_layer + (1 if self.direction == "UP" else -1)
        if not 0 <= target < len(s.layers):
            return {"CANCELLED"}
        s.layers.move(s.active_layer, target)
        s.active_layer = target
        live.refresh(context)
        return {"FINISHED"}


class VORONOI3D_OT_load(bpy.types.Operator, ImportHelper):
    bl_idname = "voronoi3d.load"
    bl_label = "Parameter laden"
    bl_description = "Lädt eine Parameterdatei (.json) oder die Parameter aus PNG, TIFF, SVG oder PDF"
    bl_options = {"REGISTER", "UNDO"}

    filter_glob: StringProperty(default="*.json;*.png;*.tif;*.tiff;*.svg;*.pdf",
                                options={"HIDDEN"})

    def execute(self, context):
        try:
            doc = voronoi3d.load_document(self.filepath)
        except (voronoi3d.ParameterError, OSError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        load_into_settings(context, doc)
        self.report({"INFO"}, f"Geladen: {Path(self.filepath).name}")
        return {"FINISHED"}


class VORONOI3D_OT_save(bpy.types.Operator, ExportHelper):
    bl_idname = "voronoi3d.save"
    bl_label = "Parameter speichern"
    bl_description = "Speichert alle Parameter als JSON (mit Zeitstempel und Programmstand)"

    filename_ext = ".json"
    filter_glob: StringProperty(default="*.json", options={"HIDDEN"})

    def execute(self, context):
        try:
            doc = settings_to_document(context.scene.voronoi3d)
        except ERRORS as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        voronoi3d.save_document(voronoi3d.stamp(doc), self.filepath)
        self.report({"INFO"}, f"Gespeichert: {Path(self.filepath).name}")
        return {"FINISHED"}


class VORONOI3D_OT_export(bpy.types.Operator):
    bl_idname = "voronoi3d.export"
    bl_label = "Druckbild rendern und speichern"
    bl_description = (
        "Rendert in voller Druckgröße und schreibt Bild, Parameterdatei und Vorschau. "
        "Blender ist während des Renderns blockiert"
    )

    def execute(self, context):
        s = context.scene.voronoi3d
        try:
            doc = settings_to_document(s)
        except ERRORS as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        try:
            paths = voronoi_scene.export_document(doc, _export_dir(s), context.scene)
        except ERRORS as exc:  # z. B. Dichtebild nicht gefunden
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        live.refresh(context, force=True)  # wieder die Vorschau-Auflösung
        self.report({"INFO"}, f"Exportiert: {paths['image']}")
        return {"FINISHED"}


class VORONOI3D_OT_export_vector(bpy.types.Operator):
    bl_idname = "voronoi3d.export_vector"
    bl_label = "Vektor exportieren"
    bl_description = "Schreibt die Ebenen als SVG und/oder PDF mit eingebetteten Parametern und das JSON"

    def execute(self, context):
        s = context.scene.voronoi3d
        try:
            doc = settings_to_document(s)
        except ERRORS as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        try:
            written = voronoi_scene.export_vector_files(doc, _export_dir(s), s.vector_format)
        except ERRORS as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        self.report({"INFO"}, "Exportiert: " + ", ".join(p.name for p in written))
        return {"FINISHED"}


class VORONOI3D_OT_animation_preview(bpy.types.Operator):
    bl_idname = "voronoi3d.animation_preview"
    bl_label = "Animation vorbereiten"
    bl_description = (
        "Legt das Video in die Zeitleiste; mit Leertaste abspielen (jedes Bild wird neu "
        "berechnet, also langsam). Jede Änderung an einem Regler kehrt zum Standbild zurück"
    )
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        s = context.scene.voronoi3d
        try:
            doc = settings_to_document(s)
            with live.suspended():
                voronoi_scene.setup_animation(doc, context.scene, percentage=s.preview_percent,
                                              use_gpu=None)
        except ERRORS as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        self.report({"INFO"}, f"{doc.animation.frames} Bilder bereit")
        return {"FINISHED"}


class VORONOI3D_OT_export_video(bpy.types.Operator):
    bl_idname = "voronoi3d.export_video"
    bl_label = "Video rendern und speichern"
    bl_description = (
        "Rendert alle Bilder in voller Videogröße und schreibt MP4 oder PNG-Bilder und die "
        "Parameterdatei. Blender ist währenddessen blockiert; lange Videos besser mit "
        "scripts/render.py --video ohne Oberfläche rendern"
    )

    def execute(self, context):
        s = context.scene.voronoi3d
        try:
            doc = settings_to_document(s)
            with live.suspended():
                paths = voronoi_scene.export_video(doc, _export_dir(s), context.scene)
        except ERRORS as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        self.report({"INFO"}, "Exportiert: " + ", ".join(p.name for p in paths.values()))
        return {"FINISHED"}


CLASSES = (
    VORONOI3D_OT_example,
    VORONOI3D_OT_refresh,
    VORONOI3D_OT_new_seed,
    VORONOI3D_OT_layer_add,
    VORONOI3D_OT_layer_remove,
    VORONOI3D_OT_layer_move,
    VORONOI3D_OT_load,
    VORONOI3D_OT_save,
    VORONOI3D_OT_export,
    VORONOI3D_OT_export_vector,
    VORONOI3D_OT_animation_preview,
    VORONOI3D_OT_export_video,
)


def register() -> None:
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister() -> None:
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
