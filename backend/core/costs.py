"""Indicative last received purchase cost; never reconstruct unknown historical margin."""
from decimal import Decimal, ROUND_HALF_UP, localcontext
from django.db.models import OuterRef, Subquery
from .models import Product, PurchaseLine

def rounded(n):return n.quantize(Decimal("1"),rounding=ROUND_HALF_UP)

def current_costs(ids):
    if not ids:return {}
    latest=PurchaseLine.objects.filter(product_id=OuterRef("pk"),document__kind="receipt",document__status="validated").order_by("-document__reviewed_at","-document_id","-id")
    rows=Product.objects.filter(pk__in=ids).annotate(received_qty=Subquery(latest.values("base_quantity")[:1]),received_total=Subquery(latest.values("line_total")[:1])).values("pk","purchase_price","received_qty","received_total")
    with localcontext() as ctx:
        ctx.prec=64
        return {r["pk"]:(r["received_total"]/r["received_qty"] if r["received_qty"] else r["purchase_price"]) for r in rows}

def line_cost(rate,quantity):
    if rate is None:return None
    with localcontext() as ctx:
        ctx.prec=64
        return rounded(rate*quantity)
