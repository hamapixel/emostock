# Feuille de route

## Principes permanents
- Une seule entreprise par installation, plusieurs utilisateurs par permissions. Aucun abonnement ni SaaS.
- Interface professionnelle : tableaux desktop, cartes mobile, formulaires horizontaux avec icônes, recherche instantanée, pagination serveur, filtres, détails par opération, mode clair/sombre/auto, confirmations.
- Nom/logo modifiables ; en-têtes de documents importables et polices lisibles, impression A4/A5, auteur et utilisateur connecté imprimeur distincts.
- Transactions décimales exactes, opérations idempotentes, stock par dépôt/unité et journal d'audit.

| Phase | Périmètre |
|---|---|
| P01 (validée) | Fondation, login propriétaire TOTP, UI, identité |
| P02 (validée) | Utilisateurs, rôles, droits, audit |
| P03 (validée) | Produits, catégories, unités, conditionnements, ajout multiligne, import vérifié |
| P04 (validée) | Dépôts, entrées/sorties, transferts, inventaires, alertes |
| P05 (validée) | Fournisseurs, commandes, réceptions, achats, dettes |
| P06 (validée) | Caisse par vendeur, ouverture, clôture, dépenses |
| P07 (validée) | POS plein écran, saisie multiligne et raccourcis, création rapide client/produit, ventes, factures |
| P08 (validée) | Devis/proformas plein écran, saisie multiligne et raccourcis, transformation unique en vente |
| P09 (validée) | Règlements ultérieurs, détail des dettes par facture, reçus |
| P10 (validée) | Retours complets/partiels, état, remboursements, avoirs |
| P11 (validée) | Tableau de bord réel, historique vendeur, valorisation indicative, marge brute, rapports imprimables/PDF et Excel, alertes |
| P12 (validée) | Profil personnel, défilement indépendant, personnalisation documentaire, A4/A5, PWA en ligne, sauvegardes PostgreSQL, restauration non destructive, configuration de production, CSS/JS par module, cartes mobiles harmonisées, PWA versionnée, accès LAN HTTPS optionnel, sélection produits liste/cartes, espace vendeur personnel |

| P13 (développement validé) | Débiteurs par dépôt autorisé, notification détaillée, visibilité des mots de passe, recette finale et tests de concurrence PostgreSQL |

## Règles de recette métier
- Proforma ou commande sans mouvement de stock ; réception validée augmente une fois le stock ; vente validée le réduit une seule fois.
- 1 carton = 100 PCS, 1 PQ = 12 PCS (configurables par produit) : 100 => 1 carton, 200 => 2 cartons, 105 et 108 => PCS, 24 => 2 PQ, 13 => PCS. Pas de décomposition ; montant inchangé.
- Une facture a son propre reliquat et ses paiements. Un remboursement de crédit antérieur augmente l'encaissement du vendeur payeur, pas son chiffre d'affaires ni une nouvelle vente.
- Propriétaire : ventes, montants encaissés, crédits payés, proformas, factures payées/partielles/impayées, retours et caisses par vendeur, aujourd'hui/hier/avant-hier/période, recherche, détails.
- Retour : quantité cumulée limitée à la vente, bon état disponible, défectueux non vendable ; réduction de dette/remboursement et avoir.
- Tests à chaque phase, validation du propriétaire avant fusion.

- Recette P12 : importer un en-tête, vérifier l’aperçu A4/A5 sur desktop/mobile, imprimer un modèle et une vraie facture, télécharger une sauvegarde, restaurer une copie vers une nouvelle base et vérifier les données avant bascule. Tester également le démarrage local sur le build compilé, la navigation et le POS à plusieurs largeurs, puis l’accès LAN depuis un téléphone/autre PC. Tester le serveur HTTPS de production avant accès public.

- Recette finale mobile : vérifier les onglets, cartes, filtres, POS et proformas (sélection, plusieurs lignes, crédit), retours, caisse, réglages, profil, mode nuit, impression A4/A5, à 320/360/390/768 px. Tester la coupure réseau, la reconnexion et l’installation PWA en HTTPS de confiance ; confirmer que les données commerciales ne sont jamais stockées dans Cache Storage.

- P14 (fusionnée) : conditionnements et tarifs, création groupée et maintenance Excel, approvisionnement et validation des réceptions.
- P15 (préparation) : instance dédiée sur VPS Coolify, configuration sans ports publiés, sauvegarde toutes les deux heures, copie externe chiffrée, contrôle public HTTPS, recette client et version v1.0.0 seulement après validation du domaine réel. Voir [DEPLOIEMENT-P15.md](DEPLOIEMENT-P15.md).
