"""Tab 5 weather and rules, with saved responses: no internet needed."""
import csv
import json
import math
from datetime import date

import pytest

from conftest import FIXTURES
from logic import weather

START, DROP = (31.25, 34.79), (31.35, 34.87)
DAY = date(2026, 12, 22)


def hours(name):
    return weather.parse_hourly(json.loads((FIXTURES / name).read_text()), 120)


def calm_hour(hour=10, **changes):
    return {"hour": hour, "time": f"2026-12-22T{hour:02d}:00", "temperature": 15.0, "wind": 0.0, "wind_dir": 0.0,
            "estimated": False, "gust": 0.0, "rain": 0.0, "pressure": 100000.0, **changes}


def test_gusts_above_the_limit_give_no_go():
    gusty = hours("weather_gusty.json")
    plan = weather.evaluate_hour(gusty[11], gusty[11], START, DROP)
    assert not plan["go"]
    assert "gusts" in plan["failed"]


def test_calm_weather_gives_go():
    calm = hours("weather_calm.json")
    plan = weather.evaluate_hour(calm[11], calm[11], START, DROP)
    assert plan["go"], plan["failed"]


def test_route_too_long_for_the_battery():
    start = (31.0, 34.8)
    drop = (31.0 + 20 / 111.19, 34.8)               # 20 km north
    plan = weather.evaluate_hour(calm_hour(), calm_hour(), start, drop)
    assert plan["flight_min"] == pytest.approx(22.2, abs=0.05)   # 20,000 m / 15 m/s = 22.2 min > 21 min
    assert plan["failed"] == ["reach"]


def test_next_go_hour():
    day = [calm_hour(h, wind=14.0 if h < 13 else 3.0, gust=16.0 if h < 13 else 5.0) for h in range(24)]
    assert not weather.evaluate_hour(day[10], day[10], START, DROP)["go"]
    assert weather.next_go_hour(day, day, 10, start=START, drop=DROP) == 13


def test_saving_a_download(tmp_path):
    raw = json.loads((FIXTURES / "weather_calm.json").read_text())
    got = {"fetched_at": "2026-12-20 10:00", "source": "forecast", "height": 120, "raw": raw,
           "hours": weather.parse_hourly(raw, 120)}
    log_path, raw_path, n = weather.save_log(tmp_path, got, "drop", *DROP)
    with log_path.open() as f:
        rows = list(csv.DictReader(f))
    assert n == 24 and len(rows) == 24
    assert list(rows[0]) == weather.LOG_COLUMNS
    assert all(row[col] != "" for row in rows for col in weather.LOG_COLUMNS)
    assert json.loads(raw_path.read_text()) == raw


def test_date_routing():
    today = date(2026, 12, 20)
    assert weather.choose_source(date(2026, 9, 11), today) == ("archive", 100)      # 100 days ago
    assert weather.choose_source(date(2026, 12, 21), today) == ("forecast", 120)    # tomorrow
    with pytest.raises(ValueError, match="16 days"):
        weather.choose_source(date(2027, 1, 9), today)                              # 20 days ahead


def test_no_request_for_a_date_too_far_ahead():
    calls = []
    with pytest.raises(ValueError):
        weather.get_day(*DROP, date(2027, 1, 9), today=date(2026, 12, 20), fetch=calls.append)
    assert calls == []


def test_archive_url_asks_for_100_m():
    url = weather.build_url(31.25, 34.79, date(2026, 9, 1), "archive", 100)
    assert url.startswith(weather.ARCHIVE_URL) and "wind_speed_100m" in url and "wind_speed_unit=ms" in url


def test_empty_120_m_wind_is_estimated():
    raw = json.loads((FIXTURES / "weather_calm.json").read_text())
    raw["hourly"]["wind_speed_120m"] = [None] * 24
    h = weather.parse_hourly(raw, 120)[10]
    v10 = raw["hourly"]["wind_speed_10m"][10]
    assert h["estimated"]
    assert h["wind"] == pytest.approx(v10 * (120 / 10) ** 0.14)


def test_no_internet_gives_example_data_without_a_crash():
    def offline(url):
        raise OSError("no internet")
    got = weather.get_day(*DROP, DAY, today=date(2026, 12, 20), fetch=offline)
    assert not got["live"] and got["source"] == "example"
    assert "Could not get the weather" in got["message"]
    assert len(got["hours"]) == 24


def test_both_points_in_one_request():
    calm = json.loads((FIXTURES / "weather_calm.json").read_text())
    gusty = json.loads((FIXTURES / "weather_gusty.json").read_text())
    urls = []
    def fetch(url):
        urls.append(url)
        return [calm, gusty]                       # Open-Meteo answers with one entry per point
    start, drop = weather.get_days([START, DROP], DAY, ["start", "drop"], today=date(2026, 12, 20), fetch=fetch)
    assert len(urls) == 1 and "latitude=31.2500,31.3500" in urls[0]
    assert start["live"] and drop["live"]
    assert start["hours"][11]["gust"] == calm["hourly"]["wind_gusts_10m"][11]
    assert drop["hours"][11]["gust"] == gusty["hourly"]["wind_gusts_10m"][11]
