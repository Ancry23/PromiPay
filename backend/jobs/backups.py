"""Restore test for SQLite backups."""
import shutil
import sqlite3
import tempfile
from pathlib import Path

from django.db import connection

CHECKED_TABLES = ['auth_user', 'jobs_agency', 'jobs_job', 'jobs_payment', 'jobs_expense', 'jobs_attachment']


class BackupError(Exception):
    pass


def latest_backup(directory):
    backups = sorted(Path(directory).glob('promipay_*.sqlite3'))
    return backups[-1] if backups else None


def verify_backup(path, compare_with_live=False):
    """Restore the backup into a scratch file and prove it is usable.

    Checks: the file opens as SQLite, passes the integrity check, contains the application tables
    and the migration history. With compare_with_live it is also compared with the running
    database: a backup may legitimately be a bit older than the live data, so only an EMPTY
    backup of a non-empty database is treated as an error.
    Returns {table: row count}.
    """
    path = Path(path)
    if not path.exists() or path.stat().st_size == 0:
        raise BackupError('file mancante o vuoto')

    with tempfile.TemporaryDirectory(prefix='promipay-restore-') as scratch:
        restored = Path(scratch) / 'restored.sqlite3'
        shutil.copyfile(path, restored)  # the actual "restore": the app would run on this copy
        try:
            db = sqlite3.connect(restored)
        except sqlite3.Error as exc:
            raise BackupError(f'impossibile aprire il file: {exc}') from exc
        try:
            try:
                result = db.execute('PRAGMA integrity_check').fetchone()[0]
            except sqlite3.DatabaseError as exc:
                raise BackupError(f'non e un database SQLite valido: {exc}') from exc
            if result != 'ok':
                raise BackupError(f'controllo di integrita fallito: {result}')

            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            missing = [table for table in CHECKED_TABLES + ['django_migrations'] if table not in tables]
            if missing:
                raise BackupError(f"tabelle mancanti: {', '.join(missing)}")

            if db.execute("SELECT COUNT(*) FROM django_migrations WHERE app='jobs'").fetchone()[0] == 0:
                raise BackupError('nessuna migrazione registrata per l\'app jobs')

            counts = {table: db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0] for table in CHECKED_TABLES}
        finally:
            db.close()

    if compare_with_live:
        with connection.cursor() as cursor:
            for table in ('auth_user', 'jobs_job'):
                cursor.execute(f'SELECT COUNT(*) FROM {table}')
                live = cursor.fetchone()[0]
                if live > 0 and counts[table] == 0:
                    raise BackupError(f'{table} e vuota nel backup ma contiene {live} righe nel database attivo')

    return counts
