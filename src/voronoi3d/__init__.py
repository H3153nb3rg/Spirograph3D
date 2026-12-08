"""Voronoi-Schichten: perforierte Platten übereinander, deren Schatten Tiefe erzeugen.

Zweiter Generator neben spiro3d, mit demselben Aufbau: Parameter als JSON (gemeinsamer
Kern ``printcore``), Geometrie nur mit numpy, damit alles im Python von Blender läuft.

    doc = load_document("motiv.json")
    geo = build_geometry(doc)            # je Ebene: Zellen, Löcher, Netz
    write_vector(stamp(doc), "motiv.svg")
"""

from ._version import __version__
from .cells import clip, hole, inset, round_corners, voronoi_cells
from .density import DensityMap, load_density, read_png_gray
from .export import write_obj
from .layers import LayerOutline, Sheet, build_outlines
from .params import (
    MATERIAL_PRESETS,
    AnimationParams,
    DensityParams,
    SCHEMA_VERSION,
    BackgroundParams,
    CameraParams,
    CellsParams,
    LayerParams,
    LightingParams,
    OutputParams,
    ParameterError,
    PointsParams,
    StackParams,
    VectorParams,
    VoronoiDocument,
    default_layers,
)
from .pipeline import Geometry, LayerGeometry, build_geometry, shadow_offset_mm
from .plate import PlateMesh, plate_mesh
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
from .vector import write_vector
from . import animate, density  # noqa: E402  (Module für voronoi3d.animate.Animator usw.)
from .animate import Animator

__all__ = [
    "Animator",
    "MATERIAL_PRESETS",
    "AnimationParams",
    "DensityParams",
    "SCHEMA_VERSION",
    "BackgroundParams",
    "CameraParams",
    "CellsParams",
    "DensityMap",
    "Geometry",
    "LayerGeometry",
    "LayerOutline",
    "LayerParams",
    "LightingParams",
    "OutputParams",
    "ParameterError",
    "PlateMesh",
    "PointsParams",
    "Sheet",
    "StackParams",
    "VectorParams",
    "VoronoiDocument",
    "__version__",
    "build_geometry",
    "build_outlines",
    "clip",
    "default_layers",
    "embed_png_parameters",
    "embed_tiff_parameters",
    "export_basename",
    "export_paths",
    "from_json",
    "hole",
    "inset",
    "load_density",
    "load_document",
    "plate_mesh",
    "read_png_gray",
    "read_png_parameters",
    "read_tiff_parameters",
    "round_corners",
    "save_document",
    "shadow_offset_mm",
    "stamp",
    "to_json",
    "voronoi_cells",
    "write_obj",
    "write_vector",
]
