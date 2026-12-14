# Lab 5 — SQS i Lambda przetwarzająca: dowody

Prawdziwe AWS, konto 331195025345, region eu-central-1, 2026-12-14 (powtórzone po poprawce wstrzymania odbioru). Wynik `CEL=aws ./skrypty/lab5-proby.sh` (pełny, bez skrótów).

**Dowód 1 — oba stany dla jednego ID:** sekcje 1–2 (powiązanie wyłączone i odczekane 90 s → `202` i `PENDING` przez 60 s, wiadomość czeka w kolejce (`ApproximateNumberOfMessages: 1`); po włączeniu → `COMPLETED` z decyzją i wpis `zapis_decyzji` w CloudWatch Logs).

**Dowód 2 — powtórne dostarczenie:** sekcja 4 (ta sama wiadomość wysłana drugi raz przez `aws sqs send-message`; drugie wykonanie loguje `ALREADY_COMPLETED_SKIPPED`, `completedAt` w tabeli bez zmian). Sekcja 3: powtórny `POST` → `200` z wynikiem.

Dodatkowo: sekcja 5 — decyzja `REJECTED`; sekcja 6 — szkic `DRAFT` → `PENDING` → `COMPLETED`; sekcja 7 — symulowany błąd wysyłki → `503`, rekord `PENDING`, ponowienie z tym samym ID → `202` → `COMPLETED`. Powiązanie na końcu: `Enabled`.

```text
API: https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com
requestId: 1fd5ecf4-5052-4941-93d0-f3b54cdd24b8

=== 1. Konsument wstrzymany: nowe zlecenie -> 202 i PENDING
[22:13:25] powiązanie: Disabled
[22:13:25] odczekanie 90 s po wyłączeniu powiązania
[22:14:55] $ curl -X POST https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests -d '{"requestId":"1fd5ecf4-5052-4941-93d0-f3b54cdd24b8","scenario":"normal","payload":{"sku":"SKU-A","quantity":3}}'
{"requestId": "1fd5ecf4-5052-4941-93d0-f3b54cdd24b8", "status": "PENDING", "statusUrl": "https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/1fd5ecf4-5052-4941-93d0-f3b54cdd24b8"}
HTTP 202
[22:14:55] $ curl https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/1fd5ecf4-5052-4941-93d0-f3b54cdd24b8
{"requestId": "1fd5ecf4-5052-4941-93d0-f3b54cdd24b8", "status": "PENDING", "apiVersion": "1.1"}
HTTP 200
--- po 30 s nadal PENDING (nikt nie odbiera z kolejki):
[22:15:26] $ curl https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/1fd5ecf4-5052-4941-93d0-f3b54cdd24b8
{"requestId": "1fd5ecf4-5052-4941-93d0-f3b54cdd24b8", "status": "PENDING", "apiVersion": "1.1"}
HTTP 200
--- po 60 s nadal PENDING (nikt nie odbiera z kolejki):
[22:15:56] $ curl https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/1fd5ecf4-5052-4941-93d0-f3b54cdd24b8
{"requestId": "1fd5ecf4-5052-4941-93d0-f3b54cdd24b8", "status": "PENDING", "apiVersion": "1.1"}
HTTP 200
--- wiadomość czeka w kolejce:
{
    "ApproximateNumberOfMessages": "1"
}

=== 2. Wznowienie odbioru -> COMPLETED z decyzją + wpis w CloudWatch Logs
[22:16:15] powiązanie: Enabled
[22:16:15] odczyt 1: COMPLETED
[22:16:15] $ curl https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/1fd5ecf4-5052-4941-93d0-f3b54cdd24b8
{"requestId": "1fd5ecf4-5052-4941-93d0-f3b54cdd24b8", "status": "COMPLETED", "apiVersion": "1.1", "result": {"decision": "APPROVED", "reason": "IN_STOCK"}}
HTTP 200
--- CloudWatch Logs /aws/lambda/bd91615-worker, filtr "1fd5ecf4-5052-4941-93d0-f3b54cdd24b8":
{"requestId": "1fd5ecf4-5052-4941-93d0-f3b54cdd24b8", "operation": "WORKER", "stage": "start_przetwarzania", "outcome": "STARTED", "messageId": "de737061-5200-4d82-ad9b-a49f67dbf5af", "receiveCount": "1"}
{"requestId": "1fd5ecf4-5052-4941-93d0-f3b54cdd24b8", "operation": "WORKER", "stage": "proba_wykonania", "outcome": "ATTEMPT", "attempt": 1}
{"requestId": "1fd5ecf4-5052-4941-93d0-f3b54cdd24b8", "operation": "WORKER", "stage": "zapis_decyzji", "outcome": "COMPLETED", "decision": "APPROVED", "reason": "IN_STOCK", "attempt": 1}

=== 3. Powtórny POST zakończonego zlecenia -> 200 z wynikiem
[22:16:26] $ curl -X POST https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests -d '{"requestId":"1fd5ecf4-5052-4941-93d0-f3b54cdd24b8","scenario":"normal","payload":{"sku":"SKU-A","quantity":3}}'
{"requestId": "1fd5ecf4-5052-4941-93d0-f3b54cdd24b8", "status": "COMPLETED", "result": {"decision": "APPROVED", "reason": "IN_STOCK"}, "statusUrl": "https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/1fd5ecf4-5052-4941-93d0-f3b54cdd24b8"}
HTTP 200
--- ten sam ID, zmienione dane -> 409, wynik bez zmian
[22:16:26] $ curl -X POST https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests -d '{"requestId":"1fd5ecf4-5052-4941-93d0-f3b54cdd24b8","scenario":"normal","payload":{"sku":"SKU-A","quantity":9}}'
{"error": "konflikt", "detail": "zlecenie o tym requestId istnieje z innymi danymi; zachowano poprzedni zapis", "requestId": "1fd5ecf4-5052-4941-93d0-f3b54cdd24b8"}
HTTP 409
[22:16:27] $ curl https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/1fd5ecf4-5052-4941-93d0-f3b54cdd24b8
{"requestId": "1fd5ecf4-5052-4941-93d0-f3b54cdd24b8", "status": "COMPLETED", "apiVersion": "1.1", "result": {"decision": "APPROVED", "reason": "IN_STOCK"}}
HTTP 200

=== 4. Powtórne dostarczenie tej samej wiadomości (sqs send-message, ta sama treść)
{
    "status": "COMPLETED",
    "completedAt": "2026-12-14T22:16:05+00:00"
}
864126b2-2a51-4d62-bf7e-812868bafaa3
--- log drugiego wykonania (pomija zapis):
{"requestId": "1fd5ecf4-5052-4941-93d0-f3b54cdd24b8", "operation": "WORKER", "stage": "start_przetwarzania", "outcome": "STARTED", "messageId": "de737061-5200-4d82-ad9b-a49f67dbf5af", "receiveCount": "1"}
{"requestId": "1fd5ecf4-5052-4941-93d0-f3b54cdd24b8", "operation": "WORKER", "stage": "zapis_decyzji", "outcome": "COMPLETED", "decision": "APPROVED", "reason": "IN_STOCK", "attempt": 1}
{"requestId": "1fd5ecf4-5052-4941-93d0-f3b54cdd24b8", "operation": "WORKER", "stage": "start_przetwarzania", "outcome": "STARTED", "messageId": "864126b2-2a51-4d62-bf7e-812868bafaa3", "receiveCount": "1"}
{"requestId": "1fd5ecf4-5052-4941-93d0-f3b54cdd24b8", "operation": "WORKER", "stage": "odczyt_stanu", "outcome": "ALREADY_COMPLETED_SKIPPED", "decision": "APPROVED"}
--- completedAt w tabeli bez zmian:
{
    "status": "COMPLETED",
    "completedAt": "2026-12-14T22:16:05+00:00",
    "decision": "APPROVED"
}

=== 5. Decyzja REJECTED (quantity 6 > 5)
[22:16:54] $ curl -X POST https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests -d '{"requestId":"69ad8a41-c11e-46cf-89a0-5ce3fc7f0967","scenario":"normal","payload":{"sku":"SKU-A","quantity":6}}'
{"requestId": "69ad8a41-c11e-46cf-89a0-5ce3fc7f0967", "status": "PENDING", "statusUrl": "https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/69ad8a41-c11e-46cf-89a0-5ce3fc7f0967"}
HTTP 202
[22:16:55] odczyt 1: COMPLETED
[22:16:55] $ curl https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/69ad8a41-c11e-46cf-89a0-5ce3fc7f0967
{"requestId": "69ad8a41-c11e-46cf-89a0-5ce3fc7f0967", "status": "COMPLETED", "apiVersion": "1.1", "result": {"decision": "REJECTED", "reason": "OUT_OF_STOCK"}}
HTTP 200

=== 6. Szkic z lab. 4: DRAFT -> PENDING -> COMPLETED
[22:16:55] $ curl https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/19ce5c61-b91c-4ba9-9dfc-45757ba7d9ae
{"requestId": "19ce5c61-b91c-4ba9-9dfc-45757ba7d9ae", "status": "DRAFT", "apiVersion": "1.1"}
HTTP 200
[22:16:55] $ curl -X POST https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests -d '{"requestId":"19ce5c61-b91c-4ba9-9dfc-45757ba7d9ae","scenario":"normal","payload":{"sku":"SKU-A","quantity":2}}'
{"requestId": "19ce5c61-b91c-4ba9-9dfc-45757ba7d9ae", "status": "PENDING", "statusUrl": "https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/19ce5c61-b91c-4ba9-9dfc-45757ba7d9ae"}
HTTP 202
[22:16:56] odczyt 1: COMPLETED
[22:16:56] $ curl https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/19ce5c61-b91c-4ba9-9dfc-45757ba7d9ae
{"requestId": "19ce5c61-b91c-4ba9-9dfc-45757ba7d9ae", "status": "COMPLETED", "apiVersion": "1.1", "result": {"decision": "APPROVED", "reason": "IN_STOCK"}}
HTTP 200

=== 7. Symulowany błąd wysyłki: QUEUE_URL funkcji API wskazuje na nieistniejącą kolejkę
[22:16:59] $ curl -X POST https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests -d '{"requestId":"c4ea51bd-60eb-41e7-9d81-175ebd7434f5","scenario":"normal","payload":{"sku":"SKU-A","quantity":1}}'
{"error": "kolejka niedostępna", "detail": "zlecenie zapisane jako PENDING; ponów POST z tym samym requestId", "requestId": "c4ea51bd-60eb-41e7-9d81-175ebd7434f5"}
HTTP 503
--- rekord został jako PENDING:
[22:17:00] $ curl https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/c4ea51bd-60eb-41e7-9d81-175ebd7434f5
{"requestId": "c4ea51bd-60eb-41e7-9d81-175ebd7434f5", "status": "PENDING", "apiVersion": "1.1"}
HTTP 200
--- kolejka przywrócona, ponowienie z tym samym ID -> 202
[22:17:03] $ curl -X POST https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests -d '{"requestId":"c4ea51bd-60eb-41e7-9d81-175ebd7434f5","scenario":"normal","payload":{"sku":"SKU-A","quantity":1}}'
{"requestId": "c4ea51bd-60eb-41e7-9d81-175ebd7434f5", "status": "PENDING", "statusUrl": "https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/c4ea51bd-60eb-41e7-9d81-175ebd7434f5"}
HTTP 202
[22:17:04] odczyt 1: COMPLETED
[22:17:04] $ curl https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/c4ea51bd-60eb-41e7-9d81-175ebd7434f5
{"requestId": "c4ea51bd-60eb-41e7-9d81-175ebd7434f5", "status": "COMPLETED", "apiVersion": "1.1", "result": {"decision": "APPROVED", "reason": "IN_STOCK"}}
HTTP 200

Powiązanie na końcu:
Enabled
```
