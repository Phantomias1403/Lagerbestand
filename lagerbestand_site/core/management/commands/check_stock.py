from collections import Counter

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Sum

from core import models as m


class Command(BaseCommand):
    help = "Nur lesender Abgleich von Beständen, Ortsmengen und Journal seit Übernahme"

    def handle(self, *args, **opts):
        journal = Counter()
        total = Counter()
        for pk, loc, q in (
            m.Movement.objects.filter(legacy=False)
            .order_by()
            .values_list("article_id", "location")
            .annotate(n=Sum("quantity"))
        ):
            journal[pk, loc] = q
            total[pk] += q
        locations = Counter(
            {
                (pk, loc): q
                for pk, loc, q in m.Balance.objects.values_list(
                    "article_id", "location", "quantity"
                )
            }
        )
        errors = 0
        for key in journal.keys() | locations.keys():
            if journal[key] != locations[key]:
                errors += 1
                self.stderr.write(
                    f"Artikel #{key[0]} · {key[1]} · Journal {journal[key]} / Ort {locations[key]}"
                )
        for pk, sku, q in m.Article.objects.values_list("pk", "sku", "stock"):
            if total[pk] != q:
                errors += 1
                self.stderr.write(f"{sku} · Journal {total[pk]} / Gesamt {q}")
        self.stdout.write(
            f"Ungeklärte Ortsmengen {sum(1 for (_, loc), q in locations.items() if loc == 'Ungeklärt' and q)}"
        )
        self.stdout.write(
            f"Altaufträge {m.Order.objects.filter(source='Altbestand').count()}"
        )
        if errors:
            raise CommandError(f"{errors} Abweichungen")
        self.stdout.write("Journal und Bestände stimmen überein")
