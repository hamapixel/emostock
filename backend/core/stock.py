"""Stock in base units: immutable journal, atomic review and warehouse-scoped visibility."""
import uuid
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q, F
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST, require_http_methods
from .models import Warehouse, StockBalance, StockDocument, StockDocumentLine, StockLedger, StockAlertEpisode, Product, Packaging
from .catalog import allowed, forbidden, amount, decimal_text as dt, str_field, log, fail
from .employees import paginate
from .views import body, error, brand, brand_data

K = StockDocument.Kind
S = StockDocument.Status
RIGHTS = {K.ENTRY:"stock.entry", K.EXIT:"stock.exit", K.TRANSFER:"stock.transfer", K.INVENTORY:"stock.inventory"}
REFERENCE_PREFIX = {K.ENTRY:"ENT", K.EXIT:"SOR", K.TRANSFER:"TRF", K.INVENTORY:"INV"}

def assign_document_reference(document):
    # The database-issued PK is globally unique, even under concurrent submissions.
    # Keep the UUID as the private request idempotency key.
    document.reference = f"{REFERENCE_PREFIX[document.kind]}-{timezone.localtime(document.created_at).year}-{document.pk:06d}"
    document.save(update_fields=["reference"])


def scope(user):
    if user.is_superuser:return Warehouse.objects.all()
    profile=getattr(user,"employee",None)
    if not profile:return Warehouse.objects.none()
    return Warehouse.objects.all() if profile.all_warehouses else profile.warehouses.all()

def doc_scope(user):
    ids=scope(user).values("pk")
    return StockDocument.objects.filter(warehouse_id__in=ids).filter(Q(destination__isnull=True)|Q(destination_id__in=ids))

def warehouse_data(w):return {"id":w.pk,"name":w.name,"address":w.address,"active":w.active}
def balance_query(user):return StockBalance.objects.filter(warehouse__in=scope(user)).select_related("warehouse","product","product__unit")
def threshold(b):return b.threshold if b.threshold is not None else b.product.low_stock_threshold
def level(b):return "out" if b.quantity==0 else "low" if b.quantity<=threshold(b) else "ok"
def balance_data(b):
    return {"id":b.pk,"warehouse":warehouse_data(b.warehouse),"product":{"id":b.product_id,"name":b.product.name,"reference":b.product.reference,"unit":b.product.unit.code},"quantity":dt(b.quantity),"threshold":dt(threshold(b)),"override":dt(b.threshold),"level":level(b)}

def refresh_alert(b):
    """Caller holds balance lock; close previous episode only when the risk changes."""
    kind=level(b) if b.product.active and b.warehouse.active else "ok"
    current=StockAlertEpisode.objects.filter(balance=b,resolved_at__isnull=True).first()
    if current and current.kind==kind:return
    if current:
        current.resolved_at=timezone.now();current.save(update_fields=["resolved_at"])
    if kind!="ok":StockAlertEpisode.objects.create(balance=b,kind=kind)

def refresh_product_alerts(product):
    for b in StockBalance.objects.select_for_update().filter(product=product).order_by("warehouse_id"):
        refresh_alert(b)

def as_id(value,label):
    if isinstance(value,bool) or not str(value).isdigit() or len(str(value))>15:fail(label+" invalide.")
    return int(value)

def fail_response(exc):return error(" ".join(exc.messages))

@require_GET
def options(request):
    if not allowed(request,"stock.view"):return forbidden()
    return JsonResponse({"warehouses":[warehouse_data(w) for w in scope(request.user)],"kinds":dict(K.choices)})

@require_http_methods(["GET","POST"])
def warehouses(request):
    if not allowed(request,"stock.view"):return forbidden()
    if request.method=="GET":
        q=scope(request.user).filter(name__icontains=request.GET.get("q","")[:150])
        rows,meta=paginate(q,request)
        return JsonResponse({"items":[warehouse_data(w) for w in rows],**meta})
    if not allowed(request,"stock.warehouses.manage"):return forbidden()
    # Only users with unrestricted warehouse scope can introduce a new warehouse.
    if not request.user.is_superuser and not request.user.employee.all_warehouses:return forbidden()
    try:
        data=body(request)
        with transaction.atomic():
            w=Warehouse.objects.create(name=str_field(data,"name",100),address=str_field(data,"address",240,False))
            log(request,"stock.warehouse_created",{"warehouse_id":w.pk})
        return JsonResponse({"warehouse":warehouse_data(w)},status=201)
    except ValidationError as exc:return fail_response(exc)
    except IntegrityError:return error("Ce dépôt existe déjà.",409)

@require_POST
def warehouse_update(request,pk):
    if not allowed(request,"stock.view","stock.warehouses.manage"):return forbidden()
    try:
        data=body(request)
        with transaction.atomic():
            w=scope(request.user).select_for_update().filter(pk=pk).first()
            if not w:return error("Dépôt introuvable.",404)
            active=data.get("active",w.active)
            if not isinstance(active,bool):fail("Statut invalide.")
            if not active and (w.balances.filter(quantity__gt=0).exists() or StockDocument.objects.filter(Q(warehouse=w)|Q(destination=w),status=S.PENDING).exists() or w.purchasedocument_set.filter(status__in=["ordered","partial","pending"]).exists()):fail("Videz le dépôt et traitez ses mouvements en attente avant de l’archiver.")
            w.name=str_field(data,"name",100);w.address=str_field(data,"address",240,False);w.active=active;w.save()
            for b in w.balances.select_for_update().order_by("product_id"):refresh_alert(b)
            log(request,"stock.warehouse_updated",{"warehouse_id":w.pk,"active":active})
        return JsonResponse({"warehouse":warehouse_data(w)})
    except ValidationError as exc:return fail_response(exc)
    except IntegrityError:return error("Ce nom de dépôt existe déjà.",409)

@require_GET
def products(request):
    if not allowed(request,"stock.view"):return forbidden()
    search=request.GET.get("q","")[:150].strip()
    q=Product.objects.filter(active=True).select_related("unit").prefetch_related("packagings")
    if search:q=q.filter(Q(name__icontains=search)|Q(reference__icontains=search)|Q(barcode_record__code__icontains=search)|Q(packagings__barcode_record__code__icontains=search)).distinct()
    return JsonResponse({"items":[{"id":p.pk,"name":p.name,"reference":p.reference,"unit":p.unit.code,"allows_decimal":p.unit.allows_decimal,"packagings":[{"id":v.pk,"name":v.name,"factor":dt(v.factor)} for v in p.packagings.all() if v.active]} for p in q[:30]]})

@require_GET
def balances(request):
    if not allowed(request,"stock.view"):return forbidden()
    q=balance_query(request.user).filter(product__active=True,warehouse__active=True)
    search=request.GET.get("q","").strip()[:150]
    if search:q=q.filter(Q(product__name__icontains=search)|Q(product__reference__icontains=search))
    wid=request.GET.get("warehouse","")
    if wid.isdigit() and len(wid)<16:q=q.filter(warehouse_id=int(wid))
    low=Q(threshold__isnull=False,quantity__lte=F("threshold"))|Q(threshold__isnull=True,quantity__lte=F("product__low_stock_threshold"))
    stats={"total":q.count(),"out":q.filter(quantity=0).count(),"low":q.filter(low,quantity__gt=0).count()}
    l=request.GET.get("level")
    if l=="out":q=q.filter(quantity=0)
    elif l=="low":q=q.filter(low,quantity__gt=0)
    elif l=="ok":q=q.exclude(low|Q(quantity=0))
    rows,meta=paginate(q.order_by("product__name","warehouse__name","id"),request)
    return JsonResponse({"items":[balance_data(b) for b in rows],"stats":stats,**meta})

@require_POST
def set_threshold(request):
    if not allowed(request,"stock.view","stock.threshold.edit"):return forbidden()
    try:
        data=body(request)
        with transaction.atomic():
            w=scope(request.user).select_for_update().filter(pk=as_id(data.get("warehouse_id"),"Dépôt"),active=True).first()
            p=Product.objects.select_for_update().filter(pk=as_id(data.get("product_id"),"Produit"),active=True).first()
            if not w or not p:fail("Dépôt ou produit introuvable.")
            b,_=StockBalance.objects.select_for_update().get_or_create(warehouse=w,product=p)
            b.threshold=amount(data.get("threshold"),"Seuil",quantity=True,integer=not p.unit.allows_decimal)
            b.save();refresh_alert(b)
            log(request,"stock.threshold_updated",{"warehouse_id":w.pk,"product_id":p.pk,"threshold":dt(b.threshold)})
        return JsonResponse({"balance":balance_data(b)})
    except ValidationError as exc:return fail_response(exc)

def name(u):return u.get_full_name() or u.username if u else None
def document_data(d,detail=False):
    result={"id":d.pk,"reference":d.reference,"kind":d.kind,"kind_label":d.get_kind_display(),"status":d.status,"status_label":d.get_status_display(),"warehouse":warehouse_data(d.warehouse),"destination":warehouse_data(d.destination) if d.destination else None,"note":d.note,"created_by":name(d.created_by),"created_at":d.created_at.isoformat(),"reviewed_by":name(d.reviewed_by),"reviewed_at":d.reviewed_at.isoformat() if d.reviewed_at else None,"rejection_reason":d.rejection_reason}
    if detail:
        result["lines"]=[{"id":l.pk,"product_id":l.product_id,"product":l.product.name,"reference":l.product.reference,"entered_quantity":dt(l.entered_quantity),"unit_label":l.unit_label,"factor":dt(l.factor),"base_quantity":dt(l.base_quantity),"base_unit":l.base_unit,"theoretical":dt(l.theoretical),"ledger":[{"warehouse":e.warehouse.name,"before":dt(e.before),"delta":dt(e.delta),"after":dt(e.after)} for e in l.ledger.all()]} for l in d.lines.select_related("product").prefetch_related("ledger__warehouse")]
    return result

def document_query(user):
    return doc_scope(user).select_related("warehouse","destination","created_by","reviewed_by")

@require_http_methods(["GET","POST"])
def documents(request):
    if not allowed(request,"stock.view"):return forbidden()
    if request.method=="GET":
        q=document_query(request.user)
        search=request.GET.get("q","").strip()[:150]
        if search:q=q.filter(Q(reference__icontains=search)|Q(legacy_reference__icontains=search)|Q(note__icontains=search)|Q(lines__product__name__icontains=search)|Q(created_by__username__icontains=search)).distinct()
        for field,choices in [("kind",K.values),("status",S.values)]:
            v=request.GET.get(field)
            if v in choices:q=q.filter(**{field:v})
        wid=request.GET.get("warehouse","")
        if wid.isdigit() and len(wid)<16:q=q.filter(Q(warehouse_id=int(wid))|Q(destination_id=int(wid)))
        rows,meta=paginate(q,request)
        return JsonResponse({"items":[document_data(d) for d in rows],**meta})
    data=body(request);kind=data.get("kind")
    if not isinstance(kind,str) or kind not in RIGHTS:return error("Type de mouvement invalide.")
    if not allowed(request,RIGHTS[kind]):return forbidden()
    try:
        key=uuid.UUID(str(data.get("request_key","")))
    except ValueError:return error("Identifiant de requête invalide.")
    try:
        with transaction.atomic():
            existing=doc_scope(request.user).filter(request_key=key,created_by=request.user).first()
            if existing:return JsonResponse({"document":document_data(existing,True)})
            wid=as_id(data.get("warehouse_id"),"Dépôt")
            did=as_id(data.get("destination_id"),"Destination") if kind==K.TRANSFER else None
            if wid==did:fail("Choisissez deux dépôts différents.")
            whs={w.pk:w for w in scope(request.user).filter(pk__in=[x for x in [wid,did] if x is not None],active=True).order_by("id").select_for_update()}
            if wid not in whs or (did is not None and did not in whs):fail("Dépôt indisponible ou non autorisé.")
            # Recheck idempotency after serializing warehouse submissions.
            existing=doc_scope(request.user).filter(request_key=key,created_by=request.user).first()
            if existing:return JsonResponse({"document":document_data(existing,True)})
            rows=data.get("lines")
            if not isinstance(rows,list) or not 1<=len(rows)<=100:fail("Ajoutez entre 1 et 100 lignes.")
            if any(not isinstance(row,dict) for row in rows):fail("Ligne invalide.")
            pids=[as_id(r.get("product_id"),"Produit") for r in rows]
            if len(pids)!=len(set(pids)):fail("Un produit ne peut figurer qu’une fois : regroupez les quantités.")
            products_by_id={p.pk:p for p in Product.objects.filter(pk__in=pids,active=True).order_by("id").select_for_update()}
            if len(products_by_id)!=len(pids):fail("Un produit est indisponible.")
            d=StockDocument.objects.create(request_key=key,reference="TMP-"+key.hex.upper(),kind=kind,warehouse=whs[wid],destination=whs.get(did),note=str_field(data,"note",500),created_by=request.user)
            assign_document_reference(d)
            for row,pid in zip(rows,pids):
                p=products_by_id[pid];factor=Decimal(1);label=p.unit.code
                if row.get("packaging_id") not in (None,""):
                    pack=Packaging.objects.filter(pk=as_id(row["packaging_id"],"Conditionnement"),product=p,active=True).first()
                    if not pack:fail("Conditionnement indisponible.")
                    factor=pack.factor;label=pack.name
                entered=amount(row.get("quantity"),"Quantité",required=True,quantity=True,positive=kind!=K.INVENTORY)
                base=amount(format(entered*factor,"f"),"Quantité de base",required=True,quantity=True,integer=not p.unit.allows_decimal,positive=kind!=K.INVENTORY)
                theoretical=None
                if kind==K.INVENTORY:theoretical=StockBalance.objects.filter(warehouse_id=wid,product=p).values_list("quantity",flat=True).first() or Decimal(0)
                StockDocumentLine.objects.create(document=d,product=p,entered_quantity=entered,unit_label=label,factor=factor,base_quantity=base,base_unit=p.unit.code,theoretical=theoretical)
            log(request,"stock.submitted",{"document_id":d.pk,"reference":d.reference,"kind":kind})
        return JsonResponse({"document":document_data(d,True)},status=201)
    except ValidationError as exc:return fail_response(exc)
    except IntegrityError:
        existing=doc_scope(request.user).filter(request_key=key,created_by=request.user).first()
        if existing:return JsonResponse({"document":document_data(existing,True)})
        return error("Requête en conflit.",409)

@require_GET
def document_detail(request,pk):
    if not allowed(request,"stock.view"):return forbidden()
    d=document_query(request.user).filter(pk=pk).first()
    return JsonResponse({"document":document_data(d,True)}) if d else error("Mouvement introuvable.",404)

@require_GET
def document_preview(request,pk):
    if not allowed(request,"stock.view","documents.print"):return forbidden()
    d=document_query(request.user).filter(pk=pk).first()
    if not d:return error("Mouvement introuvable.",404)
    response=JsonResponse({"document":document_data(d,True),"branding":brand_data(brand(),private=True)})
    response["Cache-Control"]="no-store"
    return response

def apply_stock(d,actor):
    """Caller holds document lock; warehouses and products locked in canonical order."""
    ids=[d.warehouse_id]+([d.destination_id] if d.destination_id else [])
    whs={w.pk:w for w in Warehouse.objects.select_for_update().filter(pk__in=ids).order_by("id")}
    if any(not w.active for w in whs.values()):fail("Un dépôt est archivé.")
    lines=list(d.lines.order_by("product_id"))
    pids=[l.product_id for l in lines]
    ps={p.pk:p for p in Product.objects.select_for_update().filter(pk__in=pids).order_by("id")}
    if any(not p.active for p in ps.values()):fail("Un produit est archivé.")
    bs={}
    for wid in sorted(ids):
        for pid in sorted(pids):
            bs[(wid,pid)],_=StockBalance.objects.select_for_update().get_or_create(warehouse=whs[wid],product=ps[pid])
    for line in lines:
        b=bs[(d.warehouse_id,line.product_id)]
        qty=line.base_quantity
        if d.kind==K.INVENTORY:
            if b.quantity!=line.theoretical:fail(f"{line.product.name} : stock modifié depuis le comptage. Rejetez et recommencez l’inventaire.")
            delta=qty-b.quantity
        else:delta=qty if d.kind==K.ENTRY else -qty
        changes=[(b,delta)]
        if d.kind==K.TRANSFER:changes.append((bs[(d.destination_id,line.product_id)],qty))
        for balance,delta in changes:
            before=balance.quantity;after=before+delta
            if after<0:fail(f"Stock insuffisant : {line.product.name} ({balance.warehouse.name}), demandé {dt(-delta)} {line.base_unit}, disponible {dt(before)} {line.base_unit}.")
            if after>=Decimal("1000000000000"):fail("Quantité maximale dépassée.")
            balance.quantity=after;balance.save()
            StockLedger.objects.create(line=line,warehouse=balance.warehouse,before=before,delta=delta,after=after)
            refresh_alert(balance)
    d.status=S.VALIDATED;d.reviewed_by=actor;d.reviewed_at=timezone.now();d.save(update_fields=["status","reviewed_by","reviewed_at"])

@require_POST
def review(request,pk):
    if not allowed(request,"stock.view","stock.validate"):return forbidden()
    data=body(request);action=data.get("action")
    if action not in ("validate","reject"):return error("Action invalide.")
    try:
        with transaction.atomic():
            d=doc_scope(request.user).select_for_update().filter(pk=pk).first()
            if not d:return error("Mouvement introuvable.",404)
            target=S.VALIDATED if action=="validate" else S.REJECTED
            if d.status==target:return JsonResponse({"document":document_data(d,True)})
            if d.status!=S.PENDING:return error("Ce mouvement est déjà traité.",409)
            if action=="validate":apply_stock(d,request.user)
            else:
                d.status=S.REJECTED;d.reviewed_by=request.user;d.reviewed_at=timezone.now();d.rejection_reason=str_field(data,"reason",500);d.save()
            log(request,"stock."+d.status,{"document_id":d.pk,"reference":d.reference})
        return JsonResponse({"document":document_data(d,True)})
    except ValidationError as exc:return fail_response(exc)

@require_GET
def alerts(request):
    if not allowed(request,"stock.view"):return forbidden()
    q=StockAlertEpisode.objects.filter(balance__warehouse__in=scope(request.user)).select_related("balance__product__unit","balance__warehouse")
    count=q.filter(resolved_at__isnull=True).count()
    if request.GET.get("history")!="true":q=q.filter(resolved_at__isnull=True)
    wid=request.GET.get("warehouse","")
    if wid.isdigit() and len(wid)<16:q=q.filter(balance__warehouse_id=int(wid))
    search=request.GET.get("q","")[:150]
    if search:q=q.filter(Q(balance__product__name__icontains=search)|Q(balance__product__reference__icontains=search))
    rows,meta=paginate(q,request)
    return JsonResponse({"count":count,"items":[{"id":a.pk,"kind":a.kind,"opened_at":a.opened_at.isoformat(),"resolved_at":a.resolved_at.isoformat() if a.resolved_at else None,"balance":balance_data(a.balance)} for a in rows],**meta})
