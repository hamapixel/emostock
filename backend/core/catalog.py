import io
import re
import uuid
import zipfile
from decimal import Decimal, InvalidOperation
from xml.etree.ElementTree import ParseError
from defusedxml.common import DefusedXmlException
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q, Prefetch, Min
from django.db.models.functions import Lower
from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_GET, require_POST, require_http_methods
from openpyxl import Workbook, load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from openpyxl.styles import Font, PatternFill
from .models import Category, Unit, Product, Packaging, CatalogBarcode, AuditEvent
from .permissions import has_permission
from .employees import paginate
from .views import body, error
from .costs import suggested_pack_purchase

def allowed(request,*rights):
    return all(has_permission(request.user,r) for r in rights)

def forbidden():
    return error("Permission insuffisante.",403)

def can_read(request):
    return allowed(request,"products.view")

def log(request,action,details):
    AuditEvent.objects.create(actor=request.user,action=action,details=details)

def fail(message):
    raise ValidationError(message)

def str_field(data,key,max_len,required=True):
    value=data.get(key,"")
    if not isinstance(value,str):fail(f"{key} : texte attendu.")
    value=value.strip()
    if (required and not value) or len(value)>max_len:fail(f"{key} : champ invalide ({max_len} caractères maximum).")
    if any(ord(c)<32 for c in value):fail(f"{key} : caractères interdits.")
    return value

def barcode_value(value):
    if not isinstance(value,str):fail("Code-barres : texte attendu.")
    value=value.strip()
    if len(value)>80 or any(c.isspace() or ord(c)<32 for c in value):fail("Code-barres invalide.")
    return value

def amount(value,label,required=False,quantity=False,integer=False,positive=False):
    if value in (None,""):
        if required:fail(f"{label} obligatoire.")
        return None
    if isinstance(value,bool) or not isinstance(value,(str,int,float,Decimal)):fail(f"{label} invalide.")
    try:
        raw=str(value).strip().replace(",",".")
        if len(raw)>40 or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?",raw):fail(f"{label} : nombre positif attendu.")
        d=Decimal(raw)
    except (InvalidOperation,ValueError):fail(f"{label} invalide.")
    if not d.is_finite() or d<0 or (positive and d<=0):fail(f"{label} invalide.")
    if quantity:
        if d>=Decimal("1000000000000") or d!=d.quantize(Decimal("0.000001")):fail(f"{label} : 6 décimales maximum.")
        if integer and d!=d.to_integral_value():fail(f"{label} : quantité entière requise.")
    elif d>=Decimal("100000000000000") or d!=d.to_integral_value():fail(f"{label} : montant entier FCFA requis.")
    return d

def decimal_text(d):
    if d is None:return None
    return format(Decimal(d).normalize(),"f")

def barcode_of(obj):
    record=getattr(obj,"barcode_record",None)
    return record.code if record else ""

def category_data(c):
    return {"id":c.pk,"name":c.name,"active":c.active}

def unit_data(u):
    return {"id":u.pk,"code":u.code,"name":u.name,"allows_decimal":u.allows_decimal,"active":u.active}

def pack_data(p,show_purchase=False,base_price=None):
    data={"id":p.pk,"name":p.name,"factor":decimal_text(p.factor),"sale_price":decimal_text(p.sale_price),"barcode":barcode_of(p),"active":p.active}
    if show_purchase:
        data["purchase_price"]=decimal_text(p.purchase_price)
        data["suggested_purchase_price"]=decimal_text(suggested_pack_purchase(p.purchase_price,base_price,p.factor))
    return data

def product_data(p,request,full=True):
    data={"id":p.pk,"reference":p.reference,"name":p.name,"category_id":p.category_id,"category":p.category.name,
          "unit_id":p.unit_id,"unit":p.unit.code,"allows_decimal":p.unit.allows_decimal,
          "description":p.description,"sale_price":decimal_text(p.sale_price),"barcode":barcode_of(p),
          "low_stock_threshold":decimal_text(p.low_stock_threshold),"active":p.active,"updated_at":p.updated_at.isoformat()}
    show_purchase=allowed(request,"prices.purchase.view")
    if show_purchase:data["purchase_price"]=decimal_text(p.purchase_price)
    if full:data["packagings"]=[pack_data(x,show_purchase,p.purchase_price) for x in p.packagings.all()]
    else:data["packaging_count"]=sum(1 for x in p.packagings.all() if x.active)
    return data

def products_query():
    return Product.objects.select_related("category","unit","barcode_record").prefetch_related(Prefetch("packagings",queryset=Packaging.objects.select_related("barcode_record")))

def find_choice(model,value,label,existing=None):
    if isinstance(value,bool) or len(str(value))>12 or not str(value).isdigit():fail(f"{label} obligatoire.")
    obj=model.objects.filter(pk=int(value)).first()
    if not obj or (not obj.active and obj.pk!=existing):fail(f"{label} inconnue ou inactive.")
    return obj

def check_barcode(code,product=None,pack=None):
    if not code:return
    q=CatalogBarcode.objects.filter(code=code)
    if product:q=q.exclude(product_id=product.pk)
    if pack:q=q.exclude(packaging_id=pack.pk)
    if q.exists():fail(f"Code-barres déjà utilisé : {code}.")

def price_field(data,key,label,request,right,existing=None):
    value=data.get(key,None)
    # Hidden or blank price field on an unauthorized form never clears an existing price.
    if not allowed(request,right) or (right=="prices.purchase.edit" and not allowed(request,"prices.purchase.view")):
        if value not in (None,""):
            fail(f"Permission requise : {label}.")
        return existing
    if key not in data:return existing
    return amount(value,label)

def validate_product(data,request,existing=None):
    if not isinstance(data,dict):fail("Ligne produit invalide.")
    name=str_field(data,"name",180)
    reference=str_field(data,"reference",80,required=False).upper()
    if existing and not reference:fail("Référence obligatoire pour un produit existant.")
    if Product.objects.filter(name__iexact=name).exclude(pk=existing.pk if existing else None).exists():fail("Cette désignation existe déjà.")
    if reference and Product.objects.filter(reference__iexact=reference).exclude(pk=existing.pk if existing else None).exists():fail("Cette référence existe déjà.")
    category=find_choice(Category,data.get("category_id"),"Catégorie",existing.category_id if existing else None)
    unit=find_choice(Unit,data.get("unit_id"),"Unité",existing.unit_id if existing else None)
    if existing and unit.pk!=existing.unit_id:fail("L'unité de base d'un produit existant ne peut pas être changée ; créez une nouvelle référence.")
    description=str_field(data,"description",500,required=False)
    threshold=amount(data.get("low_stock_threshold","0"),"Seuil faible",required=True,quantity=True,integer=not unit.allows_decimal)
    purchase=price_field(data,"purchase_price","prix d’achat",request,"prices.purchase.edit",existing.purchase_price if existing else None)
    sale=price_field(data,"sale_price","prix de vente",request,"prices.sale.edit",existing.sale_price if existing else None)
    code=barcode_value(data.get("barcode",""))
    check_barcode(code,product=existing)
    items=data.get("packagings",[])
    if not isinstance(items,list) or len(items)>30:fail("30 conditionnements maximum par produit.")
    names=set();codes={code} if code else set()
    validated=[];seen_ids=set()
    existing_packs={p.pk:p for p in existing.packagings.all()} if existing else {}
    for i,item in enumerate(items,1):
        if not isinstance(item,dict):fail(f"Conditionnement {i} invalide.")
        pname=str_field(item,"name",60)
        key=pname.casefold()
        pid=item.get("id")
        if pid is not None and (type(pid) is not int or pid not in existing_packs or pid in seen_ids):
            fail("Conditionnement inconnu ou répété.")
        old=existing_packs.get(pid)
        if pid:seen_ids.add(pid)
        active=item.get("active",True)
        if type(active) is not bool:fail("Statut de conditionnement invalide.")
        if active:
            if key in names:fail(f"Conditionnement actif en double : {pname}. Modifiez le conditionnement existant ou choisissez un autre libellé.")
            names.add(key)
        factor=amount(item.get("factor"),f"Coefficient {pname}",required=True,quantity=True,integer=not unit.allows_decimal,positive=True)
        replace=item.get("replace_definition",False)
        if type(replace) is not bool or (replace and not old):fail("Modification de conditionnement invalide.")
        changed=bool(old and (factor!=old.factor or pname!=old.name))
        if changed and (not replace or not active):
            fail("Pour changer le libellé ou le coefficient, utilisez Modifier le conditionnement. L’ancienne version sera archivée.")
        ppurchase=price_field(item,"purchase_price",f"prix d’achat ({pname})",request,"prices.purchase.edit",old.purchase_price if old else None)
        psale=price_field(item,"sale_price",f"prix de vente ({pname})",request,"prices.sale.edit",old.sale_price if old else None)
        pcode=barcode_value(item.get("barcode",""))
        if pcode and pcode in codes:fail(f"Code-barres répété : {pcode}.")
        if pcode:codes.add(pcode)
        check_barcode(pcode,pack=old)
        validated.append({"old":old,"replace_definition":changed,"name":pname,"factor":factor,"purchase_price":ppurchase,"sale_price":psale,"barcode":pcode,"active":active})
    if len(existing_packs)+sum(v["old"] is None or v["replace_definition"] for v in validated)>30:fail("30 conditionnements maximum, archives incluses.")
    return {"name":name,"reference":reference,"category":category,"unit":unit,"description":description,
            "low_stock_threshold":threshold,"purchase_price":purchase,"sale_price":sale,"barcode":code,"packagings":validated}

def set_barcode(obj,code,kind):
    q=CatalogBarcode.objects.filter(**{kind:obj})
    if not code:
        q.delete()
    else:
        CatalogBarcode.objects.update_or_create(**{kind:obj},defaults={"code":code})

def save_product(values,existing=None):
    values=values.copy()
    code=values.pop("barcode");packs=values.pop("packagings")
    p=existing or Product()
    if not values["reference"]:values["reference"]="PRD-"+uuid.uuid4().hex[:12].upper()
    for key,value in values.items():setattr(p,key,value)
    p.save()
    set_barcode(p,code,"product")
    # Archive old definitions before activating their replacements. Old IDs and
    # quantities stay intact for historical proformas, and stale carts are rejected.
    if existing:
        keep_active=[item["old"].pk for item in packs if item["old"] and item["active"] and not item["replace_definition"]]
        Packaging.objects.filter(product=p).exclude(pk__in=keep_active).update(active=False)
    keep=[]
    for item in packs:
        item=item.copy();old=item.pop("old");code=item.pop("barcode")
        replace=item.pop("replace_definition")
        if replace and code and code==barcode_of(old):
            # Transfer only the explicitly retained scan code to the new version.
            set_barcode(old,"","packaging")
        pack=Packaging(product=p) if replace or old is None else old
        for key,value in item.items():setattr(pack,key,value)
        pack.save();keep.append(pack.pk)
        set_barcode(pack,code,"packaging")
    if existing:
        Packaging.objects.filter(product=p).exclude(pk__in=keep).update(active=False)
        from .stock import refresh_product_alerts
        refresh_product_alerts(p)
    return p

def refreshed(pk):
    return products_query().get(pk=pk)

def validation_error(exc):
    return error(" ".join(exc.messages))

@require_GET
def options(request):
    if not can_read(request):return forbidden()
    return JsonResponse({"categories":[category_data(x) for x in Category.objects.all()],"units":[unit_data(x) for x in Unit.objects.all()]})

@require_GET
def packaging_labels(request):
    """Suggest only matching, active customer catalog labels; no fixed choices."""
    if not can_read(request):return forbidden()
    q=request.GET.get("q","").strip()
    if not q or len(q)>60:return JsonResponse({"items":[]})
    units=Unit.objects.filter(active=True)
    # Unit names and codes are independent candidates; a long unit name cannot
    # be selected as a packaging label (the latter is limited to 60 characters).
    unit_names=units.filter(name__icontains=q).order_by("name").values_list("name",flat=True)[:20]
    unit_codes=units.filter(code__icontains=q).order_by("code").values_list("code",flat=True)[:20]
    packs=(Packaging.objects.filter(active=True,product__active=True,name__icontains=q)
           .annotate(normalized=Lower("name")).values("normalized")
           .annotate(label=Min("name")).order_by("normalized").values_list("label",flat=True)[:20])
    candidates={}
    for label in [*unit_names,*unit_codes,*packs]:
        label=label.strip()
        key=label.casefold()
        if 0<len(label)<=60 and q.casefold() in key:
            candidates.setdefault(key,label)
    ordered=sorted(candidates,key=lambda key:(not key.startswith(q.casefold()),len(key),key))
    return JsonResponse({"items":[candidates[key] for key in ordered[:5]]})

@require_http_methods(["GET","POST"])
def categories(request):
    if not can_read(request):return forbidden()
    if request.method=="GET":return JsonResponse({"items":[category_data(c) for c in Category.objects.all()]})
    if not (allowed(request,"products.create") or allowed(request,"products.edit")):return forbidden()
    try:
        name=str_field(body(request),"name",100)
        with transaction.atomic():
            if Category.objects.filter(name__iexact=name).exists():fail("Cette catégorie existe déjà.")
            c=Category.objects.create(name=name)
            log(request,"category.created",{"id":c.pk,"name":c.name})
        return JsonResponse({"category":category_data(c)},status=201)
    except ValidationError as e:return validation_error(e)
    except IntegrityError:return error("Cette catégorie existe déjà.",409)

@require_POST
def category_update(request,pk):
    if not allowed(request,"products.view","products.edit"):return forbidden()
    data=body(request)
    try:
        name=str_field(data,"name",100);active=data.get("active",True)
        if type(active) is not bool:fail("Statut invalide.")
        with transaction.atomic():
            c=Category.objects.select_for_update().filter(pk=pk).first()
            if not c:return error("Catégorie introuvable.",404)
            if Category.objects.filter(name__iexact=name).exclude(pk=pk).exists():fail("Cette catégorie existe déjà.")
            c.name,c.active=name,active;c.save()
            log(request,"category.updated",{"id":c.pk,"name":c.name,"active":c.active})
        return JsonResponse({"category":category_data(c)})
    except ValidationError as e:return validation_error(e)
    except IntegrityError:return error("Cette catégorie existe déjà.",409)

def unit_fields(data):
    code=str_field(data,"code",15).upper();name=str_field(data,"name",80);decimal=data.get("allows_decimal",False);active=data.get("active",True)
    if any(c.isspace() for c in code) or type(decimal) is not bool or type(active) is not bool:fail("Unité invalide.")
    return code,name,decimal,active

@require_http_methods(["GET","POST"])
def units(request):
    if not can_read(request):return forbidden()
    if request.method=="GET":return JsonResponse({"items":[unit_data(u) for u in Unit.objects.all()]})
    if not allowed(request,"products.edit"):return forbidden()
    try:
        code,name,decimal,active=unit_fields(body(request))
        with transaction.atomic():
            u=Unit.objects.create(code=code,name=name,allows_decimal=decimal,active=active)
            log(request,"unit.created",{"id":u.pk,"code":code})
        return JsonResponse({"unit":unit_data(u)},status=201)
    except ValidationError as e:return validation_error(e)
    except IntegrityError:return error("Ce code unité existe déjà.",409)

@require_POST
def unit_update(request,pk):
    if not allowed(request,"products.view","products.edit"):return forbidden()
    try:
        code,name,decimal,active=unit_fields(body(request))
        with transaction.atomic():
            u=Unit.objects.select_for_update().filter(pk=pk).first()
            if not u:return error("Unité introuvable.",404)
            if Product.objects.filter(unit=u).exists() and (code!=u.code or decimal!=u.allows_decimal):fail("Unité utilisée : son code et sa précision ne peuvent plus être modifiés.")
            u.code,u.name,u.allows_decimal,u.active=code,name,decimal,active;u.save()
            log(request,"unit.updated",{"id":u.pk,"code":code})
        return JsonResponse({"unit":unit_data(u)})
    except ValidationError as e:return validation_error(e)
    except IntegrityError:return error("Ce code unité existe déjà.",409)

@require_http_methods(["GET","POST"])
def products(request):
    if not can_read(request):return forbidden()
    if request.method=="GET":
        q=products_query()
        total=Product.objects.count();active_total=Product.objects.filter(active=True).count()
        search=request.GET.get("q","").strip()[:180];cat=request.GET.get("category","");active=request.GET.get("active","true")
        if search:q=q.filter(Q(name__icontains=search)|Q(reference__icontains=search)|Q(barcode_record__code__icontains=search)|Q(packagings__barcode_record__code__icontains=search)).distinct()
        if len(cat)<=12 and cat.isdigit():q=q.filter(category_id=int(cat))
        if active in ("true","false"):q=q.filter(active=active=="true")
        rows,meta=paginate(q.order_by("name","id"),request)
        return JsonResponse({"items":[product_data(p,request,False) for p in rows],"stats":{"total":total,"active":active_total,"archived":total-active_total},**meta})
    if not allowed(request,"products.create"):return forbidden()
    try:
        with transaction.atomic():
            p=save_product(validate_product(body(request),request))
            log(request,"product.created",{"id":p.pk,"reference":p.reference})
        return JsonResponse({"product":product_data(refreshed(p.pk),request)},status=201)
    except ValidationError as e:return validation_error(e)
    except IntegrityError:return error("Un produit, une référence ou un code-barres existe déjà.",409)

@require_http_methods(["GET","POST"])
def product_detail(request,pk):
    if not can_read(request):return forbidden()
    if request.method=="GET":
        p=products_query().filter(pk=pk).first()
        return JsonResponse({"product":product_data(p,request)}) if p else error("Produit introuvable.",404)
    if not allowed(request,"products.edit"):return forbidden()
    try:
        with transaction.atomic():
            p=Product.objects.select_for_update().filter(pk=pk).first()
            if not p:return error("Produit introuvable.",404)
            data=body(request)
            if data.get("expected_updated_at") and data["expected_updated_at"]!=p.updated_at.isoformat():
                return error("Le produit a été modifié depuis son ouverture. Rouvrez sa fiche avant d’enregistrer.",409)
            values=validate_product(data,request,p)
            replacements=[{"old_id":v["old"].pk,"old_name":v["old"].name,"old_factor":decimal_text(v["old"].factor),"name":v["name"],"factor":decimal_text(v["factor"])} for v in values["packagings"] if v["replace_definition"]]
            if replacements and data.get("expected_updated_at")!=p.updated_at.isoformat():
                return error("Actualisez la fiche produit avant de modifier un conditionnement.",409)
            p=save_product(values,p)
            log(request,"product.updated",{"id":p.pk,"reference":p.reference,"packaging_replacements":replacements})
        return JsonResponse({"product":product_data(refreshed(pk),request)})
    except ValidationError as e:return validation_error(e)
    except IntegrityError:return error("Référence, désignation, conditionnement ou code-barres en double.",409)

@require_POST
def product_status(request,pk):
    if not allowed(request,"products.view","products.archive"):return forbidden()
    active=body(request).get("active")
    if type(active) is not bool:return error("Statut invalide.")
    with transaction.atomic():
        p=Product.objects.select_for_update().filter(pk=pk).first()
        if not p:return error("Produit introuvable.",404)
        if p.active!=active:
            if not active and (p.stock_balances.filter(quantity__gt=0).exists() or p.stockdocumentline_set.filter(document__status="pending").exists() or p.purchaseline_set.filter(document__status__in=["ordered","partial","pending"]).exists()):
                return error("Videz le stock et traitez les mouvements en attente avant d’archiver ce produit.")
            p.active=active;p.save(update_fields=["active","updated_at"])
            from .stock import refresh_product_alerts
            refresh_product_alerts(p)
            log(request,"product.activated" if active else "product.archived",{"id":p.pk,"reference":p.reference})
    return JsonResponse({"product":product_data(refreshed(pk),request)})

def bulk_validate(rows,request):
    results=[];norm=[];refs=set();names=set();codes=set()
    for idx,row in enumerate(rows):
        errors=[]
        try:
            v=validate_product(row,request)
            row_codes={c for c in [v["barcode"]]+[p["barcode"] for p in v["packagings"]] if c}
            if v["reference"] and v["reference"] in refs:errors.append("Référence répétée dans le lot.")
            if v["name"].casefold() in names:errors.append("Désignation répétée dans le lot.")
            if row_codes&codes:errors.append("Code-barres répété dans le lot.")
            if v["reference"]:refs.add(v["reference"])
            names.add(v["name"].casefold());codes.update(row_codes);norm.append(v)
        except ValidationError as exc:
            errors.extend(exc.messages);norm.append(None)
        results.append({"index":idx,"errors":errors})
    return results,norm

@require_POST
def bulk(request):
    if not allowed(request,"products.view","products.create"):return forbidden()
    data=body(request);rows=data.get("rows");action=data.get("action")
    if data.get("source")=="excel" and not allowed(request,"products.import"):return forbidden()
    if not isinstance(rows,list) or not 1<=len(rows)<=200 or action not in ("preview","commit"):return error("Entre 1 et 200 produits par lot.")
    if action=="preview":
        results,_=bulk_validate(rows,request)
        return JsonResponse({"results":results,"valid":sum(not r["errors"] for r in results)})
    try:
        with transaction.atomic():
            results,values=bulk_validate(rows,request)
            if any(r["errors"] for r in results):return JsonResponse({"detail":"Corrigez les lignes signalées.","results":results},status=400)
            pks=[]
            for v in values:pks.append(save_product(v).pk)
            log(request,"product.bulk_created",{"count":len(pks)})
        return JsonResponse({"created":len(pks)},status=201)
    except IntegrityError:return error("Un doublon a été créé entre la vérification et la validation. Vérifiez de nouveau.",409)

PRODUCT_HEADERS=["Référence","Désignation","Catégorie","Unité","Code-barres","Prix achat","Prix vente","Seuil faible","Description"]
LEGACY_PACK_HEADERS=["Référence produit","Conditionnement","Coefficient","Prix vente","Code-barres"]
PACK_HEADERS=["Référence produit","Conditionnement","Coefficient","Prix achat","Prix vente","Code-barres"]

@require_GET
def template(request):
    if not allowed(request,"products.view","products.create","products.import"):return forbidden()
    wb=Workbook();ws=wb.active;ws.title="Produits";ws.append(PRODUCT_HEADERS)
    pack=wb.create_sheet("Conditionnements");pack.append(PACK_HEADERS)
    for sheet,widths in [(ws,[20,33,24,16,23,18,18,18,40]),(pack,[23,25,18,18,18,23])]:
        sheet.freeze_panes="A2";sheet.auto_filter.ref=sheet.dimensions
        for c,w in zip(sheet[1],widths):
            c.font=Font(bold=True,color="FFFFFF");c.fill=PatternFill("solid",fgColor="0B6B54");sheet.column_dimensions[c.column_letter].width=w
        # Codes / references: text formatting to preserve leading zeroes.
        for col in (("A","E") if sheet==ws else ("A","F")):
            for row in range(2,202):sheet[f"{col}{row}"].number_format="@"
    instructions=wb.create_sheet("Instructions")
    for line in [
        "Produits : une ligne par produit. Référence obligatoire dans ce fichier.",
        "Renseigner les noms exacts des catégories et les codes unités du logiciel.",
        "Conditionnements : une ligne par conditionnement, référence identique à Produits.",
        "Coefficient = quantité dans l’unité de base ; prix en FCFA entiers.",
        "Prix achat du conditionnement facultatif : si vide, prix de base × coefficient (arrondi au franc).",
        "Ne pas utiliser de formules. Les prix peuvent rester vides selon vos permissions.",
        "Exemple : unité PCS, carton coefficient 100, paquet coefficient 12.",
        "Les feuilles Produits et Conditionnements doivent conserver les entêtes.",
        "Maximum 200 produits et 30 conditionnements par produit. Aucun stock initial ici."
    ]:instructions.append([line])
    instructions.column_dimensions["A"].width=110
    buf=io.BytesIO();wb.save(buf)
    response=HttpResponse(buf.getvalue(),content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"]='attachment; filename="modele_produits_emostock.xlsx"'
    return response

def cell_text(cell,code=False):
    if cell.data_type=="f":fail("Les formules Excel ne sont pas autorisées. Collez les valeurs.")
    val=cell.value
    if val is None:return ""
    if isinstance(val,bool):fail("Cellule booléenne invalide.")
    if code and isinstance(val,(int,float)):
        # Excel has already stripped leading zeroes; require text for codes.
        return str(int(val)) if isinstance(val,int) or val.is_integer() else str(val)
    return str(val).strip()

def excel_rows(sheet,headers,max_rows):
    if sheet.max_column is not None and sheet.max_column>len(headers)+3:fail(f"Colonnes inattendues dans {sheet.title}.")
    iterator=sheet.iter_rows(max_col=len(headers))
    first=next(iterator,None)
    if not first or [cell_text(c) for c in first]!=headers:fail(f"En-têtes incorrects dans {sheet.title}. Téléchargez le modèle.")
    rows=[]
    for number,cells in enumerate(iterator,2):
        if number>max_rows+1:fail(f"Trop de lignes dans {sheet.title}.")
        if all(c.value is None for c in cells):continue
        rows.append((number,[cell_text(c) for c in cells]))
    return rows

@require_POST
def excel_preview(request):
    if not allowed(request,"products.view","products.create","products.import"):return forbidden()
    file=request.FILES.get("file")
    if not file or not file.name.lower().endswith(".xlsx") or file.size>3*1024*1024:return error("Fichier .xlsx de 3 Mo maximum requis.")
    wb=None
    try:
        with zipfile.ZipFile(file) as z:
            if len(z.infolist())>100 or sum(i.file_size for i in z.infolist())>20*1024*1024:fail("Fichier Excel trop volumineux.")
        file.seek(0);wb=load_workbook(file,read_only=True,data_only=False,keep_links=False)
        if "Produits" not in wb.sheetnames:fail("Feuille Produits manquante.")
        cm={c.name.casefold():c.pk for c in Category.objects.filter(active=True)}
        um={u.code.casefold():u.pk for u in Unit.objects.filter(active=True)}
        rows=[];refs={}
        for line,c in excel_rows(wb["Produits"],PRODUCT_HEADERS,200):
            ref=c[0].upper()
            if not ref:fail(f"Produits ligne {line} : référence obligatoire.")
            if ref in refs:fail(f"Produits ligne {line} : référence répétée {ref}.")
            row={"reference":ref,"name":c[1],"category_id":cm.get(c[2].casefold(),""),"unit_id":um.get(c[3].casefold(),""),
                 "barcode":c[4],"purchase_price":c[5],"sale_price":c[6],"low_stock_threshold":c[7] or "0","description":c[8],"packagings":[]}
            refs[ref]=row;rows.append(row)
        if not rows:fail("Aucun produit à importer.")
        if "Conditionnements" in wb.sheetnames:
            sheet=wb["Conditionnements"]
            first=next(sheet.iter_rows(min_row=1,max_row=1,max_col=len(PACK_HEADERS)),())
            header=[cell_text(c) for c in first]
            legacy=header==LEGACY_PACK_HEADERS+[""]
            for line,c in excel_rows(sheet,LEGACY_PACK_HEADERS if legacy else PACK_HEADERS,6000):
                ref=c[0].upper()
                if ref not in refs:fail(f"Conditionnements ligne {line} : référence inconnue {ref}.")
                purchase,sale,barcode=("",c[3],c[4]) if legacy else (c[3],c[4],c[5])
                refs[ref]["packagings"].append({"name":c[1],"factor":c[2],"purchase_price":purchase,"sale_price":sale,"barcode":barcode,"active":True})
        results,_=bulk_validate(rows,request)
        return JsonResponse({"rows":rows,"results":results,"valid":sum(not r["errors"] for r in results)})
    except ValidationError as e:return validation_error(e)
    except (zipfile.BadZipFile,InvalidFileException,ValueError,KeyError,OSError,TypeError,ParseError,DefusedXmlException,IndexError):return error("Fichier Excel invalide.")
    finally:
        if wb:wb.close()
