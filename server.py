"""Web server for the autocomplete + spell-check editor.

Uses ONLY Python's standard library (http.server) -- no Flask or other web framework.
    python server.py            # then open http://127.0.0.1:5000
    python server.py 8080       # use another port
"""
import json
import mimetypes
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from autocomplete import SpellEngine
from spell_service import HybridSpellChecker

BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"
MAX_BODY = 1_000_000

engine = SpellEngine()
loaded_count = engine.load_dictionary(BASE_DIR / "words.txt")
checker = HybridSpellChecker(engine)
lock = threading.Lock()            # the server is multi-threaded; learning changes shared data


# ---------------------------------------------------------------- API (plain functions)
def api_suggest(q: str) -> dict:
    """Popup data for the word currently being typed."""
    tokens = engine.tokenize(q)
    if not tokens:
        return {"query": "", "valid": True, "completions": [], "corrections": []}
    word = tokens[-1]
    with lock:
        valid = checker.is_valid(word)
        return {"query": word, "valid": valid,
                "completions": checker.complete(word, 7),
                "corrections": [] if valid else checker.suggest(word, 4)}


def api_misspelled(data: dict) -> dict:
    """Editor underlines: of the given words, which look misspelled?"""
    words = [str(w)[:60] for w in (data.get("words") or [])[:300]]
    with lock:
        return {"misspelled": [w for w in words if not checker.is_valid(w)]}


def api_check(data: dict) -> dict:
    """'Check spelling' button: every word with validity and corrections."""
    text = str(data.get("text", ""))[:5000]
    with lock:
        results = []
        for word in engine.tokenize(text):
            valid = checker.is_valid(word)
            results.append({"word": word, "valid": valid,
                            "corrections": [] if valid else checker.suggest(word, 5)})
    return {"results": results, "library": checker.library_name}


def api_learn(data: dict) -> dict:
    text = str(data.get("text", ""))[:2000]
    with lock:
        learned = engine.learn(text)
    return {"learned": learned, "message": f"Learned {learned} word occurrence(s)."}


POST_ROUTES = {"/api/misspelled": api_misspelled, "/api/check": api_check, "/api/learn": api_learn}


# ---------------------------------------------------------------- HTTP plumbing
class Handler(BaseHTTPRequestHandler):
    server_version = "SmartText/1.0"

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")      # always serve the newest files
        self.end_headers()
        self.wfile.write(body)

    def _json(self, payload: dict, code: int = 200) -> None:
        self._send(code, json.dumps(payload).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self) -> None:
        url = urlparse(self.path)
        if url.path == "/api/suggest":
            return self._json(api_suggest(parse_qs(url.query).get("q", [""])[0]))
        name = unquote(url.path).lstrip("/") or "index.html"
        target = (WEB_DIR / name).resolve()
        if WEB_DIR.resolve() not in target.parents or not target.is_file():   # blocks ../ tricks
            return self._send(404, b"Not found", "text/plain; charset=utf-8")
        body = target.read_bytes()
        if target.name == "index.html":
            body = (body.decode("utf-8")
                    .replace("__WORD_COUNT__", str(loaded_count))
                    .replace("__LIBRARY__", checker.library_name)).encode("utf-8")
        ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        self._send(200, body, f"{ctype}; charset=utf-8" if ctype.startswith("text/") or ctype.endswith("javascript") else ctype)

    def do_POST(self) -> None:
        route = POST_ROUTES.get(urlparse(self.path).path)
        length = int(self.headers.get("Content-Length") or 0)
        if route is None or length > MAX_BODY:
            return self._json({"error": "bad request"}, 404 if route is None else 413)
        try:
            data = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(data, dict):
                raise ValueError
        except ValueError:
            return self._json({"error": "invalid JSON"}, 400)
        self._json(route(data))

    def log_message(self, fmt, *args) -> None:               # keep the terminal quiet
        pass


def create_server(host: str = "127.0.0.1", port: int = 5000) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), Handler)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 5000
    httpd = create_server(port=port)
    url = f"http://127.0.0.1:{port}"
    print(f"Smart Text Assistant running at {url}   (press Ctrl+C to stop)")
    threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
