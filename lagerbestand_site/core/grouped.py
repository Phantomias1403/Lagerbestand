"""Read-only analysis for Easybill rows shared by multiple invoices."""

import re
from collections import Counter, defaultdict
from decimal import ROUND_HALF_UP, Decimal, localcontext

from . import csvio, stock

SOURCE = "Sammelposten"
CENT = Decimal("0.01")


def detected(rows):
    if "Dokumentennummer" not in rows[0]:
        return False
    col = rows[0].index("Dokumentennummer")
    return any("," in row[col] for row in rows[1:])


def decimal_value(raw):
    # These exports use a decimal point or comma, never grouped thousands.
    if not re.fullmatch(r"[+-]?[0-9]{1,14}(?:[.,][0-9]{1,16})?", raw):
        raise ValueError("Geldbetrag fehlt oder ist ungültig")
    return Decimal(raw.replace(",", "."))


def parse(rows):
    names = rows[0]
    required = {"Anzahl", "Nettoumsatz", "Steuer", "Währung", "Dokumentennummer"}
    if not required.issubset(names) or not {
        "Nummer",
        "Nummer (Rechnungsposten)",
    }.intersection(names):
        raise ValueError(
            "Sammelposten · Spalten für SKU, Anzahl, Belege und Beträge prüfen"
        )
    columns = {
        key: names.index(name) for key, name in csvio.SALES.items() if name in names
    }
    result = []
    for i, row in enumerate(rows[1:], 2):
        data = {k: row[j].strip() for k, j in columns.items()}
        try:
            docs = [x.strip() for x in data.pop("document").split(",")]
            if any(not x or len(x) > 100 for x in docs) or len(set(docs)) != len(docs):
                raise ValueError("Leere, doppelte oder zu lange Dokumentennummer")
            if not re.fullmatch("[A-Z]{3}", data["currency"]):
                raise ValueError("Währung prüfen")
            for key in ("net", "tax"):
                decimal_value(data[key])
            quantity = csvio.integer(data["quantity"])
            first, second = data.get("sku", ""), data.get("number", "")
            if max(len(first), len(second)) > 128:
                raise ValueError("SKU zu lang")
            title = data.get("title") or data.get("description", "")
            sku = second or first
            if not sku and re.search(
                r"^(versand(?:kosten)?|porto)\b", title, re.IGNORECASE
            ):
                kind = "Versand"
            elif not sku and re.search(
                r"\bindividuell\w*\b.*\b(?:aufkleber|druck)\w*\b", title, re.IGNORECASE
            ):
                kind = "Druck"
            else:
                kind = "Ware" if sku else "Ohne SKU"
            result.append(
                {
                    "i": i,
                    "docs": docs,
                    "sku": sku,
                    "quantity": quantity,
                    "title": title,
                    "kind": kind,
                    "raw": data,
                }
            )
        except ValueError as exc:
            raise ValueError(f"Sammelposten · Zeile {i} · {exc}") from exc
    return result


def resolve(row, catalog):
    """Show current rules as a simulation only. Never split net across documents."""
    raw, n = row["raw"], row["quantity"]
    line = {
        **row,
        "net": decimal_value(raw["net"]),
        "tax": decimal_value(raw["tax"]),
        "currency": raw["currency"],
        "parts": [],
        "issue": "",
    }
    if row["kind"] in {"Druck", "Versand"}:
        return line
    if n <= 0 or line["net"] < 0:
        line["issue"] = "Nullmenge oder Gutschrift"
        return line
    if raw.get("sku") and raw.get("number") and raw["sku"] != raw["number"]:
        line["issue"] = "Abweichende SKU-Felder"
        return line
    try:
        product = catalog.resolve(row["sku"])
    except ValueError as exc:
        line["issue"] = str(exc)
        return line
    line["rule"] = product.rule
    line["parts"] = [(p.article.sku, p.units * n, p.unit) for p in product.parts]
    if len(product.parts) == 1 or product.distribute:
        line["price"] = line["net"] / (n * sum(p.units for p in product.parts))
    return line


def amounts(lines, book=False):
    totals = defaultdict(Counter)
    for r in lines:
        t = totals[r["currency"]]
        t["net"] += Decimal(r["net"])
        t["tax"] += Decimal(r["tax"] or "0")
        t["gross"] += Decimal(r["gross"]) if book else r["net"] + r["tax"]
    return dict(totals)


def components(lines, index):
    # Each document and each shared row belongs to exactly one connected group.
    visited = set()
    for doc in index:
        if doc in visited:
            continue
        pending, docs, positions = [doc], set(), set()
        while pending:
            current = pending.pop()
            if current in docs:
                continue
            docs.add(current)
            for i in index[current]:
                if i not in positions:
                    positions.add(i)
                    pending.extend(lines[i]["docs"])
        visited.update(docs)
        yield docs, positions


def compare(lines, entries):
    by_doc = defaultdict(list)
    for entry in entries:
        by_doc[entry["doc"]].append(entry)
    index = defaultdict(list)
    for i, row in enumerate(lines):
        for doc in row["docs"]:
            index[doc].append(i)
    groups = []
    for docs, positions in components(lines, index):
        book = [entry for doc in docs for entry in by_doc.get(doc, ())]
        missing = any(doc not in by_doc for doc in docs)
        left = amounts(lines[i] for i in positions)
        right = amounts(book, book=True)
        status = "Passend"
        deltas = {}
        if missing:
            status = "Beleg fehlt"
        elif left.keys() != right.keys():
            status = "Währung prüfen"
        else:
            for currency, values in left.items():
                delta = (
                    values["gross"].quantize(CENT, ROUND_HALF_UP)
                    - right[currency]["gross"]
                )
                if delta:
                    status = "Brutto prüfen"
                    deltas[currency] = delta
        groups.append(
            {
                "docs": len(docs),
                "positions": len(positions),
                "status": status,
                "deltas": deltas,
            }
        )
        for i in positions:
            line = lines[i]
            line["group"] = len(groups)
            line["status"] = status
            line["stornos"] = sum(
                any(e["kind"] == "STORNO" for e in by_doc.get(doc, ()))
                for doc in line["docs"]
            )
    totals = amounts(lines)
    book_totals = amounts(entries, book=True)
    differences = {}
    for currency in sorted(totals.keys() | book_totals.keys()):
        differences[currency] = []
        for k, label in [("net", "Netto"), ("tax", "Steuer"), ("gross", "Brutto")]:
            left_value = totals.get(currency, {}).get(k, Decimal(0))
            right_value = book_totals.get(currency, {}).get(k, Decimal(0))
            delta = left_value.quantize(CENT, ROUND_HALF_UP) - right_value
            differences[currency].append(
                (label, left_value, right_value, delta or Decimal(0))
            )
    return {
        "matched": len(index.keys() & by_doc.keys()),
        "first_date": min(row["date"] for row in entries),
        "last_date": max(row["date"] for row in entries),
        "missing": sorted(index.keys() - by_doc.keys()),
        "unused": sorted(by_doc.keys() - index.keys()),
        "groups": groups,
        "aligned": sum(g["status"] == "Passend" for g in groups),
        "stornos": sum(e["kind"] == "STORNO" for e in entries),
        "differences": differences,
    }


def analyze(rows, book=None):
    with localcontext() as ctx:
        ctx.prec = 40
        catalog = stock.Catalog()
        lines = [resolve(row, catalog) for row in rows]
        return {
            "lines": lines,
            "totals": amounts(lines),
            "documents": len({doc for row in rows for doc in row["docs"]}),
            "skus": len({row["sku"] for row in rows if row["sku"]}),
            "quantity": sum(row["quantity"] for row in rows if row["sku"]),
            "without": sum(not row["sku"] for row in rows),
            "multiple": sum(len(row["docs"]) > 1 for row in rows),
            "different": sum(
                row["quantity"] != len(row["docs"]) for row in rows if row["sku"]
            ),
            "comparison": compare(lines, book.rows) if book else None,
        }
