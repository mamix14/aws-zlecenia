#!/usr/bin/env python3
"""Lab 6 — wysyła 12 wierszy próbki do API, zbiera decyzje końcowe, liczy odsetki odrzuceń.

Użycie: python3 skrypty/analiza.py <próbka.csv> <adres API> <plik wyników.csv>
Każdy wiersz dostaje świeże UUID; plik wyników łączy caseId, group i requestId
z decyzją z GET. Każde ID liczone raz, grupowanie po polu group z CSV.
"""
import csv
import json
import sys
import time
import urllib.error
import urllib.request
import uuid

probka, api, wyjscie = sys.argv[1:4]


def http(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(api + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")
    except (urllib.error.URLError, TimeoutError) as e:  # sieć — wiersz zostanie odczytany w kolejnej rundzie
        print(f"  błąd sieci {method} {path}: {e}")
        return 0, {}


with open(probka, newline="") as f:
    wiersze = list(csv.DictReader(f))
print(f"Próbka: {len(wiersze)} wierszy")

for w in wiersze:
    w["requestId"] = str(uuid.uuid4())
    kod, _ = http("POST", "/requests", {"requestId": w["requestId"], "scenario": w["scenario"],
                                         "payload": {"sku": w["sku"], "quantity": int(w["quantity"])}})
    w["post"] = kod
    print(f"POST {w['caseId']} {w['group']:8} {w['requestId']} -> {kod}")

print("\nOdczyt stanu co 10 s (transient_once wraca do kolejki po visibility timeout 60 s)")
for runda in range(1, 31):
    for w in wiersze:
        if w.get("status") != "COMPLETED":
            kod, b = http("GET", f"/requests/{w['requestId']}")
            w["status"] = b.get("status")
            w["decision"] = (b.get("result") or {}).get("decision", "")
            w["reason"] = (b.get("result") or {}).get("reason", "")
    zostalo = [w["caseId"] for w in wiersze if w["status"] != "COMPLETED"]
    print(f"runda {runda}: zakończone {len(wiersze) - len(zostalo)}/{len(wiersze)}"
          + (f", czekają: {' '.join(zostalo)}" if zostalo else ""))
    if not zostalo:
        break
    time.sleep(10)

pola = ["caseId", "group", "scenario", "sku", "quantity", "requestId", "post", "status", "decision", "reason"]
with open(wyjscie, "w", newline="") as f:
    wr = csv.DictWriter(f, fieldnames=pola, extrasaction="ignore")
    wr.writeheader()
    wr.writerows(wiersze)

print(f"\nWyniki pojedynczych zleceń ({wyjscie}):\n")
print("| caseId | group | sku | quantity | status | decision | reason |")
print("| --- | --- | --- | ---: | --- | --- | --- |")
for w in wiersze:
    print(f"| {w['caseId']} | {w['group']} | {w['sku']} | {w['quantity']} | {w['status']} | {w['decision']} | {w['reason']} |")

print("\n| Grupa | Zakończone | Odrzucone biznesowo | Odsetek |")
print("| --- | ---: | ---: | ---: |")
grupy = {}
for w in wiersze:
    g = grupy.setdefault(w["group"], {"zak": set(), "odrz": set()})
    if w["status"] == "COMPLETED":
        g["zak"].add(w["requestId"])
        if w["decision"] in ("REJECTED", "DECLINED"):
            g["odrz"].add(w["requestId"])
for nazwa, g in grupy.items():
    z, o = len(g["zak"]), len(g["odrz"])
    print(f"| `{nazwa}` | {z} | {o} | {round(100 * o / z) if z else 0}% |")
