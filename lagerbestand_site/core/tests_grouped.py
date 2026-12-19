import csv
import io
from decimal import Decimal as D

from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from . import csvio, grouped, sales
from . import models as m

HEADER = 'Nummer;Beschreibung;Anzahl;"Nummer (Rechnungsposten)";"Beschreibung (Rechnungsposten)";Dokumentennummer;Dokumentenland;Versandzielland;Steuersatz;EK;Steuer;Rohgewinn;Nettoumsatz;Währung'
SAMPLE = (
    HEADER
    + """
X50;Ware;3;;;"001, 002";DE;DE;19.00;0;2.8500000000001;15.000000000001;15.000000000001;EUR
;Versandkosten;1;;;"002, 003";DE;DE;19.00;0;0.19;1;1;EUR
;Individueller Aufkleberdruck;1;;;004;DE;;19.00;0;1.90;10;10;EUR
Y;Ungeklärt;0;;;005;DE;DE;0;0;0;0;0;EUR
"""
)
BOOK = """Art;Dokumentennummer;Datum;19 %;Nettobetrag;Rechnungsbetrag;Währung
INVOICE;001;01.01.2026;0.95;5;5.95;EUR
INVOICE;002;01.01.2026;1.90;10;11.90;EUR
INVOICE;003;02.01.2026;0.19;1;1.19;EUR
INVOICE;004;03.01.2026;1.90;10;11.90;EUR
INVOICE;005;04.01.2026;1.90;10;11.90;EUR
STORNO;005;05.01.2026;-1.90;-10;-11.90;EUR
"""


def upload(text=SAMPLE):
    return SimpleUploadedFile("test.csv", text.encode("utf-8-sig"))


class GroupedTests(TestCase):
    def setUp(self):
        self.user = m.User.objects.create(username="test", is_superuser=True)
        self.client.force_login(self.user)
        self.article = m.Article.objects.create(
            sku="X", stock=500, category=m.Category.objects.create(name="Test")
        )
        m.Variant.objects.create(article=self.article, sku="X50", multiplier=50)

    def start(self, text=SAMPLE):
        return self.client.post("/easybill/", {"file": upload(text)}, follow=True)

    def compare(self, run, **params):
        run.refresh_from_db()
        return self.client.post(
            f"/imports/{run.pk}/",
            {"action": "compare", "revision": run.updated_at.isoformat(), **params},
            follow=True,
        )

    def test_analysis_is_read_only_across_repeat_and_forced_confirm(self):
        for _ in range(2):
            response = self.start()
            self.assertContains(response, "Sammelposten")
            ctx = response.context
            run = ctx["run"]
            self.assertEqual(
                (ctx["documents"], ctx["multiple"], ctx["quantity"], ctx["skus"]),
                (5, 2, 3, 2),
            )
            self.assertEqual(ctx["totals"]["EUR"]["net"], D("26.000000000001"))
            self.assertEqual(ctx["lines"][0]["parts"], [("X", 150, self.article.unit)])
            self.assertEqual(ctx["lines"][0]["price"].quantize(D(".01")), D(".10"))
            self.assertEqual(
                [r["kind"] for r in run.rows], ["Ware", "Versand", "Druck", "Ware"]
            )
            self.assertEqual(run.rows[0]["docs"], ["001", "002"])
            self.client.post(
                f"/imports/{run.pk}/",
                {
                    "action": "confirm",
                    "mode": "live",
                    "revision": run.updated_at.isoformat(),
                },
            )
            with self.assertRaises(ValueError):
                sales.plan(run)
        self.article.refresh_from_db()
        self.assertEqual(self.article.stock, 500)
        self.assertFalse(m.Order.objects.exists())
        self.assertFalse(m.Movement.objects.exists())

    def test_connected_groups_cancellation_and_export(self):
        run = self.start().context["run"]
        response = self.compare(run, file=upload(BOOK))
        info = response.context["comparison"]
        self.assertEqual(
            (info["matched"], info["aligned"], len(info["groups"])), (5, 3, 3)
        )
        self.assertEqual(info["groups"][0]["docs"], 3)
        self.assertEqual(info["groups"][0]["positions"], 2)
        self.assertEqual(response.context["lines"][-1]["stornos"], 1)
        self.assertEqual(info["differences"]["EUR"][2][-1], 0)
        url = f"/imports/{run.pk}/"
        download = self.client.get(url + "?mode=multiple&export=1")
        rows = list(
            csv.reader(io.StringIO(download.content.decode("utf-8-sig")), delimiter=";")
        )
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[1][4:6], ["001, 002", "15.000000000001"])
        self.assertEqual(
            self.client.get(url + "?group=1").context["page_obj"].paginator.count, 2
        )
        self.assertEqual(
            self.client.get(url + "?q=003").context["page_obj"].paginator.count, 1
        )

    def test_missing_extra_and_monetary_differences(self):
        other = BOOK.replace("003;", "006;").replace(
            "11.90;EUR\nINVOICE;005", "11.83;EUR\nINVOICE;005"
        )
        book = self.start(other).context["run"]
        run = self.start().context["run"]
        info = self.compare(run, book=book.pk).context["comparison"]
        self.assertEqual((info["missing"], info["unused"]), (["003"], ["006"]))
        self.assertEqual(info["groups"][1]["deltas"], {"EUR": D("0.07")})
        self.assertEqual(info["differences"]["EUR"][2][-1], D("0.07"))
        self.assertEqual(
            [g["status"] for g in info["groups"]],
            ["Beleg fehlt", "Brutto prüfen", "Passend"],
        )

    def test_invalid_upload_no_partial_data(self):
        for bad in ["001, 001", " , 002", "001, "]:
            self.assertContains(
                self.start(SAMPLE.replace("001, 002", bad)), "Datei prüfen"
            )
        for bad in [
            SAMPLE.replace("2.8500000000001", "oops"),
            SAMPLE.replace(";3;;;", ";1.5;;;"),
        ]:
            self.assertContains(self.start(bad), "Datei prüfen")
        self.assertContains(
            self.client.post("/import/", {"file": upload()}), "Easybill-Importe"
        )
        self.assertFalse(m.ImportRun.objects.exists())

    def test_long_list_no_rounding_and_no_duplicates(self):
        docs = ", ".join(f"{i:09d}" for i in range(400))
        run = self.start(SAMPLE.replace("001, 002", docs)).context["run"]
        self.assertEqual(len(run.rows[0]["docs"]), 400)
        self.assertEqual(run.rows[0]["quantity"], 3)
        self.assertEqual(run.rows[0]["raw"]["tax"], "2.8500000000001")

    def test_legacy_mapping_cannot_book_a_list_as_one_document(self):
        rows = csvio.read_csv(upload())
        run = m.ImportRun.objects.create(
            source="CSV",
            filename="legacy.csv",
            rows=rows,
            state="Vorschau",
            options={"mapping": csvio.mapping(rows[0], False), "live": True},
        )
        with self.assertRaises(ValueError):
            sales.confirm(run, automatic=True)
        self.assertFalse(m.Order.objects.exists())
        self.assertFalse(m.Movement.objects.exists())

    def test_single_invoice_precision_and_raw_value(self):
        text = HEADER + "\n" + SAMPLE.splitlines()[1].replace("001, 002", "001")
        rows = csvio.read_csv(upload(text))
        self.assertFalse(grouped.detected(rows))
        run = m.ImportRun.objects.create(
            source="CSV",
            filename="test.csv",
            state="Vorschau",
            rows=rows,
            options={
                "mapping": csvio.mapping(rows[0], False),
                "tax": "line",
                "net": "line",
            },
        )
        sales.confirm(run, automatic=True)
        item = run.items.get()
        self.assertEqual(item.tax, D("2.85"))
        self.assertEqual(item.raw["tax"], "2.8500000000001")
        self.assertEqual(item.net, D(15))
        self.assertFalse(m.Movement.objects.exists())

    def test_explicit_export_permission(self):
        run = self.start().context["run"]
        staff = m.User.objects.create(username="staff")
        staff.user_permissions.add(
            *Permission.objects.filter(codename__in=["manage_imports", "view_finance"])
        )
        self.client.force_login(staff)
        url = f"/imports/{run.pk}/"
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.get(url + "?export=1").status_code, 403)
