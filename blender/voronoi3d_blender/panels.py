"""Panels in der Seitenleiste des 3D-Viewports (Taste N, Reiter „Voronoi3D“)."""

import bpy


class _Base:
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Voronoi3D"


class VORONOI3D_UL_layers(bpy.types.UIList):
    """Ebenenliste wie im Stapel: oberste Ebene oben."""

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        row = layout.row(align=True)
        row.prop(item, "color", text="")
        row.label(text=f"{index + 1}")
        row.prop(item, "name", text="", emboss=False)
        if item.solid:
            row.label(text="", icon="MESH_PLANE")
        else:
            row.label(text=f"{item.web_mm:.1f} mm")

    def filter_items(self, context, data, propname):
        n = len(getattr(data, propname))
        return [], [n - 1 - i for i in range(n)]


class VORONOI3D_PT_main(_Base, bpy.types.Panel):
    bl_label = "Voronoi3D"

    def draw(self, context):
        s = context.scene.voronoi3d
        col = self.layout.column()
        col.prop(s, "title")
        row = col.row(align=True)
        row.prop(s, "seed")
        row.operator("voronoi3d.new_seed", text="", icon="FILE_REFRESH")
        row = col.row(align=True)
        row.prop(s, "live_preview", toggle=True, icon="HIDE_OFF")
        row.operator("voronoi3d.refresh", text="", icon="FILE_REFRESH")
        if s.info:
            col.label(text=s.info, icon="INFO")
        if s.last_error:
            box = col.box()
            box.alert = True
            box.label(text=s.last_error, icon="ERROR")
        row = col.row(align=True)
        row.operator("voronoi3d.load", icon="FILE_FOLDER")
        row.operator("voronoi3d.save", icon="FILE_TICK")
        col.operator("voronoi3d.example", icon="LOOP_BACK")


class VORONOI3D_PT_cells(_Base, bpy.types.Panel):
    bl_label = "Punkte und Zellen"
    bl_parent_id = "VORONOI3D_PT_main"

    def draw(self, context):
        s = context.scene.voronoi3d
        col = self.layout.column()
        col.prop(s, "distribution")
        col.prop(s, "min_distance_mm")
        col.prop(s, "relax")
        col.separator()
        col.prop(s, "margin_mm")
        col.prop(s, "edge_holes")
        col.prop(s, "min_hole_area_mm2")
        col.prop(s, "segment_mm")


class VORONOI3D_PT_density(_Base, bpy.types.Panel):
    bl_label = "Dichte"
    bl_parent_id = "VORONOI3D_PT_main"

    def draw(self, context):
        s = context.scene.voronoi3d
        col = self.layout.column()
        col.prop(s, "density_mode")
        mode = s.density_mode
        if mode == "none":
            return
        if mode == "image":
            col.prop(s, "density_image")
        elif mode == "radial":
            col.prop(s, "density_center")
            col.prop(s, "density_radius")
        elif mode == "linear":
            col.prop(s, "density_angle_deg")
        elif mode == "noise":
            col.prop(s, "density_scale_mm")
            col.prop(s, "density_octaves")
        elif mode == "spots":
            col.prop(s, "density_spots")
            col.prop(s, "density_spot_size_mm")
        elif mode == "waves":
            col.prop(s, "density_scale_mm", text="Wellenabstand mm")
            col.prop(s, "density_angle_deg")
        col.separator()
        col.prop(s, "density_range")
        col.prop(s, "density_gamma")
        col.prop(s, "density_invert")


class VORONOI3D_PT_layers(_Base, bpy.types.Panel):
    bl_label = "Ebenen"
    bl_parent_id = "VORONOI3D_PT_main"

    def draw(self, context):
        s = context.scene.voronoi3d
        layout = self.layout
        col = layout.column(align=True)
        col.prop(s, "spacing_mm")
        col.prop(s, "thickness_mm")
        col.prop(s, "bevel_mm")

        row = layout.row()
        row.template_list("VORONOI3D_UL_layers", "", s, "layers", s, "active_layer", rows=6)
        side = row.column(align=True)
        side.operator("voronoi3d.layer_add", text="", icon="ADD")
        side.operator("voronoi3d.layer_remove", text="", icon="REMOVE")
        side.separator()
        side.operator("voronoi3d.layer_move", text="", icon="TRIA_UP").direction = "UP"
        side.operator("voronoi3d.layer_move", text="", icon="TRIA_DOWN").direction = "DOWN"

        if not 0 <= s.active_layer < len(s.layers):
            return
        item = s.layers[s.active_layer]
        box = layout.box()
        col = box.column()
        col.prop(item, "name")
        col.prop(item, "solid")
        if not item.solid:
            col.prop(item, "cells")
            if item.cells != "base":
                col.prop(item, "point_scale")
            col.prop(item, "hole_share")
            if item.cells == "base":
                col.prop(item, "hole_choice")
            if item.cells != "split":
                col.prop(item, "shift_mm")
            col.prop(item, "web_mm")
            col.prop(item, "corner_radius_mm")
        col.separator()
        col.prop(item, "color")
        col.prop(item, "material")
        col.prop(item, "roughness")
        col.prop(item, "metallic")
        col.prop(item, "subsurface")


class VORONOI3D_PT_lighting(_Base, bpy.types.Panel):
    bl_label = "Licht"
    bl_parent_id = "VORONOI3D_PT_main"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        s = context.scene.voronoi3d
        col = self.layout.column()
        col.label(text="Hauptlicht (parallel)")
        col.prop(s, "key_azimuth_deg")
        col.prop(s, "key_elevation_deg")
        col.prop(s, "key_size")
        col.prop(s, "key_strength")
        col.separator()
        col.prop(s, "fill_strength")
        col.prop(s, "ambient_strength")
        col.prop(s, "shadow_catcher")


class VORONOI3D_PT_camera(_Base, bpy.types.Panel):
    bl_label = "Kamera und Hintergrund"
    bl_parent_id = "VORONOI3D_PT_main"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        s = context.scene.voronoi3d
        col = self.layout.column()
        col.prop(s, "camera_type")
        col.prop(s, "azimuth_deg")
        col.prop(s, "elevation_deg")
        col.prop(s, "roll_deg")
        if s.camera_type == "perspective":
            col.prop(s, "focal_length_mm")
        col.prop(s, "margin")
        col.separator()
        col.prop(s, "background_mode")
        if s.background_mode == "color":
            col.prop(s, "background_color")


class VORONOI3D_PT_output(_Base, bpy.types.Panel):
    bl_label = "Ausgabe"
    bl_parent_id = "VORONOI3D_PT_main"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        s = context.scene.voronoi3d
        col = self.layout.column()
        col.prop(s, "paper")
        if s.paper == "custom":
            col.prop(s, "width_mm")
            col.prop(s, "height_mm")
        col.prop(s, "orientation")
        col.prop(s, "dpi")
        r = context.scene.render
        col.label(text=f"{r.resolution_x} × {r.resolution_y} px", icon="IMAGE_DATA")
        col.prop(s, "file")
        col.prop(s, "engine")
        col.prop(s, "render_samples")
        col.prop(s, "preview_percent")
        col.prop(s, "preview_jpeg")
        col.separator()
        col.prop(s, "export_dir")
        col.operator("voronoi3d.export", icon="RENDER_STILL")


class VORONOI3D_PT_vector(_Base, bpy.types.Panel):
    bl_label = "Vektor (SVG/PDF)"
    bl_parent_id = "VORONOI3D_PT_main"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        s = context.scene.voronoi3d
        col = self.layout.column()
        col.label(text="Draufsicht der Ebenen, Seite aus Ausgabe")
        col.prop(s, "vector_style")
        if s.vector_style == "cut":
            col.prop(s, "vector_stroke_mm")
        col.prop(s, "vector_one_file_per_layer")
        col.separator()
        col.prop(s, "vector_format")
        col.prop(s, "export_dir")
        col.operator("voronoi3d.export_vector", icon="CURVE_BEZCURVE")


class VORONOI3D_PT_animation(_Base, bpy.types.Panel):
    bl_label = "Animation (Video)"
    bl_parent_id = "VORONOI3D_PT_main"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        s = context.scene.voronoi3d
        col = self.layout.column()
        row = col.row(align=True)
        row.prop(s, "anim_width_px")
        row.prop(s, "anim_height_px")
        col.prop(s, "anim_fps")
        col.prop(s, "anim_duration_s")
        frames = max(1, round(s.anim_duration_s * s.anim_fps))
        col.label(text=f"{frames} Bilder, Schleife", icon="SEQUENCE")
        col.separator()
        col.label(text="Position")
        col.prop(s, "anim_drift_mm")
        col.prop(s, "anim_drift_scale_mm")
        col.prop(s, "anim_drift_cycles")
        col.separator()
        col.label(text="Anzahl (Dichte bewegt sich)")
        if s.density_mode == "none":
            col.label(text="Braucht eine Dichte (oben)", icon="INFO")
        col.prop(s, "anim_density_move")
        col.prop(s, "anim_density_cycles")
        col.separator()
        col.label(text="Größe")
        col.prop(s, "anim_fade")
        col.prop(s, "anim_breathe")
        if s.anim_breathe > 0:
            col.prop(s, "anim_breathe_cycles")
        col.separator()
        col.prop(s, "anim_engine")
        col.prop(s, "anim_render_samples")
        col.prop(s, "anim_file")
        if s.anim_file == "mp4":
            col.prop(s, "anim_quality")
        col.separator()
        col.operator("voronoi3d.animation_preview", icon="PLAY")
        col.prop(s, "export_dir")
        col.operator("voronoi3d.export_video", icon="RENDER_ANIMATION")


CLASSES = (
    VORONOI3D_UL_layers,
    VORONOI3D_PT_main,
    VORONOI3D_PT_cells,
    VORONOI3D_PT_density,
    VORONOI3D_PT_layers,
    VORONOI3D_PT_lighting,
    VORONOI3D_PT_camera,
    VORONOI3D_PT_output,
    VORONOI3D_PT_vector,
    VORONOI3D_PT_animation,
)


def register() -> None:
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister() -> None:
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
