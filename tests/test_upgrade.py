"""Isolated subprocess so the forward-only upgrade never rolls back the test DB."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import TestCase


class UpgradeTest(TestCase):
    def test_existing_database(self):
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(
                [sys.executable, "manage.py", "shell", "-c", CHECK],
                cwd=Path(__file__).parents[1] / "lagerbestand_site",
                env={
                    **os.environ,
                    "ENV": "local",
                    "DB_ENGINE": "django.db.backends.sqlite3",
                    "DB_NAME": str(Path(tmp) / "upgrade.sqlite3"),
                },
                check=True,
            )


CHECK = """
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
old=[('core','0004_order_external_easybill_fields')]
executor=MigrationExecutor(connection)
executor.migrate(old)
apps=executor.loader.project_state(old).apps
def model(name):
    return apps.get_model('core',name)
c=model('Category').objects.create(name="Test")
u=model('User').objects.create(username="test")
a=model('Article').objects.create(name="A",sku="Test",category=c,stock=123,location_primary="G-1",location_secondary="G-2",image="test")
o=model('Order').objects.create(order_number="TEST",user=u)
model('OrderItem').objects.create(order=o,article=a,quantity=2,unit_price=3)
model('Movement').objects.create(article=a,quantity=-2,order=o)
executor=MigrationExecutor(connection)
executor.migrate(executor.loader.graph.leaf_nodes())
from core import models as m
a=m.Article.objects.get()
assert (a.stock,a.location_primary,a.location_secondary,a.image)==(123,"G-1","G-2","test")
assert a.balances.get(location="Ungeklärt").quantity==123
assert sum(b.quantity for b in a.balances.all())==123
assert a.movements.get(legacy=True).quantity==-2
assert a.movements.get(legacy=False).quantity==123
assert m.OrderItem.objects.get().order.user.username=="test"
assert m.OrderItem.objects.get().unit_price==3
"""
