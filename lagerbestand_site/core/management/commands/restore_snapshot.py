import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core import backup, models
from amazon.models import AmazonOrder


class Command(BaseCommand):
    help = "Nur vertrauenswürdige Sicherung auf frisch migrierte, leere Installation anwenden"

    def add_arguments(self, p):
        p.add_argument("archive")
        p.add_argument("--confirm-empty", action="store_true")

    @transaction.atomic
    def handle(self, *args, **opts):
        root = Path(settings.MEDIA_ROOT)
        if (
            not opts["confirm_empty"]
            or any(root.glob("*"))
            or AmazonOrder.objects.exists()
            or any(
                model.objects.exists()
                for model in models.Article._meta.app_config.get_models()
            )
        ):
            raise CommandError("Leere Installation und --confirm-empty erforderlich")
        self.stdout.write(f"Vorsicherung {backup.safety_copy()}")
        with ZipFile(opts["archive"]) as z, TemporaryDirectory() as tmp:
            data = json.loads(z.read("warehouse.json"))
            for obj in data:
                if obj["model"] == "core.user":
                    obj["fields"]["password"] = "!"
            fixture = Path(tmp) / "warehouse.json"
            fixture.write_text(json.dumps(data))
            call_command("loaddata", str(fixture))
            for name in z.namelist():
                if name.startswith("media/"):
                    path = root / name[6:]
                    if not path.resolve().is_relative_to(root.resolve()):
                        raise CommandError("Ungültiger Medienpfad")
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(z.read(name))
        self.stdout.write(
            "Wiederhergestellt. Passwörter mit changepassword neu setzen."
        )
