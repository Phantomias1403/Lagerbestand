import csv
import io
import json
from decimal import Decimal

from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone

from . import book_views, csvio, invoice_book, reports, sales
from . import models as m

HEADER = 'Art;Dokumentennummer;Datum;Fällig;Kundennummer;Kunde;Anschrift;Dokumentenland;Versandzielland;Steuersatz;Dokumententitel;Zusatzinfo;Zahlungsfrist;Umsatzart;"19 %";Nettobetrag;Rohgewinn;Rechnungsbetrag;Währung'
SAMPLE = (
    HEADER
    + """
INVOICE;001;03.03.2026;;99999;"TEST; NAME";"TEST
ADDRESS";DE;DE;19%;AMAZON DE 000-0000000-0000001 u:000000;;;;1.90;10.00;10;11.90;EUR
INVOICE;002;04.03.2026;;;;;DE;DE;19%;ETSY 0000000002 u:000000;;;;1.90;10.00;10;11.90;EUR
STORNO;002;05.03.2026;;;;;DE;DE;19%;ETSY 0000000002 u:000000;;;;-1.90;-10.00;-10;-11.90;EUR
STORNO;003;05.03.2026;;;;;DE;DE;19%;;;;;-0.95;-5.00;-5;-5.95;EUR
INVOICE;004;06.03.2026;;;;;DE;DE;-;Freitext unbekannt;;;;;12.00;12;12;EUR
Summe (EUR);;;;;;;;;;;;;;0.95;17;17;17.95;EUR
"""
)


def upload(text=SAMPLE):
    return SimpleUploadedFile("test.csv", text.encode("utf-8-sig"))


class BookTests(TestCase):
    def setUp(self):
        self.user = m.User.objects.create(username="test", is_superuser=True)
        self.client.force_login(self.user)

    def open_book(self):
        response = self.client.post("/easybill/", {"file": upload()}, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Dateisumme geprüft")
        return response

    def order(self, doc):
        order = m.Order.objects.create(
            order_number=doc,
            document_key=f"easybill:{doc}",
            source="Easybill",
            live=False,
        )
        m.OrderItem.objects.create(order=order, net=10, tax="1.90", currency="EUR")
        return order

    def test_book_is_independent_and_redacted(self):
        for _ in range(2):
            response = self.open_book()
            c = response.context
            self.assertEqual((c["invoices"], c["cancelled"], c["issues"]), (3, 2, 3))
            self.assertEqual(c["totals"]["EUR"]["gross"], Decimal("17.95"))
            self.assertEqual(c["totals"]["EUR"]["missing_tax"], 1)
            run = c["run"]
            url = f"/imports/{run.pk}/"
            self.assertEqual(len(run.rows), 5)
            self.assertEqual(run.rows[0]["doc"], "001")
            self.assertFalse(run.rows[-1]["channel"])
            self.assertContains(response, "Storno ohne Rechnung")
            self.assertFalse(m.Order.objects.exists())
            self.assertFalse(m.Movement.objects.exists())
            self.assertFalse(reports.stats({})["revenue"])
            download = self.client.get(url + "?export=1")
            contents = download.content.decode("utf-8-sig")
            self.assertEqual(
                len(list(csv.reader(io.StringIO(contents), delimiter=";"))), 6
            )
            for excluded in (
                "TEST; NAME",
                "ADDRESS",
                "99999",
                "u:000000",
                "Freitext unbekannt",
            ):
                self.assertNotIn(
                    excluded, json.dumps([run.rows, run.options, run.result]) + contents
                )
            filtered = self.client.get(url + "?marketplace=etsy&kind=STORNO")
            self.assertEqual(filtered.context["totals"]["EUR"]["net"], -10)
            self.assertEqual(
                self.client.get(url + "?start=2026-03-06").context["invoices"], 1
            )
            self.client.post(url, {"action": "confirm"})
            self.assertFalse(m.Order.objects.exists())

    def test_periods_include_storno_on_its_own_date(self):
        url = self.open_book().request["PATH_INFO"]
        response = self.client.get(url, {"group": "day"})
        daily = dict(response.context["periods"])
        self.assertEqual(daily["EUR", "2026-03-05"]["net"], Decimal("-15.00"))
        for group in ("year", "week", "month"):
            response = self.client.get(url, {"group": group})
            self.assertEqual(len(response.context["periods"]), 1)
            self.assertEqual(response.context["periods"][0][1]["net"], 17)
        self.assertRedirects(
            self.client.get(url, {"start": "2026-05-01", "end": "2026-01-01"}), url
        )

    def test_validation_precedes_storage(self):
        for text in [
            SAMPLE.replace("17.95;EUR", "17.96;EUR"),
            SAMPLE.replace("INVOICE;004", "INVOICE;001"),
            SAMPLE.replace("INVOICE;004", "DRAFT;004"),
            SAMPLE.replace("03.03.2026", "31.02.2026"),
            SAMPLE.replace("11.90;EUR", "?;EUR"),
        ]:
            self.assertContains(
                self.client.post("/easybill/", {"file": upload(text)}), "Datei prüfen"
            )
        self.assertContains(
            self.client.post("/import/", {"file": upload()}), "Easybill-Importe"
        )
        self.assertFalse(m.ImportRun.objects.exists())

    def test_title_and_tax_columns(self):
        title = "TIKTOK 000000000000000004 000000000000000004 u:000000"
        self.assertEqual(
            invoice_book.title_reference(title), ("tiktok", "000000000000000004")
        )
        self.assertEqual(
            invoice_book.title_reference(title.replace("4 ", "5 ", 1)), ("", "")
        )
        self.assertEqual(
            invoice_book.title_reference("EBAY 00-00000-00005 123 u:000000"),
            ("ebay", "00-00000-00005"),
        )
        self.assertEqual(
            invoice_book.title_reference("Freitext AMAZON DE 000-0000000-0000001"),
            ("", ""),
        )
        text = "Art;Dokumentennummer;Datum;7 %;19 %;Nettobetrag;Rechnungsbetrag;Währung\nINVOICE;A;2026-03-01;0,7;1,90;20;22,59;EUR\nINVOICE;B;2026-03-01;;;4;4;USD"
        records, checked = invoice_book.parse(csvio.read_csv(upload(text)))
        self.assertFalse(checked)
        self.assertTrue(records[0]["rounding"])
        totals, _ = book_views.summarize(records)
        self.assertEqual(totals["EUR"]["tax"], Decimal("2.6"))
        self.assertEqual(totals["USD"]["net"], 4)

    def test_metadata_requires_confirmation_and_preserves_totals(self):
        order = self.order("001")
        cancelled = self.order("002")
        page = self.open_book()
        self.assertEqual(page.context["changes"], 1)
        order.refresh_from_db()
        self.assertIsNone(order.external_order_date)
        url = page.request["PATH_INFO"]
        args = {"action": "enrich", "revision": page.context["revision"]}
        self.client.post(url, args)
        self.client.post(url, args)
        self.open_book()
        order.refresh_from_db()
        cancelled.refresh_from_db()
        self.assertEqual(order.marketplace_ref, "amazon:000-0000000-0000001")
        self.assertEqual(
            str(timezone.localdate(order.external_order_date)), "2026-03-03"
        )
        self.assertEqual(order.events.count(), 1)
        self.assertEqual(cancelled.status, "offen")
        self.assertFalse(cancelled.events.exists())
        self.assertFalse(order.live)
        self.assertEqual(reports.stats({})["revenue"]["EUR"]["net"], 20)
        self.assertFalse(m.Movement.objects.exists())
        self.assertContains(self.client.get("/orders/?q=000-0000000-0000001"), "001")

    def test_stale_preview_and_existing_reference(self):
        order = self.order("001")
        page = self.open_book()
        url = page.request["PATH_INFO"]
        other = self.order("X")
        other.marketplace_ref = "amazon:000-0000000-0000001"
        other.save()
        self.assertContains(
            self.client.post(
                url,
                {"action": "enrich", "revision": page.context["revision"]},
                follow=True,
            ),
            "Abgleich geändert",
        )
        self.assertFalse(order.events.exists())
        self.assertContains(self.client.get(url), "bereits vergeben")

    def test_book_permissions(self):
        page = self.open_book()
        url = page.request["PATH_INFO"]
        employee = m.User.objects.create(username="warehouse")
        self.client.force_login(employee)
        self.assertEqual(self.client.get(url).status_code, 403)
        employee.user_permissions.add(
            *Permission.objects.filter(codename__in=["view_finance", "manage_imports"])
        )
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.get(url + "?export=1").status_code, 403)

    def test_supplement_stops_storno_mismatch_missing_and_duplicate(self):
        a = m.Article.objects.create(
            sku="X", category=m.Category.objects.create(name="Test"), stock=10
        )
        rows = [["Dokumentennummer", "Nummer", "Anzahl", "Nettoumsatz", "Währung"]] + [
            [doc, "X", "1", "10", "EUR"] for doc in ("001", "002", "003", "004", "005")
        ]
        book = self.open_book().context["run"]
        for which in [{"book": book.pk}, {"supplement": upload()}]:
            run = m.ImportRun.objects.create(
                source="CSV", filename="sales.csv", rows=rows
            )
            self.client.post(
                f"/imports/{run.pk}/",
                {
                    "action": "preview",
                    "mode": "live",
                    "net": "line",
                    "revision": run.updated_at.isoformat(),
                    **{"map_" + k: v for k, v in csvio.mapping(rows[0], False).items()},
                    **which,
                },
            )
            run.refresh_from_db()
            self.assertEqual(run.result["counts"]["Klärfall"], 4)
            self.assertIn("Nettobetrag", run.result["lines"][3]["issue"])
            sales.confirm(run, self.user)
        self.assertEqual(m.Order.objects.count(), 1)
        a.refresh_from_db()
        self.assertEqual(a.stock, 9)
        self.assertEqual(m.Order.objects.get().marketplace, "amazon")
        self.assertEqual(
            m.Movement.objects.filter(movement_type="Warenausgang").count(), 1
        )

    def test_reference_shared_with_storno_is_not_reused(self):
        text = SAMPLE.replace("Freitext unbekannt", "ETSY 0000000002 u:000000")
        metadata = csvio.document_supplement(upload(text))
        self.assertFalse(metadata["records"]["004"])
        self.assertIn("Mehrere Belege", metadata["checks"]["004"]["issue"])
