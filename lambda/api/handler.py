"""Lambda API — POST /requests i GET /requests/{id} (wariant: zamówienia).

Stan zleceń w DynamoDB, klucz partycji `requestId`.
Lab 4: nowe poprawne zlecenie zapisywane jako szkic DRAFT (201).
"""
import base64
import json
import os
import uuid
from datetime import datetime, timezone

import boto3
from botocore.exceptions import ClientError

API_VERSION = "1.0"
TABLE_NAME = os.environ["TABLE_NAME"]
SCENARIOS = {"normal", "transient_once"}
TOP_FIELDS = {"requestId", "scenario", "payload"}
PAYLOAD_FIELDS = {"sku", "quantity"}

_kw = {}
if os.environ.get("AWS_ENDPOINT_URL"):  # LocalStack wstrzykuje własny endpoint
    _kw["endpoint_url"] = os.environ["AWS_ENDPOINT_URL"]
table = boto3.resource("dynamodb", **_kw).Table(TABLE_NAME)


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
            Item={"requestId": request_id, "status": "DRAFT", "scenario": scenario,
                  "payload": payload, "fingerprint": fp, "apiVersion": API_VERSION,
                  "createdAt": now},
            ConditionExpression="attribute_not_exists(requestId)",
        )
    except ClientError as e:
        if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        existing = table.get_item(Key={"requestId": request_id}, ConsistentRead=True).get("Item")
        if existing and existing.get("fingerprint") == fp:
            log(request_id, "POST", "DRAFT_EXISTS_200")
            return respond(200, {"requestId": request_id, "status": existing["status"],
                                 "statusUrl": url})
        log(request_id, "POST", "CONFLICT_409")
        return respond(409, {"error": "konflikt",
                             "detail": "zlecenie o tym requestId istnieje z innymi danymi; zachowano poprzedni zapis",
                             "requestId": request_id})

    log(request_id, "POST", "DRAFT_CREATED_201")
    return respond(201, {"requestId": request_id, "status": "DRAFT", "statusUrl": url})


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
    body = {"requestId": request_id, "status": item["status"],
            "apiVersion": item.get("apiVersion", API_VERSION)}
    if item["status"] == "COMPLETED" and "result" in item:
        body["result"] = item["result"]
    return respond(200, body)


def handler(event, context):
    route = event.get("routeKey", "")
    if route == "POST /requests":
        return create_request(event)
    if route == "GET /requests/{id}":
        return get_request(event)
    return respond(404, {"error": f"nieznana trasa {route}"})
