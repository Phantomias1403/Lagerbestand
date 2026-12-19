import csv

from django.contrib import messages
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from requests import RequestException

from amazon.importer import AmazonOrderImporter
from amazon.models import AmazonOrder
from amazon.sp_api import AmazonSpApiError

from . import csvio, forms, grouped, invoice_book, sales, stock
from . import models as m
from .easybill import EasybillApiError, EasybillOrderImporter
from .orders import CHANNELS
from .progress import indicator
from .warehouse import page


def upload(req, master=False):
    if req.method == "POST":
        try:
            file = req.FILES["file"]
            rows = csvio.read_csv(file)
            if invoice_book.detected(rows[0]):
                if master:
                    raise ValueError(
                        "Rechnungsausgangsbuch unter Easybill-Importe öffnen"
                    )
                entries, checked = invoice_book.parse(rows)
                run = m.ImportRun.objects.create(
                    user=req.user,
                    source=invoice_book.SOURCE,
                    filename=file.name,
                    rows=entries,
                    options={"checked": checked},
                    state="Auswertung",
                )
                stock.audit(
                    req.user, f"Ausgangsbuch #{run.pk} · {len(entries)} Buchungszeilen"
                )
                return redirect("import_run", run.pk)
            if set(rows[0]) & {"Kunde", "Anschrift", "Kundennummer"}:
                raise ValueError(
                    "Kundenfelder vor dem Import entfernen oder vollständiges Ausgangsbuch verwenden"
                )
            if grouped.detected(rows):
                if master:
                    raise ValueError("Rechnungsposten unter Easybill-Importe öffnen")
                entries = grouped.parse(rows)
                run = m.ImportRun.objects.create(
                    user=req.user,
                    source=grouped.SOURCE,
                    filename=file.name,
                    rows=entries,
                    state="Auswertung",
                )
                stock.audit(req.user, f"Sammelposten #{run.pk} · {len(entries)} Zeilen")
                return redirect("import_run", run.pk)
            run = m.ImportRun.objects.create(
                user=req.user,
                source="Artikel" if master else "CSV",
                filename=file.name,
                rows=rows,
            )
            return redirect("import_run", run.pk)
        except (ValueError, csv.Error, KeyError) as exc:
            messages.error(req, f"Datei prüfen · {exc}")
    runs = m.ImportRun.objects.defer("rows", "result").order_by("-pk")
    return render(
        req, "core/import.html", dict(master=master, page_obj=page(req, runs))
    )


def options(req, run, master):
    opts = {
        key: req.POST.get(key, "")
        for key in [
            "style",
            "net",
            "cost",
            "profit",
            "tax",
            "date",
            "start",
            "end",
            "cutoff",
            "channel",
            "profile",
        ]
    }
    for key in ("date", "start", "end", "cutoff"):
        csvio.day(opts[key])
    if bool(opts["start"]) != bool(opts["end"]) or opts["start"] > opts["end"]:
        raise ValueError("Zeitraum vollständig und chronologisch angeben")
    opts.update(live=req.POST.get("mode") == "live", zero_cost="zero_cost" in req.POST)
    fields = csvio.MASTER if master else csvio.SALES
    mapping = {k: req.POST.get("map_" + k, "") for k in fields}
    required = ["sku"] if master else ["document", "quantity"]
    if not all(mapping[k] for k in required) or any(
        v and v not in run.rows[0] for v in mapping.values()
    ):
        raise ValueError("Pflichtspalten prüfen")
    if any(
        opts[k] not in ("", "package", "line", "unit")
        for k in ("net", "cost", "tax", "profit")
    ) or opts["style"] not in ("auto", "de", "en", ""):
        raise ValueError("Format prüfen")
    opts["mapping"] = mapping
    if not master:
        if req.POST.get("book"):
            if req.FILES.get("supplement"):
                raise ValueError(
                    "Nur eine Belegdatei oder ein gespeichertes Ausgangsbuch wählen"
                )
            book = get_object_or_404(
                m.ImportRun, pk=int(req.POST["book"]), source=invoice_book.SOURCE
            )
            opts["supplement"] = invoice_book.supplement(
                book.rows, f"#{book.pk} · {book.filename}"
            )
        elif req.FILES.get("supplement"):
            opts["supplement"] = csvio.document_supplement(req.FILES["supplement"])
        elif "supplement" in run.options and "remove_supplement" not in req.POST:
            opts["supplement"] = run.options["supplement"]
    if opts["profile"] and not master:
        m.ImportProfile.objects.update_or_create(
            name=opts["profile"][:80],
            defaults={
                "options": {
                    k: opts[k]
                    for k in [
                        "mapping",
                        "style",
                        "net",
                        "cost",
                        "profit",
                        "tax",
                        "zero_cost",
                        "profile",
                    ]
                }
            },
        )
    return opts


@transaction.atomic
def run_detail(req, pk):
    run = get_object_or_404(
        m.ImportRun.objects.select_for_update()
        if req.method == "POST"
        else m.ImportRun,
        pk=pk,
    )
    if run.source == grouped.SOURCE:
        from .grouped_views import detail

        return detail(req, run)
    if run.source == invoice_book.SOURCE:
        from .book_views import detail

        return detail(req, run)
    master = run.source == "Artikel"
    preview_undo = None
    if req.method == "POST":
        action = req.POST.get("action")
        try:
            if req.POST.get("revision") != run.updated_at.isoformat():
                raise ValueError(
                    "Importlauf wurde inzwischen geändert · aktuellen Stand prüfen"
                )
            if action == "confirm":
                run = sales.confirm(run, req.user, progress=indicator(req))
                messages.success(req, "Import abgeschlossen")
            elif action == "undo":
                sales.undo(run, req.user)
            elif action == "preview_undo":
                preview_undo = sales.undo_orders(run)
            elif action == "repeat" and run.source != "API":
                run = m.ImportRun.objects.create(
                    user=req.user,
                    source=run.source,
                    filename=run.filename,
                    rows=run.rows,
                    options=run.options,
                )
            elif run.state in ("Vorschau", "Zuordnung"):
                if action == "edit" and run.source != "API":
                    run.state = "Zuordnung"
                elif action == "preview":
                    if run.source != "API" and run.state == "Zuordnung":
                        run.options = options(req, run, master)
                    run.result = sales.plan(run, progress=indicator(req))[0]
                    run.state = "Vorschau"
                run.save()
            if preview_undo is None:
                return redirect("import_run", run.pk)
        except (ValueError, IntegrityError) as exc:
            messages.error(
                req,
                str(exc)
                if isinstance(exc, ValueError)
                else "Konflikt · Import zurückgerollt, Vorschau erneuern",
            )
    names = run.rows[0] if run.rows and run.source != "API" else []
    opts = run.options
    if req.GET.get("profile") and run.state == "Zuordnung" and not master:
        opts = get_object_or_404(m.ImportProfile, pk=req.GET["profile"]).options
    mapping = opts.get("mapping", csvio.mapping(names, master))
    fields = csvio.MASTER if master else csvio.SALES
    lines = run.result.get("lines", [])
    if "issues" in req.GET:
        lines = [r for r in lines if r.get("issue") or r["state"] == "Klärfall"]
    return render(
        req,
        "core/run.html",
        dict(
            run=run,
            master=master,
            names=names,
            opts=opts,
            channels=CHANNELS,
            profiles=m.ImportProfile.objects.all(),
            books=m.ImportRun.objects.filter(source=invoice_book.SOURCE)
            .only("filename")
            .order_by("-pk")[:50],
            mapping=[(k, v, mapping.get(k)) for k, v in fields.items()],
            amounts=[
                (k, csvio.SALES[k], opts.get(k))
                for k in ("net", "tax", "cost", "profit")
            ],
            page_obj=page(req, lines, 100),
            undo=preview_undo,
            changes=list(run.result.get("changes", {}).items()),
            movements=run.movements.select_related("article", "user")[:100],
        ),
    )


def api(req):
    form = forms.ApiImportRangeForm(req.POST or None)
    if req.method == "POST":
        try:
            action = req.POST.get("action")
            if action == "test_easybill":
                EasybillOrderImporter().client.get_customers_test()
                messages.success(req, "Easybill-Dokumentliste erreichbar")
            elif action == "preview":
                start = req.POST.get("start", "")
                cutoff = req.POST.get("cutoff", "")
                csvio.day(start)
                csvio.day(cutoff)
                client = EasybillOrderImporter()
                report = indicator(req)
                rows = client.fetch(
                    start,
                    cutoff=csvio.day(start),
                    progress_callback=lambda n: report("Dokumente geladen", n),
                )
                run = client.stage(
                    rows,
                    req.user,
                    req.POST.get("mode") == "live",
                    cutoff,
                    req.POST.get("money", ""),
                    start,
                    paid_only="paid_only" in req.POST,
                )
                return redirect("import_run", run.pk)
            elif action == "amazon" and form.is_valid():
                client = AmazonOrderImporter()
                n = client.import_orders(**form.cleaned_data)
                if client.errors:
                    raise AmazonSpApiError("Amazon-Import unvollständig")
                messages.success(req, f"{n} Amazon-Belege eingelesen")
            elif action == "latest":
                client = AmazonOrderImporter()
                n = client.import_latest_orders()
                if client.errors:
                    raise AmazonSpApiError("Amazon-Import unvollständig")
                messages.success(req, f"{n} Amazon-Belege aktualisiert")
            elif action == "test_amazon":
                AmazonOrderImporter().client._ensure_access_token()
                messages.success(req, "Amazon-Anmeldung erfolgreich")
        except RequestException:
            messages.error(req, "Verbindung unterbrochen")
        except (ValueError, AmazonSpApiError, EasybillApiError) as exc:
            messages.error(req, str(exc))
            stock.audit(req.user, f"API-Fehler · {exc}")
    comparison = page(req, AmazonOrder.objects.prefetch_related("items"))
    refs = {f"amazon:{a.amazon_order_id}": a for a in comparison}
    for ref, pk in m.Order.objects.filter(
        marketplace_ref__in=list(refs), void=False
    ).values_list("marketplace_ref", "pk"):
        refs[ref].linked = pk
    return render(
        req,
        "core/settings_api_imports.html",
        dict(
            form=form,
            last=m.ImportRun.objects.filter(source="API", state="Importiert")
            .defer("rows", "result")
            .order_by("-updated_at")
            .first(),
            page_obj=comparison,
        ),
    )
