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


# ---------------------------------------------------------------------------
# Files shared between tabs
# ---------------------------------------------------------------------------
def _hemolysis_csv():
    from conftest import EXAMPLES
    return (EXAMPLES / "hemolysis_example.csv").read_bytes()


def test_file_uploaded_in_tab_1_is_used_in_tab_2_without_a_new_upload(client):
    from conftest import EXAMPLES
    client.post("/hemolysis", data={"alpha": "0.05", "file": (io.BytesIO(_hemolysis_csv()), "my_units.csv")},
                content_type="multipart/form-data")
    page = client.get("/storage")
    assert b"my_units.csv" in page.data and b"chosen in Tab 1" in page.data
    # only the units table is uploaded in Tab 2; the hemolysis file comes from Tab 1
    response = client.post("/storage", data={"method": "fit", "units": (
        io.BytesIO((EXAMPLES / "units_example.csv").read_bytes()), "units.csv")}, content_type="multipart/form-data")
    assert b"Something went wrong" not in response.data
    assert b"my_units.csv + units.csv" in response.data


def test_tab_shows_results_again_when_you_come_back(client):
    client.post("/flight", data={"source": "example", "example_flight": "F03"})
    client.get("/drop")
    page = client.get("/flight")
    assert b"Flight F03" in page.data and b"chart-data" in page.data
    client.post("/hemolysis", data={"example": "1", "alpha": "0.05"})
    assert b"plot-data" in client.get("/hemolysis").data


def test_tab_2_without_a_units_table_asks_for_it(client):
    client.post("/hemolysis", data={"alpha": "0.05", "file": (io.BytesIO(_hemolysis_csv()), "mine.csv")},
                content_type="multipart/form-data")
    response = client.post("/storage", data={"method": "fit"}, content_type="multipart/form-data")
    assert b"Please choose the units table" in response.data


# ---------------------------------------------------------------------------
# CSV downloads
# ---------------------------------------------------------------------------
def _csv(response):
    import pandas as pd
    assert response.status_code == 200 and response.mimetype == "text/csv"
    assert "attachment" in response.headers["Content-Disposition"]
    return pd.read_csv(io.StringIO(response.data.decode()))


def test_tab_2_downloads(client):
    client.post("/storage", data={"example": "1", "method": "fit"})
    units = _csv(client.get("/storage/units.csv"))
    assert len(units) == 24 * 3                                       # 24 units × 3 days
    row = units.iloc[0]
    assert row["excess_pct"] == pytest.approx(row["hemolysis_pct"] - row["expected_pct"], abs=1e-5)
    groups = _csv(client.get("/storage/groups.csv"))
    assert set(groups["group"]) == {"control", "drone", "drone + parachute"}
    flights = _csv(client.get("/storage/flights.csv"))
    assert list(flights["flight"]) == ["F03", "F01", "F02"]           # sorted by impact peak
    assert flights["n_units"].sum() == 16


def test_tab_2_download_before_analysis_explains(client):
    response = client.get("/storage/units.csv")
    assert response.status_code == 400 and b"Tab 2 first" in response.data


def test_flights_download(client):
    table = _csv(client.get("/flight/flights.csv"))
    assert {"F01", "F02", "F03"} <= set(table["flight"])
    assert "impact_dv_ms" in table and "wind_ms" in table


def test_weather_download_has_every_hour(client):
    table = _csv(client.get("/weather/hours.csv", query_string={"start": "31.25, 34.79", "drop": "31.35, 34.87"}))
    assert list(table["hour"]) == list(range(24))
    assert table["go"].dtype == bool
