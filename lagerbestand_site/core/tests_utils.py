from unittest.mock import patch

from django.test import TestCase

from core import models, utils
from core.easybill import EasybillOrderImporter


class UtilsTestCase(TestCase):
    def setUp(self):
        self.category = models.Category.objects.create(
            name="Sticker", prefix="ST-", default_price=5.0, default_min_stock=100
        )
        self.other = models.Category.objects.create(
            name="Schal", prefix="SC-", default_price=15.0, default_min_stock=20
        )
        self.article = models.Article.objects.create(
            name="Sticker 1",
            sku="ST-001",
            category=self.category,
            stock=10,
            minimum_stock=5,
            price=5.0,
        )

    def test_category_from_sku(self):
        self.assertEqual(utils.category_from_sku("ST-999"), self.category)
        self.assertIsNone(utils.category_from_sku("XX-001"))

    def test_price_from_suffix(self):
        ending = models.EndingCategory.objects.create(
            category=self.category, suffix="XL", price=20.0, csv_multiplier=2
        )
        self.assertEqual(utils.price_from_suffix("ST-001XL", self.category), 10.0)
        models.EndingComponent.objects.create(
            ending=ending, component_sku="BASE", component_quantity=2
        )
        self.assertEqual(utils.csv_multiplier_from_suffix("ST-001XL", self.category), 1)

    def test_import_articles(self):
        data = [
            {
                "name": "Sticker 2",
                "sku": "ST-002",
                "stock": "5",
                "category": "Sticker",
                "location_primary": "A1",
                "location_secondary": "B1",
                "minimum_stock": "3",
                "price": "7.50",
            }
        ]
        utils.import_articles(data)
        article = models.Article.objects.get(sku="ST-002")
        self.assertEqual(article.location_primary, "A1")
        self.assertEqual(float(article.price), 7.5)

    def test_import_articles_assigns_category_by_prefix(self):
        data = [
            {
                "name": "Schal 1",
                "sku": "SC-100",
                "stock": "8",
            }
        ]
        utils.import_articles(data)
        article = models.Article.objects.get(sku="SC-100")
        self.assertEqual(article.category, self.other)
        self.assertEqual(article.minimum_stock, self.other.default_min_stock)
        self.assertEqual(float(article.price), float(self.other.default_price))

    def test_apply_category_defaults(self):
        article = models.Article.objects.create(
            name="Falscher Schal",
            sku="SC-999",
            category=self.category,
            stock=0,
            minimum_stock=1,
            price=0,
        )
        updated = utils.apply_category_defaults(self.other)
        self.assertEqual(updated, 1)
        article.refresh_from_db()
        self.assertEqual(article.category, self.other)
        self.assertEqual(article.minimum_stock, self.other.default_min_stock)
        self.assertEqual(float(article.price), float(self.other.default_price))

    def test_get_default_minimum_stock(self):
        self.assertEqual(utils.get_default_minimum_stock(self.category), 100)
        self.assertEqual(utils.get_default_minimum_stock(self.other), 20)


class EasybillImporterTestCase(TestCase):
    def setUp(self):
        self.category = models.Category.objects.create(
            name="Sticker", prefix="ST-", default_price=5.0, default_min_stock=100
        )
        self.article = models.Article.objects.create(
            name="Sticker 1",
            sku="ST-001",
            category=self.category,
            stock=10,
            minimum_stock=1,
            price=5.0,
        )

    @patch.dict("os.environ", {"EASYBILL_API_KEY": "test"})
    def test_api_differential(self):
        from core import sales
        from core.easybill import normalize

        importer = EasybillOrderImporter()
        for qty in (2, 3, 3):
            rows = normalize(
                dict(
                    id=123,
                    type="INVOICE",
                    number="EB-1001",
                    items=[dict(id=4, sku="ST-001", quantity=qty)],
                )
            )
            sales.confirm(importer.stage(rows, live=True))
            self.article.refresh_from_db()
            self.assertEqual(self.article.stock, 10 - qty)
        order = models.Order.objects.get(order_number="EB-1001")
        self.assertEqual(order.items.count(), 1)
        self.assertEqual(order.order_quantity, 3)
        self.assertEqual(order.movements.count(), 2)
