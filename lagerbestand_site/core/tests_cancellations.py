from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse

from . import cancellations, invoice_book
from . import models as m


def entry(doc, ref="R1", channel="etsy", cancel=False):
    return {
        "doc": doc,
        "channel": channel,
        "ref": ref,
        "kind": "STORNO" if cancel else "INVOICE",
        "net": "-10" if cancel else "10",
        "gross": "-11.90" if cancel else "11.90",
        "date": "2026-03-01",
        "currency": "EUR",
    }


class CancellationTests(TestCase):
    def setUp(self):
        self.user = m.User.objects.create(username="test", is_superuser=True)
        self.client.force_login(self.user)
        self.book = m.ImportRun.objects.create(
            source=invoice_book.SOURCE,
            filename="ledger.csv",
            rows=[
                entry("A"),
                entry("A", cancel=True),
                entry("B"),
                entry("C", channel="amazon"),
                entry("D", ref="", cancel=True),
                entry("E", ref=""),
            ],
        )
        self.url = reverse("cancellations", args=[self.book.pk])

    def form(self, doc="A", decision="replacement", replacement="B"):
        case = next(c for c in cancellations.cases(self.book) if c["doc"] == doc)
        return {
            "document": doc,
            "decision": decision,
            "replacement": replacement,
            "note": "Original geprüft",
            "revision": case["revision"],
        }

    def test_confirm_reopen_and_history_without_stock_effect(self):
        order = m.Order.objects.create(
            source="Easybill", order_number="A", document_key="easybill:A"
        )
        response = self.client.get(self.url)
        self.assertContains(response, "Möglicher Ersatz")
        self.assertContains(response, "Bestellung A")
        self.assertEqual(response.context["potential"], 1)
        self.assertEqual(response.context["open_count"], 2)
        data = self.form()
        self.assertContains(
            self.client.post(self.url, data, follow=True), "Bestätigter Ersatz"
        )
        self.assertContains(
            self.client.post(self.url, data, follow=True), "Prüfstand geändert"
        )
        self.assertEqual(self.book.reviews.count(), 1)
        self.assertEqual(
            self.client.get(self.url + "?status=open")
            .context["page_obj"]
            .paginator.count,
            1,
        )
        self.client.post(self.url, self.form(decision="open", replacement=""))
        self.assertEqual(self.book.reviews.count(), 2)
        self.assertEqual(self.book.reviews.first().decision, "open")
        self.assertFalse(m.Movement.objects.exists())
        order.refresh_from_db()
        self.assertEqual(order.status, "offen")

    def test_unrelated_or_missing_reference_is_never_an_offer(self):
        for doc, candidate in [("A", "A"), ("A", "C"), ("D", "E"), ("A", "")]:
            self.client.post(self.url, self.form(doc, replacement=candidate))
        self.assertFalse(self.book.reviews.exists())

    def test_only_one_cancellation_can_claim_a_replacement(self):
        self.book.rows.extend([entry("F"), entry("F", cancel=True)])
        self.book.save()
        old = self.form("F")
        self.client.post(self.url, self.form())
        self.client.post(self.url, old)
        self.client.post(self.url, self.form("F"))
        self.assertEqual(self.book.reviews.count(), 1)

    def test_permissions_and_export(self):
        staff = m.User.objects.create(username="employee")
        self.client.force_login(staff)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        staff.user_permissions.add(
            *Permission.objects.filter(codename__in=["manage_imports", "view_finance"])
        )
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(self.client.get(self.url + "?export=1").status_code, 403)
        self.assertEqual(self.client.post(self.url, self.form()).status_code, 403)
        staff.user_permissions.add(
            *Permission.objects.filter(
                codename__in=["add_cancellationreview", "export_data"]
            )
        )
        self.client.post(self.url, {**self.form(), "note": "=test"})
        self.assertIn(
            "'=test", self.client.get(self.url + "?export=1").content.decode()
        )

    def test_miscellaneous_invalid_input(self):
        for change in (
            {"note": " "},
            {"decision": "anything"},
            {"decision": "return"},
            {"document": "xxx"},
        ):
            self.client.post(self.url, {**self.form(), **change})
        self.assertFalse(self.book.reviews.exists())
        self.book.source = "CSV"
        self.book.save()
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_only_eligible_invoices_in_same_currency_and_period(self):
        self.book.rows.extend(
            [
                {**entry("EARLY"), "date": "2026-02-28"},
                {**entry("OTHER"), "currency": "USD"},
                {**entry("NEG"), "net": "-1"},
                entry("VOID"),
                entry("VOID", cancel=True),
            ]
        )
        self.book.save()
        case = next(cancellations.cases(self.book))
        self.assertEqual([r["doc"] for r in case["candidates"]], ["B"])
        self.book.rows[1]["ref"] = "conflict"
        self.book.save()
        self.assertFalse(next(cancellations.cases(self.book))["candidates"])

    def test_filter_survives_review_and_return_is_only_a_note(self):
        url = self.url + "?status=open&q=A"
        response = self.client.post(
            url, self.form(decision="return", replacement=""), follow=True
        )
        self.assertEqual(response.redirect_chain, [(url, 302)])
        self.assertEqual(response.context["page_obj"].paginator.count, 0)
        self.assertEqual(self.book.reviews.get().decision, "return")
        self.assertFalse(m.Movement.objects.exists())
