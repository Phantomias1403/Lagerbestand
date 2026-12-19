from concurrent.futures import ThreadPoolExecutor

from django.db import connections
from django.test import TestCase, TransactionTestCase, skipUnlessDBFeature

from . import models as m
from . import stock


class InventorySetup:
    def setUp(self):
        self.user = m.User.objects.create(username="test", is_superuser=True)
        self.client.force_login(self.user)
        self.article = m.Article.objects.create(
            name="Nord", sku="TEST-A", category=m.Category.objects.create(name="Test")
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
