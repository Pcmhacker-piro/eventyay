import shutil
import subprocess
from datetime import timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from bs4 import BeautifulSoup
from django.test import Client
from django.utils import timezone
from django_scopes import scope

from eventyay.agenda.views.utils import speaker_profile_display_order
from eventyay.base.models import SpeakerProfile, Submission, SubmissionStates, SubmissionType, User


REPO_APP_DIR = Path(__file__).resolve().parents[2]
ORDER_INFO_TOOLTIP_TEXT = (
    'Speakers can be arranged in a custom order to determine their display order in the Featured Speakers section. '
    'This custom order is displayed by default. To reorder only featured speakers, use the Featured filter above.'
)


@pytest.fixture
def orga_client(client: Client, user: User, team) -> Client:
    team.can_change_submissions = True
    team.is_reviewer = False
    team.save()
    client.force_login(user)
    return client


def _speaker(event, email: str, fullname: str, *, featured: bool, position: int | None = None) -> SpeakerProfile:
    user = User.objects.create_user(email=email, password='x', fullname=fullname)
    return SpeakerProfile.objects.create(
        event=event,
        user=user,
        is_featured=featured,
        position=position,
    )


def _public_names(event) -> list[str]:
    profiles = SpeakerProfile.objects.filter(event=event).order_by('-is_featured', *speaker_profile_display_order())
    return [profile.user.fullname for profile in profiles]


def _list_names(response) -> list[str]:
    return [profile.user.fullname for profile in response.context['speakers']]


@pytest.mark.django_db
def test_featured_filter_shows_only_featured_speakers_with_drag(orga_client, event):
    with scope(event=event):
        _speaker(event, 'ada@example.org', 'Ada', featured=True, position=2)
        _speaker(event, 'bea@example.org', 'Bea', featured=False, position=0)
        _speaker(event, 'cy@example.org', 'Cy', featured=True, position=1)

    response = orga_client.get(event.orga_urls.speakers, {'readiness': 'featured'})
    body = response.content.decode()
    assert response.status_code == 200
    assert _list_names(response) == ['Cy', 'Ada']
    assert 'name="readiness"' in body
    assert 'Featured' in body
    assert 'name="featured"' not in body
    assert f'dragsort-url="{event.orga_urls.speakers}?readiness=featured"' in body
    assert body.count('Move item') == 2

    sorted_featured = orga_client.get(
        event.orga_urls.speakers,
        {'readiness': 'featured', 'sort': 'speaker_name'},
    )
    sorted_body = sorted_featured.content.decode()
    assert _list_names(sorted_featured) == ['Ada', 'Cy']
    assert 'dragsort-url' not in sorted_body
    assert 'dragsort-button' not in sorted_body


@pytest.mark.django_db
def test_featured_column_sort_hides_drag_controls(orga_client, event):
    with scope(event=event):
        _speaker(event, 'ada@example.org', 'Ada', featured=True, position=1)
        _speaker(event, 'bea@example.org', 'Bea', featured=False, position=0)

    response = orga_client.get(event.orga_urls.speakers, {'sort': '-is_featured'})
    body = response.content.decode()
    assert response.status_code == 200
    assert _list_names(response) == ['Ada', 'Bea']
    assert 'dragsort-url' not in body
    assert 'dragsort-button' not in body

    default = orga_client.get(event.orga_urls.speakers)
    assert f'dragsort-url="{event.orga_urls.speakers}"' in default.content.decode()


@pytest.mark.django_db
def test_featured_filter_drag_reorders_only_featured_speakers(orga_client, event):
    with scope(event=event):
        ada = _speaker(event, 'ada@example.org', 'Ada', featured=True, position=2)
        bea = _speaker(event, 'bea@example.org', 'Bea', featured=False, position=0)
        cy = _speaker(event, 'cy@example.org', 'Cy', featured=True, position=1)
        assert _public_names(event) == ['Cy', 'Ada', 'Bea']

    saved = orga_client.post(
        f'{event.orga_urls.speakers}?readiness=featured',
        {'order': f'{ada.pk},{cy.pk}'},
    )
    assert saved.status_code == 204

    with scope(event=event):
        ada.refresh_from_db()
        bea.refresh_from_db()
        cy.refresh_from_db()
        assert (ada.position, cy.position, bea.position) == (1, 2, 0)
        assert bea.is_featured is False
        assert _public_names(event) == ['Ada', 'Cy', 'Bea']


@pytest.mark.django_db
def test_featured_filter_drag_saves_order_when_positions_are_missing(orga_client, event):
    with scope(event=event):
        ada = _speaker(event, 'ada@example.org', 'Ada', featured=True)
        bea = _speaker(event, 'bea@example.org', 'Bea', featured=False, position=0)
        cy = _speaker(event, 'cy@example.org', 'Cy', featured=True)
        assert ada.position is None
        assert cy.position is None
        assert _public_names(event) == ['Ada', 'Cy', 'Bea']

    saved = orga_client.post(
        f'{event.orga_urls.speakers}?readiness=featured',
        {'order': f'{cy.pk},{ada.pk}'},
    )
    assert saved.status_code == 204

    with scope(event=event):
        ada.refresh_from_db()
        bea.refresh_from_db()
        cy.refresh_from_db()
        assert cy.position is not None
        assert ada.position is not None
        assert cy.position < ada.position
        assert bea.position == 0
        assert bea.is_featured is False
        assert _public_names(event) == ['Cy', 'Ada', 'Bea']


ACTIVE_HANDLE = "class='dragsort-button dragsort-handle'"
DISABLED_HANDLE = "class='dragsort-handle disabled'"


def _speaker_rows(response):
    return BeautifulSoup(response.content, 'html.parser').select('tr[dragsort-id]')


@pytest.mark.django_db
@pytest.mark.parametrize('params', [{}, {'readiness': 'featured'}])
def test_speaker_list_uses_vertical_drag_handle_on_the_left(orga_client, event, params):
    with scope(event=event):
        _speaker(event, 'ada@example.org', 'Ada', featured=True, position=0)
        _speaker(event, 'cy@example.org', 'Cy', featured=True, position=1)

    response = orga_client.get(event.orga_urls.speakers, params)
    body = response.content.decode()
    assert response.status_code == 200
    assert body.count(ACTIVE_HANDLE) == 2
    assert body.count("class='dragsort-handle-icon'") == 2
    assert DISABLED_HANDLE not in body
    assert 'fa-arrows' not in body
    assert 'btn-primary dragsort-button' not in body
    rows = _speaker_rows(response)
    assert len(rows) == 2
    for row in rows:
        handle_cell, name_cell = row.find_all('td', recursive=False)[:2]
        assert handle_cell.select_one('button.dragsort-handle[draggable="true"]')
        assert 'speaker-list-name-cell' in name_cell['class']


@pytest.mark.django_db
def test_speaker_list_drag_handle_label_uses_event_name(orga_client, event):
    with scope(event=event):
        profile = _speaker(event, 'ada@example.org', 'Account Ada', featured=False, position=0)
        profile.display_name = 'Event Ada'
        profile.save(update_fields=['display_name'])

    response = orga_client.get(event.orga_urls.speakers)
    body = response.content.decode()
    assert response.status_code == 200
    assert "aria-label='Move Event Ada'" in body
    assert 'Move Account Ada' not in body


@pytest.mark.django_db
def test_speaker_list_drag_handle_is_disabled_outside_position_order(orga_client, event):
    with scope(event=event):
        _speaker(event, 'ada@example.org', 'Ada', featured=False, position=1)
        _speaker(event, 'bea@example.org', 'Bea', featured=False, position=0)

    response = orga_client.get(event.orga_urls.speakers, {'sort': 'user__fullname'})
    body = response.content.decode()
    assert response.status_code == 200
    assert body.count(DISABLED_HANDLE) == 2
    assert ACTIVE_HANDLE not in body
    assert 'dragsort-url' not in body
    rows = _speaker_rows(response)
    assert len(rows) == 2
    for row in rows:
        handle = row.select_one('.dragsort-handle')
        assert handle.name == 'span'
        assert not handle.has_attr('tabindex')
        assert not handle.select('a, button, input, [tabindex]')
        assert not row.select('[draggable]')


@pytest.mark.django_db
def test_speaker_list_drag_order_survives_reload(orga_client, event):
    with scope(event=event):
        ada = _speaker(event, 'ada@example.org', 'Ada', featured=False, position=0)
        bea = _speaker(event, 'bea@example.org', 'Bea', featured=False, position=1)
        cy = _speaker(event, 'cy@example.org', 'Cy', featured=False, position=2)

    assert _list_names(orga_client.get(event.orga_urls.speakers)) == ['Ada', 'Bea', 'Cy']

    saved = orga_client.post(event.orga_urls.speakers, {'order': f'{cy.pk},{ada.pk},{bea.pk}'})
    assert saved.status_code == 204

    reloaded = orga_client.get(event.orga_urls.speakers)
    assert _list_names(reloaded) == ['Cy', 'Ada', 'Bea']
    assert reloaded.content.decode().count(ACTIVE_HANDLE) == 3


@pytest.mark.django_db
def test_featured_and_arrival_buttons_still_update(orga_client, event):
    now = timezone.now()
    event.date_from = now
    event.date_to = now + timedelta(days=1)
    event.save(update_fields=['date_from', 'date_to'])
    with scope(event=event):
        profile = _speaker(event, 'ada@example.org', 'Ada', featured=False, position=0)
        submission_type = SubmissionType.objects.create(event=event, name='Talk', default_duration=30)
        submission = Submission.objects.create(
            title='Opening',
            event=event,
            submission_type=submission_type,
            abstract='Abstract',
            content_locale='en',
            state=SubmissionStates.ACCEPTED,
        )
        submission.speakers.add(profile.user)

    featured = orga_client.post(profile.orga_urls.toggle_featured)
    assert featured.status_code == 200
    arrived = orga_client.post(f'{profile.orga_urls.toggle_arrived}?next={event.orga_urls.speakers}')
    assert arrived.status_code == 302

    with scope(event=event):
        profile.refresh_from_db()
        assert profile.is_featured is True
        assert profile.has_arrived is True


@pytest.mark.django_db
@pytest.mark.parametrize(
    'sort_key',
    ['speaker_name', '-accepted_submission_count', 'submission_count', '-is_featured', 'has_arrived'],
)
def test_clear_sorting_button_visibility_and_restores_custom_order(orga_client, event, sort_key):
    with scope(event=event):
        ada = _speaker(event, 'ada@example.org', 'Ada', featured=False, position=2)
        bea = _speaker(event, 'bea@example.org', 'Bea', featured=True, position=0)
        cy = _speaker(event, 'cy@example.org', 'Cy', featured=False, position=1)
        submission_type = SubmissionType.objects.create(event=event, name='Talk', default_duration=30)
        sub = Submission.objects.create(
            title='Ada Talk',
            event=event,
            submission_type=submission_type,
            abstract='Abstract',
            content_locale='en',
            state=SubmissionStates.ACCEPTED,
        )
        sub.speakers.add(ada.user)

    default_res = orga_client.get(event.orga_urls.speakers)
    assert default_res.status_code == 200
    assert _list_names(default_res) == ['Bea', 'Cy', 'Ada']
    default_soup = BeautifulSoup(default_res.content, 'html.parser')
    assert default_soup.select_one('thead a.speaker-clear-sort-btn') is None
    assert f'dragsort-url="{event.orga_urls.speakers}"' in default_res.text

    sorted_res = orga_client.get(event.orga_urls.speakers, {'sort': sort_key})
    assert sorted_res.status_code == 200
    sorted_soup = BeautifulSoup(sorted_res.content, 'html.parser')
    clear_btn = sorted_soup.select_one('thead a.speaker-clear-sort-btn')
    assert clear_btn is not None
    assert 'Clear sorting' in clear_btn.get_text(' ', strip=True)
    assert clear_btn.select_one('i.fa-undo') is not None
    assert 'dragsort-url' not in sorted_res.text
    assert ACTIVE_HANDLE not in sorted_res.text

    # Temporary sorting must not overwrite the saved custom positions.
    with scope(event=event):
        ada.refresh_from_db()
        bea.refresh_from_db()
        cy.refresh_from_db()
        assert (bea.position, cy.position, ada.position) == (0, 1, 2)

    cleared_res = orga_client.get(f'{event.orga_urls.speakers}{clear_btn["href"]}')
    assert cleared_res.status_code == 200
    assert _list_names(cleared_res) == ['Bea', 'Cy', 'Ada']
    assert BeautifulSoup(cleared_res.content, 'html.parser').select_one('thead a.speaker-clear-sort-btn') is None
    assert f'dragsort-url="{event.orga_urls.speakers}"' in cleared_res.text
    assert cleared_res.text.count(ACTIVE_HANDLE) == 3


@pytest.mark.django_db
def test_clear_sorting_preserves_search_and_filters_and_resets_page(orga_client, event):
    with scope(event=event):
        _speaker(event, 'ada@example.org', 'Ada Alpha', featured=True, position=2)
        _speaker(event, 'bea@example.org', 'Bea Beta', featured=False, position=0)
        _speaker(event, 'cy@example.org', 'Cy Alpha', featured=True, position=1)

    filtered_sorted = orga_client.get(
        event.orga_urls.speakers,
        {'q': 'Alpha', 'readiness': 'featured', 'sort': 'speaker_name', 'page_size': '1', 'page': '2'},
    )
    assert filtered_sorted.status_code == 200
    assert _list_names(filtered_sorted) == ['Cy Alpha']

    soup = BeautifulSoup(filtered_sorted.content, 'html.parser')
    clear_btn = soup.select_one('thead a.speaker-clear-sort-btn')
    assert clear_btn is not None
    query = parse_qs(urlparse(clear_btn['href']).query)
    assert query.get('q') == ['Alpha']
    assert query.get('readiness') == ['featured']
    assert query.get('page_size') == ['1']
    assert 'sort' not in query
    assert 'page' not in query

    cleared = orga_client.get(f'{event.orga_urls.speakers}{clear_btn["href"]}')
    assert cleared.status_code == 200
    assert cleared.context['page_obj'].number == 1
    assert _list_names(cleared) == ['Cy Alpha']
    assert f'dragsort-url="{event.orga_urls.speakers}?readiness=featured"' in cleared.text

    # Clicking active sort link again continues to clear sorting while keeping filters.
    active_sort_link = soup.select_one('thead a.sort-link.sort-active')
    assert active_sort_link is not None
    toggle_query = parse_qs(urlparse(active_sort_link['href']).query)
    assert toggle_query.get('q') == ['Alpha']
    assert toggle_query.get('readiness') == ['featured']
    assert 'sort' not in toggle_query


@pytest.mark.django_db
def test_filtered_search_reordering_preserves_excluded_speakers_order(orga_client, event):
    with scope(event=event):
        s1 = _speaker(event, 's1@example.org', 'Alpha One', featured=True, position=0)
        s2 = _speaker(event, 's2@example.org', 'Beta Two', featured=False, position=1)
        s3 = _speaker(event, 's3@example.org', 'Alpha Three', featured=True, position=2)
        s4 = _speaker(event, 's4@example.org', 'Gamma Four', featured=False, position=3)

    filtered = orga_client.get(event.orga_urls.speakers, {'q': 'Alpha'})
    assert filtered.status_code == 200
    assert _list_names(filtered) == ['Alpha One', 'Alpha Three']

    saved = orga_client.post(event.orga_urls.speakers, {'order': f'{s3.pk},{s1.pk}'})
    assert saved.status_code == 204

    with scope(event=event):
        s1.refresh_from_db()
        s2.refresh_from_db()
        s3.refresh_from_db()
        s4.refresh_from_db()
        assert (s3.position, s2.position, s1.position, s4.position) == (0, 1, 2, 3)

    reloaded = orga_client.get(event.orga_urls.speakers)
    assert _list_names(reloaded) == ['Alpha Three', 'Beta Two', 'Alpha One', 'Gamma Four']


@pytest.mark.django_db
def test_speaker_order_info_icon_and_tooltip_in_table_header(orga_client, event):
    with scope(event=event):
        _speaker(event, 'ada@example.org', 'Ada', featured=False, position=0)

    response = orga_client.get(event.orga_urls.speakers)
    assert response.status_code == 200
    soup = BeautifulSoup(response.content, 'html.parser')
    header_cell = soup.select_one('thead th.dragsort-handle-column')
    assert header_cell is not None

    info_btn = header_cell.select_one('button.speaker-order-info-btn[type="button"]')
    assert info_btn is not None
    assert info_btn.get('aria-describedby') == 'speaker-order-info-tooltip'
    assert info_btn.get('aria-expanded') == 'false'
    assert info_btn.select_one('i.fa-info-circle') is not None

    tooltip = header_cell.select_one('#speaker-order-info-tooltip[role="tooltip"]')
    assert tooltip is not None
    assert tooltip.get_text(' ', strip=True) == ORDER_INFO_TOOLTIP_TEXT


@pytest.mark.django_db
def test_public_featured_speakers_section_reflects_custom_and_filtered_order(orga_client, client, event):
    with scope(event=event):
        ada = _speaker(event, 'ada@example.org', 'Ada', featured=True, position=2)
        bea = _speaker(event, 'bea@example.org', 'Bea', featured=False, position=0)
        cy = _speaker(event, 'cy@example.org', 'Cy', featured=True, position=1)
        event.feature_flags['show_featured_speakers'] = 'always'
        event.save(update_fields=['feature_flags'])

    # Temporary sort on organizer list must not alter public Featured Speakers order.
    orga_client.get(event.orga_urls.speakers, {'sort': 'speaker_name'})
    landing = client.get(event.urls.base)
    assert landing.status_code == 200
    assert [sp['name'] for sp in landing.context['featured_speakers']] == ['Cy', 'Ada']

    # Reordering under Featured filter updates public Featured Speakers and preserves non-featured order.
    saved = orga_client.post(
        f'{event.orga_urls.speakers}?readiness=featured',
        {'order': f'{ada.pk},{cy.pk}'},
    )
    assert saved.status_code == 204

    updated_landing = client.get(event.urls.base)
    assert updated_landing.status_code == 200
    assert [sp['name'] for sp in updated_landing.context['featured_speakers']] == ['Ada', 'Cy']
    with scope(event=event):
        bea.refresh_from_db()
        assert bea.position == 0


def test_speaker_order_info_js_supports_touch_keyboard_hover_and_mobile_labels():
    node = shutil.which('node')
    assert node, 'Node.js is required to test speaker_list_order_info.js and tableFlipLabels.js.'

    info_js_path = REPO_APP_DIR / 'eventyay/static/orga/js/speaker_list_order_info.js'
    flip_js_path = REPO_APP_DIR / 'eventyay/static/orga/js/tableFlipLabels.js'
    node_script = r"""
const assert = require('assert');
const fs = require('fs');
const vm = require('vm');

const docListeners = {};
const winListeners = {};
const makeClassList = () => {
    const set = new Set();
    return {
        add: (...cls) => cls.forEach((c) => set.add(c)),
        remove: (...cls) => cls.forEach((c) => set.delete(c)),
        toggle: (c, force) => {
            if (force === undefined) {
                if (set.has(c)) { set.delete(c); return false; }
                set.add(c); return true;
            }
            if (force) set.add(c); else set.delete(c);
            return !!force;
        },
        contains: (c) => set.has(c),
    };
};

const tooltip = {
    classList: makeClassList(),
    style: { setProperty() {} },
    getBoundingClientRect: () => ({ width: 280, height: 96, left: 0, top: 0 }),
};
const button = {
    attrs: { 'aria-expanded': 'false' },
    setAttribute(k, v) { this.attrs[k] = v; },
    getAttribute(k) { return this.attrs[k]; },
    getBoundingClientRect: () => ({ left: 16, right: 40, top: 100, bottom: 124, width: 24, height: 24 }),
    closest(sel) {
        if (sel === '[data-speaker-order-info-toggle]') return this;
        if (sel === '[data-speaker-order-info]') return wrapper;
        return null;
    },
};
const wrapper = {
    classList: makeClassList(),
    focused: false,
    hovered: false,
    contains: (el) => el === button || el === tooltip || el === wrapper,
    matches: (sel) => (sel === ':focus-within' ? wrapper.focused : sel === ':hover' ? wrapper.hovered : false),
    querySelector(sel) {
        if (sel === '[data-speaker-order-info-toggle]') return button;
        if (sel === '[role="tooltip"]') return tooltip;
        return null;
    },
};

global.window = {
    innerWidth: 1280,
    innerHeight: 800,
    matchMedia: () => ({ matches: true }),
    addEventListener(type, fn) {
        (winListeners[type] = winListeners[type] || []).push(fn);
    },
};
global.document = {
    documentElement: { clientWidth: 1280, clientHeight: 800 },
    addEventListener(type, fn) {
        (docListeners[type] = docListeners[type] || []).push(fn);
    },
    querySelectorAll(sel) {
        if (sel === '[data-speaker-order-info]' || sel === '[data-speaker-order-info].is-open') {
            return sel.endsWith('.is-open') && !wrapper.classList.contains('is-open') ? [] : [wrapper];
        }
        return [];
    },
};
global.getComputedStyle = () => ({ direction: 'ltr' });

vm.runInThisContext(fs.readFileSync(process.argv[1], 'utf8'), { filename: process.argv[1] });

// Touch tap toggles tooltip open and closed, and outside tap closes it.
docListeners.click.forEach((fn) => fn({ target: button }));
assert.strictEqual(wrapper.classList.contains('is-open'), true);
assert.strictEqual(button.getAttribute('aria-expanded'), 'true');
assert.strictEqual(tooltip.classList.contains('is-fixed'), true);

docListeners.click.forEach((fn) => fn({ target: { closest: () => null } }));
assert.strictEqual(wrapper.classList.contains('is-open'), false);
assert.strictEqual(button.getAttribute('aria-expanded'), 'false');

// Keyboard focus opens tooltip and Escape dismisses it.
wrapper.focused = true;
docListeners.focusin.forEach((fn) => fn({ target: button }));
assert.strictEqual(button.getAttribute('aria-expanded'), 'true');
assert.strictEqual(wrapper.classList.contains('is-dismissed'), false);

docListeners.keydown.forEach((fn) => fn({ key: 'Escape' }));
assert.strictEqual(wrapper.classList.contains('is-dismissed'), true);
assert.strictEqual(button.getAttribute('aria-expanded'), 'false');

// Verify tableFlipLabels ignores tooltip and clear-sorting text.
const flipCode = fs.readFileSync(process.argv[2], 'utf8');
global.onReady = () => {};
vm.runInThisContext(
    flipCode + '\n;global.__normalizeHeader = normalizeTableHeaderLabel;',
    { filename: process.argv[2] },
);
let queriedSelector = null;
let removedNodes = 0;
const headerStub = {
    cloneNode() {
        return {
            textContent: 'Name',
            querySelectorAll(sel) {
                queriedSelector = sel;
                return [{ remove() { removedNodes += 1; } }];
            },
        };
    },
};
assert.strictEqual(global.__normalizeHeader(headerStub), 'Name');
assert.strictEqual(queriedSelector, '[role="tooltip"], .speaker-clear-sort-btn');
assert.strictEqual(removedNodes, 1);
"""
    subprocess.run([node, '-e', node_script, str(info_js_path), str(flip_js_path)], check=True)
