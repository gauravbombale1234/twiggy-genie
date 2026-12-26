"""Distance and delivery ETA.

ETA = prep_minutes + travel time. Travel time = pickup buffer + road distance / average speed,
where road distance = haversine distance * road factor.
"""
from __future__ import annotations

import math

from app.core.config import get_settings

CITY_CENTERS: dict[str, tuple[float, float]] = {
    "bengaluru": (12.9716, 77.5946),
    "mumbai": (19.0760, 72.8777),
    "delhi": (28.6139, 77.2090),
    "hyderabad": (17.3850, 78.4867),
    "chennai": (13.0827, 80.2707),
    "pune": (18.5204, 73.8567),
}
CITY_ALIASES = {"bangalore": "bengaluru", "bombay": "mumbai", "new delhi": "delhi", "madras": "chennai", "poona": "pune"}
SUPPORTED_CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]


def normalize_city(city: str | None) -> str | None:
    if not city:
        return None
    c = city.strip().lower()
    c = CITY_ALIASES.get(c, c)
    for name in SUPPORTED_CITIES:
        if name.lower() == c:
            return name
    return None


def city_center(city: str) -> tuple[float, float]:
    return CITY_CENTERS.get(city.lower(), CITY_CENTERS["bengaluru"])


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def road_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    return haversine_km(lat1, lng1, lat2, lng2) * get_settings().road_factor


def travel_minutes(distance_road_km: float) -> int:
    s = get_settings()
    return int(math.ceil(s.pickup_buffer_min + distance_road_km / s.avg_speed_kmph * 60))


def eta_minutes(prep_minutes: int, distance_road_km: float) -> int:
    return int(prep_minutes) + travel_minutes(distance_road_km)
