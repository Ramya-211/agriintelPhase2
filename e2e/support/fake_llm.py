"""STAND-IN OpenAI-compatible chat server for the E2E run (127.0.0.1:9912). It is NOT a real language model.
It builds each reply from the request it receives (question text + the evidence source ids in the prompt), so the E2E can prove that
every message really travels backend -> HTTP -> 'provider' -> back, and that citations are validated. It proves wiring, not model quality."""
import json, os, re, sys
from http.server import BaseHTTPRequestHandler, HTTPServer

COUNT = {"n": 0}


class H(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
        turn = body["messages"][-1]["content"]
        m = re.search(r"<question>\n(.*?)\n</question>", turn, re.S)
        q = (m.group(1) if m else turn)[:90]
        ids = re.findall(r'<source id="(S\d+)" kind="(\w+)" label="([^"]*)"', turn)
        COUNT["n"] += 1
        cite = " ".join(f"[{i}]" for i, _, _ in ids[:2])
        if ids:
            text = f"[stand-in LLM reply #{COUNT['n']}] You asked: {q}. The supplied evidence includes {', '.join(l for _, _, l in ids[:2])} {cite}. Also, a made-up citation [S99] should be stripped."
        else:
            text = f"[stand-in LLM reply #{COUNT['n']}] You asked: {q}. No evidence was supplied, so this is not evidence-backed."
        out = json.dumps({"model": body.get("model"), "choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": "stop"}], "usage": {"prompt_tokens": len(turn) // 4, "completion_tokens": len(text) // 4}}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(out)

    def log_message(self, *a): pass


if __name__ == "__main__":
    srv = HTTPServer(("127.0.0.1", 9912), H)       # bind first, so a failed start never overwrites the pid file
    open("/tmp/fake_llm.pid", "w").write(str(os.getpid()))
    srv.serve_forever()
