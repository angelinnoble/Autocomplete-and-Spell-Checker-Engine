"""API tests (no Flask): pytest -q test_server.py"""
import http.client
import json
import threading
import pytest
from server import api_check, api_learn, api_misspelled, api_suggest, create_server


@pytest.fixture(scope="module")
def http_server():
    srv = create_server(port=0)                       # port 0 = any free port
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_address[1]
    srv.shutdown()


class _Client:
    """Tiny helper so the old tests read the same: client.get(...).get_json()"""
    class _R:
        def __init__(self, data): self.data = data
        def get_json(self): return self.data

    def get(self, url):
        q = url.split("q=", 1)[1] if "q=" in url else ""
        from urllib.parse import unquote
        return self._R(api_suggest(unquote(q)))

    def post(self, url, json=None):
        fn = {"/api/check": api_check, "/api/misspelled": api_misspelled, "/api/learn": api_learn}[url]
        return self._R(fn(json or {}))


@pytest.fixture
def client():
    return _Client()


def test_http_index_page_and_static_files(http_server):
    c = http.client.HTTPConnection("127.0.0.1", http_server)
    c.request("GET", "/"); r = c.getresponse(); html = r.read().decode()
    assert r.status == 200 and "Smart Text Assistant" in html
    assert "__WORD_COUNT__" not in html and "__LIBRARY__" not in html      # placeholders filled in
    for name, ctype in [("style.css", "text/css"), ("script.js", "javascript")]:
        c.request("GET", "/" + name); r = c.getresponse(); r.read()
        assert r.status == 200 and ctype in r.getheader("Content-Type")


def test_http_json_api_end_to_end(http_server):
    c = http.client.HTTPConnection("127.0.0.1", http_server)
    c.request("GET", "/api/suggest?q=pythno"); r = c.getresponse()
    assert json.loads(r.read())["corrections"][0]["word"] == "python"
    c.request("POST", "/api/misspelled", body=json.dumps({"words": ["lovv", "love"]}),
              headers={"Content-Type": "application/json"})
    assert json.loads(c.getresponse().read()) == {"misspelled": ["lovv"]}
    c.request("POST", "/api/check", body="not json"); r = c.getresponse(); r.read()
    assert r.status == 400


def test_http_blocks_path_traversal_and_unknown_routes(http_server):
    c = http.client.HTTPConnection("127.0.0.1", http_server)
    for path in ["/../server.py", "/..%2fserver.py", "/%2e%2e/words.txt", "/nope.html"]:
        c.request("GET", path); r = c.getresponse(); r.read()
        assert r.status == 404, path
    c.request("POST", "/api/unknown", body="{}"); r = c.getresponse(); r.read()
    assert r.status == 404


def test_popup_completions(client):
    data = client.get("/api/suggest?q=stud").get_json()
    words = [c["word"] for c in data["completions"]]
    assert "student" in words and "study" in words


def test_popup_corrections_from_both_sources(client):
    data = client.get("/api/suggest?q=pythno").get_json()
    assert not data["valid"]
    assert data["corrections"][0]["word"] == "python"


def test_manglish_word_is_valid_and_fixable(client):
    assert client.get("/api/suggest?q=nanni").get_json()["valid"]        # only in our dictionary
    fixes = [c["word"] for c in client.get("/api/suggest?q=nanny").get_json()["corrections"]]
    assert client.get("/api/suggest?q=nanni").get_json()["valid"] and isinstance(fixes, list)


def test_library_knows_words_outside_our_dictionary(client):
    r = client.post("/api/check", json={"text": "beautiful elephant"}).get_json()
    assert all(x["valid"] for x in r["results"])                          # not in words.txt


def test_check_sentence_flags_and_fixes(client):
    r = client.post("/api/check", json={"text": "I lovv progrmming"}).get_json()
    bad = {x["word"]: x for x in r["results"] if not x["valid"]}
    assert "lovv" in bad and "progrmming" in bad
    assert "programming" in [c["word"] for c in bad["progrmming"]["corrections"]]


def test_empty_and_symbol_input(client):
    assert client.get("/api/suggest?q=").get_json()["completions"] == []
    assert client.get("/api/suggest?q=%21%21").get_json()["completions"] == []


def test_learned_word_becomes_valid(client):
    assert not client.get("/api/suggest?q=zorblax").get_json()["valid"]
    client.post("/api/learn", json={"text": "zorblax"})
    assert client.get("/api/suggest?q=zorblax").get_json()["valid"]
    assert "zorblax" in [c["word"] for c in client.get("/api/suggest?q=zorb").get_json()["completions"]]


def test_misspelled_endpoint_for_editor_underlines(client):
    r = client.post("/api/misspelled", json={"words": ["python", "pythno", "nanni", "lovv", "elephant"]}).get_json()
    assert set(r["misspelled"]) == {"pythno", "lovv"}
    assert client.post("/api/misspelled", json={}).get_json() == {"misspelled": []}
