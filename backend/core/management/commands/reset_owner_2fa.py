from django.core.management.base import BaseCommand, CommandError
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.db import transaction
from core.models import OwnerSecurity, AuditEvent

class Command(BaseCommand):
    help = "Réinitialise la 2FA d'un propriétaire depuis la console serveur, avec confirmation."
    def add_arguments(self, parser):
        parser.add_argument("username")
    def handle(self, username, **options):
        u = get_user_model().objects.filter(username=username, is_superuser=True).first()
        if not u:
            raise CommandError("Propriétaire introuvable.")
        if input("Tapez RESET pour révoquer la 2FA et les sessions de ce propriétaire : ") != "RESET":
            raise CommandError("Annulé.")
        with transaction.atomic():
            OwnerSecurity.objects.filter(user=u).delete()
            for session in Session.objects.all().iterator():
                data = session.get_decoded()
                if str(data.get("_auth_user_id")) == str(u.pk) or str(data.get("pending_auth", {}).get("uid")) == str(u.pk):
                    session.delete()
            AuditEvent.objects.create(actor=u, action="2fa.reset_console")
        self.stdout.write(self.style.SUCCESS("2FA réinitialisée. Réinscription à la prochaine connexion."))
