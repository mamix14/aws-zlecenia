# Lab 7 — Docker i wdrożenie z GitHub Actions: dowody

Prawdziwe AWS, region eu-central-1, 2026-12-14. Workflow: [.github/workflows/ci-cd.yml](../.github/workflows/ci-cd.yml).

## Dowód 1 — udany przebieg wdrożeniowy i obraz w ECR

| Przebieg | Zdarzenie | Commit | Testy | Wdrożenie (Lambda API + ECR) |
| --- | --- | --- | --- | --- |
| [49404922073](https://github.com/mamix14/aws-zlecenia/actions/runs/49404922073) | push na `main` (PR #4) | `4b7e0cf` | ✅ | ✅ |
| [49404554189](https://github.com/mamix14/aws-zlecenia/actions/runs/49404554189) | push na `main` (PR #3) — obraz bazowy | `8590bc7` | ✅ | ✅ |

Obrazy w prywatnym ECR (tag = pełny SHA commita, tagi niezmienne, obraz amd64 + arm64):

| Wersja aplikacji | Obraz (tag) | Digest (indeks) | Przebieg |
| --- | --- | --- | --- |
| 1.0 (bazowy) | `331195025345.dkr.ecr.eu-central-1.amazonaws.com/bd91615-reguly:sha-8590bc7da071f1a3e5d107506f8d275adae693b7` | `sha256:fd90c760392fe85bbfa663092870fe36fbf6aebb503666b1649b39e3dbf4cf9f` | 49404554189 |
| 2.0 | `331195025345.dkr.ecr.eu-central-1.amazonaws.com/bd91615-reguly:sha-4b7e0cf571fb0beaf0fdc7d61accfb7a178e40b4` | `sha256:667f7234f897698d993abc851bb8a1651cf13503defb52b27c568f5675a7acee` | 49404922073 |

Oba obrazy pobrane z ECR (`docker pull`) i uruchomione lokalnie — rozróżnialna odpowiedź HTTP, ta sama decyzja:

```text
$ docker run 331195025345.dkr.ecr.eu-central-1.amazonaws.com/bd91615-reguly:sha-8590bc7da071f1a3e5d107506f8d275adae693b7
$ curl -X POST localhost:8080/decide -d '{"sku":"SKU-B","quantity":2}'
{"decision": "APPROVED", "reason": "IN_STOCK", "version": "1.0", "commit": "8590bc7da071f1a3e5d107506f8d275adae693b7"}
$ docker run 331195025345.dkr.ecr.eu-central-1.amazonaws.com/bd91615-reguly:sha-4b7e0cf571fb0beaf0fdc7d61accfb7a178e40b4
$ curl -X POST localhost:8080/decide -d '{"sku":"SKU-B","quantity":2}'
{"decision": "APPROVED", "reason": "IN_STOCK", "version": "2.0", "commit": "4b7e0cf571fb0beaf0fdc7d61accfb7a178e40b4"}
```

## Dowód 2 — odpowiedzi HTTP przed wdrożeniem i po nim (to samo ID, ten sam adres)

```text
[2026-12-14T22:07:07Z] PRZED scaleniem (wdrożony obraz bazowy, commit 8590bc7):
{"requestId": "604cf59b-00f7-400d-8943-0589b496f28f", "status": "COMPLETED", "apiVersion": "1.0", "result": {"decision": "APPROVED", "reason": "quantity 3 <= 5"}} HTTP 200
[2026-12-14T22:08:35Z] PO wdrożeniu z GitHub Actions (commit 4b7e0cf, przebieg 49404922073):
{"requestId": "604cf59b-00f7-400d-8943-0589b496f28f", "status": "COMPLETED", "apiVersion": "1.1", "result": {"decision": "APPROVED", "reason": "quantity 3 <= 5"}} HTTP 200
```

`apiVersion` zmienia się z `1.0` na `1.1`, wynik zlecenia (`result`) zostaje bez zmian. To zlecenie zakończono w lab. 5, przed wprowadzeniem kodów przyczyn z lab. 6, dlatego `reason` ma jeszcze opisową postać; zapisany wynik nie jest przeliczany.

## CI na pull requestach

| Przebieg | PR | Wynik |
| --- | --- | --- |
| [49403981640](https://github.com/mamix14/aws-zlecenia/actions/runs/49403981640) | #1 — celowy błąd granicy (`<` zamiast `<=`) | ❌ testy: 4 testy granicy nie przeszły, wdrożenie pominięte; PR zamknięty bez scalenia |
| [49404096088](https://github.com/mamix14/aws-zlecenia/actions/runs/49404096088) | #2 — Lab 7 | ✅ testy, wdrożenie pominięte (to PR) |

Pierwsze wdrożenie po scaleniu PR #2 ([49404155981](https://github.com/mamix14/aws-zlecenia/actions/runs/49404155981)) nie przyjęło roli: `Not authorized to perform sts:AssumeRoleWithWebIdentity`. Przyczyna: repozytorium używa formatu *immutable subject*, więc `sub` w tokenie to `repo:mamix14@57680808/aws-zlecenia@1464632685:ref:refs/heads/main`, a nie `repo:mamix14/aws-zlecenia:ref:refs/heads/main`. Poprawiony warunek zaufania (PR #3) → wdrożenie udane.

## Uprawnienia

- Rola `bd91615-github-deploy` (osobna od ról wykonawczych funkcji). Zaufanie: dostawca OIDC `token.actions.githubusercontent.com`, `aud = sts.amazonaws.com`, `sub` = to repozytorium i gałąź `main` ([iam/github-trust.json](../iam/github-trust.json)).
- Uprawnienia: `lambda:UpdateFunctionCode`, `GetFunction(Configuration)` tylko na `bd91615-api`; `ecr:GetAuthorizationToken` oraz operacje publikacji tylko na `bd91615-reguly` ([iam/github-policy.json](../iam/github-policy.json)). Brak kluczy AWS w sekretach GitHub.

## Kontener lokalnie — ta sama decyzja co moduł

```text
$ curl -X POST localhost:18080/decide -d '{"sku":"SKU-A","quantity":6}'
{"decision": "REJECTED", "reason": "OUT_OF_STOCK", "version": "1.0", "commit": "9e1f111"}
moduł reguly.decide("SKU-A", 6): {'decision': 'REJECTED', 'reason': 'OUT_OF_STOCK'}
```

Test `tests/test_serwer.py::test_ta_sama_decyzja_co_modul` sprawdza to samo dla 4 wejść w każdym przebiegu CI.
