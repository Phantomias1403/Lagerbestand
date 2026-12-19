"""Shared SKU resolution, immutable journal and stocktake operations."""

from collections import Counter, defaultdict
from dataclasses import dataclass

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from . import models as m

UNKNOWN = "Ungeklärt"
REVERSED = {"storniert", "retoure"}


def require(user, permission):
    # None denotes an internal job, never an anonymous request.
    if user is not None and not user.has_perm("core." + permission):
        raise PermissionDenied


def audit(user, action):
    m.ActivityLog.objects.create(user=user, action=action[:255])


def places(article):
    return {
        p.strip()
        for p in (article.location_primary, article.location_secondary)
        if p.strip()
    }


def origin(article):
    locations = places(article)
    return next(iter(locations)) if len(locations) == 1 else UNKNOWN


@dataclass
class Resolution:
    article: m.Article
    rule: str
    parts: list
    distribute: bool = False


class Catalog:
    """One indexed snapshot per batch. Mix components must be physical leaves."""

    def __init__(self, lookup=None):
        self.endings = list(
            m.EndingCategory.objects.select_related("category").prefetch_related(
                "components"
            )
        )

        aliases = m.Variant.objects.select_related("article")
        articles = m.Article.objects.all()
        components = m.ArticleMixComponent.objects.all()
        if lookup is not None:
            aliases = aliases.filter(sku=lookup)
            candidates = {lookup, *(v.article.sku for v in aliases)}
            for ending in self.endings:
                if lookup.endswith(ending.suffix):
                    candidates.add(lookup[: -len(ending.suffix)])
                    candidates.update(c.component_sku for c in ending.components.all())
            keys = set(
                components.filter(article__sku__in=candidates).values_list(
                    "component_sku", flat=True
                )
            )
            articles = articles.filter(sku__in=candidates | keys)
            components = components.filter(article__sku__in=candidates | keys)
        self.articles = {a.sku: a for a in articles}
        self.aliases = {v.sku: v for v in aliases}
        self.mixes = defaultdict(list)
        for part in components:
            self.mixes[part.article_id].append(part)

    def resolve(self, sku):
        if not sku:
            raise ValueError("SKU fehlt")
        variant = self.aliases.get(sku)
        article = self.articles.get(sku)
        multiplier, rule, components = 1, "Artikel", []
        if variant:
            article = variant.article
            multiplier = variant.multiplier
            rule = f"Exakt {sku} → {article.sku} × {multiplier}"
        elif not article:
            matches = []
            for ending in self.endings:
                if not ending.suffix or not sku.endswith(ending.suffix):
                    continue
                base = self.articles.get(sku[: -len(ending.suffix)])
                if base and base.category_id == ending.category_id:
                    matches.append((ending, base))
                elif (
                    not base
                    and ending.components.all()
                    and ending.category.prefix
                    and sku.startswith(ending.category.prefix)
                ):
                    matches.append((ending, None))
            if len(matches) != 1:
                raise ValueError("Mehrdeutige Endung" if matches else "SKU unbekannt")
            ending, article = matches[0]
            components = list(ending.components.all())
            multiplier = 1 if components else ending.csv_multiplier
            rule = f"Endung {ending.suffix} × {multiplier}"
        if article and not article.active:
            raise ValueError("Artikel archiviert")
        mix = self.mixes.get(article.pk, []) if article else []
        if mix and components:
            raise ValueError("Zwei Stücklisten")
        quantities = Counter()
        for part in mix or components:
            leaf = self.articles.get(part.component_sku)
            if (
                not leaf
                or not leaf.active
                or self.mixes.get(leaf.pk)
                or part.component_quantity < 1
            ):
                raise ValueError("Ungültige, verschachtelte oder zirkuläre Stückliste")
            quantities[leaf.sku] += part.component_quantity * multiplier
        if not quantities:
            if not article or multiplier < 1:
                raise ValueError("Ungültige Zuordnung")
            quantities[article.sku] = multiplier
        else:
            rule += " · Mix"
        parts = []
        for key, units in quantities.items():
            a = self.articles[key]
            if not 0 < units <= 2147483647:
                raise ValueError("Einheiten außerhalb des Wertebereichs")
            parts.append(
                m.Allocation(
                    article=a,
                    units=units,
                    unit=a.unit,
                    cost=a.cost,
                    location=a.pick_location or origin(a),
                )
            )
        return Resolution(article, rule, parts, bool(variant and variant.distribute))


def lock_balances(ids):
    articles = {
        a.pk: a
        for a in m.Article.objects.select_for_update().filter(pk__in=ids).order_by("pk")
    }
    balances = {
        (b.article_id, b.location): b
        for b in m.Balance.objects.filter(article_id__in=ids)
    }
    existing = {key[0] for key in balances}
    for a in articles.values():
        if a.pk not in existing:
            location = origin(a)
            balances[a.pk, location] = m.Balance.objects.create(
                article=a, location=location, quantity=a.stock
            )
            if a.stock:
                m.Movement.objects.create(
                    article=a,
                    location=location,
                    quantity=a.stock,
                    movement_type="Anfangsbestand",
                    note="Übernahme Startwert",
                )
    return articles, balances


@transaction.atomic
def post(entries, user=None, run=None):
    """Lock parent rows in stable order, then append and maintain both caches."""
    if not entries:
        return
    ids = {e.article_id for e in entries}
    articles, balances = lock_balances(ids)
    changed = {}
    for entry in entries:
        if (
            type(entry.quantity) is not int
            or not entry.quantity
            or not entry.location.strip()
        ):
            raise ValueError("Ganze Menge ungleich null und Lagerort erforderlich")
        a = articles[entry.article_id]
        key = (a.pk, entry.location)
        if key not in balances:
            balances[key] = m.Balance.objects.create(article=a, location=entry.location)
        balance = changed[key] = balances[key]
        balance.quantity += entry.quantity
        a.stock += entry.quantity
        if max(abs(a.stock), abs(balance.quantity), abs(entry.quantity)) > 2147483647:
            raise ValueError("Bestandsgrenze überschritten")
        entry.user, entry.run = user, run
    m.Balance.objects.bulk_update(changed.values(), ["quantity"])
    m.Article.objects.bulk_update(articles.values(), ["stock"])
    m.Movement.objects.bulk_create(entries)
    audit(
        user,
        f"{len(entries)} Buchungen · {entries[0].movement_type} · Journal ab #{entries[0].pk}",
    )


def revision_of(article):
    return str(
        article.movements.order_by("-pk").values_list("pk", flat=True).first() or 0
    )


@transaction.atomic
def move(
    article, location, quantity, kind, note, user, target="", invoice="", revision=None
):
    require(
        user,
        "add_movement"
        if kind in {"Wareneingang", "Warenausgang", "Umbuchung", "Verlust"}
        else "correct_stock",
    )
    article = m.Article.objects.select_for_update().get(pk=article.pk)
    if revision is not None and revision != revision_of(article):
        raise ValueError(
            "Zwischenzeitlich gebucht. Artikel neu öffnen und Mengen prüfen."
        )
    if article.mix_components.exists() or not article.active:
        raise ValueError("Nur aktive physische Artikel sind buchbar")
    if kind not in dict(m.Movement.MOVEMENT_TYPES) or not note.strip():
        raise ValueError("Buchungsart und Grund erforderlich")
    if kind not in {"Korrektur", "Inventur"} and quantity <= 0:
        raise ValueError("Positive Menge erforderlich")
    if kind == "Anfangsbestand":
        if article.movements.filter(legacy=False).exists() or article.stock:
            raise ValueError(
                "Bereits gebucht. Bitte Inventur oder Korrektur verwenden."
            )
    data = dict(article=article, movement_type=kind, note=note, invoice_number=invoice)
    outgoing = kind in {"Warenausgang", "Verlust", "Umbuchung"}
    entries = [
        m.Movement(
            **data, location=location, quantity=-quantity if outgoing else quantity
        )
    ]
    if kind == "Umbuchung":
        if not target or target == location:
            raise ValueError("Abweichendes Ziel erforderlich")
        entries.append(m.Movement(**data, location=target, quantity=quantity))
    post(entries, user)


def difference(order, item, parts, before, reason):
    wanted = Counter()
    if (
        order.live
        and not order.void
        and order.status not in REVERSED | {"entwurf"}
        and not item.issue
    ):
        for part in parts:
            wanted[part.article_id, part.location] -= (
                item.quantity - item.returned
            ) * part.units
    wanted.subtract(before)
    return [
        m.Movement(
            article_id=pk,
            location=place,
            quantity=q,
            item=item,
            order=order,
            invoice_number=order.order_number,
            note=reason[:200],
            movement_type="Warenausgang"
            if q < 0
            else "Retoure"
            if order.status == "retoure" or item.returned
            else "Storno",
        )
        for (pk, place), q in wanted.items()
        if q
    ]


@transaction.atomic
def sync(order, user=None, *, refresh=False, run=None, reason="Bestellung"):
    if user is not None:
        require(user, "manage_imports" if run else "change_order")
    order = m.Order.objects.select_for_update().get(pk=order.pk)
    if order.source == "Altbestand":
        raise ValueError("Altauftrag gesperrt. Bitte Altjournal abgleichen.")
    before = defaultdict(Counter)
    for entry in order.movements.filter(legacy=False):
        before[entry.item_id][entry.article_id, entry.location] += entry.quantity
    catalog = None
    entries, changes, issues = [], [], []
    for item in order.items.select_related("article").prefetch_related("parts"):
        parts = list(item.parts.all())
        if item.kind == "Ware" and item.issue.startswith("Beide Nummern"):
            issues.append(item.issue)
            continue
        if item.kind == "Ware" and (refresh or (not parts and not item.issue)):
            catalog = catalog or Catalog()
            item.sku = item.sku or (item.article.sku if item.article else "")
            try:
                result = catalog.resolve(item.sku)
                if item.quantity <= 0 or item.returned > item.quantity:
                    raise ValueError("Paketanzahl prüfen")
            except ValueError as exc:
                if parts:
                    raise
                item.issue = str(exc)
            else:

                def snapshot(values):
                    return ", ".join(
                        f"{p.units}× #{p.article_id} @ {p.location}" for p in values
                    )

                changes.append(
                    f"{item.sku} {item.rule} ({snapshot(parts)}) → {result.rule} ({snapshot(result.parts)})"
                )
                item.article, item.rule, item.distribute = (
                    result.article,
                    result.rule,
                    result.distribute,
                )
                item.issue = ""
                item.parts.all().delete()
                parts = result.parts
                for part in parts:
                    part.item = item
                m.Allocation.objects.bulk_create(parts)
            item.save()
        if item.issue:
            issues.append(item.issue)
        entries.extend(difference(order, item, parts, before[item.pk], reason))
    order.issue = ", ".join(sorted(set(issues)))[:255]
    order.save(update_fields=["issue", "updated_at"])
    post(entries, user, run)
    m.OrderEvent.objects.create(
        order=order,
        user=user,
        run=run,
        action=" · ".join([reason, order.status, *changes]),
    )


def overlapping_count(count):
    """A later confirmation supersedes the shared snapshot, even at delta zero."""
    return (
        m.Stocktake.objects.filter(
            completed__gte=count.created_at,
            lines__balance_id__in=count.lines.values("balance_id"),
        )
        .exclude(pk=count.pk)
        .order_by("completed")
        .first()
    )


@transaction.atomic
def finish_count(stocktake, user):
    require(user, "correct_stock")
    count = m.Stocktake.objects.select_for_update().get(pk=stocktake.pk)
    if count.completed:
        raise ValueError("Inventur bereits abgeschlossen")
    # Serialize overlapping lists before checking which one was booked first.
    ids = count.lines.values("balance__article_id")
    articles = list(
        m.Article.objects.select_for_update().filter(pk__in=ids).order_by("pk")
    )
    if (
        not articles
        or any(not article.active for article in articles)
        or (m.ArticleMixComponent.objects.filter(article_id__in=ids).exists())
    ):
        raise ValueError("Nur aktive physische Artikel zählen · Liste neu erstellen")
    other = overlapping_count(count)
    if other:
        raise ValueError(
            f"Überschneidung mit Inventur #{other.pk} · Liste neu erstellen"
        )
    entries = []
    for line in count.lines.select_related("balance"):
        if line.actual is None:
            raise ValueError("Zählliste unvollständig")
        if line.difference:
            entries.append(
                m.Movement(
                    article_id=line.balance.article_id,
                    location=line.balance.location,
                    quantity=line.difference,
                    movement_type="Inventur",
                    note=f"Inventur #{count.pk} · {count.date}",
                )
            )
    post(entries, user)
    count.completed, count.confirmed_by = timezone.now(), user
    count.save()
    audit(user, f"Inventur #{count.pk} abgeschlossen")
