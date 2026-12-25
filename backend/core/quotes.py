"""Proformas: no reserved stock, no cash movement; one atomic conversion."""
from collections import defaultdict
from decimal import Decimal
from django.db import IntegrityError, transaction
from django.db.models import Q, Sum
from django.http import JsonResponse
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_GET, require_POST, require_http_methods
from .models import Quote,QuoteLine,Customer,Product,StockBalance
from .catalog import allowed,forbidden,amount,decimal_text as dt,str_field,log,fail
from .employees import paginate
from .stock import scope,warehouse_data,as_id,fail_response,name
from .sales import key_for,ref,validated_lines,finalize_sale,editor_product,sale_data,sales_for,customer_data
from .views import body,error,brand,brand_data
from .permissions import has_permission

S=Quote.Status
LINE_FIELDS=("designation","product_reference","quantity","unit_label","factor","base_quantity","base_unit","unit_price","line_total","invoice_quantity","invoice_unit","invoice_unit_price")

def in_scope(user):
    q=Quote.objects.filter(warehouse__in=scope(user))
    return q if has_permission(user,"sales.view_all") else q.filter(created_by=user)

def query(user):
    return in_scope(user).select_related("customer","warehouse","created_by","converted_sale")

def effective_status(q):
    return "expired" if q.status==S.OPEN and q.valid_until and q.valid_until<timezone.localdate() else q.status

def quote_data(q,request,detail=False,editor=False):
    sale=q.converted_sale
    can_open=bool(sale and (has_permission(request.user,"sales.view_all") or (has_permission(request.user,"sales.view_own") and sale.created_by_id==request.user.pk)))
    result={"id":q.pk,"reference":q.reference,"customer_id":q.customer_id,"customer_name":q.customer_name,"customer_phone":q.customer_phone,"customer_address":q.customer_address,"warehouse":warehouse_data(q.warehouse),"created_by":name(q.created_by),"created_at":q.created_at.isoformat(),"updated_at":q.updated_at.isoformat(),"valid_until":q.valid_until.isoformat() if q.valid_until else None,"version":q.version,"status":effective_status(q),"subtotal":dt(q.subtotal),"discount":dt(q.discount),"total":dt(q.total),"note":q.note,"sale_id":sale.pk if sale else None,"sale_reference":sale.reference if sale else None,"can_open_sale":can_open}
    if detail:
        lines=list(q.lines.select_related("product__unit","product__category","product__barcode_record").prefetch_related("product__packagings__barcode_record").order_by("id"))
        result["lines"]=[{"id":l.pk,"product_id":l.product_id,"packaging_id":l.packaging_id,"designation":l.designation,"reference":l.product_reference,"quantity":dt(l.quantity),"unit_label":l.unit_label,"factor":dt(l.factor),"base_quantity":dt(l.base_quantity),"base_unit":l.base_unit,"unit_price":dt(l.unit_price),"line_total":dt(l.line_total),"invoice_quantity":dt(l.invoice_quantity),"invoice_unit":l.invoice_unit,"invoice_unit_price":dt(l.invoice_unit_price)} for l in lines]
        if editor:
            balances=dict(StockBalance.objects.filter(warehouse=q.warehouse,product_id__in=[l.product_id for l in lines]).values_list("product_id","quantity"))
            result["editor_products"]=[editor_product(l.product,balances.get(l.product_id,Decimal(0))) for l in lines]
            result["customer"]=customer_data(q.customer)
    return result

def parse_day(value,label,required=False):
    if value in (None,"") and not required:return None
    if not isinstance(value,str) or len(value)!=10:fail(f"{label} invalide.")
    try:d=parse_date(value)
    except ValueError:d=None
    if d is None:fail(f"{label} invalide.")
    return d

def filter_status(q,status):
    today=timezone.localdate()
    if status=="open":return q.filter(status=S.OPEN).filter(Q(valid_until__isnull=True)|Q(valid_until__gte=today))
    if status=="expired":return q.filter(status=S.OPEN,valid_until__lt=today)
    if status in (S.CONVERTED,S.CANCELLED):return q.filter(status=status)
    return q

def values(request,data,previous=None):
    warehouse=scope(request.user).select_for_update().filter(pk=as_id(data.get("warehouse_id"),"Dépôt"),active=True).first()
    if not warehouse:fail("Dépôt indisponible.")
    customer=Customer.objects.select_for_update().filter(pk=as_id(data.get("customer_id"),"Client"),active=True).first()
    if not customer:fail("Sélectionnez un client actif pour la proforma.")
    rows=data.get("lines")
    if not isinstance(rows,list) or not 1<=len(rows)<=100 or any(not isinstance(r,dict) for r in rows):fail("Ajoutez entre 1 et 100 lignes.")
    ids={as_id(r.get("product_id"),"Produit") for r in rows}
    ps={p.pk:p for p in Product.objects.select_for_update().filter(pk__in=ids,active=True).order_by("id")}
    if len(ps)!=len(ids):fail("Un produit est indisponible.")
    prev=set(previous.lines.values_list("product_id","packaging_id","unit_price","factor")) if previous else set()
    prepared,subtotal,quantities=validated_lines(request,rows,ps,for_quote=True,previous_prices=prev)
    discount=amount(data.get("discount","0"),"Remise",required=True)
    if discount and not allowed(request,"sales.discount") and (not previous or discount!=previous.discount):fail("Permission de remise requise.")
    if discount>subtotal:fail("Remise supérieure au sous-total.")
    until=parse_day(data.get("valid_until"),"Date de validité")
    if until and until<timezone.localdate():fail("La date de validité ne peut pas être passée.")
    return {"warehouse":warehouse,"customer":customer,"customer_name":customer.name,"customer_phone":customer.phone,"customer_address":customer.address,"subtotal":subtotal,"discount":discount,"total":subtotal-discount,"valid_until":until,"note":str_field(data,"note",500,False)},prepared

def check_version(q,data):
    value=data.get("version")
    if type(value) is not int or value!=q.version:fail("Cette proforma a changé. Actualisez sa fiche avant de continuer.")

@require_http_methods(["GET","POST"])
def documents(request):
    if not allowed(request,"quotes.manage"):return forbidden()
    if request.method=="GET":
        q=query(request.user);search=request.GET.get("q","").strip()[:150]
        if search:q=q.filter(Q(reference__icontains=search)|Q(customer_name__icontains=search)|Q(customer_phone__icontains=search)|Q(lines__designation__icontains=search)|Q(created_by__username__icontains=search)).distinct()
        for field,param in [("warehouse_id","warehouse"),("created_by_id","seller"),("customer_id","customer")]:
            value=request.GET.get(param,"")
            if value.isdigit() and len(value)<16:q=q.filter(**{field:int(value)})
        for param,lookup in [("from","created_at__date__gte"),("to","created_at__date__lte")]:
            try:d=parse_date(request.GET.get(param,""))
            except ValueError:d=None
            if d:q=q.filter(**{lookup:d})
        counts={"open":filter_status(q,"open").count(),"expired":filter_status(q,"expired").count(),"converted":filter_status(q,S.CONVERTED).count(),"cancelled":filter_status(q,S.CANCELLED).count()}
        q=filter_status(q,request.GET.get("status"));total=q.aggregate(total=Sum("total"))["total"] or Decimal(0)
        rows,meta=paginate(q,request)
        return JsonResponse({"items":[quote_data(v,request) for v in rows],"stats":{**counts,"amount":dt(total)},**meta})
    data=body(request)
    try:
        key=key_for(data)
        with transaction.atomic():
            old=in_scope(request.user).filter(request_key=key,created_by=request.user).first()
            if old:return JsonResponse({"quote":quote_data(old,request,True)})
            attrs,lines=values(request,data)
            old=in_scope(request.user).filter(request_key=key,created_by=request.user).first()
            if old:return JsonResponse({"quote":quote_data(old,request,True)})
            q=Quote.objects.create(request_key=key,reference="TMP-"+key.hex,created_by=request.user,**attrs);ref(q,"PRO")
            QuoteLine.objects.bulk_create([QuoteLine(quote=q,**l) for l in lines])
            log(request,"quote.created",{"quote_id":q.pk,"reference":q.reference,"total":dt(q.total)})
        return JsonResponse({"quote":quote_data(q,request,True)},status=201)
    except ValidationError as exc:return fail_response(exc)
    except IntegrityError:
        old=in_scope(request.user).filter(request_key=key,created_by=request.user).first()
        if old:return JsonResponse({"quote":quote_data(old,request,True)})
        return error("Conflit lors de la création.",409)

@require_http_methods(["GET","POST"])
def detail(request,pk):
    if not allowed(request,"quotes.manage"):return forbidden()
    if request.method=="GET":
        q=query(request.user).filter(pk=pk).first()
        return JsonResponse({"quote":quote_data(q,request,True,editor=request.GET.get("editor")=="true")}) if q else error("Proforma introuvable.",404)
    data=body(request)
    try:
        with transaction.atomic():
            q=in_scope(request.user).select_for_update().filter(pk=pk).first()
            if not q:return error("Proforma introuvable.",404)
            if q.status!=S.OPEN:fail("Cette proforma n’est plus modifiable.")
            check_version(q,data)
            attrs,lines=values(request,data,q)
            for field,v in attrs.items():setattr(q,field,v)
            q.version+=1;q.save()
            q.lines.all().delete();QuoteLine.objects.bulk_create([QuoteLine(quote=q,**l) for l in lines])
            log(request,"quote.updated",{"quote_id":q.pk,"reference":q.reference,"version":q.version})
        return JsonResponse({"quote":quote_data(q,request,True)})
    except ValidationError as exc:return fail_response(exc)
    except IntegrityError:return error("Conflit lors de la modification.",409)

@require_POST
def cancel(request,pk):
    if not allowed(request,"quotes.manage"):return forbidden()
    data=body(request)
    try:
        with transaction.atomic():
            q=in_scope(request.user).select_for_update().filter(pk=pk).first()
            if not q:return error("Proforma introuvable.",404)
            if q.status==S.CANCELLED:return JsonResponse({"quote":quote_data(q,request,True)})
            if q.status==S.CONVERTED:fail("Une proforma convertie ne peut plus être annulée.")
            check_version(q,data)
            q.status=S.CANCELLED;q.version+=1;q.save(update_fields=["status","version","updated_at"])
            log(request,"quote.cancelled",{"quote_id":q.pk,"reference":q.reference})
        return JsonResponse({"quote":quote_data(q,request,True)})
    except ValidationError as exc:return fail_response(exc)

def converted_result(q,request,status=200):
    sale=q.converted_sale
    can_see=sale.created_by_id==request.user.pk or sales_for(request.user).filter(pk=sale.pk).exists()
    return JsonResponse({"quote":quote_data(q,request,True),"sale":sale_data(sale,True) if can_see else None},status=status)

@require_POST
def convert(request,pk):
    if not allowed(request,"quotes.manage","sales.create"):return forbidden()
    data=body(request)
    try:
        key=key_for(data)
        with transaction.atomic():
            # One row lock prevents even requests with different idempotency keys
            # from converting the same quote twice.
            q=in_scope(request.user).select_for_update().filter(pk=pk).first()
            if not q:return error("Proforma introuvable.",404)
            if q.status==S.CONVERTED:return converted_result(q,request)
            if effective_status(q)!=S.OPEN:fail("La proforma est annulée ou expirée. Modifiez sa validité si nécessaire.")
            check_version(q,data)
            warehouse=scope(request.user).select_for_update().filter(pk=q.warehouse_id,active=True).first()
            if not warehouse:fail("Dépôt indisponible.")
            customer=Customer.objects.select_for_update().filter(pk=q.customer_id,active=True).first()
            if not customer:fail("Client inactif. Modifiez la proforma.")
            lines=list(q.lines.order_by("id"))
            ps={p.pk:p for p in Product.objects.select_for_update().filter(pk__in={l.product_id for l in lines},active=True).order_by("id")}
            if len(ps)!=len({l.product_id for l in lines}):fail("Un produit est indisponible.")
            quantities=defaultdict(Decimal);prepared=[]
            for l in lines:
                p=ps[l.product_id]
                if p.unit.code!=l.base_unit:fail("L’unité de base a changé. Modifiez la proforma.")
                quantities[p.pk]+=l.base_quantity
                prepared.append({"product":p,**{f:getattr(l,f) for f in LINE_FIELDS}})
            # The server copies the stored prices, quantities and invoice presentation,
            # not the current catalogue price or any lines submitted by the client.
            payment_data={**data,"note":q.note}
            sale=finalize_sale(request,key,warehouse,customer,prepared,q.subtotal,q.discount,quantities,ps,payment_data,{"name":q.customer_name,"phone":q.customer_phone,"address":q.customer_address})
            q.converted_sale=sale;q.status=S.CONVERTED;q.version+=1;q.save(update_fields=["converted_sale","status","version","updated_at"])
            log(request,"quote.converted",{"quote_id":q.pk,"reference":q.reference,"sale_id":sale.pk,"sale_reference":sale.reference})
        return converted_result(q,request,201)
    except ValidationError as exc:return fail_response(exc)
    except IntegrityError:
        q=query(request.user).filter(pk=pk,status=S.CONVERTED).first()
        if q:return converted_result(q,request)
        return error("Conflit de conversion. Actualisez la proforma.",409)

@require_GET
def preview(request,pk):
    if not allowed(request,"quotes.manage","documents.print"):return forbidden()
    q=query(request.user).filter(pk=pk).first()
    if not q:return error("Proforma introuvable.",404)
    response=JsonResponse({"quote":quote_data(q,request,True),"branding":brand_data(brand(),private=True)})
    response["Cache-Control"]="no-store";return response
