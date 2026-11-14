"""Audit trail helpers: every change to financial data leaves a line in ActivityLog."""
import logging

from .models import ActivityLog, Job

logger = logging.getLogger('promipay')


def record(user, action, entity, summary, *, entity_id=None, job=None):
    job_ref = job if isinstance(job, Job) and job.pk and Job.objects.filter(pk=job.pk).exists() else None
    ActivityLog.objects.create(
        owner=user, action=action, entity=entity, entity_id=entity_id, job=job_ref, summary=summary[:500]
    )
    logger.info('activity user=%s action=%s entity=%s id=%s %s', user.pk, action, entity, entity_id, summary)


class ActivityLogMixin:
    """ViewSet mixin: logs create / update / delete using the hooks below."""

    activity_entity = 'record'

    def activity_label(self, instance):
        return str(instance)

    def activity_job(self, instance):
        return getattr(instance, 'job', None)

    def after_change(self, instance):
        """Hook for side effects that must run after any change (e.g. re-syncing paid status)."""

    def perform_create(self, serializer):
        instance = self.save_new(serializer)
        self.after_change(instance)
        record(
            self.request.user, 'create', self.activity_entity, f"Aggiunto: {self.activity_label(instance)}",
            entity_id=instance.pk, job=self.activity_job(instance),
        )

    def save_new(self, serializer):
        return serializer.save()

    def perform_update(self, serializer):
        before = {name: getattr(serializer.instance, name, None) for name in serializer.validated_data}
        instance = serializer.save()
        self.after_change(instance)
        changed = sorted(
            name for name, old in before.items()
            if not hasattr(old, 'all') and old != getattr(instance, name, None)
        )
        if changed:
            detail = ', '.join(changed)
            record(
                self.request.user, 'update', self.activity_entity,
                f"Modificato: {self.activity_label(instance)} ({detail})",
                entity_id=instance.pk, job=self.activity_job(instance),
            )

    def perform_destroy(self, instance):
        label, pk, job = self.activity_label(instance), instance.pk, self.activity_job(instance)
        instance.delete()
        self.after_change(instance)
        record(self.request.user, 'delete', self.activity_entity, f"Eliminato: {label}", entity_id=pk, job=job)
