"""Financial totals are calculated once per line, physical sales per component."""

from collections import Counter, defaultdict
from datetime import timedelta
from decimal import Decimal
from math import ceil

from django.contrib import messages
from django.db.models import F, Q, Sum
from django.shortcuts import redirect, render
from django.utils import timezone

from . import models as m
from . import stock
from .csvio import csv_response, day
from .orders import CHANNELS
from .warehouse import page

EXCLUDED = stock.REVERSED | {"entwurf"}


def prices(article):
    result = {}
    qs = (
        article.sales.filter(
            item__order__void=False, item__net__isnull=False, item__quantity__gt=0
        )
        .exclude(item__order__status__in=EXCLUDED | {"erstattet"})
        .exclude(item__currency="")
        .select_related("item__order")
        .prefetch_related("item__parts")
        .order_by("item__order__external_order_date", "pk")
    )
    for p in qs:
        item = p.item
        parts = item.parts.all()
        if (len(parts) > 1 or " · Mix" in item.rule) and not item.distribute:
            continue
        price = item.net / (sum(x.units for x in parts) * item.quantity)
        totals = result.setdefault(
            item.currency, {"value": 0, "units": 0, "last": None}
        )
        n = p.units * item.quantity
        totals["units"] += n
        totals["value"] += n * price
        totals["average"] = totals["value"] / totals["units"]
        if item.order.external_order_date:
            totals["last"] = price
    return result


def filtered(g):
    articles = m.Article.objects.all()
    for k in ("brand", "topic", "category__name"):
        if g.get(k):
            articles = articles.filter(**{k: g[k]})
    if g.get("sku"):
        q = g["sku"]
        articles = articles.filter(
            Q(sku__icontains=q)
            | Q(variants__sku__icontains=q)
            | Q(sales__item__sku__icontains=q)
        ).distinct()
    return articles


def stats(g):
    start, end = day(g.get("start")), day(g.get("end"))
    if start and end and start > end:
        raise ValueError("Zeitraum prüfen")
    articles = filtered(g)
    ids = set(articles.values_list("pk", flat=True))
    restricted = any(g.get(k) for k in ("brand", "topic", "category__name", "sku"))
    qs = (
        m.OrderItem.objects.filter(order__void=False)
        .exclude(order__source="Altbestand")
        .exclude(order__status="entwurf")
    )
    if g.get("marketplace"):
        qs = qs.filter(order__marketplace=g["marketplace"])
    if start:
        qs = qs.filter(
            Q(order__external_order_date__date__gte=start)
            | Q(order__external_order_date=None, order__period_start__gte=start)
        )
    if end:
        qs = qs.filter(
            Q(order__external_order_date__date__lte=end)
            | Q(order__external_order_date=None, order__period_end__lte=end)
        )
    if restricted:
        qs = qs.filter(Q(parts__article_id__in=ids) | Q(article_id__in=ids)).distinct()
    physical, units, packages, channels = Counter(), Counter(), Counter(), Counter()
    docs, stornos, returns, undated = set(), set(), set(), set()
    buckets = defaultdict(Counter)
    top = defaultdict(Counter)
    revenue = defaultdict(
        lambda: dict(
            net=0,
            tax=0,
            gross=None,
            cost=0,
            margin=None,
            missing=0,
            tax_missing=0,
            missing_cost=0,
        )
    )
    grouping = {"week": "%G KW%V", "month": "%Y-%m", "year": "%Y"}.get(
        g.get("group", "month"), "%Y-%m-%d"
    )
    missing = unknown_currency = 0
    for item in (
        qs.select_related("order")
        .prefetch_related("parts__article")
        .iterator(chunk_size=500)
    ):
        o = item.order
        if o.status == "storniert":
            stornos.add(o.pk)
            continue
        if o.status == "retoure" or item.returned:
            returns.add(o.pk)
        if o.status == "retoure":
            continue
        docs.add(o.pk)
        sold = (
            timezone.localdate(o.external_order_date) if o.external_order_date else None
        )
        if not sold:
            undated.add(o.pk)
        parts = list(item.parts.all())
        n = item.quantity - item.returned
        if item.kind == "Ware" and item.sku:
            packages[item.sku] += n
        cost = Decimal("0")
        for p in parts:
            if p.article_id in ids:
                physical[p.article.sku] += p.units * n
                units[p.unit] += p.units * n
            if p.cost is not None:
                cost += p.cost * p.units * n
        if not item.currency or item.net is None or o.status == "erstattet":
            missing += 1
            if item.currency:
                revenue[item.currency]["missing"] += 1
            else:
                unknown_currency += 1
            continue
        cur = item.currency
        totals = revenue[cur]
        totals["net"] += item.net
        if item.tax is None:
            totals["tax_missing"] += 1
        else:
            totals["tax"] += item.tax
        if item.returned:
            totals["missing_cost"] += 1
        elif cur != "EUR" or not parts or any(p.cost is None for p in parts):
            if cur == "EUR" and item.raw.get("cost_confirmed") and not item.returned:
                totals["cost"] += Decimal(item.raw["cost_confirmed"])
            else:
                totals["missing_cost"] += 1
        else:
            totals["cost"] += cost
        top[cur][item.sku or item.kind] += item.net
        channel = o.marketplace if o.marketplace != "easybill" else "unbekannt"
        channels[(channel, cur)] += item.net
        if sold:
            buckets[cur][sold.strftime(grouping)] += item.net
    series = []
    for cur, t in revenue.items():
        if not (t["missing"] or t["tax_missing"] or unknown_currency):
            t["gross"] = t["net"] + t["tax"]
        if not (t["missing"] or t["missing_cost"] or unknown_currency):
            t["margin"] = t["net"] - t["cost"]
        maximum = max((abs(x) for x in buckets[cur].values()), default=0) or 1
        series.extend(
            (cur, k, v, round(100 * abs(v) / maximum))
            for k, v in sorted(buckets[cur].items())
        )
    physical_articles = articles.filter(active=True, mix_components__isnull=True)
    total = physical_articles.count()
    covered = physical_articles.exclude(cost=None)
    value = sum((a.cost * a.stock for a in covered), Decimal("0"))
    moves = m.Movement.objects.filter(article_id__in=ids, legacy=False)
    if start:
        moves = moves.filter(created_at__date__gte=start)
    if end:
        moves = moves.filter(created_at__date__lte=end)
    daily = (
        moves.order_by()
        .values("created_at__date")
        .annotate(delta=Sum("quantity"))
        .order_by("-created_at__date")
    )
    current = articles.aggregate(n=Sum("stock"))["n"] or 0
    if end:
        current -= (
            m.Movement.objects.filter(
                article_id__in=ids, legacy=False, created_at__date__gt=end
            ).aggregate(n=Sum("quantity"))["n"]
            or 0
        )
    trend = []
    for r in daily:
        trend.append((r["created_at__date"], current, r["delta"]))
        current -= r["delta"]
    return dict(
        documents=len(docs),
        returns=len(returns),
        cancelled=len(stornos),
        undated=len(undated),
        physical=physical.most_common(),
        packages=packages.most_common(),
        units=units.items(),
        channels=channels.items(),
        revenue=dict(revenue),
        tops={k: v.most_common() for k, v in top.items()},
        series=series,
        missing=missing,
        value=value,
        coverage=covered.count(),
        total=total,
        trend=trend,
        shortage=physical_articles.filter(Q(stock__lt=0) | Q(balances__quantity__lt=0))
        .distinct()
        .count(),
        low=physical_articles.filter(stock__lt=F("minimum_stock")).count(),
        issues=m.Order.objects.filter(void=False).exclude(issue="").count(),
    )


def dashboard(req):
    if not req.user.has_perm("core.view_finance"):
        return redirect("article_list")
    try:
        data = stats(req.GET)
    except ValueError as exc:
        messages.error(req, str(exc))
        return redirect("dashboard")
    if req.GET.get("export"):
        stock.require(req.user, "export_data")
        rows = [["Kennzahl", "Gruppe", "Wert", "Währung"]]
        for k, v in data["revenue"].items():
            rows.extend(
                [
                    [label, "", v[key], k]
                    for label, key in [
                        ("Netto", "net"),
                        ("Brutto", "gross"),
                        ("Rohertrag", "margin"),
                    ]
                ]
            )
        for key, label in (("physical", "Einheiten"), ("packages", "Pakete")):
            rows.extend([label, sku, n, ""] for sku, n in data[key])
        rows.extend(["Netto", d, n, c] for c, d, n, _ in data["series"])
        rows.extend(["Kanal", k, v, c] for (k, c), v in data["channels"])
        return csv_response("statistik", rows)
    data.update(
        categories=m.Category.objects.all(),
        channels_list=CHANNELS,
        page_obj=page(req, data["series"], 20),
    )
    return render(req, "core/dashboard.html", data)


def demand(articles, days, complete):
    today = timezone.localdate()
    start = today - timedelta(days=days - 1)
    sales = m.Allocation.objects.filter(
        item__order__void=False,
        item__order__external_order_date__date__range=(start, today),
    ).exclude(item__order__status__in=EXCLUDED)
    volumes = dict(
        sales.values_list("article_id").annotate(
            n=Sum(F("units") * (F("item__quantity") - F("item__returned")))
        )
    )
    for a in articles:
        a.sold = volumes.get(a.pk, 0)
        a.rate = Decimal(a.sold) / days if complete else None
        a.days = Decimal(max(0, a.stock)) / a.rate if a.rate else None
        a.slow = complete and not a.sold and a.stock > 0
        target = a.minimum_stock + ceil((a.rate or 0) * (a.lead_days + a.target_days))
        a.suggest = max(a.minimum_order, target - a.stock) if a.stock < target else 0
        yield a


def reorder(req):
    try:
        days = max(1, min(3650, int(req.GET.get("days", 30))))
    except ValueError:
        days = 30
    complete = req.GET.get("covered") == "1"
    articles = filtered(req.GET).filter(active=True, mix_components__isnull=True)
    rows = list(demand(articles, days, complete))
    rows.sort(key=lambda a: (-a.suggest, a.sku))
    if req.GET.get("only") == "slow":
        rows = [a for a in rows if a.slow]
    if req.GET.get("only") == "buy":
        rows = [a for a in rows if a.suggest]
    if req.GET.get("export"):
        stock.require(req.user, "export_data")
        return csv_response(
            "nachbestellung",
            [["SKU", "Lieferant", "Bestand", "Einheit", "Menge"]]
            + [
                [a.sku, a.supplier, a.stock, a.unit, a.suggest]
                for a in rows
                if a.suggest
            ],
        )
    return render(
        req,
        "core/reorder.html",
        dict(page_obj=page(req, rows), days=days, complete=complete),
    )
