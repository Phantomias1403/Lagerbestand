import tempfile
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch
from zipfile import ZipFile

from django.contrib.auth.models import Permission
from django.core.exceptions import PermissionDenied
from django.core.management import call_command
from django.db import connections
from django.test import TestCase, TransactionTestCase, skipUnlessDBFeature
from django.utils import timezone

from . import backup, reports, sales, stock
from . import models as m
from .easybill import EasybillApiError, EasybillOrderImporter, normalize


class ReportTests(TestCase):
    def setUp(self):
        self.cat = m.Category.objects.create(name="Test")
        self.a = m.Article.objects.create(
            sku="X",
            name="A",
            unit="Sticker",
            category=self.cat,
            stock=120,
            cost=Decimal(".025"),
            lead_days=7,
            target_days=30,
            minimum_stock=30,
            minimum_order=60,
        )
        m.Variant.objects.create(article=self.a, sku="X50", multiplier=50)
        self.order = m.Order.objects.create(
            external_order_date=timezone.now(), marketplace="etsy"
        )
        self.i = m.OrderItem.objects.create(
            order=self.order, sku="X50", quantity=2, net=10, tax="1.90", currency="EUR"
        )
        stock.sync(self.order)

    def test_metrics_and_coverage(self):
        data = reports.stats({})
        self.assertEqual(data["value"], Decimal(".5"))
        self.assertEqual(data["revenue"]["EUR"]["gross"], Decimal("11.90"))
        self.assertEqual(data["revenue"]["EUR"]["margin"], Decimal("7.50"))
        self.assertEqual(data["physical"], [("X", 100)])
        self.assertEqual(reports.prices(self.a)["EUR"]["average"], Decimal(".10"))
        a = next(reports.demand(m.Article.objects.all(), 10, True))
        self.assertEqual((a.rate, a.days, a.suggest), (10, 2, 380))
        a = next(reports.demand(m.Article.objects.all(), 10, False))
        self.assertEqual((a.rate, a.days, a.suggest), (None, None, 60))
        self.order.external_order_date = None
        self.order.save()
        self.assertEqual(reports.stats({})["undated"], 1)
        self.assertEqual(reports.stats({"start": "2020-01-01"})["documents"], 0)

    def test_permissions_and_search(self):
        staff = m.User.objects.create(username="staff", is_staff=True)
        self.assertEqual(self.client.get("/articles/").status_code, 302)
        self.client.force_login(staff)
        for url in [
            "/settings/backup/",
            "/orders/",
            "/export/articles/",
            "/inventory/",
            "/import/",
            "/settings/api-imports/",
            "/rules/",
        ]:
            self.assertEqual(self.client.get(url).status_code, 403)
        with self.assertRaises(PermissionDenied):
            stock.move(self.a, "A", 5, "Korrektur", "x", staff)
        self.assertNotContains(self.client.get(f"/article/{self.a.pk}/"), "Netto")
        staff.user_permissions.add(
            Permission.objects.get(
                codename="add_movement", content_type__app_label="core"
            )
        )
        self.assertEqual(
            self.client.get(f"/article/{self.a.pk}/movement/").status_code, 200
        )
        m.Article.objects.bulk_create(
            [
                m.Article(
                    name="Test",
                    sku=f"S{i}",
                    category=self.cat,
                    location_primary=f"R{i}",
                )
                for i in range(3500)
            ]
        )
        self.assertContains(self.client.get("/articles/?search=R3399"), "S3399")
        self.assertContains(
            self.client.get("/articles/?search=X50"), f"/article/{self.a.pk}/"
        )

    def test_stale_preview_and_rollback(self):
        run = m.ImportRun.objects.create(
            filename="a",
            source="API",
            state="Vorschau",
            options={"live": True},
            rows=[dict(document="test", sku="X", quantity="1")],
        )
        run.result = sales.plan(run)[0]
        run.save()
        stock.move(self.a, "A", 5, "Wareneingang", "x", None)
        with self.assertRaises(ValueError):
            sales.confirm(run)
        with (
            patch("core.stock.post", side_effect=ValueError("test")),
            self.assertRaises(ValueError),
        ):
            sales.confirm(run, automatic=True)
        self.assertEqual(m.Order.objects.count(), 1)


class SnapshotTests(TestCase):
    def test_restore_empty(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            self.settings(
                MEDIA_ROOT=Path(tmp) / "media", BACKUP_ROOT=Path(tmp) / "backups"
            ),
        ):
            media = Path(tmp) / "media"
            media.mkdir()
            (media / "test.txt").write_text("ok")
            user = m.User.objects.create(username="A", password="must-not-leak")
            category = m.Category.objects.create(name="Test")
            a = m.Article.objects.create(sku="X", category=category)
            archive = backup.snapshot()
            self.assertNotIn(
                "must-not-leak",
                ZipFile(BytesIO(archive)).read("warehouse.json").decode(),
            )
            path = Path(tmp) / "data.zip"
            path.write_bytes(archive)
            user.delete()
            a.delete()
            category.delete()
            with self.settings(MEDIA_ROOT=Path(tmp) / "restored"):
                call_command("restore_snapshot", str(path), confirm_empty=True)
            self.assertEqual((Path(tmp) / "restored/test.txt").read_text(), "ok")
            self.assertFalse(m.User.objects.get(username="A").has_usable_password())
            self.assertTrue(m.Article.objects.filter(sku="X").exists())


@patch.dict("os.environ", {"EASYBILL_API_KEY": "test"})
class APIQuality(TestCase):
    def test_network_and_pagination(self):
        client = EasybillOrderImporter()
        doc = dict(type="INVOICE", number="X", items=[{"number": "Y", "quantity": 1}])
        with (
            patch.object(
                client.client, "list_documents", side_effect=[[{"id": 1}], [{"id": 2}]]
            ),
            patch.object(
                client.client,
                "get_document",
                side_effect=[doc, EasybillApiError("interrupted")],
            ),
        ):
            with self.assertRaises(EasybillApiError):
                client.import_latest_orders(limit_per_page=1)
        self.assertFalse(m.Order.objects.exists())
        self.assertEqual(normalize(dict(doc, is_draft=True)), [])
        self.assertEqual(normalize(dict(doc, type="OFFER")), [])
        ok = Mock(status_code=200)
        ok.json.return_value = {"items": []}
        with (
            patch(
                "core.easybill.requests.request",
                side_effect=[Mock(status_code=429, headers={"Retry-After": "4"}), ok],
            ),
            patch("core.easybill.time.sleep") as sleep,
        ):
            client.client.list_documents()
            sleep.assert_called_with(4)


class ParallelTests(TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_concurrent_entries(self):
        category = m.Category.objects.create(name="Test")
        a = m.Article.objects.create(category=category, sku="X")

        def receive(i):
            try:
                stock.move(a, "L", i, "Wareneingang", "Test", None)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(receive, range(1, 11)))
        a.refresh_from_db()
        self.assertEqual(a.stock, 55)
        self.assertEqual(a.balances.get(location="L").quantity, 55)
        self.assertEqual(a.movements.count(), 10)
