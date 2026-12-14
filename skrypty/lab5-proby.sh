#!/usr/bin/env bash
# Lab 5 — próby: wstrzymany konsument, wznowienie, ponowienia, powtórne dostarczenie, 503.
# CEL=aws ./skrypty/lab5-proby.sh   (adres API z .api-url, UUID powiązania z .mapping-uuid)
set -uo pipefail
cd "$(dirname "$0")/.."
export AWS_DEFAULT_REGION=eu-central-1
if [[ "${CEL:-localstack}" == "aws" ]]; then
  export AWS_PROFILE=${AWS_PROFILE:-bd91615}; AWS="aws"
else
  export AWS_ACCESS_KEY_ID=test AWS_SECRET_ACCESS_KEY=test
  AWS=".venv/bin/aws --endpoint-url=http://localhost:4566"
fi
URL=$(cat .api-url); MAP=$(cat .mapping-uuid)
KOLEJKA_URL=$($AWS sqs get-queue-url --queue-name bd91615-zlecenia-kolejka --query QueueUrl --output text)
nowe_id() { uuidgen | tr 'A-Z' 'a-z'; }
teraz() { date -u +%H:%M:%S; }
post() { echo "[$(teraz)] \$ curl -X POST $URL/requests -d '$1'"
         curl -s -X POST "$URL/requests" -H 'Content-Type: application/json' -d "$1" -w '\nHTTP %{http_code}\n'; }
get()  { echo "[$(teraz)] \$ curl $URL/requests/$1"
         curl -s "$URL/requests/$1" -w '\nHTTP %{http_code}\n'; }
dane() { echo '{"requestId":"'$1'","scenario":"normal","payload":{"sku":"SKU-A","quantity":'$2'}}'; }
czekaj_completed() {  # odczyt co 5 s, najwyżej 3 minuty
  for i in $(seq 1 36); do
    S=$(curl -s "$URL/requests/$1" | python3 -c "import json,sys; print(json.load(sys.stdin)['status'])")
    echo "[$(teraz)] odczyt $i: $S"; [[ "$S" == "COMPLETED" ]] && return 0; sleep 5
  done; return 1; }
stan_mapowania() {  # czeka, aż powiązanie osiągnie zadany stan
  for i in $(seq 1 60); do
    S=$($AWS lambda get-event-source-mapping --uuid "$MAP" --query State --output text)
    [[ "$S" == "$1" ]] && { echo "[$(teraz)] powiązanie: $S"; return 0; }; sleep 5
  done; echo "powiązanie nie osiągnęło stanu $1 (jest $S)"; }
logi() {  # wpisy CloudWatch funkcji przetwarzającej dla danego ID
  sleep 10
  $AWS logs filter-log-events --log-group-name /aws/lambda/bd91615-worker \
    --filter-pattern "\"$1\"" --start-time $(( ($(date +%s) - 900) * 1000 )) \
    --query 'events[].message' --output text | tr '\t' '\n' | sed '/^$/d'; }

ID=$(nowe_id)
echo "API: $URL"; echo "requestId: $ID"
echo; echo "=== 1. Konsument wstrzymany: nowe zlecenie -> 202 i PENDING"
$AWS lambda update-event-source-mapping --uuid "$MAP" --no-enabled >/dev/null
stan_mapowania Disabled
# Po zmianie stanu na Disabled pobieranie z kolejki wygasa jeszcze przez chwilę — odczekaj,
# żeby nowe zlecenie na pewno nie zostało odebrane.
echo "[$(teraz)] odczekanie 90 s po wyłączeniu powiązania"; sleep 90
post "$(dane $ID 3)"
get "$ID"
for t in 30 60; do sleep 30; echo "--- po $t s nadal PENDING (nikt nie odbiera z kolejki):"; get "$ID"; done
echo "--- wiadomość czeka w kolejce:"
$AWS sqs get-queue-attributes --queue-url "$KOLEJKA_URL" --attribute-names ApproximateNumberOfMessages \
  --query Attributes --output json

echo; echo "=== 2. Wznowienie odbioru -> COMPLETED z decyzją + wpis w CloudWatch Logs"
$AWS lambda update-event-source-mapping --uuid "$MAP" --enabled >/dev/null
stan_mapowania Enabled
czekaj_completed "$ID"
get "$ID"
echo "--- CloudWatch Logs /aws/lambda/bd91615-worker, filtr \"$ID\":"
logi "$ID"

echo; echo "=== 3. Powtórny POST zakończonego zlecenia -> 200 z wynikiem"
post "$(dane $ID 3)"
echo "--- ten sam ID, zmienione dane -> 409, wynik bez zmian"
post "$(dane $ID 9)"
get "$ID"

echo; echo "=== 4. Powtórne dostarczenie tej samej wiadomości (sqs send-message, ta sama treść)"
$AWS dynamodb get-item --table-name bd91615-zlecenia --key '{"requestId":{"S":"'$ID'"}}' \
  --query 'Item.{status:status.S,completedAt:completedAt.S}' --output json
$AWS sqs send-message --queue-url "$KOLEJKA_URL" --message-body '{"requestId":"'$ID'"}' \
  --query MessageId --output text
sleep 15
echo "--- log drugiego wykonania (pomija zapis):"
logi "$ID" | grep -E "STARTED|SKIPPED|COMPLETED"
echo "--- completedAt w tabeli bez zmian:"
$AWS dynamodb get-item --table-name bd91615-zlecenia --key '{"requestId":{"S":"'$ID'"}}' \
  --query 'Item.{status:status.S,completedAt:completedAt.S,decision:result.M.decision.S}' --output json

echo; echo "=== 5. Decyzja REJECTED (quantity 6 > 5)"
ID2=$(nowe_id); post "$(dane $ID2 6)"; czekaj_completed "$ID2"; get "$ID2"

echo; echo "=== 6. Szkic z lab. 4: DRAFT -> PENDING -> COMPLETED"
ID3=$(nowe_id)
$AWS dynamodb put-item --table-name bd91615-zlecenia --item '{"requestId":{"S":"'$ID3'"},"status":{"S":"DRAFT"},"scenario":{"S":"normal"},"payload":{"M":{"sku":{"S":"SKU-A"},"quantity":{"N":"2"}}},"fingerprint":{"S":"{\"payload\":{\"quantity\":2,\"sku\":\"SKU-A\"},\"scenario\":\"normal\"}"},"apiVersion":{"S":"1.0"}}'
get "$ID3"
post "$(dane $ID3 2)"; czekaj_completed "$ID3"; get "$ID3"

echo; echo "=== 7. Symulowany błąd wysyłki: QUEUE_URL funkcji API wskazuje na nieistniejącą kolejkę"
ENV_OK=$($AWS lambda get-function-configuration --function-name bd91615-api --query Environment --output json)
ZLA=$(echo "$KOLEJKA_URL" | sed 's/bd91615-zlecenia-kolejka/bd91615-nie-istnieje/')
$AWS lambda update-function-configuration --function-name bd91615-api \
  --environment '{"Variables":{"TABLE_NAME":"bd91615-zlecenia","QUEUE_URL":"'$ZLA'"}}' >/dev/null
$AWS lambda wait function-updated-v2 --function-name bd91615-api
ID4=$(nowe_id); post "$(dane $ID4 1)"
echo "--- rekord został jako PENDING:"; get "$ID4"
$AWS lambda update-function-configuration --function-name bd91615-api --environment "$ENV_OK" >/dev/null
$AWS lambda wait function-updated-v2 --function-name bd91615-api
echo "--- kolejka przywrócona, ponowienie z tym samym ID -> 202"
post "$(dane $ID4 1)"; czekaj_completed "$ID4"; get "$ID4"

echo; echo "Powiązanie na końcu:"
$AWS lambda get-event-source-mapping --uuid "$MAP" --query State --output text
