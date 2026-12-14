"""Testy interfejsu HTTP kontenera: ta sama decyzja co moduł reguł, wersja w odpowiedzi, 400."""
import os
import sys
import unittest

TU = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(TU, "..", "lambda", "worker"))
sys.path.insert(0, os.path.join(TU, "..", "app"))
import reguly  # noqa: E402
import serwer  # noqa: E402


class TestSerwer(unittest.TestCase):
    def test_ta_sama_decyzja_co_modul(self):
        for sku, q in [("SKU-A", 5), ("SKU-A", 6), ("SKU-B", 2), ("SKU-X", 1)]:
            kod, odp = serwer.obsluz_decide({"sku": sku, "quantity": q})
            self.assertEqual(kod, 200)
            self.assertEqual({k: odp[k] for k in ("decision", "reason")}, reguly.decide(sku, q))

    def test_odpowiedz_zawiera_wersje(self):
        _, odp = serwer.obsluz_decide({"sku": "SKU-A", "quantity": 1})
        self.assertEqual(odp["version"], serwer.APP_VERSION)
        self.assertIn("commit", odp)

    def test_bledne_wejscie_400(self):
        for body in [{"sku": "SKU-A", "quantity": 0}, {"sku": "", "quantity": 1},
                     {"sku": "SKU-A", "quantity": True}, ["x"]]:
            self.assertEqual(serwer.obsluz_decide(body)[0], 400)


if __name__ == "__main__":
    unittest.main()
