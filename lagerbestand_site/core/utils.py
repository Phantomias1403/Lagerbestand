from __future__ import annotations

from django.conf import settings
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core.mail import EmailMessage
from django.template.loader import render_to_string

from . import models

IMPORT_HEADER_ALIASES = {
    "artikelnummer": "sku",
    "artnr": "sku",
    "artikel_nr": "sku",
    "bestand": "stock",
    "bestandsmenge": "stock",
    "menge": "stock",
    "mindestbestand": "minimum_stock",
    "mindesbestand": "minimum_stock",
    "min_stock": "minimum_stock",
    "kategorie": "category",
    "bezeichnung": "name",
    "hauptlager": "location_primary",
    "lagerplatz": "location_primary",
    "lager": "location_primary",
    "nebenlager": "location_secondary",
    "zusatzlager": "location_secondary",
    "preis": "price",
    "vk": "price",
    "verkaufspreis": "price",
}


def normalise_import_header(header: str | None) -> str:
    if not header:
        return ""
    cleaned = header.strip().lower()
    for ch in (" ", "-", ".", "\t"):
        cleaned = cleaned.replace(ch, "_")
    cleaned = cleaned.replace("__", "_").strip("_")
    return IMPORT_HEADER_ALIASES.get(cleaned, cleaned)


def normalise_import_row(row: dict[str, str]) -> dict[str, str]:
    normalised: dict[str, str] = {}
    for key, value in row.items():
        normalised_key = normalise_import_header(key)
        if not normalised_key:
            continue
        if isinstance(value, str):
            normalised[normalised_key] = value.strip()
        else:
            normalised[normalised_key] = value
    return normalised


class TokenGenerator(PasswordResetTokenGenerator):
    def _make_hash_value(self, user, timestamp):
        return f"{user.pk}{user.password}{timestamp}"


password_reset_token_generator = TokenGenerator()


def user_management_enabled() -> bool:
    return True


DEFAULT_MIN_STOCK = {
    "sticker": 1000,
    "schal": 20,
    "shirt": 10,
}


def _get_prefix_definitions() -> dict[str, tuple[models.Category, float, int]]:
    mapping: dict[str, tuple[models.Category, float, int]] = {}
    for category in models.Category.objects.all():
        prefix = (category.prefix or "").strip()
        if not prefix:
            continue
        mapping[prefix] = (
            category,
            float(category.default_price or 0),
            int(
                category.default_min_stock
                or DEFAULT_MIN_STOCK.get(category.name.lower(), 0)
            ),
        )
    return mapping


def get_category_prefixes() -> dict[str, models.Category]:
    return {prefix: cat for prefix, (cat, _, _) in _get_prefix_definitions().items()}


def get_categories() -> list[models.Category]:
    return list(models.Category.objects.order_by("name"))


def category_from_sku(sku: str) -> models.Category | None:
    sku = sku or ""
    for prefix, category in get_category_prefixes().items():
        if sku.startswith(prefix):
            return category
    return None


def price_from_sku(sku: str) -> float | None:
    for prefix, (category, price, _) in _get_prefix_definitions().items():
        if sku.startswith(prefix):
            return price
    return None


def get_default_price(category: models.Category) -> float:
    return float(category.default_price or 0)


def get_default_minimum_stock(category: models.Category) -> int:
    return int(
        category.default_min_stock or DEFAULT_MIN_STOCK.get(category.name.lower(), 0)
    )


def price_from_suffix(
    sku: str, category: models.Category | None = None
) -> float | None:
    category = category or category_from_sku(sku)
    if not category:
        return None

    try:
        article = models.Article.objects.get(sku=sku)
    except models.Article.DoesNotExist:
        article = None

    for ending in (
        models.EndingCategory.objects.select_related("category")
        .prefetch_related("components")
        .all()
    ):
        if sku.endswith(ending.suffix) and ending.category == category:
            price = float(ending.price or 0)
            multiplier = ending.csv_multiplier or 1
            has_mix_components = False
            if article and article.category == ending.category:
                has_mix_components = article.mix_components.exists()
            if not has_mix_components and ending.components.exists():
                has_mix_components = True
            if has_mix_components:
                multiplier = 1
            if multiplier and multiplier > 1:
                price /= multiplier
            return price
    return None


def csv_multiplier_from_suffix(
    sku: str, category: models.Category | None = None
) -> int | None:
    category = category or category_from_sku(sku)
    if not category:
        return None

    try:
        article = models.Article.objects.get(sku=sku)
    except models.Article.DoesNotExist:
        article = None

    for ending in (
        models.EndingCategory.objects.select_related("category")
        .prefetch_related("components")
        .all()
    ):
        if sku.endswith(ending.suffix) and ending.category == category:
            has_mix_components = False
            if article and article.category == ending.category:
                has_mix_components = article.mix_components.exists()
            if not has_mix_components and ending.components.exists():
                has_mix_components = True
            if has_mix_components:
                return 1
            return ending.csv_multiplier or 1
    return None


def get_mix_components(
    sku: str, category: models.Category | None = None
) -> list[tuple[str, int]]:
    category = category or category_from_sku(sku)
    components: list[tuple[str, int]] = []

    if category:
        try:
            article = models.Article.objects.get(sku=sku, category=category)
        except models.Article.DoesNotExist:
            article = None
        if article:
            for comp in article.mix_components.order_by("id").all():
                sku_value = (comp.component_sku or "").strip()
                if not sku_value:
                    continue
                quantity = comp.component_quantity or 1
                components.append((sku_value, max(1, quantity)))
            if components:
                return components

    for ending in (
        models.EndingCategory.objects.select_related("category")
        .prefetch_related("components")
        .all()
    ):
        if sku.endswith(ending.suffix) and (
            not category or ending.category == category
        ):
            for comp in ending.components.all():
                sku_value = (comp.component_sku or "").strip()
                if not sku_value:
                    continue
                quantity = comp.component_quantity or 1
                components.append((sku_value, max(1, quantity)))
            break
    return components


def send_email(to: str, subject: str, template: str, context: dict) -> None:
    body = render_to_string(template, context)
    email = EmailMessage(subject, body, settings.DEFAULT_FROM_EMAIL, [to])
    email.content_subtype = "html"
    email.send(fail_silently=False)


from .stock import sync as sync_stock_movements_for_order

allocate_stock_for_order = sync_stock_movements_for_order


def apply_category_defaults(category: models.Category) -> int:
    prefix = (category.prefix or "").strip()
    if not prefix:
        return 0

    minimum_stock = get_default_minimum_stock(category)
    price_value = category.default_price if category.default_price is not None else 0

    updated = 0
    prefix_lower = prefix.lower()
    for article in (
        models.Article.objects.all()
        .only("id", "sku", "category", "minimum_stock", "price")
        .iterator()
    ):
        sku_value = (article.sku or "").strip()
        if not sku_value.lower().startswith(prefix_lower):
            continue
        fields_to_update: list[str] = []
        if article.category_id != category.id:
            article.category = category
            fields_to_update.append("category")
        if article.minimum_stock != minimum_stock:
            article.minimum_stock = minimum_stock
            fields_to_update.append("minimum_stock")
        if article.price != price_value:
            article.price = price_value
            fields_to_update.append("price")
        if fields_to_update:
            article.save(update_fields=fields_to_update)
            updated += 1
    return updated


def import_articles(rows):
    from .csvio import import_articles as apply

    return apply(rows)
