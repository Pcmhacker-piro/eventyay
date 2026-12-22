from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from asgiref.sync import async_to_sync
from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils.timezone import now
from django_scopes import scopes_disabled

from eventyay.base.models import Event, Order, OrderPosition, Product, User
from eventyay.base.services.connections import (
    get_event_active_user_ids,
    ping_connection,
    register_user_connection,
    unregister_user_connection,
)
from eventyay.base.services.user import (
    get_users_last_active_by_ids,
    latest_paid_ticket_rows_by_email,
    list_users,
    list_users_table,
    set_user_banned,
    set_user_free,
    set_user_silenced,
    update_user,
)
from eventyay.core.permissions import Permission
from eventyay.eventyay_common.utils import encode_email
from eventyay.features.live.exceptions import ConsumerException
from eventyay.features.live.modules.auth import AuthModule


fetch_table = getattr(list_users_table, 'func', list_users_table)
search_users = getattr(list_users, 'func', list_users)


@pytest.fixture(autouse=True)
def no_scopes():
    cache.clear()
    with scopes_disabled():
        yield


def make_video_user(event, name=None, *, company=None, email=None, **kwargs):
    profile = {'fields': {}}
    if name is not None:
        profile['display_name'] = name
    if company is not None:
        profile['fields']['company'] = company
    if email is not None:
        profile['contact_email'] = email
    return User.objects.create(event=event, profile=profile, **kwargs)


def make_paid_ticket(event, email, code):
    product = Product.objects.create(event=event, name='Ticket', default_price=Decimal('0.00'))
    order = Order.objects.create(
        code=code,
        event=event,
        email=email,
        status=Order.STATUS_PAID,
        datetime=now(),
        expires=now() + timedelta(days=5),
        total=Decimal('0.00'),
    )
    return OrderPosition.objects.create(order=order, product=product, price=Decimal('0.00'))


def table(event, **kwargs):
    return fetch_table(event.id, **{'include_banned': True, 'include_private': True, **kwargs})


def ids(result):
    return [int(row['id']) for row in result['results']]


@pytest.fixture
def three_users(event):
    """Users whose order differs per column, the last one without any sortable value."""
    alice = make_video_user(
        event,
        'alice',
        company='Zeta',
        email='m@example.invalid',
        last_login=now() - timedelta(days=2),
        moderation_state='silenced',
    )
    bob = make_video_user(
        event, 'Bob', company='acme', email='B@example.invalid', last_login=now(), moderation_state='banned'
    )
    blank = make_video_user(event, '', company='', email='')
    return SimpleNamespace(alice=alice.pk, bob=bob.pk, blank=blank.pk)


@pytest.mark.django_db
@pytest.mark.parametrize(
    ('order_by', 'ascending'),
    [
        ('name', ['alice', 'bob']),
        ('organization', ['bob', 'alice']),
        ('email', ['bob', 'alice']),
        ('last_active', ['alice', 'bob']),
    ],
)
def test_sort_ignores_case_and_keeps_blank_values_last(event, three_users, order_by, ascending):
    expected = [getattr(three_users, name) for name in ascending]
    assert ids(table(event, order_by=order_by, order='asc')) == [*expected, three_users.blank]
    assert ids(table(event, order_by=order_by, order='desc')) == [*reversed(expected), three_users.blank]


@pytest.mark.django_db
def test_sort_by_id_and_moderation_state(event, three_users):
    u = three_users
    assert ids(table(event, order_by='id', order='asc')) == [u.alice, u.bob, u.blank]
    assert ids(table(event, order_by='id', order='desc')) == [u.blank, u.bob, u.alice]
    assert ids(table(event, order_by='moderation_state', order='asc')) == [u.blank, u.bob, u.alice]
    assert ids(table(event, order_by='moderation_state', order='desc')) == [u.alice, u.bob, u.blank]


@pytest.mark.django_db
def test_defaults_to_most_recently_active_first(event, three_users):
    expected = [three_users.bob, three_users.alice, three_users.blank]
    assert ids(table(event)) == expected
    for invalid in ('password', None, ['name'], {'name': 'asc'}):
        assert ids(table(event, order_by=invalid)) == expected


@pytest.mark.django_db
def test_pages_do_not_overlap_when_sort_values_are_equal(event):
    users = [make_video_user(event, 'same name').pk for _ in range(60)]
    pages = [table(event, page=n, order_by='name', order='asc') for n in (1, 2, 3)]

    assert [len(p['results']) for p in pages] == [25, 25, 10]
    assert [pk for p in pages for pk in ids(p)] == users
    assert {(p['total'], p['total_pages'], p['page_size']) for p in pages} == {(60, 3, 25)}


@pytest.mark.django_db
def test_page_and_page_size_are_limited(event):
    for _ in range(30):
        make_video_user(event, 'user')

    beyond = table(event, page=99)
    assert (beyond['page'], len(beyond['results'])) == (2, 5)
    assert table(event, page='nonsense')['page'] == 1
    assert len(table(event, page_size=50)['results']) == 30
    assert table(event, page_size=5000)['page_size'] == 25
    assert table(event, page_size=None)['page_size'] == 25


@pytest.mark.django_db
def test_empty_event_has_one_empty_page(event):
    assert table(event) == {'results': [], 'total': 0, 'page': 1, 'total_pages': 1, 'page_size': 25}


@pytest.mark.django_db
def test_search_matches_every_supported_field(event):
    target = make_video_user(
        event,
        'Grace Hopper',
        company='Navy Labs',
        email='grace@example.invalid',
        token_id=encode_email('grace@example.invalid'),
    )
    make_video_user(event, 'Someone Else', company='Other', email='else@example.invalid')
    position = make_paid_ticket(event, 'Grace@example.invalid', 'GRACE1')

    for term in ('hopper', 'navy', 'GRACE@example', str(target.pk), 'grace1', position.secret):
        result = table(event, search=term)
        assert ids(result) == [target.pk], term
        assert result['total'] == 1
    assert table(event, search='no such user')['total'] == 0


@pytest.mark.django_db
def test_search_finds_ticket_of_user_without_stored_email(event):
    """Older video users only have the hash of their order email as token."""
    target = make_video_user(event, 'Grace', token_id=encode_email('grace@example.invalid'))
    position = make_paid_ticket(event, 'grace@example.invalid', 'GRACE1')

    for term in ('GRACE1', position.secret):
        (row,) = table(event, search=term)['results']
        assert (int(row['id']), row['order_code']) == (target.pk, 'GRACE1')


@pytest.mark.django_db
def test_search_finds_legacy_user_by_the_email_the_row_shows(event):
    target = make_video_user(event, 'Grace', token_id=encode_email('grace@example.invalid'))
    make_paid_ticket(event, 'grace@example.invalid', 'GRACE1')
    make_video_user(event, 'Other')

    result = table(event, search='GRACE@example')
    assert ids(result) == [target.pk]
    assert result['results'][0]['email'] == 'grace@example.invalid'


@pytest.mark.django_db
def test_email_lookup_is_case_insensitive_and_keeps_every_buyer(event):
    make_paid_ticket(event, 'Ann@Example.invalid', 'ANN1')
    make_paid_ticket(event, 'bob@example.invalid', 'BOB1')

    rows = latest_paid_ticket_rows_by_email(event.id, ['ann@example.invalid', 'BOB@example.invalid', ' '])
    assert {key: row['order_code'] for key, row in rows.items()} == {
        'ann@example.invalid': 'ANN1',
        'bob@example.invalid': 'BOB1',
    }


@pytest.mark.django_db
def test_row_with_malformed_profile_fields_does_not_break_the_table(event):
    broken = User.objects.create(event=event, profile={'display_name': 'Broken', 'fields': 1})
    fine = make_video_user(event, 'Fine', company='Acme')

    result = table(event)
    assert sorted(ids(result)) == sorted([broken.pk, fine.pk])


@pytest.mark.django_db
@pytest.mark.parametrize('profile', [['x'], 'x', 1])
def test_row_with_a_profile_that_is_not_an_object_does_not_break_the_table(event, profile):
    broken = User.objects.create(event=event, profile=profile)
    fine = make_video_user(event, 'Fine')

    result = table(event, order_by='id', order='asc')
    assert ids(result) == [broken.pk, fine.pk]
    assert result['results'][0]['profile'] == {}


@pytest.mark.django_db
def test_row_with_a_contact_email_that_is_not_text_uses_the_next_email(event):
    without_email = User.objects.create(event=event, profile={'contact_email': 5})
    with_email = User.objects.create(event=event, profile={'contact_email': ['x']}, email='grace@example.invalid')

    rows = {int(row['id']): row['email'] for row in table(event)['results']}
    assert rows == {without_email.pk: '', with_email.pk: 'grace@example.invalid'}


@pytest.mark.django_db
def test_invalid_stored_profile_fields_do_not_block_other_changes(event):
    user = User.objects.create(event=event, profile={'display_name': 'Old', 'fields': None})

    update_user(event.id, user.pk, data={'profile': {'display_name': 'New', 'fields': None}}, serialize=False)
    user.refresh_from_db()
    assert user.profile == {'display_name': 'New', 'fields': None}

    with pytest.raises(ConsumerException):
        update_user(event.id, user.pk, data={'profile': {'display_name': 'New', 'fields': 1}}, serialize=False)


@pytest.mark.django_db
def test_ticket_search_finds_user_created_from_another_spelling_of_the_email(event):
    older = make_paid_ticket(event, 'Buyer@example.invalid', 'OLDER')
    Order.objects.filter(pk=older.order_id).update(datetime=now() - timedelta(days=2))
    newer = make_paid_ticket(event, 'buyer@example.invalid', 'NEWER')
    holder = make_video_user(event, 'Legacy', token_id=encode_email('Buyer@example.invalid'))

    for term in ('NEWER', newer.secret):
        (row,) = table(event, search=term)['results']
        assert (int(row['id']), row['order_code']) == (holder.pk, 'NEWER')
    assert table(event, search=older.secret)['total'] == 0


@pytest.mark.django_db
def test_ticket_search_ignores_the_case_of_the_stored_token(event):
    # The hash of this address contains letters, so lowercasing changes the token.
    token = encode_email('grace@example.invalid').lower()
    assert token != token.upper()
    target = make_video_user(event, 'Grace', token_id=token)
    position = make_paid_ticket(event, 'grace@example.invalid', 'GRACE1')

    (row,) = table(event, search=position.secret)['results']
    assert (int(row['id']), row['ticket_code']) == (target.pk, position.secret)


@pytest.mark.django_db
def test_search_finds_legacy_user_by_the_account_email_the_row_shows(event):
    User.objects.create_user(email='grace@example.invalid', password='x')
    User.objects.create_user(email='other@example.invalid', password='x')
    target = make_video_user(event, 'G', token_id=encode_email('grace@example.invalid'))
    # This row shows its stored email, so the account email must not match it.
    make_video_user(event, 'H', email='new@example.invalid', token_id=encode_email('other@example.invalid'))

    result = table(event, search='GRACE@example')
    assert ids(result) == [target.pk]
    assert result['results'][0]['email'] == 'grace@example.invalid'
    assert table(event, search='other@example')['total'] == 0


@pytest.mark.django_db
@pytest.mark.parametrize('stored', ['   ', 5, ['x']])
def test_search_finds_account_email_when_the_stored_contact_email_is_blank_or_not_text(event, stored):
    User.objects.create_user(email='grace@example.invalid', password='x')
    target = make_video_user(event, 'G', email=stored, token_id=encode_email('grace@example.invalid'))

    result = table(event, search='grace@example')
    assert ids(result) == [target.pk]
    assert result['results'][0]['email'] == 'grace@example.invalid'


@pytest.mark.django_db
def test_ticket_search_separates_holders_with_the_same_buyer_email(event):
    buyer = 'buyer@example.invalid'
    first, second = (make_paid_ticket(event, buyer, code) for code in ('FIRST', 'SECOND'))
    holder = make_video_user(event, 'First', email=buyer, token_id=first.pseudonymization_id)
    make_video_user(event, 'Second', email=buyer, token_id=second.pseudonymization_id)

    assert ids(table(event, search=first.secret)) == [holder.pk]


@pytest.mark.django_db
def test_email_hash_user_is_found_only_by_the_ticket_the_row_shows(event):
    buyer = 'buyer@example.invalid'
    older = make_paid_ticket(event, buyer, 'OLDER')
    newer = make_paid_ticket(event, buyer, 'NEWER')
    Order.objects.filter(pk=older.order_id).update(datetime=now() - timedelta(days=2))
    holder = make_video_user(event, 'Legacy', token_id=encode_email(buyer))

    assert ids(table(event, search=newer.secret)) == [holder.pk]
    assert table(event, search='NEWER')['results'][0]['order_code'] == 'NEWER'
    assert table(event, search=older.secret)['total'] == 0
    assert table(event, search='OLDER')['total'] == 0


@pytest.mark.django_db
@pytest.mark.parametrize('ineligible', ['order canceled', 'order pending', 'position canceled', 'add-on'])
def test_search_ignores_tickets_the_table_does_not_show(event, ineligible):
    position = make_paid_ticket(event, 'grace@example.invalid', 'GONE1')
    make_video_user(event, 'By email', email='grace@example.invalid', token_id=encode_email('grace@example.invalid'))
    make_video_user(event, 'By ticket', token_id=position.pseudonymization_id)
    assert table(event, search=position.secret)['total'] == 2

    if ineligible == 'order canceled':
        Order.objects.filter(pk=position.order_id).update(status=Order.STATUS_CANCELED)
    elif ineligible == 'order pending':
        Order.objects.filter(pk=position.order_id).update(status=Order.STATUS_PENDING)
    elif ineligible == 'position canceled':
        OrderPosition.objects.filter(pk=position.pk).update(canceled=True)
    else:
        parent = make_paid_ticket(event, 'parent@example.invalid', 'PARENT')
        OrderPosition.objects.filter(pk=position.pk).update(addon_to=parent)

    assert table(event, search=position.secret)['total'] == 0


@pytest.mark.django_db
def test_row_contains_admin_fields_but_no_private_profile_keys(event):
    last_login = now() - timedelta(hours=3)
    make_video_user(
        event,
        'Grace',
        company='Navy Labs',
        email='grace@example.invalid',
        token_id=encode_email('grace@example.invalid'),
        last_login=last_login,
        traits=['vip'],
    )
    position = make_paid_ticket(event, 'grace@example.invalid', 'GRACE1')

    (row,) = table(event, trait_badges_map={'vip': 'VIP'})['results']
    assert row['email'] == 'grace@example.invalid'
    assert row['organization'] == 'Navy Labs'
    assert (row['order_code'], row['ticket_code']) == ('GRACE1', position.secret)
    assert row['badges'] == ['VIP']
    assert row['last_login'] == last_login.isoformat()
    assert 'contact_email' not in row['profile']


@pytest.mark.django_db
def test_row_contains_the_name_of_the_linked_account(event):
    User.objects.create_user(email='grace@example.invalid', password='x', fullname='Grace Hopper')
    make_video_user(event, 'Amazing Grace', token_id=encode_email('grace@example.invalid'))

    (row,) = table(event)['results']
    assert (row['profile']['display_name'], row['account_name']) == ('Amazing Grace', 'Grace Hopper')


@pytest.mark.django_db
def test_only_visible_users_of_this_event_are_listed(event, organizer):
    other_event = Event.objects.create(organizer=organizer, name='Other', slug='other', date_from=now())
    make_video_user(other_event, 'other event', show_publicly=True)
    make_video_user(event, 'deleted', deleted=True, show_publicly=True)
    make_video_user(event, 'kiosk', type=User.UserType.KIOSK, show_publicly=True)
    public = make_video_user(event, 'public', show_publicly=True).pk
    private = make_video_user(event, 'private').pk
    banned = make_video_user(event, 'banned', show_publicly=True, moderation_state='banned').pk

    assert set(ids(table(event))) == {public, private, banned}
    assert set(ids(table(event, include_private=False))) == {public, banned}
    assert set(ids(table(event, include_banned=False))) == {public, private}


@pytest.mark.django_db
def test_nameless_users_stay_hidden_in_the_shared_user_search(event):
    """Attendee pickers use list_users, which must keep skipping users without a name."""
    named = make_video_user(event, 'named', show_publicly=True).pk
    nameless = make_video_user(event, show_publicly=True).pk

    assert set(ids(table(event))) == {named, nameless}
    assert ids(search_users(event_id=event.id, page=1, page_size=20, search_term='')) == [named]


@pytest.mark.django_db
def test_query_count_does_not_grow_with_page_size(event):
    """Accounts without a ticket used to cost one extra order query each."""
    expected_emails = {}
    for i in range(100):
        email = f'user{i}@example.invalid'
        User.objects.create_user(email=email, password='x')
        user = make_video_user(event, f'user {i}', token_id=encode_email(email))
        expected_emails[str(user.pk)] = email

    counts = []
    for page_size in (25, 100):
        cache.clear()
        with CaptureQueriesContext(connection) as queries:
            result = table(event, page_size=page_size)
        assert len(result['results']) == page_size
        assert all(row['email'] == expected_emails[row['id']] for row in result['results'])
        counts.append(len(queries))
    assert counts[0] == counts[1]


def make_module(*permissions, organizer_role=True):
    async def has_permission(*, user, permission):
        return permission in permissions

    consumer = SimpleNamespace(
        user=SimpleNamespace(id=1),
        event=SimpleNamespace(
            id=1,
            config={},
            has_permission_async=has_permission,
            has_organizer_role_async=AsyncMock(return_value=organizer_role),
        ),
        send_success=AsyncMock(),
    )
    return AuthModule(consumer)


@pytest.mark.asyncio
async def test_command_requires_user_list_permission():
    module = make_module(Permission.EVENT_VIEW)
    with patch('eventyay.features.live.modules.auth.list_users_table', new=AsyncMock()) as fetch:
        with pytest.raises(ConsumerException):
            await module.user_table({})
    fetch.assert_not_called()

    with pytest.raises(ConsumerException):
        await module.activity_status({'ids': ['1']})


@pytest.mark.asyncio
@pytest.mark.parametrize('can_manage', [True, False])
async def test_command_shows_banned_users_only_to_moderators(can_manage):
    permissions = [Permission.EVENT_USERS_LIST]
    if can_manage:
        permissions.append(Permission.EVENT_USERS_MANAGE)
    module = make_module(*permissions, organizer_role=False)

    with patch('eventyay.features.live.modules.auth.list_users_table', new=AsyncMock(return_value={})) as fetch:
        await module.user_table(
            {
                'search': ' ann ',
                'page_size': 50,
                'include_banned': True,
                'activity_status': 'inactive',
                'moderation_state': 'silenced',
                'ticket_status': 'with_ticket',
                'organization': ' acme ',
                'last_active_from': '2026-12-01',
                'last_active_to': '2026-12-10',
            }
        )

    kwargs = fetch.await_args.kwargs
    assert kwargs['include_banned'] is can_manage
    assert kwargs['include_private'] is False
    assert (kwargs['search'], kwargs['page_size']) == ('ann', 50)
    assert kwargs['activity_status'] == 'inactive'
    assert kwargs['moderation_state'] == 'silenced'
    assert kwargs['ticket_status'] == 'with_ticket'
    assert kwargs['organization'] == 'acme'
    assert (kwargs['last_active_from'], kwargs['last_active_to']) == ('2026-12-01', '2026-12-10')
    module.consumer.send_success.assert_awaited_once_with({})


@pytest.mark.django_db
def test_email_sort_uses_fallback_emails_across_page_boundary(event):
    """Users with only a ticket or account fallback email sort onto the right page."""
    stored_users = [
        make_video_user(event, f'Stored {i:02d}', email=f'm{i:02d}@example.invalid')
        for i in range(25)
    ]
    ticket_only_email = 'a-ticket@example.invalid'
    make_paid_ticket(event, ticket_only_email, 'TICKA1')
    ticket_fallback_user = make_video_user(
        event, 'Ticket Fallback', token_id=encode_email(ticket_only_email)
    )
    account_only_email = 'b-account@example.invalid'
    User.objects.create_user(email=account_only_email, password='x')
    account_fallback_user = User.objects.create(
        event=event,
        profile={'display_name': 'Account Fallback', 'contact_email': '   '},
        token_id=encode_email(account_only_email),
    )
    # Also include a user with non-text stored contact_email falling back to ticket email.
    nontext_email = 'z-nontext@example.invalid'
    pos_z = make_paid_ticket(event, nontext_email, 'TICKZ1')
    nontext_user = User.objects.create(
        event=event,
        profile={'display_name': 'NonText', 'contact_email': 42},
        token_id=pos_z.pseudonymization_id,
    )
    no_email_user = make_video_user(event, 'No Email')

    page1_asc = table(event, order_by='email', order='asc', page=1, page_size=25)
    page2_asc = table(event, order_by='email', order='asc', page=2, page_size=25)
    assert [row['email'] for row in page1_asc['results'][:2]] == [ticket_only_email, account_only_email]
    assert int(page1_asc['results'][0]['id']) == ticket_fallback_user.pk
    assert int(page1_asc['results'][1]['id']) == account_fallback_user.pk
    assert len(page1_asc['results']) == 25
    assert [int(r['id']) for r in page2_asc['results']] == [
        stored_users[23].pk,
        stored_users[24].pk,
        nontext_user.pk,
        no_email_user.pk,
    ]

    page1_desc = table(event, order_by='email', order='desc', page=1, page_size=25)
    page2_desc = table(event, order_by='email', order='desc', page=2, page_size=25)
    assert int(page1_desc['results'][0]['id']) == nontext_user.pk
    assert page1_desc['results'][0]['email'] == nontext_email
    # Blank email stays last even in descending order.
    assert [int(r['id']) for r in page2_desc['results']] == [
        stored_users[0].pk,
        account_fallback_user.pk,
        ticket_fallback_user.pk,
        no_email_user.pk,
    ]


@pytest.mark.django_db
def test_sort_by_ticket_code_in_both_directions_with_blanks_last(event):
    pos_b = make_paid_ticket(event, 'b@example.invalid', 'ORD-B')
    make_paid_ticket(event, 'a@example.invalid', 'ORD-A')
    user_b = make_video_user(event, 'B', token_id=pos_b.pseudonymization_id)
    user_a = make_video_user(event, 'A', token_id=encode_email('a@example.invalid'))
    no_ticket = make_video_user(event, 'No Ticket')

    assert ids(table(event, order_by='ticket', order='asc')) == [user_a.pk, user_b.pk, no_ticket.pk]
    assert ids(table(event, order_by='ticket', order='desc')) == [user_b.pk, user_a.pk, no_ticket.pk]
    assert ids(table(event, order_by='ticket_code', order='asc')) == [user_a.pk, user_b.pk, no_ticket.pk]


@pytest.mark.django_db
def test_sort_and_filter_by_currently_active_and_last_active_range(event):
    older = make_video_user(event, 'Older', last_login=now() - timedelta(days=5))
    recent = make_video_user(event, 'Recent', last_login=now() - timedelta(hours=2))
    never = make_video_user(event, 'Never')

    res_desc = table(event, order_by='currently_active', order='desc', active_user_ids={older.pk})
    assert ids(res_desc) == [older.pk, never.pk, recent.pk]
    assert [r['currently_active'] for r in res_desc['results']] == [True, False, False]

    res_asc = table(event, order_by='currently_active', order='asc', active_user_ids={older.pk})
    assert ids(res_asc) == [recent.pk, never.pk, older.pk]

    only_active = table(event, activity_status='active', active_user_ids={older.pk})
    assert ids(only_active) == [older.pk]
    assert only_active['total'] == 1

    only_inactive = table(event, activity_status='inactive', active_user_ids={older.pk})
    assert set(ids(only_inactive)) == {recent.pk, never.pk}
    assert only_inactive['total'] == 2

    # Date range filter excludes users outside the range and users with null last_login.
    today_str = now().astimezone(event.tz).date().isoformat()
    today_only = table(event, last_active_from=today_str, last_active_to=today_str)
    assert ids(today_only) == [recent.pk]
    assert today_only['total'] == 1


@pytest.mark.django_db
def test_filters_individual_and_combined_with_search(event):
    pos_grace = make_paid_ticket(event, 'grace@example.invalid', 'GRACE1')
    grace = make_video_user(
        event,
        'Grace Hopper',
        company='Navy Labs',
        email='grace@example.invalid',
        token_id=pos_grace.pseudonymization_id,
        last_login=now(),
        moderation_state='',
    )
    ada = make_video_user(
        event,
        'Ada Lovelace',
        company='Navy Labs',
        email='ada@example.invalid',
        last_login=now() - timedelta(days=3),
        moderation_state='silenced',
    )
    alan = make_video_user(
        event,
        'Alan Turing',
        company='Bletchley',
        email='alan@example.invalid',
        token_id=encode_email('alan@example.invalid'),
        last_login=now() - timedelta(days=1),
        moderation_state='banned',
    )
    make_paid_ticket(event, 'alan@example.invalid', 'ALAN1')

    assert ids(table(event, moderation_state='normal')) == [grace.pk]
    assert ids(table(event, moderation_state='silenced')) == [ada.pk]
    assert ids(table(event, moderation_state='banned')) == [alan.pk]
    assert ids(table(event, moderation_state='banned', include_banned=False)) == []

    assert set(ids(table(event, ticket_status='with_ticket'))) == {grace.pk, alan.pk}
    assert ids(table(event, ticket_status='without_ticket')) == [ada.pk]

    assert set(ids(table(event, organization='navy'))) == {grace.pk, ada.pk}

    # Combine multiple filters + search + active status.
    combined = table(
        event,
        search='labs',
        organization='navy',
        moderation_state='normal',
        ticket_status='with_ticket',
        activity_status='active',
        active_user_ids={grace.pk, ada.pk},
    )
    assert ids(combined) == [grace.pk]
    assert combined['total'] == 1

    # Resetting filters restores the full user count.
    assert table(event)['total'] == 3


@pytest.mark.django_db
def test_moderation_actions_work_with_filters_and_sorting(event):
    actor = make_video_user(event, 'Admin')
    target = make_video_user(event, 'Target', company='Acme')

    assert set_user_silenced.func(event, str(target.pk), by_user=actor) is True
    res_silenced = table(event, moderation_state='silenced', order_by='name', order='asc')
    assert ids(res_silenced) == [target.pk]

    assert set_user_banned.func(event, str(target.pk), by_user=actor) is True
    res_banned = table(event, moderation_state='banned', order_by='name', order='asc')
    assert ids(res_banned) == [target.pk]

    assert set_user_free.func(event, str(target.pk), by_user=actor) is True
    res_normal = table(event, moderation_state='normal', order_by='name', order='asc')
    assert set(ids(res_normal)) == {actor.pk, target.pk}


@pytest.mark.django_db
def test_live_connection_tracking_and_activity_status_command(event):
    login_at = now() - timedelta(minutes=5)
    public_user = make_video_user(event, 'Public', show_publicly=True, last_login=login_at)
    private_user = make_video_user(event, 'Private', show_publicly=False, last_login=login_at)
    banned_user = make_video_user(
        event, 'Banned', show_publicly=True, moderation_state='banned', last_login=login_at
    )

    # Verify DB-level visibility filtering for last_active lookup.
    requested = [str(public_user.pk), str(private_user.pk), str(banned_user.pk)]
    assert get_users_last_active_by_ids.func(
        event.id, requested, include_banned=True, include_private=True
    ) == {
        str(public_user.pk): login_at.isoformat(),
        str(private_user.pk): login_at.isoformat(),
        str(banned_user.pk): login_at.isoformat(),
    }
    assert get_users_last_active_by_ids.func(
        event.id, requested, include_banned=False, include_private=False
    ) == {
        str(public_user.pk): login_at.isoformat(),
    }

    async def verify_connections_and_command():
        await register_user_connection(public_user.pk, 'chan-1', event_id=event.id)
        await register_user_connection(public_user.pk, 'chan-2', event_id=event.id)
        assert public_user.pk in await get_event_active_user_ids(event.id)

        # Disconnecting one tab keeps the user active; disconnecting the second removes them.
        await unregister_user_connection(public_user.pk, 'chan-1', event_id=event.id)
        assert public_user.pk in await get_event_active_user_ids(event.id)

        await ping_connection(0, user=public_user)
        assert public_user.pk in await get_event_active_user_ids(event.id)

        def fake_last_active(event_id, user_ids, *, include_banned=False, include_private=False):
            rows = [
                u
                for u in (public_user, private_user, banned_user)
                if (include_private or u.show_publicly)
                and (include_banned or u.moderation_state != 'banned')
            ]
            return {str(u.pk): u.last_login.isoformat() for u in rows}

        with patch(
            'eventyay.features.live.modules.auth.get_users_last_active_by_ids',
            new=AsyncMock(side_effect=fake_last_active),
        ):
            admin_module = make_module(
                Permission.EVENT_USERS_LIST, Permission.EVENT_USERS_MANAGE, organizer_role=True
            )
            admin_module.consumer.event.id = event.id
            await admin_module.activity_status({'ids': requested})
            payload = admin_module.consumer.send_success.await_args.args[0]
            assert payload == {
                str(public_user.pk): {'currently_active': True, 'last_login': login_at.isoformat()},
                str(private_user.pk): {'currently_active': False, 'last_login': login_at.isoformat()},
                str(banned_user.pk): {'currently_active': False, 'last_login': login_at.isoformat()},
            }

            viewer_module = make_module(Permission.EVENT_USERS_LIST, organizer_role=False)
            viewer_module.consumer.event.id = event.id
            await viewer_module.activity_status({'ids': requested})
            viewer_payload = viewer_module.consumer.send_success.await_args.args[0]
            assert list(viewer_payload.keys()) == [str(public_user.pk)]

        await unregister_user_connection(public_user.pk, 'chan-2', event_id=event.id)
        assert public_user.pk not in await get_event_active_user_ids(event.id)

    async_to_sync(verify_connections_and_command)()


@pytest.mark.django_db
@pytest.mark.parametrize(
    'extra_kwargs',
    [
        {'order_by': 'email', 'order': 'asc'},
        {'order_by': 'ticket', 'order': 'asc'},
        {'order_by': 'currently_active', 'order': 'desc', 'active_user_ids': set()},
        {'ticket_status': 'with_ticket'},
    ],
)
def test_new_sorts_and_ticket_filter_keep_query_count_constant(event, extra_kwargs):
    for i in range(100):
        email = f'user{i:03d}@example.invalid'
        User.objects.create_user(email=email, password='x')
        make_video_user(event, f'user {i}', token_id=encode_email(email))
        make_paid_ticket(event, email, f'CODE{i:03d}')

    counts = []
    for page_size in (25, 100):
        cache.clear()
        with CaptureQueriesContext(connection) as queries:
            result = table(event, page_size=page_size, **extra_kwargs)
        assert len(result['results']) == min(page_size, result['total'])
        counts.append(len(queries))
    assert counts[0] == counts[1]
