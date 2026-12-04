import csv
import logging
import os
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.db import connection, transaction
from django.db.models import DecimalField, F, Sum, Value
from django.db.models.functions import Coalesce
from django.http import FileResponse, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import filters, generics, mixins, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenBlacklistView, TokenObtainPairView

from . import activity, analytics
from .activity import ActivityLogMixin
from .filters import JobFilter, PaymentFilter
from .fiscal import DISCLAIMER, accountant_rows, agency_stats, fiscal_summary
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
from .serializers import (
    ActivityLogSerializer,
    AgencySerializer,
    AttachmentSerializer,
    CampaignSerializer,
    ClientSerializer,
    ExpenseSerializer,
    FiscalSettingsSerializer,
    InvoiceSerializer,
    JobSerializer,
    NotificationLogSerializer,
    PasswordChangeSerializer,
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
    PaymentSerializer,
    RegisterSerializer,
    ReminderSettingsSerializer,
    SavedFilterSerializer,
    UserSerializer,
    validate_upload,
)

logger = logging.getLogger('promipay')
ZERO = Value(Decimal('0'), output_field=DecimalField(max_digits=12, decimal_places=2))


def csv_response(filename):
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    response.write('\ufeff')  # BOM so Excel detects UTF-8
    return response, csv.writer(response, delimiter=';')


def csv_money(value):
    return '' if value is None else f"{value:.2f}".replace('.', ',')


def csv_date(value):
    return value.isoformat() if value else ''


def stored_file_response(field_file, filename):
    try:
        handle = field_file.open('rb')
    except (FileNotFoundError, ValueError):
        return Response({'detail': 'File non trovato.'}, status=status.HTTP_404_NOT_FOUND)
    return FileResponse(handle, as_attachment=True, filename=filename)


def parse_year(request):
    try:
        return int(request.query_params.get('year', timezone.localdate().year))
    except ValueError as exc:
        raise ValidationError({'year': 'Anno non valido.'}) from exc


class HealthView(APIView):
    """Liveness / readiness probe for uptime monitors and container health checks."""

    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def get(self, request):
        checks = {}
        try:
            with connection.cursor() as cursor:
                cursor.execute('SELECT 1')
            checks['database'] = 'ok'
        except Exception as exc:  # noqa: BLE001 - any failure means "not healthy"
            logger.error('health check: database unavailable: %s', exc)
            checks['database'] = 'error'
        try:
            from django.core.files.storage import default_storage
            default_storage.exists('healthcheck')
            checks['storage'] = 'ok'
        except Exception as exc:  # noqa: BLE001
            logger.error('health check: storage unavailable: %s', exc)
            checks['storage'] = 'error'

        healthy = all(value == 'ok' for value in checks.values())
        return Response(
            {'status': 'ok' if healthy else 'error', 'environment': settings.ENVIRONMENT, 'checks': checks},
            status=status.HTTP_200_OK if healthy else status.HTTP_503_SERVICE_UNAVAILABLE,
        )


# --- Accounts ---------------------------------------------------------------


def _blacklist_all_tokens(user):
    for token in OutstandingToken.objects.filter(user=user):
        BlacklistedToken.objects.get_or_create(token=token)


def _token_pair(user):
    refresh = RefreshToken.for_user(user)
    return {'refresh': str(refresh), 'access': str(refresh.access_token)}


# --- Accounts ---------------------------------------------------------------


class RegisterView(generics.CreateAPIView):
    serializer_class = RegisterSerializer
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'register'


class LoginView(TokenObtainPairView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'login'


class LogoutView(TokenBlacklistView):
    """Blacklist the refresh token so it can no longer be used, even if it was copied."""


class MeView(generics.RetrieveUpdateAPIView):
    serializer_class = UserSerializer
    http_method_names = ['get', 'patch', 'head', 'options']

    def get_object(self):
        return self.request.user


class PasswordChangeView(APIView):
    def post(self, request):
        serializer = PasswordChangeSerializer(data=request.data, context={'request': request})
        serializer.is_valid(raise_exception=True)
        user = request.user
        user.set_password(serializer.validated_data['new_password'])
        user.save(update_fields=['password'])
        # Log out every other device, keep this one signed in with fresh tokens.
        _blacklist_all_tokens(user)
        return Response(_token_pair(user))


class PasswordResetRequestView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'password_reset'

    def post(self, request):
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data['email']

        for user in get_user_model().objects.filter(email__iexact=email, is_active=True):
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)
            link = f"{settings.FRONTEND_URL}/reset-password?uid={uid}&token={token}"
            send_mail(
                'PromiPay: reimposta la password',
                f"Ciao {user.username},\n\n"
                f"per scegliere una nuova password apri questo link:\n{link}\n\n"
                "Se non hai chiesto tu il reset, ignora questa email.\n",
                None,
                [user.email],
            )

        # Same answer whether or not the email exists, so accounts cannot be enumerated.
        return Response({'detail': "Se l'email e registrata riceverai un link per reimpostare la password."})


class PasswordResetConfirmView(APIView):
    permission_classes = [permissions.AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'password_reset'

    def post(self, request):
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data['user']
        user.set_password(serializer.validated_data['new_password'])
        user.save(update_fields=['password'])
        _blacklist_all_tokens(user)
        return Response({'detail': 'Password aggiornata. Ora puoi accedere.'})


# --- Address book -----------------------------------------------------------


class OwnedViewSet(viewsets.ModelViewSet):
    """CRUD limited to the rows owned by the current user."""

    model = None
    filter_backends = [filters.SearchFilter]
    search_fields = ['name']

    def get_queryset(self):
        return self.model.objects.filter(owner=self.request.user).order_by('name')


class AgencyViewSet(OwnedViewSet):
    model = Agency
    serializer_class = AgencySerializer

    @action(detail=False)
    def stats(self, request):
        return Response(agency_stats(request.user))


class ClientViewSet(OwnedViewSet):
    model = Client
    serializer_class = ClientSerializer


class CampaignViewSet(OwnedViewSet):
    model = Campaign
    serializer_class = CampaignSerializer
    search_fields = ['name', 'location']

    def get_queryset(self):
        return super().get_queryset().select_related('client', 'agency')


# --- Jobs -------------------------------------------------------------------


class JobViewSet(ActivityLogMixin, viewsets.ModelViewSet):
    serializer_class = JobSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_class = JobFilter
    search_fields = ['agency__name', 'client_name', 'notes', 'location', 'campaign__name', 'end_client__name']
    ordering_fields = ['first_day', 'due_date', 'total', 'created_at']
    activity_entity = 'lavoro'

    def get_queryset(self):
        return (
            Job.objects.filter(owner=self.request.user)
            .select_related('agency', 'end_client', 'campaign')
            .prefetch_related('payments', 'expenses', 'attachments', 'invoices')
            .annotate(payments_sum=Coalesce(Sum('payments__amount'), ZERO))
            # Undated jobs go last on every database (SQLite and PostgreSQL sort NULLs differently).
            .order_by(F('first_day').desc(nulls_last=True), '-id')
        )

    def activity_label(self, instance):
        return f"lavoro per {instance.payer_name} ({instance.total} EUR)"

    def activity_job(self, instance):
        return instance

    def save_new(self, serializer):
        return serializer.save(owner=self.request.user)

    @action(detail=True, methods=['post'])
    def settle(self, request, pk=None):
        job = self.get_object()
        was_paid = job.paid
        job.settle()
        if not was_paid and job.paid:
            activity.record(
                request.user, 'create', 'pagamento', f"Saldo registrato per {job.payer_name} ({job.total} EUR)", job=job
            )
        return Response(self.get_serializer(self.get_queryset().get(pk=job.pk)).data)

    @action(detail=False)
    def summary(self, request):
        return Response(analytics.dashboard_summary(request.user))

    @action(detail=False)
    def forecast(self, request):
        months = request.query_params.get('months', '6')
        if months not in ('6', '12'):
            raise ValidationError({'months': 'Valori ammessi: 6 o 12.'})
        return Response(analytics.forecast(request.user, int(months)))

    @action(detail=False, url_path='contract-stats')
    def contract_stats(self, request):
        return Response(analytics.contract_history(request.user))

    @action(detail=False)
    def earnings(self, request):
        dimension = request.query_params.get('by', 'agency')
        if dimension not in analytics.EARNINGS_DIMENSIONS:
            raise ValidationError({'by': 'Valori ammessi: agency, client, campaign.'})
        return Response(analytics.earnings_by(request.user, dimension))

    @action(detail=False)
    def fiscal(self, request):
        return Response(fiscal_summary(request.user, parse_year(request)))

    @action(detail=False, url_path='fiscal-export')
    def fiscal_export(self, request):
        year = parse_year(request)
        response, writer = csv_response(f'promipay_commercialista_{year}.csv')
        writer.writerow([f'PromiPay - incassi {year} per il commercialista'])
        writer.writerow([DISCLAIMER])
        writer.writerow([])
        writer.writerow([
            'Data incasso', 'Committente', 'Cliente finale', 'Campagna', 'Data lavoro', 'Contratto',
            'Tipo importo', 'Tipo pagamento', 'Incassato', 'Lordo (stima)', 'Ritenuta (stima)', 'Netto (stima)',
            'Origine ritenuta', 'Fatture/ricevute', 'Nota',
        ])
        for row in accountant_rows(request.user, year):
            writer.writerow([
                csv_date(row['date']), row['payer'], row['end_client'], row['campaign'], csv_date(row['work_date']),
                row['contract'], row['amount_type'], row['kind'], csv_money(row['received']), csv_money(row['gross']),
                csv_money(row['withholding']), csv_money(row['net']), row['withholding_source'], row['invoices'],
                row['note'],
            ])
        return response

    @action(detail=False)
    def export(self, request):
        queryset = self.filter_queryset(self.get_queryset())
        contract_labels = dict(Job.CONTRACT_TYPE_CHOICES)
        amount_labels = dict(Job.AMOUNT_TYPE_CHOICES)

        response, writer = csv_response('promipay_lavori.csv')
        writer.writerow([
            'Committente', 'Cliente finale', 'Campagna', 'Localita', 'Data lavoro', 'Giorni',
            'Compenso giornaliero', 'Contratto', 'Importo atteso', 'Tipo importo', 'Incassato', 'Residuo',
            'Scadenza', 'Pagato', 'Pagato il', 'Spese', 'Spese da rimborsare', 'Note',
        ])

        for job in queryset:
            expenses = list(job.expenses.all())
            writer.writerow([
                job.payer_name,
                job.end_client.name if job.end_client_id else '',
                job.campaign.name if job.campaign_id else '',
                job.location,
                csv_date(job.first_day),
                job.work_days or '',
                csv_money(job.daily_pay),
                contract_labels.get(job.contract_type, job.contract_type),
                csv_money(job.total),
                amount_labels.get(job.amount_type, job.amount_type),
                csv_money(job.amount_paid),
                csv_money(job.amount_due),
                csv_date(job.due_date),
                'Si' if job.paid else 'No',
                csv_date(job.paid_on),
                csv_money(sum((e.amount for e in expenses), Decimal('0'))),
                csv_money(sum((e.amount for e in expenses if e.reimbursable and not e.reimbursed), Decimal('0'))),
                job.notes,
            ])
        return response


class PaymentViewSet(ActivityLogMixin, viewsets.ModelViewSet):
    serializer_class = PaymentSerializer
    filter_backends = [DjangoFilterBackend]
    filterset_class = PaymentFilter
    activity_entity = 'pagamento'

    def get_queryset(self):
        return Payment.objects.filter(job__owner=self.request.user).select_related('job', 'job__agency')

    def activity_label(self, instance):
        return f"{instance.get_kind_display().lower()} di {instance.amount} EUR da {instance.job.payer_name}"

    def perform_update(self, serializer):
        previous_job = serializer.instance.job
        super().perform_update(serializer)
        if previous_job.pk != serializer.instance.job_id:
            previous_job.sync_paid_status()

    def after_change(self, instance):
        instance.job.sync_paid_status()


class ExpenseViewSet(ActivityLogMixin, viewsets.ModelViewSet):
    serializer_class = ExpenseSerializer
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['job', 'category', 'reimbursable', 'reimbursed']
    activity_entity = 'spesa'

    def get_queryset(self):
        return Expense.objects.filter(job__owner=self.request.user).select_related('job', 'job__agency')

    def activity_label(self, instance):
        return f"spesa {instance.get_category_display().lower()} di {instance.amount} EUR ({instance.job.payer_name})"


class AttachmentViewSet(
    ActivityLogMixin,
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = AttachmentSerializer
    parser_classes = [MultiPartParser, FormParser]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ['job']
    activity_entity = 'allegato'

    def get_queryset(self):
        return Attachment.objects.filter(job__owner=self.request.user).select_related('job', 'job__agency')

    def activity_label(self, instance):
        return f"documento {instance.name} ({instance.job.payer_name})"

    @action(detail=True)
    def download(self, request, pk=None):
        attachment = self.get_object()
        return stored_file_response(attachment.file, attachment.name)


# --- Invoices ---------------------------------------------------------------


class InvoiceViewSet(ActivityLogMixin, viewsets.ModelViewSet):
    serializer_class = InvoiceSerializer
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['status', 'kind', 'jobs']
    search_fields = ['number', 'notes']
    activity_entity = 'fattura'

    def get_queryset(self):
        return Invoice.objects.filter(owner=self.request.user).prefetch_related('jobs', 'jobs__agency')

    def activity_label(self, instance):
        return f"{instance.get_kind_display().lower()} {instance.number or 'senza numero'}"

    def activity_job(self, instance):
        return None

    @action(detail=True, methods=['post', 'delete'], url_path='file')
    def file(self, request, pk=None):
        removing = request.method == 'DELETE'
        upload = None
        if not removing:
            upload = request.FILES.get('file')
            if upload is None:
                raise ValidationError({'file': 'Nessun file ricevuto.'})
            try:
                validate_upload(upload)
            except ValidationError as exc:
                raise ValidationError({'file': exc.detail}) from exc

        with transaction.atomic():
            invoice = self.get_object()
            invoice = get_object_or_404(self.get_queryset().select_for_update(), pk=invoice.pk)
            previous_name = invoice.file.name
            storage = invoice.file.storage
            if removing:
                invoice.file, invoice.file_name = '', ''
                action, message = 'delete', f"Rimosso il file da {self.activity_label(invoice)}"
            else:
                invoice.file_name = os.path.basename(upload.name)[:255]
                invoice.file.save(upload.name, upload, save=False)
                action, message = 'create', f"Caricato {invoice.file_name} su {self.activity_label(invoice)}"
            invoice.save(update_fields=['file', 'file_name'])
            activity.record(request.user, action, 'fattura', message, entity_id=invoice.pk)
            if previous_name and previous_name != invoice.file.name:
                transaction.on_commit(lambda: storage.delete(previous_name), robust=True)
        return Response(self.get_serializer(invoice).data)

    @action(detail=True)
    def download(self, request, pk=None):
        invoice = self.get_object()
        if not invoice.file:
            return Response({'detail': 'Nessun file allegato.'}, status=status.HTTP_404_NOT_FOUND)
        return stored_file_response(invoice.file, invoice.file_name or 'fattura.pdf')


# --- Saved filters, activity, reminders, fiscal settings -------------------------


class SavedFilterViewSet(OwnedViewSet):
    model = SavedFilter
    serializer_class = SavedFilterSerializer
    pagination_class = None


class ActivityLogViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = ActivityLogSerializer
    filter_backends = [DjangoFilterBackend, filters.SearchFilter]
    filterset_fields = ['action', 'entity', 'job']
    search_fields = ['summary']

    def get_queryset(self):
        return ActivityLog.objects.filter(owner=self.request.user)


class SingletonSettingsView(generics.RetrieveUpdateAPIView):
    """One settings row per user, created on first access."""

    model = None
    http_method_names = ['get', 'put', 'patch', 'head', 'options']

    def get_object(self):
        return self.model.objects.get_or_create(user=self.request.user)[0]


class ReminderSettingsView(SingletonSettingsView):
    model = ReminderSettings
    serializer_class = ReminderSettingsSerializer


class FiscalSettingsView(SingletonSettingsView):
    model = FiscalSettings
    serializer_class = FiscalSettingsSerializer


class NotificationLogViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = NotificationLogSerializer

    def get_queryset(self):
        return NotificationLog.objects.filter(user=self.request.user)
