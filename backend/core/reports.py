"""Owner dashboard and date-scoped commercial reporting. Dates use Africa/Bamako.
Cohort debt is current; cash and returns are assigned by actual operation date.
"""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, localcontext
from io import BytesIO
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db.models import Q, F, Sum, Count
from django.db.models.functions import TruncDate
from django.http import JsonResponse, HttpResponse
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_GET
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from .models import Sale, SaleLine, SalePayment, SaleReturn, SaleReturnLine, Quote, CashMovement, CashSession, StockBalance, StockAlertEpisode
from .catalog import allowed, forbidden, fail, decimal_text as dt
from .employees import paginate, page_args
from .stock import scope, warehouse_data, name, as_id, fail_response
from .sales import sales_for, view_allowed, sale_data, payment_status
from .quotes import in_scope as quotes_for
from .cash import sessions_for, alert_query
from .costs import current_costs, rounded
from .views import error, brand, brand_data

Z=Decimal(0)
def total(q,field):return q.aggregate(value=Sum(field))["value"] or Z
def day_filter(q,field,start,end):return q.filter(**{field+"__date__range":(start,end)})
def grouped(q,key,field):
    return {r[key]:r["amount"] or Z for r in q.order_by().values(key).annotate(amount=Sum(field))}
def counts(q,key):
    return {r[key]:r["n"] for r in q.order_by().values(key).annotate(n=Count("pk"))}
def serial(d):return {k:dt(v) if isinstance(v,Decimal) else v for k,v in d.items()}

class Filters:
    def __init__(self,request):
        self.request=request;self.user=request.user;self.today=timezone.localdate()
        try:self.start=parse_date(request.GET.get("from",self.today.isoformat()));self.end=parse_date(request.GET.get("to",self.today.isoformat()))
        except ValueError:fail("Période invalide.")
        if not self.start or not self.end or self.end<self.start or (self.end-self.start).days>365:fail("Choisissez une période de 366 jours maximum.")
        self.warehouses=scope(self.user);self.warehouse=None;self.seller=None
        self.can_sales=view_allowed(request);self.can_quotes=allowed(request,"quotes.manage")
        self.can_cash=allowed(request,"cash.manage_own") or allowed(request,"cash.view_all")
        self.can_stock=allowed(request,"stock.view")
        self.can_reports=allowed(request,"reports.view") and self.can_sales
        self.can_profit=self.can_reports and allowed(request,"reports.profits")
        self.all_sellers=allowed(request,"reports.view","sales.view_all")
        if request.GET.get("warehouse"):
            self.warehouse=as_id(request.GET["warehouse"],"Dépôt")
            if not self.warehouses.filter(pk=self.warehouse).exists():fail("Dépôt non autorisé.")
        if request.GET.get("seller"):
            self.seller=as_id(request.GET["seller"],"Vendeur")
            if not self.all_sellers and self.seller!=self.user.pk:fail("Vendeur non autorisé.")
            if self.seller!=self.user.pk and self.seller not in {v["id"] for v in self.sellers()}:fail("Vendeur non autorisé.")
    def choose_warehouse(self,q,field):
        if self.warehouse is not None:q=q.filter(**{field:self.warehouse})
        return q
    def choose_seller(self,q,field):
        if self.seller is not None:q=q.filter(**{field:self.seller})
        return q
    def sales(self):return self.choose_seller(self.choose_warehouse(sales_for(self.user),"warehouse_id"),"created_by_id")
    def sold(self):return day_filter(self.sales(),"created_at",self.start,self.end)
    def quotes(self):
        q=quotes_for(self.user) if self.can_quotes else Quote.objects.none()
        return day_filter(self.choose_seller(self.choose_warehouse(q,"warehouse_id"),"created_by_id"),"created_at",self.start,self.end)
    def returned(self):
        return day_filter(SaleReturn.objects.filter(sale_id__in=self.sales().values("pk")),"created_at",self.start,self.end)
    def handled_returns(self):
        q=SaleReturn.objects.filter(sale_id__in=sales_for(self.user).values("pk"))
        return day_filter(self.choose_seller(self.choose_warehouse(q,"sale__warehouse_id"),"created_by_id"),"created_at",self.start,self.end)
    def cash(self):
        q=CashMovement.objects.filter(session_id__in=sessions_for(self.user).values("pk")) if self.can_cash else CashMovement.objects.none()
        q=self.choose_seller(q,"created_by_id")
        wh=Q(sale_payment__sale__warehouse__in=self.warehouses)|Q(sale_return__sale__warehouse__in=self.warehouses)|Q(supplier_payment__document__warehouse__in=self.warehouses)
        q=q.filter(wh|Q(sale_payment__isnull=True,sale_return__isnull=True,supplier_payment__isnull=True))
        if self.warehouse:q=q.filter(Q(sale_payment__sale__warehouse_id=self.warehouse)|Q(sale_return__sale__warehouse_id=self.warehouse)|Q(supplier_payment__document__warehouse_id=self.warehouse))
        return day_filter(q,"created_at",self.start,self.end)
    def sellers(self):
        if not self.all_sellers:return []
        # Historical actors from authorized warehouses, plus employee accounts for the owner.
        candidates=Q(pk=self.user.pk)|Q(pk__in=sales_for(self.user).order_by().values("created_by_id"))
        if self.can_quotes:candidates|=Q(pk__in=quotes_for(self.user).order_by().values("created_by_id"))
        if self.can_cash:
            cash=CashMovement.objects.filter(session_id__in=sessions_for(self.user).values("pk"))
            if not self.user.is_superuser:
                cash=cash.filter(Q(sale_payment__sale__warehouse__in=self.warehouses)|Q(sale_return__sale__warehouse__in=self.warehouses)|Q(supplier_payment__document__warehouse__in=self.warehouses))
            candidates|=Q(pk__in=cash.order_by().values("created_by_id"))
        if self.user.is_superuser:candidates|=Q(is_superuser=True)|Q(employee__role__in=["seller","admin"])
        return [{"id":u.pk,"name":name(u)} for u in get_user_model().objects.filter(candidates).distinct().order_by("username")]
    def cash_visible(self):
        return self.can_cash and (self.seller is None or self.seller==self.user.pk or allowed(self.request,"cash.view_all"))
    def meta(self):return {"today":self.today.isoformat(),"from":self.start.isoformat(),"to":self.end.isoformat(),"warehouses":[warehouse_data(w) for w in self.warehouses],"sellers":self.sellers(),"can_reports":self.can_reports,"can_profit":self.can_profit}

def sales_stats(f,sold,returned):
    gross=total(sold,"total");credits=total(returned,"total")
    initial=total(SalePayment.objects.filter(sale_id__in=sold.values("pk"),cash_movement__kind="sale_payment"),"amount")
    balances=sold.aggregate(amount=Sum(F("total")-F("returned_amount")-F("paid")+F("refunded_amount")))
    all_due=total(f.sales(),F("total")-F("returned_amount")-F("paid")+F("refunded_amount"))
    due=F("total")-F("returned_amount")+F("refunded_amount")
    return serial({"count":sold.count(),"gross":gross,"returns":credits,"net":gross-credits,"initial":initial,"new_credit":gross-initial,"period_due":balances["amount"] or Z,"all_due":all_due,
                   "paid_count":sold.filter(paid=due).count(),"partial_count":sold.filter(paid__gt=F("refunded_amount"),paid__lt=due).count(),"unpaid_count":sold.filter(paid=F("refunded_amount"),paid__lt=due).count(),"return_count":returned.count()})

def period_margin(f,sold,returned):
    if not f.can_profit:return None
    lines=SaleLine.objects.filter(sale_id__in=sold.values("pk"))
    good=SaleReturnLine.objects.filter(document_id__in=returned.values("pk"),condition="good")
    missing=lines.filter(cost_total__isnull=True).count()+good.filter(restock_cost__isnull=True).count()
    cost=total(lines,"cost_total");recovered=total(good,"restock_cost")
    return serial({"gross_margin":None if missing else total(sold,"total")-total(returned,"total")-cost+recovered,"missing_lines":missing,"cost":None if missing else cost-recovered})

def stock_stats(f):
    if not f.can_stock:return None
    q=f.choose_warehouse(StockBalance.objects.filter(warehouse__in=f.warehouses,warehouse__active=True,product__active=True),"warehouse_id")
    alert_q=f.choose_warehouse(StockAlertEpisode.objects.filter(balance__warehouse__in=f.warehouses,balance__warehouse__active=True,balance__product__active=True,resolved_at__isnull=True),"balance__warehouse_id")
    result={"products":q.filter(quantity__gt=0).values("product_id").distinct().count(),"low":alert_q.filter(kind="low").count(),"out":alert_q.filter(kind="out").count(),"sale_value":None,"purchase_value":None,"missing_sale":None,"missing_purchase":None}
    if not allowed(f.request,"reports.view"):return result
    rows=list(q.filter(quantity__gt=0).values("product_id","quantity","product__sale_price"))
    can_cost=allowed(f.request,"prices.purchase.view")
    costs=current_costs({r["product_id"] for r in rows}) if can_cost else {}
    with localcontext() as ctx:
        ctx.prec=64
        result["sale_value"]=rounded(sum((r["quantity"]*r["product__sale_price"] for r in rows if r["product__sale_price"] is not None),Z))
        result["missing_sale"]=len({r["product_id"] for r in rows if r["product__sale_price"] is None})
        if can_cost:
            result["purchase_value"]=rounded(sum((r["quantity"]*costs[r["product_id"]] for r in rows if costs.get(r["product_id"]) is not None),Z))
            result["missing_purchase"]=len({r["product_id"] for r in rows if costs.get(r["product_id"]) is None})
    return serial(result)

def cash_stats(f,q):
    if not f.cash_visible():return None
    cats=grouped(q,"kind","amount")
    sales=cats.get("sale_payment",Z);debt=cats.get("debt_payment",Z);refund=cats.get("sale_refund",Z)
    open_q=f.choose_seller(sessions_for(f.user),"user_id")
    alerts=f.choose_seller(alert_query(f.user),"user_id").count()
    return serial({"sales":sales,"debt":debt,"refund":refund,"net":sales+debt-refund,"expenses":None if f.warehouse else cats.get("expense",Z),"supplier":cats.get("supplier_payment",Z),"open":open_q.filter(status="open",business_date=f.today).count(),"alerts":alerts})

def chart(f,sold,returned,cash):
    sg=grouped(sold.annotate(day=TruncDate("created_at")),"day","total")
    rg=grouped(returned.annotate(day=TruncDate("created_at")),"day","total")
    cg=grouped(cash.filter(kind__in=["sale_payment","debt_payment"]).annotate(day=TruncDate("created_at")),"day","amount")
    fg=grouped(cash.filter(kind="sale_refund").annotate(day=TruncDate("created_at")),"day","amount")
    # Aggregate long intervals by calendar month; short intervals stay daily.
    buckets={}
    for n in range((f.end-f.start).days+1):
        d=f.start+timedelta(days=n);k=d.strftime("%Y-%m") if (f.end-f.start).days>31 else d.isoformat()
        row=buckets.setdefault(k,{"day":k,"sales":Z,"cash":Z})
        row["sales"]+=sg.get(d,Z)-rg.get(d,Z);row["cash"]+=cg.get(d,Z)-fg.get(d,Z)
    return [serial(v) for v in buckets.values()]

def seller_activity(f,sold,returned,cash,quotes):
    if not f.all_sellers:return []
    group="created_by_id"
    gross=grouped(sold,group,"total");number=counts(sold,group)
    rev=grouped(returned,"sale__created_by_id","total")
    init=grouped(SalePayment.objects.filter(sale_id__in=sold.values("pk"),cash_movement__kind="sale_payment"),"sale__created_by_id","amount")
    due=grouped(sold,group,F("total")-F("returned_amount")-F("paid")+F("refunded_amount"))
    pays=grouped(cash.filter(kind="sale_payment"),group,"amount");credit=grouped(cash.filter(kind="debt_payment"),group,"amount");refund=grouped(cash.filter(kind="sale_refund"),group,"amount")
    qcount=counts(quotes,group);qamount=grouped(quotes,group,"total");rcount=counts(f.handled_returns(),group)
    ids=set(gross)|set(rev)|set(pays)|set(credit)|set(refund)|set(qcount)|set(rcount)
    people={u.pk:name(u) for u in get_user_model().objects.filter(pk__in=ids)}
    return [serial({"id":uid,"name":people.get(uid,"—"),"count":number.get(uid,0),"sales":gross.get(uid,Z),"net_sales":gross.get(uid,Z)-rev.get(uid,Z),"new_credit":gross.get(uid,Z)-init.get(uid,Z),"due":due.get(uid,Z),"cash_sales":pays.get(uid,Z) if f.can_cash and (allowed(f.request,"cash.view_all") or uid==f.user.pk) else None,"credit_paid":credit.get(uid,Z) if f.can_cash and (allowed(f.request,"cash.view_all") or uid==f.user.pk) else None,"refund":refund.get(uid,Z) if f.can_cash and (allowed(f.request,"cash.view_all") or uid==f.user.pk) else None,"quotes":qcount.get(uid,0),"quote_total":qamount.get(uid,Z),"returns":rcount.get(uid,0)}) for uid in sorted(ids,key=lambda uid:(-gross.get(uid,Z),people.get(uid,"")))]

@require_GET
def overview(request):
    if not request.user.is_authenticated:return forbidden()
    try:
        f=Filters(request);sold=f.sold();returned=f.returned();cash=f.cash();quotes=f.quotes()
        result={**f.meta(),"sales":sales_stats(f,sold,returned) if f.can_sales else None,"cash":cash_stats(f,cash),"stock":stock_stats(f),"profit":period_margin(f,sold,returned),
                "quotes":serial({"count":quotes.count(),"total":total(quotes,"total"),"open":quotes.filter(status="open").count()}) if f.can_quotes else None,
                "trend":chart(f,sold,returned,cash) if f.can_sales or f.can_cash else [],"seller_activity":seller_activity(f,sold,returned,cash,quotes)}
        response=JsonResponse(result);response["Cache-Control"]="no-store";return response
    except ValidationError as exc:return fail_response(exc)


@require_GET
def my_workspace(request):
    """Personal commercial activity only, even for employees with global report rights."""
    if not request.user.is_authenticated:
        return forbidden()
    if request.GET.get("seller"):
        return error("Cet espace est réservé à votre propre activité.", 400)
    try:
        f = Filters(request)
        f.seller = request.user.pk
        sold = f.sold()
        returns = f.returned()
        quotes = f.quotes()
        cash = f.cash().filter(session__user=request.user)
        own_cash = None
        if f.can_cash:
            session = CashSession.objects.filter(user=request.user, status="open").first()
            if session is None:
                session = CashSession.objects.filter(user=request.user, business_date=f.today).order_by("-opened_at", "-pk").first()
            if session:
                own_cash = {
                    "id": session.pk, "reference": session.reference,
                    "business_date": session.business_date.isoformat(),
                    "status": session.status,
                    "overdue": session.status == "open" and session.business_date < f.today,
                }
        result = {
            "today": f.today.isoformat(), "from": f.start.isoformat(), "to": f.end.isoformat(),
            "sales": sales_stats(f, sold, returns) if f.can_sales else None,
            "cash": cash_stats(f, cash) if f.can_cash else None,
            "cash_session": own_cash,
            "quotes": serial({"count": quotes.count(), "total": total(quotes, "total"), "open": quotes.filter(status="open").count()}) if f.can_quotes else None,
            "recent_sales": [{
                "id": sale.pk, "reference": sale.reference, "customer": sale.customer_name,
                "date": sale.created_at.isoformat(), "total": dt(sale.net_total),
                "paid": dt(sale.net_paid), "balance": dt(sale.balance), "status": payment_status(sale),
            } for sale in sold.order_by("-created_at", "-pk")[:6]] if f.can_sales else [],
            "recent_quotes": [{
                "id": quote.pk, "reference": quote.reference, "customer": quote.customer_name,
                "date": quote.created_at.isoformat(), "total": dt(quote.total), "status": quote.status,
            } for quote in quotes.order_by("-created_at", "-pk")[:5]] if f.can_quotes else [],
        }
        return JsonResponse(result)
    except ValidationError as exc:
        return fail_response(exc)


def goods_rows(f):
    rows={}
    def row(pid,unit,designation):
        return rows.setdefault((pid,unit),{"id":f"{pid}-{unit}","designation":designation,"unit":unit,"sold":Z,"good":Z,"damaged":Z,"sales":Z,"credits":Z})
    # Cumulative allocation makes the totals reconcile exactly with invoice discounts.
    with localcontext() as ctx:
        ctx.prec=64
        previous=None;cumulative=allocated=Z
        lines=SaleLine.objects.filter(sale_id__in=f.sold().values("pk")).order_by("sale_id","id").values("sale_id","product_id","base_unit","designation","base_quantity","line_total","sale__subtotal","sale__total")
        for l in lines.iterator(chunk_size=2000):
            if previous!=l["sale_id"]:previous=l["sale_id"];cumulative=allocated=Z
            cumulative+=l["line_total"];net=rounded(l["sale__total"]*cumulative/l["sale__subtotal"]) if l["sale__subtotal"] else Z
            r=row(l["product_id"],l["base_unit"],l["designation"]);r["sold"]+=l["base_quantity"];r["sales"]+=net-allocated;allocated=net
        returned=SaleReturnLine.objects.filter(document_id__in=f.returned().values("pk")).values("sale_line__product_id","sale_line__base_unit","sale_line__designation","condition").annotate(qty=Sum("quantity"),value=Sum("amount"))
        for l in returned:
            r=row(l["sale_line__product_id"],l["sale_line__base_unit"],l["sale_line__designation"]);r[l["condition"]]+=l["qty"];r["credits"]+=l["value"]
    q=f.request.GET.get("q","").strip().casefold()[:150]
    return sorted((serial({**r,"net_qty":r["sold"]-r["good"]-r["damaged"],"net":r["sales"]-r["credits"]}) for r in rows.values() if q in r["designation"].casefold()),key=lambda r:(r["designation"].casefold(),r["unit"]))

def activity_query(f,kind):
    if kind=="sales":
        return f.sold().select_related("created_by","warehouse"),lambda s:{"id":s.pk,"reference":s.reference,"date":s.created_at.isoformat(),"person":s.customer_name,"actor":name(s.created_by),"total":dt(s.total),"balance":dt(s.balance),"status":payment_status(s),"link":"sale"}
    if kind=="quotes" and f.can_quotes:
        return f.quotes().select_related("created_by"),lambda q:{"id":q.pk,"reference":q.reference,"date":q.created_at.isoformat(),"person":q.customer_name,"actor":name(q.created_by),"total":dt(q.total),"balance":None,"status":q.get_status_display(),"link":"quote"}
    if kind=="returns":
        return f.handled_returns().select_related("sale","created_by"),lambda r:{"id":r.pk,"reference":r.reference,"date":r.created_at.isoformat(),"person":r.sale.customer_name+" · "+r.sale.reference,"actor":name(r.created_by),"total":dt(r.total),"balance":dt(r.refund),"status":r.get_kind_display(),"link":"return"}
    if kind in ("payments","cash") and f.cash_visible():
        q=f.cash().select_related("created_by","session","sale_payment__sale","sale_return")
        if kind=="payments":q=q.filter(kind__in=["sale_payment","debt_payment"])
        return q,lambda m:{"id":m.sale_payment_id if kind=="payments" else m.session_id,"reference":m.sale_payment.reference if kind=="payments" else m.reference,"date":m.created_at.isoformat(),"person":m.sale_payment.sale.customer_name+" · "+m.sale_payment.sale.reference if m.sale_payment_id else m.note,"actor":name(m.created_by),"total":dt(m.amount if m.direction=="in" else -m.amount),"balance":None,"status":m.get_kind_display(),"link":"receipt" if kind=="payments" else "cash"}
    return None,None

def activity_filter(q,kind,search):
    if not search:return q
    if kind=="sales" or kind=="quotes":return q.filter(Q(reference__icontains=search)|Q(customer_name__icontains=search)|Q(created_by__username__icontains=search))
    if kind=="returns":return q.filter(Q(reference__icontains=search)|Q(sale__reference__icontains=search)|Q(sale__customer_name__icontains=search))
    return q.filter(Q(reference__icontains=search)|Q(note__icontains=search)|Q(sale_payment__reference__icontains=search)|Q(sale_payment__sale__customer_name__icontains=search)|Q(sale_payment__sale__reference__icontains=search))

GOODS_HEADERS=["Désignation","Unité","Qté vendue","Retour bon état","Retour défectueux","Qté nette","Ventes nettes de remise","Avoirs","Ventes après avoirs"]
ACT_HEADERS=["Référence","Date","Client / motif","Utilisateur","Montant","Solde / remboursement","Statut"]
def goods_cells(r):return [r["designation"],r["unit"],*[Decimal(r[k]) for k in ("sold","good","damaged","net_qty","sales","credits","net")]]
def act_cells(r):return [r["reference"],r["date"],r["person"],r["actor"],Decimal(r["total"]),Decimal(r["balance"]) if r["balance"] is not None else "",r["status"]]

def workbook(title,headers,rows):
    book=Workbook();ws=book.active;ws.title=title[:31];ws.append(headers);ws.freeze_panes="A2"
    for c in ws[1]:c.font=Font(bold=True,color="FFFFFF");c.fill=PatternFill("solid",fgColor="146B54")
    for row in rows:
        ws.append([("'"+v if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@")) else v) for v in row])
    ws.auto_filter.ref=ws.dimensions
    for col in ws.columns:ws.column_dimensions[col[0].column_letter].width=min(48,max(15,len(str(col[0].value))+3))
    buf=BytesIO();book.save(buf)
    resp=HttpResponse(buf.getvalue(),content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet");resp["Content-Disposition"]="attachment; filename=emostock-rapport.xlsx";resp["Cache-Control"]="no-store";return resp

@require_GET
def report(request,kind):
    if not allowed(request,"reports.view") or not view_allowed(request):return forbidden()
    try:
        f=Filters(request);export=request.GET.get("export")=="xlsx";printing=request.GET.get("print")=="true"
        if export and not allowed(request,"reports.export"):return forbidden()
        if printing and not allowed(request,"documents.print"):return forbidden()
        if kind=="goods":
            rows=goods_rows(f)
            if export:
                if len(rows)>20000:return error("Réduisez la période pour l’export (20 000 articles maximum).")
                return workbook("Marchandises vendues",GOODS_HEADERS,(goods_cells(r) for r in rows))
            if printing:
                if len(rows)>2000:return error("Réduisez la période pour l’impression (2 000 articles maximum).")
                return JsonResponse({"items":rows,"branding":brand_data(brand(),private=True)})
            page,size=page_args(request);last=max(1,(len(rows)+size-1)//size);page=min(page,last)
            return JsonResponse({"items":rows[(page-1)*size:page*size],"page":page,"page_size":size,"pages":last,"total":len(rows)})
        q,serialize=activity_query(f,kind)
        if q is None:return forbidden()
        q=activity_filter(q,kind,request.GET.get("q","").strip()[:150])
        if export:
            if q.count()>20000:return error("Réduisez la période pour l’export (20 000 opérations maximum).")
            return workbook("Activité",ACT_HEADERS,(act_cells(serialize(r)) for r in q.iterator(chunk_size=1000)))
        if printing:
            if q.count()>2000:return error("Réduisez la période pour l’impression (2 000 opérations maximum).")
            return JsonResponse({"items":[serialize(r) for r in q],"branding":brand_data(brand(),private=True)})
        rows,meta=paginate(q,request);return JsonResponse({"items":[serialize(r) for r in rows],**meta})
    except ValidationError as exc:return fail_response(exc)
