from __future__ import annotations

import json
import logging
from pathlib import Path

from geopy.geocoders import Nominatim
from geopy.exc import GeocoderTimedOut, GeocoderServiceError

log = logging.getLogger(__name__)

_CACHE_FILE = Path(__file__).resolve().parents[4] / "config" / "geocode_cache.json"


class GeocodingError(Exception):
    pass


class Geocoder:
    def __init__(self) -> None:
        self._geolocator = Nominatim(user_agent="vedic-conflict-agent", timeout=10)
        self._cache: dict[str, tuple[float, float]] = self._load_cache()

    def geocode(self, location: str) -> tuple[float, float]:
        key = location.strip().lower()
        if key in self._cache:
            return self._cache[key]

        try:
            result = self._geolocator.geocode(location)
        except (GeocoderTimedOut, GeocoderServiceError) as exc:
            raise GeocodingError(
                f"Geocoding service error for location '{location}': {exc}"
            ) from exc

        if result is None:
            raise GeocodingError(
                f"Could not geocode location '{location}': no results returned"
            )

        coords = (float(result.latitude), float(result.longitude))
        self._cache[key] = coords
        self._save_cache()
        return coords

    def _load_cache(self) -> dict[str, tuple[float, float]]:
        try:
            if _CACHE_FILE.exists():
                data = json.loads(_CACHE_FILE.read_text())
                return {k: tuple(v) for k, v in data.items()}  # type: ignore[misc]
        except Exception as exc:
            log.debug("Geocode cache load failed: %s", exc)
        return {}

    def _save_cache(self) -> None:
        try:
            _CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
            _CACHE_FILE.write_text(json.dumps(self._cache, indent=2))
        except Exception as exc:
            log.debug("Geocode cache save failed: %s", exc)
