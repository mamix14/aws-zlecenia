# Lab 5 — SQS i Lambda przetwarzająca: dowody

Prawdziwe AWS, konto 331195025345, region eu-central-1, 2026-12-14. Wynik `CEL=aws ./skrypty/lab5-proby.sh` (pełny, bez skrótów).

**Dowód 1 — oba stany dla jednego ID:** sekcje 1–2 (powiązanie wyłączone → `202` i `PENDING`; po włączeniu → `COMPLETED` z decyzją i wpis `zapis_decyzji` w CloudWatch Logs).

**Dowód 2 — powtórne dostarczenie:** sekcja 4 (ta sama wiadomość wysłana drugi raz przez `aws sqs send-message`; drugie wykonanie loguje `ALREADY_COMPLETED_SKIPPED`, `completedAt` w tabeli bez zmian). Sekcja 3: powtórny `POST` → `200` z wynikiem.

Dodatkowo: sekcja 5 — decyzja `REJECTED`; sekcja 6 — szkic `DRAFT` → `PENDING` → `COMPLETED`; sekcja 7 — symulowany błąd wysyłki → `503`, rekord `PENDING`, ponowienie z tym samym ID → `202` → `COMPLETED`. Powiązanie na końcu: `Enabled`.

```text
API: https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com
requestId: 604cf59b-00f7-400d-8943-0589b496f28f

=== 1. Konsument wstrzymany: nowe zlecenie -> 202 i PENDING
[20:31:25] powiązanie: Disabled
[20:31:25] $ curl -X POST https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests -d '{"requestId":"604cf59b-00f7-400d-8943-0589b496f28f","scenario":"normal","payload":{"sku":"SKU-A","quantity":3}}'
{"requestId": "604cf59b-00f7-400d-8943-0589b496f28f", "status": "PENDING", "statusUrl": "https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/604cf59b-00f7-400d-8943-0589b496f28f"}
HTTP 202
[20:31:26] $ curl https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/604cf59b-00f7-400d-8943-0589b496f28f
{"requestId": "604cf59b-00f7-400d-8943-0589b496f28f", "status": "PENDING", "apiVersion": "1.0"}
HTTP 200
--- po 15 s nadal PENDING (nikt nie odbiera z kolejki):
[20:31:42] $ curl https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/604cf59b-00f7-400d-8943-0589b496f28f
{"requestId": "604cf59b-00f7-400d-8943-0589b496f28f", "status": "COMPLETED", "apiVersion": "1.0", "result": {"decision": "APPROVED", "reason": "quantity 3 <= 5"}}
HTTP 200

=== 2. Wznowienie odbioru -> COMPLETED z decyzją + wpis w CloudWatch Logs
[20:31:59] powiązanie: Enabled
[20:32:00] odczyt 1: COMPLETED
[20:32:00] $ curl https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/604cf59b-00f7-400d-8943-0589b496f28f
{"requestId": "604cf59b-00f7-400d-8943-0589b496f28f", "status": "COMPLETED", "apiVersion": "1.0", "result": {"decision": "APPROVED", "reason": "quantity 3 <= 5"}}
HTTP 200
--- CloudWatch Logs /aws/lambda/bd91615-worker, filtr "604cf59b-00f7-400d-8943-0589b496f28f":
{"requestId": "604cf59b-00f7-400d-8943-0589b496f28f", "operation": "WORKER", "stage": "start_przetwarzania", "outcome": "STARTED", "messageId": "54255473-c628-474f-b272-1bb71446a0bb", "receiveCount": "1"}
{"requestId": "604cf59b-00f7-400d-8943-0589b496f28f", "operation": "WORKER", "stage": "zapis_decyzji", "outcome": "COMPLETED", "decision": "APPROVED"}

=== 3. Powtórny POST zakończonego zlecenia -> 200 z wynikiem
[20:32:10] $ curl -X POST https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests -d '{"requestId":"604cf59b-00f7-400d-8943-0589b496f28f","scenario":"normal","payload":{"sku":"SKU-A","quantity":3}}'
{"requestId": "604cf59b-00f7-400d-8943-0589b496f28f", "status": "COMPLETED", "result": {"decision": "APPROVED", "reason": "quantity 3 <= 5"}, "statusUrl": "https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/604cf59b-00f7-400d-8943-0589b496f28f"}
HTTP 200
--- ten sam ID, zmienione dane -> 409, wynik bez zmian
[20:32:11] $ curl -X POST https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests -d '{"requestId":"604cf59b-00f7-400d-8943-0589b496f28f","scenario":"normal","payload":{"sku":"SKU-A","quantity":9}}'
{"error": "konflikt", "detail": "zlecenie o tym requestId istnieje z innymi danymi; zachowano poprzedni zapis", "requestId": "604cf59b-00f7-400d-8943-0589b496f28f"}
HTTP 409
[20:32:11] $ curl https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/604cf59b-00f7-400d-8943-0589b496f28f
{"requestId": "604cf59b-00f7-400d-8943-0589b496f28f", "status": "COMPLETED", "apiVersion": "1.0", "result": {"decision": "APPROVED", "reason": "quantity 3 <= 5"}}
HTTP 200

=== 4. Powtórne dostarczenie tej samej wiadomości (sqs send-message, ta sama treść)
{
    "status": "COMPLETED",
    "completedAt": "2026-12-14T20:31:27+00:00"
}
9178bb88-975d-4aaa-a080-c544d3d1ca75
--- log drugiego wykonania (pomija zapis):
{"requestId": "604cf59b-00f7-400d-8943-0589b496f28f", "operation": "WORKER", "stage": "start_przetwarzania", "outcome": "STARTED", "messageId": "54255473-c628-474f-b272-1bb71446a0bb", "receiveCount": "1"}
{"requestId": "604cf59b-00f7-400d-8943-0589b496f28f", "operation": "WORKER", "stage": "zapis_decyzji", "outcome": "COMPLETED", "decision": "APPROVED"}
{"requestId": "604cf59b-00f7-400d-8943-0589b496f28f", "operation": "WORKER", "stage": "start_przetwarzania", "outcome": "STARTED", "messageId": "9178bb88-975d-4aaa-a080-c544d3d1ca75", "receiveCount": "1"}
{"requestId": "604cf59b-00f7-400d-8943-0589b496f28f", "operation": "WORKER", "stage": "odczyt_stanu", "outcome": "ALREADY_COMPLETED_SKIPPED", "decision": "APPROVED"}
--- completedAt w tabeli bez zmian:
{
    "status": "COMPLETED",
    "completedAt": "2026-12-14T20:31:27+00:00",
    "decision": "APPROVED"
}

=== 5. Decyzja REJECTED (quantity 6 > 5)
[20:32:38] $ curl -X POST https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests -d '{"requestId":"0306f873-9537-433f-a07a-8dcebba362d5","scenario":"normal","payload":{"sku":"SKU-A","quantity":6}}'
{"requestId": "0306f873-9537-433f-a07a-8dcebba362d5", "status": "PENDING", "statusUrl": "https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/0306f873-9537-433f-a07a-8dcebba362d5"}
HTTP 202
[20:32:39] odczyt 1: COMPLETED
[20:32:39] $ curl https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/0306f873-9537-433f-a07a-8dcebba362d5
{"requestId": "0306f873-9537-433f-a07a-8dcebba362d5", "status": "COMPLETED", "apiVersion": "1.0", "result": {"decision": "REJECTED", "reason": "quantity 6 > 5"}}
HTTP 200

=== 6. Szkic z lab. 4: DRAFT -> PENDING -> COMPLETED
[20:32:40] $ curl https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/4b241e1f-876d-494b-86c1-6c2487a801f9
{"requestId": "4b241e1f-876d-494b-86c1-6c2487a801f9", "status": "DRAFT", "apiVersion": "1.0"}
HTTP 200
[20:32:40] $ curl -X POST https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests -d '{"requestId":"4b241e1f-876d-494b-86c1-6c2487a801f9","scenario":"normal","payload":{"sku":"SKU-A","quantity":2}}'
{"requestId": "4b241e1f-876d-494b-86c1-6c2487a801f9", "status": "PENDING", "statusUrl": "https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/4b241e1f-876d-494b-86c1-6c2487a801f9"}
HTTP 202
[20:32:40] odczyt 1: COMPLETED
[20:32:40] $ curl https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/4b241e1f-876d-494b-86c1-6c2487a801f9
{"requestId": "4b241e1f-876d-494b-86c1-6c2487a801f9", "status": "COMPLETED", "apiVersion": "1.0", "result": {"decision": "APPROVED", "reason": "quantity 2 <= 5"}}
HTTP 200

=== 7. Symulowany błąd wysyłki: QUEUE_URL funkcji API wskazuje na nieistniejącą kolejkę
[20:32:43] $ curl -X POST https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests -d '{"requestId":"52adcd85-e3aa-43ba-be40-ff99bece27f1","scenario":"normal","payload":{"sku":"SKU-A","quantity":1}}'
{"error": "kolejka niedostępna", "detail": "zlecenie zapisane jako PENDING; ponów POST z tym samym requestId", "requestId": "52adcd85-e3aa-43ba-be40-ff99bece27f1"}
HTTP 503
--- rekord został jako PENDING:
[20:32:44] $ curl https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/52adcd85-e3aa-43ba-be40-ff99bece27f1
{"requestId": "52adcd85-e3aa-43ba-be40-ff99bece27f1", "status": "PENDING", "apiVersion": "1.0"}
HTTP 200
--- kolejka przywrócona, ponowienie z tym samym ID -> 202
[20:32:47] $ curl -X POST https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests -d '{"requestId":"52adcd85-e3aa-43ba-be40-ff99bece27f1","scenario":"normal","payload":{"sku":"SKU-A","quantity":1}}'
{"requestId": "52adcd85-e3aa-43ba-be40-ff99bece27f1", "status": "PENDING", "statusUrl": "https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/52adcd85-e3aa-43ba-be40-ff99bece27f1"}
HTTP 202
[20:32:48] odczyt 1: COMPLETED
[20:32:48] $ curl https://kmsafzakgh.execute-api.eu-central-1.amazonaws.com/requests/52adcd85-e3aa-43ba-be40-ff99bece27f1
{"requestId": "52adcd85-e3aa-43ba-be40-ff99bece27f1", "status": "COMPLETED", "apiVersion": "1.0", "result": {"decision": "APPROVED", "reason": "quantity 1 <= 5"}}
HTTP 200

Powiązanie na końcu:
Enabled
```
