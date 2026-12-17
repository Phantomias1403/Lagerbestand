from __future__ import annotations

from django import forms as django_forms
from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.db import transaction
from django.db.models import Q
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.views import View
from django.views.generic import ListView, TemplateView
from django.views.generic.base import RedirectView
from django.views.generic.edit import FormView

from . import forms, models, utils

User = get_user_model()


def log_activity(request: HttpRequest, action: str) -> None:
    if request.user.is_authenticated:
        models.ActivityLog.objects.create(user=request.user, action=action)


class ProfileSelectView(TemplateView):
    template_name = "core/profile_select.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["users"] = User.objects.all()
        return context


class LoginView(FormView):
    form_class = forms.LoginForm
    template_name = "core/login.html"

    def form_valid(self, form):
        user = authenticate(
            self.request,
            username=form.cleaned_data["username"],
            password=form.cleaned_data["password"],
        )
        if user is not None:
            login(self.request, user)
            return redirect("dashboard")
        messages.error(self.request, "Ungültige Anmeldedaten")
        return self.form_invalid(form)


class LogoutView(RedirectView):
    url = reverse_lazy("dashboard")

    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        logout(request)
        return super().get(request, *args, **kwargs)


class ProfileView(FormView):
    template_name = "core/profile.html"
    form_class = forms.ProfileForm

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["instance"] = self.request.user
        return kwargs

    def form_valid(self, form):
        form.save()
        log_activity(self.request, "Profil aktualisiert")
        messages.success(self.request, "Profil aktualisiert")
        return redirect("profile")


class CategorySettingsView(View):
    template_name = "core/settings_categories.html"

    def get(self, request: HttpRequest) -> HttpResponse:
        categories = models.Category.objects.all()
        category_id = request.GET.get("pk")
        instance = None
        if category_id:
            instance = get_object_or_404(models.Category, pk=category_id)
        form = forms.CategoryForm(instance=instance)
        return render(
            request, self.template_name, {"categories": categories, "form": form}
        )

    def post(self, request: HttpRequest) -> HttpResponse:
        category_id = request.POST.get("pk")
        action = request.POST.get("action")
        instance = None
        if category_id:
            instance = get_object_or_404(models.Category, pk=category_id)

        if action == "apply" and instance:
            if not instance.prefix:
                messages.error(
                    request,
                    "Kategorie besitzt keinen Prefix und kann nicht angewendet werden.",
                )
            else:
                updated = utils.apply_category_defaults(instance)
                log_activity(
                    request, f"Kategorie #{instance.pk} auf {updated} Artikel angewandt"
                )
                if updated:
                    messages.success(request, f"{updated} Artikel aktualisiert.")
                else:
                    messages.info(request, "Keine Artikel mit diesem Prefix gefunden.")
            return redirect("settings_categories")

        form = forms.CategoryForm(request.POST, instance=instance)
        if form.is_valid():
            category = form.save()
            log_activity(request, f"Kategorie #{category.pk} gespeichert")
            messages.success(request, "Kategorie gespeichert")
            return redirect("settings_categories")
        categories = models.Category.objects.all()
        return render(
            request, self.template_name, {"categories": categories, "form": form}
        )


class EndingSettingsView(View):
    template_name = "core/settings_endings.html"

    def dispatch(self, request, *args, **kwargs):
        self.ending = None
        if "pk" in kwargs:
            self.ending = get_object_or_404(models.EndingCategory, pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def get(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        form = forms.EndingCategoryForm(instance=self.ending)
        formset = forms.EndingComponentFormSet(instance=self.ending)
        endings = models.EndingCategory.objects.select_related("category").all()
        return render(
            request,
            self.template_name,
            {
                "form": form,
                "formset": formset,
                "endings": endings,
                "ending": self.ending,
            },
        )

    @transaction.atomic
    def post(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        form = forms.EndingCategoryForm(request.POST, instance=self.ending)
        formset = forms.EndingComponentFormSet(request.POST, instance=self.ending)
        if form.is_valid() and formset.is_valid():
            ending = form.save()
            formset.instance = ending
            formset.save()
            log_activity(request, f"Suffix {ending.suffix} gespeichert")
            messages.success(request, "Suffix gespeichert")
            return redirect("settings_endings")
        endings = models.EndingCategory.objects.select_related("category").all()
        return render(
            request,
            self.template_name,
            {
                "form": form,
                "formset": formset,
                "endings": endings,
                "ending": self.ending,
            },
        )


class MessageListView(ListView):
    model = models.Message
    paginate_by = 50
    template_name = "core/messages.html"

    def get_queryset(self):
        qs = super().get_queryset().select_related("sender", "receiver")
        if self.request.user.is_authenticated:
            return qs.filter(
                Q(sender=self.request.user) | Q(receiver=self.request.user)
            )
        return qs.none()


class MessageCreateView(FormView):
    template_name = "core/message_form.html"
    form_class = forms.MessageForm

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs.setdefault("initial", {})
        return kwargs

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        receiver_field = form.fields.get("receiver")
        if isinstance(receiver_field, django_forms.ModelChoiceField):
            receiver_field.queryset = User.objects.exclude(pk=self.request.user.pk)
        return form

    def form_valid(self, form):
        message = form.save(commit=False)
        message.sender = self.request.user
        message.save()
        messages.success(self.request, "Nachricht gesendet")
        return redirect("messages")


class ActivityLogListView(ListView):
    model = models.ActivityLog
    template_name = "core/activity_logs.html"
    paginate_by = 50

    def get_queryset(self):
        return models.ActivityLog.objects.select_related("user").order_by("-created_at")


class StaticTemplateView(TemplateView):
    template_name = "core/static_page.html"

    def get_template_names(self):
        slug = self.kwargs.get("slug", "info")
        return [f"core/static/{slug}.html", self.template_name]
