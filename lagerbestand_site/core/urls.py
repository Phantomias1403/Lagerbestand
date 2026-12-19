from django.contrib.auth.decorators import login_required, permission_required
from django.urls import path

from . import (
    backup,
    cancellations,
    count_csv,
    orders,
    position_check,
    progress,
    reports,
    views,
)
from . import import_views as imports
from . import warehouse as w


def route(url, view, name, *rights):
    if rights:
        view = permission_required(
            ["core." + right for right in rights], raise_exception=True
        )(view)
    return path(url, login_required(view), name=name)


finance = "view_finance"
manage = "manage_imports"
urlpatterns = [
    path("login/", views.LoginView.as_view(), name="login"),
    route("", reports.dashboard, "dashboard"),
    route("profile/", views.ProfileView.as_view(), "profile"),
    route(
        "profiles/", views.ProfileSelectView.as_view(), "profile_select", "view_user"
    ),
    route("logout/", views.LogoutView.as_view(), "logout"),
    route("articles/", w.article_list, "article_list"),
    route("article/new/", w.article_edit, "article_create", "add_article", finance),
    route(
        "article/<int:pk>/edit/",
        w.article_edit,
        "article_update",
        "change_article",
        finance,
    ),
    route("article/<int:pk>/delete/", w.archive, "article_delete", "change_article"),
    route("article/<int:pk>/", w.history, "article_history"),
    route(
        "article/<int:article_id>/movement/",
        w.movement,
        "movement_create",
        "add_movement",
    ),
    route("journal/", w.journal, "journal"),
    route("inventory/", w.inventory, "inventory", "correct_stock"),
    route(
        "inventory/<int:pk>/csv/",
        count_csv.download,
        "count_csv",
        "correct_stock",
        "export_data",
    ),
    route("inventory/<int:pk>/", w.inventory, "count", "correct_stock"),
    route(
        "export/articles/", w.export_articles, "export_articles", "export_data", finance
    ),
    route(
        "import/", lambda req: imports.upload(req, True), "import_csv", manage, finance
    ),
    route("easybill/", imports.upload, "sales_import", manage, finance),
    route("imports/progress/", progress.status, "import_progress", manage, finance),
    route(
        "imports/<int:pk>/cancellations/",
        cancellations.review,
        "cancellations",
        manage,
        finance,
    ),
    route(
        "imports/<int:pk>/positions/",
        position_check.detail,
        "position_check",
        manage,
        finance,
    ),
    route("imports/<int:pk>/", imports.run_detail, "import_run", manage, finance),
    route("orders/", orders.listing, "order_list", finance),
    route("orders/analysis/", reports.dashboard, "order_analysis", finance),
    route("reorder/", reports.reorder, "reorder", finance),
    route("orders/new/", orders.edit, "order_create", "change_order", finance),
    route("orders/<int:pk>/", orders.detail, "order_detail", finance),
    route("orders/<int:pk>/edit/", orders.edit, "order_edit", "change_order", finance),
    route(
        "orders/<int:pk>/delete/",
        orders.action,
        "order_delete",
        "change_order",
        finance,
    ),
    route("rules/", w.rules, "rules", "manage_rules"),
    route("rules/<int:pk>/", w.rules, "variant", "manage_rules"),
    route(
        "settings/categories/",
        views.CategorySettingsView.as_view(),
        "settings_categories",
        "manage_rules",
        finance,
    ),
    route(
        "settings/endings/",
        views.EndingSettingsView.as_view(),
        "settings_endings",
        "manage_rules",
        finance,
    ),
    route(
        "settings/endings/<int:pk>/",
        views.EndingSettingsView.as_view(),
        "settings_endings_edit",
        "manage_rules",
        finance,
    ),
    route(
        "settings/api-imports/", imports.api, "settings_api_imports", manage, finance
    ),
    route(
        "settings/backup/",
        backup.settings_view,
        "settings_backup",
        "manage_backup",
        finance,
    ),
    route(
        "settings/backup/export/",
        backup.export,
        "settings_backup_export",
        "manage_backup",
        finance,
    ),
    route("messages/", views.MessageListView.as_view(), "messages"),
    route("messages/new/", views.MessageCreateView.as_view(), "message_create"),
    route(
        "logs/",
        views.ActivityLogListView.as_view(),
        "activity_logs",
        "view_activitylog",
    ),
    route("page/<slug:slug>/", views.StaticTemplateView.as_view(), "static_page"),
]
