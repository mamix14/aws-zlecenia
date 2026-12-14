#!/usr/bin/env bash
# Lab 4 — wdrożenie: tabela DynamoDB + rola wykonawcza + Lambda API + HTTP API (2 trasy).
# LocalStack (domyślnie):  ./skrypty/lab4.sh
# Prawdziwe AWS:           CEL=aws ./skrypty/lab4.sh   (dane dostępowe z profilu AWS CLI)
# Na końcu zapisuje adres API do .api-url (plik poza Git).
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
ROLA=bd91615-api-lambda
FUNKCJA=bd91615-api
API_NAZWA=bd91615-zlecenia-api
TAGI_KV='owner=bd91615,project=zlecenia'

KONTO=$($AWS sts get-caller-identity --query Account --output text)
echo "Konto: $KONTO, region: $REGION"

echo "### 1. Tabela DynamoDB $TABELA (klucz partycji requestId)"
if ! $AWS dynamodb describe-table --table-name $TABELA >/dev/null 2>&1; then
  $AWS dynamodb create-table --table-name $TABELA \
    --attribute-definitions AttributeName=requestId,AttributeType=S \
    --key-schema AttributeName=requestId,KeyType=HASH \
    --billing-mode PAY_PER_REQUEST \
    --tags Key=owner,Value=bd91615 Key=project,Value=zlecenia >/dev/null
  $AWS dynamodb wait table-exists --table-name $TABELA
fi
TABELA_ARN=$($AWS dynamodb describe-table --table-name $TABELA --query Table.TableArn --output text)
echo "$TABELA_ARN"

echo "### 2. Rola wykonawcza $ROLA (PutItem/GetItem na tabeli + logi)"
$AWS iam create-role --role-name $ROLA \
  --assume-role-policy-document file://iam/api-trust.json \
  --tags Key=owner,Value=bd91615 Key=project,Value=zlecenia >/dev/null 2>&1 || true
sed "s/ACCOUNT_ID/$KONTO/g" iam/api-policy.json > /tmp/bd91615-api-policy.json
$AWS iam put-role-policy --role-name $ROLA --policy-name tabela-i-logi \
  --policy-document file:///tmp/bd91615-api-policy.json
ROLA_ARN=$($AWS iam get-role --role-name $ROLA --query Role.Arn --output text)
echo "$ROLA_ARN"

echo "### 3. Funkcja Lambda $FUNKCJA"
rm -f /tmp/bd91615-api.zip
(cd lambda/api && zip -q /tmp/bd91615-api.zip handler.py)
if $AWS lambda get-function --function-name $FUNKCJA >/dev/null 2>&1; then
  $AWS lambda update-function-code --function-name $FUNKCJA \
    --zip-file fileb:///tmp/bd91615-api.zip >/dev/null
else
  [[ "${CEL:-localstack}" == "aws" ]] && sleep 10   # propagacja nowej roli w IAM
  $AWS lambda create-function --function-name $FUNKCJA \
    --runtime python3.12 --handler handler.handler --timeout 10 \
    --role "$ROLA_ARN" --zip-file fileb:///tmp/bd91615-api.zip \
    --environment "Variables={TABLE_NAME=$TABELA}" \
    --tags "$TAGI_KV" >/dev/null
fi
$AWS lambda wait function-active-v2 --function-name $FUNKCJA
FUNKCJA_ARN=$($AWS lambda get-function --function-name $FUNKCJA --query Configuration.FunctionArn --output text)
echo "$FUNKCJA_ARN"

echo "### 4. HTTP API $API_NAZWA: POST /requests, GET /requests/{id}"
API_ID=$($AWS apigatewayv2 get-apis --query "Items[?Name=='$API_NAZWA'].ApiId | [0]" --output text)
if [[ "$API_ID" == "None" || -z "$API_ID" ]]; then
  API_ID=$($AWS apigatewayv2 create-api --name $API_NAZWA --protocol-type HTTP \
    --tags "$TAGI_KV" --query ApiId --output text)
  INTEG=$($AWS apigatewayv2 create-integration --api-id "$API_ID" \
    --integration-type AWS_PROXY --integration-uri "$FUNKCJA_ARN" \
    --payload-format-version 2.0 --query IntegrationId --output text)
  for TRASA in "POST /requests" "GET /requests/{id}"; do
    $AWS apigatewayv2 create-route --api-id "$API_ID" --route-key "$TRASA" \
      --target "integrations/$INTEG" >/dev/null
  done
  $AWS apigatewayv2 create-stage --api-id "$API_ID" --stage-name '$default' --auto-deploy >/dev/null
  $AWS lambda add-permission --function-name $FUNKCJA --statement-id apigw-invoke \
    --action lambda:InvokeFunction --principal apigateway.amazonaws.com \
    --source-arn "arn:aws:execute-api:$REGION:$KONTO:$API_ID/*/*/requests*" >/dev/null
fi
$AWS apigatewayv2 get-routes --api-id "$API_ID" --query 'Items[].RouteKey' --output text

if [[ "${CEL:-localstack}" == "aws" ]]; then
  URL="https://$API_ID.execute-api.$REGION.amazonaws.com"
else
  URL="http://$API_ID.execute-api.localhost.localstack.cloud:4566"
fi
echo "$URL" > .api-url
echo
echo "Adres API: $URL"
