"""Daily user cash journals. Cash is reconciled independently of non-cash modes."""
import uuid
from decimal import Decimal
from django.db import transaction, IntegrityError
from django.db.models import Sum, Q
from django.http import JsonResponse
from django.core.exceptions import ValidationError
from django.contrib.auth import get_user_model
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_GET, require_POST
from .models import CashSession, CashMovement, SupplierPayment, AuditEvent
from .catalog import allowed, forbidden, fail, amount, str_field, log, decimal_text as dt
from .employees import paginate
from .stock import name, fail_response
from .permissions import has_permission
from .views import body, error, brand, brand_data

S=CashSession.Status
K=CashMovement.Kind
D=CashMovement.Direction
LIMIT=Decimal("100000000000000")

def can_read(request):
    return allowed(request,"cash.manage_own") or allowed(request,"cash.view_all")

def sessions_for(user):
    q=CashSession.objects.all()
    return q if has_permission(user,"cash.view_all") else q.filter(user=user)

def session_query(user):return sessions_for(user).select_related("user","difference_checked_by","closed_by")

def unique_key(data):
    try:return uuid.UUID(str(data.get("request_key","")))
    except (ValueError,AttributeError):fail("Identifiant de requête invalide.")

def set_reference(prefix,obj,year=None):
    obj.reference=f"{prefix}-{year or timezone.localtime(obj.created_at).year}-{obj.pk:06d}"
    obj.save(update_fields=["reference"])

def cash_expected(session):
    sums=session.movements.filter(method="cash").aggregate(incoming=Sum("amount",filter=Q(direction=D.IN)),outgoing=Sum("amount",filter=Q(direction=D.OUT)))
    return session.opening_amount+(sums["incoming"] or Decimal(0))-(sums["outgoing"] or Decimal(0))

def summary(session):
    totals={k:{"in":Decimal(0),"out":Decimal(0)} for k in SupplierPayment.Method.values}
    categories={}
    for row in session.movements.values("kind","method","direction").annotate(total=Sum("amount")):
        totals[row["method"]][row["direction"]]+=row["total"]
        categories[row["kind"]]=categories.get(row["kind"],Decimal(0))+row["total"]
    expected=session.opening_amount+totals["cash"]["in"]-totals["cash"]["out"]
    incoming=sum((v["in"] for v in totals.values()),Decimal(0))
    outgoing=sum((v["out"] for v in totals.values()),Decimal(0))
    return {"expected":dt(expected),"incoming":dt(incoming),"outgoing":dt(outgoing),"by_method":[{"method":k,"label":label,"incoming":dt(totals[k]["in"]),"outgoing":dt(totals[k]["out"])} for k,label in SupplierPayment.Method.choices],"categories":{k:dt(v) for k,v in categories.items()}}

def session_data(s,detail=False):
    info={"id":s.pk,"reference":s.reference,"user_id":s.user_id,"user":name(s.user),"username":s.user.username,"business_date":s.business_date.isoformat(),"status":s.status,"status_label":s.get_status_display(),"opening_amount":dt(s.opening_amount),"opening_note":s.opening_note,"opened_at":s.opened_at.isoformat(),"closed_at":s.closed_at.isoformat() if s.closed_at else None,"closed_by":name(s.closed_by),"counted_amount":dt(s.counted_amount),"expected_at_close":dt(s.expected_at_close),"difference":dt(s.difference),"closing_note":s.closing_note,"overdue":s.status==S.OPEN and s.business_date<timezone.localdate(),"difference_checked_by":name(s.difference_checked_by),"difference_checked_at":s.difference_checked_at.isoformat() if s.difference_checked_at else None}
    if detail:info["summary"]=summary(s)
    return info

def movement_data(m):
    return {"id":m.pk,"reference":m.reference,"kind":m.kind,"kind_label":m.get_kind_display(),"direction":m.direction,"method":m.method,"method_label":m.get_method_display(),"amount":dt(m.amount),"note":m.note,"created_by":name(m.created_by),"created_at":m.created_at.isoformat(),"supplier_payment":m.supplier_payment.reference if m.supplier_payment else None,"purchase_reference":m.supplier_payment.document.reference if m.supplier_payment else None,"sale_reference":m.sale_payment.sale.reference if m.sale_payment else m.sale_return.sale.reference if m.sale_return else None,"return_reference":m.sale_return.reference if m.sale_return else None}

def require_current_session(user):
    """Must be called inside an atomic transaction before posting a movement."""
    if not has_permission(user,"cash.manage_own"):fail("Ce règlement nécessite le droit de gérer sa caisse.")
    session=CashSession.objects.select_for_update().filter(user=user,status=S.OPEN).first()
    if not session:fail("Ouvrez votre caisse journalière avant d’enregistrer ce règlement.")
    if session.business_date!=timezone.localdate():fail("Clôturez votre ancienne caisse puis ouvrez celle d’aujourd’hui.")
    return session

def post_movement(session,actor,kind,direction,method,value,note,request_key=None,payment=None,sale_payment=None,sale_return=None):
    """Caller owns the session row lock. Ledger is append-only."""
    if session.status!=S.OPEN or session.business_date!=timezone.localdate():fail("Caisse fermée ou ancienne.")
    if method not in SupplierPayment.Method.values:fail("Mode de règlement invalide.")
    if value<=0:fail("Le montant doit être positif.")
    if method=="cash":
        expected=cash_expected(session)
        after=expected+value if direction==D.IN else expected-value
        if after<0:fail(f"Solde espèces insuffisant : {dt(expected)} F disponibles dans votre caisse.")
        if after>=LIMIT:fail("Solde de caisse maximal dépassé.")
    key=request_key or uuid.uuid4()
    m=CashMovement.objects.create(session=session,request_key=key,reference="TMP-"+key.hex,kind=kind,direction=direction,method=method,amount=value,note=note,created_by=actor,supplier_payment=payment,sale_payment=sale_payment,sale_return=sale_return)
    set_reference("MCA",m)
    AuditEvent.objects.create(actor=actor,action="cash.movement",details={"session_id":session.pk,"reference":m.reference,"kind":kind,"amount":dt(value)})
    return m

def record_supplier_payment(payment,actor):
    """Link a new P06 supplier payment to a real session, atomically with purchase."""
    session=require_current_session(actor)
    return post_movement(session,actor,K.SUPPLIER_PAYMENT,D.OUT,payment.method,payment.amount,
        f"Règlement {payment.document.reference} · {payment.document.supplier.name}",payment=payment)

@require_GET
def overview(request):
    if not can_read(request):return forbidden()
    user=request.user
    own=CashSession.objects.filter(user=user,status=S.OPEN).first() or CashSession.objects.filter(user=user,business_date=timezone.localdate()).first()
    result={"today":timezone.localdate().isoformat(),"own":session_data(own,True) if own else None,"methods":dict(SupplierPayment.Method.choices),"can_manage_own":allowed(request,"cash.manage_own"),"users":[]}
    if allowed(request,"cash.view_all"):
        ids=CashSession.objects.order_by().values("user_id").distinct()
        users=get_user_model().objects.filter(pk__in=ids).order_by("username")
        result["users"]=[{"id":u.pk,"name":name(u),"username":u.username} for u in users]
    return JsonResponse(result)

@require_GET
def sessions(request):
    if not can_read(request):return forbidden()
    q=session_query(request.user)
    search=request.GET.get("q","").strip()[:150]
    if search:q=q.filter(Q(reference__icontains=search)|Q(user__username__icontains=search)|Q(user__first_name__icontains=search)|Q(user__last_name__icontains=search))
    status=request.GET.get("status")
    if status in S.values:q=q.filter(status=status)
    uid=request.GET.get("user","")
    if uid.isdigit() and len(uid)<16:q=q.filter(user_id=int(uid))
    for key,lookup in [("from","business_date__gte"),("to","business_date__lte")]:
        try:day=parse_date(request.GET.get(key,""))
        except ValueError:day=None
        if day:q=q.filter(**{lookup:day})
    stats={"open":q.filter(status=S.OPEN).count(),"closed":q.filter(status=S.CLOSED).count(),"differences":q.filter(status=S.CLOSED).exclude(difference=0).count()}
    rows,meta=paginate(q,request);rows=list(rows)
    by_session={}
    for row in CashMovement.objects.filter(session_id__in=[s.pk for s in rows]).values("session_id","method","direction").annotate(total=Sum("amount")):
        v=by_session.setdefault(row["session_id"],{"in":Decimal(0),"out":Decimal(0),"cash_net":Decimal(0)})
        v[row["direction"]]+=row["total"]
        if row["method"]=="cash":v["cash_net"]+=row["total"] if row["direction"]==D.IN else -row["total"]
    items=[]
    for s in rows:
        v=by_session.get(s.pk,{"in":Decimal(0),"out":Decimal(0),"cash_net":Decimal(0)})
        info=session_data(s);info.update(ledger_incoming=dt(v["in"]),ledger_outgoing=dt(v["out"]),expected_cash=dt(s.opening_amount+v["cash_net"]))
        items.append(info)
    return JsonResponse({"items":items,"stats":stats,**meta})

@require_POST
def open_session(request):
    if not allowed(request,"cash.manage_own"):return forbidden()
    data=body(request)
    try:
        key=unique_key(data);opening=amount(data.get("opening_amount"),"Fond de caisse",required=True)
        with transaction.atomic():
            # Lock the user even before the first session exists.
            get_user_model().objects.select_for_update().get(pk=request.user.pk)
            existing=CashSession.objects.filter(user=request.user,request_key=key).first()
            if existing:return JsonResponse({"session":session_data(existing,True)})
            if CashSession.objects.filter(user=request.user,status=S.OPEN).exists():fail("Vous avez déjà une caisse ouverte. Clôturez-la d’abord.")
            day=timezone.localdate()
            if CashSession.objects.filter(user=request.user,business_date=day).exists():fail("Votre caisse du jour est déjà clôturée. Une seule caisse par journée est autorisée.")
            s=CashSession.objects.create(request_key=key,reference="TMP-"+key.hex,user=request.user,business_date=day,opening_amount=opening,opening_note=str_field(data,"note",240,False))
            set_reference("CAI",s,day.year)
            log(request,"cash.opened",{"session_id":s.pk,"opening_amount":dt(opening)})
        return JsonResponse({"session":session_data(s,True)},status=201)
    except ValidationError as exc:return fail_response(exc)
    except IntegrityError:return error("Conflit d’ouverture : actualisez votre caisse.",409)

@require_GET
def detail(request,pk):
    if not can_read(request):return forbidden()
    s=session_query(request.user).filter(pk=pk).first()
    if not s:return error("Caisse introuvable.",404)
    q=s.movements.select_related("created_by","supplier_payment__document","sale_payment__sale","sale_return__sale")
    kind=request.GET.get("kind")
    if kind in K.values:q=q.filter(kind=kind)
    method=request.GET.get("method")
    if method in SupplierPayment.Method.values:q=q.filter(method=method)
    search=request.GET.get("q","").strip()[:150]
    if search:q=q.filter(Q(reference__icontains=search)|Q(note__icontains=search))
    rows,meta=paginate(q,request)
    return JsonResponse({"session":session_data(s,True),"items":[movement_data(m) for m in rows],**meta})

@require_POST
def movement(request,pk):
    if not allowed(request,"cash.manage_own"):return forbidden()
    data=body(request);kind=data.get("kind")
    if kind not in (K.DEPOSIT,K.WITHDRAWAL,K.EXPENSE):return error("Type de mouvement invalide.")
    if not allowed(request,"cash.expense" if kind==K.EXPENSE else "cash.adjust_own"):return forbidden()
    try:
        key=unique_key(data);value=amount(data.get("amount"),"Montant",required=True,positive=True)
        method=data.get("method","cash") if kind==K.EXPENSE else "cash"
        note=str_field(data,"note",500)
        with transaction.atomic():
            s=CashSession.objects.select_for_update().filter(pk=pk,user=request.user).first()
            if not s:return error("Caisse introuvable.",404)
            previous=CashMovement.objects.filter(request_key=key,session=s,created_by=request.user).first()
            if previous:return JsonResponse({"session":session_data(s,True),"movement":movement_data(previous)})
            m=post_movement(s,request.user,kind,D.IN if kind==K.DEPOSIT else D.OUT,method,value,note,request_key=key)
        return JsonResponse({"session":session_data(s,True),"movement":movement_data(m)},status=201)
    except ValidationError as exc:return fail_response(exc)
    except IntegrityError:return error("Requête de caisse en conflit.",409)

@require_POST
def close_session(request,pk):
    supervisor=allowed(request,"cash.view_all","cash.close_all")
    if not supervisor and not allowed(request,"cash.manage_own"):return forbidden()
    data=body(request)
    try:
        counted=amount(data.get("counted_amount"),"Espèces comptées",required=True)
        with transaction.atomic():
            q=CashSession.objects.select_for_update().filter(pk=pk)
            if not supervisor:q=q.filter(user=request.user)
            s=q.first()
            if not s:return error("Caisse introuvable.",404)
            if s.status==S.CLOSED:
                if counted!=s.counted_amount:return error("Caisse déjà clôturée avec un comptage différent.",409)
                return JsonResponse({"session":session_data(s,True)})
            expected=cash_expected(s);difference=counted-expected
            note=str_field(data,"note",500,required=difference!=0 or s.user_id!=request.user.pk)
            s.status=S.CLOSED;s.closed_at=timezone.now();s.closed_by=request.user;s.counted_amount=counted;s.expected_at_close=expected;s.difference=difference;s.closing_note=note;s.save()
            log(request,"cash.closed",{"session_id":s.pk,"expected":dt(expected),"counted":dt(counted),"difference":dt(difference)})
        return JsonResponse({"session":session_data(s,True)})
    except ValidationError as exc:return fail_response(exc)

def alert_query(user):
    return session_query(user).filter(Q(status=S.OPEN,business_date__lt=timezone.localdate())|(Q(status=S.CLOSED,difference_checked_at__isnull=True)&~Q(difference=0))).order_by("-business_date","-id")

@require_GET
def alerts(request):
    if not can_read(request):return forbidden()
    q=alert_query(request.user);count=q.count()
    if request.GET.get("count_only")=="true":return JsonResponse({"count":count})
    rows,meta=paginate(q,request)
    return JsonResponse({"count":count,"items":[session_data(s) for s in rows],**meta})

@require_POST
def acknowledge(request,pk):
    if not allowed(request,"cash.view_all"):return forbidden()
    with transaction.atomic():
        s=CashSession.objects.select_for_update().filter(pk=pk,status=S.CLOSED).exclude(difference=0).first()
        if not s:return error("Écart de caisse introuvable.",404)
        if not s.difference_checked_at:
            s.difference_checked_at=timezone.now();s.difference_checked_by=request.user;s.save(update_fields=["difference_checked_at","difference_checked_by"])
            log(request,"cash.difference_checked",{"session_id":s.pk,"difference":dt(s.difference)})
    return JsonResponse({"session":session_data(s,True)})

@require_GET
def preview(request,pk):
    if not can_read(request) or not allowed(request,"documents.print"):return forbidden()
    s=session_query(request.user).filter(pk=pk).first()
    if not s:return error("Caisse introuvable.",404)
    data={"session":session_data(s,True),"items":[movement_data(m) for m in s.movements.select_related("created_by","supplier_payment__document","sale_payment__sale","sale_return__sale").order_by("created_at","id")],"branding":brand_data(brand(),private=True)}
    response=JsonResponse(data);response["Cache-Control"]="no-store";return response
