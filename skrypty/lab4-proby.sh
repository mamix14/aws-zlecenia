#!/usr/bin/env bash
# Lab 4 — próby HTTP na działającym API (adres z .api-url, tworzy go lab4.sh).
# Każde uruchomienie używa nowego UUID.  ./skrypty/lab4-proby.sh
set -uo pipefail
cd "$(dirname "$0")/.."
URL=$(cat .api-url)
ID=$(uuidgen | tr 'A-Z' 'a-z')
INNE_ID=$(uuidgen | tr 'A-Z' 'a-z')

proba() {   # proba "opis" METODA ścieżka [treść]
  echo; echo "--- $1"
  if [[ $# -ge 4 ]]; then
    echo "\$ curl -s -X $2 $URL$3 -H 'Content-Type: application/json' -d '$4'"
    curl -s -X "$2" "$URL$3" -H 'Content-Type: application/json' -d "$4" -w '\nHTTP %{http_code}\n'
  else
    echo "\$ curl -s $URL$3"
    curl -s -X "$2" "$URL$3" -w '\nHTTP %{http_code}\n'
  fi
}

DANE='{"requestId":"'$ID'","scenario":"normal","payload":{"sku":"SKU-A","quantity":2}}'
TE_SAME_INNA_KOLEJNOSC='{"payload":{"quantity":2,"sku":"SKU-A"},"scenario":"normal","requestId":"'$ID'"}'
ZMIENIONE='{"requestId":"'$ID'","scenario":"normal","payload":{"sku":"SKU-A","quantity":5}}'

echo "API: $URL"
echo "requestId: $ID"
proba "1. Poprawny POST (nowe ID) — oczekiwane 201" POST /requests "$DANE"
proba "2. GET pod zwróconym statusUrl — oczekiwane 200, DRAFT, apiVersion" GET "/requests/$ID"
proba "3. Drugi POST z tymi samymi danymi (inna kolejność kluczy) — oczekiwane 200" POST /requests "$TE_SAME_INNA_KOLEJNOSC"
proba "4. POST z tym samym ID i zmienioną quantity — oczekiwane 409" POST /requests "$ZMIENIONE"
proba "5. GET po konflikcie — szkic bez zmian" GET "/requests/$ID"
BLEDNE_ID=$(uuidgen | tr 'A-Z' 'a-z')
proba "6. POST z błędem składni JSON — oczekiwane 400" POST /requests '{"requestId":"'$BLEDNE_ID'","scenario":"normal",'
proba "7. POST z quantity: 0 (spoza kontraktu) — oczekiwane 400" POST /requests \
  '{"requestId":"'$BLEDNE_ID'","scenario":"normal","payload":{"sku":"SKU-A","quantity":0}}'
proba "8. POST ze scenario spoza kontraktu — oczekiwane 400" POST /requests \
  '{"requestId":"'$BLEDNE_ID'","scenario":"fast","payload":{"sku":"SKU-A","quantity":1}}'
proba "9. GET dla ID z odrzuconych prób 6–8 — oczekiwane 404 (nic nie zapisano)" GET "/requests/$BLEDNE_ID"
proba "10. GET dla innego, poprawnego UUID — oczekiwane 404" GET "/requests/$INNE_ID"
