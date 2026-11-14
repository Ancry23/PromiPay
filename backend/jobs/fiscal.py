"""Yearly fiscal estimates and per-agency reliability stats.

Everything here is an ESTIMATE meant to help the user plan: it is not accounting data and it is
labelled as such in every response.
"""
from collections import defaultdict
from decimal import Decimal

from django.conf import settings
from django.utils import timezone

from .models import Agency, Expense, FiscalSettings, Job, Payment

ZERO = Decimal('0')
CENT = Decimal('0.01')
DISCLAIMER = (
    'Stime indicative calcolate dai dati inseriti: non sono dati contabili ufficiali '
    'e non sostituiscono il parere di un commercialista.'
)


def _money(value):
    return f"{value:.2f}"


def fiscal_parameters(user):
    """The user's optional fiscal settings, falling back to the application defaults."""
    personal = FiscalSettings.objects.filter(user=user).first()
    rate = Decimal(str(settings.OCCASIONAL_WITHHOLDING_RATE))
    threshold = Decimal(str(settings.OCCASIONAL_INPS_THRESHOLD))
    other_rate = None
    if personal:
        if personal.occasional_withholding_rate is not None:
            rate = personal.occasional_withholding_rate / 100
        if personal.occasional_threshold is not None:
            threshold = personal.occasional_threshold
        if personal.other_tax_rate is not None:
            other_rate = personal.other_tax_rate / 100
    return {
        'occasional_rate': rate,
        'other_rate': other_rate,
        'threshold': threshold,
        'tax_regime': personal.tax_regime if personal else '',
        'personalized': bool(personal),
    }


def split_payment(payment, rate):
    """Estimate gross / withholding / net for one payment received.

    - If the job states its own gross and withholding amounts, they are applied pro rata.
    - If the job amount is net, the gross is reconstructed from the rate.
    - Otherwise the amount is treated as gross and the withholding is taken off it.
    `rate` may be None (no estimate requested): then gross = net = amount received.
    """
    job, amount = payment.job, payment.amount
    total = job.total or ZERO
    if job.withholding_amount is not None and total > 0:
        share = amount / total
        withholding = (job.withholding_amount * share).quantize(CENT)
        if job.amount_type == 'net':
            return amount + withholding, withholding, amount
        return amount, withholding, amount - withholding
    if not rate:
        return amount, ZERO, amount
    if job.amount_type == 'net':
        gross = (amount / (1 - rate)).quantize(CENT) if rate < 1 else amount
        return gross, gross - amount, amount
    withholding = (amount * rate).quantize(CENT)
    return amount, withholding, amount - withholding


def fiscal_summary(user, year):
    params = fiscal_parameters(user)
    jobs = list(Job.objects.filter(owner=user, first_day__year=year).select_related('agency'))
    payments = list(
        Payment.objects.filter(job__owner=user, date__year=year).select_related('job', 'job__agency')
    )
    expenses = list(Expense.objects.filter(job__owner=user, date__year=year))
    contract_labels = dict(Job.CONTRACT_TYPE_CHOICES)

    by_contract = defaultdict(lambda: {'gross': ZERO, 'received': ZERO, 'jobs': 0})
    by_agency = defaultdict(lambda: {'gross': ZERO, 'received': ZERO, 'jobs': 0})
    by_month = {m: {'gross': ZERO, 'received': ZERO} for m in range(1, 13)}

    for job in jobs:
        key = job.payer_name
        by_contract[job.contract_type]['gross'] += job.total
        by_contract[job.contract_type]['jobs'] += 1
        by_agency[key]['gross'] += job.total
        by_agency[key]['jobs'] += 1
        by_month[job.first_day.month]['gross'] += job.total

    # Estimates are kept apart for occasional work and for every other contract.
    estimates = {
        'occasional': {'received': ZERO, 'gross': ZERO, 'withholding': ZERO, 'net': ZERO},
        'other': {'received': ZERO, 'gross': ZERO, 'withholding': ZERO, 'net': ZERO},
    }
    for payment in payments:
        job = payment.job
        by_contract[job.contract_type]['received'] += payment.amount
        by_agency[job.payer_name]['received'] += payment.amount
        by_month[payment.date.month]['received'] += payment.amount
        group = 'occasional' if job.contract_type == 'occasional' else 'other'
        rate = params['occasional_rate'] if group == 'occasional' else params['other_rate']
        gross, withholding, net = split_payment(payment, rate)
        bucket = estimates[group]
        bucket['received'] += payment.amount
        bucket['gross'] += gross
        bucket['withholding'] += withholding
        bucket['net'] += net

    gross_accrued = sum((j.total for j in jobs), ZERO)
    received = sum((p.amount for p in payments), ZERO)
    withholding = estimates['occasional']['withholding'] + estimates['other']['withholding']
    net = estimates['occasional']['net'] + estimates['other']['net']
    occasional_gross = estimates['occasional']['gross']
    threshold = params['threshold']

    years = {d.year for d in Job.objects.filter(owner=user, first_day__isnull=False).dates('first_day', 'year')}
    years |= {d.year for d in Payment.objects.filter(job__owner=user).dates('date', 'year')}
    years.add(timezone.localdate().year)

    undated = Job.objects.filter(owner=user, first_day__isnull=True).count()

    return {
        'year': year,
        'years_available': sorted(years, reverse=True),
        'is_estimate': True,
        'disclaimer': DISCLAIMER,
        'undated_jobs': undated,
        'parameters': {
            'occasional_withholding_rate': float(params['occasional_rate']),
            'other_tax_rate': float(params['other_rate']) if params['other_rate'] is not None else None,
            'occasional_threshold': _money(threshold),
            'tax_regime': params['tax_regime'],
            'personalized': params['personalized'],
        },
        'totals': {
            'gross': _money(gross_accrued),
            'received': _money(received),
            'outstanding': _money(sum((j.amount_due for j in jobs), ZERO)),
            'withholding_estimate': _money(withholding),
            'net_estimate': _money(net),
            'expenses': _money(sum((e.amount for e in expenses), ZERO)),
            'expenses_to_reimburse': _money(
                sum((e.amount for e in expenses if e.reimbursable and not e.reimbursed), ZERO)
            ),
        },
        'estimates': {
            group: {key: _money(value) for key, value in values.items()}
            for group, values in estimates.items()
        },
        'occasional': {
            'received': _money(occasional_gross),
            'threshold': _money(threshold),
            'remaining': _money(max(threshold - occasional_gross, ZERO)),
            'percent': round(float(occasional_gross / threshold * 100), 1) if threshold else 0,
            'over_threshold': occasional_gross > threshold,
            'withholding_rate': float(params['occasional_rate']),
        },
        'by_contract': [
            {
                'contract_type': key,
                'label': contract_labels.get(key, key),
                'gross': _money(v['gross']),
                'received': _money(v['received']),
                'jobs': v['jobs'],
            }
            for key, v in sorted(by_contract.items())
        ],
        'by_agency': sorted(
            (
                {'name': name, 'gross': _money(v['gross']), 'received': _money(v['received']), 'jobs': v['jobs']}
                for name, v in by_agency.items()
            ),
            key=lambda row: Decimal(row['gross']),
            reverse=True,
        ),
        'by_month': [
            {'month': m, 'gross': _money(v['gross']), 'received': _money(v['received'])}
            for m, v in by_month.items()
        ],
    }


def accountant_rows(user, year):
    """One row per payment received in the year, with what an accountant needs to reconcile it."""
    params = fiscal_parameters(user)
    contract_labels = dict(Job.CONTRACT_TYPE_CHOICES)
    amount_labels = dict(Job.AMOUNT_TYPE_CHOICES)
    payments = (
        Payment.objects.filter(job__owner=user, date__year=year)
        .select_related('job', 'job__agency', 'job__end_client', 'job__campaign')
        .prefetch_related('job__invoices')
        .order_by('date', 'id')
    )
    for payment in payments:
        job = payment.job
        occasional = job.contract_type == 'occasional'
        rate = params['occasional_rate'] if occasional else params['other_rate']
        gross, withholding, net = split_payment(payment, rate)
        declared = job.withholding_amount is not None
        yield {
            'date': payment.date,
            'payer': job.payer_name,
            'end_client': job.end_client.name if job.end_client_id else '',
            'campaign': job.campaign.name if job.campaign_id else '',
            'work_date': job.first_day,
            'contract': contract_labels.get(job.contract_type, job.contract_type),
            'amount_type': amount_labels.get(job.amount_type, job.amount_type),
            'kind': payment.get_kind_display(),
            'received': payment.amount,
            'gross': gross,
            'withholding': withholding,
            'net': net,
            'withholding_source': 'Dichiarata sul lavoro' if declared else ('Stima' if rate else 'Non calcolata'),
            'invoices': ', '.join(i.number for i in job.invoices.all() if i.number),
            'note': payment.note,
        }


def agency_stats(user):
    today = timezone.localdate()
    stats = {
        agency.id: {
            'agency_id': agency.id,
            'name': agency.name,
            'jobs': 0,
            'paid_jobs': 0,
            'open_jobs': 0,
            'overdue_jobs': 0,
            'outstanding': ZERO,
            'on_time': 0,
            'delays': [],
        }
        for agency in Agency.objects.filter(owner=user)
    }

    for job in Job.objects.filter(owner=user, agency__isnull=False).prefetch_related('payments'):
        row = stats.get(job.agency_id)
        if row is None:
            continue
        row['jobs'] += 1
        if job.paid and job.paid_on and job.due_date:
            row['paid_jobs'] += 1
            delay = (job.paid_on - job.due_date).days
            row['delays'].append(delay)
            if delay <= 0:
                row['on_time'] += 1
        elif not job.paid:
            row['open_jobs'] += 1
            row['outstanding'] += job.amount_due
            if job.due_date and job.due_date < today:
                row['overdue_jobs'] += 1

    result = []
    for row in stats.values():
        delays = row.pop('delays')
        paid = row['paid_jobs']
        row['avg_delay_days'] = round(sum(delays) / len(delays), 1) if delays else None
        row['on_time_percent'] = round(row['on_time'] / paid * 100) if paid else None
        row['outstanding'] = _money(row['outstanding'])
        result.append(row)

    return sorted(result, key=lambda r: r['name'].lower())
