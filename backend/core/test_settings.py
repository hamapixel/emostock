import io
import tempfile
from pathlib import Path
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image
from .models import Branding, AuditEvent, EmployeeProfile

def png():
    f=io.BytesIO()
    Image.new("RGB",(600,150),"white").save(f,format="PNG")
    return SimpleUploadedFile("header.png",f.getvalue(),content_type="image/png")

class SettingsTests(TestCase):
    def setUp(self):
        self.owner=get_user_model().objects.create_superuser("owner",password="strong-password-2026")
        self.employee=get_user_model().objects.create_user("employee")
        EmployeeProfile.objects.create(user=self.employee,role="admin",permissions=[])
        self.client.force_login(self.owner)
        self.payload={"app_name":"EMOSTOCK","company_name":"Ma boutique","phone":"555","address":"Bamako"}
    def test_document_branding_and_default_format(self):
        self.assertEqual(self.client.get("/api/bootstrap/").json()["branding"]["document_format"],"A4")
        r=self.client.post("/api/branding/",{**self.payload,"document_header":png(),"document_format":"A5","document_font":"large","document_footer":"Merci","company_tax_id":"123","company_registration":"RCCM 5"})
        self.assertEqual(r.status_code,200)
        data=r.json()["branding"]
        self.assertEqual(data["document_format"],"A5")
        self.assertEqual(data["document_font"],"large")
        self.assertEqual(data["document_footer"],"Merci")
        response=self.client.get(data["document_header_url"])
        self.assertEqual(response.status_code,200)
        self.assertEqual(response["Content-Type"],"image/png")
        self.assertIn("no-store",response["Cache-Control"])
        r=self.client.post("/api/branding/",self.payload)
        self.assertEqual(r.json()["branding"]["document_format"],"A5")
        self.assertTrue(Branding.objects.get().document_header)
        self.assertEqual(self.client.post("/api/branding/",{**self.payload,"remove_document_header":"1"}).status_code,200)
        self.assertEqual(self.client.get("/api/document-header/").status_code,404)
    def test_document_invalid_inputs_atomic(self):
        self.assertEqual(self.client.post("/api/branding/",{**self.payload,"document_format":"A3"}).status_code,400)
        self.assertEqual(self.client.post("/api/branding/",{**self.payload,"document_font":"tiny"}).status_code,400)
        self.assertEqual(self.client.post("/api/branding/",{**self.payload,"document_footer":"X"*361}).status_code,400)
        self.assertEqual(self.client.post("/api/branding/",{**self.payload,"document_header":SimpleUploadedFile("fake.png",b"invalid",content_type="image/png")}).status_code,400)
        self.assertFalse(Branding.objects.exists())
    def test_document_privacy_and_manifest_uses_app_name(self):
        self.client.post("/api/branding/",{**self.payload,"app_name":"BOUTIQUE TEST","document_header":png(),"company_tax_id":"PRIVATE"})
        self.client.force_login(self.employee)
        self.assertEqual(self.client.get("/api/document-header/").status_code,200)
        self.assertEqual(self.client.post("/api/branding/",self.payload).status_code,403)
        self.client.logout()
        self.assertEqual(self.client.get("/api/document-header/").status_code,403)
        self.assertNotIn("company_tax_id",self.client.get("/api/bootstrap/").json()["branding"])
        r=self.client.get("/api/manifest/")
        self.assertEqual(r.json()["name"],"BOUTIQUE TEST")
        self.assertNotIn("PRIVATE",r.content.decode())

class BackupTests(TestCase):
    def setUp(self):
        self.owner=get_user_model().objects.create_superuser("owner",password="strong-password-2026")
        self.employee=get_user_model().objects.create_user("employee")
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.directory=self.root/"dumps";self.control=self.root/"control"
        self.directory.mkdir();self.control.mkdir()
        self.settings=override_settings(BACKUP_DIRECTORY=self.directory,BACKUP_CONTROL_DIRECTORY=self.control)
        self.settings.enable();self.addCleanup(self.settings.disable)
        self.client.force_login(self.owner)
        self.filename="emostock-20261225T150000Z.dump"
    def test_only_complete_dumps_listed_and_downloaded(self):
        (self.directory/self.filename).write_bytes(b"PGDMP-example")
        (self.directory/".incomplete.tmp").write_bytes(b"partial")
        (self.directory/"emostock-20261224T150000Z.dump").touch()
        (self.directory/"emostock-20261223T150000Z.dump").symlink_to(self.directory/self.filename)
        r=self.client.get("/api/backups/")
        self.assertEqual([i["filename"] for i in r.json()["items"]],[self.filename])
        r=self.client.get("/api/backups/"+self.filename+"/download/")
        self.assertEqual(b"".join(r.streaming_content),b"PGDMP-example")
        self.assertIn("attachment",r["Content-Disposition"]);self.assertIn("no-store",r["Cache-Control"])
        self.assertTrue(AuditEvent.objects.filter(action="backup.downloaded").exists())
        self.assertEqual(self.client.get("/api/backups/emostock-20261223T150000Z.dump/download/").status_code,404)
        self.assertEqual(self.client.get("/api/backups/.env/download/").status_code,404)
    def test_backup_requests_idempotent_and_owner_only(self):
        self.assertEqual(self.client.post("/api/backups/request/").status_code,503)
        (self.control/"ready").touch()
        self.assertEqual(self.client.post("/api/backups/request/").status_code,202)
        self.assertTrue((self.control/"request").is_file())
        self.assertEqual(self.client.post("/api/backups/request/").status_code,202)
        self.assertEqual(AuditEvent.objects.filter(action="backup.requested").count(),1)
        self.assertTrue(self.client.get("/api/backups/").json()["pending"])
        self.client.force_login(self.employee)
        for path in ("/api/backups/","/api/backups/"+self.filename+"/download/"):
            self.assertEqual(self.client.get(path).status_code,403)
        self.assertEqual(self.client.post("/api/backups/request/").status_code,403)
