"""Payment reminders: per-user preferences, one email per category, full history."""
import logging
from datetime import timedelta

from django.core.mail import send_mail
from django.utils import timezone

from .models import Job, NotificationLog, ReminderSettings

logger = logging.getLogger('promipay')


def _lines(jobs):
    return "\n".join(
        f"- {job.payer_name}: {job.amount_due:.2f} EUR, scadenza {job.due_date:%d/%m/%Y}" for job in jobs
    )


def pending_reminders(user, today=None):
    """Return [(category, jobs)] that should be notified now, honouring the user's preferences."""
    today = today or timezone.localdate()
    prefs = ReminderSettings.objects.get_or_create(user=user)[0]
    if not prefs.enabled:
        return []

    open_jobs = Job.objects.filter(owner=user, paid=False, due_date__isnull=False).select_related('agency')
    result = []

    if prefs.notify_upcoming:
        # Each job gets a single "due soon" notice.
        already = Job.objects.filter(
            notifications__category='upcoming', notifications__success=True
        ).values('pk')
        upcoming = list(
            open_jobs.filter(due_date__gte=today, due_date__lte=today + timedelta(days=prefs.days_before))
            .exclude(pk__in=already)
            .order_by('due_date')
        )
        if upcoming:
            result.append(('upcoming', upcoming))

    if prefs.notify_overdue:
        # Overdue jobs are repeated, but not more often than every `overdue_repeat_days`.
        recently = timezone.now() - timedelta(days=prefs.overdue_repeat_days)
        notified = Job.objects.filter(
            notifications__category='overdue', notifications__success=True, notifications__sent_at__gte=recently
        ).values('pk')
        overdue = list(open_jobs.filter(due_date__lt=today).exclude(pk__in=notified).order_by('due_date'))
        if overdue:
            result.append(('overdue', overdue))

    return result


def build_message(user, category, jobs):
    if category == 'upcoming':
        subject = f"PromiPay: {len(jobs)} pagamenti in scadenza"
        intro = "questi compensi stanno per scadere:"
    else:
        subject = f"PromiPay: {len(jobs)} pagamenti in ritardo"
        intro = "questi compensi risultano scaduti e non ancora incassati:"
    body = (
        f"Ciao {user.username},\n\n{intro}\n\n{_lines(jobs)}\n\n"
        "Apri PromiPay per aggiornare lo stato dei pagamenti.\n"
        "Puoi cambiare o disattivare questi promemoria dalla pagina Account.\n"
    )
    return subject, body


def send_reminders(user, dry_run=False, today=None):
    """Send the pending reminders for one user. Returns the list of (category, subject, body)."""
    sent = []
    for category, jobs in pending_reminders(user, today=today):
        subject, body = build_message(user, category, jobs)
        sent.append((category, subject, body))
        if dry_run:
            continue

        log = NotificationLog(user=user, category=category, recipient=user.email, subject=subject, body=body)
        try:
            send_mail(subject, body, None, [user.email])
        except Exception as exc:  # noqa: BLE001 - keep going with the other users, but remember the failure
            log.success, log.error = False, str(exc)[:500]
            logger.error('reminder to user=%s failed: %s', user.pk, exc)
        log.save()
        log.jobs.set(jobs)
        logger.info('reminder user=%s category=%s jobs=%s success=%s', user.pk, category, len(jobs), log.success)
    return sent
