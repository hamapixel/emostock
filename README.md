# EMOSTOCK

Gestion commerciale **mono-entreprise, multi-utilisateur**, sans SaaS ni abonnement. EMOSTOCK est le nom initial ; le propriétaire peut le modifier dans les paramètres.

## P01 — Fondation et connexion (validée)

## P02 — Utilisateurs et permissions

- Comptes administrateur, vendeur et magasinier, avec droits commerciaux personnalisables et contrôlés côté serveur.
- Gestion des comptes réservée au propriétaire : création, modification, activation, désactivation et réinitialisation de mot de passe.
- Mot de passe temporaire (8 caractères minimum), changement obligatoire à la première connexion ou après réinitialisation ; sessions révoquées lors des modifications sensibles.
- Fiche de chaque employé, historique des connexions et modifications, recherche instantanée, filtres par rôle/statut, pagination et cartes sur mobile.
- Les permissions métier sont préparées pour les phases P03–P11 ; les modules commerciaux et les restrictions par dépôt seront développés dans leurs phases respectives.

### Socle P01 conservé

- Django 5.2 / PostgreSQL 17, React / TypeScript / Vite, Docker Compose.
- Connexion propriétaire, protection CSRF, sessions, contrôle des tentatives, TOTP obligatoire.
- Première connexion : ajouter la clé TOTP dans une application d'authentification, puis saisir le code de six chiffres ; conserver les huit codes de secours affichés une seule fois.
- Nom du logiciel, nom de l'entreprise, téléphone, adresse et logo PNG/JPEG modifiables.
- Tableau de bord initial, sidebar rétractable, mobile responsive, thème clair/sombre/automatique.
- Journal des connexions et modifications d'identité.

Les indicateurs commerciaux ne sont pas simulés : produits, ventes, proformas, crédits, stocks et caisses arrivent dans les phases suivantes (voir [feuille de route](docs/ROADMAP.md)).

## Démarrage local — Windows PowerShell

Prérequis : Git, Python et Docker Desktop démarré.

```powershell
git clone https://github.com/hamapixel/emostock.git
cd emostock
git fetch origin
git switch --track origin/feature/p02-users-permissions
if (!(Test-Path .env)) {
    Copy-Item .env.example .env
    $secret = python -c "import secrets; print(secrets.token_urlsafe(64))"
    $db = python -c "import secrets; print(secrets.token_hex(24))"
    (Get-Content .env -Raw).Replace('change-me-with-a-long-random-secret', $secret).Replace('change-me-local-db', $db) | Set-Content .env -Encoding ascii
}
docker compose up -d --build
docker compose ps
docker compose exec backend python manage.py createsuperuser
```

Ouvrir **http://127.0.0.1:8085**. Choisir l'identifiant du propriétaire, puis un mot de passe robuste (8 caractères minimum). L'adresse e-mail n'est pas utilisée comme identifiant dans P01. Aucun identifiant prédéfini n'est inclus.

Pour actualiser une branche déjà récupérée sans écraser vos modifications locales :

```powershell
git status --short
git fetch origin
git switch feature/p02-users-permissions
git pull --ff-only origin feature/p02-users-permissions
docker compose up -d --build
git rev-parse HEAD
git rev-parse origin/feature/p02-users-permissions
```

Les deux derniers SHA doivent être identiques si aucune modification locale n'est en attente. Les données PostgreSQL sont conservées dans le volume `pgdata`. Ne pas exécuter `docker compose down -v` sauf pour effacer volontairement la base.

## Tests

```powershell
docker compose exec backend python manage.py check
docker compose exec backend python manage.py test core
docker compose exec frontend npm run build
```

La composition est un environnement de **développement local**, exposé sur 127.0.0.1. Le déploiement public nécessitera un serveur WSGI, un proxy HTTPS ainsi que les sauvegardes et la configuration de production prévues en P12. Ne pas déployer le serveur de développement Django/Vite sur Internet.

### Récupération 2FA (administration serveur uniquement)

Utiliser d'abord un code de secours. En cas de perte de tous les codes :

```powershell
docker compose exec backend python manage.py reset_owner_2fa NOM_UTILISATEUR
```

Cette opération exige une confirmation et invalide les sessions pour réinscrire le propriétaire. Ne jamais partager la clé TOTP, les codes de secours, la base de données ou le fichier .env. La clé de chiffrement de la 2FA est dérivée de DJANGO_SECRET_KEY : la conserver avec les sauvegardes.

## Vérifications de P01 et P02

- Django check, migrations et tests unitaires de connexion, CSRF, blocage, TOTP, codes de secours, permissions et personnalisation.
- TypeScript et build Vite.
- Vérification visuelle sur navigateur et Docker/PostgreSQL à finaliser sur le poste du propriétaire.
- P02 : connexion employé active après changement obligatoire du mot de passe temporaire. Le propriétaire conserve la 2FA ; les employés utilisent leur identifiant et mot de passe.
