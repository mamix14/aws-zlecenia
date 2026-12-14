#!/usr/bin/env bash
# Lab 7 — infrastruktura CD: prywatne repozytorium ECR, dostawca OIDC GitHub, rola wdrożeniowa.
# Zaufanie: format "immutable subject" GitHub (login@id/repo@id) — zmiana nazwy repo nie przejmie roli.
# Rola wdrożeniowa jest osobna od ról wykonawczych funkcji (bd91615-api-lambda, bd91615-worker-lambda).
# CEL=aws ./skrypty/lab7.sh
set -euo pipefail
cd "$(dirname "$0")/.."
export AWS_DEFAULT_REGION=eu-central-1 AWS_PROFILE=${AWS_PROFILE:-bd91615}
AWS=aws
ECR=bd91615-reguly
ROLA=bd91615-github-deploy
KONTO=$($AWS sts get-caller-identity --query Account --output text)

echo "### 1. Prywatne repozytorium ECR $ECR (skanowanie przy push, tagi niezmienne)"
$AWS ecr describe-repositories --repository-names $ECR >/dev/null 2>&1 || \
  $AWS ecr create-repository --repository-name $ECR --image-tag-mutability IMMUTABLE \
    --image-scanning-configuration scanOnPush=true \
    --tags Key=owner,Value=bd91615 Key=project,Value=zlecenia >/dev/null
# trzymaj najwyżej 10 obrazów (koszt przechowywania)
$AWS ecr put-lifecycle-policy --repository-name $ECR --lifecycle-policy-text \
  '{"rules":[{"rulePriority":1,"description":"max 10 obrazow","selection":{"tagStatus":"any","countType":"imageCountMoreThan","countNumber":10},"action":{"type":"expire"}}]}' >/dev/null
$AWS ecr describe-repositories --repository-names $ECR --query 'repositories[0].repositoryUri' --output text

echo "### 2. Dostawca tożsamości OIDC token.actions.githubusercontent.com"
DOSTAWCA=arn:aws:iam::$KONTO:oidc-provider/token.actions.githubusercontent.com
$AWS iam get-open-id-connect-provider --open-id-connect-provider-arn $DOSTAWCA >/dev/null 2>&1 || \
  $AWS iam create-open-id-connect-provider --url https://token.actions.githubusercontent.com \
    --client-id-list sts.amazonaws.com >/dev/null
echo "$DOSTAWCA"

echo "### 3. Rola $ROLA — zaufanie: repo mamix14/aws-zlecenia, gałąź main"
sed "s/ACCOUNT_ID/$KONTO/g" iam/github-trust.json > /tmp/bd91615-github-trust.json
sed "s/ACCOUNT_ID/$KONTO/g" iam/github-policy.json > /tmp/bd91615-github-policy.json
$AWS iam create-role --role-name $ROLA --assume-role-policy-document file:///tmp/bd91615-github-trust.json \
  --max-session-duration 3600 --tags Key=owner,Value=bd91615 Key=project,Value=zlecenia >/dev/null 2>&1 || \
  $AWS iam update-assume-role-policy --role-name $ROLA --policy-document file:///tmp/bd91615-github-trust.json
$AWS iam put-role-policy --role-name $ROLA --policy-name lambda-api-i-ecr \
  --policy-document file:///tmp/bd91615-github-policy.json
$AWS iam get-role --role-name $ROLA --query Role.Arn --output text
