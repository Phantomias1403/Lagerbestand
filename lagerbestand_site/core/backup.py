"""Portable business snapshot. Disaster recovery uses native DB backups."""

import csv
import io
import json
import zipfile
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.contrib import messages
from django.core.management import call_command
from django.core.management.color import no_style
from django.db import IntegrityError, connection, transaction
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from . import csvio, forms, stock
from . import models as m


def snapshot():
    data = io.StringIO()
    call_command(
        "dumpdata",
        "auth.group",
        "core",
        "amazon",
        use_natural_foreign_keys=True,
        stdout=data,
    )
    objects = json.loads(data.getvalue())
    for obj in objects:
        if obj["model"] == "core.user":
            obj["fields"].pop("password", None)
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("warehouse.json", json.dumps(objects))
        root = Path(settings.MEDIA_ROOT)
        for f in root.rglob("*"):
            if f.is_file() and f.resolve().is_relative_to(root.resolve()):
                z.write(f, "media/" + f.relative_to(root).as_posix())
    return output.getvalue()


def safety_copy():
    root = Path(settings.BACKUP_ROOT)
    root.mkdir(exist_ok=True, parents=True, mode=0o700)
    path = root / (uuid4().hex + ".zip")
    path.write_bytes(snapshot())
    return path


@require_POST
def export(req):
    data = snapshot()
    stock.audit(req.user, "Anwendungssicherung exportiert")
    return HttpResponse(
        data,
        content_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="lager.zip"'},
    )


@transaction.atomic
def legacy(file, opts, user):
    stock.require(user, "manage_backup")
    with zipfile.ZipFile(file) as z:
        if (
            sum(i.file_size for i in z.infolist()) > 25000000
            or "warehouse.json" in z.namelist()
        ):
            raise ValueError(
                "Nur alte CSV-ZIPs bis 25 MB. Neue Sicherungen mit restore_snapshot einlesen."
            )

        def read(name):
            return csv.DictReader(io.StringIO(z.read(name).decode("utf-8-sig")))

        safety_copy()
        if opts["include_articles"]:
            csvio.import_articles(read("articles.csv"), user)
        if opts["include_orders"]:
            ids = set()
            for row in read("orders.csv"):
                pk = int(row["id"])
                if m.Order.objects.filter(pk=pk).exists():
                    raise ValueError("Beleg-ID bereits vergeben")
                ids.add(pk)
                m.Order.objects.create(
                    pk=pk,
                    customer_name=row["customer_name"],
                    customer_address=row["customer_address"],
                    status=row["status"],
                    marketplace=row["marketplace"],
                    source="Altbestand",
                    live=False,
                    issue="Altes CSV-Archiv prüfen",
                )
            for r in read("order_items.csv"):
                article = m.Article.objects.get(sku__iexact=r["article_sku"])
                if int(r["order_id"]) not in ids:
                    raise ValueError("Position ohne Beleg im Archiv")
                order = m.Order.objects.get(pk=int(r["order_id"]), source="Altbestand")
                m.OrderItem.objects.create(
                    order=order,
                    article=article,
                    sku=article.sku,
                    quantity=int(r["quantity"]),
                    unit_price=csvio.number(r["unit_price"]),
                )
            with connection.cursor() as cursor:
                for sql in connection.ops.sequence_reset_sql(no_style(), [m.Order]):
                    cursor.execute(sql)
            if "movements.csv" in z.namelist():
                for r in read("movements.csv"):
                    article = m.Article.objects.get(sku__iexact=r["article_sku"])
                    m.Movement.objects.create(
                        article=article,
                        legacy=True,
                        quantity=int(r["quantity"]),
                        movement_type=r["type"],
                        note=r["note"],
                        invoice_number=r["invoice_number"],
                        order_id=r.get("order_id") or None,
                        created_at=r["timestamp"],
                    )
        stock.audit(user, "Altes CSV-Archiv importiert")


def settings_view(req):
    form = forms.BackupImportForm(req.POST or None, req.FILES or None)
    if req.method == "POST" and form.is_valid():
        try:
            legacy(req.FILES["file"], form.cleaned_data, req.user)
            messages.success(req, "Altes Archiv importiert")
            return redirect("settings_backup")
        except (IntegrityError, m.Article.MultipleObjectsReturned):
            form.add_error(None, "Archiv enthält widersprüchliche Referenzen.")
        except (
            ValueError,
            KeyError,
            zipfile.BadZipFile,
            m.Article.DoesNotExist,
            m.Order.DoesNotExist,
        ) as exc:
            form.add_error(None, f"Archiv prüfen · {exc}")
    return render(req, "core/settings_backup.html", {"form": form})
