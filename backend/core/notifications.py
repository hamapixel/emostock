"""Permission-scoped alert inbox and personal, persistent reading receipts."""
from itertools import islice

from django.db import transaction
from django.db.models import Q
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from .catalog import allowed, forbidden, decimal_text as dt
from .cash import alert_query, can_read, sessions_for
from .models import CashSession, NotificationRead, StockAlertEpisode
from .stock import scope, name, threshold
from .views import body, error

PAGE_SIZE = 10
Source = NotificationRead.Source


def no_store(data):
    response = JsonResponse(data)
    response["Cache-Control"] = "no-store"
    return response


def active_stock(user):
    return StockAlertEpisode.objects.filter(
        resolved_at__isnull=True, balance__warehouse__in=scope(user),
        balance__warehouse__active=True, balance__product__active=True,
    )


def inbox_queries(request):
    """Both read history and current unread alerts respect today's permissions."""
    user = request.user
    if not user.is_authenticated or not user.is_active:
        return None, None
    personal = NotificationRead.objects.filter(user=user)
    stock = cash = None
    if allowed(request, "stock.view"):
        warehouses = scope(user)
        read = personal.filter(source=Source.STOCK, stock_alert__balance__warehouse__in=warehouses)
        unread = active_stock(user).exclude(pk__in=read.values("stock_alert_id")).order_by("-opened_at", "-id")
        stock = (unread, read.order_by("-read_at", "-id"))
    if can_read(request):
        read = personal.filter(source__in=[Source.CASH_OVERDUE, Source.CASH_DIFFERENCE],
                               cash_session__in=sessions_for(user))
        unread = alert_query(user).exclude(
            Q(status=CashSession.Status.OPEN, pk__in=read.filter(source=Source.CASH_OVERDUE).values("cash_session_id"))
            | Q(status=CashSession.Status.CLOSED, pk__in=read.filter(source=Source.CASH_DIFFERENCE).values("cash_session_id"))
        )
        cash = (unread, read.order_by("-read_at", "-id"))
    return stock, cash


def stock_data(alert, read_at=None):
    balance = alert.balance
    return {
        "id": alert.pk, "source": Source.STOCK, "kind": alert.kind,
        "product": balance.product.name, "warehouse": balance.warehouse.name,
        "quantity": dt(balance.quantity), "threshold": dt(threshold(balance)),
        "unit": balance.product.unit.code, "date": alert.opened_at.isoformat(),
        "read_at": read_at.isoformat() if read_at else None,
        "active": alert.resolved_at is None and balance.warehouse.active and balance.product.active,
    }


def cash_source(session):
    return Source.CASH_OVERDUE if session.status == CashSession.Status.OPEN else Source.CASH_DIFFERENCE


def cash_data(session, source, read_at=None):
    overdue = source == Source.CASH_OVERDUE
    active = (session.status == CashSession.Status.OPEN and session.business_date < timezone.localdate()
              if overdue else session.status == CashSession.Status.CLOSED and session.difference != 0 and session.difference_checked_at is None)
    return {
        "id": session.pk, "source": source, "kind": "overdue" if overdue else "difference",
        "reference": session.reference, "user": name(session.user), "date": session.business_date.isoformat(),
        "difference": dt(session.difference) if not overdue else None,
        "read_at": read_at.isoformat() if read_at else None, "active": active,
    }


def page_number(request, key, pages):
    try:
        return min(pages, max(1, int(request.GET.get(key, "1"))))
    except ValueError:
        return 1


def bucket(request, name, queries, view):
    unread, read = queries
    unread_count, read_count = unread.count(), read.count()
    count = unread_count if view == "unread" else read_count
    pages = max(1, (count + PAGE_SIZE - 1) // PAGE_SIZE)
    page = page_number(request, name + "_page", pages)
    start, end = (page - 1) * PAGE_SIZE, page * PAGE_SIZE
    if name == "stock":
        if view == "unread":
            items = [stock_data(a) for a in unread.select_related("balance__product__unit", "balance__warehouse")[start:end]]
        else:
            items = [stock_data(r.stock_alert, r.read_at) for r in read.select_related(
                "stock_alert__balance__product__unit", "stock_alert__balance__warehouse")[start:end]]
    elif view == "unread":
        items = [cash_data(s, cash_source(s)) for s in unread[start:end]]
    else:
        items = [cash_data(r.cash_session, r.source, r.read_at) for r in read.select_related("cash_session__user")[start:end]]
    return {"count": count, "unread_count": unread_count, "read_count": read_count,
            "page": page, "pages": pages, "items": items}


@require_GET
def summary(request):
    stock, cash = inbox_queries(request)
    if stock is None and cash is None:
        return forbidden()
    view = request.GET.get("view", "unread")
    if view not in ("unread", "read"):
        return error("Filtre de notification invalide.")
    result = {"view": view, "stock": None, "cash": None}
    if stock is not None:
        result["stock"] = bucket(request, "stock", stock, view)
    if cash is not None:
        result["cash"] = bucket(request, "cash", cash, view)
    for field in ("unread_count", "read_count"):
        result[field] = sum(result[group][field] for group in ("stock", "cash") if result[group] is not None)
    return no_store(result)


def save_batches(rows):
    """Bound memory and tolerate simultaneous marks from multiple devices."""
    rows = iter(rows)
    while batch := list(islice(rows, 500)):
        NotificationRead.objects.bulk_create(batch, ignore_conflicts=True, batch_size=500)


@require_POST
def mark_read(request):
    stock, cash = inbox_queries(request)
    if stock is None and cash is None:
        return forbidden()
    data = body(request)
    user = request.user
    with transaction.atomic():
        if set(data) == {"all"} and data["all"] is True:
            if stock is not None:
                save_batches(NotificationRead(user=user, source=Source.STOCK, stock_alert_id=pk)
                             for pk in stock[0].values_list("pk", flat=True).iterator(chunk_size=500))
            if cash is not None:
                save_batches(NotificationRead(user=user, source=Source.CASH_OVERDUE if status == CashSession.Status.OPEN else Source.CASH_DIFFERENCE, cash_session_id=pk)
                             for pk, status in cash[0].values_list("pk", "status").iterator(chunk_size=500))
        else:
            source, pk = data.get("source"), data.get("id")
            if set(data) != {"source", "id"} or not isinstance(source, str) or source not in Source.values or type(pk) is not int or not 0 < pk <= 2**63-1:
                return error("Notification invalide.")
            if source == Source.STOCK:
                if stock is None:
                    return forbidden()
                if not stock[1].filter(stock_alert_id=pk).exists():
                    # Recheck access on the live alert; arbitrary identifiers cannot be marked.
                    if not active_stock(user).filter(pk=pk).exists():
                        return error("Notification introuvable ou résolue.", 404)
                    NotificationRead.objects.get_or_create(user=user, source=source, stock_alert_id=pk)
            else:
                if cash is None:
                    return forbidden()
                if not cash[1].filter(source=source, cash_session_id=pk).exists():
                    status = CashSession.Status.OPEN if source == Source.CASH_OVERDUE else CashSession.Status.CLOSED
                    if not alert_query(user).filter(pk=pk, status=status).exists():
                        return error("Notification introuvable ou résolue.", 404)
                    NotificationRead.objects.get_or_create(user=user, source=source, cash_session_id=pk)
    return no_store({"ok": True})
