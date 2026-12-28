# Vérifications de sécurité — recette du 28 décembre 2026

Cette recette locale ne remplace pas un audit d'intrusion indépendant ni les
contrôles du VPS réel avant mise en service.

## Protection des sessions commerciales

L'interface SPA lie ses appels API à un identifiant opaque de la session Django,
distinct du cookie d'authentification et conservé uniquement en mémoire.
Si un autre onglet change de compte ou si la session expire, les anciennes
requêtes portant cet identifiant sont refusées avant la vue métier. L'ancien
onglet efface ses brouillons et demande un rechargement. Cette protection ne
remplace ni l'authentification, ni CSRF, ni les permissions et restrictions de
dépôt. Les liens directs de téléchargement restent soumis aux contrôles serveur
existants. Après mise à jour, fermer les anciens onglets et relancer la PWA.

Les tests vérifient notamment la double authentification propriétaire, le
changement de mot de passe et la rotation de session, le refus des écritures
depuis un onglet périmé, les droits du vendeur et le contrôle du dépôt à la
reprise d'une vente. Les API privées ne sont jamais mises en cache par la PWA.

## Dépendances

Les dépendances Python de production (y compris Gunicorn et packaging) ont été
contrôlées avec pip-audit sur les versions épinglées. Le premier relevé signalait
54 avis concernant cryptography, Pillow et Django REST Framework. La version
cryptography 50.0.2 et Pillow 13.0.0 remplacent les anciennes versions. Django
REST Framework, inutilisé (les vues sont des vues Django), est retiré.

Le nouveau relevé laisse un avis Pillow, CVE-2026-137940, pour lequel aucune
version corrigée n'est indiquée. Le chemin concerné est le calcul entier
division/modulo avec ImageMath. EMOSTOCK n'utilise pas ImageMath ; ses imports
d'images sont limités avant décodage à JPEG/PNG (et WebP fixe pour la photo de
connexion), avec contrôle des dimensions et réencodage. Ne pas annoncer zéro
vulnérabilité : suivre les mises à jour Pillow et réexécuter l'audit.

L'audit npm complet et l'audit npm des dépendances de production ne signalaient
aucune alerte lors de la recette. Les résultats peuvent évoluer avec les avis
de sécurité. Scanner aussi les images système Docker avant livraison.

## Recette finale

- Relancer les tests Django dans PostgreSQL (les deux tests de concurrence ne
  peuvent pas être exécutés sous SQLite).
- Relancer les tests UI et PWA, puis la compilation production.
- Exécuter `python manage.py check --deploy` en configuration réelle ; les
  avertissements HSTS sous-domaines/preload sont attendus, non activés sans
  contrôle du domaine parent.
- Vérifier HTTPS, rôles, comptes, absence de ports DB/backend publics, et
  sauvegardes avec restauration isolée sur la véritable instance.
- Réaliser la copie hors serveur chiffrée et tester sa restauration.

Voir [Déploiement P15](DEPLOIEMENT-P15.md). Ne jamais installer les outils
d'audit dans le conteneur de production ni partager les secrets ou dumps.
