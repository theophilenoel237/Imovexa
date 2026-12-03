import getpass
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email

class Command(BaseCommand):
    help = "Change HOD (Head of Department) email and password"

    def add_arguments(self, parser):
        parser.add_argument('--email', type=str, help='New email for HOD')

    def handle(self, *args, **options):
        User = get_user_model()
        try:
            hod = User.objects.get(role=User.Role.HOD)
        except User.DoesNotExist:
            self.stderr.write(self.style.ERROR('No HOD account found.'))
            return

        new_email = options.get('email')
        if not new_email:
            new_email = input('Enter new HOD email: ').strip()
        if not new_email:
            raise CommandError('A valid HOD email is required.')
        try:
            validate_email(new_email)
        except ValidationError as exc:
            raise CommandError('Enter a valid HOD email address.') from exc
        new_email = User.objects.normalize_email(new_email)
        if User.objects.filter(email__iexact=new_email).exclude(pk=hod.pk).exists():
            raise CommandError('Another account already uses this email address.')

        new_password = getpass.getpass('Enter new HOD password: ')
        confirmation = getpass.getpass('Confirm new HOD password: ')
        if new_password != confirmation:
            raise CommandError('The HOD passwords did not match.')
        if not new_password:
            raise CommandError('A HOD password is required.')
        try:
            validate_password(new_password, user=hod)
        except ValidationError as exc:
            raise CommandError(' '.join(exc.messages)) from exc

        hod.email = new_email
        hod.set_password(new_password)
        hod.save(update_fields=['email', 'password'])
        self.stdout.write(self.style.SUCCESS(f'HOD credentials updated: {new_email}'))
