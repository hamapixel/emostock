import re
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.contrib.sessions.models import Session
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST, require_http_methods
from .models import EmployeeProfile, AuditEvent, Warehouse
from .permissions import CATALOG, ROLE_DEFAULTS, ALL_PERMISSIONS
from .views import body, error

User = get_user_model()
ROLES = dict(EmployeeProfile.Role.choices)

def owner_only(request):
    return request.user.is_authenticated and request.user.is_active and request.user.is_superuser

def revoke_sessions(user):
    # DB-backed Django sessions; revoke pending enrolments as well as authenticated sessions.
    for session in Session.objects.all().iterator():
        value = session.get_decoded()
        if str(value.get("_auth_user_id")) == str(user.pk) or str(value.get("pending_auth", {}).get("uid")) == str(user.pk):
            session.delete()

def serialize(profile):
    u=profile.user
    return {"id": u.pk, "username": u.username, "first_name": u.first_name,
            "last_name": u.last_name, "name": u.get_full_name() or u.username, "phone": profile.phone,
            "role": profile.role, "role_label": profile.get_role_display(), "permissions": sorted(set(profile.permissions)&ALL_PERMISSIONS),
            "all_warehouses":profile.all_warehouses,"warehouse_ids":list(profile.warehouses.values_list("id",flat=True)),
            "active": u.is_active, "must_change_password": profile.must_change_password,
            "created_at": u.date_joined.isoformat(), "last_login": u.last_login.isoformat() if u.last_login else None}

def page_args(request):
    try:
        page=max(1,int(request.GET.get("page","1")))
        size=int(request.GET.get("page_size","10"))
        if size not in (10,20,50):size=10
        return min(page,1000000),size
    except ValueError:
        return 1,10

def paginate(query, request):
    page,size=page_args(request)
    total=query.count()
    last=max(1,(total+size-1)//size)
    page=min(page,last)
    return query[(page-1)*size:page*size],{"page":page,"page_size":size,"total":total,"pages":last}

def profile_query():
    return EmployeeProfile.objects.select_related("user").filter(user__is_superuser=False)

def audit(request, action, user, details=None):
    AuditEvent.objects.create(actor=request.user, action=action, subject=user, details=details or {})

def validate_fields(data, user=None):
    fields={}
    for key,max_len in [("username",150),("first_name",150),("last_name",150),("phone",30)]:
        val=data.get(key,"")
        if not isinstance(val,str) or len(val.strip())>max_len:
            raise ValidationError(f"Champ {key} incorrect.")
        fields[key]=val.strip()
    fields["username"]=fields["username"].lower()
    if not re.fullmatch(r"[a-z0-9_.@+-]{3,150}",fields["username"]):
        raise ValidationError("Identifiant : 3 caractères minimum, lettres, chiffres, . _ @ + -.")
    if not fields["first_name"]:
        raise ValidationError("Le prénom est obligatoire.")
    same=User.objects.filter(username__iexact=fields["username"])
    if user: same=same.exclude(pk=user.pk)
    if same.exists():
        raise ValidationError("Cet identifiant existe déjà.")
    role=data.get("role")
    rights=data.get("permissions")
    if not isinstance(role,str) or role not in ROLES:
        raise ValidationError("Rôle incorrect.")
    if not isinstance(rights,list) or any(not isinstance(x,str) or x not in ALL_PERMISSIONS for x in rights):
        raise ValidationError("Permissions incorrectes.")
    fields.update(role=role,permissions=sorted(set(rights)))
    return fields

def warehouse_fields(data, profile=None):
    unrestricted=data.get("all_warehouses",profile.all_warehouses if profile else True)
    ids=data.get("warehouse_ids",list(profile.warehouses.values_list("id",flat=True)) if profile else [])
    if not isinstance(unrestricted,bool) or not isinstance(ids,list) or any(type(i) is not int or i<1 for i in ids):
        raise ValidationError("Accès aux dépôts invalide.")
    if Warehouse.objects.filter(pk__in=ids).count()!=len(set(ids)) or (not unrestricted and not ids):
        raise ValidationError("Sélectionnez au moins un dépôt valide.")
    return unrestricted,ids

def validation_response(exc):
    return error(" ".join(exc.messages))

@require_GET
def employee_options(request):
    if not owner_only(request): return error("Accès réservé au propriétaire.",403)
    return JsonResponse({"roles":[{"key":k,"label":v,"defaults":ROLE_DEFAULTS[k]} for k,v in ROLES.items()],
                         "warehouses":[{"id":w.pk,"name":w.name,"active":w.active} for w in Warehouse.objects.all()],
                         "groups":[{"label":label,"permissions":[{"key":k,"label":v} for k,v in items]} for label,items in CATALOG]})

@require_http_methods(["GET","POST"])
def employees_list(request):
    if not owner_only(request):return error("Accès réservé au propriétaire.",403)
    if request.method=="GET":
        q=profile_query()
        stats={"total":q.count(),"active":q.filter(user__is_active=True).count(),"inactive":q.filter(user__is_active=False).count()}
        search=request.GET.get("q","").strip()[:150]
        role=request.GET.get("role","")
        active=request.GET.get("active","")
        if search:q=q.filter(Q(user__username__icontains=search)|Q(user__first_name__icontains=search)|Q(user__last_name__icontains=search)|Q(phone__icontains=search))
        if role in ROLES:q=q.filter(role=role)
        if active in ("true","false"):q=q.filter(user__is_active=active=="true")
        rows,meta=paginate(q.order_by("-user__date_joined","user__username"),request)
        return JsonResponse({"items":[serialize(p) for p in rows],"stats":stats,**meta})
    data=body(request)
    try:
        fields=validate_fields(data)
        unrestricted,ids=warehouse_fields(data)
        password=data.get("password")
        if not isinstance(password,str) or len(password)>512:raise ValidationError("Mot de passe invalide.")
        u=User(username=fields["username"],first_name=fields["first_name"],last_name=fields["last_name"])
        validate_password(password,u)
        with transaction.atomic():
            u.set_password(password)
            u.save()
            p=EmployeeProfile.objects.create(user=u,role=fields["role"],phone=fields["phone"],permissions=fields["permissions"],all_warehouses=unrestricted)
            p.warehouses.set(ids)
            audit(request,"employee.created",u,{"role":p.role})
    except ValidationError as exc:return validation_response(exc)
    except IntegrityError:return error("Cet identifiant existe déjà.",409)
    return JsonResponse({"employee":serialize(p)},status=201)

@require_http_methods(["GET","POST"])
def employee_detail(request, user_id):
    if not owner_only(request):return error("Accès réservé au propriétaire.",403)
    if request.method=="GET":
        p=profile_query().filter(user_id=user_id).first()
        if not p:return error("Employé introuvable.",404)
        q=AuditEvent.objects.filter(Q(actor_id=user_id)|Q(subject_id=user_id)).select_related("actor").order_by("-created_at","-id")
        rows,meta=paginate(q,request)
        events=[{"id":e.pk,"action":e.action,"actor":e.actor.get_full_name() or e.actor.username if e.actor else "Système","date":e.created_at.isoformat(),"details":e.details} for e in rows]
        return JsonResponse({"employee":serialize(p),"events":events,**meta})
    data=body(request)
    try:
        with transaction.atomic():
            p=profile_query().select_for_update().filter(user_id=user_id).first()
            if not p:return error("Employé introuvable.",404)
            u=p.user
            fields=validate_fields(data,u)
            unrestricted,ids=warehouse_fields(data,p)
            before={"role":p.role,"permissions":p.permissions,"username":u.username}
            for key in ("username","first_name","last_name"):setattr(u,key,fields[key])
            u.save(update_fields=["username","first_name","last_name"])
            p.role,p.phone,p.permissions=fields["role"],fields["phone"],fields["permissions"]
            p.all_warehouses=unrestricted
            p.save()
            p.warehouses.set(ids)
            revoke_sessions(u)
            audit(request,"employee.updated",u,{"before":before,"after":{"role":p.role,"permissions":p.permissions,"username":u.username}})
    except ValidationError as exc:return validation_response(exc)
    except IntegrityError:return error("Cet identifiant existe déjà.",409)
    return JsonResponse({"employee":serialize(p)})

@require_POST
def employee_status(request,user_id):
    if not owner_only(request):return error("Accès réservé au propriétaire.",403)
    active=body(request).get("active")
    if not isinstance(active,bool):return error("Statut incorrect.")
    with transaction.atomic():
        p=profile_query().select_for_update().filter(user_id=user_id).first()
        if not p:return error("Employé introuvable.",404)
        u=p.user
        if u.is_active!=active:
            u.is_active=active
            u.save(update_fields=["is_active"])
            revoke_sessions(u)
            audit(request,"employee.activated" if active else "employee.disabled",u)
    return JsonResponse({"employee":serialize(p)})

@require_POST
def employee_reset(request,user_id):
    if not owner_only(request):return error("Accès réservé au propriétaire.",403)
    password=body(request).get("password")
    if not isinstance(password,str) or len(password)>512:return error("Mot de passe invalide.")
    try:
        with transaction.atomic():
            p=profile_query().select_for_update().filter(user_id=user_id).first()
            if not p:return error("Employé introuvable.",404)
            u=p.user
            validate_password(password,u)
            u.set_password(password)
            u.save(update_fields=["password"])
            p.must_change_password=True
            p.save(update_fields=["must_change_password","updated_at"])
            revoke_sessions(u)
            audit(request,"employee.password_reset",u)
    except ValidationError as exc:return validation_response(exc)
    return JsonResponse({"employee":serialize(p)})
