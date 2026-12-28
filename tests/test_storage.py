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
    # one point per flight, and with 3 flights the exact p is 2 of the 3! = 6 pairings (ρ = +1 or −1)
    assert link["n_flights"] == 3
    assert len(link["flights"]) == 3
    assert link["p"] == pytest.approx(2 / 6)
    assert link["p_method"] == "exact permutation"


def test_units_of_one_flight_are_averaged_before_the_correlation():
    # 3 flights × 2 units; by hand the flight means are 0.15, 0.325, 0.55
    table = pd.DataFrame({"ID": range(6), "group": "g", "day": 2.0, "flight_id": list("AABBCC"),
                          "excess": [0.1, 0.2, 0.3, 0.35, 0.5, 0.6]})
    link = storage.flight_link(table, {"A": {"impact_g": 10}, "B": {"impact_g": 20}, "C": {"impact_g": 30}})
    means = {f["flight_id"]: f["mean_excess"] for f in link["flights"]}
    assert means == pytest.approx({"A": 0.15, "B": 0.325, "C": 0.55})
    assert link["n_units"] == 6 and link["n_flights"] == 3
    # unit-level Spearman would wrongly use n = 6 and give p < 0.05; per flight p stays 1/3
    assert link["p"] > 0.3


def test_exact_spearman_p_matches_counting_by_hand():
    # 4 points in the same order: only the identical and the reversed pairing reach |ρ| = 1 → p = 2 / 4! = 1/12
    rho, p, method = storage.spearman_test([1, 2, 3, 4], [5, 6, 7, 8])
    assert rho == pytest.approx(1.0)
    assert p == pytest.approx(2 / 24)
    assert method == "exact permutation"
