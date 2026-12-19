"""One standalone financial report per upload. Only metadata can be applied."""

from collections import Counter, defaultdict
from datetime import date, datetime, time
from decimal import Decimal

from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.shortcuts import redirect, render
from django.utils import timezone

from . import csvio, invoice_book, sales, stock
from . import models as m
from .warehouse import page

CHANNELS = dict(m.Order.MARKETPLACE_CHOICES)


def comparison(entry, order, references):
    if entry["issue"]:
        return entry["issue"]
    if entry["reference"] and references.get(entry["reference"]) not in (
        None,
        order.pk if order else None,
    ):
        return "Marktplatzreferenz bereits vergeben"
    if not order:
        return ""
    if order.void or order.status in stock.REVERSED | {"entwurf"}:
        return "Belegstatus prüfen"
    if (
        order.external_order_date
        and timezone.localdate(order.external_order_date).isoformat() != entry["date"]
    ):
        return "Belegdatum widerspricht Bestellung"
    if entry["channel"] and order.marketplace not in ("unbekannt", entry["channel"]):
        return "Abweichender Kanal"
    if (
        order.marketplace_ref
        and entry["reference"]
        and order.marketplace_ref != entry["reference"]
    ):
        return "Abweichende Marktplatzreferenz"
    return invoice_book.mismatch(entry, list(order.items.all()))


def reconcile(rows, lock=False):
    docs = {r["doc"] for r in rows}
    keys = {f"{r['channel']}:{r['ref']}" for r in rows if r["ref"]}
    orders = m.Order.objects.filter(
        Q(order_number__in=docs) | Q(marketplace_ref__in=keys)
    ).order_by("pk")
    if lock:
        orders = orders.select_for_update()
    existing, references = {}, {}
    for order in orders.prefetch_related("items"):
        if (
            order.source == "Easybill"
            and order.document_key == "easybill:" + order.order_number
        ):
            existing[order.order_number] = order
        if order.marketplace_ref:
            references[order.marketplace_ref] = order.pk

    lines, changes = [], []
    for row in rows:
        entry = row.copy()
        entry["channel_name"] = CHANNELS.get(entry["channel"], "Unbekannt")
        order = existing.get(entry["doc"])
        entry["reference"] = (
            f"{entry['channel']}:{entry['ref']}" if entry["ref"] else ""
        )
        entry["order_id"] = order.pk if order else None
        entry["issue"] = comparison(entry, order, references)
        fields = {}
        if entry["issue"]:
            entry["state"] = "Prüfen"
        elif not order:
            entry["state"] = "Ohne Positionen"
        else:
            if not order.external_order_date:
                fields["external_order_date"] = timezone.make_aware(
                    datetime.combine(csvio.day(entry["date"]), time.min)
                )
            if entry["channel"] and order.marketplace == "unbekannt":
                fields["marketplace"] = entry["channel"]
            if entry["reference"] and not order.marketplace_ref:
                fields["marketplace_ref"] = entry["reference"]
            entry["state"] = "Ergänzung" if fields else "Bekannt"
            if fields:
                changes.append((order, fields))
        entry["fields"] = [
            {
                "external_order_date": "Datum",
                "marketplace": "Kanal",
                "marketplace_ref": "Referenz",
            }[key]
            for key in fields
        ]
        lines.append(entry)
    return lines, changes


@transaction.atomic
def apply_metadata(run, user, revision):
    stock.require(user, "manage_imports")
    stock.require(user, "view_finance")
    if run.source != invoice_book.SOURCE:
        raise ValueError("Ausgangsbuch erforderlich")
    lines, changes = reconcile(run.rows, lock=True)
    if not changes or sales.fingerprint(lines) != revision:
        raise ValueError("Abgleich geändert · aktuelle Vorschau prüfen")
    events = []
    for order, fields in changes:
        order.updated_at = timezone.now()
        for key, value in fields.items():
            setattr(order, key, value)
        events.append(
            m.OrderEvent(
                order=order,
                user=user,
                run=run,
                action=f"Belegdaten aus Ausgangsbuch #{run.pk} ergänzt",
            )
        )
    m.Order.objects.bulk_update(
        [o for o, _ in changes],
        ["marketplace", "marketplace_ref", "external_order_date", "updated_at"],
        batch_size=500,
    )
    m.OrderEvent.objects.bulk_create(events)
    stock.audit(user, f"Ausgangsbuch #{run.pk} · {len(changes)} Belege ergänzt")
    return len(changes)


def summarize(lines):
    totals = defaultdict(Counter)
    channels = defaultdict(Counter)
    for row in lines:
        cur = row["currency"]
        values = totals[cur]
        values["net"] += Decimal(row["net"])
        values["tax"] += Decimal(row["tax"] or "0")
        values["gross"] += Decimal(row["gross"])
        values["missing_tax"] += not row["tax"]
        values["rounding"] += row["rounding"]
        group = channels[(cur, CHANNELS.get(row["channel"], "Unbekannt"))]
        group["net"] += Decimal(row["net"])
        group["invoices"] += row["kind"] == "INVOICE"
        group["cancelled"] += row["kind"] == "STORNO"
    return dict(totals), sorted(channels.items())


def series(rows, group):
    fmt = {"week": "%G KW%V", "month": "%Y-%m", "year": "%Y"}.get(group, "%Y-%m-%d")
    values = defaultdict(Counter)
    for row in rows:
        period = date.fromisoformat(row["date"]).strftime(fmt)
        bucket = values[(row["currency"], period)]
        bucket["net"] += Decimal(row["net"])
        bucket["gross"] += Decimal(row["gross"])
        bucket["count"] += 1
    return sorted(values.items())


def detail(req, run):
    if req.method == "POST":
        try:
            if req.POST.get("action") != "enrich":
                raise ValueError("Das Ausgangsbuch erlaubt nur Ergänzungen")
            n = apply_metadata(run, req.user, req.POST.get("revision"))
            messages.success(req, f"{n} Belege ergänzt. Keine Bestandsbuchung.")
        except (ValueError, IntegrityError) as exc:
            messages.error(
                req,
                str(exc) if isinstance(exc, ValueError) else "Konflikt · erneut prüfen",
            )
        return redirect("import_run", run.pk)

    lines, changes = reconcile(run.rows)
    revision = sales.fingerprint(lines)
    g = req.GET
    try:
        start, end = csvio.day(g.get("start")), csvio.day(g.get("end"))
        if start and end and start > end:
            raise ValueError("Beginn liegt nach dem Ende des Zeitraums")
    except ValueError as exc:
        messages.error(req, str(exc))
        return redirect("import_run", run.pk)
    query = g.get("q", "").strip().casefold()
    selected = [
        r
        for r in lines
        if (not query or query in r["doc"].casefold() or query in r["ref"].casefold())
        and (
            not g.get("marketplace")
            or g["marketplace"] == (r["channel"] or "unbekannt")
        )
        and (not g.get("kind") or g["kind"] == r["kind"])
        and (not g.get("state") or g["state"] == r["state"])
        and (not start or r["date"] >= start.isoformat())
        and (not end or r["date"] <= end.isoformat())
    ]
    if "export" in g:
        stock.require(req.user, "export_data")

        def export_rows():
            yield [
                "Art",
                "Dokumentennummer",
                "Datum",
                "Vertriebskanal",
                "Marktplatz-Bestellnummer",
                "Netto",
                "Steuer",
                "Brutto",
                "Währung",
                "Status",
                "Hinweis",
            ]
            for row in selected:
                yield [
                    row["kind"],
                    row["doc"],
                    row["date"],
                    row["channel"],
                    row["ref"],
                    Decimal(row["net"]),
                    Decimal(row["tax"]) if row["tax"] else "",
                    Decimal(row["gross"]),
                    row["currency"],
                    row["state"],
                    row["issue"],
                ]

        stock.audit(req.user, f"Ausgangsbuch #{run.pk} · Abgleich exportiert")
        return csvio.csv_response(f"abgleich-{run.pk}", export_rows())

    totals, channels = summarize(selected)
    return render(
        req,
        "core/invoice_book.html",
        {
            "run": run,
            "revision": revision,
            "changes": len(changes),
            "filtered": len(selected) != len(lines),
            "invoices": sum(r["kind"] == "INVOICE" for r in selected),
            "cancelled": sum(r["kind"] == "STORNO" for r in selected),
            "issues": sum(bool(r["issue"]) for r in selected),
            "channels": channels,
            "periods": series(selected, g.get("group")),
            "totals": totals,
            "page_obj": page(req, selected, 100),
            "states": ["Ohne Positionen", "Prüfen", "Ergänzung", "Bekannt"],
            "sources": [
                pair for pair in m.Order.MARKETPLACE_CHOICES if pair[0] != "easybill"
            ],
        },
    )
