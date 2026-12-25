"""Read-only, permission-scoped notification summary for the header."""
from django.http import JsonResponse
from django.views.decorators.http import require_GET
from .catalog import allowed, forbidden, decimal_text as dt
from .cash import alert_query, can_read
from .models import StockAlertEpisode
from .stock import scope, name, threshold

PREVIEW_LIMIT = 5


@require_GET
def summary(request):
    can_stock = allowed(request, "stock.view")
    can_cash = can_read(request)
    if not (can_stock or can_cash):
        return forbidden()
    result = {"stock": None, "cash": None}
    if can_stock:
        q = StockAlertEpisode.objects.filter(
            resolved_at__isnull=True, balance__warehouse__in=scope(request.user),
            balance__warehouse__active=True, balance__product__active=True,
        ).select_related("balance__product__unit", "balance__warehouse").order_by("-opened_at", "-id")
        result["stock"] = {"count": q.count(), "items": [{
            "id": a.pk, "kind": a.kind, "product": a.balance.product.name,
            "warehouse": a.balance.warehouse.name, "quantity": dt(a.balance.quantity),
            "threshold": dt(threshold(a.balance)), "unit": a.balance.product.unit.code,
            "date": a.opened_at.isoformat(),
        } for a in q[:PREVIEW_LIMIT]]}
    if can_cash:
        q = alert_query(request.user)
        result["cash"] = {"count": q.count(), "items": [{
            "id": s.pk, "kind": "overdue" if s.status == "open" else "difference",
            "reference": s.reference, "user": name(s.user), "date": s.business_date.isoformat(),
            "difference": dt(s.difference) if s.status == "closed" else None,
        } for s in q[:PREVIEW_LIMIT]]}
    response = JsonResponse(result)
    response["Cache-Control"] = "no-store"
    return response
