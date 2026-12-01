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
