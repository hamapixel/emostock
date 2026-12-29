# EMOSTOCK

Gestion commerciale **mono-entreprise, multi-utilisateur**, sans SaaS ni abonnement. EMOSTOCK est le nom initial ; le propriétaire peut le modifier dans les paramètres.

## P01 — Fondation et connexion (validée)

## P02 — Utilisateurs et permissions (validée)

- Comptes administrateur, vendeur et magasinier, avec droits commerciaux personnalisables et contrôlés côté serveur.
- Gestion des comptes réservée au propriétaire : création, modification, activation, désactivation et réinitialisation de mot de passe.
- Mot de passe temporaire (8 caractères minimum), changement obligatoire à la première connexion ou après réinitialisation ; sessions révoquées lors des modifications sensibles.
- Fiche de chaque employé, historique des connexions et modifications, recherche instantanée, filtres par rôle/statut, pagination et cartes sur mobile.
- Les permissions métier sont appliquées au serveur ; les accès par dépôt sont disponibles en P04.

## P03 — Catalogue (validée)

- Produits, catégories, unités de base (PCS, KG, M, L, G, M²), conditionnements par produit et prix en FCFA entiers. Chaque conditionnement dispose de ses propres prix d’achat et de vente. Si le prix d’achat est vide, le prix de base × coefficient, arrondi au franc, est proposé lorsque disponible ; zéro est un prix explicite. Les anciens modèles Excel restent importables.
- Recherche par nom/référence/code-barres, filtres, pagination, fiche détaillée et archivage sans suppression.
- Ajout individuel et multiligne, modèle Excel (.xlsx) à deux feuilles (Produits et Conditionnements), prévisualisation/édition, validation atomique de 200 produits maximum.
- Contrôle global des doublons et des codes-barres, PCS entiers et unités décimales ; prix d’achat masqués et tarifs contrôlés par autorisation.
- Fonction de conversion exacte sans décomposition : 100 PCS = 1 carton, 200 = 2 cartons, 105/108 = PCS, 24 = 2 PQ, 13 = PCS. Elle est utilisée sur les factures P07.
- Le stock réel, les dépôts et les alertes sont disponibles en P04. Aucun stock fictif ni entrée de stock n’est créé par un import de catalogue. Une unité de base enregistrée reste stable ; l’archivage conserve les identités historiques.

## P04 — Gestion des stocks (validée)

- Dépôt principal initial, dépôts supplémentaires, restrictions d'accès des employés par dépôt.
- Entrées, sorties, transferts et inventaires multiligne (100 produits distincts maximum), en unité de base ou conditionnement. Une soumission ne change pas le stock avant validation.
- Validation transactionnelle, contrôles de stock suffisant, journal avant/après, rejet motivé, protection contre double validation, inventaire à refaire si le stock a changé depuis la saisie.
- Seuil global du produit ou seuil spécifique au dépôt ; alertes par épisode (stock faible, rupture, réapprovisionnement), historique et cloche d'alerte.
- La liste de stock suit les produits ayant eu un mouvement validé ou un seuil par dépôt, sans créer d'alertes pour tous les produits jamais stockés.
- Recherche, filtres, pagination serveur, affichage mobile par cartes, aperçu A4 avant impression des mouvements, avec identité de l’entreprise et utilisateur imprimeur ; les bons affichent désignation, quantité et unité, le journal avant/après reste sur la fiche interne.
- Références lisibles ENT/SOR/TRF/INV-AAAA-000001, basées sur le numéro unique du mouvement ; les anciennes références techniques sont conservées pour la recherche.
- Pas de suppression d'un mouvement validé ; dépôt ou produit avec stock positif ou mouvements en attente non archivable.

## P05 — Achats et fournisseurs (validée)

- Fiches fournisseurs (coordonnées, archivage, achats et dettes par fournisseur).
- Bons de commande multiligne, sans mouvement de stock ni dette ; réceptions complètes ou partielles avec suivi des quantités reçues et à recevoir.
- Achat direct sans commande ; chaque réception est soumise à validation, qui crée une entrée de stock unique et le montant dû au fournisseur dans la même transaction.
- Règlements complets ou partiels rattachés à un achat validé, avec historique et protection contre les paiements en double ou le dépassement du reliquat. Dès la saisie de la réception, choix Tout / Moitié / Autre / Crédit ; le règlement initial est enregistré atomiquement à la validation, par un utilisateur autorisé. Pas d’acompte avant réception ; le journal de caisse est intégré en P06 pour les nouveaux règlements.
- Prix unitaires FCFA par unité/conditionnement et total de ligne arrondi au franc le plus proche ; les prix et dettes sont masqués sans le droit de voir les prix d'achat.
- Aperçus A4 avant impression des commandes et réceptions, filtres par période, dépôt, statut et recherche, pagination et cartes mobile.
- Permissions serveur par dépôt ; le prix d’achat du catalogue n’est pas automatiquement modifié par une réception. Chaque achat conserve son prix effectif ; le prix du catalogue correspondant à l’unité ou au conditionnement sélectionné est proposé, accompagné du dernier prix validé et de son unité lorsqu’il existe. Une réception issue d’une commande peut utiliser un prix réel différent du prix commandé avec autorisation.

## P06 — Caisse journalière (validée)

- Une caisse par utilisateur et par journée (heure de Bamako), ouverture avec fond de caisse et clôture définitive avec comptage des espèces, solde attendu et écart motivé.
- Journal immuable des apports, retraits, dépenses et règlements fournisseurs ; écritures atomiques et idempotentes. Les sorties espèces ne peuvent pas dépasser le solde disponible.
- Les règlements fournisseurs réalisés à partir de P06 exigent une caisse du jour ouverte ; les anciens règlements P05 restent en historique hors caisse, sans solde inventé ni reprise rétroactive. Les modes non espèces sont suivis séparément du comptage physique.
- Propriétaire et utilisateurs autorisés : historique par vendeur et date (aujourd’hui, hier, avant-hier, période), clôture exceptionnelle motivée d’une autre caisse, vérification des écarts et notifications de caisse non clôturée.
- Aperçu A4 du journal, auteur/imprimeur, filtres, pagination, cartes mobiles. Les ventes sont rattachées à la caisse en P07 ; les règlements de dettes ultérieurs sont distingués en P09.

## P07 — Point de vente et factures (validée)

- Depuis Ventes > Nouvelle vente, le POS occupe tout l’écran sans sidebar, avec retour vers l’historique. Les autres écrans conservent la navigation habituelle. Saisie des articles en tableau horizontal sur ordinateur, cartes sur téléphone, recherche paginée et instantanée par nom/référence/code-barres, conditionnements, stock disponible, nouveaux clients et produits sans quitter le POS. Le nouveau produit a un stock nul jusqu’à une entrée validée.
- Raccourcis du POS : F2 recherche, F3 nouvelle ligne distincte, F4 client, F6 paiement, F8 nouveau produit (si autorisé), F9 validation, flèches/Entrée dans les résultats, Tab entre les champs, Échap pour fermer une recherche ou une fenêtre. Les boutons restent disponibles sur mobile ; certains navigateurs/claviers peuvent intercepter une touche de fonction.
- Encaissement visible à droite sur grand écran ; total et validation fixés en bas sur mobile. En quittant une saisie, choix « Conserver le brouillon », « Abandonner » ou « Continuer la saisie ». Reprise de la vente ou de la proforma depuis le même onglet et la même session ; les deux brouillons sont indépendants. Les articles, conditionnements, quantités, prix, client, dépôt, remise, règlement et note sont conservés en mémoire uniquement, sans écriture commerciale ni réservation de stock. Les produits et le stock sont contrôlés à la reprise, et le serveur valide à nouveau à l’enregistrement. Un brouillon disparaît après validation, abandon, déconnexion, rafraîchissement ou fermeture d’onglet (aucun stockage privé persistant). Alerte native avant rechargement/fermeture et confirmation de déconnexion avec brouillons.
- Prix FCFA et quantités en unités/conditionnements ; montants arrondis par ligne. Conversion exacte sur la facture (100 PCS = 1 carton), sans décomposition. Si la conversion rend le prix unitaire FCFA non entier, l’unité d’origine est conservée pour préserver le montant.
- Caisse journalière requise, y compris pour une vente à crédit. Tout / Moitié / Autre / Crédit ; espèces, Mobile Money, virement, chèque ou autre. La monnaie rendue est calculée à l’écran mais seul le montant net encaissé alimente la caisse.
- Facture, sortie de stock et règlement initial forment une seule transaction ; contrôle du stock réel, droits par vendeur et dépôt, clé idempotente. Pas de crédit anonyme ni de paiement supérieur au total.
- Historique de ventes avec filtres de date, vendeur, dépôt, statut ; fiche de vente, détail de ses articles et règlements, aperçu A4 imprimable avec identité et imprimeur.
- Fiches clients et factures payées, partielles, impayées ; reliquat indépendant par facture. Encaissements ultérieurs en P09, retours P10, bénéfices et rapports P11.

## P08 — Proformas (validée)

- Écran Proformas avec recherche, pagination, filtres vendeur/dépôt/statut/période et fiches détaillées. Création et modification plein écran à partir du même éditeur rapide que le POS (F2/F3/F4/F6/F8/F9). Références techniques masquées dans le panier et la recherche, quantité affichée sous la désignation (« Qté dispo : 1 500 PCS »). Un client identifié est obligatoire ; les proformas n’expirent pas.
- Références PRO-AAAA-000001, lignes et tarifs figés, remises autorisées, conversion exacte des conditionnements, aperçu A4 avec identité du vendeur, client et utilisateur imprimeur ; indication explicite qu’il ne s’agit pas d’une facture de vente.
- Aucune réservation de stock, dette ou caisse à la création ; produits en rupture autorisés dans une proposition. Modification et annulation possibles avant conversion, sans limite de temps. Les dates de validité héritées de la première version ne bloquent plus aucune proforma.
- Conversion en facture depuis la fiche : choix Tout/Moitié/Autre/Crédit, caisse ouverte obligatoire, vérification du stock disponible, tarifs et quantités de la proforma conservés. La conversion, la sortie et l’encaissement sont atomiques et protégés contre les doubles conversions, même sur deux requêtes différentes. La proforma reste consultable avec la référence de facture liée.
- Les vendeurs voient leurs propres proformas dans les dépôts autorisés ; les utilisateurs disposant de la lecture globale des ventes voient aussi celles de leurs vendeurs. Les modifications s’appuient sur une version pour éviter les écrasements simultanés.

## P09 — Règlements clients (validée)

- Liste des clients avec solde restant, filtre des débiteurs, recherche et pagination. Fiche client : factures distinctes, filtre des factures avec dette/payées/partielles/impayées, historique paginé des paiements.
- Depuis une facture ou la fiche client : règlement Tout/Moitié/Autre du reliquat, mode de paiement, observation et confirmation ; montant entier FCFA strictement positif et jamais supérieur au solde. Un règlement ne crée ni vente ni stock ni modification des autres factures.
- L'utilisateur qui encaisse doit disposer des droits clients.view, clients.pay, cash.manage_own et du dépôt de la facture ; caisse d'aujourd'hui ouverte. Il peut encaisser la dette d'un autre vendeur sans acquérir un droit de lecture sur les articles de cette vente.
- Chaque mouvement est lié au paiement et catégorisé « Règlement dette client » dans la caisse du vendeur encaisseur ; distinct de la vente d'origine et de son encaissement initial. Verrouillage transactionnel de la facture et de la caisse, clé idempotente, journal d'audit.
- Reçu REC-AAAA-000001 imprimable : client, facture, montant encaissé, mode, date, caisse, encaisseur, imprimeur, solde avant/après à la date du versement. Les paiements ultérieurs n'altèrent pas les montants historiques du reçu.
- Migration 0013 appliquée au démarrage Docker ; elle élargit les catégories de mouvements de caisse sans effacer les données existantes.

## P10 — Retours clients et avoirs (validée)

- Depuis une fiche de vente : choix des lignes en unités de base, quantités distinctes en bon état / défectueuses, retour de tout le restant en un clic, motif obligatoire, estimation serveur avant confirmation. Quantité cumulée limitée aux articles vendus.
- Les articles en bon état sont réintégrés par un bon d’entrée validé dans le dépôt d’origine (dépôt et produit actifs requis). Les défectueux sont consignés dans l’avoir sans augmenter le stock vendable. Les prix historiques et les remises sont conservés : allocation proportionnelle et arrondis cumulatifs en FCFA, pour retrouver exactement le montant initial après retour intégral.
- Une facture d’origine n’est jamais effacée ni réécrite : avoir AVR distinct, totaux nets et état de retour partiel/complet. Le montant de l’avoir réduit d’abord la dette de cette facture ; l’excédent est remboursé immédiatement dans la caisse ouverte de l’utilisateur encaisseur (mode choisi, contrôle des espèces), sans créer de crédit réutilisable sur d’autres factures. Aucun remboursement si la dette absorbe tout l’avoir.
- Permission sales.return et visibilité de la vente/dépôt obligatoires. Un remboursement requiert cash.manage_own et la caisse du jour. Transactions atomiques, clé idempotente, validation du montant estimé, verrouillage et audit. Les reçus antérieurs conservent leur solde historique.
- Onglet Retours : recherche, filtres, pagination, sommes, fiche de retour et aperçu avant impression ; historique des avoirs et statut sur la vente, montants nets sur les fiches clients et liste de ventes, catégorie « Remboursements clients » dans le journal de caisse.
- Migration 0014 additive : conserve les factures, encaissements, proformas et stocks existants.

## P11 — Tableau de bord et rapports (validée)

- Accueil commercial sur la journée de Bamako, filtres aujourd’hui/hier/avant-hier/7 jours/mois/période (366 jours maximum), vendeur et dépôt. Actualisation automatique toutes les 60 secondes et manuelle.
- Chiffre d’affaires facturé/net des avoirs distinct des encaissements réels (ventes, règlements ultérieurs, remboursements). Crédit initial, dette actuelle totale et solde des factures de la période, états payées/partielles/impayées, proformas et alertes de stock/caisse.
- Valeur actuelle des marchandises : quantité disponible × dernier coût d'achat validé en unité de base (sinon prix d'achat de base du catalogue, ou taux cohérent des conditionnements actifs explicitement tarifés si le prix de base manque), et quantité × prix de vente de base. Valeurs indicatives, prix manquants signalés ; ce n’est pas une valorisation FIFO ou au coût moyen pondéré.
- Marge brute indicative : coûts figés lors de la vente à partir de P11, coûts récupérés lors des retours en bon état, avoirs déduits. Pas de reconstitution fictive des coûts historiques ; marge indisponible pour les périodes comportant des lignes sans coût connu. Ne représente pas le bénéfice net après dépenses.
- Activité de chaque vendeur, ventes et proformas attribuées au créateur, encaissements au caissier ; liens vers les opérations. Rapports des marchandises vendues, ventes, proformas, règlements, avoirs et mouvements de caisse, recherche et pagination, export Excel, aperçu imprimable (PDF via le dialogue d’impression du navigateur).
- Vérifications des droits et dépôts côté serveur, prix d'achat et marge protégés. Les états de paiement et la dette actuelle peuvent évoluer après la date de vente ; la caisse est calculée par date réelle du mouvement.
- Migration 0015 additive, sans effacer ni recalculer les anciennes ventes. Vérifier les chiffres du jour, d’hier et par vendeur, les dettes, le stock, puis les exports et l’affichage mobile.

## P12 — Personnalisation, sauvegardes et préparation production (validée)

- Le menu de navigation défile indépendamment du contenu ; en-tête, pied de sidebar et topbar restent visibles. Le mode POS conserve son interface plein écran.
- POS et proformas : sélection rapide des produits en liste ou en cartes, choix mémorisé sur le navigateur, prix/unité et quantité disponible lisibles, sans changer les règles de stock et les permissions.
- Finitions mobiles : les fenêtres de saisie conservent le titre et le bouton de fermeture lors du défilement ; les bons et factures alignent montants et quantités sans découper les chiffres à l’écran ; les tableaux exceptionnellement larges défilent indépendamment de la feuille, sans modifier le format d’impression. Les filtres et commandes des rapports sont disposés de manière compacte.
- Accueil vendeur personnel : raccourcis vers les opérations autorisées, état de sa caisse, ventes, crédits, règlements et proformas par période. Le serveur limite les indicateurs aux opérations de l’utilisateur connecté ; l’accueil propriétaire reste inchangé.
- **Photo de profil** : chaque compte peut ajouter, modifier ou retirer son propre avatar, visible dans le profil et la barre supérieure. Sans photo, les initiales sont affichées. JPEG, PNG ou WebP fixe (5 Mo, 24 mégapixels maximum), recadrage carré automatique en JPEG 256 × 256 sans métadonnées. Accès authentifié et privé, stockage PostgreSQL et sauvegardes incluses (migration 0020 additive).
- **Mon profil**, accessible depuis le menu du compte par tout utilisateur connecté : nom, prénom, email facultatif, téléphone, identifiant/rôle en lecture seule, date de connexion et état de la 2FA. Changement de mot de passe avec ancien mot de passe, confirmation, validations Django, limitation des tentatives, audit et invalidation des autres sessions. Les réglages de sécurité et droits administratifs ne sont pas modifiables via ce profil.
- Paramètres **Entreprise / Documents et impression / Sauvegardes** : logo, nom, coordonnées, NIF et RCCM facultatifs, en-tête importé PNG/JPEG (horizontal, 2 Mo maximum), texte de pied de page, écritures standard ou grandes, aperçu modèle.
- Format A4/A5 portrait par défaut et choix modifiable dans chaque aperçu. Les documents continuent à afficher les références, les données métier et l’utilisateur connecté qui imprime. Pour un rapport large comportant de nombreuses colonnes, privilégier A4. Les documents réimprimés utilisent la personnalisation actuelle.
- Migrations 0016 et 0017 additives ; les paramètres précédents restent valides et les documents n’altèrent pas les stocks/caisses.
- Sauvegarde PostgreSQL custom automatique toutes les 24 h pendant que Docker fonctionne, première sauvegarde au démarrage après les migrations. Archivage et téléchargement propriétaire, déclenchement manuel depuis les paramètres, journal d’audit. Au plus 60 copies et environ 30 jours de conservation. Les archives sont dans le volume local privé `backup_data`, hors Git ; téléchargez régulièrement une copie vers un support séparé. Les sauvegardes ne sont pas chiffrées au niveau du fichier : protégez les volumes, les téléchargements et le poste.
- Restauration sûre vers une nouvelle base PostgreSQL, jamais par écrasement de la base opérationnelle. Procédure ci-dessous. Conserver séparément la clé `DJANGO_SECRET_KEY` et les secrets PostgreSQL dans un emplacement sûr ; ils ne sont pas inclus dans les archives.
- Styles communs et styles par module séparés dans `frontend/src/styles/` ; les écrans React et leurs CSS spécifiques sont chargés à la demande. Docker local sert le build Vite optimisé plutôt que le serveur de développement.
- Accès réseau local optionnel avec `compose.lan.yaml` : téléphone ou autre PC sur le même réseau privé, données partagées sur le PC hôte, sans ouvrir PostgreSQL ni Django directement.
- PWA installable via le navigateur avec HTTPS de confiance ou localhost : fichiers statiques versionnés, écran de secours hors connexion, état de connexion, bouton d’installation selon le navigateur et mise à jour non forcée. Pas de cache des données commerciales ni de file de transactions hors serveur : les ventes, crédits et mouvements exigent une connexion au serveur.
- Préparation du déploiement WSGI Gunicorn + Nginx et assets Vite compilés, cookie sécurisé et contrôle des origines HTTPS. Les API commerciales ne sont pas mises en cache. Le déploiement public doit être validé sur l'infrastructure cible.

## P13 — Recette finale et recouvrement (développement validé)

- Menu **Débiteurs** du propriétaire et des vendeurs avec le droit de consulter les clients : total à recouvrer, nombre de débiteurs et de factures, recherche, détail des factures non soldées et règlements séparés. Un vendeur voit les créances des dépôts auxquels il a accès ; l'encaissement exige les droits de règlement et une caisse ouverte.
- Centre de notifications : alertes de stock et de caisse détaillées, onglets Non lues / Lues, compteur des non lues, lecture individuelle et marquage de toutes les alertes accessibles. L’historique des lectures est personnel et conservé après résolution ; une lecture ne résout ni une alerte de stock ni un écart de caisse. Les réponses restent limitées aux permissions du compte.
- Affichage/masquage indépendant des mots de passe à la connexion, au changement obligatoire, dans le profil et dans les formulaires employés.
- Accès direct à **Mon profil** en bas de la barre latérale, pour tous les comptes. Installation de la PWA depuis **Paramètres / Application** (propriétaire), **Mon profil / Application** (tous les comptes) ou le menu du compte ; les instructions du navigateur sont proposées lorsque le bouton d’installation native n’est pas disponible.
- PWA : un échec ponctuel de la vérification serveur est retesté avant de signaler l'indisponibilité ; la connexion est revérifiée au retour sur l'application. L’écran de secours reste neutre pour le réseau local et la production. Pas de nouvelles écritures hors serveur.
- Formulaire de connexion compact sur les écrans de faible hauteur, avec défilement naturel pour les étapes de sécurité et les petits écrans.
- **Paramètres / Connexion** : le propriétaire peut choisir, remplacer ou retirer une photo de boutique en plein écran (JPEG, PNG ou WebP fixe, 5 Mo, 24 mégapixels maximum). Elle est optimisée en JPEG et ses métadonnées sont supprimées. Cette photo est visible avant authentification : ne pas importer de document confidentiel. Elle est sauvegardée dans PostgreSQL (migration 0018 additive).
- Suivre la [recette P13](docs/RECETTE-P13.md) avant toute installation commerciale. Sur le PC de recette : 108 tests PostgreSQL (concurrence incluse), 10 tests UI et 6 tests PWA réussis sur la version validée du 25/12/2026 ; restauration réelle validée avec contrôle des tables ventes, produits, clients et utilisateurs ; HTTPS et recette visuelle des derniers ajustements restent à confirmer.

### Socle P01 conservé

- Django 5.2 / PostgreSQL 17, React / TypeScript / Vite, Docker Compose.
- Connexion propriétaire, protection CSRF, sessions, contrôle des tentatives, TOTP obligatoire.
- Première connexion : ajouter la clé TOTP dans une application d'authentification, puis saisir le code de six chiffres ; conserver les huit codes de secours affichés une seule fois.
- Nom du logiciel, nom de l'entreprise, téléphone, adresse et logo PNG/JPEG modifiables.
- Tableau de bord initial, sidebar rétractable, mobile responsive, thème clair/sombre/automatique.
- Journal des connexions et modifications d'identité.

Les indicateurs commerciaux sont calculés depuis les données réelles. Voir la [feuille de route](docs/ROADMAP.md).

### Contrôles de saisie commerciale

Les écrans de vente, conversion de proforma, règlement client et règlement fournisseur affichent le montant maximum autorisé et bloquent les dépassements. Le POS cumule les quantités de toutes les lignes d'un même produit en unité de base, conditionnements inclus. Les proformas restent sans réservation de stock ; la conversion vérifie les disponibilités. Le serveur contrôle à nouveau les limites lors de la transaction, y compris avec plusieurs vendeurs. Les espèces reçues au comptant peuvent être supérieures au total uniquement pour calculer la monnaie à rendre : seul le montant de la facture est encaissé.

## Démarrage local — Windows PowerShell

Prérequis : Git, Python et Docker Desktop démarré.

```powershell
git clone https://github.com/hamapixel/emostock.git
cd emostock
git switch main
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
git switch main
git pull --ff-only origin main
docker compose up -d --build
git rev-parse HEAD
git rev-parse origin/main
```

Les deux derniers SHA doivent être identiques si aucune modification locale n'est en attente. Les données PostgreSQL sont conservées dans le volume `pgdata`. Ne pas exécuter `docker compose down -v` sauf pour effacer volontairement la base.

## Accès depuis un téléphone ou un autre PC (réseau local privé)

Le PC qui héberge Docker doit rester allumé. Les appareils utilisent les mêmes comptes, stocks, factures et caisses sur ce serveur ; aucun accès Internet n'est nécessaire tant que le réseau local et Docker fonctionnent. Le réseau doit être privé et de confiance.

Dans PowerShell, sur le PC hôte :

```powershell
ipconfig
# Exemple uniquement : remplacer par l'adresse IPv4 de la carte Wi-Fi/Ethernet active.
$env:LAN_IP = "192.168.1.23"
docker compose -f compose.yaml -f compose.lan.yaml up -d --build --wait
```

Connecter le téléphone ou l'autre ordinateur au même réseau, puis ouvrir `http://192.168.1.23:8085` (remplacer l'IP et le port par les vôtres). Le PC hôte peut toujours utiliser `http://127.0.0.1:8085`. Si Windows bloque le port, autoriser TCP 8085 uniquement depuis le sous-réseau local et sur le profil réseau privé, sans désactiver le pare-feu. Par exemple, dans PowerShell administrateur (adapter le port si nécessaire) :

```powershell
New-NetFirewallRule -DisplayName "EMOSTOCK LAN" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8085 -Profile Private -RemoteAddress LocalSubnet
```

Si l'adresse du PC change, actualiser `LAN_IP` et relancer la composition. Pour revenir au mode strictement local (depuis le même dossier) : `docker compose -f compose.yaml up -d --wait`. Le volume PostgreSQL reste inchangé.

HTTP sur le réseau local convient à une validation sur un réseau privé isolé ; les identifiants et les données ne sont pas chiffrés en transit. Pour l'utilisation commerciale depuis plusieurs appareils, configurer HTTPS avec un certificat de confiance. L'installation PWA et son service worker requièrent un contexte sécurisé (HTTPS ou localhost). En cas d'arrêt du serveur ou de perte du Wi-Fi, les écritures ne peuvent pas être enregistrées ; aucune synchronisation hors serveur n'est encore fournie. Ne pas rediriger le port 8085 depuis Internet.

## Démarrage sécurisé sur le PC seul (Windows)

Pour travailler uniquement sur le PC hébergeur, utilisez le mode local HTTPS, indépendant de l'adresse Wi-Fi. Depuis le dépôt avec Docker Desktop démarré et le fichier `.env` configuré :

```powershell
# Première installation / après mise à jour :
.\ops\start-local.ps1 -Build
# Si les images sont déjà construites et les conteneurs arrêtés :
.\ops\start-local.ps1
```

Ouvrez **https://localhost:8443**. Après un démarrage réussi, les services utilisent `restart: unless-stopped` : si vous les laissez actifs, ils redémarrent avec le moteur Docker, sans reconstruire les images et sans détecter une adresse Wi-Fi. En cas d'arrêt manuel, relancez le script sans `-Build`. Docker Desktop doit être démarré ; son démarrage automatique avec Windows est un réglage distinct.

Le mode local ne publie que le port HTTPS sur 127.0.0.1. Aucun Internet n'est nécessaire après installation (images disponibles), mais le serveur Docker doit fonctionner. Il réutilise les données, sauvegardes et l'autorité de certification du mode LAN, y compris le volume `lan_tls_data`. Pour un premier certificat, suivre les instructions de confiance ci-dessous en remplaçant `compose.lan-secure.yaml` par `compose.local-secure.yaml`. Ne pas ignorer les alertes de certificat.

Pour accéder depuis un téléphone ou un autre ordinateur, basculer avec `.\ops\start-lan.ps1`. Pour revenir au PC seul, relancer `.\ops\start-local.ps1`. Les deux modes utilisent le même projet Compose et la même base ; ne pas les démarrer comme deux projets distincts. Ils ne modifient ni le déploiement Coolify ni les volumes.

## Réseau local sécurisé et PWA (Windows / Android / iOS)

Le mode HTTP précédent reste limité à la recette sur un réseau privé de confiance. Pour une installation réelle, utiliser la composition de production avec le proxy TLS local. Cette option nécessite Docker Compose 2.24+ et conserve les volumes existants. Depuis le dépôt, sous PowerShell Windows (Docker Desktop démarré et `.env` configuré) :

```powershell
# Première installation ou mise à jour des images, avec Internet si nécessaire :
.\ops\start-lan.ps1 -Build
# Démarrages suivants, même sans Internet (images déjà disponibles) :
.\ops\start-lan.ps1
```

Le script sélectionne l'IPv4 utilisable de la carte Wi-Fi et configure LAN_IP, HTTPS, les hôtes Django et les origines CSRF pour cette session PowerShell. Il ne modifie pas `.env`, ne change pas les règles du pare-feu et ne supprime aucun volume. Si votre carte s'appelle autrement, ajouter `-InterfaceAlias "Ethernet"` (ou son nom exact). Si plusieurs IPv4 sont présentes, ajouter `-LanIp "192.168.1.21"` avec l'une des adresses réellement affectées à la carte. Si aucune IPv4 utilisable n'est disponible, le script s'arrête au lieu de publier le service sur toutes les interfaces. Le port est 8443 par défaut (option `-HttpsPort`). Si la politique PowerShell bloque le script, vérifier son contenu et utiliser une politique autorisée pour ce script, sans désactiver globalement la protection.

Nginx (1.28) résout dynamiquement le service `backend` via le DNS interne Docker ; la recréation de Django ne doit plus laisser le frontend bloqué sur une ancienne IP interne. Le frontend attend le backend sain, et la passerelle attend le frontend sain. La disponibilité est vérifiée par Compose ; vérifier ensuite HTTPS sur les appareils. Pour diagnostiquer dans la même session :

```powershell
docker compose -f compose.production.yaml -f compose.lan-secure.yaml ps
docker compose -f compose.production.yaml -f compose.lan-secure.yaml logs --tail 40 backend frontend gateway
```

**Adresse stable recommandée en boutique :** réserver l'IPv4 du PC serveur dans le DHCP du routeur (sur la même carte réseau). L'application installée via IP conserve cette adresse. Ne pas choisir arbitrairement une IP statique ; une réservation évite les conflits. Après un changement de réseau (par exemple passage du routeur à un partage de connexion), relancer le script et utiliser l'adresse affichée, puis réinstaller la PWA si nécessaire. La même autorité CA est conservée tant que le volume `lan_tls_data` reste intact. Installer de préférence la PWA du PC hôte depuis `https://localhost:8443`. Le script est un démarrage LAN : il nécessite une interface réseau active ; il ne configure ni un service de démarrage Windows ni un mode hors serveur.

Caddy crée sa propre autorité locale dans le volume privé `lan_tls_data`. Les appareils ne la connaissent pas initialement : **ne pas ignorer les avertissements du navigateur**. Extraire uniquement le certificat public de cette autorité depuis Docker après la première création :

```powershell
docker compose -f compose.production.yaml -f compose.lan-secure.yaml cp gateway:/data/caddy/pki/authorities/local/root.crt "$env:TEMP\emostock-lan-root.crt"
```

Vérifier l’origine du certificat (il doit venir de votre propre conteneur). Sur le PC, importer ce certificat dans les autorités de confiance de votre compte Windows si vous acceptez de faire confiance à cette autorité locale : `certutil -user -addstore Root "$env:TEMP\emostock-lan-root.crt"`. Sur Android ou iOS, transférer **uniquement le certificat public** sur un appareil de confiance, puis l’importer comme autorité CA dans les réglages système ; sur iOS activer aussi sa confiance complète dans Réglages > Général > Informations > Réglages des certificats. Les menus exacts dépendent du système et certains appareils administrés bloquent les CA locales. Ne jamais partager les clés privées de Caddy ni installer une autorité obtenue auprès d’un tiers. Protéger le PC et ses volumes ; retirer cette autorité des appareils si le serveur est retiré ou compromis.

Accéder ensuite à `https://localhost:8443` sur le PC ou `https://192.168.1.21:8443` sur le téléphone (adapter à LAN_IP). Caddy sélectionne le certificat de LAN_IP en l'absence de SNI, nécessaire pour les connexions HTTPS par IP à travers Docker. Utiliser localhost plutôt que 127.0.0.1 pour la connexion locale HTTPS ; une connexion TLS par IP sans SNI reçoit le certificat de LAN_IP. Ne pas désactiver la validation du certificat. Pour contrôler la configuration : `docker compose -f compose.production.yaml -f compose.lan-secure.yaml exec gateway caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile`. Vérifier qu'aucun avertissement de certificat n'apparaît. Installer via le menu du compte si le navigateur propose l’installation, ou via « Ajouter à l’écran d’accueil » dans le navigateur. Autoriser TCP 8443 dans le pare-feu Windows uniquement sur réseau privé, sous-réseau local, si nécessaire ; aucune redirection Internet. Les ports du backend, de la base et du frontend HTTP ne sont pas publiés dans cette composition.

Le service worker conserve uniquement du code JS/CSS public et une page statique de secours. Il ne conserve pas les clients, sessions, factures, stocks, sauvegardes ou paiements. Les mises à jour attendent la fermeture des anciens onglets pour ne pas interrompre le POS. En cas de perte du serveur, le bandeau de connexion s’affiche ; la vente n'est jamais rejouée automatiquement. Si une écriture a été envoyée et que sa réponse est perdue, vérifier l’historique avant toute nouvelle saisie. Internet coupé mais serveur accessible sur le Wi-Fi : toutes les opérations restent utilisables. Appareil réellement isolé du serveur : aucune écriture commerciale hors ligne n’est validée.

Pour revenir au mode de recette HTTP, relancer la composition initiale (`docker compose -f compose.yaml -f compose.lan.yaml up -d --build --wait --remove-orphans`) sans supprimer les volumes. Les sessions HTTPS et HTTP restent distinctes.

## Tests

```powershell
docker compose exec backend python manage.py check
docker compose exec backend python manage.py test core
docker compose exec frontend npm run build
docker compose exec frontend npm run test:pwa
docker compose exec frontend npm run test:ui
```

Pour tester le mode LAN sécurisé déjà démarré avec `ops/start-lan.ps1` (sans basculer le serveur en HTTP ni modifier `DJANGO_DEBUG`) :

```powershell
docker compose -f compose.production.yaml -f compose.lan-secure.yaml exec backend python manage.py test core
```

Le lanceur de tests isole les requêtes HTTP du client Django et les répertoires de sauvegarde dans le processus de test. Les tests de sécurité réactivent explicitement la redirection HTTPS pour la vérifier. La configuration du serveur reste inchangée ; la base PostgreSQL de test est séparée de la base active. Ne pas lancer les tests frontend dans le conteneur Nginx de production (Node n’y est pas installé).

La composition par défaut est un environnement de **développement local**, exposé sur 127.0.0.1. Ne pas exposer Django runserver ni Vite preview sur Internet.

## Sauvegardes et restauration (Windows PowerShell)

1. Ouvrir **Paramètres → Sauvegardes** après le démarrage de Docker. Attendre la première copie, ou demander une sauvegarde manuelle. La copie est effectuée par le service `backup` ; actualisation toutes les cinq secondes. Une demande dans la minute suivant une copie réussie est ignorée par le service pour éviter les doublons.
2. Télécharger régulièrement une archive `emostock-AAAAMMJJTHHMMSSZ.dump` et la copier sur un support physique séparé ou un stockage privé chiffré. Ne pas publier d’archive, de clé secrète ni de fichier .env. L'arrêt du PC ou de Docker interrompt les sauvegardes planifiées.
3. Vérifier les journaux si la sauvegarde échoue :

```powershell
docker compose ps
docker compose logs --tail 80 backup
```

Si une ancienne copie du script sous Windows a des fins de ligne CRLF, le message `set: line 3: illegal option` apparaît. Mettre Git à jour : `.gitattributes` impose LF sur les scripts shell. Redémarrer ensuite le service : `docker compose restart backup`. Vérifier avec `git ls-files --eol ops/backup.sh` (attendu : `i/lf w/lf`).

**Restaurer une copie vers une NOUVELLE base** (pas de suppression de la base actuelle). Effectuer cette opération sur le serveur en tant que propriétaire, uniquement à partir d'une archive EMOSTOCK de confiance. Choisir un nom libre, par exemple `emostock_restauree`. Ne jamais importer une archive tierce non vérifiée. Si la copie a été téléchargée sur un support externe, recopier d'abord le fichier dans le volume via `docker compose cp` (adapter le vrai nom).

```powershell
docker compose exec backup ls -lt /backups
# Exemple : remplacer par le vrai nom de l'archive :
docker compose exec backup sh /ops/backup.sh restore emostock-20261225T150000Z.dump emostock_restauree
```

La commande échoue si le nom de la base cible existe, si c’est la base active ou si l’archive est invalide ; elle ne touche pas la base actuelle. Après succès, contrôler le contenu dans la nouvelle base avant toute bascule. Les sessions de la base restaurée sont invalidées. Si l’archive est antérieure à P12, les migrations seront exécutées au démarrage.

Pour basculer volontairement :

```powershell
docker compose stop frontend backend backup
notepad .env
# Modifier uniquement POSTGRES_DB=emostock_restauree
# Conserver DJANGO_SECRET_KEY, POSTGRES_USER et POSTGRES_PASSWORD d’origine.
docker compose up -d --build --wait
```

L'ancienne base reste dans le même volume PostgreSQL : remettre l'ancien POSTGRES_DB pour revenir à celle-ci. Ne jamais exécuter `docker compose down -v` (cela efface les bases et les copies locales).

## Préparation à la production

Le fichier autonome `compose.production.yaml` utilise PostgreSQL, Gunicorn, Nginx et le service de sauvegarde. Il ne publie que le port HTTP de Nginx sur **127.0.0.1**, prévu derrière un proxy HTTPS de confiance installé sur le même serveur. Sur un VPS, le proxy doit terminer TLS, préserver le Host public, et transmettre vers ce port local. Ne pas publier directement le conteneur backend. La passerelle Nginx interne écrase le protocole transmis avec HTTPS ; ne pas l'exposer directement en HTTP sur Internet.

Dans .env, ajouter avec le domaine réel :

```dotenv
DJANGO_PROD_ALLOWED_HOSTS=emostock.exemple.ml,backend
DJANGO_PROD_CSRF_ORIGINS=https://emostock.exemple.ml
APP_PORT=8085
```

Utiliser un nom de domaine réellement contrôlé, HTTPS valide et une clé Django robuste générée à l'installation. Sur un serveur distinct, préparer la configuration et démarrer :

```bash
docker compose -f compose.production.yaml up -d --build --wait
docker compose -f compose.production.yaml ps
docker compose -f compose.production.yaml logs --tail 80 backup
docker compose -f compose.production.yaml exec backend python manage.py check --deploy
```

Les contrôles de santé Docker vérifient aussi le frontend via l'API et le service de sauvegarde (activité récente, dernier statut réussi et existence d'une archive non vide). Un statut `unhealthy` doit déclencher une vérification des logs, pas une suppression des volumes. Un contrôle de santé n'est pas une preuve de restauration ; tester une restauration isolée et conserver une copie externe. Les avertissements Django W005/W021 (HSTS sous-domaines et préchargement) sont intentionnels pour une installation compatible réseau local ; ne les activer qu'après vérification de l'ensemble du domaine HTTPS.

Le fichier de production est distinct du développement ; ne pas lancer les deux configurations simultanément sur les mêmes ports/volumes. Pour convertir une installation existante, sauvegarder puis arrêter les services de développement avant de démarrer la composition de production. Vérifier la connexion propriétaire, permissions, ventes, caisse, pièces jointes, impression, sauvegarde/restauration d'essai et comportement HTTPS sur le vrai serveur. Aucune publication publique n’est effectuée automatiquement. Les commandes de gestion sur le serveur de production doivent inclure `-f compose.production.yaml`.

### Récupération 2FA (administration serveur uniquement)

Utiliser d'abord un code de secours. En cas de perte de tous les codes :

```powershell
docker compose exec backend python manage.py reset_owner_2fa NOM_UTILISATEUR
```

Cette opération exige une confirmation et invalide les sessions pour réinscrire le propriétaire. Ne jamais partager la clé TOTP, les codes de secours, la base de données ou le fichier .env. La clé de chiffrement de la 2FA est dérivée de DJANGO_SECRET_KEY : la conserver avec les sauvegardes.

## Vérifications de P01 à P13

- Django check, migrations et tests unitaires de connexion, CSRF, blocage, TOTP, codes de secours, permissions et personnalisation.
- TypeScript et build Vite.
- Vérification visuelle sur navigateur et Docker/PostgreSQL à finaliser sur le poste du propriétaire.
- P02 : connexion employé active après changement obligatoire du mot de passe temporaire. Le propriétaire conserve la 2FA ; les employés utilisent leur identifiant et mot de passe.

## P14 — Approvisionnement et maintenance du catalogue

- Dans Catalogue / **Conditionnements et tarifs**, sélectionner les produits sur plusieurs pages (jusqu’à 1 000 par lot) du même type d’unité de base, puis choisir le type (ou un libellé personnalisé) et saisir le coefficient commun. L'option « Ignorer les produits possédant déjà ce conditionnement » permet de créer uniquement les définitions manquantes, sans écraser les prix ni les coefficients existants. Les prix communs sont facultatifs ; un carton sans prix d’achat explicite propose le prix de base multiplié par son coefficient.
- **Maintenance Excel** : exporter les produits actifs existants (jusqu’à 10 000 lignes, ou tranches de 300 produits) ou télécharger le modèle vide. La référence de produit identifie une fiche existante ; l'identifiant du conditionnement doit rester inchangé. Les actions AJOUTER, MODIFIER et BASE permettent respectivement de créer un conditionnement, d'actualiser les tarifs/codes-barres du conditionnement et d'actualiser ceux de l'unité de base. Les cellules vides conservent les valeurs ; `EFFACER` efface explicitement un prix ou un code-barres, zéro est un prix valide. Aucun archivage implicite ni mouvement de stock. L'ancienne fonction d'import de nouveaux produits reste distincte (200 produits par lot).
- Aperçu détaillé, erreurs et avertissement de vente sous le coût catalogue, puis validation atomique ; le serveur revalide droits, doublons et état du catalogue. Tout changement constaté entre l'aperçu et la validation oblige à revérifier le lot. Journalisation des modifications. Dans la fiche produit, le bouton **Modifier** d'un conditionnement permet de corriger son libellé ou son coefficient sans saisir un autre nom : le serveur archive automatiquement l'ancienne définition et crée une nouvelle version active, avec un nouvel identifiant. Un code-barres conservé est transféré à la nouvelle version ; un même libellé actif ou code-barres ne peut pas être utilisé deux fois. Les anciens documents et le stock restent inchangés. Un brouillon qui utilise un identifiant archivé doit sélectionner le nouveau conditionnement ; une proforma enregistrée conserve sa conversion d'origine. Pour modifier uniquement un tarif, aucune nouvelle version n'est créée. La maintenance Excel reste limitée aux changements de tarifs/codes-barres et aux ajouts. La migration 0021 préserve les données ; effectuer une sauvegarde avant mise à jour (un retour à l'ancienne contrainte d'unicité exige de restaurer la sauvegarde si plusieurs versions du même libellé existent).
- Dans la saisie d’un bon de commande ou achat direct, le bouton Conditionnement crée un conditionnement du produit sélectionné sans quitter la saisie (droits produits.view et products.edit requis). Le scanner clavier ou la saisie du code-barres exact sélectionne l'unité correspondante et ajoute une unité de ce conditionnement par scan. Si le même produit est déjà saisi dans une autre unité, regrouper manuellement dans une unité commune.
- La réception d’une commande commence sans quantité présélectionnée. Saisir les quantités réelles ou utiliser Tout réceptionner explicitement ; les quantités en attente réservent le reliquat de réception. Le serveur bloque les dépassements, les stocks et les dettes ne changent qu'à la validation. Les paiements restent limités au total ou au reliquat.
- Recette de volume : création de 10 000 références sur base de test, import et validation de 10 000 conditionnements en un fichier, recherche paginée et absence de stock créé. Ce test automatique ne remplace pas une mesure de performance réelle sur PostgreSQL/Docker et les appareils de la boutique.

## P15 — Livraison sur VPS Coolify (configuration préparée)

Pour une entreprise hébergée, utiliser le fichier autonome `compose.coolify.yaml`, sans port d’hôte ni proxy LAN. Coolify/Traefik affecte le domaine HTTPS au service frontend sur son port interne 8080. Les mêmes versions des applications, les volumes PostgreSQL et la séparation des sauvegardes sont conservés ; cadence par défaut 2 h. Le fichier `compose.production.yaml` et le mode LAN restent inchangés.

Voir [P15 — Déploiement commercial](docs/DEPLOIEMENT-P15.md) pour l'installation, les secrets, la copie chiffrée externe (rclone crypt), la recette HTTPS, les restaurations et la livraison. Voir également [Vérifications de sécurité](docs/SECURITE.md) pour les contrôles de session, dépendances et limites de la recette. Aucun déploiement ni stockage externe n'est configuré automatiquement ; effectuer la recette réelle avant de publier v1.0.0.
