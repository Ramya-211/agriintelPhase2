import json, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
sys.path.insert(0, "/home/claude/agriintel/backend")
from tests.wx_helpers import raw
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps(raw(rain=[130.0] + [1.0] * 6, tmean=26.0)).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass
import os; open("/tmp/fake_om.pid","w").write(str(os.getpid()))
HTTPServer(("127.0.0.1", 9911), H).serve_forever()
