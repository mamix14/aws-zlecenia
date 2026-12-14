#!/usr/bin/env bash
# Lab 5 — kolejka SQS + Lambda przetwarzająca + powiązanie (event source mapping).
# Wymaga zasobów z lab. 4 (tabela, rola i funkcja API, HTTP API) — najpierw ./skrypty/lab4.sh
# LocalStack (domyślnie):  ./skrypty/lab5.sh
# Prawdziwe AWS:           CEL=aws ./skrypty/lab5.sh   (profil AWS CLI z AWS_PROFILE, domyślnie bd91615)
set -euo pipefail
cd "$(dirname "$0")/.."

REGION=eu-central-1
export AWS_DEFAULT_REGION=$REGION
if [[ "${CEL:-localstack}" == "aws" ]]; then
  export AWS_PROFILE=${AWS_PROFILE:-bd91615}
  AWS="aws"
else
  export AWS_ACCESS_KEY_ID=test AWS_SECRET_ACCESS_KEY=test
  AWS=".venv/bin/aws --endpoint-url=http://localhost:4566"
fi

TABELA=bd91615-zlecenia
KOLEJKA=bd91615-zlecenia-kolejka
DLQ=bd91615-zlecenia-dlq
ROLA_API=bd91615-api-lambda
FUNKCJA_API=bd91615-api
ROLA_W=bd91615-worker-lambda
FUNKCJA_W=bd91615-worker
TIMEOUT_W=10          # czas działania funkcji przetwarzającej [s]
VISIBILITY=60         # czas ukrycia wiadomości [s] — 6 x timeout funkcji (zalecenie AWS)
MAX_ODBIOROW=5        # po 5 nieudanych odbiorach wiadomość trafia do DLQ
TAGI_KV='owner=bd91615,project=zlecenia'

KONTO=$($AWS sts get-caller-identity --query Account --output text)
echo "Konto: $KONTO, region: $REGION"

echo "### 1. Kolejka martwych wiadomości $DLQ i kolejka standardowa $KOLEJKA"
DLQ_URL=$($AWS sqs create-queue --queue-name $DLQ --tags owner=bd91615,project=zlecenia \
  --query QueueUrl --output text)
DLQ_ARN=$($AWS sqs get-queue-attributes --queue-url "$DLQ_URL" --attribute-names QueueArn \
  --query Attributes.QueueArn --output text)
cat > /tmp/bd91615-kolejka-attr.json <<JSON
{"VisibilityTimeout": "$VISIBILITY",
 "RedrivePolicy": "{\"deadLetterTargetArn\":\"$DLQ_ARN\",\"maxReceiveCount\":\"$MAX_ODBIOROW\"}"}
JSON
KOLEJKA_URL=$($AWS sqs create-queue --queue-name $KOLEJKA --tags owner=bd91615,project=zlecenia \
  --attributes file:///tmp/bd91615-kolejka-attr.json --query QueueUrl --output text 2>/dev/null \
  || $AWS sqs get-queue-url --queue-name $KOLEJKA --query QueueUrl --output text)
$AWS sqs set-queue-attributes --queue-url "$KOLEJKA_URL" --attributes file:///tmp/bd91615-kolejka-attr.json
KOLEJKA_ARN=$($AWS sqs get-queue-attributes --queue-url "$KOLEJKA_URL" --attribute-names QueueArn \
  --query Attributes.QueueArn --output text)
$AWS sqs get-queue-attributes --queue-url "$KOLEJKA_URL" \
  --attribute-names VisibilityTimeout RedrivePolicy --query Attributes --output json
echo "$KOLEJKA_URL"

echo "### 2. Rola API $ROLA_API — dochodzi sqs:SendMessage na $KOLEJKA"
sed "s/ACCOUNT_ID/$KONTO/g" iam/api-policy.json > /tmp/bd91615-api-policy.json
$AWS iam put-role-policy --role-name $ROLA_API --policy-name tabela-i-logi \
  --policy-document file:///tmp/bd91615-api-policy.json

echo "### 3. Funkcja API $FUNKCJA_API — nowy kod (PENDING + wysyłka) i QUEUE_URL"
rm -f /tmp/bd91615-api.zip
(cd lambda/api && zip -q /tmp/bd91615-api.zip handler.py)
$AWS lambda update-function-code --function-name $FUNKCJA_API \
  --zip-file fileb:///tmp/bd91615-api.zip >/dev/null
$AWS lambda wait function-updated-v2 --function-name $FUNKCJA_API
$AWS lambda update-function-configuration --function-name $FUNKCJA_API \
  --environment "{\"Variables\":{\"TABLE_NAME\":\"$TABELA\",\"QUEUE_URL\":\"$KOLEJKA_URL\"}}" >/dev/null
$AWS lambda wait function-updated-v2 --function-name $FUNKCJA_API

echo "### 4. Rola przetwarzająca $ROLA_W (własna kolejka, stan, logi)"
$AWS iam create-role --role-name $ROLA_W \
  --assume-role-policy-document file://iam/api-trust.json \
  --tags Key=owner,Value=bd91615 Key=project,Value=zlecenia >/dev/null 2>&1 || true
sed "s/ACCOUNT_ID/$KONTO/g" iam/worker-policy.json > /tmp/bd91615-worker-policy.json
$AWS iam put-role-policy --role-name $ROLA_W --policy-name kolejka-stan-logi \
  --policy-document file:///tmp/bd91615-worker-policy.json
ROLA_W_ARN=$($AWS iam get-role --role-name $ROLA_W --query Role.Arn --output text)
echo "$ROLA_W_ARN"

echo "### 5. Funkcja przetwarzająca $FUNKCJA_W (timeout ${TIMEOUT_W}s < visibility ${VISIBILITY}s)"
rm -f /tmp/bd91615-worker.zip
(cd lambda/worker && zip -q /tmp/bd91615-worker.zip handler.py)
if $AWS lambda get-function --function-name $FUNKCJA_W >/dev/null 2>&1; then
  $AWS lambda update-function-code --function-name $FUNKCJA_W \
    --zip-file fileb:///tmp/bd91615-worker.zip >/dev/null
else
  [[ "${CEL:-localstack}" == "aws" ]] && sleep 10   # propagacja nowej roli w IAM
  $AWS lambda create-function --function-name $FUNKCJA_W \
    --runtime python3.12 --handler handler.handler --timeout $TIMEOUT_W \
    --role "$ROLA_W_ARN" --zip-file fileb:///tmp/bd91615-worker.zip \
    --environment "Variables={TABLE_NAME=$TABELA,MAX_QUANTITY=5}" \
    --tags "$TAGI_KV" >/dev/null
fi
$AWS lambda wait function-active-v2 --function-name $FUNKCJA_W

echo "### 6. Powiązanie $KOLEJKA -> $FUNKCJA_W (partia 5, ReportBatchItemFailures)"
UUID_MAP=$($AWS lambda list-event-source-mappings --function-name $FUNKCJA_W \
  --event-source-arn "$KOLEJKA_ARN" --query 'EventSourceMappings[0].UUID' --output text)
if [[ "$UUID_MAP" == "None" || -z "$UUID_MAP" ]]; then
  UUID_MAP=$($AWS lambda create-event-source-mapping --function-name $FUNKCJA_W \
    --event-source-arn "$KOLEJKA_ARN" --batch-size 5 \
    --function-response-types ReportBatchItemFailures --query UUID --output text)
fi
$AWS lambda get-event-source-mapping --uuid "$UUID_MAP" \
  --query '{UUID:UUID,Stan:State,Partia:BatchSize,Odpowiedz:FunctionResponseTypes}' --output json
echo "$UUID_MAP" > .mapping-uuid
