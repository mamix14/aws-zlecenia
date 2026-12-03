# Lab 4 — HTTP API i stan w DynamoDB (dowód)

**Zasoby:** tabela `bd91615-zlecenia` (klucz partycji `requestId`, PAY_PER_REQUEST),
funkcja `bd91615-api` (Python 3.12), rola wykonawcza `bd91615-api-lambda`,
HTTP API `bd91615-zlecenia-api` z trasami `POST /requests` i `GET /requests/{id}`
(integracja AWS_PROXY, payload 2.0, stage `$default`), region `eu-central-1`.

Wdrożenie: `./skrypty/lab4.sh` · próby: `./skrypty/lab4-proby.sh` (każde uruchomienie = nowe UUID).

## Zapis prób HTTP

```text
API: http://98fb9bcd.execute-api.localhost.localstack.cloud:4566
requestId: b9674a1c-f618-46b3-b0c7-78b38f062b92

--- 1. Poprawny POST (nowe ID) — oczekiwane 201
$ curl -s -X POST http://98fb9bcd.execute-api.localhost.localstack.cloud:4566/requests -H 'Content-Type: application/json' -d '{"requestId":"b9674a1c-f618-46b3-b0c7-78b38f062b92","scenario":"normal","payload":{"sku":"SKU-A","quantity":2}}'
{"requestId": "b9674a1c-f618-46b3-b0c7-78b38f062b92", "status": "DRAFT", "statusUrl": "http://98fb9bcd.execute-api.localhost.localstack.cloud:4566/requests/b9674a1c-f618-46b3-b0c7-78b38f062b92"}
HTTP 201

--- 2. GET pod zwróconym statusUrl — oczekiwane 200, DRAFT, apiVersion
$ curl -s http://98fb9bcd.execute-api.localhost.localstack.cloud:4566/requests/b9674a1c-f618-46b3-b0c7-78b38f062b92
{"requestId": "b9674a1c-f618-46b3-b0c7-78b38f062b92", "status": "DRAFT", "apiVersion": "1.0"}
HTTP 200

--- 3. Drugi POST z tymi samymi danymi (inna kolejność kluczy) — oczekiwane 200
$ curl -s -X POST http://98fb9bcd.execute-api.localhost.localstack.cloud:4566/requests -H 'Content-Type: application/json' -d '{"payload":{"quantity":2,"sku":"SKU-A"},"scenario":"normal","requestId":"b9674a1c-f618-46b3-b0c7-78b38f062b92"}'
{"requestId": "b9674a1c-f618-46b3-b0c7-78b38f062b92", "status": "DRAFT", "statusUrl": "http://98fb9bcd.execute-api.localhost.localstack.cloud:4566/requests/b9674a1c-f618-46b3-b0c7-78b38f062b92"}
HTTP 200

--- 4. POST z tym samym ID i zmienioną quantity — oczekiwane 409
$ curl -s -X POST http://98fb9bcd.execute-api.localhost.localstack.cloud:4566/requests -H 'Content-Type: application/json' -d '{"requestId":"b9674a1c-f618-46b3-b0c7-78b38f062b92","scenario":"normal","payload":{"sku":"SKU-A","quantity":5}}'
{"error": "konflikt", "detail": "zlecenie o tym requestId istnieje z innymi danymi; zachowano poprzedni zapis", "requestId": "b9674a1c-f618-46b3-b0c7-78b38f062b92"}
HTTP 409

--- 5. GET po konflikcie — szkic bez zmian
$ curl -s http://98fb9bcd.execute-api.localhost.localstack.cloud:4566/requests/b9674a1c-f618-46b3-b0c7-78b38f062b92
{"requestId": "b9674a1c-f618-46b3-b0c7-78b38f062b92", "status": "DRAFT", "apiVersion": "1.0"}
HTTP 200

--- 6. POST z błędem składni JSON — oczekiwane 400
$ curl -s -X POST http://98fb9bcd.execute-api.localhost.localstack.cloud:4566/requests -H 'Content-Type: application/json' -d '{"requestId":"e21447f0-d35c-48c1-8778-a4be0ded11e9","scenario":"normal",'
{"error": "niepoprawny JSON", "detail": "Expecting property name enclosed in double quotes (znak 72)"}
HTTP 400

--- 7. POST z quantity: 0 (spoza kontraktu) — oczekiwane 400
$ curl -s -X POST http://98fb9bcd.execute-api.localhost.localstack.cloud:4566/requests -H 'Content-Type: application/json' -d '{"requestId":"e21447f0-d35c-48c1-8778-a4be0ded11e9","scenario":"normal","payload":{"sku":"SKU-A","quantity":0}}'
{"error": "niepoprawne dane", "detail": "payload.quantity musi być dodatnią liczbą całkowitą"}
HTTP 400

--- 8. POST ze scenario spoza kontraktu — oczekiwane 400
$ curl -s -X POST http://98fb9bcd.execute-api.localhost.localstack.cloud:4566/requests -H 'Content-Type: application/json' -d '{"requestId":"e21447f0-d35c-48c1-8778-a4be0ded11e9","scenario":"fast","payload":{"sku":"SKU-A","quantity":1}}'
{"error": "niepoprawne dane", "detail": "scenario musi mieć wartość normal lub transient_once"}
HTTP 400

--- 9. GET dla ID z odrzuconych prób 6–8 — oczekiwane 404 (nic nie zapisano)
$ curl -s http://98fb9bcd.execute-api.localhost.localstack.cloud:4566/requests/e21447f0-d35c-48c1-8778-a4be0ded11e9
{"error": "nie znaleziono", "requestId": "e21447f0-d35c-48c1-8778-a4be0ded11e9"}
HTTP 404

--- 10. GET dla innego, poprawnego UUID — oczekiwane 404
$ curl -s http://98fb9bcd.execute-api.localhost.localstack.cloud:4566/requests/a4c4b948-b72f-43ab-a967-ef4a49d1f06d
{"error": "nie znaleziono", "requestId": "a4c4b948-b72f-43ab-a967-ef4a49d1f06d"}
HTTP 404
```

Wszystkie odpowiedzi pochodzą z kodu funkcji (JSON z polem `error`/`status`), a nie z API Gateway
(ten zwraca np. `{"message":"Not Found"}` przy nieistniejącej trasie).

## Fragment logu CloudWatch (`/aws/lambda/bd91615-api`) dla tego samego ID

```text
{"requestId": "b9674a1c-f618-46b3-b0c7-78b38f062b92", "operation": "POST", "outcome": "DRAFT_CREATED_201"}
{"requestId": "b9674a1c-f618-46b3-b0c7-78b38f062b92", "operation": "GET", "outcome": "FOUND_200", "status": "DRAFT"}
{"requestId": "b9674a1c-f618-46b3-b0c7-78b38f062b92", "operation": "POST", "outcome": "DRAFT_EXISTS_200"}
{"requestId": "b9674a1c-f618-46b3-b0c7-78b38f062b92", "operation": "POST", "outcome": "CONFLICT_409"}
{"requestId": "b9674a1c-f618-46b3-b0c7-78b38f062b92", "operation": "GET", "outcome": "FOUND_200", "status": "DRAFT"}
```

## Stan w DynamoDB po próbach

`scan` z filtrem na ten `requestId` zwraca `Count: 1` — jeden szkic, `status = DRAFT`, `quantity = 2`
(próba 4 z `quantity = 5` nie nadpisała rekordu).

## Decyzje

- **Klucz partycji `requestId`** — odczyt zawsze po jednym ID, więc wystarcza `GetItem`.
- **Zapis warunkowy** `attribute_not_exists(requestId)` — rekord powstaje tylko pod wolnym kluczem.
  Przy dwóch równoczesnych `POST` z tym samym ID wygrywa jeden zapis, drugi dostaje
  `ConditionalCheckFailedException` i przechodzi do porównania danych → `200` albo `409`. Nie ma okna
  „sprawdź, potem zapisz”.
- **Porównanie danych** — w rekordzie zapisany jest `fingerprint`: JSON `scenario` + `payload`
  z posortowanymi kluczami. Kolejność kluczy w żądaniu nie zmienia znaczenia (próba 3).
- **Spójność odczytu** — `GetItem` z `ConsistentRead=True`, więc `GET` od razu po `POST` widzi zapis.
- **Walidacja (400)** — poprawny JSON-obiekt; dokładnie pola `requestId`, `scenario`, `payload`;
  `requestId` = UUID (zapisywany w postaci kanonicznej, małymi literami); `scenario` ∈ {`normal`, `transient_once`};
  `payload` = dokładnie `sku` (niepusty tekst) i `quantity` (dodatnia liczba całkowita, nie `true`).
  Odrzucone żądanie nie dotyka tabeli (próba 9: `404` dla ID z prób 6–8).
- **`apiVersion`** — tekst, wartość `"1.0"`, zapisywany w rekordzie i zwracany przez `GET`.
- **Rola wykonawcza** — tylko `dynamodb:PutItem`, `dynamodb:GetItem` na ARN tej tabeli oraz
  `logs:CreateLogGroup/CreateLogStream/PutLogEvents` na grupie `/aws/lambda/bd91615-api*`
  ([iam/api-policy.json](../iam/api-policy.json)).
- **Logi** — jedna linia JSON na wywołanie: `requestId`, `operation`, `outcome`
  (`DRAFT_CREATED_201`, `DRAFT_EXISTS_200`, `CONFLICT_409`, `REJECTED_400`, `FOUND_200`, `NOT_FOUND_404`).
