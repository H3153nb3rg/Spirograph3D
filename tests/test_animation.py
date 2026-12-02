import numpy as np
import pytest

from spiro3d import (
    AnimationParams,
    ParameterError,
    SpiroDocument,
    angle_table,
    arc_fraction,
    draw_progress,
    ease,
    load_document,
    progress_table,
    to_json,
    from_json,
    video_document,
    video_paths,
)


def test_defaults_are_4k_rotation():
    a = AnimationParams()
    assert (a.width_px, a.height_px, a.fps, a.frames) == (3840, 2160, 30, 360)
    assert a.orbit == "object" and a.orbit_deg == 360 and not a.draw


def test_linear_full_turn_loops_seamlessly():
    a = AnimationParams(duration_s=2, fps=10)
    angles = angle_table(a)
    assert len(angles) == 20 and angles[0] == 0
    step = np.diff(angles)
    np.testing.assert_allclose(step, 18.0)
    assert angles[-1] + step[-1] == pytest.approx(360.0)  # nächstes Bild wäre wieder 0


@pytest.mark.parametrize("kind", ["smooth", "ease_out"])
def test_eased_turn_reaches_full_angle(kind):
    a = AnimationParams(duration_s=2, fps=10, orbit_deg=90, orbit_easing=kind)
    angles = angle_table(a)
    assert angles[0] == 0 and angles[-1] == pytest.approx(90)
    assert np.all(np.diff(angles) >= 0)


def test_no_orbit():
    assert np.all(angle_table(AnimationParams(orbit="none", duration_s=1)) == 0)


def test_easing_shapes():
    for kind in ("linear", "smooth", "ease_out"):
        assert ease(0, kind) == 0 and ease(1, kind) == 1
        assert ease(-1, kind) == 0 and ease(2, kind) == 1
    assert ease(0.5, "smooth") == pytest.approx(0.5)
    assert ease(0.5, "ease_out") > 0.5
    with pytest.raises(ValueError):
        ease(0.5, "zickzack")


def test_draw_progress_timeline():
    a = AnimationParams(duration_s=4, fps=10, draw=True, draw_start_s=1, draw_end_s=3,
                        draw_easing="linear")
    assert draw_progress(a, 1) == 0  # t = 0 s
    assert draw_progress(a, 11) == 0  # t = 1 s
    assert draw_progress(a, 21) == pytest.approx(0.5)  # t = 2 s
    assert draw_progress(a, 31) == 1 and draw_progress(a, 40) == 1
    assert np.all(np.diff(progress_table(a)) >= 0)
    a.draw = False
    assert np.all(progress_table(a) == 1)


def test_arc_fraction():
    pts = np.array([[0, 0, 0], [1, 0, 0], [1, 3, 0]], dtype=float)
    np.testing.assert_allclose(arc_fraction(pts), [0, 0.25, 1])


def _doc():
    return load_document("examples/rosette.json")


def test_video_document_has_video_pixels():
    doc = _doc()
    doc.background.mode = "transparent"
    doc.animation.width_px, doc.animation.height_px = 1080, 1920
    v = video_document(doc)
    assert v.output.pixels == (1080, 1920)
    assert v.output.engine == doc.animation.engine
    assert v.output.render_samples == doc.animation.render_samples
    assert v.background.mode == "color"
    assert doc.output.paper == "A2" and doc.background.mode == "transparent"  # Original bleibt


def test_roundtrip_and_old_files():
    doc = _doc()
    doc.animation.orbit = "camera"
    doc.animation.draw = True
    assert from_json(to_json(doc)).to_dict() == doc.to_dict()
    data = doc.to_dict()
    data["animation"] = None  # Dateien aus der Zeit des Platzhalters
    assert SpiroDocument.from_dict(data).animation == AnimationParams()


@pytest.mark.parametrize("change, message", [
    ({"width_px": 3841}, "animation.width_px"),
    ({"fps": 0}, "animation.fps"),
    ({"orbit": "spirale"}, "animation.orbit"),
    ({"draw_start_s": 5, "draw_end_s": 2}, "animation.draw_end_s"),
    ({"file": "gif"}, "animation.file"),
    ({"tempo": 1}, "animation: unbekannte"),
])
def test_invalid_animation(change, message):
    data = _doc().to_dict()
    data["animation"] = {**data["animation"], **change}
    with pytest.raises(ParameterError, match=message):
        SpiroDocument.from_dict(data)


def test_video_paths(tmp_path):
    doc = _doc()
    doc.created = "2026-12-01T21:00:00+01:00"
    p = video_paths(doc, tmp_path)
    assert p["video"].name == "2026-12-01_2100_rosette.mp4"
    assert p["frames"].name == "2026-12-01_2100_rosette_bilder"
    assert p["params"].suffix == ".json"


# --------------------------------------------------------------------------- Morphen

from spiro3d import (  # noqa: E402
    Circle,
    EpicycleParams,
    align,
    morph_geometry,
    morph_pair,
    morph_weight,
    resample_closed,
    weight_table,
)


def _morph_doc(**anim):
    doc = _doc()
    doc.sampling.points = 2000
    a = doc.animation
    a.morph = True
    a.morph_to = load_document("examples/kleeblatt-spule.json").geometry.to_dict()
    for k, v in anim.items():
        setattr(a, k, v)
    a.validate()
    return doc


def test_resample_closed_is_even():
    t = np.linspace(0, 2 * np.pi, 997, endpoint=False) ** 1.5 / (2 * np.pi) ** 0.5
    pts = np.stack([np.cos(t), np.sin(t), 0 * t], axis=1)
    r = resample_closed(pts, 200)
    seg = np.linalg.norm(np.diff(np.vstack([r, r[:1]]), axis=0), axis=1)
    assert seg.std() / seg.mean() < 0.01


def test_align_finds_shift_and_direction():
    t = np.linspace(0, 2 * np.pi, 1000, endpoint=False)
    a = np.stack([np.cos(t), np.sin(2 * t), 0.3 * np.sin(3 * t)], axis=1)
    b = np.roll(a[::-1], 123, axis=0)
    np.testing.assert_allclose(align(a, b), a, atol=0.02)


def test_morph_endpoints_and_closed_curves():
    doc = _morph_doc()
    pair = morph_pair(doc)
    assert pair.start.shape == pair.end.shape == (2000, 3)
    g0 = morph_geometry(doc, pair, 0.0)
    np.testing.assert_allclose(g0.points, pair.start)
    mid = morph_geometry(doc, pair, 0.5)
    np.testing.assert_allclose(mid.points, (pair.start + pair.end) / 2)
    assert mid.mesh.vertices.shape == g0.mesh.vertices.shape  # gleiche Topologie je Bild
    # Ziel ist wirklich die Zielfigur: Punkte liegen auf der Kleeblatt-Spule
    target = doc.animation.morph_geometry()
    dense = target.evaluate(np.linspace(0, target.period(), 200000, endpoint=False))
    sample = pair.end[::97]
    d = np.min(np.linalg.norm(sample[:, None, :] - dense[None, ::10, :], axis=2), axis=1)
    assert d.max() < 0.02


def test_morph_weight_timeline():
    doc = _morph_doc(duration_s=4, fps=10, morph_start_s=1, morph_end_s=3, morph_easing="linear")
    a = doc.animation
    assert morph_weight(a, 1) == 0 and morph_weight(a, 21) == pytest.approx(0.5)
    assert morph_weight(a, 31) == 1 and morph_weight(a, 40) == 1
    a.morph_return = True
    assert morph_weight(a, 21) == pytest.approx(1.0) and morph_weight(a, 31) == 0
    assert morph_weight(a, 16) == pytest.approx(0.5)
    a.morph = False
    assert np.all(weight_table(a) == 0)


def test_morph_parameters():
    doc = _morph_doc()
    data = doc.to_dict()
    assert data["animation"]["morph_to"]["mode"] == "rolling"
    assert from_json(to_json(doc)).to_dict() == data
    bad = dict(data)
    bad["animation"] = {**data["animation"], "morph_to": None}
    with pytest.raises(ParameterError, match="animation.morph_to"):
        SpiroDocument.from_dict(bad)
    bad["animation"] = {**data["animation"], "morph_to": {"mode": "epicycles", "circles": []}}
    with pytest.raises(ParameterError, match="animation.morph_to"):
        SpiroDocument.from_dict(bad)
    bad["animation"] = {**data["animation"], "morph_to": {"mode": "rolling", "pen": -1}}
    with pytest.raises(ParameterError, match="animation.morph_to"):
        SpiroDocument.from_dict(bad)
    # morph_to darf auch ohne morph = true gespeichert sein (Ziel gemerkt, aber aus)
    ok = dict(data)
    ok["animation"] = {**data["animation"], "morph": False}
    assert SpiroDocument.from_dict(ok).animation.morph_to is not None
