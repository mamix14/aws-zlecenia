"""Prosty interfejs HTTP do modułu reguł (lab. 7–8) — bez SQS i DynamoDB.

POST /decide  {"sku": "SKU-A", "quantity": 2}
  -> 200 {"decision": "APPROVED", "reason": "IN_STOCK", "version": "...", "commit": "..."}
GET  /health  -> 200 {"status": "ok", "version": "...", "commit": "..."}
Port 8080. Wersja aplikacji: APP_VERSION w kodzie, commit: zmienna GIT_SHA z budowania obrazu.
"""
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer

import reguly

APP_VERSION = "2.0"
GIT_SHA = os.environ.get("GIT_SHA", "local")


def wersja():
    return {"version": APP_VERSION, "commit": GIT_SHA}


def obsluz_decide(body):
    """Zwraca (kod HTTP, odpowiedź) — logika bez serwera, wywoływana też w testach."""
    if not isinstance(body, dict):
        return 400, {"error": "treść musi być obiektem JSON"}
    sku, quantity = body.get("sku"), body.get("quantity")
    if not isinstance(sku, str) or not sku.strip():
        return 400, {"error": "sku musi być niepustym tekstem"}
    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
        return 400, {"error": "quantity musi być dodatnią liczbą całkowitą"}
    return 200, {**reguly.decide(sku, quantity), **wersja()}


class Handler(BaseHTTPRequestHandler):
    def _odpowiedz(self, kod, dane):
        tresc = json.dumps(dane, ensure_ascii=False).encode()
        self.send_response(kod)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(tresc)))
        self.end_headers()
        self.wfile.write(tresc)

    def do_GET(self):
        if self.path == "/health":
            return self._odpowiedz(200, {"status": "ok", **wersja()})
        self._odpowiedz(404, {"error": "nieznana ścieżka"})

    def do_POST(self):
        if self.path != "/decide":
            return self._odpowiedz(404, {"error": "nieznana ścieżka"})
        try:
            dlugosc = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(dlugosc).decode("utf-8") or "null")
        except (ValueError, UnicodeDecodeError):  # zły nagłówek, zły JSON albo bajty spoza UTF-8
            return self._odpowiedz(400, {"error": "niepoprawny JSON"})
        self._odpowiedz(*obsluz_decide(body))

    def log_message(self, fmt, *args):  # jedna linia na żądanie
        print(f"{self.command} {self.path} -> {args[1] if len(args) > 1 else ''}", flush=True)


if __name__ == "__main__":
    print(f"Serwer reguł {APP_VERSION} ({GIT_SHA}) na porcie 8080", flush=True)
    HTTPServer(("", 8080), Handler).serve_forever()
