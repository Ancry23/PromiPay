from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from jobs.backups import BackupError, latest_backup, verify_backup


class Command(BaseCommand):
    help = "Restore test: check that a backup file (default: the latest) opens, is intact and matches the live data."

    def add_arguments(self, parser):
        parser.add_argument('path', nargs='?', help='File di backup da verificare (default: il piu recente).')

    def handle(self, *args, **options):
        path = Path(options['path']) if options['path'] else latest_backup(settings.BACKUP_DIR)
        if path is None:
            raise CommandError(f"Nessun backup trovato in {settings.BACKUP_DIR}.")
        try:
            counts = verify_backup(path, compare_with_live=not options['path'])
        except BackupError as exc:
            raise CommandError(f"Backup NON valido ({path}): {exc}") from exc

        summary = ', '.join(f"{table}: {count}" for table, count in counts.items())
        self.stdout.write(self.style.SUCCESS(f"Backup valido: {path}\n{summary}"))
