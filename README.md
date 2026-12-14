# Projekt AWS — asynchroniczne przetwarzanie zleceń

Autor: Bartosz Dainowski (91615) · praca indywidualna

## Ustalenia projektu

| Ustalenie | Wartość |
| --- | --- |
| Wariant | **Zamówienia** — `sku` (niepusty tekst) + `quantity` (dodatnia liczba całkowita), decyzja `APPROVED` / `REJECTED` |
| Region | `eu-central-1` (Frankfurt) |
| Środowisko | LocalStack Pro w Dockerze (`compose.yaml`, `ENFORCE_IAM=1`); docelowo to samo w AWS |
| Oznaczanie zasobów | prefiks nazw `bd91615-` + tagi `owner=bd91615`, `project=zlecenia` |
| Bucket danych | `bd91615-zlecenia-dane` (własny, prywatny, Block Public Access włączony) |
| Mój prefiks danych | `bd91615/input/` |
| Prefiks kontrolny | `kontrola/` (poza zakresem roli czytelnika) |

## Lista własnych zasobów

| Zasób | Nazwa | Od lab. |
| --- | --- | --- |
| S3 bucket | `bd91615-zlecenia-dane` | 3 |
| Obiekt S3 (próbka) | `bd91615/input/zlecenia.csv` | 3 |
| Obiekt S3 (kontrolny) | `kontrola/kontrola.csv` | 3 |
| Rola IAM | `bd91615-czytelnik-input` (polityka inline `odczyt-input`) | 3 |
| Tabela DynamoDB | `bd91615-zlecenia` (klucz partycji `requestId`) | 4 |
| Rola wykonawcza Lambda API | `bd91615-api-lambda` (polityka inline `tabela-i-logi`) | 4 |
| Funkcja Lambda API | `bd91615-api` (`lambda/api/handler.py`) | 4 |
| HTTP API | `bd91615-zlecenia-api`: `POST /requests`, `GET /requests/{id}` | 4 |
| Kolejka SQS (standardowa) | `bd91615-zlecenia-kolejka` (visibility 60 s, DLQ po 5 odbiorach) | 5 |
| Kolejka martwych wiadomości | `bd91615-zlecenia-dlq` | 5 |
| Rola wykonawcza Lambda przetwarzającej | `bd91615-worker-lambda` (polityka inline `kolejka-stan-logi`) | 5 |
| Funkcja Lambda przetwarzająca | `bd91615-worker` (`lambda/worker/handler.py`, timeout 10 s) | 5 |
| Powiązanie SQS → Lambda | event source mapping, partia 5, `ReportBatchItemFailures` | 5 |
| Repozytorium ECR (prywatne) | `bd91615-reguly` (tagi niezmienne `sha-<commit>`, skan przy push) | 7 |
| Dostawca OIDC | `token.actions.githubusercontent.com` | 7 |
| Rola wdrożeniowa GitHub Actions | `bd91615-github-deploy` (polityka inline `lambda-api-i-ecr`) | 7 |

Środowisko: prawdziwe AWS, konto własne, region `eu-central-1` (od lab. 5; skrypty działają też na LocalStack).

## Tożsamości

- **Wdrażająca (admin)** — przygotowuje zasoby i role. W AWS: użytkownik IAM `bartek-admin` (sesja przez `aws login`, bez stałych kluczy na dysku); konto główne tylko do rozliczeń. W LocalStack: `arn:aws:iam::000000000000:root`.
- **API** — `bd91615-api-lambda`: `PutItem`/`GetItem`/`UpdateItem` na tabeli, `sqs:SendMessage` tylko na `bd91615-zlecenia-kolejka`, logi własnej funkcji.
- **Wdrożeniowa (GitHub Actions)** — `bd91615-github-deploy`, przyjmowana przez OIDC tylko z tego repozytorium i gałęzi `main`: aktualizacja kodu `bd91615-api` i publikacja obrazów w `bd91615-reguly`.
- **Przetwarzanie** — `bd91615-worker-lambda`: `ReceiveMessage`/`DeleteMessage`/`GetQueueAttributes` na własnej kolejce, `GetItem`/`UpdateItem` na tabeli, logi własnej funkcji.
- **Czytelnik** — `bd91615-czytelnik-input`, wyłącznie `s3:GetObject` na `bd91615-zlecenia-dane/bd91615/input/*`. Bez `s3:ListBucket`: plik jest odczytywany pod znanym kluczem, więc listowanie nie jest potrzebne (zasada najmniejszych uprawnień).

## API — ustalenia

- `apiVersion`: tekst — wersja działającego kodu API (stała `API_VERSION`), `"1.0"` do lab. 6, `"1.1"` od wdrożenia z GitHub Actions w lab. 7.
- Stany: `DRAFT` (lab 4) → `PENDING` → `COMPLETED`; nowe zlecenie od lab. 5: `PENDING` → `COMPLETED`.
- `POST` nowego zlecenia: zapis `PENDING`, wysyłka do SQS, **`202`** dopiero po potwierdzeniu wysyłki. Gdy wysyłka się nie uda: **`503`**, rekord zostaje `PENDING`, ponowienie z tym samym ID wysyła komunikat jeszcze raz.
- Ponowienie z tym samym ID i tymi samymi danymi: `PENDING` → `202` (ponowna wysyłka), `DRAFT` → przejście do `PENDING` i `202`, `COMPLETED` → **`200` z zachowanym wynikiem** (bez wysyłki). Inne dane → `409`, rekord bez zmian.
- Komunikat w kolejce (minimalny): `{"requestId": "<uuid>"}` — dane zlecenia funkcja czyta z tabeli, ten sam `requestId` w rekordzie, komunikacie, logach i odpowiedzi.
- Decyzja (od lab. 6, moduł `lambda/worker/reguly.py`): migawka dostępności SKU-A = 5, SKU-B = 2, wspólna dla wszystkich zleceń. `GET` dla `COMPLETED` zwraca `result: {decision, reason}`. Kody `reason`: `IN_STOCK` (`APPROVED`, ilość do limitu włącznie), `OUT_OF_STOCK` (`REJECTED`, ilość ponad limit), `UNKNOWN_SKU` (`REJECTED`, produkt spoza migawki).
- `scenario=transient_once`: pierwsza próba kończy się kontrolowanym błędem (licznik `attempts` w DynamoDB, atomowe `ADD`), rekord wraca do kolejki po visibility timeout, druga próba stosuje zwykłe reguły. Błąd przejściowy nie jest odrzuceniem.
- Idempotencja przetwarzania: wynik zapisywany warunkowo (`status = PENDING`). Powtórne dostarczenie widzi `COMPLETED` i pomija zapis (`ALREADY_COMPLETED_SKIPPED`); wyścig dwóch wywołań kończy się jednym zapisem (`WRITE_SKIPPED_CONDITION`).
- Błąd jednego rekordu w partii: funkcja zwraca `batchItemFailures` — do kolejki wraca tylko ten rekord, pozostałe są usuwane; po 5 nieudanych odbiorach wiadomość trafia do DLQ.
- Logi (JSON): `requestId`, `stage` (`przyjecie`, `wyslanie_do_kolejki`, `start_przetwarzania`, `odczyt_stanu`, `zapis_decyzji`) i `outcome`.
- Przykładowe żądanie (nadaj nowe `requestId`):

```bash
curl -s -X POST "$(cat .api-url)/requests" -H 'Content-Type: application/json' \
  -d '{"requestId":"'$(uuidgen | tr A-Z a-z)'","scenario":"normal","payload":{"sku":"SKU-A","quantity":2}}'
curl -s "$(cat .api-url)/requests/<requestId>"
```

## Uruchomienie

```bash
# token LocalStack w .env (LOCALSTACK_AUTH_TOKEN=...), plik poza Git
docker compose up -d
python3 -m venv .venv && .venv/bin/pip install awscli
./skrypty/lab3.sh
./skrypty/lab4.sh          # API; adres trafia do .api-url (CEL=aws ./skrypty/lab4.sh → prawdziwe AWS)
./skrypty/lab4-proby.sh    # próby HTTP
./skrypty/lab5.sh          # kolejka + funkcja przetwarzająca + powiązanie
./skrypty/lab5-proby.sh    # wstrzymanie/wznowienie, ponowienia, powtórne dostarczenie, 503
python3 -m unittest discover -s tests -v   # testy lokalne modułu reguł
./skrypty/lab6.sh          # wdrożenie reguł, 3 kontrolowane przypadki, analiza próbki z S3
./skrypty/lab7.sh          # ECR + OIDC + rola wdrożeniowa; dalej wdraża GitHub Actions po zmianie na main
docker build -t reguly . && docker run -p 8080:8080 reguly   # interfejs HTTP: POST /decide, GET /health
# obrazy z ECR (dla lokalnego klastra: pobrać, potem `kind load docker-image <obraz>`):
aws ecr get-login-password | docker login -u AWS --password-stdin 331195025345.dkr.ecr.eu-central-1.amazonaws.com
docker pull 331195025345.dkr.ecr.eu-central-1.amazonaws.com/bd91615-reguly:sha-8590bc7da071f1a3e5d107506f8d275adae693b7  # wersja 1.0
docker pull 331195025345.dkr.ecr.eu-central-1.amazonaws.com/bd91615-reguly:sha-4b7e0cf571fb0beaf0fdc7d61accfb7a178e40b4  # wersja 2.0
# prawdziwe AWS: aws login --profile bd91615, potem CEL=aws przed każdym skryptem
```

## Laboratoria

| Lab | Wynik | Dowód |
| --- | --- | --- |
| 3. IAM i prywatne S3 | próbka na S3, odczyt dozwolony i odmówiony | [dowody/03-iam-s3.md](dowody/03-iam-s3.md) |
| 4. HTTP API i DynamoDB | szkic `DRAFT` zapisany przez `POST`, odczyt `GET`, 200/409/400/404 | [dowody/04-api-dynamodb.md](dowody/04-api-dynamodb.md) |
| 5. SQS i Lambda przetwarzająca | `202`+`PENDING` przy wstrzymanym konsumencie, `COMPLETED` po wznowieniu, ponowienia `200`, powtórne dostarczenie bez drugiego zapisu, `503` | [dowody/05-sqs-lambda.md](dowody/05-sqs-lambda.md) |
| 6. Reguły i analiza | moduł reguł + testy, zatwierdzenie / odrzucenie / awaria przejściowa, odsetki odrzuceń 25% / 75% / 0% | [dowody/06-reguly-analiza.md](dowody/06-reguly-analiza.md) |
| 7. Docker i GitHub Actions | testy na PR, wdrożenie Lambdy API i obrazu do ECR przez OIDC, `apiVersion` 1.0 → 1.1 | [dowody/07-docker-cicd.md](dowody/07-docker-cicd.md) |
