import numpy as np
import pytest

from lightsync.color import Smoother, distance, dominant_colour, shape, to_white


def solid(rgb, h=8, w=8):
    return np.full((h, w, 3), rgb, dtype=np.uint8)


def test_solid_frame_returns_its_colour():
    for mode in ("vivid", "average"):
        assert dominant_colour(solid((200, 40, 10)), mode) == pytest.approx((200, 40, 10), abs=0.5)


def test_black_frame_is_black_not_nan():
    assert dominant_colour(solid((0, 0, 0)), "vivid") == (0.0, 0.0, 0.0)


def test_vivid_prefers_saturated_pixels_over_grey():
    frame = solid((128, 128, 128))
    frame[:2] = (255, 0, 0)  # a quarter of the frame is pure red
    r, g, b = dominant_colour(frame, "vivid")
    ar, ag, ab = dominant_colour(frame, "average")
    assert r - g > ar - ag  # redder than the plain mean
    assert g == pytest.approx(b)


def test_vivid_brightness_tracks_whole_frame():
    frame = solid((0, 0, 0), 10, 10)
    frame[0, 0] = (255, 0, 0)  # one bright pixel on a black screen
    assert max(dominant_colour(frame, "vivid")) < 10


def test_unknown_mode_rejected():
    with pytest.raises(ValueError):
        dominant_colour(solid((1, 2, 3)), "nope")


def test_shape_applies_brightness_floor_and_ceiling():
    assert max(shape((0, 0, 0), 1.0, 0.1, 1.0)) == pytest.approx(25.5)
    assert max(shape((255, 255, 255), 1.0, 0.1, 0.5)) == pytest.approx(127.5)


def test_shape_saturation_boost_is_clamped():
    r, g, b = shape((255, 128, 128), 10.0, 0.0, 1.0)
    assert (r, g, b) == pytest.approx((255, 0, 0))


def test_to_white_warm_and_cool():
    assert to_white((255, 120, 0))[1] == 0
    assert to_white((0, 120, 255))[1] == 100
    assert to_white((0, 0, 0)) == (1, 50)


def test_smoother_converges_and_first_value_is_immediate():
    s = Smoother(0.25)
    assert s.update((100, 100, 100), 0.1) == (100, 100, 100)
    v = s.update((200, 200, 200), 0.25)
    assert 100 < v[0] < 200
    for _ in range(50):
        v = s.update((200, 200, 200), 0.25)
    assert distance(v, (200, 200, 200)) < 0.01


def test_smoother_disabled():
    s = Smoother(0)
    s.update((0, 0, 0), 0.1)
    assert s.update((255, 0, 0), 0.1) == (255, 0, 0)


def test_shape_gamma_lifts_midtones_only():
    assert max(shape((64, 64, 64), 1.0, 0.0, 1.0, gamma=0.5)) == pytest.approx(127.75, abs=0.5)
    assert max(shape((255, 255, 255), 1.0, 0.0, 1.0, gamma=0.5)) == pytest.approx(255)
