"""CSV round trip for a single frozen stocktake. Never posts to the journal."""

import csv
import re

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_GET

from . import csvio, stock
from . import models as m

COLUMNS = ["Zählliste", "Stand", "Position", "SKU", "Ort", "Einheit", "Soll", "Ist"]


def identity(take, line):
    article = line.balance.article
    return [
        f"I-{take.pk}",
        take.updated_at.strftime("V-%Y%m%d%H%M%S%f"),
        f"Z-{line.pk}",
        article.sku,
        line.balance.location,
        article.unit,
        str(line.expected),
    ]


@require_GET
@transaction.atomic
def download(request, pk):
    take = get_object_or_404(m.Stocktake.objects.select_for_update(), pk=pk)

    def rows():
        yield COLUMNS
        for line in (
            take.lines.select_related("balance__article").order_by("pk").iterator()
        ):
            yield [*identity(take, line), line.actual]

    stock.audit(request.user, f"Zählliste #{pk} als CSV exportiert")
    return csvio.csv_response(f"inventur-{pk}", rows())


def parse(take, upload):
    """Validate all rows against the locked list before returning any changes."""
    if not upload:
        raise ValueError("CSV-Datei auswählen")
    try:
        header, *rows = csvio.read_csv(upload)
    except (csv.Error, UnicodeError) as exc:
        raise ValueError("Ungültige CSV oder Zeichenkodierung") from exc
    if header != COLUMNS:
        raise ValueError(
            "Spalten stimmen nicht mit der Zählliste überein. Vorlage verwenden."
        )
    lines = {
        f"Z-{line.pk}": line for line in take.lines.select_related("balance__article")
    }
    seen = set()
    changed = []
    filled = 0
    for index, row in enumerate(rows, 2):
        key = row[2]
        line = lines.get(key)
        if not line:
            raise ValueError(
                f"Zeile {index} · Position gehört nicht zu dieser Zählliste"
            )
        if key in seen:
            raise ValueError(f"Zeile {index} · Position doppelt")
        seen.add(key)
        if row[:-1] != [csvio.safe_cell(v) for v in identity(take, line)]:
            raise ValueError(
                f"Zeile {index} · Vorlage veraltet oder verändert. Zählliste erneut herunterladen und nur Ist bearbeiten."
            )
        value = row[-1].strip()
        if not value:
            continue
        if not re.fullmatch(r"[0-9]{1,10}", value) or int(value) > 2147483647:
            raise ValueError(f"Zeile {index} · Ist muss eine ganze Zahl ab 0 sein")
        filled += 1
        if int(value) != line.actual:
            line.actual = int(value)
            changed.append(line)
    if not filled:
        raise ValueError("Keine Ist-Werte in der CSV")
    return changed
