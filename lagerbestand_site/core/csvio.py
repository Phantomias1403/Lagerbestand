import csv
import io
import re
from datetime import datetime
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponse

from . import models as m
from . import stock
from .utils import normalise_import_header, normalise_import_row

SALES = {
    "sku": "Nummer",
    "description": "Beschreibung",
    "quantity": "Anzahl",
    "number": "Nummer (Rechnungsposten)",
    "title": "Beschreibung (Rechnungsposten)",
    "document": "Dokumentennummer",
    "country": "Dokumentenland",
    "destination": "Versandzielland",
    "tax_country": "Steuerland",
    "rate": "Steuersatz",
    "cost": "EK",
    "tax": "Steuer",
    "profit": "Rohgewinn",
    "net": "Nettoumsatz",
    "currency": "Währung",
    "date": "Dokumentdatum",
    "channel": "Vertriebskanal",
    "ref": "Marktplatz-Bestellnummer",
    "type": "Dokumenttyp",
    "line_id": "Positions-ID",
}
MASTER = {
    k: k
    for k in "sku name category stock minimum_stock location_primary location_secondary pick_location image price cost sale_price brand topic club format unit supplier ean lead_days target_days minimum_order active".split()
}


def read_csv(upload):
    if upload.size > 25 * 1024 * 1024:
        raise ValueError("CSV größer als 25 MB")
    data = upload.read()
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252")
    if not text.strip() or "\0" in text:
        raise ValueError("Leere oder ungültige CSV")
    first = text.splitlines()[0]
    delimiter = max(";\t,|", key=first.count)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    names = [v.strip() for v in next(reader)]
    if not all(names) or len(set(names)) != len(names) or len(names) > 100:
        raise ValueError("Spaltennamen müssen eindeutig und nicht leer sein (max. 100)")
    rows = []
    for row in reader:
        if not any(row):
            continue
        if len(row) != len(names):
            raise ValueError(f"Zeile {reader.line_num} · falsche Spaltenzahl")
        rows.append(row)
    if not rows or len(rows) > 100000:
        raise ValueError("1 bis 100.000 Datenzeilen erforderlich")
    return [names, *rows]


def mapping(names, master):
    normalized = {normalise_import_header(n) if master else n.lower(): n for n in names}
    return {
        k: normalized.get(v.lower(), "")
        for k, v in (MASTER if master else SALES).items()
    }


def mapped(run):
    if run.source == "API":
        yield from run.rows
        return
    names = run.rows[0]
    indices = {
        key: names.index(name) for key, name in run.options["mapping"].items() if name
    }
    for row in run.rows[1:]:
        yield {key: row[i].strip() for key, i in indices.items()}


def number(value, style="auto", *, precision=6):
    if value is None or value == "":
        return None
    s = str(value).strip().replace("€", "").replace("EUR", "").strip()
    if not re.fullmatch(r"[+-]?[0-9]+(?:[.,][0-9]+)*", s):
        raise ValueError(f"Ungültige Zahl {s[:32]}")
    if style == "auto":
        if re.fullmatch(r"[+-]?[1-9]\d{0,2}[.,]\d{3}", s):
            raise ValueError(f"Mehrdeutige Zahl {s} · Dezimalformat wählen")
        style = "de" if s.rfind(",") > s.rfind(".") else "en"
    dec, group = (",", ".") if style == "de" else (".", ",")
    whole, _, fraction = s.partition(dec)
    if group in whole and not re.fullmatch(
        r"[+-]?\d{1,3}(" + re.escape(group) + r"\d{3})+", whole
    ):
        raise ValueError("Tausendergruppe prüfen")
    if fraction and (not fraction.isdigit() or len(fraction) > precision):
        raise ValueError(
            f"Dezimalformat oder Genauigkeit prüfen (max. {precision} Stellen)"
        )
    result = Decimal(whole.replace(group, "") + "." + (fraction or "0"))
    if abs(result) >= 10**14:
        raise ValueError("Zahl zu groß")
    return result


def integer(value, style="auto"):
    n = number(value, style)
    if n is None or int(n) != n or abs(n) > 2147483647:
        raise ValueError("Ganze Stückzahl erforderlich")
    return int(n)


def day(s):
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%d.%m.%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    raise ValueError("Datum als JJJJ-MM-TT oder TT.MM.JJJJ angeben")


def safe_cell(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def csv_response(filename, rows):
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}.csv"'
    response.write("\ufeff")
    writer = csv.writer(response, delimiter=";")
    for row in rows:
        writer.writerow([safe_cell(v) for v in row])
    return response


def master_plan(rows, style="auto", lock=False):
    categories = {c.name: c for c in m.Category.objects.all()}
    qs = m.Article.objects.order_by("pk")
    if lock:
        qs = qs.select_for_update()
    existing = {}
    for a in qs:
        existing.setdefault(a.sku.casefold(), []).append(a)
    mixes = set(m.ArticleMixComponent.objects.values_list("article_id", flat=True))
    seen = set()
    for i, raw in enumerate(rows, 2):
        row = {
            k: v
            for k, v in normalise_import_row(raw).items()
            if v != "" and v is not None
        }
        sku = row.get("sku", "")
        key = sku.casefold()
        try:
            if not sku or key in seen or len(existing.get(key, [])) > 1:
                raise ValueError("Leere oder mehrdeutige SKU")
            seen.add(key)
            a = existing[key][0] if key in existing else m.Article(sku=sku, name=sku)
            if row.get("category") or not a.pk:
                category = categories.get(row.get("category"))
                if not category and not row.get("category"):
                    matches = [
                        c
                        for c in categories.values()
                        if c.prefix and sku.startswith(c.prefix)
                    ]
                    if len(matches) == 1:
                        category = matches[0]
                if not category:
                    raise ValueError("Kategorie fehlt oder unbekannt")
                a.category = category
                if not a.pk:
                    a.minimum_stock = category.default_min_stock
                    a.price = category.default_price
            for field, value in row.items():
                if field not in MASTER or field in ("sku", "category", "stock"):
                    continue
                if field in (
                    "minimum_stock",
                    "lead_days",
                    "target_days",
                    "minimum_order",
                ):
                    value = integer(value, style)
                    if value < 0:
                        raise ValueError("Negativer Planwert")
                if field in ("cost", "price", "sale_price"):
                    value = number(value, style)
                setattr(a, field, value)
            a.full_clean(validate_unique=False)
            delta = integer(row["stock"], style) - a.stock if "stock" in row else 0
            if delta and a.pk in mixes:
                raise ValueError("Mix ohne eigenen Bestand")
            yield i, a, delta, ""
        except (ValueError, ValidationError) as exc:
            yield i, None, 0, f"{sku} · {exc}"


@transaction.atomic
def import_articles(rows, user=None, run=None, style="auto"):
    stock.require(user, "manage_imports")
    created = updated = 0
    entries = []
    for i, a, delta, error in master_plan(rows, style, True):
        if error:
            raise ValueError(f"Zeile {i} · {error}")
        new = not a.pk
        if new:
            created += 1
        else:
            updated += 1
        a.save()
        if not new and a.stock and not a.balances.exists():
            stock.lock_balances([a.pk])
        for location in stock.places(a) or {stock.UNKNOWN}:
            m.Balance.objects.get_or_create(article=a, location=location)
        if delta:
            stock.require(user, "correct_stock")
            entries.append(
                m.Movement(
                    article=a,
                    quantity=delta,
                    location=stock.origin(a),
                    movement_type="Anfangsbestand" if new else "Korrektur",
                    note=f"Artikel-CSV · Zeile {i}",
                )
            )
    stock.post(entries, user, run)
    return created, updated


def document_supplement(upload):
    """Keep only the invoice metadata required to enrich position exports."""
    try:
        header, *rows = read_csv(upload)
    except (csv.Error, UnicodeError) as exc:
        raise ValueError("Belegdatei ist keine lesbare CSV") from exc
    from . import invoice_book

    if invoice_book.detected(header):
        entries, _ = invoice_book.parse([header, *rows])
        return invoice_book.supplement(entries, upload.name)
    columns = {SALES[k]: k for k in ("document", "date", "channel", "ref")}
    if (
        SALES["document"] not in header
        or len(header) < 2
        or set(header) - columns.keys()
    ):
        raise ValueError(
            "Belegdatei · Dokumentennummer und nur die angegebenen Zusatzspalten verwenden"
        )
    result = {}
    for i, row in enumerate(rows, 2):
        data = {
            columns[k]: v.strip() for k, v in zip(header, row, strict=True) if v.strip()
        }
        doc = data.pop("document", "")
        try:
            if not doc or len(doc) > 100 or not data:
                raise ValueError(
                    "Dokumentennummer und mindestens eine Zusatzangabe erforderlich"
                )
            if doc in result:
                raise ValueError(f"Dokumentennummer {doc} doppelt")
            if "date" in data:
                data["date"] = day(data["date"]).isoformat()
            if "channel" in data:
                channel = data["channel"].lower()
                if channel not in dict(m.Order.MARKETPLACE_CHOICES) or channel in (
                    "unbekannt",
                    "easybill",
                ):
                    raise ValueError(
                        "Unbekannter Vertriebskanal · bei fehlender Zuordnung leer lassen"
                    )
                data["channel"] = channel
            if len(data.get("ref", "")) > 100:
                raise ValueError("Marktplatz-Bestellnummer zu lang")
        except ValueError as exc:
            raise ValueError(f"Belegdatei · Zeile {i} · {exc}") from exc
        result[doc] = data
    return {"filename": upload.name, "records": result}
