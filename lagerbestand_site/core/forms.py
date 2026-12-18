from __future__ import annotations

from django import forms
from django.contrib.auth import get_user_model
from django.forms import inlineformset_factory
from django.utils.translation import gettext_lazy as _

from . import models
from .csvio import MASTER

User = get_user_model()


class StyledFormMixin:
    """Apply consistent form-control classes across widgets."""

    text_like_inputs = {
        "text",
        "email",
        "number",
        "password",
        "search",
        "tel",
        "url",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            self._apply_widget_classes(widget)
            self._apply_placeholder(widget, field)

    def _apply_widget_classes(self, widget: forms.Widget) -> None:
        existing_classes = widget.attrs.get("class", "").split()

        def ensure_class(css_class: str) -> None:
            if css_class and css_class not in existing_classes:
                existing_classes.append(css_class)

        if isinstance(
            widget,
            (forms.CheckboxInput, forms.CheckboxSelectMultiple, forms.RadioSelect),
        ):
            ensure_class("form-check-input")
        elif isinstance(widget, (forms.Select, forms.SelectMultiple)):
            ensure_class("form-select")
        else:
            ensure_class("form-control")

        widget.attrs["class"] = " ".join(existing_classes).strip()

    def _apply_placeholder(self, widget: forms.Widget, field: forms.Field) -> None:
        has_placeholder = widget.attrs.get("placeholder")
        input_type = getattr(widget, "input_type", None)
        is_text_like = (
            isinstance(widget, (forms.TextInput, forms.Textarea))
            or input_type in self.text_like_inputs
        )
        if not has_placeholder and is_text_like and field.label:
            widget.attrs["placeholder"] = field.label


class LoginForm(StyledFormMixin, forms.Form):
    username = forms.CharField(label=_("Benutzername"))
    password = forms.CharField(label=_("Passwort"), widget=forms.PasswordInput)


class ProfileForm(StyledFormMixin, forms.ModelForm):
    def clean_profile_image(self):
        image = self.cleaned_data.get("profile_image")
        if (
            image
            and hasattr(image, "content_type")
            and (
                image.size > 5 * 1024 * 1024
                or image.content_type not in {"image/jpeg", "image/png", "image/webp"}
            )
        ):
            raise forms.ValidationError("JPEG, PNG oder WebP bis 5 MB wählen.")
        return image

    class Meta:
        model = User
        fields = ["username", "email", "display_name", "gender", "bio", "profile_image"]
        widgets = {
            "bio": forms.Textarea(attrs={"rows": 3}),
        }


class ArticleForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = models.Article
        fields = [k for k in MASTER if k != "stock"]
        labels = dict(
            name="Name",
            sku="SKU",
            category="Kategorie",
            minimum_stock="Mindestbestand",
            price="Bisheriger Preis",
            location_primary="Hauptlager",
            location_secondary="Nebenlager",
            image="Bild-URL",
        )

    def clean_sku(self):
        value = self.cleaned_data["sku"]
        if self.instance.pk and value != self.instance.sku:
            raise forms.ValidationError(
                "SKU ist fest. Alternative als Verkaufs-SKU anlegen."
            )
        return value


class MovementForm(StyledFormMixin, forms.ModelForm):
    target = forms.CharField(label="Ziel bei Umbuchung", required=False, max_length=80)

    class Meta:
        model = models.Movement
        fields = [
            "movement_type",
            "location",
            "target",
            "quantity",
            "note",
            "invoice_number",
        ]
        labels = dict(
            movement_type="Buchungsart",
            quantity="Menge",
            note="Grund",
            invoice_number="Belegnummer",
        )


class VariantForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = models.Variant
        fields = ["sku", "article", "multiplier", "distribute"]


class OrderForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = models.Order
        fields = [
            "order_number",
            "status",
            "marketplace",
            "external_order_date",
            "customer_name",
            "customer_address",
            "user",
        ]
        labels = dict(
            order_number="Belegnummer",
            marketplace="Vertriebskanal",
            external_order_date="Verkaufsdatum",
            customer_name="Kunde",
            customer_address="Anschrift",
            user="Bearbeitung",
        )
        widgets = {
            "customer_address": forms.Textarea(attrs={"rows": 2}),
            "external_order_date": forms.DateTimeInput(
                format="%Y-%m-%dT%H:%M", attrs={"type": "datetime-local"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["customer_name"].required = False
        if self.instance.source != "Manuell":
            for key in ["order_number", "customer_name", "customer_address"]:
                self.fields[key].disabled = True


class OrderItemForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = models.OrderItem
        fields = [
            "sku",
            "description",
            "quantity",
            "returned",
            "unit_price",
            "currency",
        ]
        widgets = {"description": forms.Textarea(attrs={"rows": 1})}

    def clean(self):
        data = super().clean()
        q = data.get("quantity") or 0
        if self.instance.kind == "Ware" and (
            q <= 0 or (data.get("returned") or 0) > q or not data.get("sku")
        ):
            raise forms.ValidationError(
                "SKU, positive Pakete und Rücklauf bis zur Verkaufsmenge erforderlich"
            )
        if (
            self.instance.pk
            and self.instance.parts.exists()
            and "sku" in self.changed_data
        ):
            raise forms.ValidationError(
                "Für gebuchte SKUs die Zuordnung über Regeln ändern."
            )
        return data


class ApiImportRangeForm(StyledFormMixin, forms.Form):
    start_datetime = forms.DateTimeField(
        label="Von",
        required=False,
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}),
    )
    end_datetime = forms.DateTimeField(
        label="Bis",
        required=False,
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}),
    )

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get("start_datetime")
        end = cleaned.get("end_datetime")
        if start and end and start > end:
            raise forms.ValidationError(
                "Der Zeitraum ist ungültig. Bitte ein korrektes Start- und Enddatum wählen."
            )
        return cleaned


class EasybillImportForm(StyledFormMixin, forms.Form):
    start_date = forms.DateField(
        label="Bestellungen ab",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}),
    )


OrderItemFormSet = inlineformset_factory(
    models.Order,
    models.OrderItem,
    form=OrderItemForm,
    extra=1,
    can_delete=False,
    min_num=1,
    validate_min=True,
)


class CategoryForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = models.Category
        fields = ["name", "prefix", "default_price", "default_min_stock"]


class EndingCategoryForm(StyledFormMixin, forms.ModelForm):
    csv_multiplier = forms.IntegerField(label="Multiplikator", min_value=1, initial=1)

    class Meta:
        model = models.EndingCategory
        fields = ["category", "suffix", "price", "csv_multiplier"]


class EndingComponentForm(StyledFormMixin, forms.ModelForm):
    def clean_component_sku(self):
        sku = self.cleaned_data["component_sku"]
        if not models.Article.objects.filter(
            sku=sku, active=True, mix_components__isnull=True
        ).exists():
            raise forms.ValidationError("Aktiver physischer Artikel erforderlich")
        return sku

    class Meta:
        model = models.EndingComponent
        fields = ["component_sku", "component_quantity"]


EndingComponentFormSet = inlineformset_factory(
    models.EndingCategory,
    models.EndingComponent,
    form=EndingComponentForm,
    extra=1,
    can_delete=True,
)


class BackupImportForm(StyledFormMixin, forms.Form):
    def clean(self):
        data = super().clean()
        if not data.get("include_orders") and not data.get("include_articles"):
            raise forms.ValidationError("Artikel oder Bestellungen auswählen.")
        return data

    file = forms.FileField(label="Backup-ZIP-Datei")
    include_articles = forms.BooleanField(required=False, initial=True)
    include_orders = forms.BooleanField(required=False, initial=True)
    confirm = forms.BooleanField(label="Vorsicherung erstellen und Auswahl einlesen")


class MessageForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = models.Message
        fields = ["receiver", "content"]
        widgets = {
            "content": forms.Textarea(attrs={"rows": 4}),
        }


class UserAdminForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = User
        fields = ["username", "email", "is_active", "is_staff", "is_superuser"]
