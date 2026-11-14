import os
import uuid
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Max, Sum
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver
from django.utils import timezone

from .dates import add_months

ZERO = Decimal('0')


class ContactMixin(models.Model):
    """Optional reference contact shared by agencies and end clients."""

    contact_name = models.CharField(max_length=200, blank=True)
    contact_email = models.EmailField(blank=True)
    contact_phone = models.CharField(max_length=50, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        abstract = True


class Agency(ContactMixin):
    """Intermediary agency: who usually pays the worker."""

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='agencies',
        null=True,
        blank=True,
    )
    name = models.CharField(max_length=200)

    class Meta:
        verbose_name_plural = 'agencies'
        constraints = [
            models.UniqueConstraint(fields=['owner', 'name'], name='unique_agency_name_per_owner'),
        ]

    def __str__(self):
        return self.name


class Client(ContactMixin):
    """End client (the brand or company the work is done for)."""

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='clients')
    name = models.CharField(max_length=200)

    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(fields=['owner', 'name'], name='unique_client_name_per_owner'),
        ]

    def __str__(self):
        return self.name


class Campaign(models.Model):
    """Campaign or event that groups several jobs."""

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='campaigns')
    name = models.CharField(max_length=200)
    client = models.ForeignKey(Client, on_delete=models.SET_NULL, null=True, blank=True, related_name='campaigns')
    agency = models.ForeignKey(Agency, on_delete=models.SET_NULL, null=True, blank=True, related_name='campaigns')
    location = models.CharField(max_length=200, blank=True)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(fields=['owner', 'name'], name='unique_campaign_name_per_owner'),
        ]

    def __str__(self):
        return self.name


class Job(models.Model):
    CONTRACT_TYPE_CHOICES = [
        ('fixed', 'Determinato'),
        ('occasional', 'Occasionale'),
        ('other', 'Altro'),
        ('unspecified', 'Non specificato'),
    ]
    AMOUNT_TYPE_CHOICES = [
        ('net', 'Netto'),
        ('gross', 'Lordo'),
        ('unspecified', 'Non specificato'),
    ]

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='jobs',
        null=True,
        blank=True,
    )

    # Who pays: an agency from the address book, or a name typed by hand. Both optional.
    agency = models.ForeignKey(Agency, on_delete=models.PROTECT, related_name='jobs', null=True, blank=True)
    client_name = models.CharField(max_length=200, blank=True)
    end_client = models.ForeignKey(Client, on_delete=models.SET_NULL, null=True, blank=True, related_name='jobs')
    campaign = models.ForeignKey(Campaign, on_delete=models.SET_NULL, null=True, blank=True, related_name='jobs')
    location = models.CharField(max_length=200, blank=True)

    # Quick mode only needs expected_amount; detailed mode can derive it from days x daily pay.
    expected_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    amount_type = models.CharField(max_length=20, choices=AMOUNT_TYPE_CHOICES, default='unspecified')
    first_day = models.DateField(null=True, blank=True)
    work_days = models.PositiveIntegerField(null=True, blank=True)
    daily_pay = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    contract_type = models.CharField(max_length=50, choices=CONTRACT_TYPE_CHOICES, default='unspecified')

    # Optional fiscal details.
    gross_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    withholding_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)

    # Due date: computed from first_day + payment_months when both are set, otherwise typed by hand (or empty).
    payment_months = models.PositiveIntegerField(null=True, blank=True)
    due_date = models.DateField(blank=True, null=True)

    notes = models.TextField(blank=True)

    # Derived values.
    total = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True)
    paid = models.BooleanField(default=False)
    paid_on = models.DateField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True, null=True)

    def compute_total(self):
        if self.expected_amount is not None:
            return Decimal(self.expected_amount)
        if self.daily_pay is not None and self.work_days:
            return Decimal(self.daily_pay) * self.work_days
        return ZERO

    def save(self, *args, **kwargs):
        # paid / paid_on are derived from payments: only sync_paid_status() changes them.
        self.total = self.compute_total()
        if self.first_day and self.payment_months:
            self.due_date = add_months(self.first_day, self.payment_months)
        update_fields = kwargs.get('update_fields')
        if update_fields is not None:
            kwargs['update_fields'] = set(update_fields) | {'total', 'due_date'}
        super().save(*args, **kwargs)

    @property
    def payer_name(self):
        if self.agency_id:
            return self.agency.name
        return self.client_name or 'Senza committente'

    @property
    def amount_paid(self):
        # Use the annotation when the queryset provides it, to avoid one query per row.
        annotated = getattr(self, 'payments_sum', None)
        if annotated is not None:
            return annotated
        return self.payments.aggregate(s=Sum('amount'))['s'] or ZERO

    @property
    def amount_due(self):
        if self.paid:
            return ZERO
        return max((self.total or ZERO) - self.amount_paid, ZERO)

    def settle(self, on_date=None, note='Saldo'):
        """Record a payment for the outstanding amount, which marks the job paid."""
        received = self.payments.aggregate(s=Sum('amount'))['s'] or ZERO
        remaining = (self.total or ZERO) - received
        if remaining > 0:
            Payment.objects.create(
                job=self, amount=remaining, date=on_date or timezone.localdate(), note=note, kind='balance'
            )
        self.sync_paid_status()

    def sync_paid_status(self):
        """Mark the job paid once its payments cover the total, and unpaid otherwise."""
        stats = self.payments.aggregate(s=Sum('amount'), last=Max('date'))
        total = self.compute_total()
        # A job with no amount yet is never "paid": there is nothing to cover.
        covered = total > 0 and (stats['s'] or ZERO) >= total
        self.paid = covered
        self.paid_on = stats['last'] if covered else None
        self.save(update_fields=['paid', 'paid_on'])

    def __str__(self):
        return f"{self.payer_name} - {self.first_day or 'senza data'} - {self.total}"


class Payment(models.Model):
    KIND_CHOICES = [
        ('advance', 'Acconto'),
        ('balance', 'Saldo'),
        ('payment', 'Pagamento'),
    ]

    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name='payments')
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    date = models.DateField(default=timezone.localdate)
    kind = models.CharField(max_length=20, choices=KIND_CHOICES, default='payment')
    note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ['date', 'id']

    def __str__(self):
        return f"{self.job} - {self.amount} ({self.date})"


class Expense(models.Model):
    CATEGORY_CHOICES = [
        ('travel', 'Viaggio'),
        ('meal', 'Pasti'),
        ('parking', 'Parcheggio'),
        ('lodging', 'Alloggio'),
        ('other', 'Altro'),
    ]

    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name='expenses')
    date = models.DateField(default=timezone.localdate)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default='travel')
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    reimbursable = models.BooleanField(default=True)
    reimbursed = models.BooleanField(default=False)
    note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ['date', 'id']

    def __str__(self):
        return f"{self.job} - {self.get_category_display()} {self.amount}"


def attachment_upload_to(instance, filename):
    extension = os.path.splitext(filename)[1].lower()
    return f"attachments/{instance.job.owner_id or 'none'}/{uuid.uuid4().hex}{extension}"


class Attachment(models.Model):
    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name='attachments')
    file = models.FileField(upload_to=attachment_upload_to)
    name = models.CharField(max_length=255)
    size = models.PositiveIntegerField(default=0)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-uploaded_at', '-id']

    def __str__(self):
        return self.name


def invoice_upload_to(instance, filename):
    extension = os.path.splitext(filename)[1].lower()
    return f"invoices/{instance.owner_id}/{uuid.uuid4().hex}{extension}"


class Invoice(models.Model):
    """Optional invoice or receipt, linked to one or more jobs. Nobody is forced to use it."""

    KIND_CHOICES = [
        ('invoice', 'Fattura'),
        ('receipt', 'Ricevuta'),
    ]
    STATUS_CHOICES = [
        ('draft', 'Bozza'),
        ('issued', 'Emessa'),
        ('sent', 'Inviata'),
        ('overdue', 'Scaduta'),
        ('paid', 'Saldata'),
    ]

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='invoices')
    kind = models.CharField(max_length=20, choices=KIND_CHOICES, default='invoice')
    number = models.CharField(max_length=50, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='draft')
    issue_date = models.DateField(null=True, blank=True)
    due_date = models.DateField(null=True, blank=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    jobs = models.ManyToManyField(Job, related_name='invoices', blank=True)
    file = models.FileField(upload_to=invoice_upload_to, blank=True)
    file_name = models.CharField(max_length=255, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-issue_date', '-id']

    def __str__(self):
        return f"{self.get_kind_display()} {self.number or '(senza numero)'}"


class SavedFilter(models.Model):
    """A named set of filters for the jobs page; one of them can be the default view."""

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='saved_filters')
    name = models.CharField(max_length=80)
    params = models.JSONField(default=dict)
    is_default = models.BooleanField(default=False)

    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(fields=['owner', 'name'], name='unique_saved_filter_name_per_owner'),
        ]

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.is_default:
            SavedFilter.objects.filter(owner=self.owner, is_default=True).exclude(pk=self.pk).update(is_default=False)

    def __str__(self):
        return self.name


DEFAULT_SAVED_FILTERS = [
    ('Pagamenti urgenti', {'status': 'overdue'}),
    ('Occasionali da incassare', {'status': 'open', 'contract_type': 'occasional'}),
    ('Lavori senza scadenza', {'status': 'open', 'has_due_date': 'false'}),
]


class ActivityLog(models.Model):
    """Audit trail of changes to financial data."""

    ACTION_CHOICES = [
        ('create', 'Creazione'),
        ('update', 'Modifica'),
        ('delete', 'Eliminazione'),
    ]

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='activity')
    created_at = models.DateTimeField(auto_now_add=True)
    action = models.CharField(max_length=10, choices=ACTION_CHOICES)
    entity = models.CharField(max_length=30)
    entity_id = models.PositiveIntegerField(null=True, blank=True)
    # Kept even after the job is deleted (the summary still says what happened).
    job = models.ForeignKey(Job, on_delete=models.SET_NULL, null=True, blank=True, related_name='activity')
    summary = models.CharField(max_length=500)

    class Meta:
        ordering = ['-created_at', '-id']

    def __str__(self):
        return self.summary


class ReminderSettings(models.Model):
    """Per-user reminder preferences."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='reminder_settings')
    enabled = models.BooleanField(default=True)
    notify_upcoming = models.BooleanField(default=True)
    notify_overdue = models.BooleanField(default=True)
    days_before = models.PositiveIntegerField(default=7)
    overdue_repeat_days = models.PositiveIntegerField(default=7)

    def __str__(self):
        return f"Promemoria di {self.user}"


class NotificationLog(models.Model):
    """History of reminder emails, also used to avoid sending the same reminder twice."""

    CATEGORY_CHOICES = [
        ('upcoming', 'Scadenza in arrivo'),
        ('overdue', 'Pagamento in ritardo'),
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notifications')
    sent_at = models.DateTimeField(auto_now_add=True)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES)
    channel = models.CharField(max_length=20, default='email')
    recipient = models.CharField(max_length=254, blank=True)
    subject = models.CharField(max_length=255)
    body = models.TextField(blank=True)
    success = models.BooleanField(default=True)
    error = models.CharField(max_length=500, blank=True)
    jobs = models.ManyToManyField(Job, related_name='notifications', blank=True)

    class Meta:
        ordering = ['-sent_at', '-id']

    def __str__(self):
        return f"{self.get_category_display()} - {self.sent_at:%Y-%m-%d}"


class FiscalSettings(models.Model):
    """Optional personal fiscal parameters; empty values fall back to the app defaults."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='fiscal_settings')
    occasional_withholding_rate = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    other_tax_rate = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    occasional_threshold = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    tax_regime = models.CharField(max_length=120, blank=True)
    notes = models.TextField(blank=True)

    def __str__(self):
        return f"Impostazioni fiscali di {self.user}"


@receiver(post_delete, sender=Attachment)
@receiver(post_delete, sender=Invoice)
def delete_stored_file(sender, instance, **kwargs):
    # Runs for cascades too (deleting a job), unlike overriding Model.delete().
    if instance.file:
        instance.file.storage.delete(instance.file.name)


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def create_user_defaults(sender, instance, created, **kwargs):
    if not created:
        return
    for name, params in DEFAULT_SAVED_FILTERS:
        SavedFilter.objects.get_or_create(owner=instance, name=name, defaults={'params': params})
    ReminderSettings.objects.get_or_create(user=instance)
