"""Regression tests for dropdown word-wrapping and viewport containment across Eventyay."""

from pathlib import Path

import pytest
import sass
from bs4 import BeautifulSoup
from django.test import Client
from django.urls import reverse

from eventyay.base.models import User


ROOT = Path(__file__).resolve().parents[2] / 'eventyay'
STATIC = ROOT / 'static'


def test_choices_css_overrides_break_all_and_allows_wider_dropdowns():
    css = (STATIC / 'common/css/_forms.css').read_text()
    assert 'word-break: break-all' not in css
    assert 'overflow-wrap: anywhere' not in css
    assert 'word-break: normal;' in css
    assert 'overflow-wrap: break-word;' in css
    assert 'width: max-content;' in css
    assert 'min-width: 100%;' in css
    assert '.choices__list.choices__list--dropdown' in css
    assert '.choices__list[aria-expanded]' in css


def test_searchable_select_css_wraps_between_words_without_truncation():
    css = (STATIC / 'common/css/searchable-select.css').read_text()
    assert 'overflow-wrap: anywhere' not in css
    assert 'text-overflow: ellipsis' not in css
    assert css.count('word-break: normal;') >= 2
    assert css.count('overflow-wrap: break-word;') >= 2
    assert 'width: max-content;' in css


def test_shared_dropdown_and_dashboard_css_wrap_between_words():
    dropdown_css = (STATIC / 'common/css/_dropdown.css').read_text()
    assert 'max-width: min(400px, calc(100vw - 1rem));' in dropdown_css
    assert 'word-break: normal;' in dropdown_css
    assert 'overflow-wrap: break-word;' in dropdown_css

    dashboard_css = (STATIC / 'eventyay-common/css/common_dashboard.css').read_text()
    multi_option_idx = dashboard_css.rindex('.td-analytics-multi-option {')
    multi_option_end = dashboard_css.index('}', multi_option_idx)
    multi_option_rule = dashboard_css[multi_option_idx:multi_option_end]
    assert 'white-space: nowrap' not in multi_option_rule
    assert 'white-space: normal;' in multi_option_rule
    assert 'word-break: normal;' in multi_option_rule
    assert 'overflow-wrap: break-word;' in multi_option_rule

    orga_layout = (STATIC / 'orga/css/_layout.css').read_text()
    outbox_idx = orga_layout.index('#outbox-search.search-form > .form-group .choices__inner')
    outbox_end = orga_layout.index('}', outbox_idx)
    outbox_rule = orga_layout[outbox_idx:outbox_end]
    assert 'min-height: var(--outbox-control-height);' in outbox_rule
    assert 'height: auto;' in outbox_rule


@pytest.mark.parametrize(
    'scss_rel_path',
    [
        'pretixcontrol/scss/main.scss',
        'pretixpresale/scss/main.scss',
    ],
)
def test_tickets_scss_compiles_with_dropdown_word_wrapping(scss_rel_path: str):
    compiled = sass.compile(filename=str(STATIC / scss_rel_path))
    assert 'word-break: normal;' in compiled
    assert 'overflow-wrap: break-word;' in compiled
    assert 'max-width: calc(100vw - 1rem);' in compiled


def test_vue_dropdown_components_wrap_between_words():
    speakers_vue = (ROOT / 'webapp/schedule/src/components/SpeakersList.vue').read_text()
    dropdown_idx = speakers_vue.index('.dropdown-menu\n\t\t\tposition: absolute')
    dropdown_section = speakers_vue[dropdown_idx : dropdown_idx + 900]
    assert 'overflow-wrap: anywhere' not in dropdown_section
    assert 'word-break: normal' in dropdown_section
    assert 'overflow-wrap: break-word' in dropdown_section

    toolbar_vue = (ROOT / 'webapp/schedule/src/components/ScheduleToolbar.vue').read_text()
    filter_label_idx = toolbar_vue.index('.filter-dropdown-label\n')
    filter_label_section = toolbar_vue[filter_label_idx : filter_label_idx + 180]
    assert 'white-space: nowrap' not in filter_label_section
    assert 'white-space: normal' in filter_label_section
    assert 'word-break: normal' in filter_label_section
    assert 'overflow-wrap: break-word' in filter_label_section

    video_dropdown = (ROOT / 'webapp/video/src/components/VideoProviderDropdown.vue').read_text()
    assert 'min-height: 36px' in video_dropdown
    assert 'word-break: normal' in video_dropdown
    assert 'overflow-wrap: break-word' in video_dropdown


@pytest.mark.django_db
def test_orga_speakers_and_submissions_pages_load_shared_dropdown_assets(
    client: Client,
    user: User,
    team,
    event,
):
    team.can_change_event_settings = True
    team.can_change_submissions = True
    team.save()
    client.force_login(user)

    speakers_url = reverse('orga:speakers.list', kwargs={'organizer': event.organizer.slug, 'event': event.slug})
    speakers_resp = client.get(speakers_url)
    assert speakers_resp.status_code == 200
    speakers_html = speakers_resp.content.decode()
    assert 'Confirmed speakers' in speakers_html
    assert 'Missing biography' in speakers_html
    assert 'Missing speaker photo' in speakers_html
    assert 'Non-accepted submitters' in speakers_html

    doc = BeautifulSoup(speakers_html, 'html.parser')
    hrefs = [link.get('href', '') for link in doc.select('link[rel="stylesheet"]')]
    choices_idx = next(i for i, h in enumerate(hrefs) if 'vendored/choices/choices.min.css' in h)
    forms_idx = next(i for i, h in enumerate(hrefs) if 'common/css/_forms.css' in h)
    assert choices_idx < forms_idx

    scripts = [script.get('src', '') for script in doc.select('script[src]')]
    base_idx = next(i for i, s in enumerate(scripts) if 'common/js/base.js' in s)
    tools_idx = next(i for i, s in enumerate(scripts) if 'common/js/formTools.js' in s)
    assert base_idx < tools_idx

    submissions_url = reverse('orga:submissions.list', kwargs={'organizer': event.organizer.slug, 'event': event.slug})
    submissions_resp = client.get(submissions_url)
    assert submissions_resp.status_code == 200
    submissions_doc = BeautifulSoup(submissions_resp.content.decode(), 'html.parser')
    assert submissions_doc.select_one('select.enhanced') is not None
