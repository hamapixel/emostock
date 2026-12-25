"""Self-service account details; scope is always the authenticated account."""
from django.contrib.auth import get_user_model, update_session_auth_hash
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.http import require_http_methods, require_POST
from .models import AuditEvent, EmployeeProfile, OwnerContact, OwnerSecurity
from .security import throttle
from .views import body, error, user_data

User = get_user_model()

def permitted(u):
    return u.is_authenticated and u.is_active and (u.is_superuser or EmployeeProfile.objects.filter(user=u,must_change_password=False).exists())

def serialize(u):
    contact = getattr(u,"owner_contact",None) if u.is_superuser else getattr(u,"employee",None)
    return {"user":user_data(u),"first_name":u.first_name,"last_name":u.last_name,"email":u.email,
            "phone":contact.phone if contact else "",
            "created_at":u.date_joined.isoformat(),"last_login":u.last_login.isoformat() if u.last_login else None,
            "two_factor_enabled":u.is_superuser and OwnerSecurity.objects.filter(user=u).exists()}

@require_http_methods(["GET","POST"])
def profile(request):
    if not permitted(request.user):return error("Authentification requise.",403)
    if request.method=="GET":return JsonResponse({"profile":serialize(request.user)})
    data=body(request);fields={}
    for key,limit in (("first_name",150),("last_name",150),("email",254),("phone",30)):
        value=data.get(key)
        if not isinstance(value,str) or len(value.strip())>limit:return error("Vérifiez les informations personnelles.")
        fields[key]=value.strip()
    if not fields["first_name"]:return error("Le prénom est obligatoire.")
    if fields["email"]:
        try:validate_email(fields["email"])
        except ValidationError:return error("Adresse e-mail invalide.")
    with transaction.atomic():
        u=User.objects.select_for_update().get(pk=request.user.pk)
        if not permitted(u):return error("Le compte n’est plus disponible.",403)
        if u.is_superuser:contact,_=OwnerContact.objects.select_for_update().get_or_create(user=u)
        else:contact=EmployeeProfile.objects.select_for_update().get(user=u)
        modified=[key for key in ("first_name","last_name","email") if getattr(u,key)!=fields[key]]
        for key in modified:setattr(u,key,fields[key])
        if modified:u.save(update_fields=modified)
        if contact.phone!=fields["phone"]:
            contact.phone=fields["phone"]
            contact.save(update_fields=["phone"] if u.is_superuser else ["phone","updated_at"])
            modified.append("phone")
        if modified:AuditEvent.objects.create(actor=u,subject=u,action="account.profile_updated",details={"fields":modified})
        return JsonResponse({"profile":serialize(u)})

@require_POST
def password(request):
    if not permitted(request.user):return error("Authentification requise.",403)
    d=body(request);current=d.get("current_password");new=d.get("new_password");confirmation=d.get("confirmation")
    if not all(isinstance(v,str) and 0<len(v)<=512 for v in (current,new,confirmation)):
        return error("Veuillez renseigner tous les mots de passe.")
    if new!=confirmation:return error("Les nouveaux mots de passe ne correspondent pas.")
    if not throttle("account_password",request.user.pk,limit=8):
        return error("Trop de tentatives. Réessayez dans 15 minutes.",429)
    with transaction.atomic():
        u=User.objects.select_for_update().get(pk=request.user.pk)
        if not permitted(u):return error("Le compte n’est plus disponible.",403)
        if not u.check_password(current):return error("Mot de passe actuel incorrect.",400)
        if u.check_password(new):return error("Choisissez un nouveau mot de passe différent.")
        try:validate_password(new,u)
        except ValidationError as exc:return error(" ".join(exc.messages))
        u.set_password(new)
        u.save(update_fields=["password"])
        AuditEvent.objects.create(actor=u,subject=u,action="account.password_changed")
    # Keep only the current authenticated session usable; other Django session
    # authentication hashes and outstanding login challenges become invalid.
    update_session_auth_hash(request,u)
    request.session.pop("pending_auth",None)
    return JsonResponse({"ok":True})
