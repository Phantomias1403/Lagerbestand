from __future__ import annotations

from django.conf import settings
from django.core.mail import EmailMessage
from django.template.loader import render_to_string

from . import models
from .stock import sync as sync_stock_movements_for_order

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


def category_from_sku(sku):
    matches = [
        c
        for c in models.Category.objects.exclude(prefix="")
        if sku.startswith(c.prefix)
    ]
    return matches[0] if len(matches) == 1 else None


def get_default_minimum_stock(category):
    return category.default_min_stock


def suffix(sku, category):
    category = category or category_from_sku(sku)
    if category:
        matches = [e for e in category.suffix_rules.all() if sku.endswith(e.suffix)]
        if len(matches) == 1:
            return matches[0]


def csv_multiplier_from_suffix(sku, category=None):
    rule = suffix(sku, category)
    if rule:
        return 1 if rule.components.exists() else rule.csv_multiplier


def price_from_suffix(sku, category=None):
    rule = suffix(sku, category)
    if rule and rule.csv_multiplier:
        return rule.price / (1 if rule.components.exists() else rule.csv_multiplier)


def send_email(to: str, subject: str, template: str, context: dict) -> None:
    body = render_to_string(template, context)
    email = EmailMessage(subject, body, settings.DEFAULT_FROM_EMAIL, [to])
    email.content_subtype = "html"
    email.send(fail_silently=False)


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
