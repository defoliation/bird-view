"""Per-camera civil times. No geocoding, network or location permissions."""

import math
import re
from datetime import UTC, datetime, time, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from astral import Observer
from astral.sun import elevation, sunrise, sunset

# Approximate city centres for the picker. Coordinates can be adjusted offline.
CITIES = {
    "北京": (39.90, 116.41),
    "上海": (31.23, 121.47),
    "广州": (23.13, 113.26),
    "深圳": (22.54, 114.06),
    "天津": (39.12, 117.20),
    "重庆": (29.56, 106.55),
    "杭州": (30.27, 120.15),
    "南京": (32.06, 118.80),
    "苏州": (31.30, 120.59),
    "宁波": (29.87, 121.55),
    "无锡": (31.49, 120.31),
    "合肥": (31.82, 117.23),
    "济南": (36.65, 117.12),
    "青岛": (36.07, 120.38),
    "厦门": (24.48, 118.09),
    "福州": (26.07, 119.30),
    "武汉": (30.59, 114.31),
    "郑州": (34.75, 113.63),
    "南昌": (28.68, 115.86),
    "长沙": (28.23, 112.94),
    "成都": (30.57, 104.07),
    "西安": (34.34, 108.94),
    "昆明": (25.04, 102.72),
    "贵阳": (26.65, 106.63),
    "沈阳": (41.80, 123.43),
    "大连": (38.91, 121.61),
    "长春": (43.82, 125.32),
    "哈尔滨": (45.80, 126.54),
    "石家庄": (38.04, 114.51),
    "太原": (37.87, 112.55),
    "呼和浩特": (40.84, 111.75),
    "兰州": (36.06, 103.83),
    "乌鲁木齐": (43.83, 87.62),
    "拉萨": (29.65, 91.12),
    "银川": (38.49, 106.23),
    "西宁": (36.62, 101.78),
    "南宁": (22.82, 108.37),
    "海口": (20.03, 110.33),
    "三亚": (18.25, 109.51),
    "珠海": (22.27, 113.58),
    "香港": (22.32, 114.17, "Asia/Hong_Kong"),
    "澳门": (22.20, 113.55, "Asia/Macau"),
    "台北": (25.04, 121.56, "Asia/Taipei"),
    "东京": (35.68, 139.69, "Asia/Tokyo"),
    "新加坡": (1.35, 103.82, "Asia/Singapore"),
    "伦敦": (51.51, -0.13, "Europe/London"),
    "纽约": (40.71, -74.01, "America/New_York"),
    "洛杉矶": (34.05, -118.24, "America/Los_Angeles"),
    "悉尼": (-33.87, 151.21, "Australia/Sydney"),
}


def validate(raw):
    if not isinstance(raw, dict) or raw.get("mode") not in ("solar", "fixed", "light", "always"):
        raise ValueError("请选择监测模式。")
    mode = raw["mode"]
    plan = {"mode": mode}
    if mode in ("light", "always"):
        return plan
    city = raw.get("city", "")
    if mode == "solar":
        if not isinstance(city, str) or (city and city not in CITIES):
            raise ValueError("请选择城市或使用自定义经纬度。")
        lat, lon = raw.get("lat"), raw.get("lon")
        if city:
            lat, lon = CITIES[city][:2]
        if any(
            type(x) not in (int, float) or not -bound <= x <= bound or not math.isfinite(x)
            for x, bound in ((lat, 90), (lon, 180))
        ):
            raise ValueError("请先选城市，或填写纬度（−90 至 90）和经度（−180 至 180）。")
        plan.update(city=city, lat=lat, lon=lon)
        for field in ("before", "after"):
            minutes = raw.get(field, 30)
            if type(minutes) is not int or not 0 <= minutes <= 180:
                raise ValueError("提前和延后时间应为 0 至 180 的整数分钟。")
            plan[field] = minutes
    else:
        for field in ("start", "end"):
            value = raw.get(field)
            if not isinstance(value, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
                raise ValueError("请填写有效的开始、结束时间。")
            plan[field] = value
        if plan["start"] == plan["end"]:
            raise ValueError("开始和结束时间不能相同，全天请选全天监测。")
    zone = raw.get("zone", "")
    if mode == "solar" and city:
        zone = CITIES[city][2] if len(CITIES[city]) > 2 else "Asia/Shanghai"
    try:
        if not isinstance(zone, str) or not zone or len(zone) > 80:
            raise ValueError()
        ZoneInfo(zone)
    except (ValueError, ZoneInfoNotFoundError):
        raise ValueError("请输入有效的 IANA 时区，例如 Asia/Shanghai。") from None
    plan["zone"] = zone
    return plan


def now_utc():
    return datetime.now(UTC)


@lru_cache(maxsize=128)
def _day(items, day):
    plan = dict(items)
    zone = ZoneInfo(plan["zone"])
    midnight = datetime.combine(day, time.min, zone)
    if plan["mode"] == "fixed":
        start = datetime.combine(day, time.fromisoformat(plan["start"]), zone)
        end = datetime.combine(day, time.fromisoformat(plan["end"]), zone)
        if end <= start:
            end += timedelta(days=1)
        return start.astimezone(UTC), end.astimezone(UTC), None, None
    observer = Observer(plan["lat"], plan["lon"])

    def event(fn):
        try:
            return fn(observer, day, zone).astimezone(UTC)
        except ValueError:  # No crossing at high latitudes.
            return None

    rise, setting = event(sunrise), event(sunset)
    if not rise and not setting and elevation(observer, midnight + timedelta(hours=12)) < 0:
        return None, None, None, None
    begin = rise - timedelta(minutes=plan["before"]) if rise else midnight.astimezone(UTC)
    end = (
        setting + timedelta(minutes=plan["after"])
        if setting
        else (midnight + timedelta(days=1)).astimezone(UTC)
    )
    if end <= begin and setting:
        end += timedelta(days=1)
    return begin, end, rise, setting


def window(plan, now):
    """Combine adjacent intervals in UTC so offsets may cross midnight or DST."""
    day = now.astimezone(ZoneInfo(plan["zone"])).date()
    key = tuple(sorted(plan.items()))
    intervals = []
    for delta in (-1, 0, 1, 2):
        start, end, _, _ = _day(key, day + timedelta(days=delta))
        if start is not None and end > start:
            if intervals and start <= intervals[-1][1]:
                intervals[-1] = (intervals[-1][0], max(end, intervals[-1][1]))
            else:
                intervals.append((start, end))
    return next(((a, b) for a, b in intervals if b > now), (None, None))


def describe(plan, now=None):
    now = now or now_utc()
    zone = ZoneInfo(plan["zone"])
    day = now.astimezone(zone).date()
    start, end, rise, setting = _day(tuple(sorted(plan.items())), day)
    upcoming, finish = window(plan, now)
    active = upcoming is not None and upcoming <= now

    def fmt(instant):
        if instant is None:
            return ""
        here = instant.astimezone(zone)
        return here.strftime("%H:%M" if here.date() == day else "%m-%d %H:%M")

    summary = []
    if plan["mode"] == "solar":
        if not (rise or setting):
            summary.append("极昼 · 全天监测" if start else "极夜 · 今日待机")
        else:
            summary.append(f"日出 {fmt(rise) or '—'}　日落 {fmt(setting) or '—'}")
    if start is not None:
        summary.append(f"计划 {fmt(start)} 至 {fmt(end)}")
    if active and finish and finish.astimezone(zone).date() <= day + timedelta(days=1):
        summary.append("下次停止 " + fmt(finish))
    elif not active and upcoming:
        summary.append("下次开始 " + fmt(upcoming))
    return {
        "text": " · ".join(summary),
        "active": active,
        "date": day.isoformat(),
        "zone": plan["zone"],
    }


class WindowStop:
    """Cooperate with the stream's normal stop path without disarming the next day."""

    def __init__(self, stop, start, end):
        self.stop = stop
        self.start = start
        self.end = end

    def is_set(self):
        return self.stop.is_set() or not self.start <= now_utc() < self.end

    def wait(self, seconds):
        if not self.is_set():
            self.stop.wait(max(0, min(seconds, (self.end - now_utc()).total_seconds())))
        return self.is_set()


def run_schedule(plan, stop, report, capture):
    while not stop.is_set():
        now = now_utc()
        start, end = window(plan, now)
        if start is None or now < start:
            report("待机 · " + describe(plan, now)["text"])
            delay = 30 if start is None else max(0.05, min(30, (start - now).total_seconds()))
            stop.wait(delay)
            continue
        gate = WindowStop(stop, start, end)
        capture(gate)
        if not gate.is_set():
            return
