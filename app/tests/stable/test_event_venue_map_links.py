from datetime import timedelta
from types import SimpleNamespace

import pytest
from bs4 import BeautifulSoup
from django.utils import timezone
from django_scopes import scopes_disabled
from i18nfield.strings import LazyI18nString

from eventyay.base.meetup import provision_meetup_event
from eventyay.base.models import Event
from eventyay.base.services.geo import build_venue_map_links, format_one_line_address


pytestmark = pytest.mark.django_db


def _make_public_event(organizer, *, slug, location='', geo_lat=None, geo_lon=None, is_meetup=False):
    now = timezone.now()
    event = Event.objects.create(
        organizer=organizer,
        name=f'Event {slug}',
        slug=slug,
        date_from=now + timedelta(days=10),
        date_to=now + timedelta(days=11),
        currency='USD',
        locale='en',
        is_public=True,
        live=True,
        email='venue-test@example.com',
        location=location,
        geo_lat=geo_lat,
        geo_lon=geo_lon,
    )
    if is_meetup:
        with scopes_disabled():
            provision_meetup_event(event)
    return event


def test_format_one_line_address_normalizes_multiline_and_commas():
    location = LazyI18nString({'en': 'Hall A,\r\n123 Main Street\r\n  Berlin, Germany  '})
    assert format_one_line_address(location) == 'Hall A, 123 Main Street, Berlin, Germany'
    assert format_one_line_address('   \n  ') == ''
    assert format_one_line_address('') == ''


def test_build_venue_map_links_for_pinned_address_only_and_empty():
    pinned = SimpleNamespace(location='Hall A\n123 Main St\nBerlin')
    links = build_venue_map_links(pinned, {'lat': 52.52, 'lon': 13.405})
    assert links == {
        'one_line_address': 'Hall A, 123 Main St, Berlin',
        'map_url': 'https://www.openstreetmap.org/?mlat=52.52&mlon=13.405#map=15/52.52/13.405',
        'directions_url': 'https://www.openstreetmap.org/directions?to=52.52%2C13.405',
    }

    address_only = SimpleNamespace(location='Hall A\n123 Main St\nBerlin')
    search_links = build_venue_map_links(address_only, None)
    assert search_links == {
        'one_line_address': 'Hall A, 123 Main St, Berlin',
        'map_url': 'https://www.openstreetmap.org/search?query=Hall+A%2C+123+Main+St%2C+Berlin',
        'directions_url': 'https://www.openstreetmap.org/directions?to=Hall+A%2C+123+Main+St%2C+Berlin',
    }

    coords_only = SimpleNamespace(location='')
    coords_links = build_venue_map_links(coords_only, {'lat': 52.52, 'lon': 13.405})
    assert coords_links == {
        'one_line_address': '',
        'map_url': 'https://www.openstreetmap.org/?mlat=52.52&mlon=13.405#map=15/52.52/13.405',
        'directions_url': 'https://www.openstreetmap.org/directions?to=52.52%2C13.405',
    }

    empty = SimpleNamespace(location='')
    assert build_venue_map_links(empty, None) is None


@pytest.mark.parametrize('is_meetup', [False, True])
def test_event_page_pinned_venue_renders_map_card_links_and_actions(client, organizer, is_meetup):
    event = _make_public_event(
        organizer,
        slug=f'pinned-{"meetup" if is_meetup else "event"}',
        location='Hall A\n123 Main St\nBerlin',
        geo_lat=52.52,
        geo_lon=13.405,
        is_meetup=is_meetup,
    )

    response = client.get(f'/{organizer.slug}/{event.slug}/', secure=True)

    assert response.status_code == 200
    html = response.content.decode()
    soup = BeautifulSoup(html, 'html.parser')

    expected_osm = 'https://www.openstreetmap.org/?mlat=52.52&mlon=13.405#map=15/52.52/13.405'
    expected_directions = 'https://www.openstreetmap.org/directions?to=52.52%2C13.405'

    address_links = soup.select('a.venue-address-link')
    assert len(address_links) == 2
    for link in address_links:
        assert link['href'] == expected_osm
        assert link['target'] == '_blank'
        assert 'noopener' in link.get('rel', [])

    directions_btn = soup.select_one('a.venue-directions-btn')
    assert directions_btn is not None
    assert directions_btn['href'] == expected_directions
    assert directions_btn['target'] == '_blank'
    assert 'Get directions' in directions_btn.get_text()

    copy_buttons = soup.select('button.venue-copy-btn')
    assert len(copy_buttons) == 2
    for btn in copy_buttons:
        assert btn['data-copy-text'] == 'Hall A, 123 Main St, Berlin'
        assert btn['data-copied-label'] == 'Address copied'

    larger_link = soup.select_one('.venue-map-footer a.venue-map-larger-link')
    assert larger_link is not None
    assert larger_link['href'] == expected_osm
    assert larger_link['target'] == '_blank'
    assert 'View larger map' in larger_link.get_text()

    map_group = soup.select_one('.venue-map-stage .public-geodata-group')
    assert map_group is not None
    assert map_group['data-address'] == 'Hall A, 123 Main St, Berlin'
    assert map_group['data-osm-url'] == expected_osm
    assert map_group['data-osm-label'] == 'Open in OpenStreetMap'
    assert soup.select_one('.venue-map-stage .venue-map-card') is not None

    map_canvas = map_group.select_one('.public-geodata-map')
    assert map_canvas is not None
    assert not map_canvas.has_attr('aria-hidden')
    assert 'public_geo.js' in html


@pytest.mark.parametrize('is_meetup', [False, True])
def test_event_page_address_only_renders_search_links_copy_and_guidance(client, organizer, is_meetup):
    event = _make_public_event(
        organizer,
        slug=f'addr-only-{"meetup" if is_meetup else "event"}',
        location='Conference Center\n45 Market St',
        is_meetup=is_meetup,
    )

    response = client.get(f'/{organizer.slug}/{event.slug}/', secure=True)

    assert response.status_code == 200
    html = response.content.decode()
    soup = BeautifulSoup(html, 'html.parser')

    expected_search = 'https://www.openstreetmap.org/search?query=Conference+Center%2C+45+Market+St'
    expected_directions = 'https://www.openstreetmap.org/directions?to=Conference+Center%2C+45+Market+St'

    address_links = soup.select('a.venue-address-link')
    assert len(address_links) == 2
    for link in address_links:
        assert link['href'] == expected_search
        assert link['target'] == '_blank'

    directions_btn = soup.select_one('a.venue-directions-btn')
    assert directions_btn is not None
    assert directions_btn['href'] == expected_directions

    copy_buttons = soup.select('button.venue-copy-btn')
    assert len(copy_buttons) == 2
    assert copy_buttons[0]['data-copy-text'] == 'Conference Center, 45 Market St'

    assert soup.select_one('.public-geodata-group') is None
    assert soup.select_one('.venue-map-larger-link') is None

    unavailable = soup.select_one('.venue-map-unavailable')
    assert unavailable is not None
    assert 'Map location is currently unavailable for this address.' in unavailable.get_text()
    assert 'address link above' in unavailable.get_text()
    assert 'public_geo.js' in html


@pytest.mark.parametrize('is_meetup', [False, True])
def test_event_page_no_address_omits_venue_map_and_links(client, organizer, is_meetup):
    event = _make_public_event(
        organizer,
        slug=f'no-addr-{"meetup" if is_meetup else "event"}',
        location='',
        is_meetup=is_meetup,
    )

    response = client.get(f'/{organizer.slug}/{event.slug}/', secure=True)

    assert response.status_code == 200
    html = response.content.decode()
    soup = BeautifulSoup(html, 'html.parser')

    assert soup.select_one('.venue-map') is None
    assert soup.select_one('a.venue-address-link') is None
    assert soup.select_one('a.venue-directions-btn') is None
    assert soup.select_one('button.venue-copy-btn') is None
    assert 'public_geo.js' not in html


def test_event_page_escapes_html_in_venue_address(client, organizer):
    event = _make_public_event(
        organizer,
        slug='xss-venue',
        location='<script>alert(1)</script>\nBerlin',
        geo_lat=52.52,
        geo_lon=13.405,
    )

    response = client.get(f'/{organizer.slug}/{event.slug}/', secure=True)

    assert response.status_code == 200
    html = response.content.decode()
    assert '<script>alert(1)</script>' not in html
    assert '&lt;script&gt;alert(1)&lt;/script&gt;' in html
