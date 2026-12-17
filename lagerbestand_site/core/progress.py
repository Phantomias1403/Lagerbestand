"""Ephemeral counters shared by Gunicorn workers without exposing business data."""

from django.core.cache import caches
from django.http import JsonResponse
from django.utils.crypto import salted_hmac


def key(req):
    token = req.POST.get("progress_id") or req.GET.get("progress_id", "")
    return salted_hmac("progress", f"{req.user.pk}/{token[:64]}").hexdigest()


def indicator(req):
    if not req.POST.get("progress_id"):
        return lambda *_: None
    cache_key = key(req)

    def report(stage, n):
        caches["progress"].set(cache_key, dict(stage=stage, count=n), timeout=600)

    return report


def status(req):
    return JsonResponse(
        caches["progress"].get(key(req), {}), headers={"Cache-Control": "no-store"}
    )
