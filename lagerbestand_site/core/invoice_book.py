"""Read Easybill's document ledger separately from its line-item export."""

import re
from collections import defaultdict
from decimal import Decimal

from . import csvio

SOURCE = "Ausgangsbuch"
REQUIRED = {
    "Art",
    "Dokumentennummer",
    "Datum",
    "Nettobetrag",
    "Rechnungsbetrag",
    "Währung",
}
TITLES = {
    "amazon": r"AMAZON [A-Z]{2} (\d{3}-\d{7}-\d{7})",
    "etsy": r"ETSY (\d{10})",
    "ebay": r"EBAY (\d{2}-\d{5}-\d{5}) \d+",
    "tiktok": r"TIKTOK (\d{18}) \1",
}


def detected(header):
    return {"Art", "Dokumentennummer", "Rechnungsbetrag"} <= set(header)


def title_reference(title):
    # Do not keep free text, marketplace country, secondary numbers or user ID.
    for channel, pattern in TITLES.items():
        match = re.fullmatch(pattern + r"(?: u:\d+)?", title, re.IGNORECASE | re.ASCII)
        if match:
            return channel, match[1]
    return "", ""


def money(value):
    if not re.fullmatch(r"[+-]?[0-9]{1,14}(?:[.,][0-9]{1,2})?", value):
        raise ValueError("Geldbetrag fehlt oder ist nicht eindeutig")
    return Decimal(value.replace(",", "."))


def parse(rows):
    header = rows[0]
    if not REQUIRED.issubset(header):
        raise ValueError("Ausgangsbuch · Pflichtspalten fehlen")
    taxes = [k for k in header if re.fullmatch(r"\d+(?:[.,]\d+)?\s*%", k)]
    columns = ["Nettobetrag", "Rechnungsbetrag", *taxes]
    totals = defaultdict(lambda: defaultdict(Decimal))
    declared = {}
    seen = set()
    invoices = set()
    cancellations = set()
    references = defaultdict(set)
    clean = []
    for i, row in enumerate(rows[1:], 2):
        fields = dict(zip(header, (s.strip() for s in row), strict=True))
        kind = fields["Art"]
        doc = fields["Dokumentennummer"]
        currency = fields["Währung"]
        try:
            if not re.fullmatch("[A-Z]{3}", currency):
                raise ValueError("Währung prüfen")
            values = {
                k: money(fields[k]) if fields[k] or k not in taxes else Decimal(0)
                for k in columns
            }
            if kind == f"Summe ({currency})":
                if doc or currency in declared or fields["Datum"]:
                    raise ValueError("Ungültige oder doppelte Summenzeile")
                declared[currency] = values
                continue
            if kind not in ("INVOICE", "STORNO"):
                raise ValueError("Unbekannte Belegart")
            if not doc or len(doc) > 100 or not fields["Datum"]:
                raise ValueError("Dokumentennummer oder Belegdatum fehlt")
            if (doc, kind) in seen:
                raise ValueError("Doppelte Dokumentennummer derselben Belegart")
            seen.add((doc, kind))
            date = csvio.day(fields["Datum"]).isoformat()
            channel, ref = title_reference(fields.get("Dokumententitel", ""))
            if ref:
                references[channel, ref].add(doc)
            net, gross = values["Nettobetrag"], values["Rechnungsbetrag"]
            tax = sum((values[k] for k in taxes), Decimal(0))
            has_tax = any(fields[k] for k in taxes)
            if kind == "INVOICE":
                invoices.add(doc)
            else:
                cancellations.add(doc)
            for column, value in values.items():
                totals[currency][column] += value
            clean.append(
                {
                    "i": i,
                    "doc": doc,
                    "kind": kind,
                    "date": date,
                    "channel": channel,
                    "ref": ref,
                    "currency": currency,
                    "net": str(net),
                    "gross": str(gross),
                    "tax": str(tax) if has_tax else "",
                }
            )
        except ValueError as exc:
            raise ValueError(f"Ausgangsbuch · Zeile {i} · {exc}") from exc
    if not clean:
        raise ValueError("Ausgangsbuch ohne Belege")
    for currency, values in declared.items():
        if currency not in totals or values != totals[currency]:
            raise ValueError(
                f"Kontrollsumme für {currency} stimmt nicht mit den Buchungszeilen überein"
            )
    for entry in clean:
        doc = entry["doc"]
        issues = []
        if doc in cancellations:
            issues.append(
                "Storno prüfen" if doc in invoices else "Storno ohne Rechnung im Export"
            )
        if entry["ref"] and len(references[entry["channel"], entry["ref"]]) > 1:
            issues.append("Mehrere Belege mit gleicher Marktplatzreferenz")
        net, gross = Decimal(entry["net"]), Decimal(entry["gross"])
        if entry["kind"] == "INVOICE" and (net < 0 or gross < 0):
            issues.append("Negative Rechnung")
        drift = gross - net - Decimal(entry["tax"] or "0")
        if abs(drift) > Decimal("0.01"):
            issues.append("Netto, Steuer und Brutto weichen voneinander ab")
        entry["rounding"] = bool(abs(drift) == Decimal("0.01"))
        entry["issue"] = " · ".join(issues)
    return clean, sorted(declared)


def supplement(rows, filename):
    records, checks = {}, {}
    for entry in rows:
        doc = entry["doc"]
        if doc in checks and entry["kind"] == "STORNO":
            continue
        checks[doc] = {k: entry[k] for k in ("issue", "net", "gross", "currency")}
        records[doc] = {
            k: entry[k]
            for k in ("date", "channel", "ref")
            if entry[k] and not entry["issue"]
        }
    return {"filename": filename, "records": records, "checks": checks}


def mismatch(entry, items):
    """Compare only complete financial data, never allocate header totals."""
    if entry["issue"]:
        return entry["issue"]
    if any(item.currency and item.currency != entry["currency"] for item in items):
        return "Währung weicht vom Ausgangsbuch ab"
    if items and all(item.net is not None for item in items):
        net = sum(item.net for item in items)
        if net != Decimal(entry["net"]):
            return "Nettobetrag weicht vom Ausgangsbuch ab"
        if all(item.tax is not None for item in items):
            gross = net + sum(item.tax for item in items)
            if abs(gross - Decimal(entry["gross"])) > Decimal("0.01"):
                return "Bruttobetrag weicht vom Ausgangsbuch ab"
    return ""
