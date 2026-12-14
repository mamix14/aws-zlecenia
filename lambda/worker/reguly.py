"""Reguły biznesowe wariantu Zamówienia — czysta funkcja, bez AWS.

Moduł wywołują: Lambda przetwarzająca (lambda/worker/handler.py), testy lokalne
(tests/) i kontener HTTP (app/). Każde zlecenie oceniane jest względem tej samej,
stałej migawki dostępności — zlecenia nie zmniejszają stanu magazynu.
"""

# Migawka dostępności (lab. 6): sztuki na produkt.
DOSTEPNOSC = {"SKU-A": 5, "SKU-B": 2}

# Kody przyczyn (pole result.reason)
IN_STOCK = "IN_STOCK"            # ilość <= dostępność -> APPROVED
OUT_OF_STOCK = "OUT_OF_STOCK"    # ilość > dostępność  -> REJECTED
UNKNOWN_SKU = "UNKNOWN_SKU"      # produkt spoza migawki -> REJECTED


def decide(sku, quantity, dostepnosc=None):
    """Zwraca {"decision": APPROVED|REJECTED, "reason": kod przyczyny}."""
    stan = DOSTEPNOSC if dostepnosc is None else dostepnosc
    if sku not in stan:
        return {"decision": "REJECTED", "reason": UNKNOWN_SKU}
    if quantity <= stan[sku]:
        return {"decision": "APPROVED", "reason": IN_STOCK}
    return {"decision": "REJECTED", "reason": OUT_OF_STOCK}
