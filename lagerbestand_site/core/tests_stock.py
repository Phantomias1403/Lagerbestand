from django.test import TestCase

from . import models as m
from . import stock


class WarehouseTests(TestCase):
    def setUp(self):
        self.category = m.Category.objects.create(name="Test", prefix="T")
        self.a = m.Article.objects.create(
            sku="T", name="A", category=self.category, stock=1000
        )
        self.order = m.Order.objects.create()
        self.user = m.User.objects.create(username="test", is_superuser=True)

    def test_packs_and_status(self):
        for size, n in [(50, 2), (100, 1), (300, 1)]:
            m.EndingCategory.objects.create(
                category=self.category, suffix=f"x{size}", csv_multiplier=size
            )
            last = m.OrderItem.objects.create(
                order=self.order, sku=f"Tx{size}", quantity=n
            )
        stock.sync(self.order)
        m.EndingCategory.objects.update(csv_multiplier=2)
        for status in ("bezahlt", "versandt", "abgeschlossen", "erstattet"):
            self.order.status = status
            self.order.save()
            stock.sync(self.order)
            self.a.refresh_from_db()
            self.assertEqual(self.a.stock, 500)
        last.quantity = 2
        last.save()
        stock.sync(self.order)
        self.a.refresh_from_db()
        self.assertEqual(self.a.stock, 200)
        last.returned = 1
        last.save()
        stock.sync(self.order)
        self.a.refresh_from_db()
        self.assertEqual(self.a.stock, 500)
        self.order.status = "storniert"
        self.order.save()
        stock.sync(self.order)
        stock.sync(self.order)
        self.a.refresh_from_db()
        self.assertEqual(self.a.stock, 1000)
        self.assertEqual(sum(self.a.movements.values_list("quantity", flat=True)), 1000)

    def test_mix(self):
        mix = m.Article.objects.create(sku="M", category=self.category)
        for sku in "TBCD":
            if sku != "T":
                m.Article.objects.create(sku=sku, category=self.category, unit="Rolle")
            for q in (10, 15):
                m.ArticleMixComponent.objects.create(
                    article=mix, component_sku=sku, component_quantity=q
                )
        item = m.OrderItem.objects.create(order=self.order, sku="M", quantity=2)
        stock.sync(self.order)
        self.assertEqual(
            list(item.movements.values_list("quantity", flat=True)), [-50] * 4
        )
        self.assertFalse(mix.movements.exists())
        m.ArticleMixComponent.objects.create(article=mix, component_sku="M")
        with self.assertRaises(ValueError):
            stock.sync(self.order, refresh=True)
        self.assertEqual(item.parts.count(), 4)

    def test_transfer_count_and_rollback(self):
        stock.move(self.a, "Ungeklärt", 120, "Umbuchung", "Test", self.user, "B")
        take = m.Stocktake.objects.create(user=self.user)
        m.Count.objects.create(
            stocktake=take,
            balance=self.a.balances.get(location="B"),
            expected=120,
            actual=110,
        )
        stock.move(self.a, "B", 20, "Warenausgang", "Nach Zählung", self.user)
        stock.finish_count(take, self.user)
        with self.assertRaises(ValueError):
            stock.finish_count(take, self.user)
        with self.assertRaises(ValueError):
            stock.post(
                [m.Movement(article=self.a, location="X", quantity=q) for q in [2, 0]]
            )
        self.a.refresh_from_db()
        self.assertEqual(self.a.stock, 970)
        self.assertEqual(self.a.balances.get(location="B").quantity, 90)
        self.assertFalse(self.a.balances.filter(location="X").exists())
