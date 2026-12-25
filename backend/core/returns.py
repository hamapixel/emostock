"""Immutable credit notes: original invoice, stock and cash stay independently auditable."""
import hashlib
import json
import uuid
from decimal import Decimal, ROUND_HALF_UP, localcontext
from django.db import transaction, IntegrityError
from django.db.models import Sum, Q
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_GET, require_POST, require_http_methods
from .models import SaleReturn, SaleReturnLine, StockDocument, StockDocumentLine, CashMovement, SupplierPayment
from .catalog import allowed, forbidden, fail, amount, decimal_text as dt, str_field, log
from .employees import paginate
from .stock import name, as_id, fail_response, apply_stock, assign_document_reference
from .cash import require_current_session, post_movement
from .sales import sales_for, view_allowed, sale_data, key_for, ref
from .views import body, error, brand, brand_data

ZERO=Decimal(0)
def quantities_returned(s):
    return dict(SaleReturnLine.objects.filter(sale_line__sale=s).values("sale_line_id").annotate(qty=Sum("quantity")).values_list("sale_line_id","qty"))

def return_query(user):
    return SaleReturn.objects.filter(sale_id__in=sales_for(user).values("pk")).select_related("sale","sale__warehouse","created_by","stock_document","cash_movement__session")

def return_data(r,detail=False):
    linked=getattr(r,"cash_movement",None)
    result={"id":r.pk,"reference":r.reference,"sale_id":r.sale_id,"sale_reference":r.sale.reference,"customer":r.sale.customer_name,"customer_phone":r.sale.customer_phone,"customer_address":r.sale.customer_address,"warehouse":r.sale.warehouse.name,"created_by":name(r.created_by),"created_at":r.created_at.isoformat(),"kind":r.kind,"kind_label":r.get_kind_display(),"total":dt(r.total),"debt_reduction":dt(r.debt_reduction),"refund":dt(r.refund),"balance_before":dt(r.balance_before),"balance_after":dt(r.balance_after),"refund_method":r.get_refund_method_display() if r.refund_method else None,"stock_reference":r.stock_document.reference if r.stock_document else None,"cash_reference":linked.session.reference if linked else None,"note":r.note}
    if detail:
        result["lines"]=[{"id":l.pk,"designation":l.sale_line.designation,"quantity":dt(l.quantity),"unit":l.sale_line.base_unit,"condition":l.condition,"condition_label":l.get_condition_display(),"amount":dt(l.amount)} for l in r.lines.select_related("sale_line").order_by("sale_line_id","id")]
    return result

def rnd(v):return v.quantize(Decimal("1"),rounding=ROUND_HALF_UP)

def calculate(s,data):
    with localcontext() as ctx:
        ctx.prec=64
        return _calculate(s,data)

def _calculate(s,data):
    """Allocate invoice-level discount once, then use cumulative proportional rounding.
    Full return of any line reimburses exactly its allocated net value, even after partials.
    All quantities are historical base units.
    """
    rows=data.get("lines")
    if not isinstance(rows,list) or not 1<=len(rows)<=100 or any(not isinstance(r,dict) for r in rows):fail("Sélectionnez entre 1 et 100 articles.")
    sold=list(s.lines.select_related("product__unit").order_by("id"))
    by_id={l.pk:l for l in sold}
    prior=quantities_returned(s)
    requested={}
    for r in rows:
        lid=as_id(r.get("line_id"),"Ligne")
        if lid not in by_id or lid in requested:fail("Ligne de facture invalide ou répétée.")
        l=by_id[lid]
        good=amount(r.get("good","0"),"Quantité bon état",required=True,quantity=True,integer=not l.product.unit.allows_decimal)
        damaged=amount(r.get("damaged","0"),"Quantité défectueuse",required=True,quantity=True,integer=not l.product.unit.allows_decimal)
        if good+damaged<=0:fail("Saisissez une quantité à retourner.")
        if good+damaged+prior.get(lid,ZERO)>l.base_quantity:fail(f"{l.designation} : quantité restante dépassée.")
        requested[lid]=(good,damaged)
    cumulative=ZERO;previous_net=ZERO;credit=ZERO;prepared=[];remaining=False
    for l in sold:
        cumulative+=l.line_total
        allocated=rnd(s.total*cumulative/s.subtotal) if s.subtotal else ZERO
        line_net=allocated-previous_net;previous_net=allocated
        done=prior.get(l.pk,ZERO)
        if l.pk in requested:
            for condition,qty in zip(("good","damaged"),requested[l.pk]):
                if not qty:continue
                value=rnd(line_net*(done+qty)/l.base_quantity)-rnd(line_net*done/l.base_quantity)
                done+=qty;credit+=value
                prepared.append({"sale_line":l,"condition":condition,"quantity":qty,"amount":value})
        if done<l.base_quantity:remaining=True
    if credit>s.net_total:fail("Montant de l’avoir supérieur au total restant.")
    debt=min(credit,s.balance);refund=credit-debt
    return {"kind":"partial" if remaining else "full","total":credit,"debt_reduction":debt,"refund":refund,"balance_before":s.balance,"balance_after":s.balance-debt},prepared

def preview_data(totals,prepared):
    return {**{k:dt(v) if isinstance(v,Decimal) else v for k,v in totals.items()},"lines":[{"designation":p["sale_line"].designation,"unit":p["sale_line"].base_unit,"condition":p["condition"],"quantity":dt(p["quantity"]),"amount":dt(p["amount"])} for p in prepared]}

@require_POST
def estimate(request,pk):
    if not allowed(request,"sales.return") or not view_allowed(request):return forbidden()
    s=sales_for(request.user).filter(pk=pk).first()
    if not s:return error("Facture introuvable.",404)
    try:
        totals,prepared=calculate(s,body(request))
        return JsonResponse({"estimate":preview_data(totals,prepared)})
    except ValidationError as exc:return fail_response(exc)

@require_http_methods(["GET","POST"])
def documents(request,pk=None):
    if not view_allowed(request):return forbidden()
    if request.method=="GET":
        q=return_query(request.user)
        if pk:q=q.filter(sale_id=pk)
        search=request.GET.get("q","").strip()[:150]
        if search:q=q.filter(Q(reference__icontains=search)|Q(sale__reference__icontains=search)|Q(sale__customer_name__icontains=search)|Q(lines__sale_line__designation__icontains=search)).distinct()
        kind=request.GET.get("kind")
        if kind in SaleReturn.Kind.values:q=q.filter(kind=kind)
        for param,lookup in [("from","created_at__date__gte"),("to","created_at__date__lte")]:
            try:d=parse_date(request.GET.get(param,""))
            except ValueError:d=None
            if d:q=q.filter(**{lookup:d})
        totals=q.aggregate(total=Sum("total"),refund=Sum("refund"),debt=Sum("debt_reduction"))
        rows,meta=paginate(q,request)
        return JsonResponse({"items":[return_data(r) for r in rows],"stats":{k:dt(v or ZERO) for k,v in totals.items()},**meta})
    if not pk:return error("Sélectionnez une facture.",400)
    if not allowed(request,"sales.return"):return forbidden()
    data=body(request)
    try:
        key=key_for(data)
        fingerprint=hashlib.sha256(json.dumps(data,sort_keys=True,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()
        with transaction.atomic():
            s=sales_for(request.user).select_for_update().filter(pk=pk).first()
            if not s:return error("Facture introuvable.",404)
            old=s.returns.filter(request_key=key,created_by=request.user).first()
            if old:
                if old.payload_hash!=fingerprint:return error("Cet avoir a déjà été enregistré avec des données différentes.",409)
                return JsonResponse({"return":return_data(old,True),"sale":sale_data(s,True)})
            totals,prepared=calculate(s,data)
            for k in ("total","refund","debt_reduction","balance_after"):
                if amount(data.get("expected_"+k),k,required=True)!=totals[k]:fail("Le solde ou les quantités ont changé. Recalculez l’aperçu avant de valider.")
            note=str_field(data,"note",500)
            method=data.get("refund_method","") if totals["refund"] else ""
            if totals["refund"] and method not in SupplierPayment.Method.values:fail("Mode de remboursement invalide.")
            # Stock uses historical quantities and the selling warehouse. Non-saleable returns
            # are recorded on the credit note, never in the available balance.
            goods={}
            for row in prepared:
                if row["condition"]=="good":
                    l=row["sale_line"];goods[l.product_id]=(l,goods.get(l.product_id,(l,ZERO))[1]+row["quantity"])
            stock=None
            if goods:
                k=uuid.uuid4()
                stock=StockDocument.objects.create(request_key=k,reference="TMP-"+k.hex,kind=StockDocument.Kind.ENTRY,warehouse=s.warehouse,note="Retour "+s.reference,created_by=request.user)
                assign_document_reference(stock)
                for pid,(l,qty) in sorted(goods.items()):
                    StockDocumentLine.objects.create(document=stock,product_id=pid,entered_quantity=qty,unit_label=l.base_unit,factor=1,base_quantity=qty,base_unit=l.base_unit)
                apply_stock(stock,request.user)
            r=SaleReturn.objects.create(request_key=key,reference="TMP-"+key.hex,sale=s,created_by=request.user,stock_document=stock,note=note,refund_method=method,payload_hash=fingerprint,**totals)
            ref(r,"AVR")
            # Only saleable articles recover inventory cost; damaged goods stay a loss.
            old_goods=dict(SaleReturnLine.objects.filter(sale_line__sale=s,condition="good").values("sale_line_id").annotate(qty=Sum("quantity")).values_list("sale_line_id","qty"))
            with localcontext() as ctx:
                ctx.prec=64
                for v in prepared:
                    l=v["sale_line"];previous=old_goods.get(l.pk,ZERO)
                    if v["condition"]=="damaged":v["restock_cost"]=ZERO
                    elif l.cost_total is None:v["restock_cost"]=None
                    else:v["restock_cost"]=rnd(l.cost_total*(previous+v["quantity"])/l.base_quantity)-rnd(l.cost_total*previous/l.base_quantity)
            SaleReturnLine.objects.bulk_create([SaleReturnLine(document=r,**v) for v in prepared])
            if r.refund:
                session=require_current_session(request.user)
                post_movement(session,request.user,CashMovement.Kind.SALE_REFUND,CashMovement.Direction.OUT,method,r.refund,"Remboursement "+r.reference+" · "+s.reference,sale_return=r)
            if stock:
                stock.note="Retour "+r.reference+" · "+s.reference;stock.save(update_fields=["note"])
                log(request,"stock.validated",{"document_id":stock.pk,"reference":stock.reference,"return_id":r.pk})
            s.returned_amount+=r.total;s.refunded_amount+=r.refund;s.return_state=r.kind
            s.save(update_fields=["returned_amount","refunded_amount","return_state"])
            log(request,"sale.return",{"sale_id":s.pk,"reference":r.reference,"total":dt(r.total),"refund":dt(r.refund),"debt_reduction":dt(r.debt_reduction)})
        return JsonResponse({"return":return_data(r,True),"sale":sale_data(s,True)},status=201)
    except ValidationError as exc:return fail_response(exc)
    except IntegrityError:return error("Retour en conflit. Actualisez la facture.",409)

@require_GET
def detail(request,pk):
    if not view_allowed(request):return forbidden()
    r=return_query(request.user).filter(pk=pk).first()
    return JsonResponse({"return":return_data(r,True)}) if r else error("Avoir introuvable.",404)

@require_GET
def preview(request,pk):
    if not view_allowed(request) or not allowed(request,"documents.print"):return forbidden()
    r=return_query(request.user).filter(pk=pk).first()
    if not r:return error("Avoir introuvable.",404)
    response=JsonResponse({"return":return_data(r,True),"branding":brand_data(brand(),private=True)})
    response["Cache-Control"]="no-store"
    return response
