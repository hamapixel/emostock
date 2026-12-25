from decimal import Decimal

def display_quantity(quantity, unit_code, packages):
    """Return one exact display unit. A non-exact largest eligible pack => base unit.
    The caller must retain historical prices and totals; no amount is calculated here.
    packages: iterable of (label, coefficient).
    """
    quantity=Decimal(str(quantity))
    eligible=[(label,Decimal(str(factor))) for label,factor in packages if Decimal(str(factor))>0 and Decimal(str(factor))<=quantity]
    if eligible:
        label,factor=max(eligible,key=lambda pair:pair[1])
        if quantity % factor == 0:
            return label,quantity/factor
    return unit_code,quantity
