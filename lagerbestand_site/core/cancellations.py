"""Review evidence in a single Easybill ledger. Decisions never post stock."""

from collections import defaultdict
from decimal import Decimal

from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from . import csvio, invoice_book, sales, stock
from . import models as m
from .warehouse import page

Decision = m.CancellationReview.Decision


def reference(row):
    if row and row["channel"] and row["ref"]:
        return (row["channel"], row["ref"])
    return None


def cases(book):
    invoices, cancellations = {}, {}
    by_reference = defaultdict(list)
    for row in book.rows:
        if row["kind"] == "STORNO":
            cancellations[row["doc"]] = row
        else:
            invoices[row["doc"]] = row
            if key := reference(row):
                by_reference[key].append(row)

    history = defaultdict(list)
    for review in book.reviews.select_related("user"):
        history[review.document].append(review)
    assigned = {
        reviews[0].replacement: doc
        for doc, reviews in history.items()
        if reviews[0].decision == Decision.REPLACEMENT
    }
    channels = dict(m.Order.MARKETPLACE_CHOICES)
    for doc, cancellation in cancellations.items():
        invoice = invoices.get(doc)
        refs = {reference(invoice), reference(cancellation)} - {None}
        key = next(iter(refs)) if len(refs) == 1 else None
        warning = ""
        if len(refs) > 1:
            warning = "Abweichende Marktplatzreferenzen"
        elif not invoice:
            warning = "Originalrechnung fehlt im Buch"
        elif invoice["currency"] != cancellation["currency"]:
            warning = "Abweichende Währungen"
            key = None
        elif any(
            Decimal(invoice[k]) + Decimal(cancellation[k]) != 0
            for k in ("net", "gross")
        ):
            warning = "Rechnung und Storno gleichen sich nicht vollständig aus"
        related = [
            r
            for r in by_reference.get(key, [])
            if r["doc"] != doc
            and r["doc"] not in cancellations
            and r["currency"] == cancellation["currency"]
            and r["date"] >= (invoice or cancellation)["date"]
            and Decimal(r["net"]) >= 0
            and Decimal(r["gross"]) >= 0
        ]
        candidates = [r for r in related if assigned.get(r["doc"], doc) == doc]
        reviews = history[doc]
        latest = reviews[0] if reviews else None
        yield {
            "doc": doc,
            "invoice": invoice,
            "cancel": cancellation,
            "related": related,
            "candidates": candidates,
            "warning": warning,
            "history": reviews,
            "latest": latest,
            "decision": latest.decision if latest else Decision.OPEN,
            "revision": sales.fingerprint(
                [
                    book.pk,
                    invoice,
                    cancellation,
                    candidates,
                    latest.pk if latest else None,
                ]
            ),
            "channel": channels[key[0]] if key else "Unbekannt",
            "ref": key[1] if key else "",
        }


@transaction.atomic
def record(pk, data, user):
    for right in ("manage_imports", "view_finance", "add_cancellationreview"):
        stock.require(user, right)
    book = get_object_or_404(
        m.ImportRun.objects.select_for_update(), pk=pk, source=invoice_book.SOURCE
    )
    case = next((c for c in cases(book) if c["doc"] == data.get("document")), None)
    if not case or case["revision"] != data.get("revision"):
        raise ValueError("Prüfstand geändert. Bitte den Fall erneut prüfen.")
    decision = data.get("decision")
    note = data.get("note", "").strip()
    replacement = data.get("replacement", "")
    if decision not in Decision.values or not 1 <= len(note) <= 500:
        raise ValueError(
            "Entscheidung und Begründung mit höchstens 500 Zeichen erforderlich."
        )
    if decision == Decision.REPLACEMENT:
        if replacement not in {row["doc"] for row in case["candidates"]}:
            raise ValueError(
                "Eine verfügbare Rechnung mit derselben Marktplatzreferenz wählen."
            )
    elif replacement:
        raise ValueError("Eine Belegnummer ist nur bei bestätigtem Ersatz zulässig.")
    if case["decision"] == decision and (
        not case["latest"] or case["latest"].replacement == replacement
    ):
        raise ValueError("Der Prüfstand ist bereits gespeichert.")
    review = m.CancellationReview.objects.create(
        book=book,
        document=case["doc"],
        decision=decision,
        replacement=replacement,
        note=note,
        user=user,
    )
    stock.audit(
        user,
        f"Ausgangsbuch #{book.pk} · Stornoprüfung #{review.pk} · {review.get_decision_display()}",
    )


def export_rows(selected):
    yield [
        "Dokumentennummer",
        "Stornodatum",
        "Rechnungsdatum",
        "Kanal",
        "Referenz",
        "Brutto Storno",
        "Währung",
        "Prüfstand",
        "Bestätigter Ersatz",
        "Hinweis",
        "Bearbeitet am",
        "Bearbeitet von",
        "Begründung",
    ]
    for case in selected:
        latest = case["latest"]
        yield [
            case["doc"],
            case["cancel"]["date"],
            case["invoice"]["date"] if case["invoice"] else "",
            case["channel"],
            case["ref"],
            Decimal(case["cancel"]["gross"]),
            case["cancel"]["currency"],
            Decision(case["decision"]).label,
            latest.replacement if latest else "",
            case["warning"],
            latest.created_at.isoformat() if latest else "",
            latest.user.username if latest else "",
            latest.note if latest else "",
        ]


@require_http_methods(["GET", "POST"])
def review(req, pk):
    if req.method == "POST":
        try:
            record(pk, req.POST, req.user)
            messages.success(
                req,
                "Prüfstand dokumentiert. Bestellung und Lagerbestand bleiben unverändert.",
            )
        except ValueError as exc:
            messages.error(req, str(exc))
        target = reverse("cancellations", args=[pk])
        filters = req.GET.copy()
        filters.pop("export", None)
        return redirect(target + ("?" + filters.urlencode() if filters else ""))
    book = get_object_or_404(m.ImportRun, pk=pk, source=invoice_book.SOURCE)
    all_cases = list(cases(book))
    query = req.GET.get("q", "").casefold().strip()
    status = req.GET.get("status")
    selected = [
        case
        for case in all_cases
        if (
            not query
            or query in case["doc"].casefold()
            or query in case["ref"].casefold()
            or any(query in r["doc"].casefold() for r in case["related"])
        )
        and (not status or case["decision"] == status)
    ]
    if "export" in req.GET:
        stock.require(req.user, "export_data")
        stock.audit(req.user, f"Ausgangsbuch #{pk} · Stornoprüfung exportiert")
        return csvio.csv_response(f"stornos-{pk}", export_rows(selected))

    current = page(req, selected, 12)
    docs = {
        row["doc"] for case in current for row in [case["cancel"], *case["related"]]
    }
    orders = {
        o.order_number: o
        for o in m.Order.objects.filter(source="Easybill", order_number__in=docs)
        if o.document_key == "easybill:" + o.order_number
    }
    for case in current:
        case["orders"] = [
            orders[r["doc"]]
            for r in [case["cancel"], *case["related"]]
            if r["doc"] in orders
        ]
    return render(
        req,
        "core/cancellations.html",
        {
            "book": book,
            "page_obj": current,
            "total": len(all_cases),
            "choices": Decision.choices,
            "open_count": sum(c["decision"] == Decision.OPEN for c in all_cases),
            "potential": sum(
                bool(c["candidates"]) and c["decision"] == Decision.OPEN
                for c in all_cases
            ),
        },
    )
