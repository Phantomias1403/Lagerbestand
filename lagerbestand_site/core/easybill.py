"""Read-only clients. Fetch the complete batch before touching orders."""

import os
import time
from datetime import timedelta
from urllib.parse import quote

import requests
from django.utils import timezone

from . import models as m
from . import sales
from .csvio import day, number


class EasybillApiError(Exception):
    pass


class EasybillClient:
    def __init__(self):
        self.token = os.getenv("EASYBILL_API_KEY")
        if not self.token:
            raise EasybillApiError("EASYBILL_API_KEY fehlt")
        self.base = "https://api.easybill.de/rest/v1"

    def get(self, path, params=None):
        for attempt in range(4):
            delay = 2**attempt
            try:
                response = requests.request(
                    method="GET",
                    url=self.base + path,
                    params=params,
                    headers={
                        "Authorization": "Bearer " + self.token,
                        "Accept": "application/json",
                    },
                    allow_redirects=False,
                    timeout=(5, 25),
                )
                if response.status_code == 200:
                    try:
                        return response.json()
                    except ValueError:
                        raise EasybillApiError("Ungültiges JSON") from None
                if response.status_code not in (429, 500, 502, 503, 504):
                    raise EasybillApiError(f"Easybill HTTP {response.status_code}")
                wait = response.headers.get("Retry-After", "")
                if wait.isdigit():
                    delay = max(delay, int(wait))
            except requests.RequestException:
                pass
            if attempt == 3 or delay > 60:
                break
            time.sleep(delay)
        raise EasybillApiError("Easybill nicht erreichbar oder Anfragegrenze erreicht")

    def get_customers_test(self):
        return self.list_documents(limit=1)

    def list_documents(self, page=1, limit=50, updated_at_from=None):
        params = {"page": page, "limit": limit}
        if updated_at_from:
            params["updated_at_from"] = updated_at_from
        data = self.get("/documents", params)
        rows = data.get("items") if isinstance(data, dict) else data
        if not isinstance(rows, list) or not all(
            isinstance(r, dict) and r.get("id") for r in rows
        ):
            raise EasybillApiError("Unvollständige Dokumentliste")
        if (
            isinstance(data, dict)
            and data.get("pages", page) > page
            and len(rows) < limit
        ):
            raise EasybillApiError("Unvollständige Seite")
        return rows

    def get_document(self, document_id):
        data = self.get("/documents/" + quote(str(document_id), safe=""))
        if not isinstance(data, dict) or str(data.get("id")) != str(document_id):
            raise EasybillApiError("Dokument-ID stimmt nicht überein")
        return data


def normalize(data):
    kind = str(data.get("type") or "").upper()
    if not kind:
        raise EasybillApiError("Dokumenttyp fehlt")
    if (
        kind != "INVOICE"
        or data.get("is_draft")
        or data.get("status") in ("draft", "DRAFT")
    ):
        return []
    if (
        data.get("is_cancelled")
        or data.get("is_cancellation")
        or str(data.get("status")).lower() in ("cancelled", "canceled")
    ):
        raise EasybillApiError("Stornobeleg separat abgleichen")
    items = data.get("items") or data.get("positions")
    doc = data.get("number") or data.get("document_number")
    if not doc or not isinstance(items, list) or not items:
        raise EasybillApiError("Rechnung unvollständig")
    rows = []
    for item in items:
        if not isinstance(item, dict) or item.get("quantity") is None:
            raise EasybillApiError("Unvollständige Position")
        raw = {
            k: str(item[k])
            for k in (
                "single_price_net",
                "total_price_net",
                "unit_price_net",
                "vat_percent",
                "item_type",
                "discount",
            )
            if item.get(k) is not None
        }
        rows.append(
            dict(
                **raw,
                document=str(doc),
                api_id=str(data.get("id") or ""),
                type="invoice",
                date=str(data.get("document_date") or "")[:10],
                paid=str(data.get("status")).lower() == "paid",
                currency=str(data.get("currency") or ""),
                sku=str(item.get("sku") or item.get("item_number") or ""),
                number=str(item.get("number") or ""),
                description=str(item.get("description") or item.get("title") or ""),
                quantity=str(item["quantity"]),
                line_id=str(item.get("id") or ""),
            )
        )
    return rows


class EasybillOrderImporter:
    def __init__(self):
        self.client = EasybillClient()

    def fetch(
        self,
        updated_at_from=None,
        progress_callback=None,
        limit_per_page=50,
        max_pages=1000,
        cutoff=None,
    ):
        start = str(updated_at_from or (timezone.localdate() - timedelta(days=14)))
        seen = set()
        rows = []
        for page in range(1, max_pages + 1):
            batch = self.client.list_documents(
                page=page, limit=limit_per_page, updated_at_from=start
            )
            for summary in batch:
                key = str(summary["id"])
                if key in seen:
                    raise EasybillApiError("Wiederholte Seite · bitte erneut laden")
                seen.add(key)
                payload = self.client.get_document(key)
                lines = normalize({**payload, "id": key})
                if lines and (
                    not cutoff or (lines[0]["date"] and day(lines[0]["date"]) >= cutoff)
                ):
                    rows.extend(lines)
                if progress_callback:
                    progress_callback(len(seen))
            if len(batch) < limit_per_page:
                return rows
        raise EasybillApiError("Seitenlimit erreicht · Zeitraum verkleinern")

    def stage(
        self,
        rows,
        user=None,
        live=False,
        cutoff="",
        money="",
        start="",
        paid_only=False,
    ):
        if money not in ("", "cent", "major"):
            raise ValueError("Preisformat prüfen")
        if money:
            for r in rows:
                if "total_price_net" in r:
                    r["net"] = format(
                        number(r["total_price_net"], "en")
                        / (100 if money == "cent" else 1),
                        "f",
                    )
        run = m.ImportRun.objects.create(
            source="API",
            user=user,
            filename="Easybill REST",
            rows=rows,
            state="Vorschau",
            options={
                "live": live,
                "style": "en",
                "cutoff": cutoff,
                "money": money,
                "net": "line",
                "since": start,
                "paid_only": paid_only,
            },
        )
        run.result = sales.plan(run)[0]
        run.save()
        return run

    def import_latest_orders(
        self, updated_at_from=None, progress_callback=None, **kwargs
    ):
        rows = self.fetch(
            updated_at_from,
            progress_callback,
            cutoff=day(str(updated_at_from)) if updated_at_from else None,
            **kwargs,
        )
        run = sales.confirm(self.stage(rows), automatic=True)
        counts = run.result["counts"]
        return counts.get("Neu", 0), sum(
            counts.get(k, 0) for k in ["Ergänzung", "Korrektur", "Nachbuchung"]
        )

    def import_order(self, document_id):
        data = self.client.get_document(document_id)
        rows = normalize(data)
        if not rows:
            raise EasybillApiError("Keine bestätigte Rechnung")
        return bool(
            sales.confirm(self.stage(rows), automatic=True).result["counts"].get("Neu")
        )
