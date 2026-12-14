#!/usr/bin/env bash
# Lab 6 — reguły biznesowe: testy lokalne, wdrożenie funkcji przetwarzającej, trzy kontrolowane
# przypadki (zatwierdzenie, odrzucenie, awaria przejściowa) i analiza próbki z prywatnego S3.
# CEL=aws ./skrypty/lab6.sh
set -uo pipefail
cd "$(dirname "$0")/.."
export AWS_DEFAULT_REGION=eu-central-1
if [[ "${CEL:-localstack}" == "aws" ]]; then
  export AWS_PROFILE=${AWS_PROFILE:-bd91615}; AWS="aws"
else
  export AWS_ACCESS_KEY_ID=test AWS_SECRET_ACCESS_KEY=test
  AWS=".venv/bin/aws --endpoint-url=http://localhost:4566"
fi
URL=$(cat .api-url)
teraz() { date -u +%H:%M:%S; }

echo "### 1. Testy lokalne modułu reguł"
python3 -m unittest discover -s tests -v 2>&1 || exit 1

echo; echo "### 2. Wdrożenie funkcji przetwarzającej (handler + reguly.py)"
rm -f /tmp/bd91615-worker.zip
(cd lambda/worker && zip -q /tmp/bd91615-worker.zip handler.py reguly.py)
$AWS lambda update-function-code --function-name bd91615-worker \
  --zip-file fileb:///tmp/bd91615-worker.zip --query '{Funkcja:FunctionName,Kod:CodeSha256}' --output json
$AWS lambda wait function-updated-v2 --function-name bd91615-worker
$AWS lambda update-function-configuration --function-name bd91615-worker \
  --environment '{"Variables":{"TABLE_NAME":"bd91615-zlecenia"}}' >/dev/null
$AWS lambda wait function-updated-v2 --function-name bd91615-worker

post() { curl -s -X POST "$URL/requests" -H 'Content-Type: application/json' -d "$1" -w ' HTTP %{http_code}\n'; }
czekaj() {  # GET co 10 s, aż COMPLETED (max 4 min)
  for i in $(seq 1 24); do
    B=$(curl -s "$URL/requests/$1"); echo "[$(teraz)] $B"
    echo "$B" | grep -q COMPLETED && return 0; sleep 10
  done; }

echo; echo "### 3. Trzy kontrolowane przypadki"
A=$(uuidgen | tr A-Z a-z); R=$(uuidgen | tr A-Z a-z); T=$(uuidgen | tr A-Z a-z)
echo "--- zatwierdzenie: SKU-A x5 (granica limitu)  $A"
post '{"requestId":"'$A'","scenario":"normal","payload":{"sku":"SKU-A","quantity":5}}'
echo "--- odrzucenie: SKU-B x3 (limit 2)  $R"
post '{"requestId":"'$R'","scenario":"normal","payload":{"sku":"SKU-B","quantity":3}}'
echo "--- awaria przejściowa: transient_once, SKU-A x1  $T"
post '{"requestId":"'$T'","scenario":"transient_once","payload":{"sku":"SKU-A","quantity":1}}'
czekaj "$A" >/dev/null; czekaj "$R" >/dev/null
echo "GET zatwierdzenie:"; curl -s "$URL/requests/$A"; echo
echo "GET odrzucenie:";    curl -s "$URL/requests/$R"; echo
echo "GET awaria przejściowa (odczyty aż do COMPLETED):"; czekaj "$T"
sleep 10
echo "--- CloudWatch Logs /aws/lambda/bd91615-worker dla $T (kolejne próby z tym samym ID):"
$AWS logs filter-log-events --log-group-name /aws/lambda/bd91615-worker \
  --filter-pattern "\"$T\"" --start-time $(( ($(date +%s) - 900) * 1000 )) \
  --query 'events[].[timestamp,message]' --output text \
  | while IFS=$'\t' read -r ts msg; do [[ -z "$msg" ]] && continue; echo "$(date -u -r $((ts/1000)) +%H:%M:%S) $msg"; done
echo "$T" > .transient-id

echo; echo "### 4. Próbka z prywatnego S3 (odczyt rolą czytelnika z lab. 3)"
KONTO=$($AWS sts get-caller-identity --query Account --output text)
read -r AK SK ST <<<"$($AWS sts assume-role --role-arn arn:aws:iam::$KONTO:role/bd91615-czytelnik-input \
  --role-session-name lab6-probka --query 'Credentials.[AccessKeyId,SecretAccessKey,SessionToken]' --output text)"
mkdir -p pobrane wyniki
rm -f pobrane/zlecenia.csv   # bez starej kopii — próbka musi przyjść z S3
env -u AWS_PROFILE AWS_ACCESS_KEY_ID=$AK AWS_SECRET_ACCESS_KEY=$SK AWS_SESSION_TOKEN=$ST \
  $AWS s3 cp --no-progress s3://bd91615-zlecenia-dane/bd91615/input/zlecenia.csv pobrane/zlecenia.csv
[[ -s pobrane/zlecenia.csv ]] || { echo "BŁĄD: nie pobrano próbki z S3"; exit 1; }
python3 skrypty/analiza.py pobrane/zlecenia.csv "$URL" wyniki/lab6-wyniki.csv
