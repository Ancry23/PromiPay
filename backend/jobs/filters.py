from datetime import timedelta
from decimal import Decimal

import django_filters
from django.db.models import DecimalField, Q, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from .models import Job, Payment

ZERO = Value(Decimal('0'), output_field=DecimalField(max_digits=12, decimal_places=2))


class JobFilter(django_filters.FilterSet):
    STATUS_CHOICES = [
        ('open', 'Aperti'),
        ('paid', 'Pagati'),
        ('partial', 'Parzialmente pagati'),
        ('overdue', 'In ritardo'),
        ('due_soon', 'In scadenza entro 7 giorni'),
    ]

    status = django_filters.ChoiceFilter(choices=STATUS_CHOICES, method='filter_status')
    payer = django_filters.CharFilter(method='filter_payer')
    has_due_date = django_filters.BooleanFilter(method='filter_has_due_date')
    due_from = django_filters.DateFilter(field_name='due_date', lookup_expr='gte')
    due_to = django_filters.DateFilter(field_name='due_date', lookup_expr='lte')
    first_from = django_filters.DateFilter(field_name='first_day', lookup_expr='gte')
    first_to = django_filters.DateFilter(field_name='first_day', lookup_expr='lte')
    amount_min = django_filters.NumberFilter(field_name='total', lookup_expr='gte')
    amount_max = django_filters.NumberFilter(field_name='total', lookup_expr='lte')

    class Meta:
        model = Job
        fields = ['agency', 'end_client', 'campaign', 'paid', 'contract_type', 'amount_type']

    def filter_status(self, queryset, name, value):
        today = timezone.localdate()
        if value == 'open':
            return queryset.filter(paid=False)
        if value == 'paid':
            return queryset.filter(paid=True)
        if value == 'partial':
            # Annotate under a private name so it cannot clash with the view's own annotation.
            return queryset.annotate(
                _received=Coalesce(Sum('payments__amount'), ZERO)
            ).filter(paid=False, _received__gt=0)
        if value == 'overdue':
            return queryset.filter(paid=False, due_date__lt=today)
        if value == 'due_soon':
            return queryset.filter(paid=False, due_date__gte=today, due_date__lte=today + timedelta(days=7))
        return queryset

    def filter_payer(self, queryset, name, value):
        return queryset.filter(Q(agency__name__icontains=value) | Q(client_name__icontains=value))

    def filter_has_due_date(self, queryset, name, value):
        return queryset.filter(due_date__isnull=not value)


class PaymentFilter(django_filters.FilterSet):
    date_from = django_filters.DateFilter(field_name='date', lookup_expr='gte')
    date_to = django_filters.DateFilter(field_name='date', lookup_expr='lte')

    class Meta:
        model = Payment
        fields = ['job', 'kind']
