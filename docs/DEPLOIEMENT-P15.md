# P15 — Déploiement commercial d'une instance EMOSTOCK sur VPS

**État : configuration préparée ; déploiement et recette sur domaine réel à réaliser.**
Une entreprise par ressource Coolify, base de données et volumes indépendants.
Le mode LAN existant reste disponible pour les installations locales, mais le client
hébergé doit avoir accès à Internet pour vendre. La PWA ne met pas d'écritures hors ligne en file d'attente.

## 1. Préparer le serveur et le domaine

- VPS Linux avec Docker et Coolify, proxy Traefik actif, DNS A (et AAAA seulement si IPv6 configuré) du domaine client vers le VPS.
- Accès public limité aux ports HTTP/HTTPS du proxy et accès administration protégé. Aucun port de données ou de backend public.
- Déployer une **nouvelle ressource** et une base vide, pas la base de démonstration ni les volumes d'une autre entreprise.
- Conserver le nom de la ressource, ses volumes et la clé Django entre mises à jour. Ne jamais supprimer les volumes pour corriger un déploiement.
- Choisir un sous-domaine réel, par exemple `client.exemple.ml` (exemple, à remplacer).

## 2. Coolify — dépôt privé et composition

1. Dans le projet client, créer une **Application** depuis le dépôt GitHub `hamapixel/emostock` (GitHub App autorisée pour le dépôt privé).
2. Branche `main`, build pack Docker Compose, dossier racine `/`, chemin de composition `/compose.coolify.yaml`.
3. Charger la composition. Laisser Coolify gérer le réseau propre à la ressource ; ne pas activer le réseau prédéfini partagé sans raison.
4. Pour le service **frontend uniquement**, renseigner le domaine `https://client.exemple.ml:8080` dans Coolify. Le suffixe 8080 désigne le port interne du conteneur, **pas** le port public. Le client ouvre `https://client.exemple.ml`. Ne renseigner aucun domaine pour db, backend ou backup.
5. Ne pas publier de ports via Docker. Traefik termine HTTPS et redirige HTTP. Ne pas utiliser `compose.lan-secure.yaml` sur ce VPS.
6. Désactiver le déploiement automatique de commits non validés si l'instance contient de vraies données, et éviter les ressources de prévisualisation couplées aux données de production.

Documentation officielle : [Coolify Docker Compose](https://coolify.io/docs/applications/builds/docker-compose) et [Domains](https://coolify.io/docs/core/networking/domains).

## 3. Variables de production (avant le premier lancement)

Générer deux valeurs aléatoires différentes depuis une console fiable (`openssl rand -hex 32` pour chacune).
Les saisir comme secrets dans Coolify, jamais dans un commit ou un message.

| Variable | Valeur / règle |
| --- | --- |
| POSTGRES_DB | emostock (nouvelle base) |
| POSTGRES_USER | emostock |
| POSTGRES_PASSWORD | secret unique de 64 caractères hexadécimaux |
| DJANGO_SECRET_KEY | autre secret unique de 64 caractères hexadécimaux |
| DJANGO_PROD_ALLOWED_HOSTS | client.exemple.ml,backend |
| DJANGO_PROD_CSRF_ORIGINS | https://client.exemple.ml |
| BACKUP_INTERVAL_SECONDS | 7200 |

Le fichier impose DEBUG=0, PostgreSQL et le proxy de confiance. Le domaine ne doit pas contenir de port dans ALLOWED_HOSTS ni le port interne dans CSRF_ORIGINS. Ne pas utiliser de wildcard.

Déployer puis vérifier les quatre services et leurs healthchecks. Les migrations sont effectuées au démarrage du backend.
Dans le terminal du conteneur **backend** (Coolify), exécuter :

```sh
python manage.py check --deploy
python manage.py showmigrations
python manage.py createsuperuser
```

Créer le propriétaire initial uniquement si aucun compte propriétaire n'existe déjà.
Le propriétaire configure ensuite son TOTP et conserve les codes de récupération hors ligne.
Créer ses vendeurs et permissions, personnaliser nom/logo/en-têtes, puis importer son catalogue et valider le stock initial via les mouvements métier. Ne pas importer les comptes ou ventes de démonstration.

Les avertissements Django concernant HSTS des sous-domaines et preload sont intentionnels : ils ne doivent pas être activés sans contrôle du domaine entier. Tout autre avertissement doit être examiné.

## 4. Sauvegarde et copie externe

Le service backup est construit depuis `ops/Dockerfile.backup` (PostgreSQL 17).
Les scripts sont intégrés à l'image, aucun montage depuis un checkout temporaire Coolify.
Les archives locales sont générées toutes les 2 h par défaut, inspectées avant publication et accessibles au propriétaire via Paramètres → Sauvegardes.
La rétention existante est au plus 60 archives et 30 jours ; à 12 archives/jour, cela représente environ cinq jours en local.
Vérifier la date du dernier succès en plus du healthcheck.

**Copie externe obligatoire avant livraison**, stockage externe choisi par le propriétaire/hébergeur (compte et droits dédiés à ce client). L'outil `ops/copy-offsite.sh` est prêt, mais aucun stockage distant n'est configuré par défaut.
Sur le VPS Linux :

- Installer rclone depuis une source officielle. Configurer un remote externe dédié, puis un remote de type `crypt` au-dessus de celui-ci, nommé par exemple `clientcrypt`. Utiliser un stockage distinct du VPS avec checksums compatibles avec `rclone cryptcheck`. Vérifier que le remote sous-jacent n'est pas un simple dossier local. Garder les clés de chiffrement et la configuration rclone en lieu sûr, avec une copie de récupération hors VPS ; limiter le fichier de configuration aux droits 0600.
- Dans Coolify, identifier le volume persistant **backup_data** de cette ressource. Confirmer le chemin de montage sur le serveur via `docker volume inspect NOM_REEL_DU_VOLUME`. Ne pas utiliser celui d'un autre client.
- Installer le script vérifié dans un répertoire d'administration stable sur le VPS, par exemple `/opt/emostock-ops/copy-offsite.sh`. Tester d'abord manuellement avec le chemin réel :

```sh
sh /opt/emostock-ops/copy-offsite.sh /CHEMIN_REEL_DU_VOLUME/_data clientcrypt
```

Le script ne prend que les fichiers terminés et non vides, ignore les fichiers temporaires et les liens symboliques, exige un remote crypt, exécute une copie sans suppression ni écrasement, puis vérifie le contenu distant. Il échoue si aucune archive récente (3 h par défaut) n'existe. Son test automatisé simule rclone ; la connexion et la restauration à partir du vrai stockage externe restent à vérifier.
Le remote et la racine `emostock` doivent être dédiés à cette seule instance. Configurer une rétention indépendante sur le stockage externe (par exemple 30 jours) et, si possible, une protection contre les suppressions malveillantes. Contrôler la capacité et les coûts.

Exemple de planification : dans `/etc/systemd/system/emostock-offsite.service` (remplacer le chemin réel et utiliser un nom d'unité unique si plusieurs clients) :

```ini
[Unit]
Description=EMOSTOCK client - copie distante chiffrée
[Service]
Type=oneshot
User=root
UMask=0077
ExecStart=/bin/sh /opt/emostock-ops/copy-offsite.sh /CHEMIN_REEL_DU_VOLUME/_data clientcrypt
```

Dans `/etc/systemd/system/emostock-offsite.timer` :

```ini
[Unit]
Description=Vérifier et copier les sauvegardes EMOSTOCK chaque heure
[Timer]
OnCalendar=hourly
Persistent=true
[Install]
WantedBy=timers.target
```

Après validation manuelle : `systemctl daemon-reload`, `systemctl enable --now emostock-offsite.timer`, `systemctl start emostock-offsite.service`.
Contrôler `systemctl status emostock-offsite.service` et `journalctl -u emostock-offsite.service` et configurer une alerte de défaillance.
Le service doit accéder à la configuration rclone du même utilisateur. Ne pas publier un fichier d'identifiants.
Références : [rclone crypt](https://rclone.org/crypt/), [cryptcheck](https://rclone.org/commands/rclone_cryptcheck/).

Tester une restauration depuis une archive récupérée du stockage externe, sur une instance isolée **avant** livraison.
Restaurer uniquement vers une nouvelle base (par exemple `emostock_recette`) via `sh /ops/backup.sh restore FICHIER NOUVELLE_BASE` dans le conteneur backup, après avoir placé l'archive dans son volume privé. Vérifier produits, ventes, clients, caisses et utilisateur. Conserver la clé Django d'origine de façon sécurisée pour la 2FA. Ne jamais modifier POSTGRES_DB de production pour un simple test.

## 5. Recette HTTPS et métier avant ouverture au client

Sur une machine extérieure au VPS disposant de Python 3, avec le domaine définitif :

```sh
python3 ops/check-public.py https://client.exemple.ml
```

Vérifie redirection HTTP, certificat HTTPS (validation système sans contournement), page, santé API/DB, no-store, HSTS, CSRF sécurisé, refus d'accès anonyme aux sauvegardes et ressources PWA. Ce contrôle ne teste pas une connexion authentifiée ni une véritable installation PWA.
Dans le conteneur backend Coolify, exécuter `python manage.py test core --noinput` avant saisie commerciale ; la base de test est distincte. Ne pas lancer les tests Node dans l'image Nginx finale.
Sur le VPS, configurer Uptime Kuma pour surveiller l'URL HTTPS `/api/health/` et une alerte séparée pour sauvegardes/copie externe (un HTTP 200 n'atteste pas leur fraîcheur).
Vérifier avec le propriétaire et un vendeur sur PC et téléphone connecté en 4G :
- Connexion propriétaire avec TOTP, permissions vendeur, profil, notifications.
- Produit à l'unité et carton (prix achat/vente), commande sans mouvement, réception validée, vente/retour et stock exact.
- Encaissements de caisse, crédit et règlement de reliquat sans dépassement, impression de facture.
- PWA installable sur le vrai domaine HTTPS, reconnexion après coupure Internet, ventes indisponibles sans serveur.
- Dernière archive locale, copie externe chiffrée, restauration isolée et alerte test.
- Logo, identité commerciale, comptes, stock initial et passation du guide.

Ne pas ouvrir la vraie base à la saisie avant la fin de la recette. Utiliser une instance de recette distincte pour les écritures de démonstration, puis importer uniquement les données autorisées dans l'instance cliente.

## 6. Mise à jour et livraison

Sauvegarde vérifiée avant mise à jour ; déploiement d'un commit testé, sans changement de volume ni secret.
Ne pas lancer `down -v`, ne pas supprimer les volumes dans Coolify. Un retour à un ancien commit n'annule pas forcément une migration ; prévoir la restauration isolée.
La version `v1.0.0` ne doit être publiée qu'après la réussite de la recette du vrai domaine et la validation du propriétaire.
Remettre au client son lien HTTPS, les accès par canal sécurisé, l'installation PWA et les modalités de support, sans lui transmettre les secrets serveur.
