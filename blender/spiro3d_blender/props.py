"""Blender-Eigenschaften: die Parameter als Regler und Felder in der Oberfläche.

Standardwerte und erlaubte Werte kommen aus dem Kern (spiro3d.params), damit es nur
eine Quelle gibt. Jede Änderung ruft ``on_change`` auf, das die Vorschau neu baut.
"""


import bpy
from bpy.props import (
    BoolProperty,
    CollectionProperty,
    EnumProperty,
    FloatProperty,
    FloatVectorProperty,
    IntProperty,
    PointerProperty,
    StringProperty,
)

from .core import spiro3d

P = spiro3d  # Kurzname für Standardwerte
_body, _mat, _light = P.BodyParams(), P.MaterialParams(), P.LightingParams()
_cam, _bg, _out, _smp = P.CameraParams(), P.BackgroundParams(), P.OutputParams(), P.SamplingParams()
_vec = P.VectorParams()
_anim = P.AnimationParams()


def hex_to_rgb(hex_color: str) -> tuple[float, float, float]:
    return tuple(int(hex_color[i:i + 2], 16) / 255.0 for i in (1, 3, 5))


def rgb_to_hex(rgb) -> str:
    return "#" + "".join(f"{round(max(0.0, min(1.0, c)) * 255):02x}" for c in rgb[:3])


def _items(values, labels: dict | None = None):
    labels = labels or {}
    return [(v, labels.get(v, v), "") for v in values]


def on_change(self, context):
    from . import live  # spät importieren, vermeidet Zyklus

    live.request_update(context)


def _float(name, default, **kw):
    return FloatProperty(name=name, default=default, update=on_change, **kw)


def _int(name, default, **kw):
    return IntProperty(name=name, default=default, update=on_change, **kw)


def _color(name, hex_default):
    return FloatVectorProperty(name=name, subtype="COLOR_GAMMA", size=3, min=0.0, max=1.0,
                               default=hex_to_rgb(hex_default), update=on_change)


class SpiroCircle(bpy.types.PropertyGroup):
    radius: _float("Radius", 1.0, min=0.0, soft_max=2.0, step=1, precision=4)
    freq: StringProperty(name="Frequenz", default="1", update=on_change,
                         description="Ganzzahl oder Bruch, z. B. -7/3")
    phase: _float("Phase", 0.0, subtype="ANGLE")
    axis: FloatVectorProperty(name="Achse", size=3, default=(0.0, 0.0, 1.0), subtype="XYZ",
                              update=on_change, description="Normale der Drehebene")
    precession: StringProperty(name="Präzession", default="0", update=on_change,
                               description="Drehung der Ebene um z, Ganzzahl oder Bruch")


# Modus E: Verläufe mit Kurvenform. Die Felder sind für Breite, Drehung und die Verläufe
# einzelner Kreiswerte gleich; nur Standardwerte und Beschriftung unterscheiden sich.
SHAPE_LABELS = {
    "linear": "Linear", "smooth": "Sanft an und aus", "ease_in": "Langsam beginnen",
    "ease_out": "Langsam enden", "sine": "Welle (Sinus)", "triangle": "Zickzack",
    "bulge": "Bauch", "steps": "Treppe", "points": "Frei (Stützwerte)",
}


def _profile_fields(default: float, unit: str = "NONE") -> dict:
    return {
        "start": FloatProperty(name="Anfang (unten)", default=default, update=on_change, unit=unit,
                               step=1, precision=4),
        "end": FloatProperty(name="Ende (oben)", default=default, update=on_change, unit=unit,
                             step=1, precision=4),
        "shape": EnumProperty(name="Kurvenform", items=_items(P.SHAPES, SHAPE_LABELS),
                              default="linear", update=on_change),
        "cycles": FloatProperty(name="Anzahl", default=1.0, min=0.01, soft_max=20.0,
                                update=on_change,
                                description="Wellen (Welle, Zickzack) bzw. Stufen (Treppe)"),
        "power": FloatProperty(name="Stärke", default=2.0, min=0.01, soft_max=10.0,
                               update=on_change),
        "phase": FloatProperty(name="Versatz", default=0.0, soft_min=-1.0, soft_max=1.0,
                               update=on_change, description="Verschiebung in Wellen"),
        "points": StringProperty(name="Stützwerte", default="0, 1", update=on_change,
                                 description="Werte 0..1 von unten nach oben, durch Komma "
                                             "getrennt, z. B. 0, 1, 0.3, 0.8"),
    }


def _group(name: str, fields: dict):
    return type(name, (bpy.types.PropertyGroup,), {"__annotations__": fields})


SpiroScaleProfile = _group("SpiroScaleProfile", _profile_fields(1.0))
SpiroRotationProfile = _group("SpiroRotationProfile", _profile_fields(0.0))
SpiroRamp = _group("SpiroRamp", {
    "circle": IntProperty(name="Kreis", default=1, min=1, update=on_change),
    "value": EnumProperty(name="Wert", items=_items(P.stacked.RAMP_VALUES,
                          {"radius": "Radius", "phase": "Phase"}), default="radius",
                          update=on_change),
    **_profile_fields(0.0),
})


class SpiroSettings(bpy.types.PropertyGroup):
    # Allgemein
    title: StringProperty(name="Titel", default="Rosette", update=on_change)
    seed: _int("Seed", 0, min=0)
    live_preview: BoolProperty(name="Live-Vorschau", default=True, update=on_change)
    preview_points: IntProperty(name="Vorschau-Punkte", default=4000, min=100, soft_max=50000,
                                update=on_change)
    preview_percent: IntProperty(name="Vorschau-Render %", default=20, min=1, max=100,
                                 subtype="PERCENTAGE", update=on_change,
                                 description="Auflösung für F12-Probebilder")
    last_error: StringProperty(name="Fehler", default="")
    export_dir: StringProperty(name="Exportordner", subtype="DIR_PATH", default="//spiro3d_export")

    info: StringProperty(name="Info", default="")

    # Geometrie
    geometry_mode: EnumProperty(name="Modus", items=[
        ("epicycles", "D: Epizykel-Kette", "Summe rotierender Kreise im Raum"),
        ("rolling", "G: Rad auf Raumkurve", "Rad rollt entlang einer Führungskurve"),
        ("layers", "E: Gestapelte Schichten", "Figuren aus der Kreisliste übereinander, "
                                              "Werte wandern mit der Höhe"),
        ("surface", "F: Fläche aus Kurvenschar", "Kurvenschar wird zu Band oder Membran "
                                                 "verbunden"),
    ], default="epicycles", update=on_change)
    circles: CollectionProperty(type=SpiroCircle)
    active_circle: IntProperty(name="Aktiver Kreis", default=0)

    # Modus G: Führungskurve und Rad
    guide_type: EnumProperty(name="Führungskurve", items=[
        ("torus_knot", "Torusknoten", ""),
        ("epicycles", "Epizykel-Kette", "Die Kreisliste oben bildet die Führungskurve"),
    ], default="torus_knot", update=on_change)
    knot_p: _int("p (Umläufe um z)", 2, min=1, soft_max=20)
    knot_q: _int("q (Umläufe um die Seele)", 3, soft_min=-20, soft_max=20)
    knot_major: _float("Torusradius", 1.0, min=0.01, soft_max=5.0)
    knot_minor: _float("Seelenradius", 0.4, min=0.0, soft_max=2.0)
    turns: StringProperty(name="Radumdrehungen", default="37/2", update=on_change,
                          description="Umdrehungen pro Umlauf, Ganzzahl oder Bruch a/b "
                                      "(schließt sich nach b Umläufen)")
    pen: _float("Stiftabstand", 0.25, min=0.0, soft_max=1.0, step=1, precision=4)
    wheel_phase: _float("Radphase", 0.0, subtype="ANGLE")
    wheel_frame: EnumProperty(name="Radrahmen", items=_items(("parallel", "frenet"),
                              {"parallel": "Parallel-Transport", "frenet": "Frenet"}),
                              default="parallel", update=on_change)
    wheel_twist: _int("Radverdrillung", 0, soft_min=-20, soft_max=20)

    # Modus E: gestapelte Schichten
    layers: _int("Schichten", 40, min=2, soft_max=300, max=1000)
    layers_height: _float("Höhe : Breite", 1.2, min=0.0, soft_max=5.0)
    layers_verticals: _int("Senkrechte Linien", 0, min=0, soft_max=64, max=1000)
    layers_scale: PointerProperty(type=SpiroScaleProfile)
    layers_rotation: PointerProperty(type=SpiroRotationProfile)
    ramps: CollectionProperty(type=SpiroRamp)

    # Modus F: Fläche (Breite, Drehung, Verläufe und Höhe wie in Modus E)
    surface_rows: _int("Auflösung Schar", 80, min=2, soft_max=400, max=1000)
    surface_height: _float("Höhe : Breite", 0.5, min=0.0, soft_max=5.0,
                           description="0 = Membran in einer Ebene, größer = aufsteigendes Band")
    surface_s_closed: BoolProperty(name="Schar geschlossen (Schlauch)", default=False,
                                   update=on_change,
                                   description="Letzte Kurve wieder mit der ersten verbinden")
    surface_t_start: _float("Anfang auf der Kurve", 0.0, soft_min=0.0, soft_max=1.0,
                            description="Anteil der Periode, an dem die Fläche beginnt")
    surface_t_span: _float("Länge auf der Kurve", 1.0, min=0.01, max=1.0,
                           description="1 = einmal ganz herum, kleiner = offen mit Lücke")
    surface_display: EnumProperty(name="Darstellung", items=_items(P.sheet.DISPLAYS,
                                  {"sheet": "Fläche", "grid": "Gitter (Linien)",
                                   "both": "Fläche und Gitter"}), default="sheet",
                                  update=on_change)
    surface_thickness: _float("Dicke", 0.004, min=0.0, soft_max=0.05, step=0.1, precision=4,
                              description="0 = hauchdünne Fläche ohne Kanten")
    surface_grid_curves: _int("Gitter: Kurven", 12, min=0, soft_max=100, max=1000)
    surface_grid_lines: _int("Gitter: Querlinien", 24, min=0, soft_max=200, max=1000)
    active_ramp: IntProperty(name="Aktiver Verlauf", default=0)

    # Abtastung
    points: _int("Punkte (Druck)", _smp.points, min=3, soft_max=500000)
    curvature_weight: _float("Krümmungsgewicht", _smp.curvature_weight, min=0.0, soft_max=10.0)

    # Körper
    profile: EnumProperty(name="Profil", items=_items(P.BodyParams.PROFILES,
                          {"tube": "Röhre", "band": "Band"}), default=_body.profile,
                          update=on_change)
    radius: _float("Radius", _body.radius, min=1e-5, soft_max=0.1, step=0.1, precision=4)
    radius_mod: EnumProperty(name="Dickenverlauf", items=_items(P.BodyParams.RADIUS_MODS,
                             {"constant": "Gleichmäßig", "curvature": "Nach Krümmung"}),
                             default=_body.radius_mod, update=on_change)
    radius_mod_amount: _float("Stärke", _body.radius_mod_amount, min=0.0, max=0.99)
    band_aspect: _float("Banddicke", _body.band_aspect, min=0.01, max=1.0)
    segments: _int("Segmente", _body.segments, min=3, max=64)
    frame: EnumProperty(name="Rahmen", items=_items(P.BodyParams.FRAMES,
                        {"parallel": "Parallel-Transport", "frenet": "Frenet"}),
                        default=_body.frame, update=on_change)
    twist: _int("Verdrillung", _body.twist, soft_min=-20, soft_max=20)

    # Material
    color: _color("Farbe", _mat.color)
    color_mode: EnumProperty(name="Farbmodus", items=_items(P.MaterialParams.COLOR_MODES,
                             {"solid": "Einfarbig", "gradient": "Verlauf entlang der Kurve",
                              "height": "Verlauf von unten nach oben"}),
                             default=_mat.color_mode, update=on_change)
    color_end: _color("Endfarbe", _mat.color_end)
    roughness: _float("Rauheit", _mat.roughness, min=0.0, max=1.0)
    metallic: _float("Metall", _mat.metallic, min=0.0, max=1.0)
    transmission: _float("Glas", _mat.transmission, min=0.0, max=1.0)

    # Licht
    key_azimuth_deg: _float("Richtung", _light.key_azimuth_deg, soft_min=-180, soft_max=360)
    key_elevation_deg: _float("Höhe", _light.key_elevation_deg, min=-90, max=90)
    key_size: _float("Größe (Weichheit)", _light.key_size, min=0.01, soft_max=10)
    key_strength: _float("Stärke", _light.key_strength, min=0.0, soft_max=5)
    fill_strength: _float("Fülllicht", _light.fill_strength, min=0.0, soft_max=2)
    ambient_strength: _float("Umgebung", _light.ambient_strength, min=0.0, soft_max=2)
    shadow_catcher: BoolProperty(name="Schattenfänger", default=_light.shadow_catcher,
                                 update=on_change)

    # Kamera
    camera_type: EnumProperty(name="Projektion", items=_items(P.CameraParams.TYPES,
                              {"orthographic": "Orthografisch", "perspective": "Perspektivisch"}),
                              default=_cam.type, update=on_change)
    azimuth_deg: _float("Drehung", _cam.azimuth_deg, soft_min=-180, soft_max=360)
    elevation_deg: _float("Neigung", _cam.elevation_deg, min=-90, max=90)
    roll_deg: _float("Rollen", _cam.roll_deg, soft_min=-180, soft_max=180)
    focal_length_mm: _float("Brennweite", _cam.focal_length_mm, min=1, soft_max=300)
    margin: _float("Rand", _cam.margin, min=0.0, max=0.45)

    # Hintergrund
    background_mode: EnumProperty(name="Hintergrund", items=_items(P.BackgroundParams.MODES,
                                  {"transparent": "Transparent", "color": "Farbe"}),
                                  default=_bg.mode, update=on_change)
    background_color: _color("Hintergrundfarbe", _bg.color)

    # Ausgabe
    paper: EnumProperty(name="Format", items=_items(P.OutputParams.PAPERS,
                        {"custom": "Eigene Maße"}), default=_out.paper, update=on_change)
    orientation: EnumProperty(name="Ausrichtung", items=_items(P.OutputParams.ORIENTATIONS,
                              {"portrait": "Hochformat", "landscape": "Querformat"}),
                              default=_out.orientation, update=on_change)
    width_mm: _float("Breite mm", 420.0, min=1.0)
    height_mm: _float("Höhe mm", 594.0, min=1.0)
    dpi: _int("dpi", _out.dpi, min=10, max=2400)
    file: EnumProperty(name="Datei", items=_items(P.OutputParams.FILES,
                       {"tiff16": "TIFF 16 bit", "png16": "PNG 16 bit", "png8": "PNG 8 bit"}),
                       default=_out.file, update=on_change)
    engine: EnumProperty(name="Renderer", items=_items(P.OutputParams.ENGINES,
                         {"cycles": "Cycles (fotorealistisch)", "eevee": "Eevee (schnell)"}),
                         default=_out.engine, update=on_change)
    render_samples: _int("Samples", _out.render_samples, min=1, soft_max=8192)
    preview_jpeg: BoolProperty(name="JPEG-Vorschau", default=_out.preview_jpeg)

    # Vektor (ändert die 3D-Vorschau nicht, daher ohne on_change)
    # Animation (ändert die Vorschau erst beim Knopf „Animation vorbereiten“)
    anim_width_px: IntProperty(name="Breite px", default=_anim.width_px, min=16, max=8192, step=2)
    anim_height_px: IntProperty(name="Höhe px", default=_anim.height_px, min=16, max=8192, step=2)
    anim_fps: IntProperty(name="Bilder pro Sekunde", default=_anim.fps, min=1, max=120)
    anim_duration_s: FloatProperty(name="Dauer s", default=_anim.duration_s, min=0.1, soft_max=120)
    anim_orbit: EnumProperty(name="Drehung", items=_items(P.AnimationParams.ORBITS,
                             {"object": "Figur dreht sich", "camera": "Kamera fährt herum",
                              "none": "Keine"}), default=_anim.orbit)
    anim_orbit_deg: FloatProperty(name="Winkel", default=_anim.orbit_deg, soft_min=-720,
                                  soft_max=720)
    anim_orbit_easing: EnumProperty(name="Verlauf Drehung", items=_items(
        P.AnimationParams.EASINGS, {"linear": "Gleichmäßig (Schleife)",
                                    "smooth": "Sanft an und aus", "ease_out": "Sanft aus"}),
        default=_anim.orbit_easing)
    anim_draw: BoolProperty(name="Kurve zeichnet sich", default=_anim.draw)
    anim_draw_start_s: FloatProperty(name="Zeichnen ab s", default=_anim.draw_start_s, min=0.0)
    anim_draw_end_s: FloatProperty(name="Zeichnen bis s", default=_anim.draw_end_s, min=0.01)
    anim_draw_easing: EnumProperty(name="Verlauf Zeichnen", items=_items(
        P.AnimationParams.EASINGS, {"linear": "Gleichmäßig", "smooth": "Sanft an und aus",
                                    "ease_out": "Sanft aus"}), default=_anim.draw_easing)
    anim_draw_speed: EnumProperty(name="Tempo", items=_items(P.AnimationParams.SPEEDS,
                                  {"pen": "Wie der Stift", "even": "Gleichmäßig nach Länge"}),
                                  default=_anim.draw_speed)
    anim_morph: BoolProperty(name="Morphen", default=_anim.morph)
    anim_morph_to: StringProperty(name="Zielfigur (JSON)", default="")
    anim_morph_start_s: FloatProperty(name="Morphen ab s", default=_anim.morph_start_s, min=0.0)
    anim_morph_end_s: FloatProperty(name="Morphen bis s", default=_anim.morph_end_s, min=0.01)
    anim_morph_easing: EnumProperty(name="Verlauf Morphen", items=_items(
        P.AnimationParams.EASINGS, {"linear": "Gleichmäßig", "smooth": "Sanft an und aus",
                                    "ease_out": "Sanft aus"}), default=_anim.morph_easing)
    anim_morph_return: BoolProperty(name="Hin und zurück", default=_anim.morph_return)
    anim_engine: EnumProperty(name="Renderer", items=_items(P.OutputParams.ENGINES,
                              {"cycles": "Cycles", "eevee": "Eevee (schnell)"}),
                              default=_anim.engine)
    anim_render_samples: IntProperty(name="Samples", default=_anim.render_samples, min=1,
                                     soft_max=4096)
    anim_file: EnumProperty(name="Datei", items=_items(P.AnimationParams.FILES,
                            {"mp4": "MP4 (H.264)", "png": "PNG-Einzelbilder"}),
                            default=_anim.file)
    anim_quality: EnumProperty(name="Qualität", items=_items(P.AnimationParams.QUALITIES,
                               {"high": "Hoch", "perceptually_lossless": "Sichtbar verlustfrei",
                                "medium": "Mittel"}), default=_anim.quality)

    vector_points: IntProperty(name="Punkte", default=_vec.points, min=3, soft_max=1000000)
    vector_stroke_mm: FloatProperty(name="Strichstärke mm", default=_vec.stroke_mm, min=0.001,
                                    soft_max=5.0, step=1, precision=3)
    vector_depth_width: FloatProperty(name="Tiefe über Breite", default=_vec.depth_width,
                                      min=0.0, max=1.0)
    vector_simplify_mm: FloatProperty(name="Ausdünnen mm", default=_vec.simplify_mm, min=0.0,
                                      soft_max=0.5, step=1, precision=3)
    vector_pieces: IntProperty(name="Abschnitte", default=_vec.pieces, min=1, soft_max=5000)
    vector_color_mode: EnumProperty(name="Farbe", items=_items(P.VectorParams.COLOR_MODES,
                                    {"material": "Wie Material", "black": "Schwarz"}),
                                    default=_vec.color_mode)
    vector_order: EnumProperty(name="Reihenfolge", items=_items(P.VectorParams.ORDERS,
                               {"curve": "Entlang der Kurve (Plotter)",
                                "depth": "Hinten zuerst (Verdecken)"}),
                               default=_vec.order)
    vector_halo_mm: FloatProperty(name="Freistellen mm", default=_vec.halo_mm, min=0.0,
                                  soft_max=3.0, step=1, precision=3)
    vector_background: BoolProperty(name="Hintergrundfläche", default=_vec.background)
    vector_format: EnumProperty(name="Format", items=[("svg", "SVG", ""), ("pdf", "PDF", ""),
                                                      ("both", "SVG und PDF", "")],
                                default="both")


CLASSES = (SpiroCircle, SpiroScaleProfile, SpiroRotationProfile, SpiroRamp, SpiroSettings)


def register() -> None:
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.spiro3d = PointerProperty(type=SpiroSettings)


def unregister() -> None:
    del bpy.types.Scene.spiro3d
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
