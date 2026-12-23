"""Regression checks for the Video organiser sidebar Rooms and Chat dropdowns.

Ensures the section headers toggle their dropdowns without duplicating the
All Rooms / All Channels links, and that those filter options remain visually
and structurally separated from individual rooms and channels.
"""

import re
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2] / 'eventyay'
VIDEO_SIDEBAR = ROOT / 'webapp/video/src/components/OrganiserSidebar.vue'


def extract_section(source: str, start_marker: str, end_marker: str) -> str:
    start = source.index(start_marker)
    end = source.index(end_marker, start)
    return source[start:end]


@pytest.fixture(scope='module')
def sidebar_source() -> str:
    return VIDEO_SIDEBAR.read_text()


@pytest.mark.parametrize(
    ('start_marker', 'end_marker', 'fold_key', 'index_route', 'all_label'),
    [
        (
            '//- 2. Rooms & Stages (collapsible)',
            '//- Interpretation (shown only when plugin is enabled)',
            'rooms',
            'admin:rooms:index',
            'All Rooms',
        ),
        (
            '//- 3. Chat rooms (collapsible, hidden if chat_rooms is disabled)',
            '//- 4. Kiosks (collapsible, hidden if kiosks is disabled)',
            'chat',
            'admin:chat:index',
            'All Channels',
        ),
    ],
)
def test_dropdown_header_toggles_without_duplicating_all_link(
    sidebar_source: str,
    start_marker: str,
    end_marker: str,
    fold_key: str,
    index_route: str,
    all_label: str,
) -> None:
    section = extract_section(sidebar_source, start_marker, end_marker)
    header_block = section.split('.nav-sub-list', maxsplit=1)[0]
    submenu_block = section.split('.nav-sub-list', maxsplit=1)[1]

    assert f'@click="toggleFold(\'{fold_key}\')"' in header_block
    assert index_route not in header_block

    assert f"name: '{index_route}'" in submenu_block
    assert f"$t('{all_label}')" in submenu_block
    assert submenu_block.count(f"name: '{index_route}'") == 1
    assert 'router-link' not in header_block


@pytest.mark.parametrize(
    ('start_marker', 'end_marker', 'item_var'),
    [
        (
            '//- 2. Rooms & Stages (collapsible)',
            '//- Interpretation (shown only when plugin is enabled)',
            'individualRooms',
        ),
        (
            '//- 3. Chat rooms (collapsible, hidden if chat_rooms is disabled)',
            '//- 4. Kiosks (collapsible, hidden if kiosks is disabled)',
            'individualChannels',
        ),
    ],
)
def test_all_filter_option_is_separated_from_individual_items(
    sidebar_source: str,
    start_marker: str,
    end_marker: str,
    item_var: str,
) -> None:
    section = extract_section(sidebar_source, start_marker, end_marker)
    submenu_block = section.split('.nav-sub-list', maxsplit=1)[1]

    filter_match = re.search(r'router-link\.nav-link\.nav-link-second-level\.nav-link-filter\b', submenu_block)
    item_match = re.search(
        rf'router-link\.nav-link\.nav-link-second-level\.nav-link-nested\([^)]*{item_var}',
        submenu_block,
    )
    add_match = re.search(
        r'router-link\.nav-link\.nav-link-second-level\.nav-link-nested\.nav-link-add\b',
        submenu_block,
    )

    assert filter_match is not None
    assert item_match is not None
    assert add_match is not None
    assert filter_match.start() < item_match.start() < add_match.start()


def test_filter_option_and_nested_items_have_distinct_styles(sidebar_source: str) -> None:
    style_section = sidebar_source[sidebar_source.index('<style lang="stylus">') :]

    assert '&.nav-link-filter' in style_section
    assert 'border-bottom: 1px solid #e7e7e7' in style_section
    assert '&.nav-link-nested' in style_section
    assert 'padding-left: 2.6em' in style_section
    assert 'margin-left: 2.6em' in style_section
