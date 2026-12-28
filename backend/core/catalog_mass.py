"""Explicit, atomic catalogue maintenance. Never creates stock or archives omitted rows."""
import hashlib
import io
import json
import zipfile
from collections import Counter
from decimal import Decimal
from xml.etree.ElementTree import ParseError
from defusedxml.common import DefusedXmlException
from django.core import signing
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q, Count
from django.http import HttpResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST
from openpyxl import Workbook, load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from .catalog import (allowed, forbidden, fail, amount, str_field, barcode_value,
                      barcode_of, decimal_text, excel_rows, validation_error, log,
                      pack_data)
from .costs import suggested_pack_purchase
from .models import Product, Packaging, CatalogBarcode
from .views import body, error

MAX_ROWS = 10000
MAX_GROUP = 1000
HEADERS = ["Action", "Référence produit", "ID conditionnement", "Conditionnement",
           "Coefficient", "Prix achat", "Prix vente", "Code-barres"]
OPERATIONS = {"AJOUTER": "add", "MODIFIER": "update", "BASE": "base"}
FIELDS = ("purchase_price", "sale_price", "barcode")
SALT = "emostock.catalog-maintenance.v1"

def can_edit(request):
    return allowed(request, "products.view", "products.edit")

def price_right(request, field):
    if field == "purchase_price":
        return allowed(request, "prices.purchase.view", "prices.purchase.edit")
    return allowed(request, "prices.sale.edit")

def batches(values, size=400):
    values = list(values)
    for i in range(0, len(values), size):
        yield values[i:i+size]

def snapshot(obj):
    if obj is None:
        return None
    return [obj.pk, decimal_text(obj.purchase_price), decimal_text(obj.sale_price),
            barcode_of(obj), obj.name, getattr(obj, "factor", None), obj.active]

def barcode_input(value):
    """Escape literal reserved words and backslashes in the maintenance workbook."""
    if isinstance(value,str) and value.startswith("\\"):
        return barcode_value(value[1:])
    return barcode_value(value)

def export_code(value):
    return "\\"+value if value=="EFFACER" or value.startswith("\\") else value

def normalize_price(value, field, request, old=None):
    if value in (None, ""):
        return old
    if not price_right(request, field):
        fail("Permission requise pour modifier ce prix.")
    if value == "EFFACER":
        return None
    return amount(value, "Prix d’achat" if field == "purchase_price" else "Prix de vente")

def validate_rows(rows, request, lock=False, uniform_units=False):
    """Load in chunks; one shared product lock used by both single and bulk edits."""
    refs = {r.get("reference", "").strip().upper() for r in rows
            if isinstance(r, dict) and isinstance(r.get("reference"), str)
            and len(r["reference"]) <= 80}
    ids = []
    for chunk in batches(sorted(refs)):
        ids.extend(Product.objects.filter(reference__in=chunk).values_list("pk", flat=True))
    products = {}
    for chunk in batches(sorted(ids)):
        q = Product.objects.filter(pk__in=chunk).order_by("pk")
        if lock:
            q = q.select_for_update(of=("self",))
        q = q.select_related("unit", "barcode_record").prefetch_related("packagings__barcode_record")
        for p in q:
            products[p.reference.upper()] = p
    mixed_units=uniform_units and len({p.unit_id for p in products.values()})>1
    pack_maps = {p.pk: {x.pk:x for x in p.packagings.all()} for p in products.values()}
    names = {p.pk: {x.name.casefold() for x in p.packagings.all() if x.active} for p in products.values()}
    counts = Counter({p.pk: len(pack_maps[p.pk]) for p in products.values()})
    codes=set()
    for r in rows:
        if isinstance(r,dict) and isinstance(r.get("barcode"),str) and r["barcode"] not in ("","EFFACER"):
            try:codes.add(barcode_input(r["barcode"]))
            except ValidationError:pass
    owners = {}
    for chunk in batches(sorted(codes)):
        for code, pid, kid in CatalogBarcode.objects.filter(code__in=chunk).values_list("code","product_id","packaging_id"):
            owners[code] = (pid, kid)
    used_targets, assigned_codes = set(), set()
    results, changes, snapshots, margins = [], [], [], []
    for index, row in enumerate(rows, 2):
        result = {"line": row.get("_line", index) if isinstance(row, dict) else index, "reference": "", "name": "", "status": "error", "errors": [], "warnings": [], "changes": []}
        results.append(result)
        try:
            if not isinstance(row, dict):
                fail("Ligne incorrecte.")
            ref = str_field(row, "reference", 80).upper()
            result["reference"] = ref
            p = products.get(ref)
            if not p or not p.active:
                fail("Produit inconnu ou archivé.")
            if mixed_units:
                fail("Choisissez une seule unité de base pour un conditionnement commun. Utilisez Excel pour des unités différentes.")
            result["name"] = p.name
            action = row.get("operation")
            if action not in ("add", "update", "base"):
                fail("Action inconnue.")
            obj = None
            if action == "base":
                if any(row.get(k) not in (None, "") for k in ("pack_id", "name", "factor")):
                    fail("Une ligne BASE ne contient ni identifiant ni conditionnement.")
                obj, target = p, ("base", p.pk)
                result["label"] = p.unit.code
            elif action == "update":
                raw = row.get("pack_id")
                if isinstance(raw, bool) or not str(raw).isdigit() or len(str(raw)) > 12:
                    fail("Identifiant de conditionnement obligatoire.")
                obj = pack_maps[p.pk].get(int(raw))
                if not obj or not obj.active:
                    fail("Conditionnement inconnu, archivé ou d’un autre produit.")
                target = ("pack", obj.pk)
                result["label"] = obj.name
                if row.get("name") not in (None, "", obj.name):
                    fail("Ne renommez pas un conditionnement existant dans cet import.")
                if row.get("factor") not in (None, ""):
                    factor = amount(row["factor"],"Coefficient",required=True,quantity=True,positive=True,integer=not p.unit.allows_decimal)
                    if factor != obj.factor:
                        fail("Coefficient existant protégé : créez un nouveau conditionnement.")
            else:
                if row.get("pack_id") not in (None, ""):
                    fail("Laissez l’identifiant vide pour un nouveau conditionnement.")
                name = str_field(row,"name",60)
                result["label"] = name
                factor = amount(row.get("factor"),"Coefficient",required=True,quantity=True,positive=True,integer=not p.unit.allows_decimal)
                target = ("add", p.pk, name.casefold())
                if name.casefold() in names[p.pk]:
                    existing_pack=next((v for v in pack_maps[p.pk].values() if v.active and v.name.casefold()==name.casefold()),None)
                    # Grouped additions may explicitly skip existing definitions.
                    # Preserve all prices, coefficients and codes; do not silently update them.
                    if uniform_units and row.get("skip_existing") is True and existing_pack and target not in used_targets:
                        used_targets.add(target)
                        result["status"]="unchanged"
                        result["warnings"].append(f"Déjà présent : 1 {existing_pack.name} = {decimal_text(existing_pack.factor)} {p.unit.code}. Aucun changement.")
                        snapshots.append([p.pk,p.reference,p.updated_at.isoformat(),p.unit_id,snapshot(existing_pack),result["status"]])
                        continue
                    fail("Conditionnement actif déjà présent : modifiez la fiche produit ou choisissez un autre libellé.")
                if counts[p.pk] >= 30:
                    fail("30 conditionnements maximum par produit, archives incluses.")
            if target in used_targets:
                fail("Même cible répétée dans le lot.")
            used_targets.add(target)
            old_cost = obj.purchase_price if obj else None
            old_sale = obj.sale_price if obj else None
            old_code = barcode_of(obj) if obj else ""
            cost = normalize_price(row.get("purchase_price"), "purchase_price", request, old_cost)
            sale = normalize_price(row.get("sale_price"), "sale_price", request, old_sale)
            raw_code = row.get("barcode","")
            code = old_code if raw_code in (None,"") else "" if raw_code=="EFFACER" else barcode_input(raw_code)
            if code and code != old_code:
                if code in owners or code in assigned_codes:
                    fail("Code-barres déjà attribué ou répété dans ce lot.")
                assigned_codes.add(code)
            if action == "add":
                names[p.pk].add(name.casefold())
                counts[p.pk] += 1
            changed = []
            for field,old,new in (("purchase_price",old_cost,cost),("sale_price",old_sale,sale),("barcode",old_code,code)):
                if old != new:
                    changed.append(field)
                    result["changes"].append({"field":field,"before":decimal_text(old) if field!="barcode" else old,
                                             "after":decimal_text(new) if field!="barcode" else new})
            if action == "add":
                result["changes"].insert(0,{"field":"factor","before":None,"after":decimal_text(factor)})
            if allowed(request,"prices.purchase.view"):
                margins.append((result,action,p,cost,sale,None if action=="base" else obj.factor if obj else factor))
            result["status"] = "create" if action=="add" else "update" if changed else "unchanged"
            snapshots.append([p.pk, p.reference, p.updated_at.isoformat(), p.unit_id, decimal_text(p.purchase_price), p.active,
                              snapshot(obj), sorted(names[p.pk]), result["status"]])
            if result["status"] != "unchanged":
                changes.append((action,p,obj, name if action=="add" else None, factor if action=="add" else None,cost,sale,code,changed))
        except ValidationError as exc:
            result["errors"] = exc.messages
    # A base tariff in the same file may affect the calculated pack purchase price.
    proposed_base={p.pk:cost for action,p,_,_,_,cost,_,_,_ in changes if action=="base"}
    for result,action,p,cost,sale,pfactor in margins:
        effective=cost if action=="base" else suggested_pack_purchase(cost,proposed_base.get(p.pk,p.purchase_price),pfactor)
        if effective is not None and sale is not None and sale<effective:
            result["warnings"].append("Prix de vente inférieur au prix d’achat indicatif.")
    fingerprint = hashlib.sha256(json.dumps([rows,snapshots],ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
    return results, changes, fingerprint

def commit_changes(changes,request):
    # Bulk writes avoid one network round trip per item. Database uniqueness is the last arbiter.
    new, products, packs, codes, audit = [], [], [], [], []
    now = timezone.now()
    touched = {}
    for action,p,obj,label,factor,cost,sale,code,fields in changes:
        if action == "add":
            obj = Packaging(product=p,name=label,factor=factor,purchase_price=cost,sale_price=sale)
            new.append(obj)
        else:
            obj.purchase_price, obj.sale_price = cost,sale
            if action=="base":
                p.updated_at=now
                products.append(p)
            else:
                packs.append(obj)
        touched[p.pk]=p
        if code != (barcode_of(obj) if action!="add" else ""):
            codes.append((action,obj,code))
        audit.append({"product_id":p.pk,"reference":p.reference,"action":action,"target":obj,"fields":fields})
    Packaging.objects.bulk_create(new,batch_size=400)
    Product.objects.bulk_update(products,["purchase_price","sale_price","updated_at"],batch_size=300)
    Packaging.objects.bulk_update(packs,["purchase_price","sale_price"],batch_size=400)
    base_ids=[obj.pk for a,obj,c in codes if a=="base"]
    pack_ids=[obj.pk for a,obj,c in codes if a!="base"]
    # No swaps are permitted: validation rejected codes that already belong to another target.
    for ids,field in ((base_ids,"product_id"),(pack_ids,"packaging_id")):
        for chunk in batches(ids):
            CatalogBarcode.objects.filter(**{field+"__in":chunk}).delete()
    CatalogBarcode.objects.bulk_create([CatalogBarcode(code=c, **({"product":obj} if a=="base" else {"packaging":obj}))
                                       for a,obj,c in codes if c],batch_size=400)
    Product.objects.filter(pk__in=touched).update(updated_at=now)
    for e in audit:
        e["target_id"]=e.pop("target").pk
    if audit:
        log(request,"catalog.maintenance",{"count":len(audit),"changes":audit})
    return len(new),len(products)+len(packs)

def process(request, rows, action, token, uniform_units=False):
    if action not in ("preview","commit") or not isinstance(rows,list) or not 1<=len(rows)<=MAX_ROWS:
        return error(f"Entre 1 et {MAX_ROWS} lignes par fichier.")
    try:
        with transaction.atomic():
            results,changes,digest=validate_rows(rows,request,lock=action=="commit",uniform_units=uniform_units)
            stats=dict(Counter(r["status"] for r in results))
            if action=="preview":
                proof=signing.dumps({"user":request.user.pk,"digest":digest},salt=SALT) if not stats.get("error") else None
                return JsonResponse({"results":results,"stats":stats,"token":proof})
            if stats.get("error"):
                return error("Le lot contient des erreurs. Vérifiez-le de nouveau ; aucune ligne écrite.",409)
            try:
                proof=signing.loads(token,salt=SALT,max_age=1800)
            except (signing.BadSignature,TypeError,ValueError):
                return error("Vérification expirée. Relancez l’aperçu.",409)
            if proof!={"user":request.user.pk,"digest":digest}:
                return error("Le catalogue ou le fichier a changé depuis la vérification. Relancez l’aperçu.",409)
            created,updated=commit_changes(changes,request)
            return JsonResponse({"created":created,"updated":updated,"unchanged":stats.get("unchanged",0)})
    except IntegrityError:
        return error("Conflit de référence ou de code-barres. Aucune ligne écrite ; vérifiez le lot.",409)

@require_POST
def group(request):
    if not can_edit(request):
        return forbidden()
    payload=body(request)
    rows=payload.get("rows")
    if not isinstance(rows,list) or not 1<=len(rows)<=MAX_GROUP or any(not isinstance(r,dict) or r.get("operation")!="add" for r in rows):
        return error(f"Entre 1 et {MAX_GROUP} nouveaux conditionnements par lot.")
    return process(request,rows,payload.get("action"),payload.get("token"),uniform_units=True)

@require_POST
def quick_pack(request,pk):
    if not can_edit(request):
        return forbidden()
    data=body(request)
    try:
        with transaction.atomic():
            p=Product.objects.select_for_update().filter(pk=pk,active=True).first()
            if not p:
                return error("Produit introuvable.",404)
            row={**data,"reference":p.reference,"operation":"add"}
            if isinstance(row.get("barcode"),str):row["barcode"]=export_code(row["barcode"])
            results,changes,_=validate_rows([row],request,lock=True)
            if results[0]["errors"]:
                return error(" ".join(results[0]["errors"]))
            commit_changes(changes,request)
            pack=Packaging.objects.select_related("barcode_record").get(product=p,name=row["name"].strip(),active=True)
            return JsonResponse({"packaging":pack_data(pack,allowed(request,"prices.purchase.view"),p.purchase_price)},status=201)
    except IntegrityError:
        return error("Conditionnement ou code-barres déjà utilisé.",409)

@require_GET
def export(request):
    if not can_edit(request) or not allowed(request,"products.import"):
        return forbidden()
    q=Product.objects.filter(active=True).select_related("unit","barcode_record").prefetch_related("packagings__barcode_record").order_by("pk")
    term=request.GET.get("q","").strip()[:180]
    category=request.GET.get("category","")
    if term:
        q=q.filter(Q(name__icontains=term)|Q(reference__icontains=term))
    if category.isdigit() and len(category)<=12:
        q=q.filter(category_id=int(category))
    # Export a stable 300-product segment: 30 packages + one base row each.
    try:
        page=int(request.GET.get("page","0"))
    except ValueError:
        return error("Page invalide.")
    if not 0<=page<=100000:
        return error("Page invalide.")
    selected=q[(page-1)*300:page*300] if page else q
    if request.GET.get("template")!="1":
        count=sum(1+p_count for p_count in selected.annotate(p_count=Count("packagings",filter=Q(packagings__active=True))).values_list("p_count",flat=True))
        if count>MAX_ROWS:
            return error("Plus de 10 000 lignes : filtrez ou exportez par tranche de 300 produits.")
    wb=Workbook(write_only=True)
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Font, PatternFill
    sheet=wb.create_sheet("Maintenance")
    for col,width in zip("ABCDEFGH",[17,26,23,26,18,18,18,26]):
        sheet.column_dimensions[col].width=width
        sheet.column_dimensions[col].number_format="@"
    sheet.freeze_panes="A2"
    def append(vals,header=False):
        cells=[]
        for v in vals:
            c=WriteOnlyCell(sheet,value=str(v) if v is not None else "")
            c.data_type="s";c.number_format="@"
            if header:
                c.font=Font(bold=True,color="FFFFFF");c.fill=PatternFill("solid",fgColor="0B6B54")
            cells.append(c)
        sheet.append(cells)
    append(HEADERS,True)
    if request.GET.get("template")!="1":
        # Query results in batches to keep memory bounded.
        for p in selected.iterator(chunk_size=300):
            active=[v for v in p.packagings.all() if v.active]
            def fields(o):
                return [decimal_text(o.purchase_price) if price_right(request,"purchase_price") else "",
                        decimal_text(o.sale_price) if price_right(request,"sale_price") else "",export_code(barcode_of(o))]
            append(["BASE",p.reference,"","","",*fields(p)])
            for v in active:
                append(["MODIFIER",p.reference,v.pk,v.name,decimal_text(v.factor),*fields(v)])
    notes=wb.create_sheet("Instructions")
    notes.column_dimensions["A"].width=120
    for line in [
        "AJOUTER : référence existante, identifiant vide, nom et coefficient obligatoires.",
        "MODIFIER : conserver référence et ID du conditionnement ; prix/code-barres modifiables, nom/coefficient inchangés.",
        "BASE : prix et code-barres de l’unité de base ; colonnes ID, conditionnement et coefficient vides.",
        "Cellule de prix/code-barres vide = conserver. EFFACER = supprimer la valeur. 0 = prix explicite.",
        "Les prix sont en FCFA entiers. Les codes-barres doivent être uniques ; conserver les zéros initiaux. Pas de formules.",
        "Pour un code-barres littéral EFFACER ou commençant par une barre oblique inverse, préfixez-le par une barre oblique inverse.",
        "Supprimez les lignes non concernées. Aucune suppression ou réactivation implicite, aucun stock créé.",
        "10 000 lignes maximum. Vérifier l’aperçu avant validation. Les droits de prix restent applicables."
    ]:
        notes.append([line])
    buf=io.BytesIO();wb.save(buf)
    response=HttpResponse(buf.getvalue(),content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    response["Content-Disposition"]='attachment; filename="emostock_maintenance_catalogue.xlsx"'
    return response

@require_POST
def excel(request):
    if not can_edit(request) or not allowed(request,"products.import"):
        return forbidden()
    file=request.FILES.get("file")
    if not file or not file.name.lower().endswith(".xlsx") or file.size>5*1024*1024:
        return error("Fichier .xlsx de 5 Mo maximum requis.")
    wb=None
    try:
        with zipfile.ZipFile(file) as z:
            if len(z.infolist())>100 or sum(i.file_size for i in z.infolist())>25*1024*1024:
                fail("Fichier Excel trop volumineux.")
        file.seek(0)
        wb=load_workbook(file,read_only=True,data_only=False,keep_links=False)
        if "Maintenance" not in wb.sheetnames:
            fail("Feuille Maintenance manquante. Téléchargez le modèle.")
        rows=[]
        # Preserve physical row indices, even when Excel has blank rows.
        for line,c in excel_rows(wb["Maintenance"],HEADERS,MAX_ROWS):
            rows.append({"operation":OPERATIONS.get(c[0].upper(),""),"reference":c[1],"pack_id":c[2],"name":c[3],
                         "factor":c[4],"purchase_price":c[5],"sale_price":c[6],"barcode":c[7],"_line":line})
        return process(request,rows,request.POST.get("action"),request.POST.get("token"))
    except ValidationError as exc:
        return validation_error(exc)
    except (zipfile.BadZipFile,InvalidFileException,ValueError,KeyError,OSError,TypeError,ParseError,DefusedXmlException,IndexError):
        return error("Fichier Excel invalide.")
    finally:
        if wb:
            wb.close()
