"""Tab 2. Expected values by hand or from the known parameters used to make the data."""
import math

import numpy as np
import pandas as pd
import pytest

from conftest import EXAMPLES, ROOT
from logic import hemolysis, storage


@pytest.fixture
def literature():
    return storage.load_literature(ROOT / "data" / "literature_storage_curve.csv")


def test_interpolation_returns_the_literature_values(literature):
    expected, _ = storage.expected_curve(literature, "interp", "Series A")
    rows = literature[literature["source"] == "Series A"]
    assert expected(rows["day"].to_numpy()) == pytest.approx(rows["hemolysis_mean"].to_numpy())
    # half way between day 7 (0.177) and day 14 (0.231), by hand: 0.204
    assert float(expected(10.5)) == pytest.approx(0.204)


def test_curve_fit_recovers_known_parameters():
    a, b, tau = 0.09, 0.33, 24.0
    days = np.array([0, 1, 3, 7, 14, 21, 28, 35, 42], dtype=float)
    values = a + b * (1 - np.exp(-days / tau))
    fit = storage.fit_curve(days, values)
    assert fit["a"] == pytest.approx(a, rel=0.01)
    assert fit["b"] == pytest.approx(b, rel=0.01)
    assert fit["tau"] == pytest.approx(tau, rel=0.01)
    assert fit["r2"] == pytest.approx(1.0, abs=1e-6)


def test_excess_for_a_hand_made_unit():
    measurements = pd.DataFrame({"ID": ["U1"], "group": ["drone"], "day": [2.0], "hemolysis": [0.50]})
    units = pd.DataFrame({"ID": ["U1"], "storage_age_days": [10.0], "flight_id": ["F01"]})
    table, missing = storage.excess_table(measurements, units, lambda d: 0.01 * np.asarray(d))
    # age on that day 10 + 2 = 12 → expected 0.12 → excess 0.50 − 0.12 = 0.38
    assert table.loc[0, "age_on_day"] == 12
    assert table.loc[0, "excess"] == pytest.approx(0.38)
    assert missing == []


def test_units_missing_from_the_table_are_reported():
    measurements = pd.DataFrame({"ID": ["U1", "U2"], "group": ["a", "a"], "day": [0.0, 0.0], "hemolysis": [0.3, 0.3]})
    units = pd.DataFrame({"ID": ["U1"], "storage_age_days": [5.0], "flight_id": [""]})
    table, missing = storage.excess_table(measurements, units, lambda d: 0 * np.asarray(d))
    assert len(table) == 1 and missing == ["U2"]


def test_example_files_show_the_known_excess(literature):
    result = storage.analyze_storage(hemolysis.long_table(EXAMPLES / "hemolysis_example.csv"),
                                     storage.load_units(EXAMPLES / "units_example.csv"), literature)
    summary = result["summary"].set_index(["group", "day"])
    assert result["control_group"] == "control"
    assert abs(summary.loc[("control", 2.0), "mean"]) < 0.05           # no excess in the control group
    assert summary.loc[("drone + parachute", 2.0), "p"] < 0.001         # clear excess after the flight


def test_too_few_flights_gives_a_warning():
    table = pd.DataFrame({"ID": ["1", "2", "3"], "group": ["d"] * 3, "day": [2.0] * 3, "flight_id": ["A", "B", "C"],
                          "excess": [0.1, 0.2, 0.3]})
    link = storage.flight_link(table, {"A": {"impact_g": 10}, "B": {"impact_g": 20}, "C": {"impact_g": 30}})
    assert link["rho"] == pytest.approx(1.0)
    assert "3 flights" in link["warning"]
