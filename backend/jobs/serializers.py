import os

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from rest_framework import serializers

from django.utils import timezone

from . import activity
from .models import (
    ActivityLog,
    Agency,
    Attachment,
    Campaign,
    Client,
    Expense,
    FiscalSettings,
    Invoice,
    Job,
    NotificationLog,
    Payment,
    ReminderSettings,
    SavedFilter,
)

User = get_user_model()


def _request_user(serializer):
    request = serializer.context.get('request')
    return getattr(request, 'user', None)


def _owned(serializer, model):
    """Queryset of `model` rows that belong to the current user (empty when anonymous)."""
    user = _request_user(serializer)
    if user is not None and user.is_authenticated:
        return model.objects.filter(owner=user)
    return model.objects.none()


def _limit_job_queryset(serializer, fields):
    fields['job'].queryset = _owned(serializer, Job)
    return fields


def validate_upload(value):
    extension = os.path.splitext(value.name)[1].lower()
    if extension not in settings.ALLOWED_ATTACHMENT_EXTENSIONS:
        allowed = ', '.join(settings.ALLOWED_ATTACHMENT_EXTENSIONS)
        raise serializers.ValidationError(f'Formato non supportato. Ammessi: {allowed}.')
    if value.size > settings.MAX_ATTACHMENT_SIZE:
        limit_mb = settings.MAX_ATTACHMENT_SIZE // (1024 * 1024)
        raise serializers.ValidationError(f'Il file supera il limite di {limit_mb} MB.')
    return value


def unique_per_owner(model, message):
    return serializers.UniqueTogetherValidator(queryset=model.objects.all(), fields=['owner', 'name'], message=message)


# --- Accounts ---------------------------------------------------------------


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, style={'input_type': 'password'})
    email = serializers.EmailField(required=False, allow_blank=True)

    class Meta:
        model = User
        fields = ['id', 'username', 'email', 'password']

    def validate(self, attrs):
        validate_password(attrs['password'], user=User(username=attrs.get('username'), email=attrs.get('email', '')))
        return attrs

    def create(self, validated_data):
        return User.objects.create_user(**validated_data)


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ['id', 'username', 'email']
        read_only_fields = ['username']


class PasswordChangeSerializer(serializers.Serializer):
    old_password = serializers.CharField(write_only=True)
    new_password = serializers.CharField(write_only=True)

    def validate_old_password(self, value):
        if not self.context['request'].user.check_password(value):
            raise serializers.ValidationError('La password attuale non e corretta.')
        return value

    def validate_new_password(self, value):
        validate_password(value, user=self.context['request'].user)
        return value


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField()


class PasswordResetConfirmSerializer(serializers.Serializer):
    uid = serializers.CharField()
    token = serializers.CharField()
    new_password = serializers.CharField(write_only=True)

    def validate(self, attrs):
        try:
            user = User.objects.get(pk=force_str(urlsafe_base64_decode(attrs['uid'])), is_active=True)
        except (User.DoesNotExist, ValueError, TypeError, OverflowError):
            user = None
        if user is None or not default_token_generator.check_token(user, attrs['token']):
            raise serializers.ValidationError({'token': 'Link non valido o scaduto. Richiedine uno nuovo.'})
        validate_password(attrs['new_password'], user=user)
        attrs['user'] = user
        return attrs


# --- Address book: agencies, end clients, campaigns ------------------------------


class AgencySerializer(serializers.ModelSerializer):
    owner = serializers.HiddenField(default=serializers.CurrentUserDefault())

    class Meta:
        model = Agency
        fields = ['id', 'name', 'contact_name', 'contact_email', 'contact_phone', 'notes', 'owner']
        validators = [unique_per_owner(Agency, "Hai gia un'agenzia con questo nome.")]


class AgencyNestedSerializer(serializers.ModelSerializer):
    class Meta:
        model = Agency
        fields = ['id', 'name']


class ClientSerializer(serializers.ModelSerializer):
    owner = serializers.HiddenField(default=serializers.CurrentUserDefault())

    class Meta:
        model = Client
        fields = ['id', 'name', 'contact_name', 'contact_email', 'contact_phone', 'notes', 'owner']
        validators = [unique_per_owner(Client, 'Hai gia un cliente con questo nome.')]


class ClientNestedSerializer(serializers.ModelSerializer):
    class Meta:
        model = Client
        fields = ['id', 'name']


class CampaignSerializer(serializers.ModelSerializer):
    owner = serializers.HiddenField(default=serializers.CurrentUserDefault())
    client_name = serializers.CharField(source='client.name', read_only=True, default='')
    agency_name = serializers.CharField(source='agency.name', read_only=True, default='')

    class Meta:
        model = Campaign
        fields = [
            'id', 'name', 'client', 'client_name', 'agency', 'agency_name',
            'location', 'start_date', 'end_date', 'notes', 'owner',
        ]
        validators = [unique_per_owner(Campaign, 'Hai gia una campagna con questo nome.')]

    def get_fields(self):
        fields = super().get_fields()
        fields['client'].queryset = _owned(self, Client)
        fields['agency'].queryset = _owned(self, Agency)
        return fields


class CampaignNestedSerializer(serializers.ModelSerializer):
    class Meta:
        model = Campaign
        fields = ['id', 'name']


# --- Job children -----------------------------------------------------------


class PaymentNestedSerializer(serializers.ModelSerializer):
    class Meta:
        model = Payment
        fields = ['id', 'job', 'amount', 'date', 'kind', 'note']


class PaymentSerializer(PaymentNestedSerializer):
    job_label = serializers.CharField(source='job.payer_name', read_only=True)

    class Meta(PaymentNestedSerializer.Meta):
        fields = PaymentNestedSerializer.Meta.fields + ['job_label']

    def get_fields(self):
        return _limit_job_queryset(self, super().get_fields())

    def validate_amount(self, value):
        if value <= 0:
            raise serializers.ValidationError("L'importo deve essere maggiore di zero.")
        return value


class ExpenseSerializer(serializers.ModelSerializer):
    class Meta:
        model = Expense
        fields = ['id', 'job', 'date', 'category', 'amount', 'reimbursable', 'reimbursed', 'note']

    def get_fields(self):
        return _limit_job_queryset(self, super().get_fields())

    def validate_amount(self, value):
        if value <= 0:
            raise serializers.ValidationError("L'importo deve essere maggiore di zero.")
        return value

    def validate(self, attrs):
        reimbursable = attrs.get('reimbursable', getattr(self.instance, 'reimbursable', True))
        if not reimbursable:
            attrs['reimbursed'] = False
        return attrs


class AttachmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Attachment
        fields = ['id', 'job', 'file', 'name', 'size', 'uploaded_at']
        read_only_fields = ['name', 'size', 'uploaded_at']
        extra_kwargs = {'file': {'write_only': True}}

    def get_fields(self):
        return _limit_job_queryset(self, super().get_fields())

    def validate_file(self, value):
        return validate_upload(value)

    def create(self, validated_data):
        upload = validated_data['file']
        validated_data['name'] = os.path.basename(upload.name)[:255]
        validated_data['size'] = upload.size
        return super().create(validated_data)


class AttachmentNestedSerializer(serializers.ModelSerializer):
    class Meta:
        model = Attachment
        fields = ['id', 'name', 'size', 'uploaded_at']


class InvoiceNestedSerializer(serializers.ModelSerializer):
    class Meta:
        model = Invoice
        fields = ['id', 'kind', 'number', 'status']


# --- Jobs -------------------------------------------------------------------


class JobSerializer(serializers.ModelSerializer):
    agency = AgencyNestedSerializer(read_only=True)
    agency_id = serializers.PrimaryKeyRelatedField(
        queryset=Agency.objects.none(), source='agency', write_only=True, required=False, allow_null=True,
    )
    end_client = ClientNestedSerializer(read_only=True)
    end_client_id = serializers.PrimaryKeyRelatedField(
        queryset=Client.objects.none(), source='end_client', write_only=True, required=False, allow_null=True,
    )
    campaign = CampaignNestedSerializer(read_only=True)
    campaign_id = serializers.PrimaryKeyRelatedField(
        queryset=Campaign.objects.none(), source='campaign', write_only=True, required=False, allow_null=True,
    )
    payer_name = serializers.CharField(read_only=True)
    mark_paid = serializers.BooleanField(
        write_only=True,
        required=False,
        default=False,
        help_text='Se vero, registra un pagamento pari al residuo (saldo).',
    )
    amount_paid = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    amount_due = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    expenses_total = serializers.SerializerMethodField()
    expenses_to_reimburse = serializers.SerializerMethodField()
    payments = PaymentNestedSerializer(many=True, read_only=True)
    expenses = ExpenseSerializer(many=True, read_only=True)
    attachments = AttachmentNestedSerializer(many=True, read_only=True)
    invoices = InvoiceNestedSerializer(many=True, read_only=True)

    class Meta:
        model = Job
        fields = [
            'id',
            'agency', 'agency_id', 'client_name', 'payer_name',
            'end_client', 'end_client_id', 'campaign', 'campaign_id', 'location',
            'expected_amount', 'amount_type',
            'first_day', 'work_days', 'daily_pay', 'contract_type',
            'gross_amount', 'withholding_amount',
            'payment_months', 'due_date', 'notes',
            'total', 'paid', 'paid_on', 'mark_paid',
            'amount_paid', 'amount_due',
            'expenses_total', 'expenses_to_reimburse',
            'payments', 'expenses', 'attachments', 'invoices',
        ]
        read_only_fields = ('total', 'paid', 'paid_on')

    def get_fields(self):
        fields = super().get_fields()
        fields['agency_id'].queryset = _owned(self, Agency)
        fields['end_client_id'].queryset = _owned(self, Client)
        fields['campaign_id'].queryset = _owned(self, Campaign)
        return fields

    def get_expenses_total(self, job):
        return f"{sum((e.amount for e in job.expenses.all()), 0):.2f}"

    def get_expenses_to_reimburse(self, job):
        pending = (e.amount for e in job.expenses.all() if e.reimbursable and not e.reimbursed)
        return f"{sum(pending, 0):.2f}"

    def validate_work_days(self, value):
        if value is not None and value < 1:
            raise serializers.ValidationError('Inserisci almeno un giorno di lavoro.')
        return value

    def validate_payment_months(self, value):
        if value is not None and value < 1:
            raise serializers.ValidationError('I mesi di pagamento devono essere almeno 1.')
        return value

    def _non_negative(self, value, message):
        if value is not None and value < 0:
            raise serializers.ValidationError(message)
        return value

    def validate_daily_pay(self, value):
        return self._non_negative(value, 'Il compenso non puo essere negativo.')

    def validate_expected_amount(self, value):
        return self._non_negative(value, "L'importo non puo essere negativo.")

    def validate_gross_amount(self, value):
        return self._non_negative(value, 'Il lordo non puo essere negativo.')

    def validate_withholding_amount(self, value):
        return self._non_negative(value, 'La ritenuta non puo essere negativa.')

    def validate(self, attrs):
        # A due date typed by hand replaces the "N months after the work date" rule.
        if 'due_date' in attrs and 'payment_months' not in attrs:
            attrs['payment_months'] = None
        return attrs

    def _save(self, instance_factory, validated_data):
        mark_paid = validated_data.pop('mark_paid', False)
        job = instance_factory(validated_data)
        if mark_paid and not job.paid:
            job.settle()
            user = _request_user(self)
            if user is not None and job.paid:
                activity.record(
                    user, 'create', 'pagamento', f"Saldo registrato per {job.payer_name} ({job.total} EUR)", job=job
                )
        else:
            # Total may have changed: re-derive the paid status from the payments.
            job.sync_paid_status()
        return job

    def create(self, validated_data):
        return self._save(super().create, validated_data)

    def update(self, instance, validated_data):
        return self._save(lambda data: super(JobSerializer, self).update(instance, data), validated_data)


class JobBriefSerializer(serializers.ModelSerializer):
    payer_name = serializers.CharField(read_only=True)

    class Meta:
        model = Job
        fields = ['id', 'payer_name', 'first_day', 'total', 'paid']


# --- Invoices ---------------------------------------------------------------


class InvoiceSerializer(serializers.ModelSerializer):
    owner = serializers.HiddenField(default=serializers.CurrentUserDefault())
    jobs = serializers.PrimaryKeyRelatedField(many=True, queryset=Job.objects.none(), required=False)
    jobs_detail = JobBriefSerializer(source='jobs', many=True, read_only=True)
    has_file = serializers.SerializerMethodField()
    is_overdue = serializers.SerializerMethodField()

    class Meta:
        model = Invoice
        fields = [
            'id', 'kind', 'number', 'status', 'issue_date', 'due_date', 'amount',
            'jobs', 'jobs_detail', 'file_name', 'has_file', 'is_overdue', 'notes', 'created_at', 'owner',
        ]
        read_only_fields = ['file_name', 'created_at']

    def get_fields(self):
        fields = super().get_fields()
        fields['jobs'].child_relation.queryset = _owned(self, Job)
        return fields

    def get_has_file(self, invoice):
        return bool(invoice.file)

    def get_is_overdue(self, invoice):
        if invoice.status in ('paid', 'draft') or invoice.due_date is None:
            return invoice.status == 'overdue'
        return invoice.status == 'overdue' or invoice.due_date < timezone.localdate()

    def validate_amount(self, value):
        if value is not None and value < 0:
            raise serializers.ValidationError("L'importo non puo essere negativo.")
        return value


# --- Saved filters, activity, reminders, fiscal settings -------------------------

SAVED_FILTER_KEYS = {
    'status', 'contract_type', 'agency', 'payer', 'search', 'end_client', 'campaign',
    'first_from', 'first_to', 'due_from', 'due_to', 'has_due_date', 'amount_min', 'amount_max',
}


class SavedFilterSerializer(serializers.ModelSerializer):
    owner = serializers.HiddenField(default=serializers.CurrentUserDefault())

    class Meta:
        model = SavedFilter
        fields = ['id', 'name', 'params', 'is_default', 'owner']
        validators = [unique_per_owner(SavedFilter, 'Hai gia una vista con questo nome.')]

    def validate_params(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError('Formato non valido.')
        unknown = set(value) - SAVED_FILTER_KEYS
        if unknown:
            raise serializers.ValidationError(f"Filtri non riconosciuti: {', '.join(sorted(unknown))}.")
        # Store only filled-in values, always as strings.
        return {key: str(val) for key, val in value.items() if val not in ('', None)}


class ActivityLogSerializer(serializers.ModelSerializer):
    action_label = serializers.CharField(source='get_action_display', read_only=True)

    class Meta:
        model = ActivityLog
        fields = ['id', 'created_at', 'action', 'action_label', 'entity', 'entity_id', 'job', 'summary']


class ReminderSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = ReminderSettings
        fields = ['enabled', 'notify_upcoming', 'notify_overdue', 'days_before', 'overdue_repeat_days']

    def validate_days_before(self, value):
        if not 1 <= value <= 60:
            raise serializers.ValidationError('Scegli un valore tra 1 e 60 giorni.')
        return value

    def validate_overdue_repeat_days(self, value):
        if not 1 <= value <= 60:
            raise serializers.ValidationError('Scegli un valore tra 1 e 60 giorni.')
        return value


class NotificationLogSerializer(serializers.ModelSerializer):
    category_label = serializers.CharField(source='get_category_display', read_only=True)
    jobs_count = serializers.IntegerField(source='jobs.count', read_only=True)

    class Meta:
        model = NotificationLog
        fields = [
            'id', 'sent_at', 'category', 'category_label', 'channel', 'recipient',
            'subject', 'body', 'success', 'error', 'jobs_count',
        ]


class FiscalSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = FiscalSettings
        fields = ['occasional_withholding_rate', 'other_tax_rate', 'occasional_threshold', 'tax_regime', 'notes']

    def _percent(self, value):
        if value is not None and not 0 <= value < 100:
            raise serializers.ValidationError('Inserisci una percentuale tra 0 e 99.')
        return value

    def validate_occasional_withholding_rate(self, value):
        return self._percent(value)

    def validate_other_tax_rate(self, value):
        return self._percent(value)

    def validate_occasional_threshold(self, value):
        if value is not None and value <= 0:
            raise serializers.ValidationError('La soglia deve essere maggiore di zero.')
        return value
