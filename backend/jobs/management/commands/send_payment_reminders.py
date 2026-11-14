from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from jobs.reminders import send_reminders


class Command(BaseCommand):
    help = (
        "Email each user their upcoming and overdue payments, following the preferences they set "
        "in the app (categories, days in advance, repeat interval). Safe to run every day."
    )

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help='Mostra le email senza inviarle.')

    def handle(self, *args, **options):
        emails = 0
        users = get_user_model().objects.filter(is_active=True).exclude(email='')
        for user in users:
            for category, subject, body in send_reminders(user, dry_run=options['dry_run']):
                emails += 1
                if options['dry_run']:
                    self.stdout.write(f"--- {user.email} [{category}]\n{subject}\n{body}")

        verb = 'da inviare' if options['dry_run'] else 'inviate'
        self.stdout.write(self.style.SUCCESS(f"Email di promemoria {verb}: {emails}."))
