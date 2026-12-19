from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING, ClassVar

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

if TYPE_CHECKING:
    from django.db.models.manager import RelatedManager


class User(AbstractUser):
    """Custom user model adding profile metadata used in the legacy Flask app."""

    display_name = models.CharField("Anzeigename", max_length=120, blank=True)
    gender = models.CharField("Geschlecht", max_length=20, blank=True)
    bio = models.TextField("Kurzbeschreibung", max_length=500, blank=True)
    profile_image = models.ImageField(
        "Profilbild", upload_to="profile_pics/", blank=True, null=True
    )

    class Meta:
        verbose_name: ClassVar[str] = "Benutzer"
        verbose_name_plural: ClassVar[str] = "Benutzer"

    def has_staff_rights(self) -> bool:
        return self.is_staff or self.is_superuser


class TimestampedModel(models.Model):
    created_at = models.DateTimeField(
        "Erstellt am", default=timezone.now, editable=False
    )
    updated_at = models.DateTimeField("Aktualisiert am", auto_now=True)

    class Meta:
        abstract: ClassVar[bool] = True


class Category(models.Model):
    id: int
    name = models.CharField(max_length=100, unique=True)
    prefix = models.CharField(max_length=20, unique=True, blank=True)
    default_price = models.DecimalField(
        max_digits=10, decimal_places=2, default=Decimal("0")
    )
    default_min_stock = models.PositiveIntegerField(default=0)

    class Meta:
        ordering: ClassVar[list[str]] = ["name"]
        verbose_name: ClassVar[str] = "Kategorie"
        verbose_name_plural: ClassVar[str] = "Kategorien"

    def __str__(self) -> str:
        return self.name


class Article(TimestampedModel):
    id: int
    name = models.CharField(max_length=120)
    sku = models.CharField(max_length=64, unique=True)
    category = models.ForeignKey(
        Category, on_delete=models.PROTECT, related_name="articles"
    )
    category_id: int
    stock = models.IntegerField(default=0, editable=False)
    active = models.BooleanField("Aktiv", default=True, db_index=True)
    brand = models.CharField("Marke", max_length=80, blank=True, db_index=True)
    topic = models.CharField("Thema", max_length=100, blank=True)
    club = models.CharField("Verein / Stadt", max_length=100, blank=True)
    format = models.CharField("Format", max_length=80, blank=True)
    unit = models.CharField("Basiseinheit", max_length=24, default="Stück")
    cost = models.DecimalField(
        "Netto-EK je Einheit (EUR)",
        max_digits=16,
        decimal_places=6,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
    )
    sale_price = models.DecimalField(
        "Netto-VK je Einheit (EUR)",
        max_digits=16,
        decimal_places=6,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
    )
    ean = models.CharField("EAN", max_length=20, blank=True)
    supplier = models.CharField("Lieferant", max_length=120, blank=True)
    lead_days = models.PositiveIntegerField("Lieferzeit (Tage)", default=0)
    target_days = models.PositiveIntegerField("Zielreichweite (Tage)", default=0)
    minimum_order = models.PositiveIntegerField("Mindestbestellmenge", default=1)
    pick_location = models.CharField("Fester Entnahmeort", max_length=80, blank=True)
    minimum_stock = models.IntegerField(default=0)
    location_primary = models.CharField(max_length=80, blank=True)
    location_secondary = models.CharField(max_length=80, blank=True)
    image = models.URLField(blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))

    if TYPE_CHECKING:
        mix_components: RelatedManager["ArticleMixComponent"]
        movements: RelatedManager["Movement"]

    class Meta(TimestampedModel.Meta):
        ordering: ClassVar[list[str]] = ["sku"]
        permissions = [
            ("view_finance", "Finanzdaten und Statistiken sehen"),
            ("correct_stock", "Korrigieren und Inventur abschließen"),
            ("export_data", "CSV exportieren"),
            ("manage_imports", "Importe bestätigen"),
            ("manage_backup", "Datensicherung verwalten"),
            ("manage_rules", "SKU-Regeln pflegen"),
        ]
        verbose_name: ClassVar[str] = "Artikel"
        verbose_name_plural: ClassVar[str] = "Artikel"

    def __str__(self) -> str:
        return f"{self.sku} - {self.name}"


class ArticleMixComponent(models.Model):
    id: int
    article = models.ForeignKey(
        Article, on_delete=models.CASCADE, related_name="mix_components"
    )
    component_sku = models.CharField(max_length=64)
    component_quantity = models.PositiveIntegerField(
        default=1, validators=[MinValueValidator(1)]
    )

    class Meta:
        verbose_name: ClassVar[str] = "Mix Komponente"
        verbose_name_plural: ClassVar[str] = "Mix Komponenten"

    def __str__(self) -> str:
        return f"{self.component_quantity}x {self.component_sku}"


class EndingCategory(models.Model):
    id: int
    category = models.ForeignKey(
        Category, on_delete=models.CASCADE, related_name="suffix_rules"
    )
    suffix = models.CharField(max_length=20, unique=True)
    price = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    csv_multiplier = models.PositiveIntegerField(default=1)

    if TYPE_CHECKING:
        components: RelatedManager["EndingComponent"]

    class Meta:
        verbose_name: ClassVar[str] = "Suffix Regel"
        verbose_name_plural: ClassVar[str] = "Suffix Regeln"

    def __str__(self) -> str:
        return f"{self.category} -> {self.suffix}"


class EndingComponent(models.Model):
    id: int
    ending = models.ForeignKey(
        EndingCategory, on_delete=models.CASCADE, related_name="components"
    )
    component_sku = models.CharField(max_length=64)
    component_quantity = models.PositiveIntegerField(
        default=1, validators=[MinValueValidator(1)]
    )

    class Meta:
        verbose_name: ClassVar[str] = "Suffix Komponente"
        verbose_name_plural: ClassVar[str] = "Suffix Komponenten"

    def __str__(self) -> str:
        return f"{self.component_quantity}x {self.component_sku}"


class Order(TimestampedModel):
    id: int
    MARKETPLACE_CHOICES = [
        ("amazon", "Amazon"),
        ("ebay", "Ebay"),
        ("etsy", "Etsy"),
        ("tiktok", "TikTok Shop"),
        ("easybill", "Easybill"),
        ("fankultur", "Fankultur Seite"),
        ("unbekannt", "Unbekannt"),
    ]
    STATUS_CHOICES = [
        ("offen", "Offen"),
        ("bezahlt", "Bezahlt"),
        ("storniert", "Storniert"),
        ("abgeschlossen", "Abgeschlossen"),
        ("versandt", "Versandt"),
        ("retoure", "Vollständig zurück im Lager"),
        ("erstattet", "Erstattet ohne Rücklauf"),
        ("entwurf", "Entwurf"),
    ]

    source = models.CharField(max_length=32, default="Manuell")
    document_key = models.CharField(max_length=140, null=True, unique=True)
    api_id = models.CharField(max_length=100, null=True, unique=True)
    marketplace_ref = models.CharField(max_length=160, null=True, unique=True)
    live = models.BooleanField(default=True)
    void = models.BooleanField(default=False)
    issue = models.CharField(max_length=255, blank=True)
    period_start = models.DateField(null=True)
    period_end = models.DateField(null=True)
    customer_name = models.CharField(max_length=120)
    customer_address = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="offen")
    marketplace = models.CharField(
        max_length=30, choices=MARKETPLACE_CHOICES, default="unbekannt"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="orders",
    )
    order_number = models.CharField(max_length=100, blank=True, db_index=True)
    order_quantity = models.PositiveIntegerField(default=0)
    external_order_date = models.DateTimeField(null=True, blank=True, db_index=True)
    external_total_price = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True
    )

    class Meta(TimestampedModel.Meta):
        ordering: ClassVar[list[str]] = ["-created_at"]
        verbose_name: ClassVar[str] = "Bestellung"
        verbose_name_plural: ClassVar[str] = "Bestellungen"

    @property
    def total_price(self) -> Decimal:
        items = list(self.items.all())
        if len({i.currency for i in items}) == 1 and all(
            i.net is not None for i in items
        ):
            return sum(i.net for i in items)
        return None

    if TYPE_CHECKING:
        items: RelatedManager["OrderItem"]
        movements: RelatedManager["Movement"]


class OrderItem(models.Model):
    id: int
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    order_id: int
    article = models.ForeignKey(
        Article, on_delete=models.PROTECT, null=True, blank=True
    )
    sku = models.CharField("Verkaufs-SKU", max_length=128, blank=True, db_index=True)
    description = models.TextField("Beschreibung", blank=True)
    quantity = models.IntegerField("Pakete", default=1)
    returned = models.PositiveIntegerField("Zurück im Lager (Pakete)", default=0)
    unit_price = models.DecimalField(
        "Netto je Paket", max_digits=20, decimal_places=6, null=True, blank=True
    )
    net = models.DecimalField(max_digits=20, decimal_places=6, null=True)
    tax = models.DecimalField(max_digits=20, decimal_places=6, null=True)
    currency = models.CharField("Währung", max_length=8, blank=True)
    raw = models.JSONField(default=dict)
    kind = models.CharField(max_length=32, default="Ware")
    issue = models.CharField(max_length=255, blank=True)
    rule = models.CharField(max_length=255, blank=True)
    distribute = models.BooleanField(default=False)
    run = models.ForeignKey(
        "ImportRun", on_delete=models.PROTECT, null=True, related_name="items"
    )

    class Meta:
        verbose_name: ClassVar[str] = "Bestellposition"
        verbose_name_plural: ClassVar[str] = "Bestellpositionen"

    def __str__(self) -> str:
        return f"{self.quantity}x {self.sku}"

    @property
    def line_total(self) -> Decimal:
        return self.net


class Movement(TimestampedModel):
    id: int
    MOVEMENT_TYPES = [
        ("Wareneingang", "Wareneingang"),
        ("Warenausgang", "Warenausgang"),
        ("Inventur", "Inventur"),
        ("Verlust", "Verlust"),
        ("Korrektur", "Korrektur"),
        ("Anfangsbestand", "Anfangsbestand"),
        ("Umbuchung", "Umbuchung"),
        ("Storno", "Storno"),
        ("Retoure", "Retoure"),
    ]

    article = models.ForeignKey(
        Article, on_delete=models.PROTECT, related_name="movements"
    )
    location = models.CharField(
        "Lagerort", max_length=80, default="Ungeklärt", db_index=True
    )
    legacy = models.BooleanField(default=False)
    user = models.ForeignKey(User, null=True, on_delete=models.PROTECT)
    item = models.ForeignKey(
        OrderItem, null=True, on_delete=models.PROTECT, related_name="movements"
    )
    run = models.ForeignKey(
        "ImportRun", null=True, on_delete=models.PROTECT, related_name="movements"
    )
    quantity = models.IntegerField()
    note = models.CharField(max_length=200, blank=True)
    movement_type = models.CharField(
        max_length=20, choices=MOVEMENT_TYPES, default="Wareneingang"
    )
    invoice_number = models.CharField(max_length=100, blank=True)
    order = models.ForeignKey(
        Order, on_delete=models.PROTECT, null=True, blank=True, related_name="movements"
    )
    order_id: int | None

    class Meta(TimestampedModel.Meta):
        ordering: ClassVar[list[str]] = ["-created_at"]
        verbose_name: ClassVar[str] = "Bewegung"
        verbose_name_plural: ClassVar[str] = "Bewegungen"

    def __str__(self) -> str:
        return f"{self.movement_type} {self.quantity} {self.article.sku}"


class Message(TimestampedModel):
    id: int
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sent_messages"
    )
    receiver = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="received_messages",
    )
    content = models.TextField(max_length=500)

    class Meta(TimestampedModel.Meta):
        ordering: ClassVar[list[str]] = ["-created_at"]
        verbose_name: ClassVar[str] = "Nachricht"
        verbose_name_plural: ClassVar[str] = "Nachrichten"

    def __str__(self) -> str:
        return f"{self.sender} -> {self.receiver}"


class ActivityLog(TimestampedModel):
    id: int
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="activity_logs",
        null=True,
    )
    action = models.CharField(max_length=255)

    class Meta(TimestampedModel.Meta):
        ordering: ClassVar[list[str]] = ["-created_at"]
        verbose_name: ClassVar[str] = "Aktivitätsprotokoll"
        verbose_name_plural: ClassVar[str] = "Aktivitätsprotokolle"

    def __str__(self) -> str:
        return f"{self.user}: {self.action}"


class Variant(models.Model):
    sku = models.CharField("Verkaufs-SKU", max_length=128, unique=True)
    article = models.ForeignKey(
        Article,
        on_delete=models.PROTECT,
        related_name="variants",
        verbose_name="Zielartikel / Mix",
    )
    multiplier = models.PositiveIntegerField(
        "Faktor", default=1, validators=[MinValueValidator(1)]
    )
    distribute = models.BooleanField(
        "Mixumsatz proportional zur Stückzahl verteilen", default=False
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(multiplier__gt=0), name="variant_positive"
            )
        ]


class Allocation(models.Model):
    """Frozen bill of materials, including unit cost at resolution time."""

    item = models.ForeignKey(OrderItem, on_delete=models.PROTECT, related_name="parts")
    article = models.ForeignKey(Article, on_delete=models.PROTECT, related_name="sales")
    units = models.PositiveIntegerField()
    cost = models.DecimalField(max_digits=16, decimal_places=6, null=True)
    location = models.CharField(max_length=80)
    unit = models.CharField(max_length=24)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["item", "article"], name="one_part"),
            models.CheckConstraint(
                condition=models.Q(units__gt=0), name="units_positive"
            ),
        ]


class Balance(models.Model):
    article = models.ForeignKey(
        Article, on_delete=models.PROTECT, related_name="balances"
    )
    location = models.CharField(max_length=80, db_index=True)
    quantity = models.IntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["article", "location"], name="one_balance")
        ]
        ordering = ["location"]


class Stocktake(TimestampedModel):
    user = models.ForeignKey(User, on_delete=models.PROTECT)
    date = models.DateField(default=timezone.localdate)
    completed = models.DateTimeField(null=True)
    confirmed_by = models.ForeignKey(
        User, on_delete=models.PROTECT, null=True, related_name="+"
    )
    scope = models.CharField(max_length=200)


class Count(models.Model):
    stocktake = models.ForeignKey(
        Stocktake, on_delete=models.CASCADE, related_name="lines"
    )
    balance = models.ForeignKey(Balance, on_delete=models.PROTECT)
    expected = models.IntegerField()
    actual = models.PositiveIntegerField(null=True)

    @property
    def difference(self):
        return None if self.actual is None else self.actual - self.expected


class ImportProfile(models.Model):
    name = models.CharField(max_length=80, unique=True)
    options = models.JSONField(default=dict)


class ImportRun(TimestampedModel):
    user = models.ForeignKey(User, null=True, on_delete=models.PROTECT)
    filename = models.CharField(max_length=255)
    source = models.CharField(max_length=32)
    options = models.JSONField(default=dict)
    rows = models.JSONField(default=list)
    result = models.JSONField(default=dict)
    state = models.CharField(max_length=32, default="Zuordnung", db_index=True)


class OrderEvent(TimestampedModel):
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="events")
    user = models.ForeignKey(User, null=True, on_delete=models.PROTECT)
    run = models.ForeignKey(
        ImportRun, on_delete=models.PROTECT, null=True, related_name="events"
    )
    action = models.TextField()


class CancellationReview(models.Model):
    """Append-only assessment of a cancellation in a particular ledger export."""

    class Decision(models.TextChoices):
        OPEN = "open", "Offen"
        REPLACEMENT = "replacement", "Ersatzrechnung bestätigt"
        FINANCIAL = "financial", "Finanzielle Korrektur ohne Warenrücklauf"
        RETURN = "return", "Warenrücklauf belegt"

    book = models.ForeignKey(ImportRun, on_delete=models.PROTECT, related_name="reviews")
    document = models.CharField(max_length=100)
    decision = models.CharField(max_length=16, choices=Decision.choices)
    replacement = models.CharField(max_length=100, blank=True)
    note = models.CharField(max_length=500)
    user = models.ForeignKey(User, on_delete=models.PROTECT)
    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering: ClassVar[list[str]] = ["-pk"]
        indexes: ClassVar[list[models.Index]] = [
            models.Index(fields=["book", "document", "id"], name="book_review_history")
        ]
