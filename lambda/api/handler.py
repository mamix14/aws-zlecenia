"""Lambda API — POST /requests i GET /requests/{id} (wariant: zamówienia).

Stan zleceń w DynamoDB, klucz partycji `requestId`.
Lab 4: nowe poprawne zlecenie zapisywane jako szkic DRAFT (201).
Lab 5: zlecenie zapisywane jako PENDING i wysyłane do SQS; 202 dopiero po
potwierdzonej wysyłce, 503 gdy wysyłka się nie powiodła (rekord zostaje PENDING,
ponowienie z tym samym ID wysyła komunikat jeszcze raz). Wynik liczy funkcja
przetwarzająca (lambda/worker), GET pokazuje COMPLETED z decyzją.
"""
import base64
import json
import os
import uuid
from datetime import datetime, timezone

import boto3
from botocore.exceptions import BotoCoreError, ClientError

API_VERSION = "1.1"
TABLE_NAME = os.environ["TABLE_NAME"]
QUEUE_URL = os.environ.get("QUEUE_URL", "")
SCENARIOS = {"normal", "transient_once"}
TOP_FIELDS = {"requestId", "scenario", "payload"}
PAYLOAD_FIELDS = {"sku", "quantity"}

_kw = {}
if os.environ.get("AWS_ENDPOINT_URL"):  # LocalStack wstrzykuje własny endpoint
    _kw["endpoint_url"] = os.environ["AWS_ENDPOINT_URL"]
table = boto3.resource("dynamodb", **_kw).Table(TABLE_NAME)
sqs = boto3.client("sqs", **_kw)


class BadRequest(Exception):
    pass


def log(request_id, operation, outcome, **extra):
    """Jedna linia JSON w CloudWatch Logs: ID zlecenia + wynik operacji."""
    print(json.dumps({"requestId": request_id, "operation": operation,
                      "outcome": outcome, **extra}, ensure_ascii=False))


def respond(status, body):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body, ensure_ascii=False),
    }


def parse_uuid(value, field):
    if not isinstance(value, str):
        raise BadRequest(f"{field} musi być tekstem z UUID")
    try:
        return str(uuid.UUID(value))  # postać kanoniczna, małe litery
    except ValueError:
        raise BadRequest(f"{field} nie jest poprawnym UUID")


def validate(body):
    if not isinstance(body, dict):
        raise BadRequest("treść żądania musi być obiektem JSON")
    missing = TOP_FIELDS - body.keys()
    extra = body.keys() - TOP_FIELDS
    if missing:
        raise BadRequest(f"brak pól: {', '.join(sorted(missing))}")
    if extra:
        raise BadRequest(f"nieznane pola: {', '.join(sorted(extra))}")

    request_id = parse_uuid(body["requestId"], "requestId")
    scenario = body["scenario"]
    if scenario not in SCENARIOS:
        raise BadRequest("scenario musi mieć wartość normal lub transient_once")

    payload = body["payload"]
    if not isinstance(payload, dict):
        raise BadRequest("payload musi być obiektem")
    missing = PAYLOAD_FIELDS - payload.keys()
    extra = payload.keys() - PAYLOAD_FIELDS
    if missing:
        raise BadRequest(f"brak pól w payload: {', '.join(sorted(missing))}")
    if extra:
        raise BadRequest(f"nieznane pola w payload: {', '.join(sorted(extra))}")
    sku, quantity = payload["sku"], payload["quantity"]
    if not isinstance(sku, str) or not sku.strip():
        raise BadRequest("payload.sku musi być niepustym tekstem")
    # bool to podklasa int w Pythonie — true nie jest ilością
    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
        raise BadRequest("payload.quantity musi być dodatnią liczbą całkowitą")

    return request_id, scenario, {"sku": sku, "quantity": quantity}


def fingerprint(scenario, payload):
    """Porównanie wartości pól — kolejność kluczy JSON nie ma znaczenia."""
    return json.dumps({"scenario": scenario, "payload": payload},
                      sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def status_url(event, request_id):
    ctx = event.get("requestContext", {})
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    host = headers.get("host") or ctx.get("domainName", "")
    proto = headers.get("x-forwarded-proto", "https").lower()
    stage = ctx.get("stage", "$default")
    prefix = "" if stage == "$default" else f"/{stage}"
    return f"{proto}://{host}{prefix}/requests/{request_id}"


def send_to_queue(request_id):
    """Wysyła minimalny komunikat {"requestId": ...}. Zwraca True po potwierdzeniu SQS."""
    try:
        resp = sqs.send_message(QueueUrl=QUEUE_URL,
                                MessageBody=json.dumps({"requestId": request_id}))
        log(request_id, "POST", "ENQUEUED", stage="wyslanie_do_kolejki",
            messageId=resp.get("MessageId"))
        return True
    except Exception as e:  # brak potwierdzenia = traktujemy jak niewysłane
        log(request_id, "POST", "ENQUEUE_FAILED", stage="wyslanie_do_kolejki",
            error=type(e).__name__)
        return False


def accepted_or_unavailable(request_id, url):
    """202 po potwierdzonej wysyłce, inaczej 503 — rekord PENDING czeka na ponowienie."""
    if send_to_queue(request_id):
        log(request_id, "POST", "ACCEPTED_202", stage="przyjecie")
        return respond(202, {"requestId": request_id, "status": "PENDING", "statusUrl": url})
    log(request_id, "POST", "UNAVAILABLE_503", stage="przyjecie")
    return respond(503, {"error": "kolejka niedostępna",
                         "detail": "zlecenie zapisane jako PENDING; ponów POST z tym samym requestId",
                         "requestId": request_id})


def create_request(event):
    raw = event.get("body") or ""
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw).decode("utf-8", "replace")
    try:
        body = json.loads(raw)
    except json.JSONDecodeError as e:
        log(None, "POST", "REJECTED_400", error=f"zły JSON: {e.msg}")
        return respond(400, {"error": "niepoprawny JSON", "detail": f"{e.msg} (znak {e.pos})"})

    try:
        request_id, scenario, payload = validate(body)
    except BadRequest as e:
        rid = body.get("requestId") if isinstance(body, dict) else None
        log(rid if isinstance(rid, str) else None, "POST", "REJECTED_400", error=str(e))
        return respond(400, {"error": "niepoprawne dane", "detail": str(e)})

    fp = fingerprint(scenario, payload)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    url = status_url(event, request_id)
    try:
        # Zapis warunkowy: rekord powstaje tylko pod wolnym kluczem.
        # Dwa równoczesne POST z tym samym ID — wygrywa jeden, drugi trafia niżej.
        table.put_item(
            Item={"requestId": request_id, "status": "PENDING", "scenario": scenario,
                  "payload": payload, "fingerprint": fp, "apiVersion": API_VERSION,
                  "createdAt": now},
            ConditionExpression="attribute_not_exists(requestId)",
        )
        log(request_id, "POST", "PENDING_SAVED", stage="zapis_stanu")
        return accepted_or_unavailable(request_id, url)
    except ClientError as e:
        if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise

    existing = table.get_item(Key={"requestId": request_id}, ConsistentRead=True).get("Item")
    if not existing or existing.get("fingerprint") != fp:
        log(request_id, "POST", "CONFLICT_409")
        return respond(409, {"error": "konflikt",
                             "detail": "zlecenie o tym requestId istnieje z innymi danymi; zachowano poprzedni zapis",
                             "requestId": request_id})

    status = existing["status"]
    if status == "COMPLETED":
        # Ponowienie zakończonego zlecenia: zwracamy zachowany wynik, nic nie wysyłamy.
        log(request_id, "POST", "COMPLETED_200", stage="ponowienie")
        return respond(200, {"requestId": request_id, "status": "COMPLETED",
                             "result": existing.get("result"), "statusUrl": url})
    if status == "DRAFT":
        # Szkic z lab. 4: przejście DRAFT -> PENDING tylko raz (warunek na stan).
        try:
            table.update_item(Key={"requestId": request_id},
                              UpdateExpression="SET #s = :p, pendingAt = :t",
                              ConditionExpression="#s = :d",
                              ExpressionAttributeNames={"#s": "status"},
                              ExpressionAttributeValues={":p": "PENDING", ":d": "DRAFT", ":t": now})
            log(request_id, "POST", "DRAFT_TO_PENDING", stage="zapis_stanu")
        except ClientError as e:
            if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
                raise  # ktoś inny już przestawił stan — dalej jak dla PENDING
    # PENDING: poprzednia wysyłka mogła się nie udać (503) — wysyłamy ponownie.
    # Podwójny komunikat jest bezpieczny, bo funkcja przetwarzająca jest idempotentna.
    log(request_id, "POST", "PENDING_RETRY", stage="ponowienie")
    return accepted_or_unavailable(request_id, url)


def get_request(event):
    raw_id = (event.get("pathParameters") or {}).get("id", "")
    try:
        request_id = parse_uuid(raw_id, "id")
    except BadRequest as e:
        log(None, "GET", "REJECTED_400", error=str(e))
        return respond(400, {"error": "niepoprawny identyfikator", "detail": str(e)})

    # Silnie spójny odczyt — GET zaraz po POST widzi świeży zapis.
    item = table.get_item(Key={"requestId": request_id}, ConsistentRead=True).get("Item")
    if not item:
        log(request_id, "GET", "NOT_FOUND_404")
        return respond(404, {"error": "nie znaleziono", "requestId": request_id})

    log(request_id, "GET", "FOUND_200", status=item["status"])
    # apiVersion = wersja działającego kodu API (zmienia się przy wdrożeniu z CI/CD)
    body = {"requestId": request_id, "status": item["status"], "apiVersion": API_VERSION}
    if item["status"] == "COMPLETED" and "result" in item:
        body["result"] = item["result"]
    return respond(200, body)


def handler(event, context):
    route = event.get("routeKey", "")
    try:
        if route == "POST /requests":
            return create_request(event)
        if route == "GET /requests/{id}":
            return get_request(event)
    except (ClientError, BotoCoreError) as e:  # throttling, zerwane połączenie — chwilowa niedostępność, nie 500
        code = e.response["Error"]["Code"] if isinstance(e, ClientError) else type(e).__name__
        log(None, route, "UNAVAILABLE_503", error=code)
        return respond(503, {"error": "usługa chwilowo niedostępna", "detail": "ponów żądanie z tym samym requestId"})
    return respond(404, {"error": f"nieznana trasa {route}"})
