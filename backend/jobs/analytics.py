"""Dashboard numbers, forecasts and breakdowns. Computed in Python: a single user's data is small."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone

from .dates import add_months
from .models import Agency, Job

ZERO = Decimal('0')
CONTRACT_KEYS = [key for key, _ in Job.CONTRACT_TYPE_CHOICES]
CONTRACT_LABELS = dict(Job.CONTRACT_TYPE_CHOICES)
MONTH_NAMES = ['Gen', 'Feb', 'Mar', 'Apr', 'Mag', 'Giu', 'Lug', 'Ago', 'Set', 'Ott', 'Nov', 'Dic']


def money(value):
    return f"{value:.2f}"


def _jobs_with_received(user):
    """All the user's jobs, each with .received (sum of payments) and .residual (still to collect)."""
    jobs = list(
        Job.objects.filter(owner=user)
        .select_related('agency', 'end_client', 'campaign')
        .annotate(payments_sum=Sum('payments__amount'))
    )
    for job in jobs:
        job.received = job.payments_sum or ZERO
        job.payments_sum = job.received
        job.residual = job.amount_due
    return jobs


def dashboard_summary(user):
    today = timezone.localdate()
    jobs = _jobs_with_received(user)
    open_jobs = [j for j in jobs if not j.paid]
    overdue = [j for j in open_jobs if j.due_date and j.due_date < today]
    unscheduled = [j for j in open_jobs if j.due_date is None]

    def expected_within(days):
        limit = today + timedelta(days=days)
        return sum((j.residual for j in open_jobs if j.due_date and today <= j.due_date <= limit), ZERO)

    received = sum((j.received for j in jobs), ZERO)
    outstanding = sum((j.residual for j in open_jobs), ZERO)

    return {
        'total_jobs': len(jobs),
        'total_agencies': Agency.objects.filter(owner=user).count(),
        'open_count': len(open_jobs),
        'paid_count': len(jobs) - len(open_jobs),
        'expected_total': money(sum((j.total or ZERO for j in jobs), ZERO)),
        'received_total': money(received),
        'outstanding_total': money(outstanding),
        'overdue_count': len(overdue),
        'overdue_amount': money(sum((j.residual for j in overdue), ZERO)),
        'due_soon_count': len(
            [j for j in open_jobs if j.due_date and today <= j.due_date <= today + timedelta(days=7)]
        ),
        'expected_7_days': money(expected_within(7)),
        'expected_30_days': money(expected_within(30)),
        'expected_90_days': money(expected_within(90)),
        'unscheduled_count': len(unscheduled),
        'unscheduled_amount': money(sum((j.residual for j in unscheduled), ZERO)),
        'no_contract_count': len([j for j in jobs if j.contract_type == 'unspecified']),
        # Kept for older clients of the API.
        'total_open': money(outstanding),
        'total_paid': money(received),
    }


def forecast(user, months=6):
    """Expected income per month for the next `months` months, split by contract type.

    Only the amount still to collect counts (advances already received are subtracted), and it is
    placed in the month of its due date. Jobs without a due date are never spread over the chart:
    they are reported apart as "to be scheduled". Overdue amounts are reported apart too.
    """
    today = timezone.localdate()
    start = date(today.year, today.month, 1)
    buckets = []
    for offset in range(months):
        first = add_months(start, offset)
        buckets.append({
            'month': f"{first.year}-{first.month:02d}",
            'label': f"{MONTH_NAMES[first.month - 1]} {str(first.year)[2:]}",
            'total': ZERO,
            'by_contract': {key: ZERO for key in CONTRACT_KEYS},
        })
    index = {bucket['month']: bucket for bucket in buckets}
    end = add_months(start, months)

    overdue = unscheduled = beyond = ZERO
    unscheduled_count = 0
    totals_by_contract = {key: ZERO for key in CONTRACT_KEYS}

    for job in _jobs_with_received(user):
        if job.paid or job.residual <= 0:
            continue
        if job.due_date is None:
            unscheduled += job.residual
            unscheduled_count += 1
        elif job.due_date < today:
            overdue += job.residual
        elif job.due_date >= end:
            beyond += job.residual
        else:
            bucket = index[f"{job.due_date.year}-{job.due_date.month:02d}"]
            contract = job.contract_type if job.contract_type in bucket['by_contract'] else 'unspecified'
            bucket['total'] += job.residual
            bucket['by_contract'][contract] += job.residual
            totals_by_contract[contract] += job.residual

    return {
        'months': months,
        'contracts': [{'key': key, 'label': CONTRACT_LABELS[key]} for key in CONTRACT_KEYS],
        'buckets': [
            {
                'month': b['month'],
                'label': b['label'],
                'total': money(b['total']),
                'by_contract': {key: money(value) for key, value in b['by_contract'].items()},
            }
            for b in buckets
        ],
        'scheduled_total': money(sum((b['total'] for b in buckets), ZERO)),
        'totals_by_contract': {key: money(value) for key, value in totals_by_contract.items()},
        'overdue_total': money(overdue),
        'unscheduled_total': money(unscheduled),
        'unscheduled_count': unscheduled_count,
        'beyond_total': money(beyond),
    }


def contract_history(user):
    rows = {
        key: {'contract_type': key, 'label': CONTRACT_LABELS[key], 'jobs': 0, 'accrued': ZERO, 'received': ZERO, 'delays': []}
        for key in CONTRACT_KEYS
    }
    for job in _jobs_with_received(user):
        row = rows.get(job.contract_type, rows['unspecified'])
        row['jobs'] += 1
        row['accrued'] += job.total or ZERO
        row['received'] += job.received
        if job.paid and job.paid_on and job.due_date:
            row['delays'].append((job.paid_on - job.due_date).days)

    result = []
    for row in rows.values():
        delays = row.pop('delays')
        jobs = row['jobs']
        row['average_amount'] = money(row['accrued'] / jobs) if jobs else None
        row['avg_delay_days'] = round(sum(delays) / len(delays), 1) if delays else None
        row['accrued'] = money(row['accrued'])
        row['received'] = money(row['received'])
        result.append(row)
    return result


EARNINGS_DIMENSIONS = {
    'agency': lambda job: (job.agency_id, job.agency.name) if job.agency_id else (None, job.client_name or 'Senza agenzia'),
    'client': lambda job: (job.end_client_id, job.end_client.name) if job.end_client_id else (None, 'Senza cliente finale'),
    'campaign': lambda job: (job.campaign_id, job.campaign.name) if job.campaign_id else (None, 'Senza campagna'),
}


def earnings_by(user, dimension):
    key_for = EARNINGS_DIMENSIONS[dimension]
    groups = defaultdict(lambda: {'jobs': 0, 'total': ZERO, 'received': ZERO, 'outstanding': ZERO})
    names = {}
    for job in _jobs_with_received(user):
        identifier, name = key_for(job)
        key = (identifier, name)
        names[key] = name
        group = groups[key]
        group['jobs'] += 1
        group['total'] += job.total or ZERO
        group['received'] += job.received
        group['outstanding'] += job.residual

    rows = [
        {
            'id': key[0],
            'name': names[key],
            'jobs': g['jobs'],
            'total': money(g['total']),
            'received': money(g['received']),
            'outstanding': money(g['outstanding']),
        }
        for key, g in groups.items()
    ]
    return sorted(rows, key=lambda row: Decimal(row['total']), reverse=True)
