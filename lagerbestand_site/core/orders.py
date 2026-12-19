from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from . import forms, stock
from . import models as m
from .csvio import day
from .warehouse import page

CHANNELS = [(k, v) for k, v in m.Order.MARKETPLACE_CHOICES if k != "easybill"]


def listing(req):
    qs = m.Order.objects.all()
    g = req.GET
    if g.get("q"):
        q = g["q"]
        qs = qs.filter(
            Q(order_number__icontains=q)
            | Q(marketplace_ref__icontains=q)
            | Q(customer_name__icontains=q)
            | Q(items__sku__icontains=q)
            | Q(items__parts__article__sku__icontains=q)
        )
    if g.get("brand"):
        qs = qs.filter(items__parts__article__brand=g["brand"])
    for key in ("marketplace", "status"):
        if g.get(key):
            qs = qs.filter(**{key: g[key]})
    try:
        if g.get("start"):
            qs = qs.filter(external_order_date__date__gte=day(g["start"]))
        if g.get("end"):
            qs = qs.filter(external_order_date__date__lte=day(g["end"]))
    except ValueError as exc:
        messages.error(req, str(exc))
    if g.get("mode") == "issues":
        qs = qs.exclude(issue="")
    if g.get("mode") == "booked":
        qs = qs.filter(movements__legacy=False)
    if g.get("mode") == "analysis":
        qs = qs.filter(live=False, void=False)
    return render(
        req,
        "core/order_list.html",
        dict(
            page_obj=page(req, qs.distinct().order_by("-created_at", "-pk")),
            channels=CHANNELS,
            statuses=m.Order.STATUS_CHOICES,
        ),
    )


def detail(req, pk):
    o = get_object_or_404(m.Order, pk=pk)
    items = list(o.items.prefetch_related("parts__article"))
    for item in items:
        for part in item.parts.all():
            part.total = item.quantity * part.units
    return render(
        req,
        "core/order_detail.html",
        dict(
            order=o,
            items=items,
            movements=o.movements.select_related("article", "user"),
        ),
    )


@transaction.atomic
def edit(req, pk=None):
    order = (
        get_object_or_404(m.Order.objects.select_for_update(), pk=pk)
        if pk
        else m.Order()
    )
    if order.void or order.source == "Altbestand":
        messages.error(req, "Dieser Beleg ist für Änderungen gesperrt")
        return redirect("order_detail", pk)
    if order.source != "Manuell":
        stock.require(req.user, "manage_imports")
    previous = order.status
    form = forms.OrderForm(req.POST or None, instance=order)
    formset = forms.OrderItemFormSet(req.POST or None, instance=order)
    for f in formset:
        if f.instance.pk and f.instance.run_id:
            for field in ("description", "unit_price", "currency"):
                f.fields[field].disabled = True
            if f.instance.kind != "Ware":
                for field in f.fields.values():
                    field.disabled = True
    if req.method == "POST" and form.is_valid() and formset.is_valid():
        try:
            with transaction.atomic():
                if pk and req.POST.get("revision") != order.updated_at.isoformat():
                    raise ValueError("Zwischenzeitlich geändert · neu laden")
                if pk and order.status == "entwurf" and previous != "entwurf":
                    raise ValueError("Für Rückbuchungen bitte stornieren")
                if order.source != "Manuell":
                    stock.require(req.user, "manage_imports")
                order = form.save()
                log = [f"{previous} → {order.status}"]
                for item in formset.save(commit=False):
                    if (
                        item.run_id
                        and item.net is not None
                        and "quantity"
                        in next(f for f in formset if f.instance is item).changed_data
                    ):
                        raise ValueError(
                            "Belegwert vorhanden · Menge über eindeutige Positions-ID korrigieren"
                        )
                    if not item.run_id:
                        item.net = (
                            item.unit_price * item.quantity
                            if item.unit_price is not None
                            else None
                        )
                    item.save()
                    log.append(
                        f"{item.sku} × {item.quantity}, Rücklauf {item.returned}"
                    )
                order.order_quantity = sum(
                    i.quantity for i in order.items.filter(kind="Ware")
                )
                order.save()
                stock.sync(order, req.user, reason=" · ".join(log))
                stock.audit(req.user, f"Bestellung #{order.pk} · {order.status}")
                return redirect("order_detail", order.pk)
        except ValueError as exc:
            form.add_error(None, str(exc))
    return render(
        req, "core/order_form.html", dict(form=form, formset=formset, order=order)
    )


@require_POST
@transaction.atomic
def action(req, pk):
    order = get_object_or_404(m.Order.objects.select_for_update(), pk=pk)
    if order.source != "Manuell":
        stock.require(req.user, "manage_imports")
    op = req.POST.get("action", "cancel")
    if op == "clarify":
        if order.void or order.source != "Easybill":
            raise PermissionDenied
        item = get_object_or_404(order.items, pk=req.POST.get("item"))
        if not item.issue or item.parts.exists():
            messages.error(req, "Bereits geklärt")
            return redirect("order_detail", pk)
        sku = req.POST.get("sku", "").strip()
        if req.POST.get("exclude"):
            item.kind = "Nichtlager"
            item.issue = ""
        elif item.quantity > 0 and item.kind == "Ware" and sku and len(sku) <= 128:
            try:
                stock.Catalog(sku).resolve(sku)
            except ValueError as exc:
                messages.error(req, str(exc))
                return redirect("order_detail", pk)
            item.sku = sku
            item.issue = ""
        else:
            messages.error(req, "Bekannte SKU oder Nichtlagerposition auswählen")
            return redirect("order_detail", pk)
        item.save()
        stock.sync(
            order,
            req.user,
            reason=f"Position #{item.pk} geklärt · {item.kind} {item.sku}",
        )
        stock.audit(req.user, f"Klärung #{item.pk} · {item.kind}")
        return redirect("order_detail", pk)
    if (
        order.void
        or order.source == "Altbestand"
        or op not in ("refresh", "book", "cancel")
    ):
        messages.error(req, "Gesperrter Beleg")
    else:
        try:
            with transaction.atomic():
                if op == "book":
                    order.live = True
                if op == "cancel":
                    order.status = "storniert"
                order.save()
                reason = {
                    "cancel": "Storno",
                    "book": "Nachbuchung",
                    "refresh": "Regeln erneut angewandt",
                }[op]
                stock.sync(order, req.user, refresh=op == "refresh", reason=reason)
                stock.audit(req.user, f"Beleg #{pk} · {reason}")
        except ValueError as exc:
            messages.error(req, str(exc))
    return redirect("order_detail", pk)
