from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Case, Count, Exists, F, OuterRef, Q, Sum, When
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import count_csv, csvio, forms, stock
from . import models as m


def page(req, qs, n=40):
    return Paginator(qs, n).get_page(req.GET.get("page"))


def article_list(req):
    articles = m.Article.objects.select_related("category").prefetch_related("balances")
    q = req.GET.get("search", "").strip()
    if q:
        ids = []
        try:
            result = stock.Catalog(q).resolve(q)
            ids = [p.article_id for p in result.parts]
        except ValueError:
            pass
        articles = (
            articles.filter(
                Q(sku__icontains=q)
                | Q(name__icontains=q)
                | Q(location_primary__icontains=q)
                | Q(location_secondary__icontains=q)
                | Q(balances__location__icontains=q)
                | Q(variants__sku__icontains=q)
                | Q(pk__in=ids)
            )
            .distinct()
            .order_by(Case(When(sku__iexact=q, then=0), default=1), "sku")
        )
    for field in ("brand", "category__name", "topic"):
        if req.GET.get(field):
            articles = articles.filter(**{field: req.GET[field]})
    mode = req.GET.get("filter")
    if mode != "all":
        articles = articles.filter(active=mode != "archive")
    if mode == "low":
        articles = articles.filter(stock__lt=F("minimum_stock"))
    if mode == "short":
        articles = articles.filter(
            Q(stock__lt=0) | Q(balances__quantity__lt=0)
        ).distinct()
    if mode == "single":
        articles = articles.filter(location_secondary="")
    if mode == "unknown":
        articles = articles.filter(
            pk__in=m.Balance.objects.filter(location=stock.UNKNOWN)
            .exclude(quantity=0)
            .values("article_id")
        )
    return render(
        req,
        "core/article_list.html",
        dict(
            page_obj=page(req, articles),
            categories=m.Category.objects.all(),
            brands=m.Article.objects.exclude(brand="")
            .values_list("brand", flat=True)
            .order_by("brand")
            .distinct(),
        ),
    )


@transaction.atomic
def article_edit(req, pk=None):
    a = get_object_or_404(m.Article.objects.select_for_update(), pk=pk) if pk else None
    form = forms.ArticleForm(req.POST or None, instance=a)
    if req.method == "POST" and form.is_valid():
        a = form.save()
        for loc in stock.places(a) or {stock.UNKNOWN}:
            m.Balance.objects.get_or_create(article=a, location=loc)
        stock.audit(req.user, f"Artikel {a.sku} gespeichert")
        return redirect("article_history", a.pk)
    return render(req, "core/article_form.html", {"form": form})


@require_POST
def archive(req, pk):
    article = get_object_or_404(m.Article, pk=pk)
    article.active = False
    article.save(update_fields=["active"])
    stock.audit(req.user, f"Archiviert · {article.sku}")
    return redirect("article_list")


def journal(req):
    qs = m.Movement.objects.select_related("article", "user").filter(
        legacy="legacy" in req.GET
    )
    if req.GET.get("q"):
        q = req.GET["q"]
        qs = qs.filter(
            Q(article__sku__icontains=q)
            | Q(location__icontains=q)
            | Q(invoice_number__icontains=q)
        )
    return render(req, "core/journal.html", {"page_obj": page(req, qs)})


def history(req, pk):
    from .reports import prices

    a = get_object_or_404(m.Article, pk=pk)
    sales = a.sales.select_related("item__order").order_by(
        "-item__order__external_order_date"
    )
    return render(
        req,
        "core/article_history.html",
        dict(
            article=a,
            page_obj=page(req, a.movements.select_related("user")),
            sales=sales[:40],
            prices=prices(a) if req.user.has_perm("core.view_finance") else {},
            total=a.movements.filter(legacy=False).aggregate(s=Sum("quantity"))["s"]
            or 0,
            suffixes=a.category.suffix_rules.all(),
        ),
    )


def movement(req, article_id):
    a = get_object_or_404(m.Article, pk=article_id)
    form = forms.MovementForm(req.POST or None, initial={"location": stock.origin(a)})
    if not req.user.has_perm("core.correct_stock"):
        form.fields["movement_type"].choices = [
            (v, v) for v in ("Wareneingang", "Warenausgang", "Umbuchung", "Verlust")
        ]
    if req.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            stock.move(
                a,
                d["location"],
                d["quantity"],
                d["movement_type"],
                d["note"],
                req.user,
                d["target"],
                d["invoice_number"],
                revision=req.POST.get("revision", ""),
            )
            a.refresh_from_db()
            if a.stock < a.minimum_stock or a.balances.filter(quantity__lt=0).exists():
                messages.warning(req, "Fehlbestand oder Mindestbestand unterschritten")
            return redirect("article_history", a.pk)
        except ValueError as exc:
            form.add_error(None, str(exc))
    return render(
        req,
        "core/movement_form.html",
        dict(article=a, form=form, revision=stock.revision_of(a)),
    )


def count_lines(take, mode):
    lines = take.lines.select_related("balance__article").order_by("pk")
    if mode == "open":
        return lines.filter(actual=None)
    if mode == "diff":
        return lines.exclude(actual=None).exclude(actual=F("expected"))
    return lines


@transaction.atomic
def inventory(req, pk=None):
    take = (
        get_object_or_404(m.Stocktake.objects.select_for_update(), pk=pk)
        if pk
        else None
    )
    if req.method == "POST":
        try:
            if not take:
                qs = m.Balance.objects.filter(
                    article__active=True, article__mix_components__isnull=True
                )
                location = req.POST.get("location")
                category = req.POST.get("category")
                if location:
                    qs = qs.filter(location=location)
                if category:
                    qs = qs.filter(article__category__name=category)
                # Wait for concurrent corrections before freezing quantities.
                balances = list(
                    m.Balance.objects.select_for_update()
                    .filter(pk__in=qs.values("pk"))
                    .prefetch_related("article")
                    .order_by("pk")
                )
                balances.sort(key=lambda b: (b.location, b.article.sku))
                if not balances:
                    raise ValueError("Keine passenden Lagerplätze")
                take = m.Stocktake.objects.create(
                    user=req.user,
                    scope=f"{location or 'Alle Orte'} · {category or 'Alle Kategorien'}",
                    date=csvio.day(req.POST.get("date")) or timezone.localdate(),
                )
                m.Count.objects.bulk_create(
                    [
                        m.Count(stocktake=take, balance=b, expected=b.quantity)
                        for b in balances
                    ]
                )
                stock.audit(req.user, f"Zählliste #{take.pk}")
            elif take.completed:
                raise ValueError("Bereits abgeschlossen")
            elif req.POST.get("revision") != take.updated_at.isoformat():
                raise ValueError(
                    "Zählliste wurde zwischenzeitlich geändert · neu laden"
                )
            elif "confirm" in req.POST:
                stock.finish_count(take, req.user)
            else:
                if stock.overlapping_count(take):
                    raise ValueError("Zählliste überholt · neue Liste erstellen")
                if "upload" in req.POST:
                    stock.require(req.user, "manage_imports")
                    changes = count_csv.parse(take, req.FILES.get("file"))
                    source = "CSV"
                else:
                    source = "Formular"
                    changes = []
                    for line in page(
                        req, count_lines(take, req.GET.get("filter")), 100
                    ):
                        raw = req.POST.get(str(line.pk))
                        if raw is not None:
                            actual = csvio.integer(raw) if raw else None
                            if actual is not None and actual < 0:
                                raise ValueError("Negative Zählung")
                            if actual != line.actual:
                                line.actual = actual
                                changes.append(line)
                if changes:
                    m.Count.objects.bulk_update(changes, ["actual"], batch_size=500)
                    take.save()
                    stock.audit(
                        req.user,
                        f"Inventur #{take.pk} · {source} · {len(changes)} Zählwerte geändert",
                    )
                messages.success(
                    req,
                    f"{len(changes)} Zählwerte geändert. Bestand bleibt bis zur Bestätigung unverändert.",
                )
                if source == "CSV":
                    return redirect("count", take.pk)
            return redirect(req.get_full_path()) if pk else redirect("count", take.pk)
        except ValueError as exc:
            messages.error(req, str(exc))
    summary = other = None
    if take:
        lines = count_lines(take, req.GET.get("filter"))
        summary = take.lines.aggregate(
            total=Count("pk"),
            missing=Count("pk", filter=Q(actual=None)),
            changed=Count(
                "pk", filter=Q(actual__isnull=False) & ~Q(actual=F("expected"))
            ),
        )
        if not take.completed:
            other = stock.overlapping_count(take)
    else:
        overlaps = m.Count.objects.filter(
            stocktake_id=OuterRef("pk"),
            balance__count__stocktake__completed__gte=OuterRef("created_at"),
        )
        lines = (
            m.Stocktake.objects.select_related("user")
            .annotate(superseded=Exists(overlaps))
            .order_by("-pk")
        )
    return render(
        req,
        "core/inventory.html",
        dict(
            take=take,
            page_obj=page(req, lines, 100),
            summary=summary,
            other=other,
            editable=take and not take.completed and not other,
            categories=m.Category.objects.all(),
            locations=m.Balance.objects.values_list("location", flat=True).distinct(),
        ),
    )


@transaction.atomic
def rules(req, pk=None):
    variant = get_object_or_404(m.Variant, pk=pk) if pk else None
    form = forms.VariantForm(req.POST or None, instance=variant)
    if req.method == "POST":
        if "mix" in req.POST:
            try:
                a = m.Article.objects.select_for_update().get(
                    sku=req.POST["mix"].strip()
                )
                parts = []
                for row in req.POST["parts"].splitlines():
                    if not row.strip():
                        continue
                    key, n = row.rsplit(";", 1)
                    if (
                        key.strip() == a.sku
                        or not m.Article.objects.filter(
                            sku=key.strip(), active=True, mix_components__isnull=True
                        ).exists()
                        or csvio.integer(n) < 1
                    ):
                        raise ValueError(
                            "Nur physische Komponenten mit positiver Stückzahl"
                        )
                    parts.append(
                        m.ArticleMixComponent(
                            article=a,
                            component_sku=key.strip(),
                            component_quantity=int(n),
                        )
                    )
                if parts and (
                    a.stock
                    or a.balances.exclude(quantity=0).exists()
                    or m.ArticleMixComponent.objects.filter(
                        component_sku=a.sku
                    ).exists()
                    or m.EndingComponent.objects.filter(component_sku=a.sku).exists()
                ):
                    raise ValueError(
                        "Bestandsartikel und Komponenten können kein Mix sein"
                    )
                a.mix_components.all().delete()
                m.ArticleMixComponent.objects.bulk_create(parts)
                stock.audit(req.user, f"Stückliste {a.sku} aktualisiert")
                return redirect("rules")
            except (m.Article.DoesNotExist, ValueError, KeyError):
                messages.error(
                    req,
                    "Mix prüfen · vorhandene SKU ohne Bestand, je Zeile physische SKU;Menge",
                )
            form = forms.VariantForm()
        elif form.is_valid():
            v = form.save()
            stock.audit(req.user, f"Variante {v.sku} geändert")
            return redirect("rules")
    result = error = None
    if req.GET.get("test"):
        try:
            result = stock.Catalog().resolve(req.GET["test"])
        except ValueError as exc:
            error = str(exc)
    mix = m.Article.objects.filter(sku=req.GET.get("mix")).first()
    return render(
        req,
        "core/rules.html",
        dict(
            form=form,
            result=result,
            error=error,
            mix=mix,
            page_obj=page(
                req, m.Variant.objects.select_related("article").order_by("sku")
            ),
        ),
    )


def export_articles(req):
    def rows():
        yield csvio.MASTER.keys()
        for a in m.Article.objects.select_related("category"):
            yield [
                str(a.category) if key == "category" else getattr(a, key)
                for key in csvio.MASTER
            ]

    return csvio.csv_response("artikel", rows())
