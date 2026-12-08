"""A tiny OpenAI-compatible chat stub for the gateway's stub mode.

Serves POST /v1/chat/completions with fixed, plausible answers so the demo
(and `task ci`) works without an Anthropic key. Asked to classify or label a
support ticket, it answers with a keyword-based label; anything else gets a
short canned reply. Every answer is marked as coming from the stub.
"""

import json
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LABELS = {
    "billing": ("invoice", "charge", "refund", "payment", "billing", "price", "debit"),
    "delivery": ("deliver", "shipping", "courier", "late", "parcel", "tracking", "arrive"),
    "account": ("login", "password", "account", "access", "locked", "sign in", "email"),
    "feature_request": ("feature", "would be great", "please add", "suggest", "wish", "could you add"),
    "product_issue": ("broken", "error", "crash", "not working", "fault", "defect", "bug"),
}


def label_for(text: str) -> str:
    lowered = text.lower()
    scores = {label: sum(k in lowered for k in keys) for label, keys in LABELS.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] else "other"


def answer(messages: list[dict]) -> str:
    def content(m):
        c = m.get("content") or ""
        return c if isinstance(c, str) else " ".join(p.get("text", "") for p in c if isinstance(p, dict))

    prompt = " ".join(content(m) for m in messages)
    last_user = next((content(m) for m in reversed(messages) if m.get("role") == "user"), "")
    if any(w in prompt.lower() for w in ("classify", "label", "category")):
        return label_for(last_user)
    return ("[stub] This is a fixed answer from the playground's LLM stub; "
            "set ANTHROPIC_API_KEY to get real answers from Claude.")


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ("/health", "/v1/models"):
            return self._send(200, {"status": "ok", "data": [{"id": "stub-chat", "object": "model"}]})
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self.path.endswith("/chat/completions"):
            return self._send(404, {"error": "not found"})
        req = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        text = answer(req.get("messages", []))
        prompt_tokens = sum(len(str(m.get("content", "")).split()) for m in req.get("messages", []))
        self._send(200, {
            "id": f"chatcmpl-stub-{uuid.uuid4().hex[:12]}",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": "stub-chat",
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": text}}],
            "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": len(text.split()),
                      "total_tokens": prompt_tokens + len(text.split())},
        })

    def log_message(self, fmt, *args):  # one short line per request, no bodies
        print(f"{self.command} {self.path} {args[1] if len(args) > 1 else ''}", flush=True)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
