"""Owner-only backup metadata, download and asynchronous backup request.
The database dump is executed by the isolated PostgreSQL client sidecar.
Restoration is deliberately a server operation into a new database.
"""
import os
import re
import stat
import time
from datetime import datetime, timezone
from django.conf import settings
from django.http import FileResponse, JsonResponse
from django.views.decorators.http import require_GET, require_POST
from .models import AuditEvent
from .views import error

FILENAME = re.compile(r"^emostock-\d{8}T\d{6}Z\.dump$")
def owner(request):
    return request.user.is_authenticated and request.user.is_active and request.user.is_superuser

def recent_marker(name,seconds):
    try:return time.time()-(settings.BACKUP_CONTROL_DIRECTORY/name).stat().st_mtime<seconds
    except OSError:return False

def ready():return recent_marker("ready",120)

def entries():
    out=[]
    try:
        for p in settings.BACKUP_DIRECTORY.iterdir():
            if not FILENAME.fullmatch(p.name):continue
            st=p.lstat()
            if not stat.S_ISREG(st.st_mode) or st.st_size==0:continue
            out.append({"filename":p.name,"bytes":st.st_size,"created_at":datetime.fromtimestamp(st.st_mtime,timezone.utc).isoformat()})
    except OSError:pass
    return sorted(out,key=lambda x:x["filename"],reverse=True)

@require_GET
def overview(request):
    if not owner(request):return error("Accès réservé au propriétaire.",403)
    control=settings.BACKUP_CONTROL_DIRECTORY
    def exists(name):
        try:return (control/name).is_file()
        except OSError:return False
    running=recent_marker("working",6*3600)
    status=None
    try:
        value=(control/"status").read_text().strip()
        if value in ("ok","error"):status=value
    except OSError:pass
    r=JsonResponse({"items":entries(),"ready":ready() or running,"pending":exists("request") or running,"last_status":status})
    r["Cache-Control"]="no-store"
    return r

@require_POST
def request_backup(request):
    if not owner(request):return error("Accès réservé au propriétaire.",403)
    control=settings.BACKUP_CONTROL_DIRECTORY
    if recent_marker("working",6*3600):return JsonResponse({"pending":True},status=202)
    if not ready():return error("Service de sauvegarde indisponible.",503)
    try:
        # A single fixed marker cannot contain a command or user-controlled path.
        fd=os.open(control/"request",os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        os.close(fd)
    except FileExistsError:return JsonResponse({"pending":True},status=202)
    except OSError:return error("Service de sauvegarde indisponible.",503)
    AuditEvent.objects.create(actor=request.user,action="backup.requested")
    return JsonResponse({"pending":True},status=202)

@require_GET
def download(request,filename):
    if not owner(request):return error("Accès réservé au propriétaire.",403)
    if not FILENAME.fullmatch(filename):return error("Sauvegarde introuvable.",404)
    try:
        # No path traversal, no following symlinks, and only a complete regular dump.
        fd=os.open(settings.BACKUP_DIRECTORY/filename,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        f=os.fdopen(fd,"rb")
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or not st.st_size:
            f.close();return error("Sauvegarde introuvable.",404)
    except OSError:return error("Sauvegarde introuvable.",404)
    AuditEvent.objects.create(actor=request.user,action="backup.downloaded",details={"filename":filename})
    r=FileResponse(f,as_attachment=True,filename=filename,content_type="application/octet-stream")
    r["Cache-Control"]="private, no-store"
    return r
