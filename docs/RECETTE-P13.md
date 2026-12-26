# P13 — Recette avant utilisation commerciale

Utiliser des données de démonstration sur une instance de test, pas une caisse réelle pour les essais destructifs. Ne pas supprimer les volumes ni modifier la base active lors d'un test de restauration.

## 1. Tests sur le poste Docker

Depuis le dépôt, pour le mode LAN de recette (adresse IPv4 à adapter) :

```powershell
$env:LAN_IP = "192.168.1.21"
docker compose -f compose.yaml -f compose.lan.yaml up -d --build --wait
docker compose exec backend python manage.py check
docker compose exec backend python manage.py makemigrations --check --dry-run
docker compose exec backend python manage.py test core
docker compose exec frontend npm run test:pwa
docker compose exec frontend npm run test:ui
```

Sur le déploiement LAN sécurisé, utiliser les mêmes tests Django directement dans la composition en cours :

```powershell
docker compose -f compose.production.yaml -f compose.lan-secure.yaml exec backend python manage.py test core
```

Le lanceur de tests neutralise uniquement la redirection HTTPS du client HTTP interne pendant les tests et utilise des répertoires de sauvegarde temporaires. Le test de sécurité contrôle explicitement la redirection et les cookies sécurisés. Ne pas désactiver HTTPS ou modifier `DJANGO_DEBUG` pour résoudre une réponse 301 du client de test.

Les deux tests de concurrence de `core.test_concurrency` doivent s'exécuter sur PostgreSQL (pas être ignorés). Vérifier séparément au besoin avec `docker compose exec backend python manage.py test core.test_concurrency -v 2`. Ils simulent deux utilisateurs vendant la dernière unité, puis deux utilisateurs soldant la même facture simultanément. Une seule opération doit réussir dans chaque scénario.

## 2. Recette métier, interface et permissions

- Se connecter comme propriétaire puis comme vendeur. Contrôler l'œil sur chaque mot de passe sans soumission du formulaire ; vérifier aussi le profil et les mots de passe temporaires.
- Créer deux factures de crédit distinctes pour un client, une autre pour un autre client, et une facture entièrement payée. Le menu Débiteurs n'affiche que les clients avec un reliquat réel. Tester recherche, changements de page, factures partielles, règlement et reçu. La dette restante ne doit pas être transférée sur une autre facture.
- Vérifier le lien Mon profil dans la barre latérale pour le propriétaire et le vendeur, ainsi que Paramètres / Application pour le propriétaire et Mon profil / Application pour les deux.
- Le vendeur autorisé peut régler une facture d'un collègue dans son dépôt ; vérifier sa propre caisse, le vendeur d'origine et le rapport du propriétaire. Un vendeur sans droit de paiement ne peut pas encaisser ; un vendeur sans accès à un dépôt ne doit pas voir ses créances et ne peut les encaisser. Tester aussi avec caisse inexistante ou en retard.
- Provoquer une alerte de stock et une caisse non clôturée de la veille sur la base de test. Contrôler le badge, le détail et les liens, puis leur disparition après résolution. Les alertes ne doivent pas divulguer celles d'un dépôt ou d'une caisse non accessibles.
- Tester les interfaces à 320, 360, 390, 768 et 1366 px, clavier et tactile, jour et nuit, en particulier POS/proforma, Débiteurs, notifications et formulaires. Tester quantités, prix, montant reçu, crédit, documents multipage A4/A5, retours, achats, stocks, caisse et rapport par vendeur.
- Vérifier notamment l'absence de débordement horizontal de la page, la lisibilité des montants et les boutons d'action. Mesurer le démarrage et la recherche POS sur le téléphone/PC cible avec un catalogue représentatif ; le build séparé par module n'est pas à lui seul une mesure de vitesse réelle.

### Cohérence des prix par conditionnement

- Faire une sauvegarde avant la mise à jour et vérifier que la migration additive `0019_packaging_purchase_price` est appliquée. Les prix, coefficients, stocks, ventes et achats existants sont conservés.
- Produit de test : prix d'achat PCS 300 F, carton de 120 PCS. Sans prix d'achat explicite du carton, la commande et l'achat proposent 36 000 F ; avec un prix de 32 000 F, ils proposent 32 000 F. Tester aussi un prix explicite nul, puis laisser vide à nouveau.
- Valider un achat à un prix réel différent : la dette et le document conservent ce prix, le stock augmente de 120 PCS par carton, le coût indicatif par PCS est issu de la réception validée. La modification ultérieure du catalogue ne réécrit ni la réception ni les coûts historiques des ventes.
- Sans réception ni prix de base, un prix de conditionnement explicite fournit un coût indicatif uniquement si tous les conditionnements actifs tarifés ont le même taux par unité de base ; sinon le coût reste inconnu.
- Vérifier création, modification, détail, import Excel ancien et nouveau, et absence de divulgation des coûts au vendeur non autorisé. Tester la saisie sur PC et mobile.

## 3. Sauvegarde et restauration

- Dans Paramètres / Sauvegardes, lancer une sauvegarde, attendre son apparition et télécharger une copie. Vérifier les logs du service `backup` (voir README).
- Choisir une archive réelle connue et un nom de base cible inédit. Voir la procédure de restauration du README : `docker compose exec backup sh /ops/backup.sh restore NOM_REEL.dump emostock_recette_p13`.
- Ne jamais écraser la base active. Vérifier que la nouvelle base contient les ventes, règlements, utilisateurs, produits et historiques attendus. Conserver une copie protégée hors du PC et les secrets séparément.
- Vérifier que la base originale fonctionne toujours. Ne pas basculer le service principal vers la base de recette.

## 4. HTTPS et PWA

Suivre le mode **Réseau local sécurisé et PWA** du README (certificat de l'autorité locale approuvé sur chaque appareil, HTTPS de confiance). Tester depuis PC et téléphone sur le même réseau, puis installer via le navigateur.

- Sur une instance de recette, exécuter `.\ops\start-lan.ps1 -Build`, puis contrôler `docker compose -f compose.production.yaml -f compose.lan-secure.yaml exec -T frontend nginx -t` et la validation Caddy du script. Tester `curl.exe --fail --show-error https://localhost:8443/api/health/` après importation de la CA (aucun contournement TLS).
- Hors opération commerciale en cours, recréer uniquement le backend avec `docker compose -f compose.production.yaml -f compose.lan-secure.yaml up -d --no-deps --force-recreate --wait backend`. Vérifier après retour du backend que `docker compose -f compose.production.yaml -f compose.lan-secure.yaml ps` affiche frontend/backend sains et que le même appel HTTPS répond de nouveau sans recréer manuellement le frontend. Pour reproduire aussi un changement réel d'IP interne, relever l'adresse du backend avant/après avec Docker inspect ; une recréation peut réutiliser la même IP, et ne suffit donc pas à prouver la résolution dynamique dans ce cas.
- Relancer `.\ops\start-lan.ps1` sans Internet, images déjà présentes, puis changer de réseau sur le PC de recette et relancer le script. Vérifier la nouvelle URL sur téléphone, l'ancienne PWA restant liée à son ancienne URL. En boutique, réserver l'IP dans le routeur.
- Avec Internet coupé mais Wi-Fi local et serveur accessibles : ventes et règlements doivent fonctionner.
- Avec serveur ou Wi-Fi local inaccessible : ouvrir l'application installée, constater l'écran de secours ou l'alerte, vérifier que les opérations non confirmées ne sont pas automatiquement renvoyées. Reconnexion, actualisation et contrôle de l'historique avant toute ressaisie.
- Vérifier Cache Storage : seulement les assets publics versionnés et l'écran de secours ; aucune donnée commerciale, facture, session ou sauvegarde. Vérifier les mises à jour après opérations en cours.
- Le mode actuel est une PWA en ligne avec secours hors connexion : il ne réalise pas de ventes lorsque le serveur est inaccessible. Un vrai fonctionnement hors serveur avec journal local et synchronisation sécurisée demande une phase distincte.
- Ne pas ignorer les alertes de certificat ni exposer le mode HTTP sur Internet.

## 5. Décision

Valider séparément les tests automatiques, la recette visuelle, la concurrence PostgreSQL, la restauration réelle, l'accès HTTPS et le PWA sur les appareils cibles. Aucun audit de sécurité complet ni test de charge réel ne peut être déduit du seul build ou de la suite SQLite.

## 6. Extension P14 — Maintenance et achats

- Exporter un catalogue de recette via Conditionnements et tarifs. Ajouter une ligne AJOUTER pour un produit existant, modifier un prix MODIFIER par ID et un prix BASE. Vérifier les lignes, valider, vérifier les détails et le journal ; réimporter le même fichier doit refuser toute création en double.
- Tester les cellules vides, zéro et EFFACER, un code-barres déjà utilisé, un coefficient non entier pour PCS, un ID correspondant à un autre produit, un conditionnement archivé et un prix modifié par un autre acteur après l'aperçu. Un lot invalide ne doit appliquer aucune ligne. Vérifier avec un employé sans droit de voir ou modifier les prix d'achat.
- Tester l'ajout groupé sur plusieurs pages, les 10 000 lignes Excel en base de test (test automatique `core.test_catalog_mass`) et l'export par tranches de 300 produits. Vérifier sur PC et mobile la largeur, les alertes, le défilement et les résultats paginés.
- Créer un conditionnement pendant une commande, scanner deux fois son code-barres exact (deux cartons), vérifier les prix et l'absence de stock avant livraison. Réceptionner une partie seulement, puis valider. Vérifier la quantité en unité de base, le reliquat de commande, la dette et les règlements. Répéter avec une réception en attente et une quantité excessive ; aucun stock ni paiement supplémentaire ne doit être créé.
