"""Distance / commute-time estimation between a listing's location and home base.

Uses a small static lookup for the Freiburg area (fast, no network) and falls
back to Nominatim geocoding (via geopy) for places not in that table. Results
are cached to disk so repeated runs don't hammer the free geocoding service.
"""
from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Optional

REMOTE_HINTS = ["remote", "homeoffice", "home office", "100% remote", "vollständig remote"]

# Approximate town-center coordinates around Freiburg/Waldkirch, avoids
# hitting the geocoder for the most common locations in this search.
STATIC_COORDS: dict[str, tuple[float, float]] = {
    "freiburg": (47.9990, 7.8421),
    "waldkirch": (48.0967, 7.9658),
    "emmendingen": (48.1206, 7.8486),
    "denzlingen": (48.0703, 7.8674),
    "elzach": (48.1722, 8.2169),
    "furtwangen": (48.0508, 8.2050),
    "gundelfingen": (48.0339, 7.8467),
    "teningen": (48.1217, 7.8344),
    "sexau": (48.1364, 7.9233),
    "koendringen": (48.1322, 7.8128),
    "kollnau": (48.0908, 7.9594),
    "kirchzarten": (47.9667, 7.9500),
    "offenburg": (48.4708, 7.9409),
    "lahr": (48.3392, 7.8725),
    "loerrach": (47.6150, 7.6606),
    "basel": (47.5596, 7.5886),
    "breisach": (48.0306, 7.5786),
    "muellheim": (47.8108, 7.6325),
    "bad krozingen": (47.9181, 7.7028),
    "titisee-neustadt": (47.9181, 8.2092),
    "umkirch": (48.0089, 7.7494),
    "march": (47.9494, 7.7986),
}


def _normalize(name: str) -> str:
    return (
        name.lower()
        .replace("ö", "oe").replace("ü", "ue").replace("ä", "ae").replace("ß", "ss")
        .strip()
    )


class GeoCache:
    def __init__(self, cache_path: str | Path = "data/geocode_cache.json"):
        self.cache_path = Path(cache_path)
        self._data: dict[str, Optional[list[float]]] = {}
        if self.cache_path.exists():
            self._data = json.loads(self.cache_path.read_text())

    def get(self, key: str):
        return self._data.get(key)

    def set(self, key: str, value) -> None:
        self._data[key] = value
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(json.dumps(self._data, ensure_ascii=False, indent=2))


def geocode(place: str, cache: Optional[GeoCache] = None) -> Optional[tuple[float, float]]:
    """Best-effort geocoding: static table first, then Nominatim (rate-limited, cached)."""
    if not place:
        return None
    key = _normalize(place)
    for town, coords in STATIC_COORDS.items():
        if town in key:
            return coords

    cache = cache or GeoCache()
    cached = cache.get(key)
    if cached is not None:
        return tuple(cached) if cached else None

    try:
        from geopy.geocoders import Nominatim  # type: ignore

        geolocator = Nominatim(user_agent="family-job-search-tool")
        location = geolocator.geocode(f"{place}, Germany", timeout=10)
        time.sleep(1)  # respect Nominatim's 1 req/sec usage policy
        if location:
            coords = (location.latitude, location.longitude)
            cache.set(key, list(coords))
            return coords
        cache.set(key, None)
        return None
    except Exception:
        # No network, geopy not installed, or geocoding failed - treat as unknown.
        return None


def haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1 = math.radians(a[0]), math.radians(a[1])
    lat2, lon2 = math.radians(b[0]), math.radians(b[1])
    dlat, dlon = lat2 - lat1, lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


def estimate_commute_minutes(distance_km: float, avg_speed_kmh: float = 55.0) -> float:
    return distance_km / avg_speed_kmh * 60


def is_remote_text(text: str) -> bool:
    text = (text or "").lower()
    return any(hint in text for hint in REMOTE_HINTS)


def location_score(
    location_text: str,
    remote_flag: bool,
    home_location: str,
    max_commute_minutes: int,
    remote_ok: bool,
    cache: Optional[GeoCache] = None,
) -> tuple[float, str]:
    """Returns (score 0..1, explanation)."""
    if remote_ok and (remote_flag or is_remote_text(location_text)):
        return 1.0, "remote"

    home = geocode(home_location, cache)
    listing_coords = geocode(location_text, cache)

    if not home or not listing_coords:
        return 0.5, "location unknown - could not geocode"

    distance_km = haversine_km(home, listing_coords)
    commute_minutes = estimate_commute_minutes(distance_km)

    if commute_minutes <= max_commute_minutes:
        return 1.0, f"~{commute_minutes:.0f} min commute"
    if commute_minutes <= max_commute_minutes * 2:
        # Linear falloff between the limit and 2x the limit.
        score = 1.0 - (commute_minutes - max_commute_minutes) / max_commute_minutes
        return max(score, 0.0), f"~{commute_minutes:.0f} min commute (over limit)"
    return 0.0, f"~{commute_minutes:.0f} min commute (too far)"
