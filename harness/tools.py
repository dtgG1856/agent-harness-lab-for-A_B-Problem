import os, re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import json
import time
from urllib.parse import quote
import requests

from pathlib import Path

MAX_LINES = 200
MAX_GREP_MATCHES = 50
MAX_CHARS = 4000

def add(a, b):
    return str(a + b)

def now_time(tz=None):
    """当前时间，ISO 8601；tz 为 IANA 时区名，省略则用系统本地时区。"""
    if tz:
        return datetime.now(ZoneInfo(tz)).isoformat()
    return datetime.now().astimezone().isoformat()

def _safe(rel, root=None):
    if not root:
        raise ValueError("root is required")
    base = Path(root).resolve()
    p = (base / rel).resolve()
    if not p.is_relative_to(base):
        raise ValueError(f"path escapes repo: {rel}")
    return str(p)

def read_file(path, start=1, end=None, root=None):
    try:
        p = _safe(path, root=root)
        with open(p, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
        if start < 1:
            start = 1
        if start > len(lines):
            return f"ERROR: start={start} beyond EOF (file has {len(lines)} lines)"
        if end is None or end < start:
            end = start + MAX_LINES - 1
        end = min(end, len(lines))
        out = [f"{i}: {lines[i - 1]}" for i in range(start, end + 1)]
        if end < len(lines):
            out.append(f"... (truncated; file has {len(lines)} lines)")
        return "\n".join(out)[:MAX_CHARS]
    except Exception as e:
        return f"ERROR: {e}"

def grep(pattern, path=".", root=None):
    try:
        rx = re.compile(pattern)
    except re.error as e:
        return f"ERROR: bad regex: {e}"
    try:
        base = Path(_safe(path, root=root))
        root_path = Path(root).resolve()
    except Exception as e:
        return f"ERROR: {e}"

    if base.is_file():
        files = [base]
    else:
        files = []
        for dirpath, dirnames, filenames in os.walk(base):
            kept = []
            for name in dirnames:
                if name in (".git", "__pycache__"):
                    continue
                try:
                    if (Path(dirpath) / name).resolve().is_relative_to(root_path):
                        kept.append(name)
                except (OSError, RuntimeError):
                    continue
            dirnames[:] = kept
            files.extend(Path(dirpath) / name for name in filenames)

    hits = []
    for fp in files:
        try:
            real_fp = fp.resolve()
            if not real_fp.is_relative_to(root_path) or not real_fp.is_file():
                continue
            with open(real_fp, encoding="utf-8", errors="replace") as f:
                for lineno, line in enumerate(f, 1):
                    if rx.search(line):
                        rel = real_fp.relative_to(root_path).as_posix()
                        hits.append(f"{rel}:{lineno}: {line.rstrip()}")
                        if len(hits) >= MAX_GREP_MATCHES:
                            hits.append(f"... (truncated at {MAX_GREP_MATCHES} matches)")
                            return "\n".join(hits)[:MAX_CHARS]
        except (OSError, RuntimeError, UnicodeError):
            continue
    return "\n".join(hits)[:MAX_CHARS] if hits else "no matches"

def load_skill(name, file="SKILL.md", skills_dir=None):
    if not skills_dir:
        return "ERROR: skills_dir is not set"
    base = Path(skills_dir).resolve()
    if not name or "/" in name or "\\" in name or name in (".", ".."):
        return "ERROR: invalid skill name"
    skill_dir = (base / name).resolve()
    if skill_dir.parent != base or not skill_dir.is_dir():
        return "ERROR: skill not found"
    target = (skill_dir / file).resolve()
    if not target.is_relative_to(skill_dir) or not target.is_file():
        return "ERROR: skill file not found"
    try:
        return target.read_text(encoding="utf-8")[:MAX_CHARS]
    except OSError as e:
        return f"ERROR: {e}"

_TETRA_CACHE = {}


def _cache_time_seconds(value, now):
    """TETRA CHANNEL 的 cached_at/cached_until 是毫秒时间戳。"""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        value = float(value)
        # Epoch seconds are ~1.8e9; epoch milliseconds are ~1.8e12.
        # Compare by magnitude so timestamps in the past (cached_at) work too.
        if value > 100_000_000_000:
            value /= 1000.0
        return value
    return None


def _iso_utc(timestamp):
    if timestamp is None:
        return None
    return datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat(
        timespec="seconds")


def tetra_league(user):
    """查询 TETR.IO 用户的 TETRA LEAGUE 摘要（TETRA CHANNEL API）。"""
    try:
        name = (user or "").strip().lower()
        if not name:
            return "ERROR: user is required"

        now = time.time()
        hit = _TETRA_CACHE.get(name)
        if hit and hit["until"] > now:
            return json.dumps(hit["data"], ensure_ascii=False)

        url = f"https://ch.tetr.io/api/users/{quote(name, safe='')}/summaries/league"
        resp = requests.get(url, timeout=10,
                            headers={"User-Agent": "agent-harness-lab/0.1"})
        if resp.status_code == 404:
            return f"ERROR: TETR.IO user not found: {name}"
        if resp.status_code >= 400:
            return f"ERROR: TETRA CHANNEL HTTP {resp.status_code}"
        payload = resp.json()
        if not payload.get("success"):
            return f"ERROR: TETRA CHANNEL: {json.dumps(payload.get('error'), ensure_ascii=False)}"

        d = payload.get("data") or {}
        keys = ["rank", "bestrank", "tr", "glicko", "rd", "gxe",
                "apm", "pps", "vs", "gamesplayed", "gameswon",
                "standing", "standing_local", "percentile", "decaying",
                "next_rank", "prev_rank"]
        data = {k: d[k] for k in keys if d.get(k) is not None}
        data["user"] = name

        cache = payload.get("cache") or {}
        until = _cache_time_seconds(cache.get("cached_until"), now)
        if until is None:
            until = now + 300

        pps = d.get("pps")
        if pps:
            if d.get("apm") is not None:
                data["apm_x"] = f"{d['apm'] / pps / 24:.2f}"
            if d.get("vs") is not None:
                data["vs_x"] = f"{d['vs'] * 3 / 5 / pps / 24:.2f}"

        data["cache"] = {
            "cached_at": _iso_utc(_cache_time_seconds(cache.get("cached_at"), now)),
            "cached_until": _iso_utc(until),
        }
        _TETRA_CACHE[name] = {"until": until, "data": data}
        return json.dumps(data, ensure_ascii=False)
    except Exception as e:
        return f"ERROR: {e}"


_WMO_CODES = {
    0: "晴",
    1: "大部分晴朗",
    2: "多云",
    3: "阴",
    45: "雾",
    48: "雾凇",
    51: "小毛毛雨",
    53: "毛毛雨",
    55: "强毛毛雨",
    56: "小冻毛毛雨",
    57: "强冻毛毛雨",
    61: "小雨",
    63: "中雨",
    65: "大雨",
    66: "小冻雨",
    67: "强冻雨",
    71: "小雪",
    73: "中雪",
    75: "大雪",
    77: "米雪",
    80: "小阵雨",
    81: "中阵雨",
    82: "强阵雨",
    85: "小阵雪",
    86: "强阵雪",
    95: "雷暴",
    96: "雷暴伴小冰雹",
    99: "雷暴伴大冰雹",
}
_WEATHER_CACHE = {}
_GEO_CACHE = {}


def _weather_desc(code):
    if code is None:
        return None
    try:
        return _WMO_CODES.get(int(code), f"天气代码 {int(code)}")
    except (TypeError, ValueError):
        return None


def _weather_get_json(url, params):
    resp = requests.get(url, params=params, timeout=10,
                        headers={"User-Agent": "agent-harness-lab/0.1"})
    if resp.status_code >= 400:
        raise RuntimeError(f"Open-Meteo HTTP {resp.status_code}")
    return resp.json()


def weather_forecast(location=None, latitude=None, longitude=None, days=3):
    """查询城市或坐标的当前天气与逐日预报（Open-Meteo，无需 API key）。"""
    try:
        days = 3 if days is None else days
        if isinstance(days, bool) or not isinstance(days, int):
            return "ERROR: days must be an integer"
        if not 1 <= days <= 7:
            return "ERROR: days must be between 1 and 7"

        requested_location = str(location).strip() if location else None
        has_lat = latitude is not None
        has_lon = longitude is not None
        if has_lat != has_lon:
            return "ERROR: latitude and longitude must be provided together"

        place = {}
        if has_lat:
            try:
                latitude = float(latitude)
                longitude = float(longitude)
            except (TypeError, ValueError):
                return "ERROR: latitude/longitude must be numbers"
        else:
            if not requested_location:
                return "ERROR: provide location or latitude/longitude"
            geo_key = requested_location.lower()
            now = time.time()
            hit = _GEO_CACHE.get(geo_key)
            if hit and hit["until"] > now:
                place = hit["place"]
            else:
                geo = _weather_get_json(
                    "https://geocoding-api.open-meteo.com/v1/search",
                    {"name": requested_location, "count": 1,
                     "language": "zh", "format": "json"},
                )
                results = geo.get("results") or []
                if not results:
                    return f"ERROR: location not found: {requested_location}"
                place = results[0]
                _GEO_CACHE[geo_key] = {"until": now + 86400, "place": place}
            latitude = float(place["latitude"])
            longitude = float(place["longitude"])

        if not (-90 <= latitude <= 90) or not (-180 <= longitude <= 180):
            return "ERROR: latitude/longitude out of range"

        lat_key = round(latitude, 3)
        lon_key = round(longitude, 3)
        cache_key = (lat_key, lon_key, days)
        now = time.time()
        hit = _WEATHER_CACHE.get(cache_key)
        if hit and hit["until"] > now:
            return json.dumps(hit["data"], ensure_ascii=False)

        forecast = _weather_get_json(
            "https://api.open-meteo.com/v1/forecast",
            {
                "latitude": latitude,
                "longitude": longitude,
                "current": (
                    "temperature_2m,relative_humidity_2m,apparent_temperature,"
                    "weather_code,wind_speed_10m"
                ),
                "daily": (
                    "weather_code,temperature_2m_max,temperature_2m_min,"
                    "precipitation_probability_max,wind_speed_10m_max"
                ),
                "timezone": "auto",
                "forecast_days": days,
                "temperature_unit": "celsius",
                "wind_speed_unit": "kmh",
                "precipitation_unit": "mm",
            },
        )
        current = forecast.get("current") or {}
        daily = forecast.get("daily") or {}
        dates = daily.get("time") or []
        codes = daily.get("weather_code") or []
        highs = daily.get("temperature_2m_max") or []
        lows = daily.get("temperature_2m_min") or []
        precip = daily.get("precipitation_probability_max") or []
        winds = daily.get("wind_speed_10m_max") or []

        daily_rows = []
        for index, day in enumerate(dates[:days]):
            code = codes[index] if index < len(codes) else None
            daily_rows.append({
                "date": day,
                "weather": _weather_desc(code),
                "weather_code": code,
                "temperature_max_c": highs[index] if index < len(highs) else None,
                "temperature_min_c": lows[index] if index < len(lows) else None,
                "precipitation_probability_max_percent": (
                    precip[index] if index < len(precip) else None
                ),
                "wind_speed_max_kmh": winds[index] if index < len(winds) else None,
            })

        name = place.get("name") if place else None
        data = {
            "source": "Open-Meteo",
            "location": {
                "name": name or requested_location or f"{latitude:.4f},{longitude:.4f}",
                "admin1": place.get("admin1"),
                "country": place.get("country"),
                "latitude": latitude,
                "longitude": longitude,
                "timezone": place.get("timezone") or forecast.get("timezone"),
            },
            "current": {
                "time": current.get("time"),
                "weather": _weather_desc(current.get("weather_code")),
                "weather_code": current.get("weather_code"),
                "temperature_c": current.get("temperature_2m"),
                "apparent_temperature_c": current.get("apparent_temperature"),
                "humidity_percent": current.get("relative_humidity_2m"),
                "wind_speed_kmh": current.get("wind_speed_10m"),
            },
            "daily": daily_rows,
        }
        _WEATHER_CACHE[cache_key] = {"until": time.time() + 300, "data": data}
        return json.dumps(data, ensure_ascii=False)
    except Exception as e:
        return f"ERROR: {e}"


TOOLS = [
    {"type": "function", "function": {
        "name": "add",
        "description": "计算两个整数的和，需要做加法时调用它，不要自己心算。",
        "parameters": {"type": "object",
                       "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}},
                       "required": ["a", "b"]}}},
    {"type": "function", "function": {
        "name": "read_file",
        "description": "读取仓库内文件的指定行区间（行号从 1 开始），返回带行号的内容。",
        "parameters": {"type": "object",
                       "properties": {
                           "path": {"type": "string", "description": "相对仓库根目录的路径"},
                           "start": {"type": "integer", "description": "起始行，默认 1"},
                           "end": {"type": "integer", "description": "结束行（含），默认 start+199"}},
                       "required": ["path"]}}},
    {"type": "function", "function": {
        "name": "grep",
        "description": "在仓库内用正则搜索文本，返回 file:line: content 列表。",
        "parameters": {"type": "object",
                       "properties": {
                           "pattern": {"type": "string"},
                           "path": {"type": "string", "description": "目录或文件，默认 ."}},
                       "required": ["pattern"]}}},
    {"type": "function", "function": {
        "name": "now_time",
        "description": "获取当前的日期、时间和时区（ISO 8601）。当问题涉及“现在/今天/明天/几点”等当前时间时调用，不要自己猜。",
        "parameters": {"type": "object",
                       "properties": {
                           "tz": {"type": "string", "description": "IANA 时区，比如 Asia/Shanghai；不传则用系统本地时区"}},
                       "required": []}}},
    {"type": "function", "function": {
        "name": "load_skill",
        "description": "按需加载 skill 的说明或参考资料。先看系统提示里的 skill 索引，需要时调用。",
        "parameters": {"type": "object",
                       "properties": {
                           "name": {"type": "string", "description": "skill 名称"},
                           "file": {"type": "string",
                                    "description": "按需加载 skill 的说明或参考资料。file 默认 SKILL.md；通常只传 name。",}},
                       "required": ["name"]}}},
    {"type": "function", "function": {
        "name": "tetra_league",
        "description": "查询 TETR.IO 用户的 TETRA LEAGUE 段位/TR/Glicko/APM/PPS/VS 等统计。需要 TETR.IO 排名数据时调用, 且必须加载 **tetr-io** skill 并结合 skill 内容回答。",
        "parameters": {"type": "object",
                       "properties": {
                           "user": {"type": "string", "description": "TETR.IO 用户名或用户 ID"}},
                       "required": ["user"]}}},
    {"type": "function", "function": {
        "name": "weather_forecast",
        "description": "查询城市或坐标的当前天气和逐日预报（Open-Meteo，无需 API key）。location 与 latitude/longitude 二选一；daily 从今天开始。",
        "parameters": {"type": "object",
                       "properties": {
                           "location": {"type": "string",
                                        "description": "城市名，例如 北京；和 latitude/longitude 二选一"},
                           "latitude": {"type": "number",
                                        "description": "纬度（-90..90）；必须和 longitude 一起传"},
                           "longitude": {"type": "number",
                                         "description": "经度（-180..180）；必须和 latitude 一起传"},
                           "days": {"type": "integer",
                                    "description": "预报天数，默认 3，范围 1-7"}}}}},
]

FUNCS = {"add": add, "read_file": read_file, "grep": grep,
         "now_time": now_time, "load_skill": load_skill,
         "tetra_league": tetra_league, "weather_forecast": weather_forecast}

_TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool}

def dispatch(name, arguments, root=None, skills_dir=None):
    """把模型的 tool_call 派发到具体函数；出错时返回 ERROR 字符串，不抛异常。"""
    tool = next((t for t in TOOLS if t["function"]["name"] == name), None)
    if tool is None or name not in FUNCS:
        return f"ERROR: unknown tool '{name}'"
    if not isinstance(arguments, dict):
        return "ERROR: arguments must be a JSON object"

    params = tool["function"]["parameters"]
    for key in params.get("required", []):
        if key not in arguments:
            return f"ERROR: missing required argument '{key}'"
    for key, value in arguments.items():
        spec = params["properties"].get(key)
        if spec is None:
            return f"ERROR: unexpected argument '{key}'"
        expect = _TYPES.get(spec.get("type"))
        if expect and not isinstance(value, expect):
            return f"ERROR: argument '{key}' should be {spec['type']}"    
    try:
        if name in ("read_file", "grep"):
            return FUNCS[name](**arguments, root=root)
        if name == "load_skill":
            return FUNCS[name](**arguments, skills_dir=skills_dir)
        return FUNCS[name](**arguments)
    except Exception as e:
        return f"ERROR: {e}"
