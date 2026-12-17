from decimal import Decimal
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from . import csvio, sales, stock
from . import models as m


class SalesTests(TestCase):
    def setUp(self):
        self.cat = m.Category.objects.create(name="Test", prefix="TEST-")
        self.base = m.Article.objects.create(
            sku="TEST-A", name="A", category=self.cat, stock=1000, cost="0.03"
        )
        m.Variant.objects.create(sku="TEST-A50", article=self.base, multiplier=50)
        self.rows = csvio.read_csv(
            SimpleUploadedFile(
                "test.csv",
                (Path(__file__).parents[2] / "docs/easybill.csv").read_bytes(),
            )
        )
        self.options = {
            "mapping": csvio.mapping(self.rows[0], False),
            "net": "line",
            "tax": "line",
        }

    def run_import(self, rows, live=False, **options):
        run = m.ImportRun.objects.create(
            rows=rows,
            source="CSV",
            state="Vorschau",
            filename="test.csv",
            options={**self.options, "live": live, **options},
        )
        run.result = sales.plan(run)[0]
        run.save()
        return sales.confirm(run)

    def test_analysis_overlap_repeated_lines_and_undo(self):
        rows = [*self.rows[:2], self.rows[1], *self.rows[2:]]
        self.run_import(rows)
        self.assertEqual(m.Order.objects.count(), 4)
        self.assertEqual(m.OrderItem.objects.count(), 6)
        self.assertEqual(m.Article.objects.count(), 1)
        self.assertFalse(m.Movement.objects.exists())
        self.assertEqual(m.OrderItem.objects.first().net, Decimal("10"))
        self.assertFalse(m.Order.objects.exclude(external_order_date=None).exists())
        run = self.run_import(rows, True)
        self.run_import(rows, True)
        partial = self.run_import(rows[:2], True)
        self.assertEqual(partial.result["counts"]["Klärfall"], 1)
        self.base.refresh_from_db()
        self.assertEqual(self.base.stock, 800)
        sales.undo(run, None)
        self.base.refresh_from_db()
        self.assertEqual(self.base.stock, 1000)

    def test_live_clarify_and_dependency(self):
        run = self.run_import(self.rows, True)
        order = m.Order.objects.get(order_number="DEMO-02")
        self.assertTrue(order.issue)
        m.Variant.objects.create(sku="TEST-B", article=self.base, multiplier=2)
        stock.sync(order, refresh=True)
        self.base.refresh_from_db()
        self.assertEqual(self.base.stock, 898)
        with self.assertRaises(ValueError):
            sales.undo(run, None)

    def test_new_undo(self):
        run = self.run_import(self.rows, True)
        sales.undo(run, None)
        self.base.refresh_from_db()
        self.assertEqual(self.base.stock, 1000)
        self.assertFalse(m.Order.objects.filter(void=False).exists())

    def test_invalid_and_missing(self):
        csvio.import_articles([{"sku": "TEST-A", "name": "Änderung", "stock": ""}])
        for raw in [{"sku": "TEST-A", "stock": "abc"}, {"sku": "unknown"}, {"sku": ""}]:
            with self.assertRaises(ValueError):
                csvio.import_articles([raw])
        self.base.refresh_from_db()
        self.assertEqual(self.base.stock, 1000)
        self.assertEqual(self.base.cost, Decimal("0.03"))
        self.rows[1][2] = "0,5"
        with self.assertRaises(ValueError):
            self.run_import(self.rows, True)
        self.assertFalse(m.Order.objects.exists())

    def test_formats(self):
        self.assertEqual(csvio.number("1.234,56"), Decimal("1234.56"))
        self.assertEqual(csvio.number("1,234.56"), Decimal("1234.56"))
        self.assertEqual(csvio.number("0.055"), Decimal(".055"))
        with self.assertRaises(ValueError):
            csvio.number("1.000")
        self.assertEqual(
            csvio.read_csv(SimpleUploadedFile("x", 'A,B\n"Ä,Ö",5'.encode("cp1252")))[1][
                0
            ],
            "Ä,Ö",
        )

    def test_large_export(self):
        rows = [self.rows[0]]
        for i in range(11665):
            row = self.rows[1].copy()
            row[5] = str(i // 5)
            rows.append(row)
        self.run_import(rows)
        self.assertEqual(m.OrderItem.objects.count(), 11665)
