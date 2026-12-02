"""Panels in der Seitenleiste des 3D-Viewports (Taste N, Reiter „Spiro3D“)."""


import bpy


class _Base:
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Spiro3D"


class SPIRO3D_UL_circles(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        row = layout.row(align=True)
        row.label(text=f"{index + 1}", icon="MESH_CIRCLE")
        row.prop(item, "radius", text="r", emboss=False)
        row.prop(item, "freq", text="ω", emboss=False)


class SPIRO3D_UL_ramps(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        names = {"radius": "Radius", "phase": "Phase"}
        row = layout.row(align=True)
        row.label(text=f"Kreis {item.circle} {names.get(item.value, item.value)}",
                  icon="IPO_EASE_IN_OUT")
        row.label(text=item.bl_rna.properties["shape"].enum_items[item.shape].name)


def draw_profile(layout, p, title: str, icon: str, unit: str = "") -> None:
    """Felder eines Verlaufs; je nach Kurvenform nur die, die wirken."""
    box = layout.box()
    box.label(text=title + (f" ({unit})" if unit else ""), icon=icon)
    col = box.column(align=True)
    col.prop(p, "start")
    col.prop(p, "end")
    box.prop(p, "shape")
    if p.shape in ("sine", "triangle", "steps"):
        row = box.row(align=True)
        row.prop(p, "cycles", text="Stufen" if p.shape == "steps" else "Wellen")
        if p.shape != "steps":
            row.prop(p, "phase")
    if p.shape in ("ease_in", "ease_out", "bulge"):
        box.prop(p, "power")
    if p.shape == "points":
        box.prop(p, "points")


class SPIRO3D_PT_main(_Base, bpy.types.Panel):
    bl_label = "Spiro3D"

    def draw(self, context):
        s = context.scene.spiro3d
        col = self.layout.column()
        col.prop(s, "title")
        col.prop(s, "seed")
        row = col.row(align=True)
        row.prop(s, "live_preview", toggle=True, icon="HIDE_OFF")
        row.operator("spiro3d.refresh", text="", icon="FILE_REFRESH")
        col.prop(s, "preview_points")
        if s.last_error:
            box = col.box()
            box.alert = True
            box.label(text=s.last_error, icon="ERROR")
        row = col.row(align=True)
        row.operator("spiro3d.load", icon="FILE_FOLDER")
        row.operator("spiro3d.save", icon="FILE_TICK")
        col.operator("spiro3d.example", icon="LOOP_BACK")


class SPIRO3D_PT_geometry(_Base, bpy.types.Panel):
    bl_label = "Geometrie"
    bl_parent_id = "SPIRO3D_PT_main"

    def _circle_list(self, layout, s):
        row = layout.row()
        row.template_list("SPIRO3D_UL_circles", "", s, "circles", s, "active_circle", rows=3)
        side = row.column(align=True)
        side.operator("spiro3d.circle_add", text="", icon="ADD")
        side.operator("spiro3d.circle_remove", text="", icon="REMOVE")
        if 0 <= s.active_circle < len(s.circles):
            c = s.circles[s.active_circle]
            col = layout.column()
            col.prop(c, "radius")
            col.prop(c, "freq")
            col.prop(c, "phase")
            col.prop(c, "axis")
            col.prop(c, "precession")

    def draw(self, context):
        s = context.scene.spiro3d
        layout = self.layout
        layout.prop(s, "geometry_mode", text="")
        if s.geometry_mode == "epicycles":
            self._circle_list(layout, s)
        elif s.geometry_mode in ("layers", "surface"):
            surface = s.geometry_mode == "surface"
            box = layout.box()
            box.label(text="Figur je Kurve" if surface else "Figur je Schicht",
                      icon="MESH_CIRCLE")
            self._circle_list(box, s)
            box = layout.box()
            col = box.column()
            if surface:
                box.label(text="Fläche", icon="MOD_CLOTH")
                col.prop(s, "surface_display")
                col.prop(s, "surface_height")
                col.prop(s, "surface_rows")
                col.prop(s, "surface_s_closed")
                row = col.row(align=True)
                row.prop(s, "surface_t_start", text="Anfang")
                row.prop(s, "surface_t_span", text="Länge")
                if s.surface_display != "grid":
                    col.prop(s, "surface_thickness")
                if s.surface_display != "sheet":
                    row = col.row(align=True)
                    row.prop(s, "surface_grid_curves", text="Kurven")
                    row.prop(s, "surface_grid_lines", text="Querlinien")
            else:
                box.label(text="Stapel", icon="ALIGN_JUSTIFY")
                col.prop(s, "layers")
                col.prop(s, "layers_height")
                col.prop(s, "layers_verticals")
            if s.info:
                col.label(text=s.info, icon="INFO")
            draw_profile(layout, s.layers_scale, "Breite", "FULLSCREEN_ENTER", "Faktor")
            draw_profile(layout, s.layers_rotation, "Drehung", "DRIVER_ROTATIONAL_DIFFERENCE",
                         "Grad")
            box = layout.box()
            box.label(text="Verläufe der Kreiswerte", icon="IPO_EASE_IN_OUT")
            row = box.row()
            row.template_list("SPIRO3D_UL_ramps", "", s, "ramps", s, "active_ramp", rows=2)
            side = row.column(align=True)
            side.operator("spiro3d.ramp_add", text="", icon="ADD")
            side.operator("spiro3d.ramp_remove", text="", icon="REMOVE")
            if 0 <= s.active_ramp < len(s.ramps):
                r = s.ramps[s.active_ramp]
                row = box.row(align=True)
                row.prop(r, "circle")
                row.prop(r, "value", text="")
                draw_profile(box, r, "Verlauf", "IPO_EASE_IN_OUT",
                             "Bogenmaß" if r.value == "phase" else "")
        else:
            box = layout.box()
            box.label(text="Führungskurve", icon="CURVE_PATH")
            box.prop(s, "guide_type", text="")
            if s.guide_type == "torus_knot":
                col = box.column(align=True)
                col.prop(s, "knot_p")
                col.prop(s, "knot_q")
                col.prop(s, "knot_major")
                col.prop(s, "knot_minor")
            else:
                self._circle_list(box, s)
            box = layout.box()
            box.label(text="Rad", icon="MESH_CIRCLE")
            col = box.column()
            col.prop(s, "turns")
            col.prop(s, "pen")
            col.prop(s, "wheel_phase")
            col.prop(s, "wheel_frame")
            if s.wheel_frame == "parallel":
                col.prop(s, "wheel_twist")
            if s.info:
                col.label(text=s.info, icon="INFO")
        col = layout.column()
        col.prop(s, "points")
        col.prop(s, "curvature_weight")


class SPIRO3D_PT_body(_Base, bpy.types.Panel):
    bl_label = "Körper"
    bl_parent_id = "SPIRO3D_PT_main"

    def draw(self, context):
        s = context.scene.spiro3d
        col = self.layout.column()
        col.prop(s, "profile")
        col.prop(s, "radius")
        if s.profile == "band":
            col.prop(s, "band_aspect")
        col.prop(s, "radius_mod")
        if s.radius_mod != "constant":
            col.prop(s, "radius_mod_amount")
        col.prop(s, "segments")
        col.prop(s, "frame")
        if s.frame == "parallel":
            col.prop(s, "twist")


class SPIRO3D_PT_material(_Base, bpy.types.Panel):
    bl_label = "Material"
    bl_parent_id = "SPIRO3D_PT_main"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        s = context.scene.spiro3d
        col = self.layout.column()
        col.prop(s, "color_mode")
        col.prop(s, "color")
        if s.color_mode in ("gradient", "height"):
            col.prop(s, "color_end")
        col.prop(s, "roughness")
        col.prop(s, "metallic")
        col.prop(s, "transmission")


class SPIRO3D_PT_lighting(_Base, bpy.types.Panel):
    bl_label = "Licht"
    bl_parent_id = "SPIRO3D_PT_main"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        s = context.scene.spiro3d
        col = self.layout.column()
        col.label(text="Hauptlicht")
        col.prop(s, "key_azimuth_deg")
        col.prop(s, "key_elevation_deg")
        col.prop(s, "key_size")
        col.prop(s, "key_strength")
        col.separator()
        col.prop(s, "fill_strength")
        col.prop(s, "ambient_strength")
        col.prop(s, "shadow_catcher")


class SPIRO3D_PT_camera(_Base, bpy.types.Panel):
    bl_label = "Kamera und Hintergrund"
    bl_parent_id = "SPIRO3D_PT_main"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        s = context.scene.spiro3d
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


class SPIRO3D_PT_output(_Base, bpy.types.Panel):
    bl_label = "Ausgabe"
    bl_parent_id = "SPIRO3D_PT_main"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        s = context.scene.spiro3d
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
        col.operator("spiro3d.export", icon="RENDER_STILL")


class SPIRO3D_PT_vector(_Base, bpy.types.Panel):
    bl_label = "Vektor (SVG/PDF)"
    bl_parent_id = "SPIRO3D_PT_main"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        s = context.scene.spiro3d
        col = self.layout.column()
        col.label(text="Linie wie die Kamera sie sieht, Seite aus Ausgabe")
        col.prop(s, "vector_stroke_mm")
        col.prop(s, "vector_depth_width")
        col.prop(s, "vector_color_mode")
        col.prop(s, "vector_order")
        col.prop(s, "vector_halo_mm")
        col.prop(s, "vector_background")
        col.separator()
        col.prop(s, "vector_points")
        col.prop(s, "vector_simplify_mm")
        col.prop(s, "vector_pieces")
        col.separator()
        col.prop(s, "vector_format")
        col.prop(s, "export_dir")
        col.operator("spiro3d.export_vector", icon="CURVE_BEZCURVE")


def _morph_target_label(s) -> str:
    """Kurzbeschreibung der Zielfigur für das Panel."""
    import json

    if not s.anim_morph_to.strip():
        return "Ziel: noch keins"
    try:
        g = json.loads(s.anim_morph_to)
    except ValueError:
        return "Ziel: ungültig"
    if g.get("mode") == "rolling":
        guide = g.get("guide", {})
        kind = "Torusknoten" if guide.get("type") == "torus_knot" else "Epizykel-Führung"
        return f"Ziel: Modus G, {kind}, {g.get('turns')} Umdrehungen"
    return f"Ziel: Modus D, {len(g.get('circles', []))} Kreise"


class SPIRO3D_PT_animation(_Base, bpy.types.Panel):
    bl_label = "Animation (Video)"
    bl_parent_id = "SPIRO3D_PT_main"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        s = context.scene.spiro3d
        col = self.layout.column()
        row = col.row(align=True)
        row.prop(s, "anim_width_px")
        row.prop(s, "anim_height_px")
        col.prop(s, "anim_fps")
        col.prop(s, "anim_duration_s")
        frames = max(1, round(s.anim_duration_s * s.anim_fps))
        col.label(text=f"{frames} Bilder", icon="SEQUENCE")
        col.separator()
        col.prop(s, "anim_orbit")
        if s.anim_orbit != "none":
            col.prop(s, "anim_orbit_deg")
            col.prop(s, "anim_orbit_easing")
        col.separator()
        col.prop(s, "anim_morph")
        box = col.box()
        box.label(text=_morph_target_label(s), icon="SHAPEKEY_DATA")
        row = box.row(align=True)
        row.operator("spiro3d.morph_target_current", text="Aktuelle Form als Ziel")
        row.operator("spiro3d.morph_target_load", text="Aus Datei", icon="FILEBROWSER")
        box.operator("spiro3d.morph_swap", icon="ARROW_LEFTRIGHT")
        if s.anim_morph:
            col.prop(s, "anim_morph_start_s")
            col.prop(s, "anim_morph_end_s")
            col.prop(s, "anim_morph_easing")
            col.prop(s, "anim_morph_return")
        col.separator()
        col.prop(s, "anim_draw")
        if s.anim_draw:
            col.prop(s, "anim_draw_start_s")
            col.prop(s, "anim_draw_end_s")
            col.prop(s, "anim_draw_easing")
            col.prop(s, "anim_draw_speed")
        col.separator()
        col.prop(s, "anim_engine")
        col.prop(s, "anim_render_samples")
        col.prop(s, "anim_file")
        if s.anim_file == "mp4":
            col.prop(s, "anim_quality")
        col.separator()
        col.operator("spiro3d.animation_preview", icon="PLAY")
        col.prop(s, "export_dir")
        col.operator("spiro3d.export_video", icon="RENDER_ANIMATION")


CLASSES = (
    SPIRO3D_UL_ramps,
    SPIRO3D_UL_circles,
    SPIRO3D_PT_main,
    SPIRO3D_PT_geometry,
    SPIRO3D_PT_body,
    SPIRO3D_PT_material,
    SPIRO3D_PT_lighting,
    SPIRO3D_PT_camera,
    SPIRO3D_PT_output,
    SPIRO3D_PT_vector,
    SPIRO3D_PT_animation,
)


def register() -> None:
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister() -> None:
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
