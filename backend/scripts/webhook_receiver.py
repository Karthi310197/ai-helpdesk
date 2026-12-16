"""A tiny local webhook receiver. It checks the token and signature and prints each event.

Run it inside the api container (the worker reaches it at http://api:9000/hook):
    docker compose exec api python -m scripts.webhook_receiver
"""

import hmac
import json
from http.server import BaseHTTPRequestHandler, HTTPServer

from app.core.config import settings
from app.services.webhook_signing import verify

MAX_BODY = 1_000_000
seen_event_ids: set[str] = set()


class Handler(BaseHTTPRequestHandler):
    def _reply(self, code: int, text: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(text.encode())

    def do_POST(self) -> None:  # noqa: N802 (name required by BaseHTTPRequestHandler)
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return self._reply(400, "bad length")
        if length > MAX_BODY:
            return self._reply(413, "too large")
        body = self.rfile.read(length)

        token_ok = not settings.webhook_token or hmac.compare_digest(
            self.headers.get("X-Webhook-Token", ""), settings.webhook_token
        )
        signature_ok = verify(
            self.headers.get("X-Timestamp"),
            body,
            self.headers.get("X-Signature"),
            settings.webhook_secret,
        )
        if not (token_ok and signature_ok):
            print(f"REJECTED (token ok: {token_ok}, signature ok: {signature_ok})")
            return self._reply(401, "unauthorized")

        try:
            payload = json.loads(body)
        except ValueError:
            return self._reply(400, "bad json")

        event_id = payload.get("event_id", "")
        if event_id in seen_event_ids:
            print(f"DUPLICATE ignored: {event_id}")
        else:
            seen_event_ids.add(event_id)
            ticket = payload.get("ticket", {})
            print(
                f"{payload.get('event_type')}: ticket #{ticket.get('id')} "
                f"'{ticket.get('title')}' [{ticket.get('status')}/{ticket.get('priority')}] "
                f"changes={payload.get('changes')}"
            )
        self._reply(200, "ok")

    def log_message(self, *args) -> None:
        pass  # keep the terminal clean


if __name__ == "__main__":
    print("Webhook receiver listening on port 9000 (Ctrl+C to stop)")
    HTTPServer(("0.0.0.0", 9000), Handler).serve_forever()
