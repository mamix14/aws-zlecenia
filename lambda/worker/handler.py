"""Lambda przetwarzająca — odbiera zlecenia z SQS (wariant: zamówienia).

Komunikat w kolejce: {"requestId": "<uuid>"} — dane zlecenia czytamy z DynamoDB.
Decyzja: moduł reguly.py (czysta funkcja, testowana lokalnie w tests/).
Awaria przejściowa (scenario=transient_once): licznik prób `attempts` w DynamoDB
(atomowe ADD). Pierwsza próba kończy się kontrolowanym błędem -> rekord wraca
do kolejki po visibility timeout; kolejna próba (także w innym środowisku
wykonawczym Lambdy) widzi attempts >= 2 i stosuje zwykłe reguły.
Idempotencja: wynik zapisujemy warunkowo tylko przy stanie PENDING. Powtórne
dostarczenie tej samej wiadomości trafia na COMPLETED i pomija drugi zapis.
Błędy partii: ReportBatchItemFailures — do kolejki wraca tylko rekord z błędem,
pozostałe wiadomości z partii są usuwane jako obsłużone.
"""
import json
import os
from datetime import datetime, timezone

import boto3
from botocore.exceptions import ClientError

import reguly

TABLE_NAME = os.environ["TABLE_NAME"]

_kw = {}
if os.environ.get("AWS_ENDPOINT_URL"):
    _kw["endpoint_url"] = os.environ["AWS_ENDPOINT_URL"]
table = boto3.resource("dynamodb", **_kw).Table(TABLE_NAME)


def log(request_id, stage, outcome, **extra):
    print(json.dumps({"requestId": request_id, "operation": "WORKER", "stage": stage,
                      "outcome": outcome, **extra}, ensure_ascii=False))


class TransientError(Exception):
    """Kontrolowany błąd pierwszej próby dla scenario=transient_once."""


def next_attempt(request_id):
    """Atomowo zwiększa licznik prób zlecenia i zwraca jego nową wartość."""
    resp = table.update_item(Key={"requestId": request_id},
                             UpdateExpression="ADD attempts :one",
                             ConditionExpression="attribute_exists(requestId)",
                             ExpressionAttributeValues={":one": 1},
                             ReturnValues="UPDATED_NEW")
    return int(resp["Attributes"]["attempts"])


def process(record):
    request_id = json.loads(record["body"])["requestId"]
    receive_count = record.get("attributes", {}).get("ApproximateReceiveCount")
    log(request_id, "start_przetwarzania", "STARTED", messageId=record.get("messageId"),
        receiveCount=receive_count)

    item = table.get_item(Key={"requestId": request_id}, ConsistentRead=True).get("Item")
    if not item:
        log(request_id, "odczyt_stanu", "NOT_FOUND_SKIPPED")
        return
    if item["status"] == "COMPLETED":
        log(request_id, "odczyt_stanu", "ALREADY_COMPLETED_SKIPPED",
            decision=item.get("result", {}).get("decision"))
        return

    attempt = next_attempt(request_id)
    if item.get("scenario") == "transient_once" and attempt == 1:
        log(request_id, "proba_wykonania", "TRANSIENT_FAILURE", attempt=attempt)
        raise TransientError(f"kontrolowana awaria przejściowa, próba {attempt}")
    log(request_id, "proba_wykonania", "ATTEMPT", attempt=attempt)

    p = item["payload"]
    result = reguly.decide(p["sku"], int(p["quantity"]))
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        table.update_item(
            Key={"requestId": request_id},
            UpdateExpression="SET #s = :c, #r = :r, completedAt = :t",
            ConditionExpression="#s = :p",  # tylko PENDING -> COMPLETED, nigdy drugi raz
            ExpressionAttributeNames={"#s": "status", "#r": "result"},
            ExpressionAttributeValues={":c": "COMPLETED", ":p": "PENDING", ":r": result, ":t": now},
        )
    except ClientError as e:
        if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        # Równoległe wywołanie zdążyło zapisać wynik — nasz zapis pominięty.
        log(request_id, "zapis_decyzji", "WRITE_SKIPPED_CONDITION")
        return
    log(request_id, "zapis_decyzji", "COMPLETED", decision=result["decision"],
        reason=result["reason"], attempt=attempt)


def handler(event, context):
    failures = []
    for record in event.get("Records", []):
        try:
            process(record)
        except Exception as e:  # błąd jednego rekordu nie blokuje reszty partii
            try:
                rid = json.loads(record.get("body") or "{}").get("requestId")
            except (ValueError, AttributeError):
                rid = None
            print(json.dumps({"requestId": rid, "operation": "WORKER", "stage": "blad_rekordu",
                              "transient": isinstance(e, TransientError),
                              "messageId": record.get("messageId"),
                              "error": f"{type(e).__name__}: {e}"}, ensure_ascii=False))
            failures.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failures}
