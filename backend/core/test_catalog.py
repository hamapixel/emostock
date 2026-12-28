from decimal import Decimal
import io
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client,TestCase,override_settings
from openpyxl import Workbook,load_workbook
from .models import Category,Unit,Product,Packaging,CatalogBarcode,EmployeeProfile
from .catalog import PRODUCT_HEADERS,PACK_HEADERS,LEGACY_PACK_HEADERS
from .conversions import display_quantity

@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class CatalogTests(TestCase):
    def setUp(self):
        self.owner=get_user_model().objects.create_superuser("owner",password="Secure-123!")
        self.client=Client(enforce_csrf_checks=True);self.client.force_login(self.owner);self.client.get("/api/bootstrap/")
        self.cat=Category.objects.get(name="Général");self.unit=Unit.objects.get(code="PCS")
    def post(self,path,data,c=None,multipart=False):
        c=c or self.client
        headers={"HTTP_X_CSRFTOKEN":c.cookies["csrftoken"].value}
        if multipart:return c.post(path,data,**headers)
        return c.post(path,data,content_type="application/json",**headers)
    def payload(self,name="Interrupteur",ref="INT-1",code="000123"):
        return {"name":name,"reference":ref,"category_id":self.cat.pk,"unit_id":self.unit.pk,"description":"","barcode":code,
                "purchase_price":"400","sale_price":"500","low_stock_threshold":"10","packagings":[
                    {"name":"Carton","factor":"100","sale_price":"50000","barcode":"CARTON-"+ref,"active":True},
                    {"name":"PQ","factor":"12","sale_price":"6000","barcode":"PQ-"+ref,"active":True}]}
    def create(self,data=None):
        r=self.post("/api/catalog/products/",data or self.payload())
        self.assertEqual(r.status_code,201,r.content)
        return r.json()["product"]
    def employee(self,rights):
        u=get_user_model().objects.create_user("warehouse",password="Secure-123!")
        EmployeeProfile.objects.create(user=u,role="warehouse",permissions=rights)
        c=Client(enforce_csrf_checks=True);c.force_login(u);c.get("/api/bootstrap/")
        return c
    def test_packaging_label_is_freely_entered_and_preserved(self):
        data=self.payload()
        data["packagings"][0]["name"]="  Fardeau spécial 24  "
        data["packagings"][1]["name"]="Emballage de la boutique"
        product=self.create(data)
        labels={pack["name"] for pack in product["packagings"]}
        self.assertEqual(labels,{"Fardeau spécial 24","Emballage de la boutique"})
        self.assertEqual(set(Packaging.objects.filter(product_id=product["id"]).values_list("name",flat=True)),labels)

    def test_typed_suggestions_include_new_active_units_and_packaging_labels(self):
        url="/api/catalog/packaging-labels/"
        self.assertEqual(self.client.get(url).json()["items"],[])
        self.assertEqual(self.client.get(url,{"q":"Fardeau"}).json()["items"],[])
        created=self.post("/api/catalog/units/",{"code":"FD","name":"Fardeau","allows_decimal":False})
        self.assertEqual(created.status_code,201,created.content)
        self.assertEqual(self.client.get(url,{"q":"far"}).json()["items"],["Fardeau"])
        self.assertEqual(self.client.get(url,{"q":"FD"}).json()["items"],["FD"])
        data=self.payload()
        data["packagings"][0]["name"]="Fardeau de 24"
        product=self.create(data)
        self.assertEqual(self.client.get(url,{"q":"far"}).json()["items"],["Fardeau","Fardeau de 24"])
        Unit.objects.filter(code="FD").update(active=False)
        self.assertEqual(self.client.get(url,{"q":"far"}).json()["items"],["Fardeau de 24"])
        Packaging.objects.filter(product_id=product["id"],name="Fardeau de 24").update(active=False)
        self.assertEqual(self.client.get(url,{"q":"far"}).json()["items"],[])
        for i in range(8):
            Unit.objects.create(code=f"UNIT{i}",name=f"Unité test {i}")
        self.assertEqual(len(self.client.get(url,{"q":"Unité test"}).json()["items"]),5)
        self.assertEqual(self.client.get(url,{"q":"x"*61}).json()["items"],[])
        self.assertEqual(self.employee([]).get(url,{"q":"unit"}).status_code,403)

    def test_seed_units_create_search_details(self):
        self.assertEqual(set(Unit.objects.values_list("code",flat=True)),{"PCS","KG","M","L","G","M²"})
        self.assertFalse(self.unit.allows_decimal)
        p=self.create()
        self.assertEqual(len(p["packagings"]),2);self.assertEqual(p["purchase_price"],"400")
        self.assertEqual(p["barcode"],"000123")
        r=self.client.get("/api/catalog/products/?q=CARTON-INT-1").json()
        self.assertEqual(r["total"],1);self.assertEqual(r["items"][0]["id"],p["id"])
        self.assertEqual(r["items"][0]["packaging_count"],2)
        self.assertEqual(self.client.get(f"/api/catalog/products/{p['id']}/").json()["product"]["name"],"Interrupteur")
    def test_pack_purchase_price_explicit_fallback_zero_and_update(self):
        d=self.payload();d["packagings"][0]["purchase_price"]="35000"
        p=self.create(d);carton,pq=p["packagings"]
        self.assertEqual((carton["purchase_price"],carton["suggested_purchase_price"]),("35000","35000"))
        self.assertEqual((pq["purchase_price"],pq["suggested_purchase_price"]),(None,"4800"))
        d=dict(p);d["packagings"]=[{**carton,"purchase_price":"0"},pq]
        r=self.post(f"/api/catalog/products/{p['id']}/",d)
        self.assertEqual(r.status_code,200,r.content)
        self.assertEqual(r.json()["product"]["packagings"][0]["suggested_purchase_price"],"0")
        # Explicit clearing resumes dynamic conversion, not a persisted guessed value.
        d["packagings"][0]["purchase_price"]=""
        d["purchase_price"]="300"
        r=self.post(f"/api/catalog/products/{p['id']}/",d)
        self.assertEqual(r.status_code,200,r.content)
        k=r.json()["product"]["packagings"][0]
        self.assertEqual((k["id"],k["purchase_price"],k["suggested_purchase_price"]),(carton["id"],None,"30000"))
        self.assertEqual(Packaging.objects.filter(product_id=p["id"]).count(),2)

    def test_pack_purchase_price_validation_and_permissions(self):
        for bad in ["-1","1.5","100000000000000",True]:
            d=self.payload();d["packagings"][0]["purchase_price"]=bad
            self.assertEqual(self.post("/api/catalog/products/",d).status_code,400)
        d=self.payload();d["packagings"][0]["purchase_price"]="30000"
        p=self.create(d);pk=p["packagings"][0]["id"]
        c=self.employee(["products.view","products.edit","products.create"])
        visible=c.get(f"/api/catalog/products/{p['id']}/").json()["product"]
        self.assertNotIn("purchase_price",visible)
        for pack in visible["packagings"]:
            self.assertNotIn("purchase_price",pack)
            self.assertNotIn("suggested_purchase_price",pack)
        visible.pop("sale_price")
        for pack in visible["packagings"]:pack.pop("sale_price")
        visible["packagings"][0]["purchase_price"]="1"
        self.assertEqual(self.post(f"/api/catalog/products/{p['id']}/",visible,c).status_code,400)
        visible["packagings"][0]["purchase_price"]=None
        self.assertEqual(self.post(f"/api/catalog/products/{p['id']}/",visible,c).status_code,200)
        self.assertEqual(Packaging.objects.get(pk=pk).purchase_price,30000)
        new=self.payload("Prise","P-2","002");new.pop("purchase_price");new.pop("sale_price")
        for pack in new["packagings"]:pack.pop("sale_price")
        new["packagings"][0]["purchase_price"]="20"
        self.assertEqual(self.post("/api/catalog/products/",new,c).status_code,400)

    def test_pack_purchase_price_fractional_unit_and_overflow_fallback(self):
        d=self.payload();d["unit_id"]=Unit.objects.get(code="KG").pk
        d["purchase_price"]="50";d["packagings"][0]["factor"]="0.29"
        p=self.create(d)
        carton=next(k for k in p["packagings"] if k["name"]=="Carton")
        self.assertEqual(carton["suggested_purchase_price"],"15")
        d=dict(p);d["purchase_price"]="99999999999999"
        d["packagings"]=p["packagings"]
        r=self.post(f"/api/catalog/products/{p['id']}/",d)
        self.assertEqual(r.status_code,200,r.content)
        pq=next(k for k in r.json()["product"]["packagings"] if k["name"]=="PQ")
        self.assertIsNone(pq["suggested_purchase_price"])

    def test_cross_barcode_unique_and_name_reference_unique(self):
        self.create()
        d=self.payload("Prise","PRISE-1","CARTON-INT-1")
        self.assertEqual(self.post("/api/catalog/products/",d).status_code,400)
        d=self.payload("interrupteur","PRISE-1","NEW")
        self.assertEqual(self.post("/api/catalog/products/",d).status_code,400)
        d=self.payload("Autre","int-1","NEW")
        self.assertEqual(self.post("/api/catalog/products/",d).status_code,400)
        self.assertEqual(Product.objects.count(),1)
    def test_integer_fraction_price_and_duplicate_pack_validation(self):
        d=self.payload();d["packagings"][0]["factor"]="12.5"
        self.assertEqual(self.post("/api/catalog/products/",d).status_code,400)
        d=self.payload();d["sale_price"]="12.5"
        self.assertEqual(self.post("/api/catalog/products/",d).status_code,400)
        d=self.payload();d["packagings"][1]["name"]="carton"
        self.assertEqual(self.post("/api/catalog/products/",d).status_code,400)
        d=self.payload();d["unit_id"]=Unit.objects.get(code="KG").pk;d["packagings"][0]["factor"]="0.5"
        self.create(d)
        self.assertTrue(Packaging.objects.filter(factor=Decimal("0.5")).exists())
    def test_edit_preserves_ids_archives_omitted_pack_and_reserves_barcode(self):
        p=self.create()
        pack=p["packagings"][0]
        d=dict(p);d["name"]="Interrupteur nouveau";d["packagings"]=[{**pack,"sale_price":"49000"}]
        r=self.post(f"/api/catalog/products/{p['id']}/",d)
        self.assertEqual(r.status_code,200,r.content)
        self.assertEqual(Packaging.objects.count(),2)
        self.assertTrue(Packaging.objects.filter(pk=pack["id"],sale_price=49000).exists())
        self.assertEqual(Packaging.objects.filter(product_id=p["id"],active=False).count(),1)
        self.assertTrue(CatalogBarcode.objects.filter(code="PQ-INT-1").exists())
        d["unit_id"]=Unit.objects.get(code="KG").pk
        self.assertEqual(self.post(f"/api/catalog/products/{p['id']}/",d).status_code,400)
    def test_replace_pack_definition_preserves_history_and_transfers_barcode(self):
        p=self.create()
        old,pq=p["packagings"]
        endpoint=f"/api/catalog/products/{p['id']}/"
        form={**p,"expected_updated_at":p["updated_at"],"packagings":[{**old,"factor":"120","replace_definition":True},pq]}
        r=self.post(endpoint,form)
        self.assertEqual(r.status_code,200,r.content)
        result=r.json()["product"]
        new=next(k for k in result["packagings"] if k["name"]=="Carton" and k["active"])
        self.assertNotEqual(new["id"],old["id"])
        self.assertEqual(new["factor"],"120")
        self.assertTrue(Packaging.objects.filter(pk=old["id"],factor=100,active=False,name="Carton").exists())
        self.assertEqual(CatalogBarcode.objects.get(code=old["barcode"]).packaging_id,new["id"])
        self.assertEqual(Packaging.objects.filter(product_id=p["id"]).count(),3)
        # A stale editor cannot create another version.
        self.assertEqual(self.post(endpoint,form).status_code,409)
        # Existing prices alone do not create versions and preserve the active ID.
        result["packagings"]=[{**x,"sale_price":"61000"} if x["id"]==new["id"] else x for x in result["packagings"]]
        self.assertEqual(self.post(endpoint,result).status_code,200)
        self.assertEqual(Packaging.objects.filter(product_id=p["id"]).count(),3)
        self.assertTrue(Packaging.objects.filter(pk=new["id"],sale_price=61000).exists())

    def test_archived_label_can_be_reused_but_two_active_names_cannot(self):
        p=self.create()
        old,pq=p["packagings"]
        endpoint=f"/api/catalog/products/{p['id']}/"
        new={"name":"carton","factor":"12","active":True,"barcode":"NEW-CARTON"}
        # Same exact name from the screenshot, archived + new active.
        form={**p,"packagings":[{**old,"active":False},pq,new]}
        r=self.post(endpoint,form);self.assertEqual(r.status_code,200,r.content)
        result=r.json()["product"]
        self.assertEqual(Packaging.objects.filter(product_id=p["id"],name__iexact="Carton",active=True).count(),1)
        result["packagings"]=[{**k,"active":True} if k["id"]==old["id"] else k for k in result["packagings"]]
        self.assertEqual(self.post(endpoint,result).status_code,400)
        self.assertFalse(Packaging.objects.get(pk=old["id"]).active)

    def test_access_masks_cost_and_prevents_price_write(self):
        p=self.create();c=self.employee(["products.view","products.create"])
        self.assertNotIn("purchase_price",c.get(f"/api/catalog/products/{p['id']}/").json()["product"])
        d=self.payload("Prise","P-2","009");self.assertEqual(self.post("/api/catalog/products/",d,c).status_code,400)
        d.pop("purchase_price");d.pop("sale_price")
        for pack in d["packagings"]:pack.pop("sale_price")
        r=self.post("/api/catalog/products/",d,c)
        self.assertEqual(r.status_code,201,r.content)
        self.assertIsNone(Product.objects.get(reference="P-2").sale_price)
        self.assertEqual(self.post(f"/api/catalog/products/{p['id']}/status/",{"active":False},c).status_code,403)
        self.assertEqual(self.post("/api/catalog/bulk/",{"source":"excel","action":"preview","rows":[d]},c).status_code,403)
    def test_archive_and_category_unit_permissions(self):
        p=self.create();r=self.post(f"/api/catalog/products/{p['id']}/status/",{"active":False})
        self.assertEqual(r.status_code,200)
        self.assertEqual(self.client.get("/api/catalog/products/").json()["total"],0)
        self.assertEqual(self.client.get("/api/catalog/products/?active=false").json()["total"],1)
        self.assertEqual(self.post("/api/catalog/categories/",{"name":"général"}).status_code,400)
        self.assertEqual(self.post(f"/api/catalog/units/{self.unit.pk}/",{"code":"PCS2","name":"Pièce","allows_decimal":False}).status_code,400)
    def test_bulk_atomic_and_recheck(self):
        a=self.payload();b=self.payload("Prise","PRI-1","000123")
        result=self.post("/api/catalog/bulk/",{"action":"preview","rows":[a,b]}).json()
        self.assertEqual(result["valid"],1);self.assertEqual(Product.objects.count(),0)
        self.assertEqual(self.post("/api/catalog/bulk/",{"action":"commit","rows":[a,b]}).status_code,400)
        self.assertEqual(Product.objects.count(),0)
        b["barcode"]="00124";r=self.post("/api/catalog/bulk/",{"action":"commit","rows":[a,b]})
        self.assertEqual(r.status_code,201,r.content);self.assertEqual(Product.objects.count(),2)
        self.assertEqual(self.post("/api/catalog/bulk/",{"action":"commit","rows":[a,b]}).status_code,400)
        self.assertEqual(Product.objects.count(),2)
    def workbook(self,formula=False,legacy=False):
        wb=Workbook();ws=wb.active;ws.title="Produits";ws.append(PRODUCT_HEADERS)
        ws.append(["XLS-1","Produit importé","Général","PCS","001122","400","=1+1" if formula else "500","2",""])
        ps=wb.create_sheet("Conditionnements");ps.append(LEGACY_PACK_HEADERS if legacy else PACK_HEADERS);ps.append(["XLS-1","Carton","100","50000","CARTON001"] if legacy else ["XLS-1","Carton","100","35000","50000","CARTON001"])
        f=io.BytesIO();wb.save(f);return SimpleUploadedFile("test.xlsx",f.getvalue(),content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    def test_excel_template_preview_commit_and_formula_rejection(self):
        response=self.client.get("/api/catalog/template/")
        self.assertEqual(response.status_code,200)
        wb=load_workbook(io.BytesIO(response.content));self.assertIn("Conditionnements",wb.sheetnames);wb.close()
        r=self.post("/api/catalog/excel-preview/",{"file":self.workbook()},multipart=True)
        self.assertEqual(r.status_code,200,r.content)
        preview=r.json();self.assertEqual(preview["valid"],1)
        self.assertEqual(preview["rows"][0]["barcode"],"001122")
        self.assertEqual(preview["rows"][0]["packagings"][0]["purchase_price"],"35000")
        self.assertEqual(Product.objects.count(),0)
        r=self.post("/api/catalog/bulk/",{"source":"excel","action":"commit","rows":preview["rows"]})
        self.assertEqual(r.status_code,201,r.content)
        self.assertEqual(Packaging.objects.get(name="Carton",product__reference="XLS-1").purchase_price,35000)
        self.assertEqual(self.post("/api/catalog/excel-preview/",{"file":self.workbook(True)},multipart=True).status_code,400)
    def test_legacy_excel_template_remains_compatible(self):
        r=self.post("/api/catalog/excel-preview/",{"file":self.workbook(legacy=True)},multipart=True)
        self.assertEqual(r.status_code,200,r.content)
        preview=r.json();self.assertEqual(preview["valid"],1)
        self.assertEqual(preview["rows"][0]["packagings"][0]["purchase_price"],"")
        self.assertEqual(preview["rows"][0]["packagings"][0]["sale_price"],"50000")
        self.assertEqual(self.post("/api/catalog/bulk/",{"source":"excel","action":"commit","rows":preview["rows"]}).status_code,201)
        self.assertIsNone(Packaging.objects.get(name="Carton",product__reference="XLS-1").purchase_price)
    def test_display_conversion_never_splits(self):
        packs=[("Carton",100),("PQ",12)]
        for q,label,n in [(100,"Carton",1),(200,"Carton",2),(105,"PCS",105),(108,"PCS",108),(24,"PQ",2),(13,"PCS",13)]:
            self.assertEqual(display_quantity(q,"PCS",packs),(label,Decimal(n)))
