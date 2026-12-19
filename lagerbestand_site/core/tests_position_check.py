from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse

from . import csvio, grouped, invoice_book, position_check, sales
from . import models as m


def line(docs, sku="A50", quantity=3, net="20.0000000000001"):
    return {
        "i": 2,
        "sku": sku,
        "docs": docs,
        "quantity": quantity,
        "kind": "Ware",
        "raw": {"currency": "EUR", "net": net, "sku": sku},
    }


class PositionTests(TestCase):
    def setUp(self):
        self.user = m.User.objects.create(username="test", is_superuser=True)
        self.client.force_login(self.user)
        self.row = line(["001", "002"])
        self.run = m.ImportRun.objects.create(source=grouped.SOURCE, rows=[self.row])
        self.url = reverse("position_check", args=[self.run.pk])
        self.orders = {}
        for doc in self.row["docs"]:
            self.orders[doc] = m.Order.objects.create(
                order_number=doc,
                source="Easybill",
                document_key="easybill:" + doc,
                live=False,
            )
        self.first = self.orders["001"].items.create(
            sku="A50", quantity=2, net=10, currency="EUR"
        )
        self.last = self.orders["002"].items.create(
            sku="A50", quantity=1, net=10, currency="EUR"
        )

    def results(self, *rows, book=None):
        with self.assertNumQueries(2):
            return position_check.reconcile(rows or [self.row], book)[0]

    def test_exact_uses_packages_and_rounds_once_without_mutation(self):
        self.first.quantity = 1
        self.first.net = "5.004"
        self.first.save()
        self.orders["001"].items.create(
            sku="A50", quantity=1, net="4.996", currency="EUR"
        )
        for _ in range(2):
            r = self.client.get(self.url)
            self.assertContains(r, "3 / 3")
            self.assertContains(
                r, reverse("order_detail", args=[self.orders["001"].pk])
            )
            self.assertEqual(r.context["matched"], 1)
        self.assertEqual(m.OrderItem.objects.count(), 3)
        self.assertFalse(m.Movement.objects.exists())
        self.assertEqual(self.client.post(self.url).status_code, 405)

    def test_disjoint_groups_and_ambiguous_reuse(self):
        a, b = line(["001"], quantity=2, net="10"), line(["002"], quantity=1, net="10")
        self.assertEqual([r["status"] for r in self.results(a, b)], ["Passend"] * 2)
        for r in self.results(self.row, a, b):
            self.assertEqual(r["status"], "Prüfen")
            self.assertNotIn("actual", r)

    def test_missing_and_additional_sku_filters_export(self):
        self.last.sku = "B"
        self.last.save()
        missing, extra = self.results()
        self.assertEqual(missing["missing"], ["002"])
        self.assertNotIn("actual", missing)
        self.assertEqual(extra["status"], "Zusätzlich")
        r = self.client.get(self.url, {"status": "Zusätzlich", "q": "b", "export": 1})
        self.assertContains(r, ";B;002;")
        self.assertNotContains(r, "A50")
        self.assertEqual(
            self.client.get(self.url, {"q": "001"}).context["page_obj"].paginator.count,
            1,
        )

    def test_missing_foreign_or_unkeyed_doc_never_matches(self):
        for changes in (
            {"source": "Manuell"},
            {"source": "Easybill", "document_key": "easybill:2"},
        ):
            m.Order.objects.filter(order_number="002").update(**changes)
            self.assertEqual(self.results()[0]["status"], "Unvollständig")

    def test_amount_currency_and_quantity(self):
        self.assertEqual(
            self.results(line(["001", "002"], quantity=2, net="19.99"))[0]["reason"],
            "Menge und Netto",
        )
        for changes, status in [
            ({"net": None}, "Unvollständig"),
            ({"net": 10, "currency": "USD"}, "Prüfen"),
            ({"currency": "EUR", "returned": 1}, "Prüfen"),
            ({"returned": 0, "issue": "SKU"}, "Prüfen"),
            ({"issue": "", "kind": "Gutschrift"}, "Prüfen"),
        ]:
            m.OrderItem.objects.filter(pk=self.first.pk).update(**changes)
            self.assertEqual(self.results()[0]["status"], status)

    def test_cancellation_and_unresolved_data(self):
        book = m.ImportRun.objects.create(
            source=invoice_book.SOURCE, rows=[{"doc": "001", "kind": "STORNO"}]
        )
        self.run.options = {"book": book.pk}
        self.run.save()
        self.assertContains(self.client.get(self.url), "Stornobezug im Ausgangsbuch")
        self.assertEqual(
            self.client.get(reverse("position_check", args=[book.pk])).status_code, 404
        )
        self.row["raw"]["number"] = "OTHER"
        self.assertEqual(self.results()[0]["reason"], "Abweichende SKU-Felder")
        self.row["raw"].pop("number")
        m.Order.objects.filter(pk=self.first.order_id).update(void=True)
        self.assertEqual(self.results()[0]["status"], "Prüfen")

    def test_rights(self):
        self.user.is_superuser = False
        self.user.save()
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.user.user_permissions.add(
            *Permission.objects.filter(codename__in=["manage_imports", "view_finance"])
        )
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(self.client.get(self.url, {"export": 1}).status_code, 403)

    def test_large_reference_list(self):
        docs = [str(n).zfill(3) for n in range(1, 1502)]
        results, orders, count = position_check.reconcile([line(docs)], None)
        self.assertEqual((len(orders), count), (2, 1501))
        self.assertEqual(results[0]["missing"], docs[2:])

    def test_detailed_csv_repeat_import_compares_packages_not_units(self):
        article = m.Article.objects.create(
            name="Test", sku="TEST", category=m.Category.objects.create(name="Test")
        )
        m.Variant.objects.create(sku="TEST50", article=article, multiplier=50)
        rows = [
            ["Nummer", "Anzahl", "Dokumentennummer", "Nettoumsatz", "Währung"],
            ["TEST50", "2", "D1", "10.00", "EUR"],
            ["TEST50", "1", "D2", "10.00", "EUR"],
        ]
        for _ in range(2):
            run = m.ImportRun.objects.create(
                rows=rows,
                source="CSV",
                state="Vorschau",
                options={
                    "mapping": csvio.mapping(rows[0], False),
                    "net": "line",
                    "live": False,
                },
            )
            run.result = sales.plan(run)[0]
            run.save()
            sales.confirm(run)
            result = self.results(line(["D1", "D2"], sku="TEST50"))[0]
            self.assertEqual(result["status"], "Passend")
            self.assertEqual(result["actual_qty"], 3)
            self.assertEqual(m.OrderItem.objects.filter(sku="TEST50").count(), 2)
        self.assertFalse(m.Movement.objects.exists())
