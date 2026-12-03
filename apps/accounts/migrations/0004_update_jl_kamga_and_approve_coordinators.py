from django.db import migrations
from django.utils import timezone


def update_accounts(apps, schema_editor):
    CustomUser = apps.get_model('accounts', 'CustomUser')

    now = timezone.now()
    CustomUser.objects.filter(role='COORDINATOR', status='PENDING').update(
        status='ACTIVE',
        is_approved=True,
        approved_at=now,
        trial_started_at=now,
    )


class Migration(migrations.Migration):
    dependencies = [
        ('accounts', '0003_update_hod_credentials'),
    ]

    operations = [
        migrations.RunPython(update_accounts, reverse_code=migrations.RunPython.noop),
    ]
