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

    def test_credit_conflict_boundary_and_recheck(self):
        other = m.Article.objects.create(sku="SECOND", category=self.cat)
        row = self.rows[1].copy()
        row[3] = other.sku
        conflict = self.run_import([self.rows[0], row], True)
        item = conflict.items.get()
        self.assertIn("Beide", item.issue)
        stock.sync(item.order, refresh=True)
        self.assertFalse(item.movements.exists())
        row[2] = "-1"
        row[5] = "G-1"
        row[13] = "-5"
        credit = self.run_import([self.rows[0], row], True)
        self.assertEqual(credit.items.get().kind, "Gutschrift")
        self.assertFalse(m.Movement.objects.exists())
        row = self.rows[1].copy()
        row[5] = "CUT"
        cut = self.run_import([self.rows[0], row], True, cutoff="2026-03-01")
        self.assertFalse(cut.items.get().order.live)

    def test_api_complements_csv(self):
        from .easybill import normalize

        self.run_import(self.rows[:2], True)
        rows = normalize(
            dict(
                type="INVOICE",
                number="DEMO-01",
                id=4,
                document_date="2026-02-04",
                items=[dict(id=100, number="TEST-A50", quantity=2)],
            )
        )
        run = m.ImportRun.objects.create(
            source="API", rows=rows, state="Vorschau", options={"live": True}
        )
        sales.confirm(run, automatic=True)
        self.assertEqual(m.Order.objects.count(), 1)
        self.assertEqual(m.Order.objects.get().api_id, "4")
        self.assertEqual(m.OrderItem.objects.get().net, Decimal("10"))
        self.base.refresh_from_db()
        self.assertEqual(self.base.stock, 900)

    def test_paid_only_and_duplicate_reference(self):
        def confirm(rows):
            run = m.ImportRun.objects.create(
                source="API",
                rows=rows,
                state="Vorschau",
                options={"live": True, "paid_only": True},
            )
            return sales.confirm(run, automatic=True)

        row = dict(
            document="D", sku=self.base.sku, quantity="1", channel="amazon", ref="T-1"
        )
        confirm([row])
        self.assertFalse(m.Order.objects.get().live)
        confirm([{**row, "paid": True}])
        self.base.refresh_from_db()
        self.assertEqual(self.base.stock, 999)
        row.update(ref="T-2", paid=True)
        result = confirm([{**row, "document": n} for n in ("A", "B")])
        self.assertEqual(result.result["counts"]["Klärfall"], 2)
        self.assertEqual(m.Order.objects.count(), 1)
