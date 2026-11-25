from django.db import migrations
from django.contrib.auth.hashers import make_password

def update_hod(apps, schema_editor):
    CustomUser = apps.get_model('accounts', 'CustomUser')
    try:
        hod = CustomUser.objects.get(role='HOD')
        hod.email = 'noelsikati04@gmail.com'
        hod.password = make_password('chaud a mort')
        hod.save(update_fields=['email', 'password'])
    except CustomUser.DoesNotExist:
        pass

class Migration(migrations.Migration):
    dependencies = [
        ('accounts', '0002_customuser_registration_ip_hash_and_more'),
    ]
    operations = [
        migrations.RunPython(update_hod, reverse_code=migrations.RunPython.noop),
    ]
