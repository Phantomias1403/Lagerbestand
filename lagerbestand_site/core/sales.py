"""Document-level matching shared by CSV, the read-only API and reprocessing."""

import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import datetime, time
from decimal import Decimal

from django.db import connection, transaction
from django.db.models import Q
from django.utils import timezone

from . import models as m
from . import grouped, invoice_book, stock
from .csvio import SALES, day, import_articles, integer, mapped, master_plan, number


def fingerprint(data):
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, default=str).encode()
    ).hexdigest()


def amount(raw, mode, quantity, units, style):
    if not mode:
        return None
    value = number(raw, style, precision=16)
    if value is None:
        return None
    if mode == "package":
        value *= quantity
    if mode == "unit":
        if not units:
            return None
        value *= units * quantity
    # Keep the original value in item.raw and round only at the model boundary.
    if value.as_tuple().exponent < -6 and abs(value) < 10**14:
        value = value.quantize(Decimal("0.000001"))
    if abs(value) >= 10**14:
        raise ValueError("Zeilenwert zu groß")
    return value


def line(row, options, catalog):
    style = options.get("style", "auto")
    sku = row.get("sku", "")
    alt = row.get("number", "")
    q = integer(row.get("quantity"), style)
    title = row.get("title") or row.get("description", "")
    currency = row.get("currency", "").upper()
    if len(currency) > 8 or max(len(sku), len(alt)) > 128:
        raise ValueError("SKU oder Währung zu lang")
    item = m.OrderItem(
        raw=row, description=title, quantity=q, sku=alt or sku, currency=currency
    )
    parts = []
    candidates = {}
    for candidate in dict.fromkeys([alt, sku]):
        if not candidate:
            continue
        try:
            candidates[candidate] = catalog.resolve(candidate)
        except ValueError as exc:
            item.issue = str(exc)
    if q <= 0 or row.get("type", "").lower() in ("credit", "gutschrift", "credit_note"):
        item.kind = "Gutschrift"
        item.issue = "Gutschrift · Warenrücklauf separat prüfen"
    elif re.search(
        r"^(versand(kosten)?|porto|rabatt|gebühr(en)?|skonto|druckleistung|individueller druck)\b",
        title,
        re.I,
    ):
        item.kind = title.split()[0][:32]
        item.issue = ""
    elif (row.get("net") or "").startswith("-"):
        item.kind = "Gutschrift"
        item.issue = "Negativer Wert · Warenrücklauf prüfen"
    elif len(candidates) == 1:
        item.sku, result = next(iter(candidates.items()))
        item.article, item.rule, item.distribute = (
            result.article,
            result.rule,
            result.distribute,
        )
        parts = result.parts
        item.issue = ""
    elif len(candidates) > 1:
        item.issue = "Beide Nummern bekannt · Mapping klären"
    else:
        item.issue = item.issue or "SKU fehlt"
    units = sum(p.units for p in parts)
    if units * abs(q) > 2147483647:
        raise ValueError("Physische Menge zu groß")
    item.net = amount(row.get("net"), options.get("net"), q, units, style)
    item.tax = amount(row.get("tax"), options.get("tax"), q, units, style)
    if item.kind == "Gutschrift" and item.net is not None and item.net > 0:
        item.issue = "Gutschrift · Vorzeichen prüfen"
        item.net = item.tax = None
    if item.net is not None and q:
        item.unit_price = (item.net / q).quantize(Decimal("0.000001"))
    for name in ("cost", "profit"):
        if options.get(name):
            value = amount(row.get(name), options[name], q, units, style)
            if value is not None and (value or options.get("zero_cost")):
                item.raw = {**item.raw, name + "_confirmed": str(value)}
    for part in parts:
        part.item = item
    return item, parts


def document(row, opts):
    doc = row.get("document", "")
    if "," in doc:
        raise ValueError(
            "Mehrere Belege in einer Zeile · als Sammelposten neu hochladen"
        )
    if not doc or len(doc) > 100:
        raise ValueError("Dokumentennummer fehlt oder ist zu lang")
    channel = (row.get("channel") or opts.get("channel") or "unbekannt").lower()
    if channel not in dict(m.Order.MARKETPLACE_CHOICES) or channel == "easybill":
        channel = "unbekannt"
    ref = row.get("ref")
    if ref and (len(ref) > 100 or channel == "unbekannt"):
        raise ValueError(
            "Marktplatzbezug braucht einen belegten Kanal und max. 100 Zeichen"
        )
    sold = day(row.get("date") or opts.get("date"))
    cutoff = day(opts.get("cutoff"))
    live = bool(
        opts.get("live")
        and (not cutoff or (sold and sold >= cutoff))
        and (not opts.get("paid_only") or row.get("paid"))
    )
    o = m.Order(
        order_number=doc,
        document_key="easybill:" + doc,
        api_id=row.get("api_id") or None,
        marketplace_ref=f"{channel}:{ref}" if ref else None,
        marketplace=channel,
        period_start=day(opts.get("start")),
        period_end=day(opts.get("end")),
        external_order_date=timezone.make_aware(datetime.combine(sold, time.min))
        if sold
        else None,
        source="Easybill",
        live=live,
        status="bezahlt" if row.get("paid") else "offen",
    )
    if cutoff and not sold and opts.get("live"):
        o.issue = "Stichtag · Datum fehlt"
    return o


def match(old, order, lines):
    if old.source != "Easybill" or old.document_key != order.document_key:
        return "Identität oder Folgebeleg prüfen"
    if old.api_id and order.api_id and old.api_id != order.api_id:
        return "Abweichende API-ID"
    if (
        old.marketplace_ref
        and order.marketplace_ref
        and old.marketplace_ref != order.marketplace_ref
    ):
        return "Abweichende Marktplatzreferenz"
    if (
        old.marketplace not in ("unbekannt", order.marketplace)
        and order.marketplace != "unbekannt"
    ):
        return "Abweichender Kanal"
    if (
        old.external_order_date
        and order.external_order_date
        and timezone.localdate(old.external_order_date)
        != timezone.localdate(order.external_order_date)
    ):
        return "Abweichendes Datum"
    prior = list(old.items.all())
    if len(prior) != len(lines):
        return "Teilbeleg oder neue Positionen"
    keyed = {i.raw.get("line_id"): i for i in prior if i.raw.get("line_id")}
    used = set()
    pairs = []
    for item, parts in lines:
        lid = item.raw.get("line_id")
        if lid and lid in keyed:
            found = keyed[lid]
        else:
            found = next(
                (
                    x
                    for x in prior
                    if x.pk not in used
                    and x.sku == item.sku
                    and x.quantity == item.quantity
                    and (x.sku or x.description == item.description)
                    and (not lid or not x.raw.get("line_id"))
                    and (x.net is None or item.net is None or x.net == item.net)
                    and (
                        not x.currency
                        or not item.currency
                        or x.currency == item.currency
                    )
                ),
                None,
            )
        if not found or found.pk in used:
            return "Positionsidentität oder Werte prüfen"
        used.add(found.pk)
        if (
            found.kind != item.kind or (found.issue and not item.issue)
        ) and found.kind != "Nichtlager":
            return "Geänderte Zuordnung · am Beleg klären"
        if found.sku != item.sku or (
            found.currency and item.currency and found.currency != item.currency
        ):
            return "Geänderte SKU oder Währung"
        pairs.append((found, item, parts))
    return pairs


def supplement_groups(groups, supplement, summary):
    """Enrich existing invoices only. Disagreement blocks confirmation."""
    records = supplement["records"]
    matches = records.keys() & groups.keys()
    summary["coverage"] = {
        "matched": len(matches),
        "missing": len(groups) - len(matches),
        "unused": len(records) - len(matches),
    }
    if not matches:
        summary["errors"].append(
            "Belegdatei · keine übereinstimmenden Dokumentennummern"
        )
    for doc, positions in groups.items():
        if doc not in records:
            continue
        for i, row in positions:
            for field, value in records[doc].items():
                current = row.get(field)
                if current:
                    if field == "channel":
                        current = current.lower()
                    elif field == "date":
                        try:
                            current = day(current).isoformat()
                        except ValueError:
                            pass  # The document validator also reports invalid dates.
                    if current != value:
                        summary["errors"].append(
                            f"{doc} · Zeile {i} · {SALES[field]} widerspricht der Belegdatei"
                        )
                        continue
                row[field] = value


def plan(run, lock=False, progress=None):
    if run.source in {grouped.SOURCE, invoice_book.SOURCE}:
        raise ValueError("Auswertungen sind keine Lagerbuchungen")
    opts = run.options
    summary = {
        "counts": Counter(),
        "errors": [],
        "lines": [],
        "changes": {},
        "warnings": [],
    }
    if run.source == "Artikel":
        for i, a, delta, error in master_plan(
            mapped(run), opts.get("style", "auto"), lock
        ):
            if progress and i % 50 == 0:
                progress("Artikel geprüft", i - 1)
            if error:
                summary["errors"].append(f"Zeile {i} · {error}")
            else:
                status = "Neu" if not a.pk else "Aktualisiert"
                summary["counts"][status] += 1
                summary["lines"].append(
                    dict(
                        i=i,
                        sku=a.sku,
                        title=a.name,
                        state=status,
                        quantity=a.stock + delta,
                        detail=f"{a.category.name} · {a.location_primary} · {a.location_secondary} · Δ {delta}",
                    )
                )
                summary["changes"][a.sku] = [a.stock, delta]
        return summary, []
    catalog = stock.Catalog()
    groups = defaultdict(list)
    for i, r in enumerate(mapped(run), 2):
        groups[r.get("document", "")].append((i, r))
    checks = opts.get("supplement", {}).get("checks")
    if opts.get("supplement"):
        supplement_groups(groups, opts["supplement"], summary)
    qs = m.Order.objects.order_by("pk")
    if lock:
        qs = qs.select_for_update()
    existing = {}
    refs = {}
    api = {}
    legacy = set()
    # Load and lock only potentially matching documents, including references
    # to invoices with a different number.
    api_ids = {
        row.get("api_id")
        for lines in groups.values()
        for _, row in lines
        if row.get("api_id")
    }
    references = {
        f"{(row.get('channel') or opts.get('channel') or '').lower()}:{row['ref']}"
        for lines in groups.values()
        for _, row in lines
        if row.get("ref")
    }
    identities = (
        Q(order_number__in=list(groups))
        | Q(api_id__in=api_ids)
        | Q(marketplace_ref__in=references)
    )
    for old in qs.filter(identities).prefetch_related("items__parts__article"):
        if old.source != "Easybill":
            legacy.add(old.order_number)
        else:
            existing[old.order_number] = old
            if old.marketplace_ref:
                refs[old.marketplace_ref] = old.pk
            if old.api_id:
                api[old.api_id] = old.pk
    ref_counts = Counter()
    for lines in groups.values():
        first = lines[0][1]
        if first.get("ref"):
            ref_counts[(first.get("channel") or opts.get("channel"), first["ref"])] += 1
    ops = []
    location_changes = Counter()
    for idx_doc, (doc, rows) in enumerate(groups.items(), 1):
        if progress and idx_doc % 50 == 0:
            progress("Belege geprüft", idx_doc)
        lines = []
        try:
            order = document(rows[0][1], opts)
            lines = []
            ids = set()
            for i, r in rows:
                if any(
                    r.get(k) != rows[0][1].get(k)
                    for k in ("ref", "channel", "date", "api_id", "type")
                ):
                    raise ValueError("Widersprüchliche Dokumentfelder")
                lid = r.get("line_id")
                if lid and lid in ids:
                    raise ValueError("Doppelte Positions-ID")
                ids.add(lid)
                if r.get("type", "").lower() not in (
                    "",
                    "rechnung",
                    "invoice",
                    "credit",
                    "credit_note",
                    "gutschrift",
                ):
                    raise ValueError("Kein bestätigter Rechnungsbeleg")
                lines.append(line(r, opts, catalog))
        except ValueError as exc:
            summary["errors"].append(
                f"{doc or 'Ohne Beleg'} · Zeile {i if lines else rows[0][0]} · {exc}"
            )
            continue
        old = existing.get(doc)
        reason = ""
        if checks is not None:
            if doc in checks:
                reason = invoice_book.mismatch(checks[doc], [item for item, _ in lines])
            elif opts.get("live"):
                reason = "Im gewählten Ausgangsbuch nicht enthalten"
        first = rows[0][1]
        if (
            first.get("ref")
            and ref_counts[(first.get("channel") or opts.get("channel"), first["ref"])]
            > 1
        ):
            reason = "Mehrere Dokumente mit derselben externen Bestellung"
        if doc in legacy:
            reason = "Altauftrag oder manuellen Beleg prüfen"
        for key, index in ((order.api_id, api), (order.marketplace_ref, refs)):
            if key:
                if key in index and (not old or old.pk != index[key]):
                    reason = "Externe Referenz mehrfach"
                index[key] = old.pk if old else None
        pairs = match(old, order, lines) if old else []
        if isinstance(pairs, str):
            reason = pairs
        status = "Neu"
        if reason:
            status = "Klärfall"
            summary["warnings"].append(f"{doc} · {reason} · keine Änderung")
        elif old:
            status = "Bekannt"
            if old.void:
                status = "Zurückgenommen"
            elif order.live and not old.live:
                status = "Nachbuchung"
            elif any(
                (
                    order.external_order_date and not old.external_order_date,
                    order.api_id and not old.api_id,
                    order.marketplace != "unbekannt" and old.marketplace == "unbekannt",
                    order.marketplace_ref and not old.marketplace_ref,
                    order.status == "bezahlt" and old.status == "offen",
                )
            ):
                status = "Ergänzung"
            if not old.void:
                for prior, item, parts in pairs:
                    if prior.quantity != item.quantity or (
                        prior.net is not None
                        and item.net is not None
                        and prior.net != item.net
                    ):
                        if (
                            not order.live
                            or prior.returned
                            or prior.kind != "Ware"
                            or item.issue
                            or old.status in stock.REVERSED
                        ):
                            status = "Klärfall"
                            summary["warnings"].append(
                                f"{doc} · Änderung manuell prüfen"
                            )
                            break
                        status = "Korrektur"
                    elif status == "Bekannt" and (
                        prior.net is None
                        and item.net is not None
                        or not prior.currency
                        and item.currency
                        or prior.tax is None
                        and item.tax is not None
                    ):
                        status = "Ergänzung"
        summary["counts"][status] += 1
        if status in ("Neu", "Ergänzung", "Korrektur", "Nachbuchung"):
            ops.append((order, lines, old, pairs, status))
        if order.issue:
            summary["warnings"].append(f"{doc} · {order.issue}")
        for idx, (item, parts) in enumerate(lines):
            delta = item.quantity if order.live and status == "Neu" else 0
            if old and not reason:
                prior = pairs[idx][0]
                parts = list(prior.parts.all())
                if (
                    status in ("Korrektur", "Nachbuchung")
                    and old.status not in stock.REVERSED
                ):
                    delta = item.quantity - (
                        prior.quantity if old.live else prior.returned
                    )
            for p in parts:
                a = catalog.articles.get(p.article.sku)
                summary["changes"].setdefault(a.sku, [a.stock, 0])[1] -= p.units * delta
                if delta:
                    location_changes[p.article_id, p.location] -= p.units * delta
            detail = ", ".join(
                f"{p.units * item.quantity} × {p.article.sku} @ {p.location}"
                for p in parts
            )
            n = sum(p.units for p in parts) * item.quantity
            price = (
                str((item.net / n).quantize(Decimal("0.000001")))
                if n and item.net is not None and (len(parts) == 1 or item.distribute)
                else ""
            )
            summary["lines"].append(
                dict(
                    i=rows[idx][0],
                    doc=doc,
                    channel=order.get_marketplace_display(),
                    reference=first.get("ref", ""),
                    sku=item.sku,
                    title=item.description,
                    original=[item.raw.get("sku", ""), item.raw.get("number", "")],
                    quantity=item.quantity,
                    net=str(item.net) if item.net is not None else "",
                    currency=item.currency,
                    price=price,
                    state=status,
                    booking=", ".join(
                        f"{p.article.sku} {(-delta * p.units):+d}" for p in parts
                    )
                    if delta and parts
                    else "Keine Buchung",
                    sold=str(timezone.localdate(order.external_order_date))
                    if order.external_order_date
                    else "",
                    issue=reason or item.issue,
                    detail=detail or item.kind,
                    rule=item.rule,
                )
            )
            if item.issue:
                summary["warnings"].append(
                    f"{doc} · Zeile {rows[idx][0]} · {item.issue}"
                )
    if location_changes:
        balances = {
            (b.article_id, b.location): b.quantity
            for b in m.Balance.objects.filter(
                article_id__in={pk for pk, _ in location_changes}
            )
        }
        names = {a.pk: a.sku for a in catalog.articles.values()}
        for key, delta in location_changes.items():
            after = balances.get(key, 0) + delta
            if after < 0:
                summary["warnings"].append(
                    f"Fehlbestand {names[key[0]]} am Ort {key[1]} · {after}"
                )
    for sku, (have, delta) in summary["changes"].items():
        if have + delta < 0:
            summary["warnings"].append(f"Fehlbestand {sku} · {have + delta}")
    return summary, ops


def insert(model, objects):
    if connection.features.can_return_rows_from_bulk_insert:
        model.objects.bulk_create(objects, batch_size=500)
    else:
        for obj in objects:
            obj.save(force_insert=True)


def apply_sales(run, ops, user):
    orders, items, allocations, events, entries = [], [], [], [], []
    for order, lines, old, pairs, status in ops:
        if old:
            old.live |= order.live
            old.external_order_date = (
                old.external_order_date or order.external_order_date
            )
            old.api_id = old.api_id or order.api_id
            old.marketplace_ref = old.marketplace_ref or order.marketplace_ref
            if old.marketplace == "unbekannt":
                old.marketplace = order.marketplace
            if old.status == "offen":
                old.status = order.status
            for prior, item, _ in pairs:
                if item.net is not None:
                    prior.unit_price, prior.net = item.unit_price, item.net
                if item.tax is not None:
                    prior.tax = item.tax
                prior.currency = prior.currency or item.currency
                if prior.quantity != item.quantity:
                    if item.net is None:
                        prior.net = prior.unit_price = None
                    if item.tax is None:
                        prior.tax = None
                prior.quantity = item.quantity
                if item.raw.get("line_id") and not prior.raw.get("line_id"):
                    prior.raw = {**prior.raw, "line_id": item.raw["line_id"]}
                prior.save()
            old.order_quantity = sum(
                max(0, item.quantity) for item, _ in lines if item.kind == "Ware"
            )
            old.save()
            stock.sync(old, user, run=run, reason=status)
            continue
        orders.append(order)
        issues = {order.issue} if order.issue else set()
        for item, parts in lines:
            item.order, item.run = order, run
            items.append(item)
            if item.issue:
                issues.add(item.issue)
            if item.kind == "Ware":
                order.order_quantity += max(0, item.quantity)
            allocations.extend(parts)
            entries.extend(
                stock.difference(order, item, parts, {}, "Easybill · " + item.rule)
            )
        order.issue = ", ".join(sorted(issues))[:255]
        events.append(
            m.OrderEvent(
                order=order,
                user=user,
                run=run,
                action="Neu · " + ("gebucht" if order.live else "Analyse"),
            )
        )
    insert(m.Order, orders)
    insert(m.OrderItem, items)
    insert(m.Allocation, allocations)
    insert(m.OrderEvent, events)
    stock.post(entries, user, run)


@transaction.atomic
def confirm(run, user=None, automatic=False, progress=None):
    stock.require(user, "manage_imports")
    run = m.ImportRun.objects.select_for_update().get(pk=run.pk)
    if run.state != "Vorschau":
        raise ValueError("Lauf nicht mehr offen")
    summary, ops = plan(run, True, progress)
    if summary["errors"]:
        raise ValueError("Fehler zuerst korrigieren")
    if not automatic and fingerprint(run.result) != fingerprint(summary):
        raise ValueError("Bestand oder Regeln geändert · Vorschau erneuern")
    if progress:
        progress("Speichere Positionen", len(summary["lines"]))
    if run.source == "Artikel":
        import_articles(mapped(run), user, run, run.options.get("style", "auto"))
    else:
        apply_sales(run, ops, user)
    run.result = summary
    run.state = "Importiert"
    run.save()
    stock.audit(user, f"Import #{run.pk} · {len(summary['lines'])} Positionen")
    return run


def undo_orders(run):
    if run.state != "Importiert" or run.source == "Artikel":
        raise ValueError("Keine Rücknahme möglich")
    orders = list(
        m.Order.objects.select_for_update().filter(events__run=run).order_by("pk")
    )
    if not orders or any(k in run.result["counts"] for k in ("Ergänzung", "Korrektur")):
        raise ValueError(
            "Lauf ohne eindeutige Rücknahme · Einzelkorrektur erforderlich"
        )
    if m.OrderEvent.objects.filter(
        order__in=orders, pk__gt=run.events.order_by("-pk").first().pk
    ).exists():
        raise ValueError("Folgeänderungen vorhanden · Einzelkorrektur erforderlich")
    return orders


@transaction.atomic
def undo(run, user):
    stock.require(user, "manage_imports")
    run = m.ImportRun.objects.select_for_update().get(pk=run.pk)
    for o in undo_orders(run):
        o.void = o.items.filter(run=run).exists()
        o.live = False
        o.save()
        stock.sync(o, user, run=run, reason="Import zurückgenommen")
    run.state = "Zurückgenommen"
    run.save()
    stock.audit(user, f"Import #{run.pk} zurückgenommen")
