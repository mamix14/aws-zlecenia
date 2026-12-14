# Lab 6 — reguły biznesowe i analiza wyników: dowody

Prawdziwe AWS, region eu-central-1, 2026-12-14. Wynik `CEL=aws ./skrypty/lab6.sh`.

## Reguły i kody przyczyn

| Warunek | decision | reason |
| --- | --- | --- |
| `sku` w migawce i `quantity` ≤ dostępność (SKU-A: 5, SKU-B: 2) | `APPROVED` | `IN_STOCK` |
| `sku` w migawce i `quantity` > dostępność | `REJECTED` | `OUT_OF_STOCK` |
| `sku` spoza migawki | `REJECTED` | `UNKNOWN_SKU` |

Moduł: `lambda/worker/reguly.py` (czysta funkcja). Testy: `tests/test_reguly.py` — granica limitu, przekroczenie o 1, nieznany produkt, wielkość liter, stała migawka, odsetki dla próbki.

## Tabela wyników próbki (12 zleceń, każde ID liczone raz)

| Grupa | Zakończone | Odrzucone biznesowo | Odsetek |
| --- | ---: | ---: | ---: |
| `standard` | 4 | 1 | 25% |
| `limit` | 4 | 3 | 75% |
| `retry` | 4 | 0 | 0% |

Zgodne z tabelą referencyjną (25% / 75% / 0%).

**Wniosek.** Odstaje grupa `limit` (75%): jej wiersze celowo trafiają w granicę i poza dostępność — O05 (SKU-A × 5) to dokładnie limit, więc `APPROVED`; O06 (SKU-A × 6) i O07 (SKU-B × 4) przekraczają dostępność (`OUT_OF_STOCK`), O08 ma nieznany kod `SKU-X` (`UNKNOWN_SKU`). O wyniku decydują `sku` i `quantity`; `scenario` nie wpływa na decyzję — grupa `retry` (wszystkie `transient_once`) ma 0% odrzuceń, bo awaria przejściowa nie jest odrzuceniem, tylko kolejną próbą wykonania. W `standard` jedyne odrzucenie to O04 (SKU-B × 3 > 2).

**Sprawdzenie ręczne (grupa limit):** O06 — SKU-A, quantity 6; dostępność SKU-A = 5; 6 > 5 → `REJECTED`, `OUT_OF_STOCK`. Zgodne z wynikiem z API.

## Wyniki pojedynczych zleceń

| caseId | group | sku | quantity | status | decision | reason |
| --- | --- | --- | ---: | --- | --- | --- |
| O01 | standard | SKU-A | 1 | COMPLETED | APPROVED | IN_STOCK |
| O02 | standard | SKU-A | 3 | COMPLETED | APPROVED | IN_STOCK |
| O03 | standard | SKU-B | 2 | COMPLETED | APPROVED | IN_STOCK |
| O04 | standard | SKU-B | 3 | COMPLETED | REJECTED | OUT_OF_STOCK |
| O05 | limit | SKU-A | 5 | COMPLETED | APPROVED | IN_STOCK |
| O06 | limit | SKU-A | 6 | COMPLETED | REJECTED | OUT_OF_STOCK |
| O07 | limit | SKU-B | 4 | COMPLETED | REJECTED | OUT_OF_STOCK |
| O08 | limit | SKU-X | 1 | COMPLETED | REJECTED | UNKNOWN_SKU |
| O09 | retry | SKU-A | 1 | COMPLETED | APPROVED | IN_STOCK |
| O10 | retry | SKU-A | 4 | COMPLETED | APPROVED | IN_STOCK |
| O11 | retry | SKU-B | 1 | COMPLETED | APPROVED | IN_STOCK |
| O12 | retry | SKU-B | 2 | COMPLETED | APPROVED | IN_STOCK |

Próbka pobrana z prywatnego S3 rolą czytelnika `bd91615-czytelnik-input` (linia `download:` w pełnym przebiegu). Mapowanie caseId / group / requestId: `wyniki/lab6-wyniki.csv`.

## Awaria przejściowa — log i GET dla jednego ID (78e8be31-b6c7-42be-b219-e6048b51a54e)

```text
GET awaria przejściowa (odczyty aż do COMPLETED):
[22:10:47] {"requestId": "78e8be31-b6c7-42be-b219-e6048b51a54e", "status": "PENDING", "apiVersion": "1.1"}
[22:10:57] {"requestId": "78e8be31-b6c7-42be-b219-e6048b51a54e", "status": "PENDING", "apiVersion": "1.1"}
[22:11:07] {"requestId": "78e8be31-b6c7-42be-b219-e6048b51a54e", "status": "PENDING", "apiVersion": "1.1"}
[22:11:17] {"requestId": "78e8be31-b6c7-42be-b219-e6048b51a54e", "status": "PENDING", "apiVersion": "1.1"}
[22:11:28] {"requestId": "78e8be31-b6c7-42be-b219-e6048b51a54e", "status": "PENDING", "apiVersion": "1.1"}
[22:11:38] {"requestId": "78e8be31-b6c7-42be-b219-e6048b51a54e", "status": "COMPLETED", "apiVersion": "1.1", "result": {"decision": "APPROVED", "reason": "IN_STOCK"}}
--- CloudWatch Logs /aws/lambda/bd91615-worker dla 78e8be31-b6c7-42be-b219-e6048b51a54e (kolejne próby z tym samym ID):
22:10:36 {"requestId": "78e8be31-b6c7-42be-b219-e6048b51a54e", "operation": "WORKER", "stage": "start_przetwarzania", "outcome": "STARTED", "messageId": "ea9e1671-3bf0-4b14-b005-d93aa56dee32", "receiveCount": "1"}
22:10:36 {"requestId": "78e8be31-b6c7-42be-b219-e6048b51a54e", "operation": "WORKER", "stage": "proba_wykonania", "outcome": "TRANSIENT_FAILURE", "attempt": 1}
22:10:36 {"requestId": "78e8be31-b6c7-42be-b219-e6048b51a54e", "operation": "WORKER", "stage": "blad_rekordu", "transient": true, "messageId": "ea9e1671-3bf0-4b14-b005-d93aa56dee32", "error": "TransientError: kontrolowana awaria przejściowa, próba 1"}
22:11:35 {"requestId": "78e8be31-b6c7-42be-b219-e6048b51a54e", "operation": "WORKER", "stage": "start_przetwarzania", "outcome": "STARTED", "messageId": "ea9e1671-3bf0-4b14-b005-d93aa56dee32", "receiveCount": "2"}
22:11:36 {"requestId": "78e8be31-b6c7-42be-b219-e6048b51a54e", "operation": "WORKER", "stage": "proba_wykonania", "outcome": "ATTEMPT", "attempt": 2}
22:11:36 {"requestId": "78e8be31-b6c7-42be-b219-e6048b51a54e", "operation": "WORKER", "stage": "zapis_decyzji", "outcome": "COMPLETED", "decision": "APPROVED", "reason": "IN_STOCK", "attempt": 2}
```

Pierwsza próba (`attempt: 1`, `receiveCount: 1`) kończy się kontrolowanym błędem; funkcja zwraca ten rekord w `batchItemFailures`, więc wiadomość wraca do kolejki po visibility timeout (60 s). Druga próba (`receiveCount: 2`, `attempt: 2`) stosuje zwykłe reguły. Pierwszą próbę rozpoznaje licznik `attempts` w DynamoDB (atomowe `ADD`), a nie pamięć funkcji — kolejne wywołanie może trafić do innego środowiska wykonawczego.

## Pełny przebieg

```text
### 1. Testy lokalne modułu reguł
test_granica_limitu_sku_a_zatwierdzona (test_reguly.TestReguly.test_granica_limitu_sku_a_zatwierdzona) ... ok
test_granica_limitu_sku_b_zatwierdzona (test_reguly.TestReguly.test_granica_limitu_sku_b_zatwierdzona) ... ok
test_nieznany_produkt_odrzucony (test_reguly.TestReguly.test_nieznany_produkt_odrzucony) ... ok
test_probka_z_s3_daje_odsetki_referencyjne (test_reguly.TestReguly.test_probka_z_s3_daje_odsetki_referencyjne) ... ok
test_przekroczenie_o_jeden_odrzucone (test_reguly.TestReguly.test_przekroczenie_o_jeden_odrzucone) ... ok
test_ta_sama_migawka_dla_kazdego_zlecenia (test_reguly.TestReguly.test_ta_sama_migawka_dla_kazdego_zlecenia) ... ok
test_wielkosc_liter_ma_znaczenie (test_reguly.TestReguly.test_wielkosc_liter_ma_znaczenie) ... ok
test_bledne_wejscie_400 (test_serwer.TestSerwer.test_bledne_wejscie_400) ... ok
test_odpowiedz_zawiera_wersje (test_serwer.TestSerwer.test_odpowiedz_zawiera_wersje) ... ok
test_ta_sama_decyzja_co_modul (test_serwer.TestSerwer.test_ta_sama_decyzja_co_modul) ... ok

----------------------------------------------------------------------
Ran 10 tests in 0.001s

OK

### 2. Wdrożenie funkcji przetwarzającej (handler + reguly.py)
{
    "Funkcja": "bd91615-worker",
    "Kod": "vHZKyxFSdx3cWdsLFvEuuE7cI8twh2QmEK9MtwkUgfk="
}

### 3. Trzy kontrolowane przypadki
--- zatwierdzenie: SKU-A x5 (granica limitu)  b0ab11ec-c280-458e-8c07-29f1883903ee
{"requestId": "b0ab11ec-c280-458e-8c07-29f1883903ee", "status": "PENDING", "statusUrl": "https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/b0ab11ec-c280-458e-8c07-29f1883903ee"} HTTP 202
--- odrzucenie: SKU-B x3 (limit 2)  6441a8b4-dac4-4b26-a8c0-2e48f784d49c
{"requestId": "6441a8b4-dac4-4b26-a8c0-2e48f784d49c", "status": "PENDING", "statusUrl": "https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/6441a8b4-dac4-4b26-a8c0-2e48f784d49c"} HTTP 202
--- awaria przejściowa: transient_once, SKU-A x1  78e8be31-b6c7-42be-b219-e6048b51a54e
{"requestId": "78e8be31-b6c7-42be-b219-e6048b51a54e", "status": "PENDING", "statusUrl": "https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/78e8be31-b6c7-42be-b219-e6048b51a54e"} HTTP 202
GET zatwierdzenie:
{"requestId": "b0ab11ec-c280-458e-8c07-29f1883903ee", "status": "COMPLETED", "apiVersion": "1.1", "result": {"decision": "APPROVED", "reason": "IN_STOCK"}}
GET odrzucenie:
{"requestId": "6441a8b4-dac4-4b26-a8c0-2e48f784d49c", "status": "COMPLETED", "apiVersion": "1.1", "result": {"decision": "REJECTED", "reason": "OUT_OF_STOCK"}}
GET awaria przejściowa (odczyty aż do COMPLETED):
[22:10:47] {"requestId": "78e8be31-b6c7-42be-b219-e6048b51a54e", "status": "PENDING", "apiVersion": "1.1"}
[22:10:57] {"requestId": "78e8be31-b6c7-42be-b219-e6048b51a54e", "status": "PENDING", "apiVersion": "1.1"}
[22:11:07] {"requestId": "78e8be31-b6c7-42be-b219-e6048b51a54e", "status": "PENDING", "apiVersion": "1.1"}
[22:11:17] {"requestId": "78e8be31-b6c7-42be-b219-e6048b51a54e", "status": "PENDING", "apiVersion": "1.1"}
[22:11:28] {"requestId": "78e8be31-b6c7-42be-b219-e6048b51a54e", "status": "PENDING", "apiVersion": "1.1"}
[22:11:38] {"requestId": "78e8be31-b6c7-42be-b219-e6048b51a54e", "status": "COMPLETED", "apiVersion": "1.1", "result": {"decision": "APPROVED", "reason": "IN_STOCK"}}
--- CloudWatch Logs /aws/lambda/bd91615-worker dla 78e8be31-b6c7-42be-b219-e6048b51a54e (kolejne próby z tym samym ID):
22:10:36 {"requestId": "78e8be31-b6c7-42be-b219-e6048b51a54e", "operation": "WORKER", "stage": "start_przetwarzania", "outcome": "STARTED", "messageId": "ea9e1671-3bf0-4b14-b005-d93aa56dee32", "receiveCount": "1"}
22:10:36 {"requestId": "78e8be31-b6c7-42be-b219-e6048b51a54e", "operation": "WORKER", "stage": "proba_wykonania", "outcome": "TRANSIENT_FAILURE", "attempt": 1}
22:10:36 {"requestId": "78e8be31-b6c7-42be-b219-e6048b51a54e", "operation": "WORKER", "stage": "blad_rekordu", "transient": true, "messageId": "ea9e1671-3bf0-4b14-b005-d93aa56dee32", "error": "TransientError: kontrolowana awaria przejściowa, próba 1"}
22:11:35 {"requestId": "78e8be31-b6c7-42be-b219-e6048b51a54e", "operation": "WORKER", "stage": "start_przetwarzania", "outcome": "STARTED", "messageId": "ea9e1671-3bf0-4b14-b005-d93aa56dee32", "receiveCount": "2"}
22:11:36 {"requestId": "78e8be31-b6c7-42be-b219-e6048b51a54e", "operation": "WORKER", "stage": "proba_wykonania", "outcome": "ATTEMPT", "attempt": 2}
22:11:36 {"requestId": "78e8be31-b6c7-42be-b219-e6048b51a54e", "operation": "WORKER", "stage": "zapis_decyzji", "outcome": "COMPLETED", "decision": "APPROVED", "reason": "IN_STOCK", "attempt": 2}

### 4. Próbka z prywatnego S3 (odczyt rolą czytelnika z lab. 3)
download: s3://bd91615-zlecenia-dane/bd91615/input/zlecenia.csv to pobrane/zlecenia.csv
Próbka: 12 wierszy
POST O01 standard 1d46897f-933c-4927-841a-d1a355bd6707 -> 202
POST O02 standard c8c17ef2-98bd-40cb-9f55-2566383fd970 -> 202
POST O03 standard 4ac392f5-86fb-4fa6-8976-9e89d53abd7f -> 202
POST O04 standard 638fd39e-1ff3-4a48-a574-1b3cc5cca6cb -> 202
POST O05 limit    aed395a8-6bc1-4ca6-96d4-0e111ef7e9fc -> 202
POST O06 limit    7decda1d-de22-4fd1-b0cb-44793ef45c37 -> 202
POST O07 limit    be3fbb1f-d59c-4cab-8296-02dfae9e2b6e -> 202
POST O08 limit    0bbf99ad-2c32-44ef-b6d9-f748ffffb1f1 -> 202
POST O09 retry    949aaf61-a19c-413e-a05f-0f3c77803121 -> 202
POST O10 retry    ec3241b7-efb6-4ce9-aa78-02948d1f5c5b -> 202
POST O11 retry    b243558a-3e64-4635-94c2-09a4d1807e88 -> 202
POST O12 retry    c322b708-4faa-4103-8b99-ec4dcdc8b090 -> 202

Odczyt stanu co 10 s (transient_once wraca do kolejki po visibility timeout 60 s)
runda 1: zakończone 8/12, czekają: O09 O10 O11 O12
runda 2: zakończone 8/12, czekają: O09 O10 O11 O12
runda 3: zakończone 8/12, czekają: O09 O10 O11 O12
runda 4: zakończone 8/12, czekają: O09 O10 O11 O12
runda 5: zakończone 8/12, czekają: O09 O10 O11 O12
runda 6: zakończone 8/12, czekają: O09 O10 O11 O12
runda 7: zakończone 12/12

Wyniki pojedynczych zleceń (wyniki/lab6-wyniki.csv):

| caseId | group | sku | quantity | status | decision | reason |
| --- | --- | --- | ---: | --- | --- | --- |
| O01 | standard | SKU-A | 1 | COMPLETED | APPROVED | IN_STOCK |
| O02 | standard | SKU-A | 3 | COMPLETED | APPROVED | IN_STOCK |
| O03 | standard | SKU-B | 2 | COMPLETED | APPROVED | IN_STOCK |
| O04 | standard | SKU-B | 3 | COMPLETED | REJECTED | OUT_OF_STOCK |
| O05 | limit | SKU-A | 5 | COMPLETED | APPROVED | IN_STOCK |
| O06 | limit | SKU-A | 6 | COMPLETED | REJECTED | OUT_OF_STOCK |
| O07 | limit | SKU-B | 4 | COMPLETED | REJECTED | OUT_OF_STOCK |
| O08 | limit | SKU-X | 1 | COMPLETED | REJECTED | UNKNOWN_SKU |
| O09 | retry | SKU-A | 1 | COMPLETED | APPROVED | IN_STOCK |
| O10 | retry | SKU-A | 4 | COMPLETED | APPROVED | IN_STOCK |
| O11 | retry | SKU-B | 1 | COMPLETED | APPROVED | IN_STOCK |
| O12 | retry | SKU-B | 2 | COMPLETED | APPROVED | IN_STOCK |

| Grupa | Zakończone | Odrzucone biznesowo | Odsetek |
| --- | ---: | ---: | ---: |
| `standard` | 4 | 1 | 25% |
| `limit` | 4 | 3 | 75% |
| `retry` | 4 | 0 | 0% |
```
