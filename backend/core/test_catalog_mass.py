import io
import uuid
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import Client, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook, load_workbook
from .catalog_mass import HEADERS
from .models import (AuditEvent, Category, Unit, Product, Packaging, CatalogBarcode,
                     StockBalance, StockLedger, PurchaseDocument, Supplier, Warehouse, EmployeeProfile)

@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class CatalogMaintenanceTests(TestCase):
    def setUp(self):
        self.owner=get_user_model().objects.create_superuser("owner",password="Password-123!")
        self.client.force_login(self.owner)
        self.category=Category.objects.get(name="Général")
        self.unit=Unit.objects.get(code="PCS")
        self.p=self.product("AGA")
        self.p2=self.product("LED")
        self.pack=Packaging.objects.create(product=self.p,name="Paquet",factor=12,purchase_price=3000,sale_price=4000)
        CatalogBarcode.objects.create(packaging=self.pack,code="000012")

    def product(self,ref):
        return Product.objects.create(reference=ref,name=ref,category=self.category,unit=self.unit,purchase_price=300,sale_price=500)
    def group(self,rows,action="preview",token=None,client=None):
        return (client or self.client).post("/api/catalog/maintenance/group/",{"action":action,"rows":rows,"token":token},content_type="application/json")
    def row(self,p=None,**kwargs):
        return {"operation":"add","reference":(p or self.p).reference,"name":"Carton","factor":"120",**kwargs}
    def excel_file(self,rows):
        wb=Workbook(write_only=True)
        sheet=wb.create_sheet("Maintenance");sheet.append(HEADERS)
        for r in rows:sheet.append(r)
        b=io.BytesIO();wb.save(b)
        return b.getvalue()
    def excel(self,contents,action="preview",token="",client=None):
        return (client or self.client).post("/api/catalog/maintenance/excel/",{"action":action,"token":token or "",
            "file":SimpleUploadedFile("maintenance.xlsx",contents,content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    def commit_excel(self,rows):
        file=self.excel_file(rows)
        r=self.excel(file)
        self.assertEqual(r.status_code,200,r.content)
        self.assertTrue(r.json()["token"],r.json())
        return self.excel(file,"commit",r.json()["token"])
    def employee(self,rights):
        u=get_user_model().objects.create_user(f"worker{get_user_model().objects.count()}",password="Password-123!")
        EmployeeProfile.objects.create(user=u,role="warehouse",permissions=rights)
        c=Client();c.force_login(u);return c

    def test_add_group_preserve_existing_and_stock(self):
        rows=[self.row(purchase_price="31000",sale_price="35000"),self.row(self.p2)]
        preview=self.group(rows).json()
        self.assertEqual(preview["stats"],{"create":2})
        self.assertEqual(Packaging.objects.count(),1)
        result=self.group(rows,"commit",preview["token"])
        self.assertEqual(result.status_code,200,result.content)
        self.assertEqual(result.json()["created"],2)
        self.pack.refresh_from_db();self.assertTrue(self.pack.active)
        self.assertEqual(self.pack.purchase_price,3000)
        self.assertTrue(CatalogBarcode.objects.filter(packaging=self.pack,code="000012").exists())
        carton=Packaging.objects.get(product=self.p,name="Carton")
        self.assertEqual((carton.factor,carton.purchase_price,carton.sale_price),(120,31000,35000))
        self.assertIsNone(Packaging.objects.get(product=self.p2,name="Carton").purchase_price)
        self.assertFalse(StockBalance.objects.exists());self.assertFalse(StockLedger.objects.exists())
        self.assertEqual(AuditEvent.objects.get(action="catalog.maintenance").details["count"],2)
        self.assertEqual(self.group(rows,"commit",preview["token"]).status_code,409)
        self.assertEqual(Packaging.objects.count(),3)

    def test_duplicate_errors_and_stale_preview_atomic(self):
        rows=[self.row(barcode="000012"),self.row(self.p2)]
        preview=self.group(rows).json()
        self.assertIsNone(preview["token"]);self.assertEqual(preview["stats"]["error"],1)
        self.assertEqual(self.group(rows,"commit","fake").status_code,409)
        self.assertEqual(Packaging.objects.count(),1)
        rows=[self.row(),self.row(self.p2)]
        token=self.group(rows).json()["token"]
        Product.objects.filter(pk=self.p2.pk).update(purchase_price=333)
        self.assertEqual(self.group(rows,"commit",token).status_code,409)
        self.assertEqual(Packaging.objects.count(),1)
        dup=self.group([self.row(),self.row()]).json()
        self.assertIsNone(dup["token"])
        self.assertEqual(self.group([self.row(factor="12.5")]).json()["stats"]["error"],1)
        self.assertEqual(self.group([self.row(name="paquet")]).json()["stats"]["error"],1)

    def test_group_can_skip_existing_without_overwriting_and_add_missing(self):
        rows=[self.row(name="Paquet",factor="24",skip_existing=True,sale_price="5000"),
              self.row(self.p2,name="Paquet",factor="24",skip_existing=True,sale_price="5000")]
        preview=self.group(rows).json()
        self.assertEqual(preview["stats"],{"unchanged":1,"create":1})
        self.assertIn("Aucun changement",preview["results"][0]["warnings"][0])
        self.assertEqual(self.group(rows,"commit",preview["token"]).status_code,200)
        self.pack.refresh_from_db()
        self.assertEqual((self.pack.factor,self.pack.sale_price),(12,4000))
        self.assertTrue(Packaging.objects.filter(product=self.p2,name="Paquet",factor=24,sale_price=5000).exists())

    def test_group_and_quick_can_add_label_of_archived_pack(self):
        self.pack.active=False;self.pack.save(update_fields=["active"])
        rows=[self.row(name="Paquet",factor="24")]
        token=self.group(rows).json()["token"]
        self.assertTrue(token)
        self.assertEqual(self.group(rows,"commit",token).status_code,200)
        self.assertEqual(Packaging.objects.filter(product=self.p,name="Paquet",active=True).count(),1)
        self.assertEqual(Packaging.objects.get(pk=self.pack.pk).factor,12)
        Packaging.objects.filter(product=self.p,name="Paquet").update(active=False)
        response=self.client.post(f"/api/catalog/products/{self.p.pk}/packaging/",{"name":"Paquet","factor":"30"},content_type="application/json")
        self.assertEqual(response.status_code,201,response.content)
        self.assertEqual(response.json()["packaging"]["factor"],"30")

    def test_excel_update_by_id_no_archival_and_clear(self):
        result=self.commit_excel([["MODIFIER","AGA",str(self.pack.pk),"Paquet","12","EFFACER","4500",""],
                                  ["BASE","LED","","","","0","600","000100"],
                                  ["AJOUTER","AGA","","Carton","120","32000","35000","000120"]])
        self.assertEqual(result.status_code,200,result.content)
        self.assertEqual(result.json(),{"created":1,"updated":2,"unchanged":0})
        self.pack.refresh_from_db();self.p2.refresh_from_db();self.p.refresh_from_db()
        self.assertIsNone(self.pack.purchase_price);self.assertEqual(self.pack.sale_price,4500)
        self.assertTrue(self.pack.active);self.assertEqual(self.p.purchase_price,300)
        self.assertEqual(self.p2.purchase_price,0);self.assertEqual(self.p2.sale_price,600)
        self.assertTrue(CatalogBarcode.objects.filter(product=self.p2,code="000100").exists())
        self.assertTrue(CatalogBarcode.objects.filter(packaging=self.pack,code="000012").exists())
        self.assertEqual(StockBalance.objects.count(),0)
        # Repeat export roundtrip, with no changes.
        export=self.client.get("/api/catalog/maintenance/export/")
        self.assertEqual(export.status_code,200,export.content[:200])
        wb=load_workbook(io.BytesIO(export.content),read_only=True)
        rows=list(wb["Maintenance"].values);wb.close()
        self.assertEqual(list(rows[0]),HEADERS)
        self.assertIn("000012",[r[7] for r in rows])
        preview=self.excel(export.content).json()
        self.assertEqual(preview["stats"],{"unchanged":4},preview)

    def test_excel_reject_factor_wrong_product_duplicate_and_formula(self):
        cases=[
            ["MODIFIER","AGA",str(self.pack.pk),"Paquet","24","","",""],
            ["MODIFIER","LED",str(self.pack.pk),"Paquet","12","","",""],
            ["AJOUTER","AGA","","Paquet","12","","",""],
        ]
        for row in cases:
            r=self.excel(self.excel_file([row]))
            self.assertEqual(r.status_code,200)
            self.assertIsNone(r.json()["token"],r.json())
        r=self.excel(self.excel_file([["BASE","AGA","","","","=1+2","",""]]))
        self.assertEqual(r.status_code,400)
        self.pack.refresh_from_db();self.assertEqual(self.pack.factor,12)

    def test_permissions_and_quick_creation(self):
        viewer=self.employee(["products.view","products.edit","products.import"])
        noedit=self.employee(["products.view","products.import"])
        self.assertEqual(self.group([self.row()],client=noedit).status_code,403)
        self.assertEqual(self.excel(self.excel_file([["BASE","AGA","","","","10","",""]]),client=noedit).status_code,403)
        p=self.group([self.row(purchase_price="1")],client=viewer).json()
        self.assertIsNone(p["token"])
        export=viewer.get("/api/catalog/maintenance/export/")
        wb=load_workbook(io.BytesIO(export.content),read_only=True)
        rows=list(wb["Maintenance"].values);wb.close()
        self.assertTrue(all(not r[5] for r in rows[1:]))
        quick=viewer.post(f"/api/catalog/products/{self.p.pk}/packaging/",{"name":"Carton","factor":"120","barcode":"000120"},content_type="application/json")
        self.assertEqual(quick.status_code,201,quick.content)
        self.assertNotIn("purchase_price",quick.json()["packaging"])
        self.assertTrue(Packaging.objects.filter(product=self.p,name="Carton").exists())
        self.assertEqual(noedit.post(f"/api/catalog/products/{self.p.pk}/packaging/",{"name":"Sac","factor":"10"},content_type="application/json").status_code,403)

    def test_existing_pack_coefficient_and_stale_full_form_protected(self):
        endpoint=f"/api/catalog/products/{self.p.pk}/"
        form=self.client.get(endpoint).json()["product"]
        form["packagings"][0]["factor"]="30"
        r=self.client.post(endpoint,form,content_type="application/json")
        self.assertEqual(r.status_code,400,r.content)
        form["packagings"][0]["factor"]="12"
        form["expected_updated_at"]=form["updated_at"]
        rows=[self.row()]
        token=self.group(rows).json()["token"]
        self.assertEqual(self.group(rows,"commit",token).status_code,200)
        self.assertEqual(self.client.post(endpoint,form,content_type="application/json").status_code,409)
        self.assertTrue(Packaging.objects.filter(product=self.p,name="Carton",active=True).exists())

    def test_exact_barcode_purchase_and_receipt_quantity(self):
        r=self.client.post(f"/api/catalog/products/{self.p.pk}/packaging/",{"name":"Carton","factor":"120","barcode":"000120","purchase_price":"32000"},content_type="application/json")
        pack=r.json()["packaging"]
        found=self.client.get("/api/purchases/products/",{"barcode":"000120"}).json()
        self.assertEqual(found["matched_pack_id"],pack["id"])
        self.assertEqual(found["items"][0]["id"],self.p.pk)
        self.assertEqual(self.client.get("/api/purchases/products/",{"barcode":"120"}).json()["items"],[])
        supplier=Supplier.objects.create(name="Test")
        warehouse=Warehouse.objects.get(name="Dépôt principal")
        path="/api/purchases/documents/"
        post=lambda d:self.client.post(path,d,content_type="application/json")
        order=post({"kind":"order","supplier_id":supplier.pk,"warehouse_id":warehouse.pk,"request_key":str(uuid.uuid4()),"lines":[{"product_id":self.p.pk,"packaging_id":pack["id"],"quantity":"100","unit_price":"32000"}]}).json()["document"]
        self.assertFalse(StockBalance.objects.exists())
        def receive(q):
            return post({"kind":"receipt","order_id":order["id"],"request_key":str(uuid.uuid4()),"lines":[{"order_line_id":order["lines"][0]["id"],"quantity":q}]})
        r=receive("60");self.assertEqual(r.status_code,201,r.content)
        receipt=r.json()["document"]
        self.assertEqual(receive("41").status_code,400) # pending already holds 60
        self.assertEqual(self.client.post(f"/api/purchases/documents/{receipt['id']}/review/",{"action":"validate"},content_type="application/json").status_code,200)
        self.assertEqual(StockBalance.objects.get(product=self.p).quantity,7200)
        self.assertEqual(PurchaseDocument.objects.get(pk=order["id"]).status,"partial")
        self.assertEqual(receive("41").status_code,400)

    def test_group_units_and_price_warning_without_inventing_costs(self):
        self.p2.unit=Unit.objects.get(code="KG");self.p2.save()
        r=self.group([self.row(),self.row(self.p2)]).json()
        self.assertIsNone(r["token"])
        self.assertEqual(r["stats"]["error"],2)
        file=self.excel_file([["BASE","AGA","","","","400","",""],["AJOUTER","AGA","","Carton","120","","35000",""]])
        result=self.excel(file).json()
        self.assertTrue(result["token"])
        self.assertTrue(result["results"][1]["warnings"])
        self.assertFalse(Packaging.objects.filter(name="Carton").exists())

    def test_export_roundtrip_preserves_reserved_literal_barcode(self):
        CatalogBarcode.objects.filter(packaging=self.pack).update(code="EFFACER")
        CatalogBarcode.objects.create(product=self.p,code="\\EXEMPLE")
        export=self.client.get("/api/catalog/maintenance/export/")
        r=self.excel(export.content)
        self.assertEqual(r.status_code,200,r.content[:200])
        self.assertEqual(r.json()["stats"],{"unchanged":3})
        self.assertTrue(CatalogBarcode.objects.filter(packaging=self.pack,code="EFFACER").exists())

    def test_10000_references_and_large_excel_import(self):
        Product.objects.bulk_create([Product(reference=f"P{i:05d}",name=f"Produit {i:05d}",category=self.category,unit=self.unit) for i in range(10000)],batch_size=400)
        r=self.client.get("/api/catalog/products/",{"q":"P09999","page_size":50})
        self.assertEqual(r.json()["total"],1)
        self.assertEqual(r.json()["items"][0]["reference"],"P09999")
        # One real 10,000-row file, tested against the full catalogue.
        file=self.excel_file([["AJOUTER",f"P{i:05d}","","Carton","24","","",""] for i in range(10000)])
        with CaptureQueriesContext(connection) as queries:
            r=self.excel(file)
        self.assertEqual(r.status_code,200,r.content[:300])
        self.assertEqual(r.json()["stats"],{"create":10000})
        self.assertLess(len(queries),250) # batched reads, not one query per row
        token=r.json()["token"]
        r=self.excel(file,"commit",token)
        self.assertEqual(r.status_code,200,r.content[:300])
        self.assertEqual(r.json()["created"],10000)
        self.assertEqual(Packaging.objects.filter(name="Carton").count(),10000)
        self.assertFalse(StockBalance.objects.exists())
        export=self.client.get("/api/catalog/maintenance/export/",{"page":"1"})
        self.assertEqual(export.status_code,200)
        self.assertEqual(self.client.get("/api/catalog/maintenance/export/").status_code,400)
