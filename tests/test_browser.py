"""Moteur Playwright sur un vrai serveur local dont la liste arrive en XHR."""
import http.server
import json
import threading

import pytest

from cibwatch.scrapers import browser
from cibwatch.scrapers.base import Context


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/api":
            ct, body = "application/json", json.dumps({"data": {"jobs": [
                {"jobTitle": "M&A Intern", "url": "/job/123", "city": "Paris"}]}})
        else:
            ct, body = "text/html", ("<main><div id=r></div></main><script>fetch('/api').then(r=>r.json()).then(()=>"
                                     "r.innerHTML='<ul><li><a href=/job/456>DCM Intern</a> Paris</li></ul>')</script>")
        self.send_response(200)
        self.send_header("content-type", ct)
        self.end_headers()
        self.wfile.write(body.encode())

    def log_message(self, *a):
        pass


def test_browser_reads_dom_and_xhr():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    src = {"name": "t", "engine": "browser", "link": r"/job/(?P<ref>\d+)",
           "urls": [f"http://127.0.0.1:{srv.server_port}/"]}
    with Context(delay=0) as ctx:
        try:
            ctx.render(src["urls"][0], scrolls=0)
        except Exception as e:
            if "Executable doesn't exist" in str(e):
                pytest.skip("Chromium non installé")
            raise
        assert {o.ref for o in browser.list_offers(src, "b", ctx)} == {"123", "456"}
    srv.shutdown()
