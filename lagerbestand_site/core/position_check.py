"""Reconcile grouped quantities and net sales against stored Easybill lines."""

from collections import Counter, defaultdict
from decimal import ROUND_HALF_UP
from itertools import batched

from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET

from . import csvio, grouped, invoice_book, stock
from . import models as m
from .warehouse import page


def cents(value):
    return value.quantize(grouped.CENT, ROUND_HALF_UP)


def compare(row, index, uses, cancelled):
    raw = row["raw"]
    sku = row["sku"]
    keys = [(doc, sku) for doc in row["docs"]]
    net = grouped.decimal_value(raw["net"])
    result = {
        **row,
        "currency": raw["currency"],
        "expected": cents(net),
        "missing": [doc for doc, key in keys if (doc, key) not in index] if sku else [],
        "status": "Prüfen",
    }
    if cancelled.intersection(row["docs"]):
        result["reason"] = "Stornobezug im Ausgangsbuch"
    elif not sku or row["kind"] != "Ware":
        result["reason"] = "Keine eindeutige Verkaufs-SKU"
    elif raw.get("sku") and raw.get("number") and raw["sku"] != raw["number"]:
        result["reason"] = "Abweichende SKU-Felder"
    elif row["quantity"] <= 0 or net < 0:
        result["reason"] = "Nullmenge oder Gutschrift"
    elif any(uses[key] > 1 for key in keys):
        result["reason"] = "Mehrere Sammelzeilen für denselben Beleg und dieselbe SKU"
    elif result["missing"]:
        result.update(status="Unvollständig", reason="Beleg oder SKU fehlt")
    else:
        items = [item for key in keys for item in index[key]]
        if any(
            item.order.issue
            or item.order.void
            or item.order.status in stock.REVERSED | {"entwurf", "erstattet"}
            or item.issue
            or item.returned
            or item.kind != "Ware"
            or item.quantity <= 0
            or (item.net is not None and item.net < 0)
            for item in items
        ):
            result["reason"] = "Bestellstatus, Rücklauf oder Positionsart prüfen"
        else:
            result["actual_qty"] = sum(i.quantity for i in items)
            if any(i.currency != result["currency"] for i in items):
                result["reason"] = "Währung fehlt oder weicht ab"
            elif any(i.net is None for i in items):
                result.update(status="Unvollständig", reason="Nettowert fehlt")
            else:
                result["actual"] = cents(sum(i.net for i in items))
                differences = []
                if result["actual_qty"] != row["quantity"]:
                    differences.append("Menge")
                if result["actual"] != result["expected"]:
                    differences.append("Netto")
                result.update(
                    status="Abweichung" if differences else "Passend",
                    reason=" und ".join(differences),
                )
    return result


def reconcile(rows, book):
    docs = {doc for r in rows for doc in r["docs"]}
    uses = Counter((doc, r["sku"]) for r in rows for doc in r["docs"])
    cancelled = (
        {r["doc"] for r in book.rows if r["kind"] == "STORNO"} if book else set()
    )
    index, orders = defaultdict(list), {}
    items = m.OrderItem.objects.only(
        "order_id", "sku", "quantity", "net", "currency", "returned", "kind", "issue"
    )
    query = (
        m.Order.objects.filter(source="Easybill")
        .only("order_number", "document_key", "status", "issue", "void")
        .prefetch_related(Prefetch("items", queryset=items))
    )
    # Limit SQL parameters for both order and item lookups on large exports.
    for batch in batched(docs, 500):
        for order in query.filter(order_number__in=batch):
            doc = order.order_number
            if order.document_key != "easybill:" + doc:
                continue
            orders[doc] = order.pk
            for item in order.items.all():
                index[doc, item.sku].append(item)
    results = [compare(row, index, uses, cancelled) for row in rows]
    for (doc, sku), lines in sorted(index.items()):
        if sku and (doc, sku) not in uses and any(i.kind == "Ware" for i in lines):
            results.append(
                {
                    "docs": [doc],
                    "sku": sku,
                    "status": "Zusätzlich",
                    "reason": "Verkaufs-SKU nur in Einzelpositionen",
                }
            )
    return results, orders, len(docs)


def export_rows(lines):
    yield [
        "Zeile",
        "SKU",
        "Belege",
        "Ergebnis",
        "Grund",
        "Belege ohne Treffer",
        "Anzahl Sammelposten",
        "Anzahl Einzelpositionen",
        "Netto Sammelposten",
        "Netto Einzelpositionen",
        "Währung",
    ]
    for row in lines:
        yield [
            row.get("i", ""),
            row["sku"],
            ", ".join(row["docs"]),
            row["status"],
            row["reason"],
            ", ".join(row.get("missing", [])),
            row.get("quantity", ""),
            row.get("actual_qty", ""),
            row.get("expected", ""),
            row.get("actual", ""),
            row.get("currency", ""),
        ]


@require_GET
def detail(req, pk):
    run = get_object_or_404(m.ImportRun, pk=pk, source=grouped.SOURCE)
    book = m.ImportRun.objects.filter(
        source=invoice_book.SOURCE, pk=run.options.get("book")
    ).first()
    results, orders, total = reconcile(run.rows, book)
    counts = Counter(r["status"] for r in results)
    status = req.GET.get("status")
    query = req.GET.get("q", "").strip().casefold()
    selected = [
        r
        for r in results
        if (not status or r["status"] == status)
        and (
            not query
            or query in r["sku"].casefold()
            or any(query in doc.casefold() for doc in r["docs"])
        )
    ]
    if "export" in req.GET:
        stock.require(req.user, "export_data")
        stock.audit(req.user, f"Sammelposten #{pk} · Positionsabgleich exportiert")
        return csvio.csv_response(f"positionsabgleich-{pk}", export_rows(selected))
    current = page(req, selected, 50)
    for row in current:
        missing = set(row.get("missing", []))
        row["links"] = [(d, orders.get(d), d in missing) for d in row["docs"]]
    return render(
        req,
        "core/position_check.html",
        {
            "run": run,
            "book": book,
            "page_obj": current,
            "total": total,
            "found": len(orders),
            "counts": dict(counts),
            "matched": counts["Passend"],
            "difference": counts["Abweichung"],
            "extra": counts["Zusätzlich"],
        },
    )
