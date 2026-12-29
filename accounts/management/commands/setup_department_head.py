"""Secure administrative CLI command to create/update the Head of Bus Department account."""
from getpass import getpass
from django.core.management.base import BaseCommand, CommandError
from accounts.models import DepartmentHeadProfile, User


class Command(BaseCommand):
    help = 'Securely create or update the Head of Bus Department (Super Administrator) account.'

    def add_arguments(self, parser):
        parser.add_argument('--username', default='admin')
        parser.add_argument('--email', required=True)
        parser.add_argument('--full-name', default='Head of Bus Department')
        parser.add_argument('--employee-id', default='HOD-BUS-001')
        parser.add_argument('--password', help='Optional; if omitted you will be prompted securely.')

    def handle(self, *args, **options):
        password = options['password'] or getpass('Password for Head of Bus Department: ')
        if len(password) < 8:
            raise CommandError('Password must be at least 8 characters long.')
        parts = options['full_name'].strip().split(None, 1)
        fname = parts[0]
        lname = parts[1] if len(parts) > 1 else ''
        user, created = User.objects.get_or_create(
            username=options['username'],
            defaults={
                'email': options['email'].lower(),
                'first_name': fname,
                'last_name': lname,
                'role': User.Role.ADMIN,
                'is_staff': True,
                'is_superuser': True,
                'is_active': True,
            },
        )
        user.email = options['email'].lower()
        user.first_name = fname
        user.last_name = lname
        user.role = User.Role.ADMIN
        user.is_staff = True
        user.is_superuser = True
        user.is_active = True
        user.set_password(password)
        user.save()
        DepartmentHeadProfile.objects.update_or_create(
            user=user,
            defaults={'employee_id': options['employee_id'].upper()},
        )
        verb = 'Created' if created else 'Updated'
        self.stdout.write(self.style.SUCCESS(f'{verb} Head of Bus Department account: {user.username} ({user.email})'))
