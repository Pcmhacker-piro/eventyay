import re
from pathlib import Path


APP_DIR = Path(__file__).resolve().parents[2]
VIDEO_DIR = APP_DIR / 'eventyay/webapp/video'
APP_VUE = VIDEO_DIR / 'src/App.vue'
ORGANISER_SIDEBAR_VUE = VIDEO_DIR / 'src/components/OrganiserSidebar.vue'
ROOMS_SIDEBAR_VUE = VIDEO_DIR / 'src/components/RoomsSidebar.vue'


def test_app_content_snaps_only_for_admin_view():
    """Admin views snap padding-left on sidebar toggle while attendee room pages stay untouched."""
    app_vue = APP_VUE.read_text(encoding='utf-8')

    app_content_block = re.search(r'\.app-content\n(.*?)\n\t\.sidebar-backdrop', app_vue, flags=re.S)
    assert app_content_block is not None
    content_styles = app_content_block.group(1)

    assert 'transition: padding-left 0.2s cubic-bezier(0.4, 0, 0.2, 1)' in content_styles

    admin_block = re.search(r'&\.is-admin-view\n(.*?)\n\t\t\+above', content_styles, flags=re.S)
    assert admin_block is not None
    assert 'transition: none' in admin_block.group(1)


def test_organiser_sidebar_matches_tickets_snap_and_peek_behaviour():
    """OrganiserSidebar snaps on toggle, peeks on hover/focus with hold-width, and honors reduced motion."""
    sidebar_vue = ORGANISER_SIDEBAR_VUE.read_text(encoding='utf-8')

    # Snap on collapse/expand toggle without a base width transition
    assert "'sidebar-collapse-snap': isTogglingCollapse" in sidebar_vue
    assert re.search(r'watch:\s*\{\s*collapsed\(\)\s*\{[^}]*isTogglingCollapse\s*=\s*true', sidebar_vue, flags=re.S)
    above_m_block = re.search(r"\+above\('m'\)\n(.*?)\n\t\+below\('m'\)", sidebar_vue, flags=re.S)
    assert above_m_block is not None
    assert 'transition: none' in above_m_block.group(1)

    # Peek on both :focus-within and @media (hover: hover) without floating shadow or z-index lift
    assert '&:focus-within\n\t\t\t\torganiser-sidebar-peek()' in above_m_block.group(1)
    assert '@media screen and (min-width: ($mq.measures.m + 1)) and (hover: hover)' in sidebar_vue
    assert '2px 0 8px rgba(0, 0, 0, 0.15)' not in sidebar_vue
    assert 'z-index: 160' not in sidebar_vue

    # Labels/event title hold 250px during the 0.2s peek tween and skip animation under reduced motion
    assert '@keyframes organiser-sidebar-hold-width' in sidebar_vue
    assert 'animation: organiser-sidebar-hold-width 0.2s' in sidebar_vue
    assert '(prefers-reduced-motion: no-preference)' in sidebar_vue
    assert '(prefers-reduced-motion: reduce)' in sidebar_vue

    # Closed submenus stay closed during peek (v-show inline display: none is not overridden by !important)
    peek_block = re.search(r'organiser-sidebar-peek\(\)\n(.*?)\n\.c-organiser-sidebar', sidebar_vue, flags=re.S)
    assert peek_block is not None
    assert '!important' not in peek_block.group(1)
    assert 'v-show="openFolds.rooms"' in sidebar_vue


def test_mobile_drawer_and_attendee_sidebar_stay_unchanged():
    """Phone off-canvas drawer stays isolated and RoomsSidebar is untouched."""
    sidebar_vue = ORGANISER_SIDEBAR_VUE.read_text(encoding='utf-8')
    rooms_sidebar_vue = ROOMS_SIDEBAR_VUE.read_text(encoding='utf-8')

    below_m_block = re.search(r"\+below\('m'\)\n(.*?)\n\t\.startpage-sidebar-inner", sidebar_vue, flags=re.S)
    assert below_m_block is not None
    assert 'transform: translateX(-100%)' in below_m_block.group(1)
    assert 'sidebar-mobile-open' in below_m_block.group(1)
    assert 'organiser-sidebar-peek' not in below_m_block.group(1)

    assert 'organiser-sidebar-hold-width' not in rooms_sidebar_vue
    assert 'sidebar-collapse-snap' not in rooms_sidebar_vue
