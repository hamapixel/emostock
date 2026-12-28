"""Point of sale: final invoices, immutable line prices, atomic stock and cash."""
import uuid
from decimal import Decimal, ROUND_HALF_UP
from django.db import IntegrityError, transaction
from django.db.models import Q, F, Sum, Exists, OuterRef, Count, Min
from django.http import JsonResponse
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_GET, require_POST, require_http_methods
from .models import Customer,Sale,SaleLine,SalePayment,Product,Packaging,Category,Unit,CatalogBarcode,Warehouse,StockDocument,StockDocumentLine,StockBalance,CashSession,CashMovement,SupplierPayment,Quote
from .catalog import allowed,forbidden,amount,decimal_text as dt,str_field,log,fail,barcode_of
from .employees import paginate
from .stock import scope,warehouse_data,as_id,fail_response,name,assign_document_reference,apply_stock
from .cash import require_current_session,post_movement,session_data
from .conversions import display_quantity
from .views import body,error,brand,brand_data

LIMIT=Decimal("100000000000000")
def create_allowed(request):return allowed(request,"sales.create")
def quote_allowed(request):return allowed(request,"quotes.manage")
def view_allowed(request):return allowed(request,"sales.view_own") or allowed(request,"sales.view_all")
def customer_allowed(request):return allowed(request,"clients.view")
def key_for(data):
    try:return uuid.UUID(str(data.get("request_key","")))
    except (ValueError,AttributeError):fail("Identifiant de requête invalide.")
def ref(obj,prefix):
    obj.reference=f"{prefix}-{timezone.localtime(obj.created_at).year}-{obj.pk:06d}";obj.save(update_fields=["reference"])
def in_scope(user):return Sale.objects.filter(warehouse__in=scope(user))
def sales_for(user):
    from .permissions import has_permission
    q=in_scope(user)
    if has_permission(user,"sales.view_all"):return q
    if has_permission(user,"sales.view_own"):return q.filter(created_by=user)
    return q.none()

def customer_data(c):
    return {"id":c.pk,"reference":c.reference,"name":c.name,"phone":c.phone,"address":c.address,"active":c.active}

NET_TOTAL=F("total")-F("returned_amount")
NET_PAID=F("paid")-F("refunded_amount")
def payment_status(s):return "paid" if s.balance==0 else "partial" if s.net_paid else "unpaid"
def payment_data(p):
    linked=getattr(p,"cash_movement",None)
    return {"id":p.pk,"reference":p.reference,"sale_id":p.sale_id,"sale_reference":p.sale.reference,"amount":dt(p.amount),"method":p.method,"method_label":p.get_method_display(),"created_at":p.created_at.isoformat(),"created_by":name(p.created_by),"cash_reference":linked.session.reference if linked else None,"kind":linked.kind if linked else "sale_payment"}
def sale_data(s,detail=False):
    result={"id":s.pk,"reference":s.reference,"customer_id":s.customer_id,"customer_name":s.customer_name,"customer_phone":s.customer_phone,"customer_address":s.customer_address,"warehouse":warehouse_data(s.warehouse),"created_by":name(s.created_by),"created_at":s.created_at.isoformat(),"subtotal":dt(s.subtotal),"discount":dt(s.discount),"total":dt(s.net_total),"paid":dt(s.net_paid),"balance":dt(s.balance),"original_total":dt(s.total),"returned_amount":dt(s.returned_amount),"refunded_amount":dt(s.refunded_amount),"return_state":s.return_state,"payment_status":payment_status(s),"stock_reference":s.stock_document.reference,"cash_reference":s.session.reference,"note":s.note}
    if detail:
        quote=getattr(s,"source_quote",None)
        result["quote_reference"]=quote.reference if quote else None
        from .returns import quantities_returned,return_data
        sold=list(s.lines.select_related("product__unit").order_by("id"))
        returned=quantities_returned(s)
        result["lines"]=[{"id":l.pk,"product_id":l.product_id,"designation":l.designation,"reference":l.product_reference,"quantity":dt(l.quantity),"unit_label":l.unit_label,"base_quantity":dt(l.base_quantity),"base_unit":l.base_unit,"unit_price":dt(l.unit_price),"line_total":dt(l.line_total),"invoice_quantity":dt(l.invoice_quantity),"invoice_unit":l.invoice_unit,"invoice_unit_price":dt(l.invoice_unit_price),"returned_quantity":dt(returned.get(l.pk,Decimal(0))),"remaining_quantity":dt(l.base_quantity-returned.get(l.pk,Decimal(0))),"allows_decimal":l.product.unit.allows_decimal} for l in sold]
        result["returns"]=[return_data(r) for r in s.returns.select_related("sale__warehouse","created_by","stock_document","cash_movement__session")]
        result["payments"]=[payment_data(p) for p in s.payments.select_related("sale","created_by","cash_movement__session")]
    return result

def query(user):return sales_for(user).select_related("customer","warehouse","created_by","session","stock_document")

@require_GET
def options(request):
    if not (create_allowed(request) or view_allowed(request) or customer_allowed(request) or quote_allowed(request)):return forbidden()
    session=CashSession.objects.filter(user=request.user,status="open").first()
    result={"warehouses":[warehouse_data(w) for w in scope(request.user).filter(active=True)],"methods":dict(SupplierPayment.Method.choices),"today":timezone.localdate().isoformat(),"cash":session_data(session) if session else None,"categories":[{"id":c.pk,"name":c.name} for c in Category.objects.filter(active=True)],"units":[{"id":u.pk,"code":u.code,"name":u.name} for u in Unit.objects.filter(active=True)],"sellers":[]}
    if allowed(request,"sales.view_all"):
        from django.contrib.auth import get_user_model
        ids=in_scope(request.user).order_by().values("created_by_id").distinct()
        result["sellers"]=[{"id":u.pk,"name":name(u)} for u in get_user_model().objects.filter(pk__in=ids).order_by("username")]
        if quote_allowed(request):
            qids=Quote.objects.filter(warehouse__in=scope(request.user)).order_by().values("created_by_id").distinct()
            result["quote_sellers"]=[{"id":u.pk,"name":name(u)} for u in get_user_model().objects.filter(pk__in=qids).order_by("username")]
    return JsonResponse(result)

def unit_price(p,pack=None):
    if pack and pack.sale_price is not None:return pack.sale_price
    if p.sale_price is None:return None
    v=p.sale_price*(pack.factor if pack else Decimal(1))
    value=v.quantize(Decimal("1"),rounding=ROUND_HALF_UP)
    return value if value<LIMIT else None

@require_GET
def products(request):
    if not (create_allowed(request) or quote_allowed(request)):return forbidden()
    try:
        warehouse=scope(request.user).filter(pk=as_id(request.GET.get("warehouse"),"Dépôt"),active=True).first()
    except ValidationError as exc:return fail_response(exc)
    if not warehouse:return error("Dépôt indisponible.",404)
    q=Product.objects.filter(active=True).select_related("unit","category","barcode_record").prefetch_related("packagings__barcode_record").order_by("name","id")
    # A resumed draft refreshes its exact product IDs in bounded batches.
    ids=request.GET.get("ids")
    if ids is not None:
        parts=ids.split(",")
        if len(parts)>100 or any(not part.isascii() or not part.isdigit() or len(part)>16 or int(part)<1 for part in parts):
            return error("Liste de produits invalide.",400)
        q=q.filter(pk__in=[int(part) for part in parts])
    search=request.GET.get("q","").strip()[:150]
    if search:q=q.filter(Q(name__icontains=search)|Q(reference__icontains=search)|Q(barcode_record__code__icontains=search)|Q(packagings__barcode_record__code__icontains=search,packagings__active=True)).distinct()
    cat=request.GET.get("category","")
    if cat.isdigit() and len(cat)<16:q=q.filter(category_id=int(cat))
    rows,meta=paginate(q,request);rows=list(rows)
    balances=dict(StockBalance.objects.filter(warehouse=warehouse,product_id__in=[p.pk for p in rows]).values_list("product_id","quantity"))
    return JsonResponse({"items":[editor_product(p,balances.get(p.pk,Decimal(0))) for p in rows],**meta})

def editor_product(p,stock):
    packs=[{"id":v.pk,"name":v.name,"factor":dt(v.factor),"price":dt(unit_price(p,v)),"barcode":barcode_of(v)} for v in p.packagings.all() if v.active]
    return {"id":p.pk,"name":p.name,"reference":p.reference,"unit":p.unit.code,"allows_decimal":p.unit.allows_decimal,"price":dt(unit_price(p)),"barcode":barcode_of(p),"category":p.category.name,"stock":dt(stock),"active":p.active,"packagings":packs}

@require_GET
def customer_options(request):
    if not (create_allowed(request) or customer_allowed(request) or quote_allowed(request)):return forbidden()
    search=request.GET.get("q","").strip()[:150]
    q=Customer.objects.filter(active=True)
    if search:q=q.filter(Q(name__icontains=search)|Q(phone__icontains=search)|Q(reference__icontains=search))
    return JsonResponse({"items":[customer_data(c) for c in q[:25]]})

def customer_fields(data):
    return {"name":str_field(data,"name",150),"phone":str_field(data,"phone",30,False),"address":str_field(data,"address",240,False)}

@require_http_methods(["GET","POST"])
def customers(request):
    if request.method=="GET":
        if not customer_allowed(request):return forbidden()
        q=Customer.objects.all();search=request.GET.get("q","").strip()[:150]
        if search:q=q.filter(Q(name__icontains=search)|Q(phone__icontains=search)|Q(reference__icontains=search))
        active=request.GET.get("active")
        if active in ("true","false"):q=q.filter(active=active=="true")
        scoped=in_scope(request.user)
        debt_only=request.GET.get("debt")=="true"
        due=filter_paid(scoped,"due")
        if debt_only:
            q=q.filter(Exists(due.filter(customer_id=OuterRef("pk"))))
        rows,meta=paginate(q,request);rows=list(rows)
        sums={v["customer_id"]:v for v in scoped.filter(customer_id__in=[c.pk for c in rows]).values("customer_id").annotate(total_amount=Sum(NET_TOTAL),paid_amount=Sum(NET_PAID))}
        outstanding={}
        summary=None
        if debt_only:
            # Same warehouse scope and search as the visible list; independent of pagination.
            selected=due.filter(customer_id__in=q.order_by().values("pk"))
            totals=selected.aggregate(balance=Sum(NET_TOTAL-NET_PAID),invoices=Count("pk"),debtors=Count("customer_id",distinct=True))
            summary={"balance":dt(totals["balance"] or Decimal(0)),"invoices":totals["invoices"],"debtors":totals["debtors"]}
            outstanding={v["customer_id"]:v for v in due.filter(customer_id__in=[c.pk for c in rows]).values("customer_id").annotate(count=Count("pk"),oldest=Min("created_at"))}
        items=[]
        for c in rows:
            v=sums.get(c.pk,{})
            total=v.get("total_amount") or Decimal(0);paid=v.get("paid_amount") or Decimal(0)
            row={**customer_data(c),"balance":dt(total-paid)}
            if debt_only:
                info=outstanding.get(c.pk,{})
                row.update(due_count=info.get("count",0),oldest_due=info["oldest"].isoformat() if info.get("oldest") else None)
            items.append(row)
        return JsonResponse({"items":items,**meta,**({"debt_summary":summary} if debt_only else {})})
    if not allowed(request,"clients.create"):return forbidden()
    try:
        with transaction.atomic():
            c=Customer.objects.create(reference="TMP-"+uuid.uuid4().hex,**customer_fields(body(request)));ref(c,"CLI")
            log(request,"customer.created",{"customer_id":c.pk})
        return JsonResponse({"customer":customer_data(c)},status=201)
    except ValidationError as exc:return fail_response(exc)
    except IntegrityError:return error("Conflit lors de la création.",409)

@require_http_methods(["GET","POST"])
def customer_detail(request,pk):
    if not customer_allowed(request):return forbidden()
    if request.method=="GET":
        c=Customer.objects.filter(pk=pk).first()
        if not c:return error("Client introuvable.",404)
        q=in_scope(request.user).filter(customer=c)
        totals=q.aggregate(total=Sum(NET_TOTAL),paid=Sum(NET_PAID))
        total=totals["total"] or Decimal(0);paid=totals["paid"] or Decimal(0)
        q=filter_paid(q,request.GET.get("payment_status"))
        search=request.GET.get("q","").strip()[:150]
        if search:q=q.filter(reference__icontains=search)
        q=q.select_related("created_by")
        rows,meta=paginate(q,request)
        visible=set(sales_for(request.user).filter(pk__in=[s.pk for s in rows]).values_list("pk",flat=True))
        invoices=[{**invoice_data(s),"can_open":s.pk in visible} for s in rows]
        return JsonResponse({"customer":customer_data(c),"stats":{"total":dt(total),"paid":dt(paid),"balance":dt(total-paid)},"items":invoices,**meta})
    if not allowed(request,"clients.edit"):return forbidden()
    try:
        data=body(request)
        with transaction.atomic():
            c=Customer.objects.select_for_update().filter(pk=pk).first()
            if not c:return error("Client introuvable.",404)
            active=data.get("active",c.active)
            if not isinstance(active,bool):fail("Statut invalide.")
            if not active and c.sales.filter(paid__lt=F("total")-F("returned_amount")+F("refunded_amount")).exists():fail("Réglez les factures en cours avant d’archiver ce client.")
            for attr,v in customer_fields(data).items():setattr(c,attr,v)
            c.active=active;c.save();log(request,"customer.updated",{"customer_id":c.pk})
        return JsonResponse({"customer":customer_data(c)})
    except ValidationError as exc:return fail_response(exc)

def invoice_data(s):
    return {"id":s.pk,"reference":s.reference,"created_at":s.created_at.isoformat(),"total":dt(s.net_total),"paid":dt(s.net_paid),"balance":dt(s.balance),"original_total":dt(s.total),"returned_amount":dt(s.returned_amount),"refunded_amount":dt(s.refunded_amount),"return_state":s.return_state,"payment_status":payment_status(s),"created_by":name(s.created_by)}

def filter_paid(q,status):
    if status=="due":return q.filter(paid__lt=F("total")-F("returned_amount")+F("refunded_amount"))
    if status=="paid":return q.filter(paid=F("total")-F("returned_amount")+F("refunded_amount"))
    if status=="partial":return q.filter(paid__gt=F("refunded_amount"),paid__lt=F("total")-F("returned_amount")+F("refunded_amount"))
    if status=="unpaid":return q.filter(paid=F("refunded_amount"),total__gt=F("returned_amount"))
    return q

def validated_lines(request,rows,ps,for_quote=False,previous_prices=frozenset()):
    result=[];subtotal=Decimal(0);quantities={}
    for row in rows:
        p=ps[as_id(row.get("product_id"),"Produit")]
        quantity=amount(row.get("quantity"),"Quantité",required=True,quantity=True,positive=True)
        pack=None
        if row.get("packaging_id") not in (None,""):
            pack=Packaging.objects.filter(pk=as_id(row["packaging_id"],"Conditionnement"),product=p,active=True).first()
            if not pack:fail("Conditionnement indisponible.")
        factor=pack.factor if pack else Decimal(1);label=pack.name if pack else p.unit.code
        base=amount(format(quantity*factor,"f"),"Quantité de base",required=True,quantity=True,positive=True,integer=not p.unit.allows_decimal)
        expected=unit_price(p,pack)
        price=amount(row.get("unit_price"),"Prix unitaire",required=True)
        if expected is None or expected!=price:
            if not (allowed(request,"prices.sale.edit") or (expected is not None and price<expected and allowed(request,"sales.discount")) or (for_quote and (p.pk,pack.pk if pack else None,price,factor) in previous_prices)):
                fail(f"Prix de vente non autorisé ou absent : {p.name}. Actualisez le catalogue.")
        total=(quantity*price).quantize(Decimal("1"),rounding=ROUND_HALF_UP);subtotal+=total
        if subtotal>=LIMIT:fail("Montant maximal dépassé.")
        quantities[p.pk]=quantities.get(p.pk,Decimal(0))+base
        if quantities[p.pk]>=Decimal("1000000000000"):fail("Quantité maximale dépassée.")
        display_unit,display_qty=display_quantity(base,p.unit.code,[(v.name,v.factor) for v in p.packagings.filter(active=True)])
        # Convert only where the historical unit price and rounded amount stay representable in FCFA.
        computed=(price*quantity)/display_qty
        if computed==computed.to_integral_value() and computed<LIMIT and (display_qty*computed).quantize(Decimal("1"),rounding=ROUND_HALF_UP)==total:
            invoice_unit,invoice_qty,invoice_price=display_unit,display_qty,computed
        else:invoice_unit,invoice_qty,invoice_price=label,quantity,price
        result.append(dict(product=p,designation=p.name,product_reference=p.reference,quantity=quantity,unit_label=label,factor=factor,base_quantity=base,base_unit=p.unit.code,unit_price=price,line_total=total,invoice_quantity=invoice_qty,invoice_unit=invoice_unit,invoice_unit_price=invoice_price))
        if for_quote:result[-1]["packaging"]=pack
    return result,subtotal,quantities

def finalize_sale(request,key,warehouse,customer,prepared,subtotal,discount,quantities,ps,data,customer_snapshot=None):
    """Create stock exit, cash entry and sale inside the caller's atomic transaction."""
    total=subtotal-discount
    mode=data.get("payment_mode","full")
    if mode not in ("full","half","custom","credit"):fail("Type de paiement invalide.")
    paid=total if mode=="full" else total//Decimal(2) if mode=="half" else amount(data.get("payment_amount"),"Montant versé",required=True) if mode=="custom" else Decimal(0)
    if paid>total:fail(f"Montant versé supérieur au total de la facture. Maximum autorisé : {dt(total)} F.")
    if paid<total and not customer:fail("Sélectionnez un client identifié pour toute vente à crédit.")
    method=data.get("payment_method","cash")
    if paid and method not in SupplierPayment.Method.values:fail("Mode de paiement invalide.")
    # Lock order is warehouse -> products -> stock balances -> cash session.
    # Every failure rolls back the whole transaction; no stock-only or cash-only sale.
    stock_key=uuid.uuid4()
    st=StockDocument.objects.create(request_key=stock_key,reference="TMP-"+stock_key.hex,kind=StockDocument.Kind.EXIT,warehouse=warehouse,note="Vente POS",created_by=request.user)
    assign_document_reference(st)
    for pid,qty in sorted(quantities.items()):
        p=ps[pid]
        StockDocumentLine.objects.create(document=st,product=p,entered_quantity=qty,unit_label=p.unit.code,factor=1,base_quantity=qty,base_unit=p.unit.code)
    apply_stock(st,request.user)
    session=require_current_session(request.user)
    sale=Sale.objects.create(request_key=key,reference="TMP-"+key.hex,customer=customer,customer_name=customer_snapshot["name"] if customer_snapshot else customer.name if customer else "Client comptoir",customer_phone=customer_snapshot["phone"] if customer_snapshot else customer.phone if customer else "",customer_address=customer_snapshot["address"] if customer_snapshot else customer.address if customer else "",warehouse=warehouse,session=session,stock_document=st,created_by=request.user,subtotal=subtotal,discount=discount,total=total,paid=paid,note=str_field(data,"note",500,False))
    ref(sale,"FAC")
    st.note="Vente "+sale.reference;st.save(update_fields=["note"])
    from .costs import current_costs,line_cost
    costs=current_costs(quantities.keys())
    SaleLine.objects.bulk_create([SaleLine(sale=sale,cost_total=line_cost(costs.get(v["product"].pk),v["base_quantity"]),**v) for v in prepared])
    if paid:
        paykey=uuid.uuid4();p=SalePayment.objects.create(sale=sale,request_key=paykey,reference="TMP-"+paykey.hex,amount=paid,method=method,balance_before=total,created_by=request.user);ref(p,"REC")
        post_movement(session,request.user,CashMovement.Kind.SALE_PAYMENT,CashMovement.Direction.IN,method,paid,"Vente "+sale.reference,sale_payment=p)
    log(request,"stock.validated",{"document_id":st.pk,"reference":st.reference,"sale_id":sale.pk})
    log(request,"sale.created",{"sale_id":sale.pk,"reference":sale.reference,"total":dt(total),"paid":dt(paid)})
    return sale

@require_http_methods(["GET","POST"])
def documents(request):
    if request.method=="GET":
        if not view_allowed(request):return forbidden()
        q=query(request.user)
        search=request.GET.get("q","").strip()[:150]
        if search:q=q.filter(Q(reference__icontains=search)|Q(customer_name__icontains=search)|Q(customer_phone__icontains=search)|Q(lines__designation__icontains=search)|Q(created_by__username__icontains=search)).distinct()
        for field,param in [("warehouse_id","warehouse"),("created_by_id","seller"),("customer_id","customer")]:
            value=request.GET.get(param,"")
            if value.isdigit() and len(value)<16:q=q.filter(**{field:int(value)})
        for param,lookup in [("from","created_at__date__gte"),("to","created_at__date__lte")]:
            try:d=parse_date(request.GET.get(param,""))
            except ValueError:d=None
            if d:q=q.filter(**{lookup:d})
        q=filter_paid(q,request.GET.get("payment_status"))
        state=request.GET.get("return_state")
        if state in ("none","partial","full"):q=q.filter(return_state=state)
        totals=q.aggregate(total=Sum(NET_TOTAL),paid=Sum(NET_PAID))
        total=totals["total"] or Decimal(0);paid=totals["paid"] or Decimal(0)
        rows,meta=paginate(q,request)
        return JsonResponse({"items":[sale_data(s) for s in rows],"stats":{"total":dt(total),"paid":dt(paid),"balance":dt(total-paid)},**meta})
    if not create_allowed(request):return forbidden()
    data=body(request)
    try:
        key=key_for(data)
        with transaction.atomic():
            existing=in_scope(request.user).filter(request_key=key,created_by=request.user).first()
            if existing:return JsonResponse({"sale":sale_data(existing,True)})
            warehouse=scope(request.user).select_for_update().filter(pk=as_id(data.get("warehouse_id"),"Dépôt"),active=True).first()
            if not warehouse:fail("Dépôt indisponible.")
            existing=in_scope(request.user).filter(request_key=key,created_by=request.user).first()
            if existing:return JsonResponse({"sale":sale_data(existing,True)})
            customer=None
            if data.get("customer_id") not in (None,""):
                customer=Customer.objects.select_for_update().filter(pk=as_id(data["customer_id"],"Client"),active=True).first()
                if not customer:fail("Client indisponible.")
            rows=data.get("lines")
            if not isinstance(rows,list) or not 1<=len(rows)<=100 or any(not isinstance(r,dict) for r in rows):fail("Ajoutez entre 1 et 100 lignes.")
            ids={as_id(r.get("product_id"),"Produit") for r in rows}
            ps={p.pk:p for p in Product.objects.select_for_update().filter(pk__in=ids,active=True).order_by("id")}
            if len(ps)!=len(ids):fail("Un produit est indisponible.")
            prepared,subtotal,quantities=validated_lines(request,rows,ps)
            discount=amount(data.get("discount","0"),"Remise",required=True)
            if discount and not allowed(request,"sales.discount"):fail("Permission de remise requise.")
            if discount>subtotal:fail("Remise supérieure au sous-total.")
            sale=finalize_sale(request,key,warehouse,customer,prepared,subtotal,discount,quantities,ps,data)
        return JsonResponse({"sale":sale_data(sale,True)},status=201)
    except ValidationError as exc:return fail_response(exc)
    except IntegrityError:
        existing=in_scope(request.user).filter(request_key=key,created_by=request.user).first()
        if existing:return JsonResponse({"sale":sale_data(existing,True)})
        return error("Requête en conflit. Actualisez les données.",409)

@require_GET
def detail(request,pk):
    if not view_allowed(request):return forbidden()
    sale=query(request.user).filter(pk=pk).first()
    return JsonResponse({"sale":sale_data(sale,True)}) if sale else error("Vente introuvable.",404)

@require_GET
def preview(request,pk):
    if not view_allowed(request) or not allowed(request,"documents.print"):return forbidden()
    s=query(request.user).filter(pk=pk).first()
    if not s:return error("Vente introuvable.",404)
    response=JsonResponse({"sale":sale_data(s,True),"branding":brand_data(brand(),private=True)})
    response["Cache-Control"]="no-store";return response


def payment_query(user):
    return SalePayment.objects.filter(sale__warehouse__in=scope(user)).select_related("sale","created_by","cash_movement__session")

@require_POST
def pay(request,pk):
    """A later payment belongs only to this invoice and the receiving user's current cash session."""
    if not allowed(request,"clients.view","clients.pay","cash.manage_own"):return forbidden()
    data=body(request)
    try:
        key=key_for(data)
        value=amount(data.get("amount"),"Montant versé",required=True,positive=True)
        method=data.get("method","cash")
        if method not in SupplierPayment.Method.values:fail("Mode de règlement invalide.")
        note=str_field(data,"note",300,False)
        with transaction.atomic():
            s=in_scope(request.user).select_for_update().filter(pk=pk,customer__isnull=False).first()
            if not s:return error("Facture introuvable.",404)
            previous=s.payments.filter(request_key=key,created_by=request.user).first()
            if previous:
                if previous.amount!=value or previous.method!=method or previous.cash_movement.kind!=CashMovement.Kind.DEBT_PAYMENT:return error("Ce règlement a déjà été enregistré avec des données différentes.",409)
                return JsonResponse({"invoice":invoice_data(s),"payment":payment_data(previous)})
            balance=s.balance
            if value>balance:fail(f"Le montant versé dépasse le reste à payer : {dt(balance)} F.")
            session=require_current_session(request.user)
            p=SalePayment.objects.create(sale=s,request_key=key,reference="TMP-"+key.hex,amount=value,method=method,balance_before=balance,created_by=request.user)
            ref(p,"REC")
            post_movement(session,request.user,CashMovement.Kind.DEBT_PAYMENT,CashMovement.Direction.IN,method,value,
                f"Règlement {s.reference}"+(f" · {note}" if note else ""),sale_payment=p)
            s.paid+=value;s.save(update_fields=["paid"])
            log(request,"sale.payment",{"sale_id":s.pk,"reference":s.reference,"receipt":p.reference,"amount":dt(value),"balance":dt(s.balance)})
        return JsonResponse({"invoice":invoice_data(s),"payment":payment_data(p)},status=201)
    except ValidationError as exc:return fail_response(exc)
    except IntegrityError:return error("Règlement en conflit. Actualisez la facture.",409)

@require_GET
def customer_payments(request,pk):
    if not customer_allowed(request):return forbidden()
    if not Customer.objects.filter(pk=pk).exists():return error("Client introuvable.",404)
    q=payment_query(request.user).filter(sale__customer_id=pk)
    search=request.GET.get("q","").strip()[:150]
    if search:q=q.filter(Q(reference__icontains=search)|Q(sale__reference__icontains=search)|Q(created_by__username__icontains=search))
    method=request.GET.get("method")
    if method in SupplierPayment.Method.values:q=q.filter(method=method)
    rows,meta=paginate(q,request)
    return JsonResponse({"items":[payment_data(p) for p in rows],**meta})

@require_GET
def receipt(request,pk):
    if not allowed(request,"documents.print") or not (customer_allowed(request) or view_allowed(request)):return forbidden()
    permitted=Q(sale_id__in=sales_for(request.user).values("pk"))
    if customer_allowed(request):permitted|=Q(sale__customer__isnull=False)
    p=payment_query(request.user).filter(permitted,pk=pk).first()
    if not p:return error("Reçu introuvable.",404)
    # Receipt amounts are historical: subsequent payments must not change this receipt.
    previous=p.sale.payments.filter(pk__lt=p.pk).aggregate(value=Sum("amount"))["value"] or Decimal(0)
    balance_before=p.balance_before if p.balance_before is not None else p.sale.total-previous
    data={**payment_data(p),"customer_name":p.sale.customer_name,"customer_phone":p.sale.customer_phone,"customer_address":p.sale.customer_address,
          "invoice_total":dt(p.sale.total),"balance_before":dt(balance_before),"balance_after":dt(balance_before-p.amount)}
    response=JsonResponse({"payment":data,"branding":brand_data(brand(),private=True)})
    response["Cache-Control"]="no-store"
    return response
