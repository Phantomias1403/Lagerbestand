import csv
import io
from concurrent.futures import ThreadPoolExecutor

from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connections
from django.test import TestCase, TransactionTestCase, skipUnlessDBFeature

from . import models as m
from . import stock


class InventorySetup:
    def setUp(self):
        self.user = m.User.objects.create(username="test", is_superuser=True)
        self.client.force_login(self.user)
        self.article = m.Article.objects.create(
            name="Nord",
            sku="TEST-A",
            location_primary="A",
            category=m.Category.objects.create(name="Test"),
        )
        for place in ["A", "B"]:
            stock.move(self.article, place, 10, "Wareneingang", "Test", self.user)

    def prepare(self, location=""):
        response = self.client.post("/inventory/", {"location": location})
        self.assertEqual(response.status_code, 302)
        return m.Stocktake.objects.latest("pk")


class OverlapTests(InventorySetup, TestCase):
    def test_partial_overlap_requires_new_snapshot(self):
        all_places = self.prepare()
        all_places.lines.update(actual=8)
        first = self.prepare("A")
        first.lines.update(actual=8)
        separate = self.prepare("B")
        separate.lines.update(actual=9)
        stock.finish_count(first, self.user)
        with self.assertRaisesMessage(ValueError, "Überschneidung"):
            stock.finish_count(all_places, self.user)
        stock.finish_count(separate, self.user)
        new = self.prepare("A")
        self.assertEqual(new.lines.get().expected, 8)
        new.lines.update(actual=9)
        stock.finish_count(new, self.user)
        self.article.refresh_from_db()
        self.assertEqual(self.article.stock, 18)
        self.assertEqual(
            self.article.movements.filter(movement_type="Inventur").count(), 3
        )

    def test_no_adjustment_for_archived_article(self):
        take = self.prepare("A")
        take.lines.update(actual=1)
        self.article.active = False
        self.article.save()
        with self.assertRaisesMessage(ValueError, "aktive physische Artikel"):
            stock.finish_count(take, self.user)


class ParallelInventoryTests(InventorySetup, TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_only_one_overlapping_confirmation_can_succeed(self):
        lists = [self.prepare("A"), self.prepare("A")]
        m.Count.objects.update(actual=7)

        def finish(take):
            try:
                stock.finish_count(take, self.user)
                return "ok"
            except ValueError as exc:
                return str(exc)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(finish, lists))
        self.assertEqual(outcomes.count("ok"), 1)
        self.assertIn("Überschneidung", " ".join(outcomes))
        self.assertEqual(self.article.balances.get(location="A").quantity, 7)


class CountCSVTests(InventorySetup, TestCase):
    def setUp(self):
        super().setUp()
        self.take = self.prepare()
        self.url = f"/inventory/{self.take.pk}/"

    def download(self):
        response = self.client.get(self.url + "csv/")
        self.assertEqual(response.status_code, 200)
        return list(
            csv.reader(io.StringIO(response.content.decode("utf-8-sig")), delimiter=";")
        )

    def post(self, **data):
        self.take.refresh_from_db()
        return self.client.post(
            self.url, {"revision": self.take.updated_at.isoformat(), **data}
        )

    def upload(self, rows):
        stream = io.StringIO()
        csv.writer(stream, delimiter=";").writerows(rows)
        return self.post(
            upload="1", file=SimpleUploadedFile("test.csv", stream.getvalue().encode())
        )

    def test_import_only_stages_counts_and_finish_preserves_movements(self):
        rows = self.download()
        self.assertEqual([r[4] for r in rows[1:]], ["A", "B"])
        rows[1][-1] = "0"
        self.assertEqual(self.upload(rows).status_code, 302)
        page = self.client.get(self.url + "?filter=open")
        self.assertContains(page, "Offen (1)")
        self.assertEqual(len(page.context["page_obj"]), 1)
        self.assertNotContains(page, "Inventur verbindlich buchen")
        self.assertContains(self.post(confirm="1"), "Zählliste unvollständig")
        rows = self.download()
        self.assertEqual(rows[1][-1], "0")
        rows[1][-1] = ""
        rows[2][-1] = "10"
        self.assertEqual(self.upload(rows).status_code, 302)
        self.assertEqual(self.article.movements.count(), 2)
        page = self.client.get(self.url + "?filter=diff")
        self.assertContains(page, "Abweichungen (1)")
        self.assertEqual(page.context["page_obj"][0].difference, -10)
        stock.move(self.article, "A", 3, "Wareneingang", "Nach Zählung", self.user)
        self.assertEqual(self.post(confirm="1").status_code, 302)
        self.article.refresh_from_db()
        self.assertEqual(self.article.stock, 13)
        self.assertContains(self.upload(rows), "Bereits abgeschlossen")
        self.assertEqual(
            self.article.movements.filter(movement_type="Inventur").count(), 1
        )

    def test_bad_rows_do_not_modify_first_position(self):
        rows = self.download()
        rows[1][-1] = "4"
        for value in ["-3", "1.5", "=3", "2147483648", "5 EUR"]:
            rows[2][-1] = value
            self.assertContains(self.upload(rows), "Zeile 3")
        self.assertContains(self.upload([*rows[:2], rows[1]]), "doppelt")
        for column in range(7):
            changed = rows[2].copy()
            changed[column] = "falsch"
            changed[-1] = "2"
            self.assertContains(self.upload([*rows[:2], changed]), "Zeile 3")
        self.assertFalse(self.take.lines.filter(actual__isnull=False).exists())

    def test_stale_file_rejected_even_with_fresh_form(self):
        rows = self.download()
        first = self.take.lines.first()
        self.assertEqual(self.post(**{str(first.pk): "12"}).status_code, 302)
        rows[1][-1] = "5"
        self.assertContains(self.upload(rows), "Vorlage veraltet")
        first.refresh_from_db()
        self.assertEqual(first.actual, 12)

    def test_formula_escaping_round_trip(self):
        self.article.sku = "=123"
        self.article.save()
        rows = self.download()
        self.assertEqual(rows[1][3], "'=123")
        rows[1][-1] = "5"
        self.assertEqual(self.upload(rows).status_code, 302)

    def test_csv_permissions_are_independent(self):
        rows = self.download()
        staff = m.User.objects.create(username="count")
        staff.user_permissions.add(Permission.objects.get(codename="correct_stock"))
        self.client.force_login(staff)
        page = self.client.get(self.url)
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, "Zählliste als CSV")
        self.assertNotContains(page, "Zählwerte übernehmen")
        self.assertEqual(self.client.get(self.url + "csv/").status_code, 403)
        self.assertEqual(self.upload(rows).status_code, 403)

    def test_superseded_list_is_read_only(self):
        other = self.prepare("B")
        other.lines.update(actual=10)
        stock.finish_count(other, self.user)
        self.assertContains(self.client.get("/inventory/"), "Überholt")
        page = self.client.get(self.url)
        self.assertContains(page, "Diese Liste ist überholt")
        self.assertNotContains(page, "Zählwerte übernehmen")
        self.assertContains(self.post(confirm="1"), "Überschneidung")
