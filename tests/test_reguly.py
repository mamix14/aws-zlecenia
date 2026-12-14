"""Testy modułu reguł: granica limitu, przekroczenie, nieznany produkt.

Uruchomienie:  python3 -m unittest discover -s tests -v
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lambda", "worker"))
from reguly import decide  # noqa: E402


class TestReguly(unittest.TestCase):
    def test_granica_limitu_sku_a_zatwierdzona(self):
        self.assertEqual(decide("SKU-A", 5), {"decision": "APPROVED", "reason": "IN_STOCK"})

    def test_granica_limitu_sku_b_zatwierdzona(self):
        self.assertEqual(decide("SKU-B", 2), {"decision": "APPROVED", "reason": "IN_STOCK"})

    def test_przekroczenie_o_jeden_odrzucone(self):
        self.assertEqual(decide("SKU-A", 6), {"decision": "REJECTED", "reason": "OUT_OF_STOCK"})
        self.assertEqual(decide("SKU-B", 3), {"decision": "REJECTED", "reason": "OUT_OF_STOCK"})

    def test_nieznany_produkt_odrzucony(self):
        self.assertEqual(decide("SKU-X", 1), {"decision": "REJECTED", "reason": "UNKNOWN_SKU"})

    def test_wielkosc_liter_ma_znaczenie(self):
        self.assertEqual(decide("sku-a", 1)["reason"], "UNKNOWN_SKU")

    def test_ta_sama_migawka_dla_kazdego_zlecenia(self):
        # kolejne zatwierdzenia nie zmniejszają dostępności
        for _ in range(3):
            self.assertEqual(decide("SKU-B", 2)["decision"], "APPROVED")

    def test_probka_z_s3_daje_odsetki_referencyjne(self):
        sciezka = os.path.join(os.path.dirname(__file__), "..", "dane", "zlecenia.csv")
        import csv
        grupy = {}
        with open(sciezka, newline="") as f:
            for w in csv.DictReader(f):
                d = decide(w["sku"], int(w["quantity"]))["decision"]
                g = grupy.setdefault(w["group"], [0, 0])
                g[0] += 1
                g[1] += d == "REJECTED"
        self.assertEqual(grupy, {"standard": [4, 1], "limit": [4, 3], "retry": [4, 0]})


if __name__ == "__main__":
    unittest.main()
