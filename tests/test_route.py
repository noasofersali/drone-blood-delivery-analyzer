"""Tab 5 geometry and physics. Golden values by hand."""
import math

import pytest

from logic import route


def test_one_degree_of_latitude():
    assert route.haversine_km((31.0, 34.8), (32.0, 34.8)) == pytest.approx(111.19, abs=0.01)


def test_bearing_north_and_east():
    assert route.bearing_deg((31.0, 34.8), (32.0, 34.8)) == pytest.approx(0.0, abs=1e-9)
    assert route.bearing_deg((0.0, 10.0), (0.0, 11.0)) == pytest.approx(90.0, abs=1e-9)


def test_wind_from_the_north_flying_north():
    head, cross = route.wind_components(7.0, 0.0, 0.0)
    assert head == pytest.approx(7.0) and cross == pytest.approx(0.0, abs=1e-12)


def test_cooling_limit():
    t, limit = route.cooling_limit(30.0, 4.0, 60.0)
    assert limit == 10
    assert t == pytest.approx(60 * math.log(26 / 20))   # 15.7 min
    assert t == pytest.approx(15.7, abs=0.05)


def test_no_limit_when_the_air_is_in_range():
    assert route.cooling_limit(6.0) == (math.inf, None)


def test_vector_mean_of_opposite_winds():
    speed, _ = route.mean_wind([(5.0, 90.0), (5.0, 270.0)])
    assert speed == pytest.approx(0.0, abs=1e-12)


def test_vector_mean_keeps_the_direction():
    speed, direction = route.mean_wind([(4.0, 350.0), (4.0, 10.0)])
    assert direction == pytest.approx(0.0, abs=1e-9) or direction == pytest.approx(360.0, abs=1e-9)
    assert speed == pytest.approx(4.0 * math.cos(math.radians(10)))


def test_drift():
    d = route.drift(200.0, 4.0, 6.0, 0.0)          # 6 m/s from the north, 200 m at 4 m/s
    assert d["time"] == pytest.approx(50.0)
    assert d["distance"] == pytest.approx(300.0)
    assert d["north"] == pytest.approx(-300.0) and d["east"] == pytest.approx(0.0, abs=1e-9)


def test_air_density():
    assert route.air_density(101325.0, 15.0) == pytest.approx(1.225, abs=0.001)


def test_bad_position_text():
    with pytest.raises(ValueError, match="latitude, longitude"):
        route.parse_point("north of the base")
