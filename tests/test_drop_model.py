"""Tab 4. Golden values from formulas worked out by hand."""
import math

import pytest

from logic import drop_model
from logic.constants import G


def test_no_drag_after_one_second():
    p = drop_model.settings(box_cd=1e-12, diameter=0)
    profile = drop_model.fall_profile(p, 4.903325)
    # v = g·t = 9.807 m/s, x = g·t²/2 = 4.903 m, reached at t = 1 s
    assert profile["t_end"] == pytest.approx(1.0, abs=1e-4)
    assert profile["v"][-1] == pytest.approx(9.807, abs=1e-3)


def test_long_fall_reaches_terminal_velocity():
    p = drop_model.settings(height=400, t_open=3)
    r = drop_model.simulate(p)
    cda = 1.05 * 0.06 + 1.5 * math.pi * 1.2 ** 2 / 4
    v_t = math.sqrt(2 * 3.0 * G / (1.225 * cda))       # formula by hand
    assert r["v_impact"] == pytest.approx(v_t, rel=0.01)


def test_impact_pulse():
    hit = drop_model.impact(4.0, 0.05)
    # mean a = v² / (2 s) = 160 m/s² (16.3 g); Δt = 2 s / v = 25 ms
    assert hit["a_mean"] == pytest.approx(160.0)
    assert hit["a_mean"] / G == pytest.approx(16.3, abs=0.05)
    assert hit["duration"] == pytest.approx(0.025)


def test_calibration_gives_the_measured_descent_speed_back():
    p = drop_model.settings()
    new, _ = drop_model.calibrate(p, 4.2, impact_g=40.0, opening_g=12.0)
    v_t = drop_model.terminal_velocity(p["mass"], drop_model.box_cda(new) + drop_model.parachute_cda(new), p["rho"])
    assert v_t == pytest.approx(4.2, rel=1e-6)
    assert drop_model.impact(4.2, new["stop_distance"])["g_peak"] == pytest.approx(40.0, rel=1e-6)
    assert drop_model.simulate({**new, "height": 400})["open_peak_g"] == pytest.approx(12.0, abs=0.05)


def test_parachute_not_open_in_time():
    r = drop_model.simulate(drop_model.settings(height=50, t_open=7))
    assert not r["opened"]
    assert r["status"] == "failed"


def test_outside_the_calibrated_range():
    r = drop_model.check({"opened": True, "v_impact": 10.0}, calibrated_speed=3.8)
    assert r["status"] == "outside"


def test_bad_setting_gives_a_clear_error():
    with pytest.raises(ValueError, match="mass"):
        drop_model.settings(mass=0)
