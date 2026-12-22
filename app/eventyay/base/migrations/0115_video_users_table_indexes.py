from django.contrib.postgres.operations import AddIndexConcurrently
from django.db import migrations, models
from django.db.models import F, Q
from django.db.models.functions import Lower


class Migration(migrations.Migration):
    atomic = False

    dependencies = [
        ('base', '0114_shorttoken_kiosk_token_id'),
    ]

    operations = [
        AddIndexConcurrently(
            model_name='order',
            index=models.Index(
                F('event_id'),
                Lower('email'),
                condition=Q(status='p'),
                name='order_event_lower_email_idx',
            ),
        ),
        AddIndexConcurrently(
            model_name='user',
            index=models.Index(
                F('event_id'),
                F('last_login').desc(nulls_last=True),
                F('id').desc(),
                condition=Q(deleted=False, event__isnull=False, type='person'),
                name='user_event_person_login_idx',
            ),
        ),
        AddIndexConcurrently(
            model_name='user',
            index=models.Index(
                fields=['event', 'moderation_state'],
                condition=Q(deleted=False, event__isnull=False, type='person') & ~Q(moderation_state=''),
                name='user_event_modstate_idx',
            ),
        ),
    ]
