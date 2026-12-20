"""Web routes: every tab opens, the example buttons work, bad input gives a clear message."""
import io
import json

import pytest

import app as web
from conftest import FIXTURES


@pytest.fixture
def client(tmp_path):
    web.app.config.update(TESTING=True, UPLOAD_FOLDER=tmp_path / "uploads", WEATHER_LOG_FOLDER=tmp_path / "log")
    web.WEATHER_CACHE.clear()
    saved = json.loads((FIXTURES / "weather_calm.json").read_text())
    web.app.config["WEATHER_FETCH"] = lambda url: saved          # never the real internet
    yield web.app.test_client()
    web.app.config["WEATHER_FETCH"] = web.weather.download


@pytest.mark.parametrize("path", ["/hemolysis", "/storage", "/flight", "/drop", "/weather"])
def test_each_tab_opens(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert b"Something went wrong" not in response.data


@pytest.mark.parametrize("path, data", [
    ("/hemolysis", {"example": "1", "alpha": "0.05"}),
    ("/storage", {"example": "1", "method": "fit"}),
    ("/flight", {"source": "example", "example_flight": "F03"}),
    ("/drop", {"calibrate_from": "F02"}),
])
def test_example_buttons(client, path, data):
    response = client.post(path, data=data)
    assert response.status_code == 200
    assert b"Something went wrong" not in response.data
    assert b"chart-data" in response.data or b"plot-data" in response.data


def test_wrong_file_type_gives_a_clear_message(client):
    response = client.post("/hemolysis", data={"alpha": "0.05", "file": (io.BytesIO(b"not a csv"), "photo.png")},
                           content_type="multipart/form-data")
    assert response.status_code == 200
    assert b"must be a .csv file" in response.data


def test_bad_number_gives_a_clear_message(client):
    response = client.post("/drop", data={"mass": "heavy"})
    assert b"must be a number" in response.data


def test_weather_update_saves_the_download(client, tmp_path):
    response = client.post("/weather", data={"start": "31.25, 34.79", "drop": "31.35, 34.87", "hour": "10"},
                           headers={"X-Partial": "1"})
    assert response.status_code == 200
    data = response.get_json()
    assert "GO" in data["html"] and data["map"]["drop"] == [31.35, 34.87]
    log = (tmp_path / "log" / "weather_log.csv").read_text().splitlines()
    assert len(log) == 1 + 2 * 24                                   # header + 24 hours × 2 points


def test_weather_tab_without_internet(client):
    def offline(url):
        raise OSError("no internet")
    web.app.config["WEATHER_FETCH"] = offline
    response = client.get("/weather")
    assert response.status_code == 200
    assert b"Could not get the weather" in response.data
    assert b"example data" in response.data


def test_recalculate_without_a_point(client):
    response = client.post("/hemolysis/recalculate",
                           json={"upload_id": "example", "alpha": 0.05, "excluded_points": [["501", 1, "test"]]})
    assert response.status_code == 200
    assert "summary_html" in response.get_json()
