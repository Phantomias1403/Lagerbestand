from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from core import models, sales, stock
from core.csvio import day
from core.easybill import EasybillApiError, EasybillOrderImporter


class Command(BaseCommand):
    help = "Nur bestätigte Easybill-Rechnungen abrufen. Standard ist Analyse."

    def add_arguments(self, p):
        p.add_argument("--since")
        p.add_argument("--overlap", type=int, default=3)
        p.add_argument("--live-from")
        p.add_argument("--paid-only", action="store_true")
        p.add_argument("--total-net", choices=["cent", "major"], default="")

    def handle(self, *args, **opts):
        last = (
            models.ImportRun.objects.filter(source="API", state="Importiert", user=None)
            .order_by("-created_at")
            .first()
        )
        start = opts["since"] or str(
            (
                timezone.localdate(last.created_at)
                if last
                else timezone.localdate() - timedelta(days=14)
            )
            - timedelta(days=max(1, opts["overlap"]))
        )
        cutoff = opts["live_from"]
        try:
            day(start)
            day(cutoff)
            client = EasybillOrderImporter()
            rows = client.fetch(
                start, lambda n: self.stdout.write(str(n)) if n % 50 == 0 else None
            )
            run = client.stage(
                rows,
                live=bool(cutoff),
                cutoff=cutoff,
                money=opts["total_net"],
                start=start,
                paid_only=opts["paid_only"],
            )
            sales.confirm(run, automatic=True)
            self.stdout.write(f"Lauf #{run.pk} · {len(rows)} Positionen")
        except (EasybillApiError, ValueError) as exc:
            stock.audit(None, f"Easybill fehlgeschlagen · {exc}")
            raise CommandError(str(exc)) from exc
