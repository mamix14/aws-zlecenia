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

## Tożsamości

- **Wdrażająca (admin)** — przygotowuje bucket, wgrywa pliki, tworzy role. W LocalStack: `arn:aws:iam::000000000000:root`.
- **Czytelnik** — `bd91615-czytelnik-input`, wyłącznie `s3:GetObject` na `bd91615-zlecenia-dane/bd91615/input/*`. Bez `s3:ListBucket`: plik jest odczytywany pod znanym kluczem, więc listowanie nie jest potrzebne (zasada najmniejszych uprawnień).

## API — ustalenia

- `apiVersion`: tekst, obecna wartość `"1.0"`.
- Stany: `DRAFT` (lab 4), dalej `PENDING`, `COMPLETED`.
- Ponowienie z tym samym ID i tymi samymi danymi → `200` (jeden szkic); inne dane → `409`, rekord bez zmian.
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
```

## Laboratoria

| Lab | Wynik | Dowód |
| --- | --- | --- |
| 3. IAM i prywatne S3 | próbka na S3, odczyt dozwolony i odmówiony | [dowody/03-iam-s3.md](dowody/03-iam-s3.md) |
| 4. HTTP API i DynamoDB | szkic `DRAFT` zapisany przez `POST`, odczyt `GET`, 200/409/400/404 | [dowody/04-api-dynamodb.md](dowody/04-api-dynamodb.md) |
