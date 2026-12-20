"""Tab 3. Golden values by hand, and the known true values the example generator used (truth.json)."""
import json
import math

import numpy as np
import pandas as pd
import pytest

from conftest import EXAMPLES
from logic import flight
from logic.constants import FLIGHT_DEFAULTS, G

TRUTH = json.loads((EXAMPLES / "truth.json").read_text())


def test_ground_pressure_gives_zero_height():
    assert flight.altitude(101325.0, 101325.0) == pytest.approx(0.0)


def test_height_for_1000_pa_below_ground():
    # by hand: 44330.8 · (1 − (100325 / 101325)^0.190263) = 83.6 m
    assert float(flight.altitude(100325.0, 101325.0)) == pytest.approx(83.6, abs=0.05)


def test_constant_descent_rate_gives_constant_speed():
    t = np.arange(0, 20, 0.1)
    h = 100 - 3.5 * t
    v = flight.vertical_speed(t, h, 1.0)
    assert np.nanmax(np.abs(v[10:-10] - 3.5)) < 1e-9


def _event(t, a_x, threshold=0.5):
    accel = pd.DataFrame({"time": t, "x": a_x, "y": 0.0, "z": 0.0})
    return flight.event_metrics(accel, (t[0] + 0.6, t[-1]), 1.0, {**FLIGHT_DEFAULTS, "threshold_g": threshold})


def test_constant_2g_for_a_tenth_of_a_second():
    t = np.arange(0, 1.0, 1e-4)
    a = np.where((t >= 0.7) & (t < 0.8), 2.0, 0.0)
    # by hand: Δv = 2 · 9.80665 · 0.1 = 1.961 m/s
    assert _event(t, a)["dv"] == pytest.approx(1.961, abs=0.003)


def test_half_sine_pulse():
    peak_g, duration = 40.0, 0.012
    t = np.arange(0, 1.0, 1e-5)
    a = np.where((t >= 0.7) & (t <= 0.7 + duration), peak_g * np.sin(np.pi * (t - 0.7) / duration), 0.0)
    # formula: Δv = 2 · A · T / π
    assert _event(t, a)["dv"] == pytest.approx(2 * peak_g * G * duration / math.pi, rel=1e-3)
    assert _event(t, a)["peak_g"] == pytest.approx(peak_g, rel=1e-3)


@pytest.mark.parametrize("flight_id", ["F01", "F02", "F03"])
def test_phases_found_within_0_2_s(flight_id):
    r = flight.analyze_flight(EXAMPLES / f"{flight_id}_accel.csv", EXAMPLES / f"{flight_id}_pressure.csv")
    truth = TRUTH[flight_id]
    for name in ("release", "opening", "impact"):
        assert r["times"][name] == pytest.approx(truth[name], abs=0.2), name


@pytest.mark.parametrize("flight_id", ["F01", "F02", "F03"])
def test_impact_dv_matches_the_descent_speed(flight_id):
    r = flight.analyze_flight(EXAMPLES / f"{flight_id}_accel.csv", EXAMPLES / f"{flight_id}_pressure.csv")
    assert r["impact"]["dv"] == pytest.approx(r["descent_speed"], rel=0.10)
    assert r["crosscheck"]["ok"]
    assert r["impact"]["peak_g"] == pytest.approx(TRUTH[flight_id]["impact_g"], rel=0.05)
    assert r["descent_speed"] == pytest.approx(TRUTH[flight_id]["descent_speed"], rel=0.05)


def test_file_with_and_without_header_gives_the_same_result(tmp_path):
    accel = pd.read_csv(EXAMPLES / "F01_accel.csv")           # F01 has a header row
    accel.to_csv(tmp_path / "no_header.csv", header=False, index=False)
    with_header = flight.read_accel(EXAMPLES / "F01_accel.csv")
    without = flight.read_accel(tmp_path / "no_header.csv")
    pd.testing.assert_frame_equal(with_header, without)


def test_manual_phase_boundary_is_used_and_the_automatic_one_kept():
    r = flight.analyze_flight(EXAMPLES / "F02_accel.csv", EXAMPLES / "F02_pressure.csv", manual={"release": 119.5})
    assert r["times"]["release"] == 119.5
    assert r["auto_times"]["release"] == pytest.approx(TRUTH["F02"]["release"], abs=0.2)


def test_pressure_in_wrong_units_is_refused(tmp_path):
    path = tmp_path / "p.csv"
    pd.DataFrame({"t": np.arange(20.0), "p": np.full(20, 990.0)}).to_csv(path, index=False)   # hPa, not Pa
    with pytest.raises(ValueError, match="Pa"):
        flight.read_pressure(path)
