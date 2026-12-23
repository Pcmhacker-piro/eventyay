import hashlib
import logging
import math
from typing import TypedDict
from urllib.parse import urlencode

import requests
from django.conf import settings as django_settings
from django.core.cache import cache

from eventyay.base.operational_logging import OUTCOME_FAILURE, log_event
from eventyay.base.settings import GlobalSettingsObject
from eventyay.common.utils.language import localize_event_text


logger = logging.getLogger(__name__)

DEFAULT_PUBLIC_MAP_ZOOM = 15
NULL_ISLAND_EPSILON = 1e-6


class VenueMapLinks(TypedDict):
    one_line_address: str
    map_url: str
    directions_url: str


def format_one_line_address(location) -> str:
    """Return a single-line, comma-separated localized venue address."""
    if not location:
        return ''
    localized = localize_event_text(location)
    if localized is None:
        return ''
    parts = [' '.join(line.split()).rstrip(',') for line in str(localized).splitlines()]
    return ', '.join(part for part in parts if part)


def _format_coordinate(value: float) -> str:
    formatted = f'{value:.6f}'.rstrip('0').rstrip('.')
    return '0' if formatted in ('', '-0') else formatted


def build_venue_map_links(venue, coords: dict[str, float] | None = None) -> VenueMapLinks | None:
    """Build OpenStreetMap map/search and directions links for a venue."""
    one_line_address = format_one_line_address(getattr(venue, 'location', None))

    if coords and is_valid_geo_coordinates(coords.get('lat'), coords.get('lon')):
        lat_str = _format_coordinate(float(coords['lat']))
        lon_str = _format_coordinate(float(coords['lon']))
        map_url = (
            f'https://www.openstreetmap.org/?mlat={lat_str}&mlon={lon_str}'
            f'#map={DEFAULT_PUBLIC_MAP_ZOOM}/{lat_str}/{lon_str}'
        )
        directions_url = f'https://www.openstreetmap.org/directions?{urlencode({"to": f"{lat_str},{lon_str}"})}'
        return VenueMapLinks(
            one_line_address=one_line_address,
            map_url=map_url,
            directions_url=directions_url,
        )

    if one_line_address:
        return VenueMapLinks(
            one_line_address=one_line_address,
            map_url=f'https://www.openstreetmap.org/search?{urlencode({"query": one_line_address})}',
            directions_url=f'https://www.openstreetmap.org/directions?{urlencode({"to": one_line_address})}',
        )

    return None


def clean_address_query(address: str) -> str:
    return ' '.join(address.replace('\n', ', ').split())


def normalize_coordinate(value) -> float | None:
    if value is None or value == '':
        return None
    try:
        coordinate = float(str(value).replace(',', '.'))
    except (TypeError, ValueError):
        return None
    if math.isnan(coordinate) or math.isinf(coordinate):
        return None
    return coordinate


def is_valid_geo_coordinates(lat, lon) -> bool:
    lat_value = normalize_coordinate(lat)
    lon_value = normalize_coordinate(lon)
    if lat_value is None or lon_value is None:
        return False
    if lat_value < -90 or lat_value > 90:
        return False
    if lon_value < -180 or lon_value > 180:
        return False
    if abs(lat_value) < NULL_ISLAND_EPSILON and abs(lon_value) < NULL_ISLAND_EPSILON:
        return False
    return True


def clip_geo_coordinates(lat: float, lon: float) -> tuple[float, float]:
    clipped_lat = min(max(lat, -90), 90)
    clipped_lon = min(max(lon, -180), 180)
    return clipped_lat, clipped_lon


def get_localized_location(location) -> str | None:
    if not location:
        return None
    localized = localize_event_text(location)
    if localized is None:
        return None
    cleaned = clean_address_query(str(localized).strip())
    return cleaned or None


def _can_use_nominatim(gs: GlobalSettingsObject) -> bool:
    if gs.settings.nominatim_geocoding_enabled:
        return True
    # Local development: use Nominatim when no paid provider is configured.
    if (
        getattr(django_settings, 'IS_DEVELOPMENT', False)
        and not gs.settings.opencagedata_apikey
        and not gs.settings.mapquest_apikey
    ):
        return True
    return False


def geocoding_is_available() -> bool:
    gs = GlobalSettingsObject()
    return bool(
        gs.settings.opencagedata_apikey
        or gs.settings.mapquest_apikey
        or _can_use_nominatim(gs)
    )


def geocode_query_candidates(query: str) -> list[str]:
    """Build progressively simpler queries when a full address is not found."""
    cleaned_query = clean_address_query(query)
    if not cleaned_query:
        return []

    parts = [part.strip() for part in cleaned_query.split(',') if part.strip()]
    candidates = [cleaned_query]

    if len(parts) >= 4:
        candidates.append(', '.join([parts[0], parts[-3], parts[-1]]))
    if len(parts) >= 3:
        candidates.append(', '.join([parts[0], parts[-2], parts[-1]]))
        candidates.append(' '.join([parts[0], parts[-2], parts[-1]]))
    if len(parts) >= 2:
        candidates.append(', '.join([parts[0], parts[-1]]))

    seen = set()
    unique_candidates = []
    for candidate in candidates:
        if candidate not in seen:
            seen.add(candidate)
            unique_candidates.append(candidate)
    return unique_candidates


def _geocode_cache_key(cleaned_query: str) -> str | None:
    """Build a cache key for an address query already normalized by :func:`clean_address_query`."""
    if not cleaned_query:
        return None
    query_hash = hashlib.sha256(cleaned_query.encode('utf-8')).hexdigest()
    return f'geocode:v2:{query_hash}'


def _sanitize_geocode_result(result: dict) -> dict | None:
    lat = result.get('lat')
    lon = result.get('lon')
    if not is_valid_geo_coordinates(lat, lon):
        return None
    clipped_lat, clipped_lon = clip_geo_coordinates(
        normalize_coordinate(lat),
        normalize_coordinate(lon),
    )
    return {
        'formatted': result.get('formatted', ''),
        'lat': clipped_lat,
        'lon': clipped_lon,
    }


def _sanitize_geocode_results(results: list[dict]) -> list[dict]:
    sanitized = []
    for result in results:
        entry = _sanitize_geocode_result(result)
        if entry is not None:
            sanitized.append(entry)
    return sanitized


def _coordinates_from_geocode_results(results: list[dict]) -> dict[str, float] | None:
    for result in results:
        lat = result.get('lat')
        lon = result.get('lon')
        if not is_valid_geo_coordinates(lat, lon):
            continue
        clipped_lat, clipped_lon = clip_geo_coordinates(
            normalize_coordinate(lat),
            normalize_coordinate(lon),
        )
        return {'lat': clipped_lat, 'lon': clipped_lon}
    return None


def geocode_address_from_cache(query: str) -> list[dict]:
    """Return cached geocoding results only (no outbound requests)."""
    cleaned_query = clean_address_query(query)
    cache_key = _geocode_cache_key(cleaned_query)
    if cache_key is None:
        return []
    cached = cache.get(cache_key)
    if cached is None:
        return []
    return _sanitize_geocode_results(cached)


def geocode_address(query: str) -> list[dict]:
    cleaned_query = clean_address_query(query)
    if not cleaned_query:
        return []

    cache_key = _geocode_cache_key(cleaned_query)
    cached = cache.get(cache_key)
    if cached is not None:
        return _sanitize_geocode_results(cached)

    if not geocoding_is_available():
        return []

    gs = GlobalSettingsObject()
    try:
        results = _sanitize_geocode_results(_geocode_with_configured_providers(cleaned_query, gs))
    except requests.RequestException:
        log_event('tickets', 'connection.geocode', OUTCOME_FAILURE, error_code='request_error', backend='geocode')
        logger.exception('Geocoding request failed')
        raise

    if results:
        cache.set(cache_key, results, timeout=3600 * 6)
    return results


def _geocode_with_configured_providers(query: str, gs: GlobalSettingsObject) -> list[dict]:
    providers = []
    if gs.settings.opencagedata_apikey:
        api_key = gs.settings.opencagedata_apikey

        def opencage_provider(candidate_query, key=api_key):
            return _geocode_with_opencage(candidate_query, key)

        providers.append(opencage_provider)
    if gs.settings.mapquest_apikey:
        api_key = gs.settings.mapquest_apikey

        def mapquest_provider(candidate_query, key=api_key):
            return _geocode_with_mapquest(candidate_query, key)

        providers.append(mapquest_provider)
    if _can_use_nominatim(gs):
        providers.append(_geocode_with_nominatim)

    for candidate_query in geocode_query_candidates(query):
        for provider in providers:
            results = provider(candidate_query)
            if results:
                return results
    return []


def resolve_venue_map_coordinates(venue, *, allow_remote_geocoding: bool = True) -> dict[str, float] | None:
    """Resolve map coordinates for an Event or SubEvent.

    Stored coordinates are preferred when valid. Otherwise the localized venue
    address is geocoded. Set *allow_remote_geocoding* to False on high-traffic
    request paths (e.g. presale) to only use cached geocoding results.
    Returns None when no usable coordinates can be found.
    """
    if is_valid_geo_coordinates(venue.geo_lat, venue.geo_lon):
        lat, lon = clip_geo_coordinates(
            normalize_coordinate(venue.geo_lat),
            normalize_coordinate(venue.geo_lon),
        )
        return {'lat': lat, 'lon': lon}

    address = get_localized_location(venue.location)
    if not address:
        return None

    if allow_remote_geocoding:
        try:
            results = geocode_address(address)
        except requests.RequestException:
            logger.exception('Geocoding request failed')
            return None
    else:
        results = geocode_address_from_cache(address)
    if not results:
        return None

    return _coordinates_from_geocode_results(results)


def _geocode_with_opencage(query: str, api_key: str) -> list[dict]:
    response = requests.get(
        'https://api.opencagedata.com/geocode/v1/json',
        params={'q': query, 'key': api_key},
        timeout=10,
    )
    response.raise_for_status()
    payload = response.json()
    try:
        return [
            {
                'formatted': result['formatted'],
                'lat': result['geometry']['lat'],
                'lon': result['geometry']['lng'],
            }
            for result in payload['results']
        ]
    except (KeyError, TypeError, ValueError):
        return []


def _geocode_with_mapquest(query: str, api_key: str) -> list[dict]:
    response = requests.get(
        'https://www.mapquestapi.com/geocoding/v1/address',
        params={'location': query, 'key': api_key},
        timeout=10,
    )
    response.raise_for_status()
    payload = response.json()
    try:
        return [
            {
                'formatted': query,
                'lat': result['locations'][0]['latLng']['lat'],
                'lon': result['locations'][0]['latLng']['lng'],
            }
            for result in payload['results']
        ]
    except (KeyError, TypeError, ValueError, IndexError):
        return []


def _geocode_with_nominatim(query: str) -> list[dict]:
    response = requests.get(
        'https://nominatim.openstreetmap.org/search',
        params={
            'q': query,
            'format': 'jsonv2',
            'limit': 5,
        },
        headers={
            'User-Agent': f'{django_settings.INSTANCE_NAME}/1.0 ({django_settings.SITE_URL})',
        },
        timeout=10,
    )
    response.raise_for_status()
    payload = response.json()
    try:
        return [
            {
                'formatted': result['display_name'],
                'lat': float(result['lat']),
                'lon': float(result['lon']),
            }
            for result in payload
        ]
    except (KeyError, TypeError, ValueError):
        return []
