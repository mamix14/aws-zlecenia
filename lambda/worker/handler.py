"""Lambda przetwarzająca — odbiera zlecenia z SQS (wariant: zamówienia).

Komunikat w kolejce: {"requestId": "<uuid>"} — dane zlecenia czytamy z DynamoDB.
Decyzja (prosta, przewidywalna; pełne reguły na lab. 6):
    quantity <= MAX_QUANTITY  -> APPROVED
    quantity >  MAX_QUANTITY  -> REJECTED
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

TABLE_NAME = os.environ["TABLE_NAME"]
MAX_QUANTITY = int(os.environ.get("MAX_QUANTITY", "5"))

_kw = {}
if os.environ.get("AWS_ENDPOINT_URL"):
    _kw["endpoint_url"] = os.environ["AWS_ENDPOINT_URL"]
table = boto3.resource("dynamodb", **_kw).Table(TABLE_NAME)


def log(request_id, stage, outcome, **extra):
    print(json.dumps({"requestId": request_id, "operation": "WORKER", "stage": stage,
                      "outcome": outcome, **extra}, ensure_ascii=False))


def decide(item):
    quantity = int(item["payload"]["quantity"])
    if quantity <= MAX_QUANTITY:
        return {"decision": "APPROVED", "reason": f"quantity {quantity} <= {MAX_QUANTITY}"}
    return {"decision": "REJECTED", "reason": f"quantity {quantity} > {MAX_QUANTITY}"}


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

    result = decide(item)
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
    log(request_id, "zapis_decyzji", "COMPLETED", decision=result["decision"])


def handler(event, context):
    failures = []
    for record in event.get("Records", []):
        try:
            process(record)
        except Exception as e:  # błąd jednego rekordu nie blokuje reszty partii
            print(json.dumps({"operation": "WORKER", "stage": "blad_rekordu",
                              "messageId": record.get("messageId"),
                              "error": f"{type(e).__name__}: {e}"}, ensure_ascii=False))
            failures.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failures}
