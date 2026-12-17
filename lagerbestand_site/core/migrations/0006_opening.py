from django.db import migrations
from django.db.models import Sum


def opening(apps, schema_editor):
    Article, Balance, Movement, Order, Item = [
        apps.get_model("core", name) for name in ("Article", "Balance", "Movement", "Order", "OrderItem")
    ]
    Movement.objects.update(legacy=True)
    totals = dict(Movement.objects.order_by().values_list("article_id").annotate(total=Sum("quantity")))
    for a in Article.objects.iterator():
        places = {s.strip() for s in (a.location_primary, a.location_secondary) if s.strip()}
        place = next(iter(places)) if len(places) == 1 else "Ungeklärt"
        Balance.objects.bulk_create([
            Balance(article=a, location=p, quantity=a.stock if p == place else 0)
            for p in places | {place}
        ])
        Movement.objects.create(article=a, quantity=a.stock, location=place,
            movement_type="Anfangsbestand",
            note=f"Migration · Altjournal {totals.get(a.pk, 0)} · gespeicherter Bestand {a.stock}")
    Order.objects.update(source="Altbestand", live=False, issue="Altbestand · Journal und Preisbasis prüfen")
    for item in Item.objects.select_related("article").iterator():
        item.sku = item.article.sku
        item.description = item.article.name
        item.save(update_fields=["sku", "description"])


class Migration(migrations.Migration):
    dependencies = [("core", "0005_warehouse")]
    operations = [migrations.RunPython(opening)]
