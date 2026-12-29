import json

from harness import tools


class FakeResponse:
    status_code = 200

    def __init__(self, payload):
        self.payload = payload

    def json(self):
        return self.payload


GEO = {
    "results": [{
        "name": "北京",
        "admin1": "北京市",
        "country": "中国",
        "latitude": 39.9075,
        "longitude": 116.39723,
        "timezone": "Asia/Shanghai",
    }]
}

FORECAST = {
    "timezone": "Asia/Shanghai",
    "current": {
        "time": "2026-12-29T20:00",
        "temperature_2m": -1.0,
        "relative_humidity_2m": 40,
        "apparent_temperature": -4.0,
        "weather_code": 0,
        "wind_speed_10m": 5.8,
    },
    "daily": {
        "time": ["2026-12-29", "2026-12-30", "2026-12-31"],
        "weather_code": [0, 1, 61],
        "temperature_2m_max": [6.0, 5.0, 3.0],
        "temperature_2m_min": [-6.0, -7.0, -4.0],
        "precipitation_probability_max": [0, 10, 80],
        "wind_speed_10m_max": [12.0, 9.0, 15.0],
    },
}


def _install(monkeypatch, calls=None):
    tools._GEO_CACHE.clear()
    tools._WEATHER_CACHE.clear()

    def fake_get(url, **kwargs):
        if calls is not None:
            calls.append((url, kwargs.get("params")))
        return FakeResponse(GEO if "geocoding" in url else FORECAST)

    monkeypatch.setattr(tools.requests, "get", fake_get)


def test_weather_city(monkeypatch):
    calls = []
    _install(monkeypatch, calls)
    data = json.loads(tools.dispatch("weather_forecast", {"location": "北京"}))

    assert data["source"] == "Open-Meteo"
    assert data["location"]["name"] == "北京"
    assert data["location"]["country"] == "中国"
    assert data["current"]["weather"] == "晴"
    assert data["current"]["temperature_c"] == -1.0
    assert data["current"]["humidity_percent"] == 40
    assert len(data["daily"]) == 3
    assert data["daily"][0]["date"] == "2026-12-29"
    assert data["daily"][0]["temperature_max_c"] == 6.0
    assert data["daily"][1]["weather"] == "大部分晴朗"
    assert data["daily"][2]["weather"] == "小雨"
    assert any("geocoding-api" in url for url, _ in calls)
    assert any("api.open-meteo.com" in url for url, _ in calls)


def test_weather_coordinates_and_days(monkeypatch):
    calls = []
    _install(monkeypatch, calls)
    data = json.loads(tools.dispatch("weather_forecast", {
        "latitude": 39.9075,
        "longitude": 116.39723,
        "days": 2,
    }))

    assert data["location"]["name"] == "39.9075,116.3972"
    assert len(data["daily"]) == 2
    assert len(calls) == 1
    assert "forecast" in calls[0][0]


def test_weather_cache(monkeypatch):
    calls = []
    _install(monkeypatch, calls)
    first = tools.dispatch("weather_forecast", {"location": "北京"})
    second = tools.dispatch("weather_forecast", {"location": "北京"})

    assert first == second
    assert sum("forecast" in url for url, _ in calls) == 1


def test_weather_errors(monkeypatch):
    _install(monkeypatch)
    assert tools.dispatch("weather_forecast", {}).startswith("ERROR:")
    assert tools.dispatch("weather_forecast", {"location": "北京", "days": 0}).startswith("ERROR:")
    assert tools.dispatch("weather_forecast", {"latitude": 39.9}).startswith("ERROR:")
    assert tools.dispatch("weather_forecast", {"latitude": 999, "longitude": 0}).startswith("ERROR:")
