"""Indicative purchase cost per base unit; never rewrite historical cost snapshots."""
from decimal import Decimal, ROUND_HALF_UP, localcontext
from django.db.models import OuterRef, Subquery
from .models import Product, Packaging, PurchaseLine

PRICE_LIMIT=Decimal("100000000000000")

def rounded(n):return n.quantize(Decimal("1"),rounding=ROUND_HALF_UP)

def suggested_pack_purchase(price,base_price,factor):
    """Explicit pack price (including zero) wins; otherwise derive from base price."""
    if price is not None:return price
    if base_price is None:return None
    with localcontext() as ctx:
        ctx.prec=64
        value=rounded(base_price*factor)
        return value if value<PRICE_LIMIT else None

def current_costs(ids):
    if not ids:return {}
    latest=PurchaseLine.objects.filter(product_id=OuterRef("pk"),document__kind="receipt",document__status="validated").order_by("-document__reviewed_at","-document_id","-id")
    rows=Product.objects.filter(pk__in=ids).annotate(received_qty=Subquery(latest.values("base_quantity")[:1]),received_total=Subquery(latest.values("line_total")[:1])).values("pk","purchase_price","received_qty","received_total")
    with localcontext() as ctx:
        ctx.prec=64
        result={r["pk"]:(r["received_total"]/r["received_qty"] if r["received_qty"] else r["purchase_price"]) for r in rows}
        missing=[pk for pk,rate in result.items() if rate is None]
        # One stock in base units. Use a package-only catalogue cost only if all
        # explicitly priced active packages agree on the exact per-base-unit rate.
        # Different package discounts without a base price or receipt are ambiguous.
        if missing:
            samples={};ambiguous=set()
            packs=Packaging.objects.filter(product_id__in=missing,active=True,purchase_price__isnull=False).values_list("product_id","purchase_price","factor")
            for pk,price,factor in packs:
                if pk in samples:
                    other_price,other_factor=samples[pk]
                    if price*other_factor!=other_price*factor:ambiguous.add(pk)
                else:samples[pk]=(price,factor)
            for pk,(price,factor) in samples.items():
                if pk not in ambiguous:result[pk]=price/factor
        return result

def line_cost(rate,quantity):
    if rate is None:return None
    with localcontext() as ctx:
        ctx.prec=64
        return rounded(rate*quantity)
