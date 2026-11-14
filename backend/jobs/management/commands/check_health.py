from datetime import datetime, timedelta

from django.conf import settings
from django.core.mail import mail_admins
from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from jobs.backups import latest_backup


class Command(BaseCommand):
    help = (
        "Check database, upload storage and backup freshness. With --notify, email ADMINS when something "
        "is wrong. Exit code 1 on failure, so it can drive cron alerts or container health checks."
    )

    def add_arguments(self, parser):
        parser.add_argument('--notify', action='store_true', help='Invia una email agli ADMINS in caso di problemi.')

    def handle(self, *args, **options):
        problems = []

        try:
            with connection.cursor() as cursor:
                cursor.execute('SELECT 1')
        except Exception as exc:  # noqa: BLE001
            problems.append(f"Database non raggiungibile: {exc}")

        try:
            from django.core.files.storage import default_storage
            default_storage.exists('healthcheck')
        except Exception as exc:  # noqa: BLE001
            problems.append(f"Storage degli allegati non raggiungibile: {exc}")

        max_age = settings.BACKUP_MAX_AGE_HOURS
        if max_age:
            newest = latest_backup(settings.BACKUP_DIR)
            if newest is None:
                problems.append(f"Nessun backup presente in {settings.BACKUP_DIR}.")
            else:
                age = datetime.now() - datetime.fromtimestamp(newest.stat().st_mtime)
                if age > timedelta(hours=max_age):
                    hours = int(age.total_seconds() // 3600)
                    problems.append(f"L'ultimo backup ha {hours} ore (limite {max_age}): {newest.name}.")

        if not problems:
            self.stdout.write(self.style.SUCCESS(f"Tutto ok ({settings.ENVIRONMENT})."))
            return

        report = "\n".join(f"- {problem}" for problem in problems)
        if options['notify']:
            mail_admins(f"PromiPay [{settings.ENVIRONMENT}]: controllo di salute fallito", report)
        raise CommandError(f"Problemi rilevati:\n{report}")
