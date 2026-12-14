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

Mapowanie caseId / group / requestId: `wyniki/lab6-wyniki.csv`.

## Awaria przejściowa — log i GET dla jednego ID (e281e074-7f47-4c86-b90a-944518d204be)

```text
GET awaria przejściowa (odczyty aż do COMPLETED):
[20:41:45] {"requestId": "e281e074-7f47-4c86-b90a-944518d204be", "status": "PENDING", "apiVersion": "1.0"}
[20:41:55] {"requestId": "e281e074-7f47-4c86-b90a-944518d204be", "status": "PENDING", "apiVersion": "1.0"}
[20:42:11] {"requestId": "e281e074-7f47-4c86-b90a-944518d204be", "status": "PENDING", "apiVersion": "1.0"}
[20:42:22] {"requestId": "e281e074-7f47-4c86-b90a-944518d204be", "status": "PENDING", "apiVersion": "1.0"}
[20:42:32] {"requestId": "e281e074-7f47-4c86-b90a-944518d204be", "status": "PENDING", "apiVersion": "1.0"}
[20:42:42] {"requestId": "e281e074-7f47-4c86-b90a-944518d204be", "status": "COMPLETED", "apiVersion": "1.0", "result": {"decision": "APPROVED", "reason": "IN_STOCK"}}
--- CloudWatch Logs /aws/lambda/bd91615-worker dla e281e074-7f47-4c86-b90a-944518d204be (kolejne próby z tym samym ID):
20:41:35 {"requestId": "e281e074-7f47-4c86-b90a-944518d204be", "operation": "WORKER", "stage": "start_przetwarzania", "outcome": "STARTED", "messageId": "580ed533-a5ca-43b2-a8e4-4cb3d1de3945", "receiveCount": "1"}
20:41:35 {"requestId": "e281e074-7f47-4c86-b90a-944518d204be", "operation": "WORKER", "stage": "proba_wykonania", "outcome": "TRANSIENT_FAILURE", "attempt": 1}
20:42:34 {"requestId": "e281e074-7f47-4c86-b90a-944518d204be", "operation": "WORKER", "stage": "start_przetwarzania", "outcome": "STARTED", "messageId": "580ed533-a5ca-43b2-a8e4-4cb3d1de3945", "receiveCount": "2"}
20:42:34 {"requestId": "e281e074-7f47-4c86-b90a-944518d204be", "operation": "WORKER", "stage": "proba_wykonania", "outcome": "ATTEMPT", "attempt": 2}
20:42:34 {"requestId": "e281e074-7f47-4c86-b90a-944518d204be", "operation": "WORKER", "stage": "zapis_decyzji", "outcome": "COMPLETED", "decision": "APPROVED", "reason": "IN_STOCK", "attempt": 2}

```

Pierwsza próba (`attempt: 1`, `receiveCount: 1`) kończy się kontrolowanym błędem; funkcja zwraca ten rekord w `batchItemFailures`, więc wiadomość wraca do kolejki po visibility timeout (60 s). Druga próba (`receiveCount: 2`, `attempt: 2`) stosuje zwykłe reguły. Pierwszą próbę rozpoznaje licznik `attempts` w DynamoDB (atomowe `ADD`), a nie pamięć funkcji — kolejne wywołanie może trafić do innego środowiska wykonawczego.

## Pełny przebieg

```text
### 1. Testy lokalne modułu reguł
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
    "Kod": "sEc/E174Dpir6ROIwUDMklnJ1DwN1mn4DQS6LnGq8DI="
}

### 3. Trzy kontrolowane przypadki
--- zatwierdzenie: SKU-A x5 (granica limitu)  2e1e74e1-3205-4631-b158-3bca35dc8c7a
{"requestId": "2e1e74e1-3205-4631-b158-3bca35dc8c7a", "status": "PENDING", "statusUrl": "https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/2e1e74e1-3205-4631-b158-3bca35dc8c7a"} HTTP 202
--- odrzucenie: SKU-B x3 (limit 2)  ebfacfab-6c50-4dbe-8b11-bb2fcaf3f93e
{"requestId": "ebfacfab-6c50-4dbe-8b11-bb2fcaf3f93e", "status": "PENDING", "statusUrl": "https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/ebfacfab-6c50-4dbe-8b11-bb2fcaf3f93e"} HTTP 202
--- awaria przejściowa: transient_once, SKU-A x1  e281e074-7f47-4c86-b90a-944518d204be
{"requestId": "e281e074-7f47-4c86-b90a-944518d204be", "status": "PENDING", "statusUrl": "https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/e281e074-7f47-4c86-b90a-944518d204be"} HTTP 202
GET zatwierdzenie:
{"requestId": "2e1e74e1-3205-4631-b158-3bca35dc8c7a", "status": "COMPLETED", "apiVersion": "1.0", "result": {"decision": "APPROVED", "reason": "IN_STOCK"}}
GET odrzucenie:
{"requestId": "ebfacfab-6c50-4dbe-8b11-bb2fcaf3f93e", "status": "COMPLETED", "apiVersion": "1.0", "result": {"decision": "REJECTED", "reason": "OUT_OF_STOCK"}}
GET awaria przejściowa (odczyty aż do COMPLETED):
[20:41:45] {"requestId": "e281e074-7f47-4c86-b90a-944518d204be", "status": "PENDING", "apiVersion": "1.0"}
[20:41:55] {"requestId": "e281e074-7f47-4c86-b90a-944518d204be", "status": "PENDING", "apiVersion": "1.0"}
[20:42:11] {"requestId": "e281e074-7f47-4c86-b90a-944518d204be", "status": "PENDING", "apiVersion": "1.0"}
[20:42:22] {"requestId": "e281e074-7f47-4c86-b90a-944518d204be", "status": "PENDING", "apiVersion": "1.0"}
[20:42:32] {"requestId": "e281e074-7f47-4c86-b90a-944518d204be", "status": "PENDING", "apiVersion": "1.0"}
[20:42:42] {"requestId": "e281e074-7f47-4c86-b90a-944518d204be", "status": "COMPLETED", "apiVersion": "1.0", "result": {"decision": "APPROVED", "reason": "IN_STOCK"}}
--- CloudWatch Logs /aws/lambda/bd91615-worker dla e281e074-7f47-4c86-b90a-944518d204be (kolejne próby z tym samym ID):
20:41:35 {"requestId": "e281e074-7f47-4c86-b90a-944518d204be", "operation": "WORKER", "stage": "start_przetwarzania", "outcome": "STARTED", "messageId": "580ed533-a5ca-43b2-a8e4-4cb3d1de3945", "receiveCount": "1"}
20:41:35 {"requestId": "e281e074-7f47-4c86-b90a-944518d204be", "operation": "WORKER", "stage": "proba_wykonania", "outcome": "TRANSIENT_FAILURE", "attempt": 1}
20:42:34 {"requestId": "e281e074-7f47-4c86-b90a-944518d204be", "operation": "WORKER", "stage": "start_przetwarzania", "outcome": "STARTED", "messageId": "580ed533-a5ca-43b2-a8e4-4cb3d1de3945", "receiveCount": "2"}
20:42:34 {"requestId": "e281e074-7f47-4c86-b90a-944518d204be", "operation": "WORKER", "stage": "proba_wykonania", "outcome": "ATTEMPT", "attempt": 2}
20:42:34 {"requestId": "e281e074-7f47-4c86-b90a-944518d204be", "operation": "WORKER", "stage": "zapis_decyzji", "outcome": "COMPLETED", "decision": "APPROVED", "reason": "IN_STOCK", "attempt": 2}

### 4. Próbka z prywatnego S3 (odczyt rolą czytelnika z lab. 3)

aws: [ERROR]: The config profile () could not be found
Próbka: 12 wierszy
POST O01 standard db07eb75-0b0e-447c-b41c-4a60fd79256c -> 202
POST O02 standard dbffbafb-d3f0-4b01-989b-936a516abcea -> 202
POST O03 standard 668318dc-3631-4f0c-9958-8dab7ab2e81d -> 202
POST O04 standard b0a9b595-a1ac-493c-916f-9c6d6c6f2914 -> 202
POST O05 limit    87669852-e747-4b96-8ec4-e0ef76c730ed -> 202
POST O06 limit    8f590b8a-7b98-4b5d-9183-2691e6475f1d -> 202
POST O07 limit    f6913a96-b308-4b4f-a8e2-69fa92820729 -> 202
POST O08 limit    a7f2b28c-5cd3-4761-8bc5-6cbedfb1f87f -> 202
POST O09 retry    823edc85-ceb0-428f-9677-49bb663545f3 -> 202
POST O10 retry    874b960c-c68e-4bff-a484-cee56edbf3b4 -> 202
POST O11 retry    96acbccb-31ae-4000-973a-5bf2015dbacb -> 202
POST O12 retry    f0063ef3-4cd0-43c0-8b67-ad8081b9ea4e -> 202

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
