from django.db import migrations, models
from django.db.models import OuterRef, Subquery


def backfill_invitation_tokens(apps, schema_editor):
    SpeakerInvitation = apps.get_model('base', 'SpeakerInvitation')
    Submission = apps.get_model('base', 'Submission')
    SpeakerInvitation.objects.filter(token='').update(
        token=Subquery(Submission.objects.filter(pk=OuterRef('submission_id')).values('invitation_token')[:1])
    )


class Migration(migrations.Migration):
    dependencies = [
        ('base', '0112_other_question_options'),
    ]

    operations = [
        migrations.AddField(
            model_name='speakerinvitation',
            name='token',
            field=models.CharField(blank=True, default='', max_length=32),
        ),
        migrations.RunPython(backfill_invitation_tokens, migrations.RunPython.noop),
    ]
