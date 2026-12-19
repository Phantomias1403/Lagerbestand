from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone

from . import csvio, sales
from . import models as m


def upload(text):
    return SimpleUploadedFile("belege.csv", text.encode())


class DocumentSupplementTests(TestCase):
    def setUp(self):
        self.client.force_login(
            m.User.objects.create(username="test", is_superuser=True)
        )
        self.base = m.Article.objects.create(
            sku="A", category=m.Category.objects.create(name="Test"), stock=10
        )
        self.run = m.ImportRun.objects.create(
            filename="posten.csv",
            source="CSV",
            rows=[
                ["Beleg", "SKU", "Anzahl"],
                ["001", "A", "1"],
                ["001", "A", "2"],
                ["002", "A", "4"],
            ],
        )
        self.url = f"/imports/{self.run.pk}/"
        self.preview = {
            "action": "preview",
            "map_document": "Beleg",
            "map_sku": "SKU",
            "map_quantity": "Anzahl",
            "mode": "live",
            "cutoff": "2026-03-01",
        }

    def submit(self, url, data):
        run = m.ImportRun.objects.get(pk=url.strip("/").split("/")[-1])
        return self.client.post(url, {"revision": run.updated_at.isoformat(), **data})

    def test_old_browser_tab_cannot_confirm_changed_preview(self):
        self.submit(self.url, self.preview)
        self.run.refresh_from_db()
        revision = self.run.updated_at.isoformat()
        self.submit(self.url, {"action": "preview"})
        response = self.submit(self.url, {"action": "confirm", "revision": revision})
        self.assertContains(response, "inzwischen geändert")
        self.assertFalse(m.Order.objects.exists())

    def test_supplement_on_repeat_enriches_without_duplicate_orders(self):
        self.submit(self.url, {**self.preview, "mode": "analysis"})
        self.submit(self.url, {"action": "confirm"})
        self.assertEqual(m.Order.objects.count(), 2)
        self.assertFalse(m.Movement.objects.exists())
        self.submit(self.url, {"action": "repeat"})
        new = m.ImportRun.objects.latest("pk")
        url = f"/imports/{new.pk}/"
        file = upload(
            "Dokumentennummer;Dokumentdatum;Vertriebskanal;Marktplatz-Bestellnummer\n"
            "001;01.03.2026;Amazon;TEST-01\n003;01.01.2026;;"
        )
        self.submit(url, {**self.preview, "supplement": file})
        new.refresh_from_db()
        self.assertEqual(
            new.result["coverage"], {"matched": 1, "missing": 1, "unused": 1}
        )
        self.assertContains(self.client.get(url), "Amazon TEST-01")
        self.assertFalse(m.Movement.objects.exists())
        old_options = new.options
        self.assertEqual(self.submit(url, {"action": "preview"}).status_code, 302)
        new.refresh_from_db()
        self.assertEqual(new.options, old_options)
        self.assertEqual(self.submit(url, {"action": "confirm"}).status_code, 302)
        first = m.Order.objects.get(order_number="001")
        self.assertEqual(first.marketplace_ref, "amazon:TEST-01")
        self.assertEqual(
            timezone.localdate(first.external_order_date).isoformat(), "2026-03-01"
        )
        self.assertEqual(first.items.count(), 2)
        self.assertFalse(m.Order.objects.get(order_number="002").live)
        self.assertEqual(m.Order.objects.count(), 2)
        self.base.refresh_from_db()
        self.assertEqual(self.base.stock, 7)

    def test_validation(self):
        for text in [
            "Dokumentennummer;Kunde\n001;test",
            "Dokumentennummer;Vertriebskanal\n001;unbekannter Shop",
            "Dokumentennummer;Dokumentdatum\n001;30.02.2026",
            "Dokumentennummer;Dokumentdatum\n001;01.03.2026\n001;01.03.2026",
        ]:
            with self.assertRaises(ValueError):
                csvio.document_supplement(upload(text))

    def test_conflict_blocks_import_and_supplement_can_be_removed(self):
        for row, value in zip(
            self.run.rows, ["Kanal", "etsy", "etsy", ""], strict=True
        ):
            row.append(value)
        self.run.save()
        self.submit(
            self.url,
            {
                **self.preview,
                "map_channel": "Kanal",
                "supplement": upload("Dokumentennummer;Vertriebskanal\n001;amazon"),
            },
        )
        self.run.refresh_from_db()
        self.assertContains(self.client.get(self.url), "widerspricht der Belegdatei")
        with self.assertRaises(ValueError):
            sales.confirm(self.run)
        self.assertFalse(m.Order.objects.exists())
        self.submit(self.url, {"action": "edit"})
        self.submit(self.url, {**self.preview, "remove_supplement": "on"})
        self.run.refresh_from_db()
        self.assertNotIn("supplement", self.run.options)
        self.assertFalse(self.run.result["errors"])

    def test_no_matching_documents_blocks_import(self):
        self.submit(
            self.url,
            {
                **self.preview,
                "supplement": upload("Dokumentennummer;Dokumentdatum\n1;01.03.2026"),
            },
        )
        self.assertContains(
            self.client.get(self.url), "keine übereinstimmenden Dokumentennummern"
        )
