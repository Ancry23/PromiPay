import os
import sqlite3
import tempfile
import time
from datetime import date, timedelta
from decimal import Decimal
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core import mail
from django.core.management import call_command
from django.core.management.base import CommandError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from .backups import BackupError, verify_backup
from .dates import add_months
from .models import (
    ActivityLog, Agency, Attachment, Campaign, Client, Expense, Invoice, Job, NotificationLog, Payment, SavedFilter,
)

User = get_user_model()


class AddMonthsTests(TestCase):
    def test_adds_calendar_months(self):
        self.assertEqual(add_months(date(2026, 4, 1), 2), date(2026, 6, 1))
        self.assertEqual(add_months(date(2026, 11, 15), 3), date(2027, 2, 15))

    def test_clamps_to_end_of_month(self):
        self.assertEqual(add_months(date(2026, 1, 31), 1), date(2026, 2, 28))
        self.assertEqual(add_months(date(2028, 1, 31), 1), date(2028, 2, 29))


class JobModelTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("mario", password="pw-Sicura-123")
        self.agency = Agency.objects.create(owner=self.user, name="Example Agency")

    def make_job(self, **kwargs):
        defaults = dict(
            owner=self.user,
            agency=self.agency,
            first_day=date(2026, 4, 1),
            work_days=3,
            daily_pay=Decimal("75.50"),
            payment_months=2,
        )
        defaults.update(kwargs)
        return Job.objects.create(**defaults)

    def test_save_calculates_total_and_due_date(self):
        job = self.make_job()
        self.assertEqual(job.total, Decimal("226.50"))
        self.assertEqual(job.due_date, date(2026, 6, 1))

    def test_settle_records_remaining_amount(self):
        job = self.make_job()
        Payment.objects.create(job=job, amount=Decimal("26.50"), date=date(2026, 5, 1))
        job.settle(on_date=date(2026, 6, 1))

        self.assertTrue(job.paid)
        self.assertEqual(job.paid_on, date(2026, 6, 1))
        self.assertEqual(job.payments.last().amount, Decimal("200.00"))

    def test_changing_total_reopens_settled_job(self):
        job = self.make_job()
        job.settle()
        job.work_days = 4
        job.save()
        job.sync_paid_status()
        self.assertFalse(job.paid)
        self.assertEqual(job.amount_due, Decimal("75.50"))

    def test_partial_payments_update_amounts_and_status(self):
        job = self.make_job()
        Payment.objects.create(job=job, amount=Decimal("100.00"), date=date(2026, 6, 5))
        job.sync_paid_status()
        self.assertFalse(job.paid)
        self.assertEqual(job.amount_due, Decimal("126.50"))

        Payment.objects.create(job=job, amount=Decimal("126.50"), date=date(2026, 6, 20))
        job.sync_paid_status()
        self.assertTrue(job.paid)
        self.assertEqual(job.paid_on, date(2026, 6, 20))
        self.assertEqual(job.amount_due, Decimal("0"))


class AuthApiTests(APITestCase):
    def setUp(self):
        cache.clear()  # reset throttling counters between tests

    def test_api_requires_authentication(self):
        self.assertEqual(self.client.get("/api/jobs/").status_code, 401)
        self.assertEqual(self.client.get("/api/agencies/").status_code, 401)

    def test_register_and_obtain_token(self):
        response = self.client.post(
            "/api/auth/register/",
            {"username": "lucia", "email": "lucia@example.com", "password": "pw-Sicura-123"},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertNotIn("password", response.data)

        token = self.client.post(
            "/api/auth/token/", {"username": "lucia", "password": "pw-Sicura-123"}, format="json"
        )
        self.assertEqual(token.status_code, 200)

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token.data['access']}")
        me = self.client.get("/api/auth/me/")
        self.assertEqual(me.data["username"], "lucia")

    def test_register_rejects_weak_password(self):
        response = self.client.post(
            "/api/auth/register/", {"username": "weak", "password": "123"}, format="json"
        )
        self.assertEqual(response.status_code, 400)


class AuthenticatedApiTestCase(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user("mario", password="pw-Sicura-123")
        self.other = User.objects.create_user("anna", password="pw-Sicura-123")
        self.agency = Agency.objects.create(owner=self.user, name="Agency One")
        self.client.force_authenticate(self.user)

    def job_payload(self, **kwargs):
        payload = {
            "agency_id": self.agency.id,
            "first_day": "2026-04-10",
            "work_days": 4,
            "daily_pay": "80.00",
            "contract_type": "fixed",
            "payment_months": 2,
            "paid": False,
        }
        payload.update(kwargs)
        return payload


class AgencyApiTests(AuthenticatedApiTestCase):
    def test_agency_crud(self):
        create_response = self.client.post("/api/agencies/", {"name": "Agency Two"}, format="json")
        self.assertEqual(create_response.status_code, 201)
        agency_id = create_response.data["id"]
        self.assertEqual(Agency.objects.get(id=agency_id).owner, self.user)

        update_response = self.client.put(
            f"/api/agencies/{agency_id}/", {"name": "Agency Two Updated"}, format="json"
        )
        self.assertEqual(update_response.status_code, 200)
        self.assertEqual(update_response.data["name"], "Agency Two Updated")

        delete_response = self.client.delete(f"/api/agencies/{agency_id}/")
        self.assertEqual(delete_response.status_code, 204)

    def test_agency_name_unique_per_owner_only(self):
        duplicate = self.client.post("/api/agencies/", {"name": "Agency One"}, format="json")
        self.assertEqual(duplicate.status_code, 400)

        self.client.force_authenticate(self.other)
        same_name = self.client.post("/api/agencies/", {"name": "Agency One"}, format="json")
        self.assertEqual(same_name.status_code, 201)

    def test_users_only_see_their_agencies(self):
        Agency.objects.create(owner=self.other, name="Other Agency")
        response = self.client.get("/api/agencies/")
        names = [a["name"] for a in response.data["results"]]
        self.assertEqual(names, ["Agency One"])


class JobApiTests(AuthenticatedApiTestCase):
    def test_job_crud(self):
        create_response = self.client.post("/api/jobs/", self.job_payload(), format="json")
        self.assertEqual(create_response.status_code, 201)
        job_id = create_response.data["id"]
        self.assertEqual(create_response.data["total"], "320.00")
        self.assertEqual(create_response.data["due_date"], "2026-06-10")
        self.assertEqual(Job.objects.get(id=job_id).owner, self.user)

        update_response = self.client.put(
            f"/api/jobs/{job_id}/",
            self.job_payload(work_days=5, contract_type="occasional", mark_paid=True),
            format="json",
        )
        self.assertEqual(update_response.status_code, 200)
        self.assertEqual(update_response.data["total"], "400.00")
        self.assertTrue(update_response.data["paid"])
        self.assertIsNotNone(update_response.data["paid_on"])
        self.assertEqual(Payment.objects.get(job_id=job_id).amount, Decimal("400.00"))

        # "paid" is derived from payments: writing it directly has no effect.
        ignored = self.client.patch(f"/api/jobs/{job_id}/", {"paid": False}, format="json")
        self.assertTrue(ignored.data["paid"])

        delete_response = self.client.delete(f"/api/jobs/{job_id}/")
        self.assertEqual(delete_response.status_code, 204)

    def test_cannot_use_another_users_agency(self):
        foreign = Agency.objects.create(owner=self.other, name="Foreign")
        response = self.client.post("/api/jobs/", self.job_payload(agency_id=foreign.id), format="json")
        self.assertEqual(response.status_code, 400)

    def test_cannot_access_another_users_job(self):
        foreign_agency = Agency.objects.create(owner=self.other, name="Foreign")
        foreign_job = Job.objects.create(
            owner=self.other, agency=foreign_agency, first_day=date(2026, 1, 1), work_days=1, daily_pay=10
        )
        self.assertEqual(self.client.get(f"/api/jobs/{foreign_job.id}/").status_code, 404)
        self.assertEqual(self.client.delete(f"/api/jobs/{foreign_job.id}/").status_code, 404)

    def test_rejects_invalid_values(self):
        response = self.client.post(
            "/api/jobs/", self.job_payload(work_days=0, daily_pay="-5", payment_months=0), format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("work_days", response.data)
        self.assertIn("daily_pay", response.data)
        self.assertIn("payment_months", response.data)

    def test_list_is_paginated(self):
        for day in range(1, 26):
            Job.objects.create(
                owner=self.user, agency=self.agency, first_day=date(2026, 1, day), work_days=1, daily_pay=10
            )
        response = self.client.get("/api/jobs/")
        self.assertEqual(response.data["count"], 25)
        self.assertEqual(len(response.data["results"]), 20)
        self.assertIsNotNone(response.data["next"])

        response = self.client.get("/api/jobs/?page_size=100")
        self.assertEqual(len(response.data["results"]), 25)


class JobStatusAndSummaryTests(AuthenticatedApiTestCase):
    def setUp(self):
        super().setUp()
        today = timezone.localdate()

        def job(first_day, paid=False, months=1, daily_pay="100.00"):
            # payment_months=1 => due date one calendar month after first_day
            created = Job.objects.create(
                owner=self.user, agency=self.agency, first_day=first_day, work_days=1,
                daily_pay=Decimal(daily_pay), payment_months=months,
            )
            if paid:
                created.settle()
            return created

        self.overdue = job(add_months(today, -1) - timedelta(days=3))
        self.due_soon = job(add_months(today + timedelta(days=3), -1))
        self.future = job(today + timedelta(days=10))
        self.paid = job(today - timedelta(days=60), paid=True, daily_pay="50.00")
        Payment.objects.create(job=self.future, amount=Decimal("30.00"))

        # A job owned by somebody else must never be counted.
        other_agency = Agency.objects.create(owner=self.other, name="Other")
        Job.objects.create(owner=self.other, agency=other_agency, first_day=today, work_days=1, daily_pay=999)

    def ids(self, query):
        return {j["id"] for j in self.client.get(f"/api/jobs/?{query}").data["results"]}

    def test_status_filters(self):
        self.assertEqual(self.ids("status=paid"), {self.paid.id})
        self.assertEqual(self.ids("status=open"), {self.overdue.id, self.due_soon.id, self.future.id})
        self.assertEqual(self.ids("status=overdue"), {self.overdue.id})
        self.assertIn(self.due_soon.id, self.ids("status=due_soon"))
        self.assertNotIn(self.future.id, self.ids("status=due_soon"))

    def test_summary(self):
        data = self.client.get("/api/jobs/summary/").data
        self.assertEqual(data["total_jobs"], 4)
        self.assertEqual(data["total_agencies"], 1)
        self.assertEqual(data["open_count"], 3)
        self.assertEqual(data["overdue_count"], 1)
        self.assertEqual(Decimal(data["total_paid"]), Decimal("80.00"))  # 50 paid + 30 partial
        self.assertEqual(Decimal(data["total_open"]), Decimal("270.00"))  # 300 open - 30 partial

    def test_export_csv(self):
        response = self.client.get("/api/jobs/export/?status=paid")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        rows = response.content.decode("utf-8-sig").strip().splitlines()
        self.assertEqual(len(rows), 2)
        self.assertTrue(rows[0].startswith("Committente;"))
        self.assertIn("50,00", rows[1])


class PaymentApiTests(AuthenticatedApiTestCase):
    def setUp(self):
        super().setUp()
        self.job = Job.objects.create(
            owner=self.user, agency=self.agency, first_day=date(2026, 4, 1), work_days=2, daily_pay=100
        )

    def test_payments_mark_job_paid_and_revert_on_delete(self):
        first = self.client.post(
            "/api/payments/", {"job": self.job.id, "amount": "120.00", "date": "2026-05-01"}, format="json"
        )
        self.assertEqual(first.status_code, 201)
        job = self.client.get(f"/api/jobs/{self.job.id}/").data
        self.assertFalse(job["paid"])
        self.assertEqual(job["amount_paid"], "120.00")
        self.assertEqual(job["amount_due"], "80.00")

        second = self.client.post(
            "/api/payments/", {"job": self.job.id, "amount": "80.00", "date": "2026-05-10"}, format="json"
        )
        job = self.client.get(f"/api/jobs/{self.job.id}/").data
        self.assertTrue(job["paid"])
        self.assertEqual(job["paid_on"], "2026-05-10")
        self.assertEqual(len(job["payments"]), 2)

        self.client.delete(f"/api/payments/{second.data['id']}/")
        job = self.client.get(f"/api/jobs/{self.job.id}/").data
        self.assertFalse(job["paid"])
        self.assertIsNone(job["paid_on"])

    def test_rejects_non_positive_amount_and_foreign_job(self):
        response = self.client.post("/api/payments/", {"job": self.job.id, "amount": "0"}, format="json")
        self.assertEqual(response.status_code, 400)

        foreign_agency = Agency.objects.create(owner=self.other, name="Foreign")
        foreign_job = Job.objects.create(
            owner=self.other, agency=foreign_agency, first_day=date(2026, 1, 1), work_days=1, daily_pay=10
        )
        response = self.client.post("/api/payments/", {"job": foreign_job.id, "amount": "5"}, format="json")
        self.assertEqual(response.status_code, 400)


class CommandTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("mario", email="mario@example.com", password="pw-Sicura-123")

    def test_assign_owner_claims_orphan_records(self):
        agency = Agency.objects.create(name="Legacy")
        Job.objects.create(agency=agency, first_day=date(2026, 1, 1), work_days=1, daily_pay=10)

        call_command("assign_owner", "mario", stdout=StringIO())

        self.assertEqual(Agency.objects.filter(owner=self.user).count(), 1)
        self.assertEqual(Job.objects.filter(owner=self.user).count(), 1)

    def test_seed_demo_data_is_idempotent(self):
        call_command("seed_demo_data", "--user", "mario", stdout=StringIO())
        call_command("seed_demo_data", "--user", "mario", stdout=StringIO())
        self.assertEqual(Job.objects.filter(owner=self.user).count(), 7)

    def test_send_payment_reminders(self):
        agency = Agency.objects.create(owner=self.user, name="Late Payer")
        today = timezone.localdate()
        overdue = Job.objects.create(
            owner=self.user, agency=agency, first_day=add_months(today, -2), work_days=1, daily_pay=10,
            payment_months=1,
        )
        soon = Job.objects.create(
            owner=self.user, client_name="Soon Payer", expected_amount=50, due_date=today + timedelta(days=3)
        )
        Job.objects.create(owner=self.user, agency=agency, first_day=today, work_days=1, daily_pay=10, payment_months=3)
        Job.objects.create(owner=self.user, client_name="No Due Date", expected_amount=99)

        call_command("send_payment_reminders", stdout=StringIO())

        self.assertEqual(len(mail.outbox), 2)
        by_subject = {m.subject: m.body for m in mail.outbox}
        self.assertIn("Late Payer", by_subject["PromiPay: 1 pagamenti in ritardo"])
        self.assertIn("Soon Payer", by_subject["PromiPay: 1 pagamenti in scadenza"])
        self.assertNotIn("No Due Date", "".join(by_subject.values()))

        logs = NotificationLog.objects.filter(user=self.user)
        self.assertEqual(logs.count(), 2)
        self.assertEqual(list(logs.get(category="overdue").jobs.all()), [overdue])
        self.assertEqual(list(logs.get(category="upcoming").jobs.all()), [soon])

        # Running again the same day sends nothing: no duplicates.
        call_command("send_payment_reminders", stdout=StringIO())
        self.assertEqual(len(mail.outbox), 2)

        # Overdue reminders are repeated once the repeat interval has passed.
        logs.filter(category="overdue").update(sent_at=timezone.now() - timedelta(days=8))
        call_command("send_payment_reminders", stdout=StringIO())
        self.assertEqual(len(mail.outbox), 3)

    def test_reminder_preferences_are_respected(self):
        today = timezone.localdate()
        Job.objects.create(owner=self.user, client_name="A", expected_amount=10, due_date=today - timedelta(days=5))
        Job.objects.create(owner=self.user, client_name="B", expected_amount=10, due_date=today + timedelta(days=10))
        prefs = self.user.reminder_settings

        prefs.notify_overdue = False
        prefs.days_before = 14
        prefs.save()
        call_command("send_payment_reminders", stdout=StringIO())
        self.assertEqual([m.subject for m in mail.outbox], ["PromiPay: 1 pagamenti in scadenza"])

        prefs.enabled = False
        prefs.notify_overdue = True
        prefs.save()
        call_command("send_payment_reminders", stdout=StringIO())
        self.assertEqual(len(mail.outbox), 1)

    def test_dry_run_sends_and_logs_nothing(self):
        Job.objects.create(
            owner=self.user, client_name="A", expected_amount=10, due_date=timezone.localdate() - timedelta(days=1)
        )
        out = StringIO()
        call_command("send_payment_reminders", "--dry-run", stdout=out)
        self.assertIn("in ritardo", out.getvalue())
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(NotificationLog.objects.count(), 0)

class AccountSecurityTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user("mario", email="mario@example.com", password="pw-Sicura-123")

    def login(self, password="pw-Sicura-123"):
        return self.client.post("/api/auth/token/", {"username": "mario", "password": password}, format="json")

    def test_logout_blacklists_refresh_token(self):
        tokens = self.login().data
        response = self.client.post("/api/auth/logout/", {"refresh": tokens["refresh"]}, format="json")
        self.assertEqual(response.status_code, 200)

        refresh = self.client.post("/api/auth/token/refresh/", {"refresh": tokens["refresh"]}, format="json")
        self.assertEqual(refresh.status_code, 401)

    def test_refresh_rotates_tokens(self):
        tokens = self.login().data
        first = self.client.post("/api/auth/token/refresh/", {"refresh": tokens["refresh"]}, format="json")
        self.assertIn("refresh", first.data)
        reused = self.client.post("/api/auth/token/refresh/", {"refresh": tokens["refresh"]}, format="json")
        self.assertEqual(reused.status_code, 401)

    def test_login_is_throttled(self):
        statuses = [self.login(password="sbagliata").status_code for _ in range(11)]
        self.assertEqual(statuses[-1], 429)

    def test_change_password(self):
        tokens = self.login().data
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")

        wrong = self.client.post(
            "/api/auth/password/change/",
            {"old_password": "nope", "new_password": "Nuova-pw-456"},
            format="json",
        )
        self.assertEqual(wrong.status_code, 400)

        response = self.client.post(
            "/api/auth/password/change/",
            {"old_password": "pw-Sicura-123", "new_password": "Nuova-pw-456"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("access", response.data)
        self.client.credentials()
        self.assertEqual(self.login("Nuova-pw-456").status_code, 200)
        # Old refresh tokens are revoked.
        old = self.client.post("/api/auth/token/refresh/", {"refresh": tokens["refresh"]}, format="json")
        self.assertEqual(old.status_code, 401)

    def test_password_reset_flow(self):
        unknown = self.client.post("/api/auth/password/reset/", {"email": "nessuno@example.com"}, format="json")
        self.assertEqual(unknown.status_code, 200)
        self.assertEqual(len(mail.outbox), 0)

        self.client.post("/api/auth/password/reset/", {"email": "MARIO@example.com"}, format="json")
        self.assertEqual(len(mail.outbox), 1)
        link = next(line for line in mail.outbox[0].body.splitlines() if "reset-password" in line)
        query = dict(part.split("=", 1) for part in link.split("?", 1)[1].split("&"))

        bad = self.client.post(
            "/api/auth/password/reset/confirm/",
            {"uid": query["uid"], "token": "token-falso", "new_password": "Nuova-pw-456"},
            format="json",
        )
        self.assertEqual(bad.status_code, 400)

        ok = self.client.post(
            "/api/auth/password/reset/confirm/",
            {"uid": query["uid"], "token": query["token"], "new_password": "Nuova-pw-456"},
            format="json",
        )
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(self.login("Nuova-pw-456").status_code, 200)

        reused = self.client.post(
            "/api/auth/password/reset/confirm/",
            {"uid": query["uid"], "token": query["token"], "new_password": "Altra-pw-789"},
            format="json",
        )
        self.assertEqual(reused.status_code, 400)

    def test_update_email(self):
        self.client.force_authenticate(self.user)
        response = self.client.patch("/api/auth/me/", {"email": "nuova@example.com", "username": "hack"}, format="json")
        self.assertEqual(response.data["email"], "nuova@example.com")
        self.assertEqual(response.data["username"], "mario")


class ExpenseApiTests(AuthenticatedApiTestCase):
    def setUp(self):
        super().setUp()
        self.job = Job.objects.create(
            owner=self.user, agency=self.agency, first_day=date(2026, 4, 1), work_days=1, daily_pay=100
        )

    def test_expenses_totals_on_job(self):
        self.client.post(
            "/api/expenses/",
            {"job": self.job.id, "category": "travel", "amount": "25.00", "reimbursable": True},
            format="json",
        )
        self.client.post(
            "/api/expenses/",
            {"job": self.job.id, "category": "meal", "amount": "10.00", "reimbursable": False, "reimbursed": True},
            format="json",
        )
        job = self.client.get(f"/api/jobs/{self.job.id}/").data
        self.assertEqual(job["expenses_total"], "35.00")
        self.assertEqual(job["expenses_to_reimburse"], "25.00")
        # Non-reimbursable expenses can never be "reimbursed".
        self.assertFalse(Expense.objects.get(category="meal").reimbursed)

    def test_cannot_add_expense_to_foreign_job(self):
        foreign_agency = Agency.objects.create(owner=self.other, name="Foreign")
        foreign_job = Job.objects.create(
            owner=self.other, agency=foreign_agency, first_day=date(2026, 1, 1), work_days=1, daily_pay=10
        )
        response = self.client.post("/api/expenses/", {"job": foreign_job.id, "amount": "5"}, format="json")
        self.assertEqual(response.status_code, 400)


@override_settings(MEDIA_ROOT=tempfile.mkdtemp(prefix="promipay-test-media-"))
class AttachmentApiTests(AuthenticatedApiTestCase):
    def setUp(self):
        super().setUp()
        self.job = Job.objects.create(
            owner=self.user, agency=self.agency, first_day=date(2026, 4, 1), work_days=1, daily_pay=100
        )

    def upload(self, name="contratto.pdf", content=b"%PDF-1.4 test", job=None):
        return self.client.post(
            "/api/attachments/",
            {"job": (job or self.job).id, "file": SimpleUploadedFile(name, content)},
            format="multipart",
        )

    def test_upload_download_delete(self):
        response = self.upload()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["name"], "contratto.pdf")
        attachment = Attachment.objects.get()
        path = attachment.file.path

        download = self.client.get(f"/api/attachments/{attachment.id}/download/")
        self.assertEqual(download.status_code, 200)
        self.assertEqual(b"".join(download.streaming_content), b"%PDF-1.4 test")

        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(f"/api/attachments/{attachment.id}/download/").status_code, 404)

        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.delete(f"/api/attachments/{attachment.id}/").status_code, 204)
        self.assertFalse(os.path.exists(path))

    def test_deleting_job_removes_files(self):
        self.upload()
        path = Attachment.objects.get().file.path
        self.client.delete(f"/api/jobs/{self.job.id}/")
        self.assertFalse(os.path.exists(path))

    def test_rejects_bad_extension_and_large_files(self):
        self.assertEqual(self.upload(name="virus.exe").status_code, 400)
        with self.settings(MAX_ATTACHMENT_SIZE=10):
            self.assertEqual(self.upload(content=b"x" * 11).status_code, 400)


class FiscalAndStatsTests(AuthenticatedApiTestCase):
    def setUp(self):
        super().setUp()
        self.late_agency = Agency.objects.create(owner=self.user, name="Late Agency")

        occasional = Job.objects.create(
            owner=self.user, agency=self.agency, first_day=date(2026, 1, 10), work_days=10,
            daily_pay=Decimal("100.00"), contract_type="occasional", payment_months=1,
        )  # due 2026-02-10
        Payment.objects.create(job=occasional, amount=Decimal("1000.00"), date=date(2026, 2, 5))
        occasional.sync_paid_status()

        fixed = Job.objects.create(
            owner=self.user, agency=self.late_agency, first_day=date(2026, 3, 1), work_days=5,
            daily_pay=Decimal("80.00"), contract_type="fixed", payment_months=1,
        )  # due 2026-04-01
        Payment.objects.create(job=fixed, amount=Decimal("400.00"), date=date(2026, 4, 21))
        fixed.sync_paid_status()

        Job.objects.create(
            owner=self.user, agency=self.agency, first_day=date(2025, 12, 1), work_days=1, daily_pay=Decimal("50.00")
        )
        Expense.objects.create(job=fixed, date=date(2026, 3, 1), amount=Decimal("20.00"), reimbursable=True)

    def test_fiscal_summary(self):
        data = self.client.get("/api/jobs/fiscal/?year=2026").data
        self.assertEqual(data["totals"]["gross"], "1400.00")
        self.assertEqual(data["totals"]["received"], "1400.00")
        self.assertEqual(data["totals"]["withholding_estimate"], "200.00")  # 20% of 1000 occasional
        self.assertEqual(data["totals"]["net_estimate"], "1200.00")
        self.assertEqual(data["totals"]["expenses_to_reimburse"], "20.00")
        self.assertEqual(data["occasional"]["received"], "1000.00")
        self.assertEqual(data["occasional"]["remaining"], "4000.00")
        self.assertFalse(data["occasional"]["over_threshold"])
        self.assertEqual(data["by_month"][0]["gross"], "1000.00")
        self.assertEqual(data["by_month"][1]["received"], "1000.00")
        self.assertIn(2025, data["years_available"])
        self.assertEqual(self.client.get("/api/jobs/fiscal/?year=abc").status_code, 400)

    def test_agency_stats(self):
        rows = {r["name"]: r for r in self.client.get("/api/agencies/stats/").data}
        self.assertEqual(rows["Agency One"]["on_time_percent"], 100)
        self.assertEqual(rows["Agency One"]["avg_delay_days"], -5.0)
        self.assertEqual(rows["Agency One"]["open_jobs"], 1)
        self.assertEqual(rows["Late Agency"]["avg_delay_days"], 20.0)
        self.assertEqual(rows["Late Agency"]["on_time_percent"], 0)

    def test_calendar_filters(self):
        response = self.client.get("/api/jobs/?first_from=2026-01-01&first_to=2026-03-31")
        self.assertEqual(response.data["count"], 2)


class BackupCommandTests(TransactionTestCase):
    # Not a TestCase: SQLite cannot back up a database while the test's own transaction is open.
    def test_backup_creates_file_and_rotates(self):
        target = tempfile.mkdtemp(prefix="promipay-test-backup-")
        for _ in range(3):
            call_command("backup_db", "--dir", target, "--keep", "2", stdout=StringIO())
            time.sleep(1.1)  # file names have one-second resolution
        files = sorted(os.listdir(target))
        self.assertEqual(len(files), 2)
        self.assertTrue(all(f.startswith("promipay_") for f in files))

    def test_verify_backup_restore_test(self):
        user = User.objects.create_user("mario", password="pw-Sicura-123")
        Job.objects.create(owner=user, client_name="X", expected_amount=10)
        target = tempfile.mkdtemp(prefix="promipay-test-backup-")
        out = StringIO()
        call_command("backup_db", "--dir", target, stdout=out)
        self.assertIn("Ripristino verificato (1 lavori", out.getvalue())

        good = os.path.join(target, os.listdir(target)[0])
        self.assertEqual(verify_backup(good)["jobs_job"], 1)

        corrupt = os.path.join(target, "promipay_corrotto.sqlite3")
        with open(corrupt, "wb") as handle:
            handle.write(b"questo non e un database")
        with self.assertRaises(BackupError):
            verify_backup(corrupt)

        empty = os.path.join(target, "promipay_vuoto.sqlite3")
        sqlite3.connect(empty).close()
        with self.assertRaises(BackupError):
            verify_backup(empty)
        with self.assertRaises(CommandError):
            call_command("verify_backup", corrupt, stdout=StringIO())

    def test_check_health(self):
        out = StringIO()
        call_command("check_health", stdout=out)
        self.assertIn("Tutto ok", out.getvalue())

        with self.settings(BACKUP_MAX_AGE_HOURS=24, BACKUP_DIR=tempfile.mkdtemp(), ADMINS=[("Ops", "ops@example.com")]):
            with self.assertRaises(CommandError):
                call_command("check_health", "--notify", stdout=StringIO())
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Nessun backup", mail.outbox[0].body)


class FlexibleJobTests(AuthenticatedApiTestCase):
    def test_quick_job_needs_only_payer_and_amount(self):
        response = self.client.post(
            "/api/jobs/", {"client_name": "Bar Centrale", "expected_amount": "150.00", "notes": "serata"}, format="json"
        )
        self.assertEqual(response.status_code, 201)
        data = response.data
        self.assertEqual(data["payer_name"], "Bar Centrale")
        self.assertIsNone(data["agency"])
        self.assertEqual(data["total"], "150.00")
        self.assertIsNone(data["due_date"])
        self.assertIsNone(data["first_day"])
        self.assertEqual(data["contract_type"], "unspecified")
        self.assertEqual(data["amount_type"], "unspecified")
        self.assertEqual(data["notes"], "serata")
        self.assertFalse(data["paid"])

    def test_completely_empty_job_is_allowed_and_never_paid(self):
        response = self.client.post("/api/jobs/", {}, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["payer_name"], "Senza committente")
        self.assertEqual(response.data["total"], "0.00")
        self.assertFalse(response.data["paid"])

    def test_quick_job_marked_paid(self):
        response = self.client.post(
            "/api/jobs/", {"client_name": "X", "expected_amount": "80", "mark_paid": True}, format="json"
        )
        self.assertTrue(response.data["paid"])
        self.assertEqual(response.data["payments"][0]["kind"], "balance")

    def test_expected_amount_wins_over_days_and_rate(self):
        response = self.client.post(
            "/api/jobs/",
            {"agency_id": self.agency.id, "expected_amount": "250", "amount_type": "net", "work_days": 3,
             "daily_pay": "100", "gross_amount": "300", "withholding_amount": "50"},
            format="json",
        )
        self.assertEqual(response.data["total"], "250.00")
        self.assertEqual(response.data["amount_type"], "net")

    def test_due_date_can_be_added_changed_and_removed_later(self):
        job_id = self.client.post("/api/jobs/", {"client_name": "X", "expected_amount": "10"}, format="json").data["id"]

        added = self.client.patch(f"/api/jobs/{job_id}/", {"due_date": "2026-12-01"}, format="json")
        self.assertEqual(added.data["due_date"], "2026-12-01")

        # "N months after the work date" takes over when both pieces are present...
        computed = self.client.patch(
            f"/api/jobs/{job_id}/", {"first_day": "2026-01-15", "payment_months": 2}, format="json"
        )
        self.assertEqual(computed.data["due_date"], "2026-03-15")

        # ...and a date typed by hand switches the rule off again.
        manual = self.client.patch(f"/api/jobs/{job_id}/", {"due_date": "2026-05-05"}, format="json")
        self.assertEqual(manual.data["due_date"], "2026-05-05")
        self.assertIsNone(manual.data["payment_months"])

        removed = self.client.patch(f"/api/jobs/{job_id}/", {"due_date": None}, format="json")
        self.assertIsNone(removed.data["due_date"])

    def test_cannot_link_foreign_client_or_campaign(self):
        foreign_client = Client.objects.create(owner=self.other, name="Foreign")
        foreign_campaign = Campaign.objects.create(owner=self.other, name="Foreign")
        response = self.client.post(
            "/api/jobs/", {"end_client_id": foreign_client.id, "campaign_id": foreign_campaign.id}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("end_client_id", response.data)
        self.assertIn("campaign_id", response.data)


class JobFilterTests(AuthenticatedApiTestCase):
    def setUp(self):
        super().setUp()
        today = timezone.localdate()
        self.with_agency = Job.objects.create(
            owner=self.user, agency=self.agency, first_day=date(2026, 3, 1), work_days=2, daily_pay=100,
            contract_type="occasional", due_date=today + timedelta(days=40),
        )
        self.manual = Job.objects.create(owner=self.user, client_name="Pizzeria Roma", expected_amount=50)
        self.partial = Job.objects.create(
            owner=self.user, client_name="Hotel Sole", expected_amount=1000, contract_type="fixed",
            due_date=today - timedelta(days=2), first_day=date(2026, 6, 10),
        )
        Payment.objects.create(job=self.partial, amount=300, kind="advance")

    def ids(self, query):
        return {j["id"] for j in self.client.get(f"/api/jobs/?{query}").data["results"]}

    def test_partial_status(self):
        self.assertEqual(self.ids("status=partial"), {self.partial.id})
        job = self.client.get(f"/api/jobs/{self.partial.id}/").data
        self.assertEqual(job["amount_paid"], "300.00")
        self.assertEqual(job["amount_due"], "700.00")

    def test_due_date_presence(self):
        self.assertEqual(self.ids("has_due_date=false"), {self.manual.id})
        self.assertEqual(self.ids("has_due_date=true"), {self.with_agency.id, self.partial.id})

    def test_payer_contract_amount_and_periods(self):
        self.assertEqual(self.ids("payer=roma"), {self.manual.id})
        self.assertEqual(self.ids("payer=agency"), {self.with_agency.id})
        self.assertEqual(self.ids("contract_type=unspecified"), {self.manual.id})
        self.assertEqual(self.ids("amount_min=100&amount_max=500"), {self.with_agency.id})
        self.assertEqual(self.ids("first_from=2026-06-01&first_to=2026-06-30"), {self.partial.id})
        self.assertEqual(self.ids("search=sole"), {self.partial.id})

    def test_undated_jobs_are_listed_last(self):
        ordered = [j["id"] for j in self.client.get("/api/jobs/").data["results"]]
        self.assertEqual(ordered, [self.partial.id, self.with_agency.id, self.manual.id])


class SavedFilterTests(AuthenticatedApiTestCase):
    def test_new_users_get_suggested_views(self):
        names = {f["name"] for f in self.client.get("/api/saved-filters/").data}
        self.assertEqual(names, {"Pagamenti urgenti", "Occasionali da incassare", "Lavori senza scadenza"})

    def test_create_and_single_default(self):
        first = self.client.post(
            "/api/saved-filters/",
            {"name": "Grandi importi", "params": {"amount_min": 500, "status": ""}, "is_default": True},
            format="json",
        )
        self.assertEqual(first.status_code, 201)
        self.assertEqual(first.data["params"], {"amount_min": "500"})

        urgent = SavedFilter.objects.get(owner=self.user, name="Pagamenti urgenti")
        self.client.patch(f"/api/saved-filters/{urgent.id}/", {"is_default": True}, format="json")
        defaults = SavedFilter.objects.filter(owner=self.user, is_default=True)
        self.assertEqual([f.name for f in defaults], ["Pagamenti urgenti"])

    def test_rejects_unknown_keys_and_duplicates(self):
        bad = self.client.post("/api/saved-filters/", {"name": "X", "params": {"hack": 1}}, format="json")
        self.assertEqual(bad.status_code, 400)
        dup = self.client.post("/api/saved-filters/", {"name": "Pagamenti urgenti", "params": {}}, format="json")
        self.assertEqual(dup.status_code, 400)

    def test_filters_are_private(self):
        self.client.force_authenticate(self.other)
        mine = SavedFilter.objects.filter(owner=self.user).first()
        self.assertEqual(self.client.delete(f"/api/saved-filters/{mine.id}/").status_code, 404)


class DashboardAnalyticsTests(AuthenticatedApiTestCase):
    def setUp(self):
        super().setUp()
        today = timezone.localdate()
        self.today = today

        def job(amount, contract, due, **extra):
            return Job.objects.create(
                owner=self.user, client_name="C", expected_amount=amount, contract_type=contract, due_date=due, **extra
            )

        self.this_month = job(100, "occasional", today)
        self.next_month = job(400, "fixed", add_months(today, 1))
        Payment.objects.create(job=self.next_month, amount=150, kind="advance")  # 250 left
        self.far = job(900, "other", add_months(today, 14))
        self.overdue = job(60, "unspecified", today - timedelta(days=40))
        self.unscheduled = job(70, "unspecified", None)
        paid = job(500, "occasional", today - timedelta(days=10))
        paid.settle(on_date=today - timedelta(days=4))

        other_job = Job.objects.create(owner=self.other, client_name="Z", expected_amount=9999, due_date=today)
        self.assertIsNotNone(other_job.pk)

    def test_forecast_buckets(self):
        data = self.client.get("/api/jobs/forecast/").data
        self.assertEqual(data["months"], 6)
        self.assertEqual(len(data["buckets"]), 6)
        self.assertEqual(data["buckets"][0]["by_contract"]["occasional"], "100.00")

        next_key = f"{self.next_month.due_date.year}-{self.next_month.due_date.month:02d}"
        bucket = next(b for b in data["buckets"] if b["month"] == next_key)
        # Advances already received are subtracted: 400 - 150.
        self.assertEqual(bucket["by_contract"]["fixed"], "250.00")

        self.assertEqual(data["overdue_total"], "60.00")
        self.assertEqual(data["unscheduled_total"], "70.00")
        self.assertEqual(data["unscheduled_count"], 1)
        self.assertEqual(data["beyond_total"], "900.00")
        # Unscheduled, overdue and paid jobs never end up in the chart.
        self.assertEqual(Decimal(data["scheduled_total"]), Decimal("350.00"))

    def test_forecast_twelve_months_and_validation(self):
        data = self.client.get("/api/jobs/forecast/?months=12").data
        self.assertEqual(len(data["buckets"]), 12)
        self.assertEqual(data["beyond_total"], "900.00")
        self.assertEqual(self.client.get("/api/jobs/forecast/?months=7").status_code, 400)

    def test_summary(self):
        data = self.client.get("/api/jobs/summary/").data
        self.assertEqual(data["expected_total"], "2030.00")
        self.assertEqual(data["received_total"], "650.00")
        self.assertEqual(data["outstanding_total"], "1380.00")
        self.assertEqual(data["overdue_count"], 1)
        self.assertEqual(data["overdue_amount"], "60.00")
        self.assertEqual(data["expected_7_days"], "100.00")
        self.assertEqual(Decimal(data["expected_90_days"]), Decimal("350.00"))
        self.assertEqual(data["unscheduled_count"], 1)
        self.assertEqual(data["unscheduled_amount"], "70.00")
        self.assertEqual(data["no_contract_count"], 2)

    def test_contract_history(self):
        rows = {r["contract_type"]: r for r in self.client.get("/api/jobs/contract-stats/").data}
        self.assertEqual(rows["occasional"]["jobs"], 2)
        self.assertEqual(rows["occasional"]["accrued"], "600.00")
        self.assertEqual(rows["occasional"]["received"], "500.00")
        self.assertEqual(rows["occasional"]["average_amount"], "300.00")
        self.assertEqual(rows["occasional"]["avg_delay_days"], 6.0)
        self.assertEqual(rows["fixed"]["received"], "150.00")
        self.assertIsNone(rows["fixed"]["avg_delay_days"])
        self.assertEqual(set(rows), {"fixed", "occasional", "other", "unspecified"})


class ClientCampaignTests(AuthenticatedApiTestCase):
    def test_crud_and_earnings_breakdown(self):
        client_id = self.client.post(
            "/api/clients/", {"name": "Brand X", "contact_name": "Lucia", "contact_email": "l@example.com"}, format="json"
        ).data["id"]
        campaign = self.client.post(
            "/api/campaigns/",
            {"name": "Tour Estate", "client": client_id, "agency": self.agency.id, "location": "Rimini"},
            format="json",
        )
        self.assertEqual(campaign.status_code, 201)
        self.assertEqual(campaign.data["client_name"], "Brand X")

        self.client.post(
            "/api/jobs/",
            {"agency_id": self.agency.id, "end_client_id": client_id, "campaign_id": campaign.data["id"],
             "expected_amount": "300", "location": "Rimini", "mark_paid": True},
            format="json",
        )
        self.client.post("/api/jobs/", {"client_name": "Privato", "expected_amount": "100"}, format="json")

        by_client = self.client.get("/api/jobs/earnings/?by=client").data
        self.assertEqual(by_client[0], {
            "id": client_id, "name": "Brand X", "jobs": 1, "total": "300.00", "received": "300.00", "outstanding": "0.00",
        })
        self.assertEqual(by_client[1]["name"], "Senza cliente finale")

        by_campaign = {r["name"]: r for r in self.client.get("/api/jobs/earnings/?by=campaign").data}
        self.assertEqual(by_campaign["Tour Estate"]["total"], "300.00")
        by_agency = {r["name"]: r for r in self.client.get("/api/jobs/earnings/?by=agency").data}
        self.assertEqual(by_agency["Privato"]["outstanding"], "100.00")
        self.assertEqual(self.client.get("/api/jobs/earnings/?by=boh").status_code, 400)

    def test_deleting_client_keeps_jobs(self):
        client = Client.objects.create(owner=self.user, name="Brand X")
        job = Job.objects.create(owner=self.user, end_client=client, expected_amount=10)
        self.client.delete(f"/api/clients/{client.id}/")
        job.refresh_from_db()
        self.assertIsNone(job.end_client)

    def test_campaign_rejects_foreign_client(self):
        foreign = Client.objects.create(owner=self.other, name="Foreign")
        response = self.client.post("/api/campaigns/", {"name": "C", "client": foreign.id}, format="json")
        self.assertEqual(response.status_code, 400)


@override_settings(MEDIA_ROOT=tempfile.mkdtemp(prefix="promipay-test-media-"))
class InvoiceApiTests(AuthenticatedApiTestCase):
    def setUp(self):
        super().setUp()
        self.job_a = Job.objects.create(owner=self.user, client_name="A", expected_amount=100)
        self.job_b = Job.objects.create(owner=self.user, client_name="B", expected_amount=200)

    def test_invoice_lifecycle_with_multiple_jobs(self):
        created = self.client.post(
            "/api/invoices/",
            {"number": "2026/001", "status": "issued", "issue_date": "2026-03-01", "due_date": "2026-03-31",
             "amount": "300.00", "jobs": [self.job_a.id, self.job_b.id]},
            format="json",
        )
        self.assertEqual(created.status_code, 201)
        invoice_id = created.data["id"]
        self.assertEqual({j["payer_name"] for j in created.data["jobs_detail"]}, {"A", "B"})
        self.assertTrue(created.data["is_overdue"])  # issued, due date in the past
        self.assertFalse(created.data["has_file"])

        job = self.client.get(f"/api/jobs/{self.job_a.id}/").data
        self.assertEqual(job["invoices"][0]["number"], "2026/001")

        upload = self.client.post(
            f"/api/invoices/{invoice_id}/file/",
            {"file": SimpleUploadedFile("fattura.pdf", b"%PDF-1.4 fattura")},
            format="multipart",
        )
        self.assertEqual(upload.status_code, 200)
        self.assertTrue(upload.data["has_file"])
        path = Invoice.objects.get(id=invoice_id).file.path

        download = self.client.get(f"/api/invoices/{invoice_id}/download/")
        self.assertEqual(b"".join(download.streaming_content), b"%PDF-1.4 fattura")

        paid = self.client.patch(f"/api/invoices/{invoice_id}/", {"status": "paid"}, format="json")
        self.assertFalse(paid.data["is_overdue"])

        self.client.delete(f"/api/invoices/{invoice_id}/")
        self.assertFalse(os.path.exists(path))

    def test_invoice_is_optional_and_minimal(self):
        response = self.client.post("/api/invoices/", {"kind": "receipt"}, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["status"], "draft")
        self.assertEqual(response.data["jobs"], [])

    def test_failed_file_replacement_preserves_old_file(self):
        invoice = Invoice.objects.create(owner=self.user)
        url = f"/api/invoices/{invoice.id}/file/"
        download_url = f"/api/invoices/{invoice.id}/download/"
        old_upload = SimpleUploadedFile("original.pdf", b"%PDF-1.4 original")
        self.assertEqual(self.client.post(url, {"file": old_upload}, format="multipart").status_code, 200)
        invoice.refresh_from_db()
        old_path = invoice.file.path

        invalid = SimpleUploadedFile("invalid.txt", b"invalid")
        self.assertEqual(self.client.post(url, {"file": invalid}, format="multipart").status_code, 400)
        self.assertEqual(b"".join(self.client.get(download_url).streaming_content), b"%PDF-1.4 original")

        replacement = SimpleUploadedFile("replacement.pdf", b"%PDF-1.4 replacement")
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.client.post(url, {"file": replacement}, format="multipart").status_code, 200)
        self.assertFalse(os.path.exists(old_path))
        self.assertEqual(b"".join(self.client.get(download_url).streaming_content), b"%PDF-1.4 replacement")
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.client.delete(url).status_code, 200)
        self.assertEqual(self.client.get(download_url).status_code, 404)

    def test_rejects_foreign_jobs_bad_files_and_foreign_access(self):
        foreign_job = Job.objects.create(owner=self.other, client_name="Z", expected_amount=1)
        self.assertEqual(self.client.post("/api/invoices/", {"jobs": [foreign_job.id]}, format="json").status_code, 400)

        invoice = Invoice.objects.create(owner=self.user, number="1")
        bad = self.client.post(
            f"/api/invoices/{invoice.id}/file/", {"file": SimpleUploadedFile("x.exe", b"x")}, format="multipart"
        )
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(self.client.get(f"/api/invoices/{invoice.id}/download/").status_code, 404)

        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(f"/api/invoices/{invoice.id}/").status_code, 404)


class ActivityLogTests(AuthenticatedApiTestCase):
    def summaries(self, query=""):
        return [row["summary"] for row in self.client.get(f"/api/activity/{query}").data["results"]]

    def test_changes_are_recorded(self):
        job_id = self.client.post("/api/jobs/", {"client_name": "Bar", "expected_amount": "100"}, format="json").data["id"]
        self.client.patch(f"/api/jobs/{job_id}/", {"expected_amount": "120", "notes": "ritoccato"}, format="json")
        self.client.patch(f"/api/jobs/{job_id}/", {"notes": "ritoccato"}, format="json")  # nothing changed
        payment_id = self.client.post("/api/payments/", {"job": job_id, "amount": "20", "kind": "advance"}, format="json").data["id"]
        self.client.patch(f"/api/payments/{payment_id}/", {"amount": "30"}, format="json")
        self.client.delete(f"/api/payments/{payment_id}/")
        self.client.post("/api/expenses/", {"job": job_id, "amount": "5", "category": "parking"}, format="json")
        self.client.post(f"/api/jobs/{job_id}/settle/")

        log = self.summaries()
        self.assertEqual(len(log), 7)
        self.assertEqual(log[-1], "Aggiunto: lavoro per Bar (100.00 EUR)")
        self.assertIn("Modificato: lavoro per Bar (120.00 EUR) (expected_amount, notes)", log)
        self.assertIn("Aggiunto: acconto di 20.00 EUR da Bar", log)
        self.assertIn("Modificato: acconto di 30.00 EUR da Bar (amount)", log)
        self.assertIn("Eliminato: acconto di 30.00 EUR da Bar", log)
        self.assertIn("Aggiunto: spesa parcheggio di 5.00 EUR (Bar)", log)
        self.assertEqual(log[0], "Saldo registrato per Bar (120.00 EUR)")
        self.assertEqual(len(self.summaries("?entity=pagamento")), 4)
        self.assertEqual(len(self.summaries(f"?job={job_id}")), 7)

    def test_log_survives_job_deletion_and_is_private_and_read_only(self):
        job_id = self.client.post("/api/jobs/", {"client_name": "Bar", "expected_amount": "100"}, format="json").data["id"]
        self.client.delete(f"/api/jobs/{job_id}/")
        self.assertEqual(self.summaries()[0], "Eliminato: lavoro per Bar (100.00 EUR)")
        self.assertIsNone(ActivityLog.objects.first().job)

        self.assertEqual(self.client.post("/api/activity/", {"summary": "x"}, format="json").status_code, 405)
        self.client.force_authenticate(self.other)
        self.assertEqual(self.summaries(), [])


class SettingsEndpointsTests(AuthenticatedApiTestCase):
    def test_reminder_settings(self):
        data = self.client.get("/api/reminders/settings/").data
        self.assertEqual(data, {
            "enabled": True, "notify_upcoming": True, "notify_overdue": True, "days_before": 7, "overdue_repeat_days": 7,
        })
        updated = self.client.patch("/api/reminders/settings/", {"notify_upcoming": False, "days_before": 3}, format="json")
        self.assertFalse(updated.data["notify_upcoming"])
        self.assertEqual(self.client.patch("/api/reminders/settings/", {"days_before": 0}, format="json").status_code, 400)

    def test_reminder_history_is_private(self):
        NotificationLog.objects.create(user=self.user, category="overdue", subject="Mio")
        NotificationLog.objects.create(user=self.other, category="overdue", subject="Altrui")
        subjects = [row["subject"] for row in self.client.get("/api/reminders/history/").data["results"]]
        self.assertEqual(subjects, ["Mio"])

    def test_personal_fiscal_settings_change_estimates(self):
        occasional = Job.objects.create(
            owner=self.user, client_name="A", expected_amount=1000, contract_type="occasional",
            first_day=date(2026, 2, 1),
        )
        Payment.objects.create(job=occasional, amount=1000, date=date(2026, 3, 1))
        net_job = Job.objects.create(
            owner=self.user, client_name="B", expected_amount=800, amount_type="net", contract_type="occasional",
            first_day=date(2026, 2, 1),
        )
        Payment.objects.create(job=net_job, amount=800, date=date(2026, 3, 2))
        fixed = Job.objects.create(
            owner=self.user, client_name="C", expected_amount=500, contract_type="fixed", first_day=date(2026, 2, 1),
        )
        Payment.objects.create(job=fixed, amount=500, date=date(2026, 3, 3))

        default = self.client.get("/api/jobs/fiscal/?year=2026").data
        self.assertTrue(default["is_estimate"])
        self.assertIn("non sono dati contabili ufficiali", default["disclaimer"])
        # 20% on 1000 gross = 200; net 800 at 20% means gross 1000, withholding 200.
        self.assertEqual(default["estimates"]["occasional"]["withholding"], "400.00")
        self.assertEqual(default["estimates"]["occasional"]["gross"], "2000.00")
        self.assertEqual(default["estimates"]["other"]["withholding"], "0.00")
        self.assertEqual(default["occasional"]["received"], "2000.00")

        saved = self.client.put(
            "/api/fiscal/settings/",
            {"occasional_withholding_rate": "10", "other_tax_rate": "23", "occasional_threshold": "1500",
             "tax_regime": "Prestazione occasionale", "notes": ""},
            format="json",
        )
        self.assertEqual(saved.status_code, 200)
        custom = self.client.get("/api/jobs/fiscal/?year=2026").data
        self.assertEqual(custom["estimates"]["other"]["withholding"], "115.00")
        self.assertEqual(custom["estimates"]["occasional"]["withholding"], "188.89")  # 100 + (800/0.9 - 800)
        self.assertTrue(custom["occasional"]["over_threshold"])
        self.assertTrue(custom["parameters"]["personalized"])
        self.assertEqual(
            self.client.patch("/api/fiscal/settings/", {"other_tax_rate": "120"}, format="json").status_code, 400
        )

    def test_accountant_export(self):
        job = Job.objects.create(
            owner=self.user, agency=self.agency, expected_amount=1000, contract_type="occasional",
            first_day=date(2026, 2, 1), withholding_amount=Decimal("200.00"),
        )
        Payment.objects.create(job=job, amount=500, date=date(2026, 3, 1), kind="advance", note="primo acconto")
        invoice = Invoice.objects.create(owner=self.user, number="R-7")
        invoice.jobs.add(job)

        response = self.client.get("/api/jobs/fiscal-export/?year=2026")
        self.assertEqual(response.status_code, 200)
        rows = response.content.decode("utf-8-sig").strip().splitlines()
        self.assertIn("non sono dati contabili ufficiali", rows[1])
        self.assertTrue(rows[3].startswith("Data incasso;"))
        self.assertEqual(
            rows[4],
            "2026-03-01;Agency One;;;2026-02-01;Occasionale;Non specificato;Acconto;500,00;500,00;100,00;400,00;"
            "Dichiarata sul lavoro;R-7;primo acconto",
        )


class HealthEndpointTests(APITestCase):
    def test_health_is_public_and_reports_checks(self):
        response = self.client.get("/api/health/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "ok")
        self.assertEqual(response.data["checks"], {"database": "ok", "storage": "ok"})


class PaymentCalendarFilterTests(AuthenticatedApiTestCase):
    def test_payments_by_period_include_payer(self):
        job = Job.objects.create(owner=self.user, client_name="Bar", expected_amount=100)
        Payment.objects.create(job=job, amount=10, date=date(2026, 5, 3))
        Payment.objects.create(job=job, amount=20, date=date(2026, 6, 3))
        data = self.client.get("/api/payments/?date_from=2026-05-01&date_to=2026-05-31").data["results"]
        self.assertEqual([(p["amount"], p["job_label"]) for p in data], [("10.00", "Bar")])
