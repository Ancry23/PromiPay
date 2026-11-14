import sqlite3
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connections

from jobs.backups import BackupError, verify_backup


class Command(BaseCommand):
    help = (
        "Make a consistent copy of the SQLite database in BACKUP_DIR, verify it with a restore test "
        "and keep only the most recent copies."
    )

    def add_arguments(self, parser):
        parser.add_argument('--keep', type=int, default=14, help='Quanti backup conservare (default 14).')
        parser.add_argument('--dir', help='Cartella di destinazione (default BACKUP_DIR).')
        parser.add_argument('--no-verify', action='store_true', help='Salta il test di ripristino.')

    def handle(self, *args, **options):
        db = settings.DATABASES['default']
        if db['ENGINE'] != 'django.db.backends.sqlite3':
            raise CommandError(
                "backup_db gestisce solo SQLite. Per PostgreSQL usa pg_dump, ad es.: "
                "pg_dump \"$DATABASE_URL\" > promipay_$(date +%F).sql"
            )
        if options['keep'] < 1:
            raise CommandError('--keep deve essere almeno 1.')

        backup_dir = Path(options['dir'] or settings.BACKUP_DIR)
        backup_dir.mkdir(parents=True, exist_ok=True)
        target = backup_dir / f"promipay_{datetime.now():%Y%m%d_%H%M%S}.sqlite3"

        # sqlite3's online backup API copies a consistent snapshot even while the app is writing.
        connection = connections['default']
        connection.ensure_connection()
        destination = sqlite3.connect(target)
        try:
            connection.connection.backup(destination)
        finally:
            destination.close()

        verified = ''
        if not options['no_verify']:
            try:
                counts = verify_backup(target)
            except BackupError as exc:
                # A backup that cannot be restored is worse than none: do not let it replace good ones.
                target.unlink(missing_ok=True)
                raise CommandError(f"Backup NON valido, eliminato: {exc}") from exc
            verified = f" Ripristino verificato ({counts['jobs_job']} lavori, {counts['jobs_payment']} pagamenti)."

        backups = sorted(backup_dir.glob('promipay_*.sqlite3'))
        for old in backups[:-options['keep']]:
            old.unlink()

        self.stdout.write(self.style.SUCCESS(
            f"Backup creato: {target} ({target.stat().st_size // 1024} KB).{verified} "
            f"Conservati {min(len(backups), options['keep'])} backup."
        ))
