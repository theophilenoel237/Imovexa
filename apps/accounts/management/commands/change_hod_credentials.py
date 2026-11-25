import getpass
from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model

class Command(BaseCommand):
    help = "Change HOD (Head of Department) email and password"

    def add_arguments(self, parser):
        parser.add_argument('--email', type=str, help='New email for HOD')
        parser.add_argument('--password', type=str, help='New password for HOD')

    def handle(self, *args, **options):
        User = get_user_model()
        try:
            hod = User.objects.get(role=User.Role.HOD)
        except User.DoesNotExist:
            self.stderr.write(self.style.ERROR('No HOD account found.'))
            return

        new_email = options.get('email')
        new_password = options.get('password')

        if not new_email:
            new_email = input('Enter new HOD email: ').strip()
        if not new_password:
            # hide password input
            new_password = getpass.getpass('Enter new HOD password: ')

        hod.email = new_email
        hod.set_password(new_password)
        hod.save(update_fields=['email', 'password'])
        self.stdout.write(self.style.SUCCESS(f'HOD credentials updated: {new_email}'))
