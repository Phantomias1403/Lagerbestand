"""Reconcile a grouped position export without creating artificial orders."""

import csv

from django.contrib import messages
from django.shortcuts import redirect, render

from . import csvio, grouped, invoice_book, stock
from . import models as m
from .warehouse import page


def choose_book(req, run):
    if (
        req.POST.get("action") != "compare"
        or req.POST.get("revision") != run.updated_at.isoformat()
    ):
        raise ValueError("Aktuelle Auswertung öffnen. Sammelposten sind nicht buchbar.")
    upload, key = req.FILES.get("file"), req.POST.get("book")
    if upload and key:
        raise ValueError("Datei oder gespeichertes Ausgangsbuch auswählen")
    if upload:
        entries, checked = invoice_book.parse(csvio.read_csv(upload))
        book = m.ImportRun.objects.create(
            user=req.user,
            source=invoice_book.SOURCE,
            filename=upload.name,
            rows=entries,
            options={"checked": checked},
            state="Auswertung",
        )
    elif key and key.isdecimal() and len(key) <= 18:
        book = m.ImportRun.objects.get(pk=int(key), source=invoice_book.SOURCE)
    else:
        raise ValueError("Ausgangsbuch auswählen")
    run.options = {"book": book.pk}
    run.save(update_fields=["options", "updated_at"])
    stock.audit(
        req.user, f"Sammelposten #{run.pk} mit Ausgangsbuch #{book.pk} verglichen"
    )


def export_rows(lines):
    yield [
        "Zeile",
        "SKU",
        "Art",
        "Anzahl",
        "Dokumentennummern",
        "Nettoumsatz",
        "Steuer",
        "Währung",
        "Auflösung",
        "Netto je Basiseinheit",
        "Hinweis",
        "Gruppe",
        "Bruttoabgleich",
        "Stornobezüge",
    ]
    for row in lines:
        yield [
            row["i"],
            row["sku"],
            row["kind"],
            row["quantity"],
            ", ".join(row["docs"]),
            row["raw"]["net"],
            row["raw"]["tax"],
            row["currency"],
            ", ".join(f"{n} × {sku} ({unit})" for sku, n, unit in row["parts"]),
            format(row["price"], ".6f") if "price" in row else "",
            row["issue"],
            row.get("group", ""),
            row.get("status", ""),
            row.get("stornos", ""),
        ]


def detail(req, run):
    if req.method == "POST":
        try:
            choose_book(req, run)
        except (ValueError, csv.Error, m.ImportRun.DoesNotExist) as exc:
            messages.error(
                req, str(exc) if isinstance(exc, ValueError) else "Ausgangsbuch prüfen"
            )
        return redirect("import_run", run.pk)

    books = m.ImportRun.objects.filter(source=invoice_book.SOURCE)
    book = books.filter(pk=run.options.get("book")).first()
    data = grouped.analyze(run.rows, book)
    query = req.GET.get("q", "").casefold().strip()
    mode = req.GET.get("mode")
    lines = [
        line
        for line in data["lines"]
        if (
            not query
            or query in line["sku"].casefold()
            or query in line["title"].casefold()
            or any(query in doc.casefold() for doc in line["docs"])
        )
        and (mode != "issue" or line["issue"])
        and (mode != "missing" or not line["sku"])
        and (mode != "multiple" or len(line["docs"]) > 1)
        and (
            mode != "different" or line["sku"] and line["quantity"] != len(line["docs"])
        )
        and (mode != "cancel" or line.get("stornos"))
        and (not req.GET.get("group") or str(line.get("group")) == req.GET["group"])
    ]
    if "export" in req.GET:
        stock.require(req.user, "export_data")
        stock.audit(req.user, f"Sammelposten #{run.pk} · Auswertung exportiert")
        return csvio.csv_response(f"sammelposten-{run.pk}", export_rows(lines))
    return render(
        req,
        "core/grouped.html",
        {
            **data,
            "run": run,
            "book": book,
            "books": books.only("filename").order_by("-pk")[:50],
            "page_obj": page(req, lines, 50),
        },
    )
