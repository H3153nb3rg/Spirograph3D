import copy
import json
import struct
import zlib
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from spiro3d import (
    SCHEMA_VERSION,
    BodyParams,
    Circle,
    EpicycleParams,
    OutputParams,
    ParameterError,
    SpiroDocument,
    build_geometry,
    embed_png_parameters,
    export_basename,
    export_paths,
    from_json,
    load_document,
    read_png_parameters,
    save_document,
    stamp,
    to_json,
)
from spiro3d.__main__ import example_document, main


@pytest.fixture
def doc():
    d = example_document()
    d.title = "Rosette 07 – Glas"
    d.seed = 48213
    d.body = BodyParams(profile="band", radius=0.02, radius_mod="curvature", twist=1, segments=8)
    d.sampling.points = 800
    return d


def test_roundtrip_is_exact(doc):
    restored = from_json(to_json(stamp(doc)))
    assert restored.to_dict() == stamp_like(restored, doc).to_dict()
    np.testing.assert_array_equal(build_geometry(doc).mesh.vertices,
                                  build_geometry(restored).mesh.vertices)


def stamp_like(reference, doc):
    """Dokument mit Zeitstempel und Programmstand der Referenz."""
    d = copy.deepcopy(doc)
    d.created, d.generator = reference.created, reference.generator
    return d


def test_file_contains_every_value_explicitly(doc):
    data = json.loads(to_json(doc))
    assert data["schema_version"] == SCHEMA_VERSION
    for section in ("sampling", "body", "material", "lighting", "camera", "background", "output"):
        expected = set(getattr(doc, section).to_dict())
        assert set(data[section]) == expected
    assert data["output"]["pixels"] == [5953, 8419]
    assert data["output"]["width_mm"] == 420.0
    assert data["geometry"]["circles"][1]["freq"] == "-7/3"


def test_missing_values_get_defaults():
    data = {"schema_version": 1, "geometry": {"circles": [{"radius": 1, "freq": 3}]}}
    d = SpiroDocument.from_dict(data)
    assert d.body == BodyParams()
    assert d.output.pixels == (5953, 8419)


@pytest.mark.parametrize(
    "patch, message",
    [
        ({"body": {"radius": -1}}, "body.radius"),
        ({"body": {"profil": "tube"}}, "unbekannte Schlüssel ['profil']"),
        ({"material": {"color": "blau"}}, "material.color"),
        ({"camera": {"type": "fisheye"}}, "camera.type"),
        ({"output": {"paper": "custom", "width_mm": None}}, "output.width_mm"),
        ({"output": {"pixels": [100, 100]}}, "output.pixels"),
        ({"farbe": 1}, "unbekannte Schlüssel ['farbe']"),
        ({"schema_version": 99}, "schema_version"),
        ({"geometry": {"circles": []}}, "geometry.circles"),
        ({"geometry": {"circles": [{"radius": 1, "freq": "1/0"}]}}, "geometry"),
    ],
)
def test_invalid_files_are_rejected_with_path(doc, patch, message):
    data = doc.to_dict()
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(data.get(key), dict) and key != "geometry":
            data[key].update(value)
        else:
            data[key] = value
    with pytest.raises(ParameterError, match=message.replace("[", r"\[").replace("]", r"\]")):
        SpiroDocument.from_dict(data)


def test_invalid_json_text():
    with pytest.raises(ParameterError, match="Kein gültiges JSON"):
        from_json("{nicht json")


def test_output_sizes():
    assert OutputParams(paper="A2", orientation="landscape").pixels == (8419, 5953)
    assert OutputParams(paper="A4", dpi=150).pixels == (1240, 1754)
    custom = OutputParams(paper="custom", width_mm=500, height_mm=300, orientation="portrait")
    assert custom.size_mm == (300.0, 500.0)
    # Gespeicherte Maße eines Normformats sind nur Information.
    stored = OutputParams(paper="A3").to_dict()
    assert OutputParams.from_dict(stored).pixels == (4209, 5953)


def test_stamp_sets_time_and_generator(doc):
    now = datetime(2026, 11, 30, 14, 32, 5, tzinfo=timezone(timedelta(hours=1)))
    s = stamp(doc, now=now)
    assert s.created == "2026-11-30T14:32:05+01:00"
    assert s.generator.name == "spiro3d" and s.generator.version
    assert doc.created is None  # Original bleibt unverändert


def test_export_names(doc, tmp_path):
    s = stamp(doc, now=datetime(2026, 11, 30, 14, 32, tzinfo=timezone.utc))
    assert export_basename(s) == "2026-11-30_1432_rosette-07-glas"
    paths = export_paths(s, tmp_path)
    assert paths["image"].name == "2026-11-30_1432_rosette-07-glas.tif"
    assert paths["params"].suffix == ".json"
    assert paths["preview"].name.endswith("_preview.jpg")


def test_save_and_load_file(doc, tmp_path):
    path = save_document(doc, tmp_path / "sub" / "motiv.json")
    assert load_document(path).to_dict() == doc.to_dict()
    assert "Rosette 07 – Glas" in path.read_text(encoding="utf-8")  # UTF-8, nicht escaped


def _tiny_png() -> bytes:
    def chunk(ctype, body):
        return (struct.pack(">I", len(body)) + ctype + body
                + struct.pack(">I", zlib.crc32(ctype + body) & 0xFFFFFFFF))
    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"\x00\xff\xff\xff")
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def test_png_embedding_roundtrip_and_replace(doc, tmp_path):
    png = tmp_path / "bild.png"
    png.write_bytes(_tiny_png())
    assert read_png_parameters(png) is None

    embed_png_parameters(png, doc)
    assert load_document(png).to_dict() == doc.to_dict()

    doc.title = "Zweite Fassung"
    embed_png_parameters(png, doc)
    data = png.read_bytes()
    assert data.count(b"iTXt") == 1
    assert data.endswith(b"IEND\xaeB`\x82")
    assert load_document(png).title == "Zweite Fassung"


def test_png_without_parameters_is_reported(tmp_path):
    png = tmp_path / "leer.png"
    png.write_bytes(_tiny_png())
    with pytest.raises(ParameterError, match="keine spiro3d-Parameter"):
        load_document(png)


def test_build_geometry_follows_body_settings(doc):
    geo = build_geometry(doc)
    assert len(geo.points) == 800
    assert geo.mesh.vertices.shape == (800 * 8, 3)
    assert geo.radii.max() <= 0.02 and geo.radii.min() < 0.02  # dünner in engen Schleifen
    rings = geo.mesh.vertices.reshape(800, 8, 3) - geo.points[:, None, :]
    np.testing.assert_allclose(np.linalg.norm(rings[:, 2], axis=1), 0.25 * geo.radii, rtol=1e-9)
    # Vorschau mit weniger Punkten
    assert len(build_geometry(doc, points=100).points) == 100


def test_cli_new_check_obj(tmp_path, capsys):
    path = tmp_path / "motiv.json"
    assert main(["new", str(path)]) == 0
    assert main(["check", str(path)]) == 0
    assert "5953 x 8419 px" in capsys.readouterr().out
    assert main(["obj", str(path), "--points", "200"]) == 0
    assert (tmp_path / "motiv.obj").exists()

    bad = tmp_path / "kaputt.json"
    bad.write_text('{"schema_version": 1, "geometry": {"circles": []}}', encoding="utf-8")
    assert main(["check", str(bad)]) == 1
    assert "geometry.circles" in capsys.readouterr().err


def test_circle_and_epicycle_params_still_compatible():
    params = EpicycleParams(circles=[Circle(1, 1)])
    assert SpiroDocument(geometry=params).geometry is params
