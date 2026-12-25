"""Centralized permission catalogue. Future modules must call has_permission on the server."""

CATALOG = [
    ("Catalogue", [("products.view","Consulter les produits"),("products.create","Créer des produits"),("products.edit","Modifier les produits"),("products.import","Importer les produits"),("products.archive","Archiver les produits"),("prices.purchase.view","Voir les prix d'achat"),("prices.purchase.edit","Renseigner les prix d'achat"),("prices.sale.edit","Modifier les prix de vente")]),
    ("Stocks", [("stock.view","Consulter les stocks"),("stock.entry","Saisir des entrées"),("stock.exit","Saisir des sorties"),("stock.transfer","Gérer les transferts"),("stock.inventory","Saisir les inventaires"),("stock.validate","Valider les mouvements et inventaires"),("stock.warehouses.manage","Gérer les dépôts"),("stock.threshold.edit","Modifier les seuils par dépôt")]),
    ("Achats", [("suppliers.view","Consulter les fournisseurs"),("suppliers.manage","Gérer les fournisseurs"),("purchases.view","Consulter les achats"),("purchases.create","Créer les achats et commandes"),("purchases.receive","Réceptionner et valider"),("purchases.pay","Régler les fournisseurs")]),
    ("Ventes et clients", [("sales.create","Effectuer des ventes"),("sales.view_own","Consulter ses ventes"),("sales.view_all","Consulter toutes les ventes"),("sales.discount","Appliquer des remises"),("quotes.manage","Créer et convertir les proformas"),("clients.view","Consulter les clients et leurs dettes"),("clients.create","Créer des clients"),("clients.edit","Modifier les clients"),("clients.pay","Encaisser les règlements clients"),("sales.return","Effectuer des retours"),("sales.cancel","Annuler les ventes"),("documents.print","Imprimer les documents")]),
    ("Caisse et rapports", [("cash.manage_own","Gérer sa caisse"),("cash.view_all","Consulter toutes les caisses"),("cash.close_all","Clôturer exceptionnellement une autre caisse"),("cash.expense","Enregistrer les dépenses"),("cash.adjust_own","Effectuer des apports et retraits de caisse"),("reports.view","Consulter les rapports"),("reports.profits","Voir les bénéfices"),("reports.export","Exporter les rapports"),("staff.activity","Consulter les activités des employés")]),
]
ALL_PERMISSIONS = frozenset(key for _,group in CATALOG for key,_ in group)
ROLE_DEFAULTS = {
    "admin": sorted(ALL_PERMISSIONS),
    "seller": ["products.view","stock.view","sales.create","sales.view_own","quotes.manage","clients.view","clients.create","clients.pay","documents.print","cash.manage_own"],
    "warehouse": ["products.view","products.create","stock.view","stock.entry","stock.exit","stock.transfer","stock.inventory","purchases.view","purchases.receive","documents.print"],
}

def user_permissions(user):
    if not user.is_authenticated or not user.is_active:
        return []
    if user.is_superuser:
        return ["*"]
    profile = getattr(user, "employee", None)
    return sorted(set(profile.permissions) & ALL_PERMISSIONS) if profile else []

def has_permission(user, key):
    """No unknown rights; only owners bypass known commercial permissions."""
    if key not in ALL_PERMISSIONS:
        return False
    rights = user_permissions(user)
    return "*" in rights or key in rights
