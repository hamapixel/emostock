"""Purchase orders, inbound receipts and isolated supplier payables.
All quantities are recorded in the product's base unit; orders do not reserve stock.
"""
import uuid
from decimal import Decimal, ROUND_HALF_UP
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.db.models import Q, F, Sum, OuterRef, Subquery
from django.http import JsonResponse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_GET, require_POST, require_http_methods
from .models import Supplier, PurchaseDocument, PurchaseLine, SupplierPayment, Product, Packaging, CatalogBarcode, Warehouse, StockDocument, StockDocumentLine
from .catalog import allowed, forbidden, amount, decimal_text as dt, str_field, log, fail
from .costs import suggested_pack_purchase
from .employees import paginate
from .stock import scope, warehouse_data, as_id, fail_response, name, assign_document_reference, apply_stock
from .views import body, error, brand, brand_data
from .cash import record_supplier_payment

K=PurchaseDocument.Kind; S=PurchaseDocument.Status
OPEN=(S.ORDERED,S.PARTIAL)
LIMIT=Decimal("100000000000000")

def read(request):return allowed(request,"purchases.view")
def financial(request):return allowed(request,"prices.purchase.view")
def manage_supplier(request):return allowed(request,"suppliers.view","suppliers.manage")
def documents_for(user):return PurchaseDocument.objects.filter(warehouse__in=scope(user))
def query(user):return documents_for(user).select_related("supplier","warehouse","order","created_by","reviewed_by","stock_document")
def supplier_data(s):return {"id":s.pk,"name":s.name,"phone":s.phone,"address":s.address,"email":s.email,"active":s.active}
def key_for(data):
    try:return uuid.UUID(str(data.get("request_key","")))
    except (ValueError,AttributeError):fail("Identifiant de requête invalide.")
def reference(prefix,obj):
    obj.reference=f"{prefix}-{timezone.localtime(obj.created_at).year}-{obj.pk:06d}";obj.save(update_fields=["reference"])

def payment_data(p):
    cash=getattr(p,"cash_movement",None)
    return {"cash_reference":cash.session.reference if cash else None,"id":p.pk,"reference":p.reference,"amount":dt(p.amount),"method":p.method,"method_label":p.get_method_display(),"note":p.note,"created_by":name(p.created_by),"created_at":p.created_at.isoformat()}
def line_data(l,show,order=False):
    row={"id":l.pk,"product_id":l.product_id,"designation":l.designation,"reference":l.product_reference,"quantity":dt(l.quantity),"unit_label":l.unit_label,"factor":dt(l.factor),"base_quantity":dt(l.base_quantity),"base_unit":l.base_unit,"order_line_id":l.order_line_id}
    if show:row.update(unit_price=dt(l.unit_price),line_total=dt(l.line_total))
    if order:
        receipts=list(l.received_lines.all())
        received=sum((r.quantity for r in receipts if r.document.status==S.VALIDATED),Decimal(0))
        pending=sum((r.quantity for r in receipts if r.document.status==S.PENDING),Decimal(0))
        row.update(received=dt(received),pending=dt(pending),remaining=dt(l.quantity-received-pending))
    return row

def document_data(d,show,detail=False):
    result={"id":d.pk,"reference":d.reference,"kind":d.kind,"kind_label":d.get_kind_display(),"status":d.status,"status_label":d.get_status_display(),"supplier":supplier_data(d.supplier),"warehouse":warehouse_data(d.warehouse),"order_id":d.order_id,"order_reference":d.order.reference if d.order else None,"stock_reference":d.stock_document.reference if d.stock_document else None,"supplier_reference":d.supplier_reference,"note":d.note,"rejection_reason":d.rejection_reason,"created_at":d.created_at.isoformat(),"created_by":name(d.created_by),"reviewed_at":d.reviewed_at.isoformat() if d.reviewed_at else None,"reviewed_by":name(d.reviewed_by)}
    result["requires_payment_validation"]=d.status==S.PENDING and d.initial_payment_amount>0
    if show:
        result.update(total=dt(d.total),paid=dt(d.paid),balance=dt(d.total-d.paid) if d.kind==K.RECEIPT and d.status==S.VALIDATED else None,initial_payment_mode=d.initial_payment_mode,initial_payment_amount=dt(d.initial_payment_amount),initial_payment_method=d.initial_payment_method)
        if d.kind==K.RECEIPT and d.status==S.VALIDATED:
            result["payment_status"]="paid" if d.total==d.paid else "partial" if d.paid else "unpaid"
    if detail:
        result["lines"]=[line_data(l,show,d.kind==K.ORDER) for l in d.lines.prefetch_related("received_lines__document").order_by("id")]
        if d.kind==K.ORDER:result["receipts"]=[document_data(r,show) for r in d.receipts.select_related("supplier","warehouse","order","stock_document","created_by","reviewed_by")]
        if show:result["payments"]=[payment_data(p) for p in d.payments.select_related("created_by","cash_movement__session")]
    return result

def filtered_docs(request,q):
    text=request.GET.get("q","").strip()[:150]
    if text:q=q.filter(Q(reference__icontains=text)|Q(supplier_reference__icontains=text)|Q(supplier__name__icontains=text)|Q(lines__designation__icontains=text)|Q(created_by__username__icontains=text)).distinct()
    for key in ("supplier","warehouse"):
        v=request.GET.get(key,"")
        if v.isdigit() and len(v)<16:q=q.filter(**{key+"_id":int(v)})
    status=request.GET.get("status")
    if status in S.values:q=q.filter(status=status)
    for param,lookup in [("from","created_at__date__gte"),("to","created_at__date__lte")]:
        value=request.GET.get(param,"")
        try:day=parse_date(value) if value else None
        except ValueError:day=None
        if day:q=q.filter(**{lookup:day})
    if financial(request):
        p=request.GET.get("payment_status")
        if p=="paid":q=q.filter(status=S.VALIDATED,paid=F("total"))
        elif p=="partial":q=q.filter(status=S.VALIDATED,paid__gt=0,paid__lt=F("total"))
        elif p=="unpaid":q=q.filter(status=S.VALIDATED,paid=0,total__gt=0)
    return q

@require_GET
def options(request):
    if not (read(request) or allowed(request,"suppliers.view")):return forbidden()
    return JsonResponse({"warehouses":[warehouse_data(w) for w in scope(request.user)],"can_see_prices":financial(request),"payment_methods":dict(SupplierPayment.Method.choices)})

@require_GET
def supplier_options(request):
    if not (read(request) or allowed(request,"suppliers.view")):return forbidden()
    q=request.GET.get("q","").strip()[:150]
    items=Supplier.objects.filter(active=True)
    if q:items=items.filter(Q(name__icontains=q)|Q(phone__icontains=q))
    return JsonResponse({"items":[supplier_data(s) for s in items[:30]]})

def supplier_fields(data):
    email=str_field(data,"email",254,False)
    if email:validate_email(email)
    return {"name":str_field(data,"name",150),"phone":str_field(data,"phone",30,False),"address":str_field(data,"address",240,False),"email":email}

@require_http_methods(["GET","POST"])
def suppliers(request):
    if not allowed(request,"suppliers.view"):return forbidden()
    if request.method=="GET":
        q=Supplier.objects.all();text=request.GET.get("q","").strip()[:150]
        if text:q=q.filter(Q(name__icontains=text)|Q(phone__icontains=text)|Q(email__icontains=text))
        active=request.GET.get("active")
        if active in ("true","false"):q=q.filter(active=active=="true")
        rows,meta=paginate(q,request)
        return JsonResponse({"items":[supplier_data(s) for s in rows],**meta})
    if not manage_supplier(request):return forbidden()
    try:
        with transaction.atomic():
            supplier=Supplier.objects.create(**supplier_fields(body(request)))
            log(request,"supplier.created",{"supplier_id":supplier.pk})
        return JsonResponse({"supplier":supplier_data(supplier)},status=201)
    except ValidationError as exc:return fail_response(exc)
    except IntegrityError:return error("Ce fournisseur existe déjà.",409)

@require_http_methods(["GET","POST"])
def supplier_detail(request,pk):
    if not allowed(request,"suppliers.view"):return forbidden()
    if request.method=="GET":
        supplier=Supplier.objects.filter(pk=pk).first()
        if not supplier:return error("Fournisseur introuvable.",404)
        result={"supplier":supplier_data(supplier),"items":[],"page":1,"pages":1,"total":0,"page_size":10}
        if read(request):
            q=query(request.user).filter(supplier=supplier,kind=K.RECEIPT,status=S.VALIDATED)
            if financial(request):
                totals=q.aggregate(total=Sum("total"),paid=Sum("paid"))
                total=totals["total"] or Decimal(0);paid=totals["paid"] or Decimal(0)
                result["stats"]={"total":dt(total),"paid":dt(paid),"balance":dt(total-paid)}
            rows,meta=paginate(filtered_docs(request,q),request)
            result.update(items=[document_data(d,financial(request)) for d in rows],**meta)
        return JsonResponse(result)
    if not manage_supplier(request):return forbidden()
    try:
        data=body(request)
        with transaction.atomic():
            s=Supplier.objects.select_for_update().filter(pk=pk).first()
            if not s:return error("Fournisseur introuvable.",404)
            active=data.get("active",s.active)
            if not isinstance(active,bool):fail("Statut invalide.")
            if not active and s.documents.filter(status__in=[*OPEN,S.PENDING]).exists():fail("Traitez les commandes et réceptions en cours avant archivage.")
            for field,value in supplier_fields(data).items():setattr(s,field,value)
            s.active=active;s.save();log(request,"supplier.updated",{"supplier_id":s.pk,"active":active})
        return JsonResponse({"supplier":supplier_data(s)})
    except ValidationError as exc:return fail_response(exc)
    except IntegrityError:return error("Ce fournisseur existe déjà.",409)

@require_GET
def products(request):
    if not read(request):return forbidden()
    q=Product.objects.filter(active=True).select_related("unit").prefetch_related("packagings")
    exact=request.GET.get("barcode")
    matched_pack_id=None
    if exact is not None:
        code=exact.strip()
        if not code or len(code)>80:return JsonResponse({"items":[]})
        record=CatalogBarcode.objects.select_related("packaging").filter(code=code).first()
        if not record or (record.packaging_id and not record.packaging.active):return JsonResponse({"items":[]})
        matched_pack_id=record.packaging_id
        q=q.filter(pk=record.product_id or record.packaging.product_id)
    search=request.GET.get("q","").strip()[:150]
    if search and exact is None:q=q.filter(Q(name__icontains=search)|Q(reference__icontains=search)|Q(barcode_record__code__icontains=search)|Q(packagings__barcode_record__code__icontains=search)).distinct()
    if financial(request):
        latest=PurchaseLine.objects.filter(product_id=OuterRef("pk"),document__kind=K.RECEIPT,document__status=S.VALIDATED,document__warehouse__in=scope(request.user)).order_by("-document__reviewed_at","-id")
        q=q.annotate(last_price=Subquery(latest.values("unit_price")[:1]),last_factor=Subquery(latest.values("factor")[:1]),last_unit=Subquery(latest.values("unit_label")[:1]))
    result=[]
    for p in q[:30]:
        row={"id":p.pk,"name":p.name,"reference":p.reference,"unit":p.unit.code,"packagings":[]}
        show_purchase=financial(request)
        for v in p.packagings.all():
            if not v.active:continue
            pack={"id":v.pk,"name":v.name,"factor":dt(v.factor)}
            if show_purchase:
                pack["purchase_price"]=dt(v.purchase_price)
                pack["suggested_purchase_price"]=dt(suggested_pack_purchase(v.purchase_price,p.purchase_price,v.factor))
            row["packagings"].append(pack)
        if show_purchase:
            row["purchase_price"]=dt(p.purchase_price)
            row["last_purchase"]={"price":dt(p.last_price),"factor":dt(p.last_factor),"unit":p.last_unit} if p.last_price is not None else None
        result.append(row)
    return JsonResponse({"items":result,**({"matched_pack_id":matched_pack_id} if exact is not None else {})})

def make_lines(document,rows,order=None,allow_price_override=False):
    if not isinstance(rows,list) or not 1<=len(rows)<=100 or any(not isinstance(r,dict) for r in rows):fail("Ajoutez entre 1 et 100 lignes valides.")
    if order:
        ids=[as_id(r.get("order_line_id"),"Ligne de commande") for r in rows]
        if len(set(ids))!=len(ids):fail("Une ligne de commande ne peut figurer qu'une fois.")
        ordered={l.pk:l for l in order.lines.filter(pk__in=ids).select_related("product__unit")}
        if len(ordered)!=len(ids):fail("Ligne de commande introuvable.")
    else:
        ids=[as_id(r.get("product_id"),"Produit") for r in rows]
        if len(set(ids))!=len(ids):fail("Regroupez les quantités d’un même produit.")
        products_by_id={p.pk:p for p in Product.objects.select_for_update().filter(pk__in=ids,active=True).order_by("id")}
        if len(products_by_id)!=len(ids):fail("Produit indisponible.")
    total=Decimal(0)
    for row,pk in zip(rows,ids):
        quantity=amount(row.get("quantity"),"Quantité",required=True,quantity=True,positive=True)
        origin=ordered[pk] if order else None
        if origin:
            p=origin.product
            if not p.active:fail(f"{origin.designation} est archivé.")
            factor,label,price=origin.factor,origin.unit_label,origin.unit_price
            if "unit_price" in row:
                if not allow_price_override:fail("Vous n’êtes pas autorisé à modifier le prix de la réception.")
                price=amount(row["unit_price"],"Prix unitaire réel",required=True)
            used=origin.received_lines.filter(document__status__in=[S.PENDING,S.VALIDATED]).aggregate(qty=Sum("quantity"))["qty"] or Decimal(0)
            if quantity>origin.quantity-used:fail(f"{origin.designation} : quantité supérieure au reliquat disponible.")
            designation,product_reference,base_unit=origin.designation,origin.product_reference,origin.base_unit
        else:
            p=products_by_id[pk];factor=Decimal(1);label=p.unit.code
            price=amount(row.get("unit_price"),"Prix unitaire",required=True)
            if row.get("packaging_id") not in (None,""):
                pack=Packaging.objects.filter(pk=as_id(row["packaging_id"],"Conditionnement"),product=p,active=True).first()
                if not pack:fail("Conditionnement invalide.")
                factor,label=pack.factor,pack.name
            designation,product_reference,base_unit=p.name,p.reference,p.unit.code
        base=amount(format(quantity*factor,"f"),"Quantité de base",required=True,quantity=True,positive=True,integer=not p.unit.allows_decimal)
        line_total=(quantity*price).quantize(Decimal("1"),rounding=ROUND_HALF_UP)
        total+=line_total
        if total>=LIMIT:fail("Montant total trop élevé.")
        PurchaseLine.objects.create(document=document,order_line=origin,product=p,designation=designation,product_reference=product_reference,quantity=quantity,unit_label=label,factor=factor,base_quantity=base,base_unit=base_unit,unit_price=price,line_total=line_total)
    document.total=total;document.save(update_fields=["total"])

def set_initial_payment(d,data,request):
    mode=data.get("payment_mode","credit")
    if mode not in ("credit","full","half","custom"):fail("Choix de paiement invalide.")
    if mode=="credit":return
    if d.kind!=K.RECEIPT:fail("Le règlement initial est réservé aux achats/réceptions.")
    if not allowed(request,"purchases.pay","prices.purchase.view"):fail("Vous n’êtes pas autorisé à enregistrer ce règlement.")
    method=data.get("payment_method")
    if method not in SupplierPayment.Method.values:fail("Mode de règlement invalide.")
    value=d.total if mode=="full" else d.total//Decimal(2) if mode=="half" else amount(data.get("payment_amount"),"Montant versé",required=True,positive=True)
    if value<0 or value>d.total:fail(f"Le paiement initial dépasse le total de l’achat. Maximum autorisé : {dt(d.total)} F.")
    if mode=="half" and value==0:fail("Le montant est trop faible pour un règlement par moitié.")
    d.initial_payment_mode=mode;d.initial_payment_amount=value;d.initial_payment_method=method
    d.save(update_fields=["initial_payment_mode","initial_payment_amount","initial_payment_method"])

@require_http_methods(["GET","POST"])
def documents(request):
    if not read(request):return forbidden()
    show=financial(request)
    if request.method=="GET":
        q=query(request.user)
        kind=request.GET.get("kind")
        if kind in K.values:q=q.filter(kind=kind)
        if request.GET.get("debts")=="true":
            if not show:return forbidden()
            q=q.filter(kind=K.RECEIPT,status=S.VALIDATED,paid__lt=F("total"))
        q=filtered_docs(request,q)
        rows,meta=paginate(q,request)
        result={"items":[document_data(d,show) for d in rows],**meta}
        if show and request.GET.get("debts")=="true":
            totals=q.aggregate(total=Sum("total"),paid=Sum("paid"))
            total=totals["total"] or Decimal(0);paid=totals["paid"] or Decimal(0)
            result["stats"]={"total":dt(total),"paid":dt(paid),"balance":dt(total-paid)}
        return JsonResponse(result)
    data=body(request);kind=data.get("kind")
    if kind not in K.values:return error("Type de document invalide.")
    if data.get("payment_mode","credit")!="credit" and not allowed(request,"prices.purchase.view","purchases.pay"):return forbidden()
    linked=kind==K.RECEIPT and data.get("order_id") not in (None,"")
    if linked:
        if not (allowed(request,"purchases.receive") or allowed(request,"purchases.create")):return forbidden()
    elif not allowed(request,"purchases.create","prices.purchase.view"):return forbidden()
    try:
        key=key_for(data)
        with transaction.atomic():
            existing=documents_for(request.user).filter(request_key=key,created_by=request.user).first()
            if existing:return JsonResponse({"document":document_data(existing,show,True)})
            order=None
            if linked:
                order=documents_for(request.user).select_for_update().filter(pk=as_id(data.get("order_id"),"Commande"),kind=K.ORDER).first()
                if not order or order.status not in OPEN:fail("Commande indisponible ou déjà clôturée.")
                supplier_id,warehouse_id=order.supplier_id,order.warehouse_id
            else:
                supplier_id=as_id(data.get("supplier_id"),"Fournisseur")
                warehouse_id=as_id(data.get("warehouse_id"),"Dépôt")
            supplier=Supplier.objects.select_for_update().filter(pk=supplier_id,active=True).first()
            warehouse=scope(request.user).select_for_update().filter(pk=warehouse_id,active=True).first()
            if not supplier or not warehouse:fail("Fournisseur ou dépôt indisponible.")
            existing=documents_for(request.user).filter(request_key=key,created_by=request.user).first()
            if existing:return JsonResponse({"document":document_data(existing,show,True)})
            d=PurchaseDocument.objects.create(request_key=key,reference="TMP-"+key.hex,kind=kind,status=S.ORDERED if kind==K.ORDER else S.PENDING,supplier=supplier,warehouse=warehouse,order=order,supplier_reference=str_field(data,"supplier_reference",80,False),note=str_field(data,"note",500,False),created_by=request.user)
            reference("BCF" if kind==K.ORDER else "ACH",d)
            make_lines(d,data.get("lines"),order,allow_price_override=allowed(request,"purchases.create","prices.purchase.view"))
            set_initial_payment(d,data,request)
            log(request,"purchase.created",{"id":d.pk,"reference":d.reference,"kind":kind})
        return JsonResponse({"document":document_data(d,show,True)},status=201)
    except ValidationError as exc:return fail_response(exc)
    except IntegrityError:
        existing=documents_for(request.user).filter(request_key=key,created_by=request.user).first()
        if existing:return JsonResponse({"document":document_data(existing,show,True)})
        return error("Requête en conflit.",409)

@require_GET
def document_detail(request,pk):
    if not read(request):return forbidden()
    d=query(request.user).filter(pk=pk).first()
    return JsonResponse({"document":document_data(d,financial(request),True)}) if d else error("Document introuvable.",404)

@require_GET
def preview(request,pk):
    if not allowed(request,"purchases.view","documents.print"):return forbidden()
    d=query(request.user).filter(pk=pk).first()
    if not d:return error("Document introuvable.",404)
    result=JsonResponse({"document":document_data(d,financial(request),True),"branding":brand_data(brand(),private=True)})
    result["Cache-Control"]="no-store";return result

@require_POST
def review(request,pk):
    if not read(request):return forbidden()
    data=body(request);action=data.get("action")
    if action not in ("validate","reject","cancel"):return error("Action invalide.")
    if not allowed(request,"purchases.create" if action=="cancel" else "purchases.receive"):return forbidden()
    show=financial(request)
    try:
        with transaction.atomic():
            d=documents_for(request.user).select_for_update().filter(pk=pk).first()
            if not d:return error("Document introuvable.",404)
            target={"validate":S.VALIDATED,"reject":S.REJECTED,"cancel":S.CANCELLED}[action]
            if d.status==target:return JsonResponse({"document":document_data(d,show,True)})
            if action=="cancel":
                if d.kind!=K.ORDER or d.status not in OPEN:fail("Commande déjà traitée.")
                if d.receipts.filter(status=S.PENDING).exists():fail("Traitez les réceptions en attente avant de clôturer.")
                d.rejection_reason=str_field(data,"reason",500)
            else:
                if d.kind!=K.RECEIPT or d.status!=S.PENDING:fail("Réception déjà traitée.")
                order=PurchaseDocument.objects.select_for_update().filter(pk=d.order_id).first() if d.order_id else None
                if action=="reject":d.rejection_reason=str_field(data,"reason",500)
                else:
                    if d.initial_payment_amount>0 and not allowed(request,"purchases.pay","prices.purchase.view"):
                        return error("Cette réception inclut un règlement. Un utilisateur autorisé à payer doit la valider.",403)
                    lines=list(d.lines.select_related("order_line").order_by("product_id"))
                    if order:
                        if order.status not in OPEN:fail("Commande clôturée.")
                        for line in lines:
                            origin=line.order_line
                            received=origin.received_lines.filter(document__status=S.VALIDATED).aggregate(qty=Sum("quantity"))["qty"] or Decimal(0)
                            if received+line.quantity>origin.quantity:fail("La réception dépasse le reliquat de commande.")
                    stock_key=uuid.uuid4()
                    st=StockDocument.objects.create(request_key=stock_key,reference="TMP-"+stock_key.hex,kind=StockDocument.Kind.ENTRY,warehouse=d.warehouse,note=f"Achat {d.reference} · {d.supplier.name}",created_by=d.created_by)
                    assign_document_reference(st)
                    for line in lines:
                        StockDocumentLine.objects.create(document=st,product=line.product,entered_quantity=line.quantity,unit_label=line.unit_label,factor=line.factor,base_quantity=line.base_quantity,base_unit=line.base_unit)
                    apply_stock(st,request.user)
                    d.stock_document=st
                    log(request,"stock.validated",{"document_id":st.pk,"reference":st.reference,"purchase_id":d.pk})
            if action=="validate" and d.initial_payment_amount>0:
                initial_key=uuid.uuid4()
                p=SupplierPayment.objects.create(document=d,request_key=initial_key,reference="TMP-"+initial_key.hex,amount=d.initial_payment_amount,method=d.initial_payment_method,note="Règlement initial à la validation",created_by=request.user)
                reference("RFF",p);record_supplier_payment(p,request.user);d.paid=d.initial_payment_amount
                log(request,"purchase.payment",{"document_id":d.pk,"payment":p.reference,"amount":dt(p.amount)})
            d.status=target;d.reviewed_by=request.user;d.reviewed_at=timezone.now();d.save()
            if action=="validate" and d.order_id:
                complete=True
                for line in order.lines.all():
                    received=line.received_lines.filter(document__status=S.VALIDATED).aggregate(qty=Sum("quantity"))["qty"] or Decimal(0)
                    if received<line.quantity:complete=False;break
                order.status=S.RECEIVED if complete else S.PARTIAL;order.save(update_fields=["status"])
            log(request,"purchase."+d.status,{"id":d.pk,"reference":d.reference})
        return JsonResponse({"document":document_data(d,show,True)})
    except ValidationError as exc:return fail_response(exc)
    except IntegrityError:return error("Conflit de validation. Actualisez le document.",409)

@require_POST
def payment(request,pk):
    if not allowed(request,"purchases.view","purchases.pay","prices.purchase.view"):return forbidden()
    data=body(request)
    try:
        key=key_for(data);value=amount(data.get("amount"),"Montant",required=True,positive=True)
        if value<=0:fail("Montant positif obligatoire.")
        method=data.get("method")
        if method not in SupplierPayment.Method.values:fail("Mode de règlement invalide.")
        with transaction.atomic():
            d=documents_for(request.user).select_for_update().filter(pk=pk,kind=K.RECEIPT,status=S.VALIDATED).first()
            if not d:return error("Achat validé introuvable.",404)
            previous=SupplierPayment.objects.filter(request_key=key,document=d,created_by=request.user).first()
            if previous:return JsonResponse({"document":document_data(d,True,True)})
            if value>d.total-d.paid:fail(f"Le règlement dépasse le reste à payer de cet achat. Maximum autorisé : {dt(d.total-d.paid)} F.")
            p=SupplierPayment.objects.create(document=d,request_key=key,reference="TMP-"+key.hex,amount=value,method=method,note=str_field(data,"note",240,False),created_by=request.user)
            reference("RFF",p)
            record_supplier_payment(p,request.user)
            d.paid+=value;d.save(update_fields=["paid"])
            log(request,"purchase.payment",{"document_id":d.pk,"payment":p.reference,"amount":dt(value)})
        return JsonResponse({"document":document_data(d,True,True)},status=201)
    except ValidationError as exc:return fail_response(exc)
    except IntegrityError:return error("Requête de règlement en conflit.",409)
