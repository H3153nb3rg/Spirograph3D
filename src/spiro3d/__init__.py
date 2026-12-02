"""Geometrie-Kern für 3D-Spirographen.

Der Kern hängt nur von numpy ab, damit er unverändert im Python von Blender läuft.

Ablauf mit Parameterdatei:

    doc = load_document("motiv.json")
    geo = build_geometry(doc)          # Kurve, Rahmen, Netz
    save_document(stamp(doc), "kopie.json")

Ablauf von Hand:

    params = EpicycleParams(circles=[...])
    t = adaptive_parameters(params, 20000)       # Abtastung
    points = evaluate(params, t)                  # Kurve
    frames = parallel_transport_frames(points)    # Rahmen
    mesh = tube_mesh(points, frames, radius=0.01) # Röhre
"""

from ._version import __version__
from .epicycles import (
    Circle,
    EpicycleParams,
    closing_period,
    epitrochoid,
    evaluate,
    hypotrochoid,
)
from .export import write_obj
from .frames import Frames, frenet_frames, parallel_transport_frames
from .mesh import TubeMesh, tube_mesh
from .params import (
    SCHEMA_VERSION,
    BackgroundParams,
    BodyParams,
    CameraParams,
    LightingParams,
    MaterialParams,
    OutputParams,
    ParameterError,
    SamplingParams,
    SpiroDocument,
    AnimationParams,
    VectorParams,
    geometry_from_dict,
)
from .pipeline import (
    Geometry,
    build_geometry,
    curve_strands,
    geometry_from_curve,
    geometry_from_strands,
    height_fraction,
    surface_geometry,
)
from .profiles import SHAPES, Profile, shape_value
from .sheet import Sheet, SurfaceParams
from .stacked import LayeredParams, Ramp
from .strands import Strand
from .rolling import RollingParams, TorusKnot
from .sampling import adaptive_parameters, uniform_parameters
from .storage import (
    embed_png_parameters,
    embed_tiff_parameters,
    export_basename,
    export_paths,
    from_json,
    load_document,
    read_png_parameters,
    read_tiff_parameters,
    save_document,
    stamp,
    to_json,
)
from .animation import (
    angle_table,
    orbit_angle,
    arc_fraction,
    draw_progress,
    ease,
    progress_table,
    video_document,
    video_paths,
)
from .morph import (
    MorphPair,
    align,
    morph_geometry,
    morph_pair,
    morph_weight,
    resample_closed,
    weight_table,
)
from .vector import build_drawing, camera_axes, project, simplify, write_vector

__all__ = [
    "LayeredParams",
    "Sheet",
    "SurfaceParams",
    "surface_geometry",
    "Profile",
    "Ramp",
    "SHAPES",
    "Strand",
    "curve_strands",
    "geometry_from_strands",
    "height_fraction",
    "shape_value",
    "MorphPair",
    "align",
    "geometry_from_curve",
    "morph_geometry",
    "morph_pair",
    "morph_weight",
    "resample_closed",
    "weight_table",
    "AnimationParams",
    "angle_table",
    "orbit_angle",
    "arc_fraction",
    "draw_progress",
    "ease",
    "progress_table",
    "video_document",
    "video_paths",
    "SCHEMA_VERSION",
    "BackgroundParams",
    "BodyParams",
    "CameraParams",
    "Circle",
    "EpicycleParams",
    "Frames",
    "Geometry",
    "LightingParams",
    "MaterialParams",
    "OutputParams",
    "ParameterError",
    "RollingParams",
    "SamplingParams",
    "SpiroDocument",
    "TorusKnot",
    "TubeMesh",
    "VectorParams",
    "adaptive_parameters",
    "build_drawing",
    "build_geometry",
    "camera_axes",
    "closing_period",
    "embed_png_parameters",
    "embed_tiff_parameters",
    "epitrochoid",
    "evaluate",
    "export_basename",
    "export_paths",
    "from_json",
    "frenet_frames",
    "geometry_from_dict",
    "hypotrochoid",
    "load_document",
    "parallel_transport_frames",
    "project",
    "read_png_parameters",
    "read_tiff_parameters",
    "save_document",
    "simplify",
    "stamp",
    "to_json",
    "tube_mesh",
    "uniform_parameters",
    "write_obj",
    "write_vector",
    "__version__",
]
