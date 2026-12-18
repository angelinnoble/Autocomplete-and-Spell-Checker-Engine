# Smart Text Assistant: Autocomplete + Spell Checker (no Flask)

One text area that does both jobs:
- **Autocomplete**: a popup appears at your cursor while you type. Click a suggestion (or use Up/Down + Enter/Tab, Esc to close) to put the word into the text.
- **Spell check**: misspelled words get a red wavy underline. Click an underlined word to see fixes. The **Check spelling** button lists only the misspelled words, each once, with clickable corrections.
- **Learn words** adds every word in the box to the dictionary for the current session.
- The whole page fits on a single screen (no page scrolling); long text scrolls inside the text area.

## Technology
- **Backend**: pure Python standard library (`http.server`), **no Flask**.
- **Data structures / algorithms**: Trie with frequencies, Levenshtein edit distance (DP), BK-tree, trie-guided fuzzy search (`autocomplete.py`).
- **Library**: `pyspellchecker` supplies the English word list; `spell_service.py` combines it with our own engine so project, Manglish and learned words are never flagged.
- **Frontend**: plain HTML, CSS and JavaScript (`web/`).

## Run (Windows)
```powershell
py -m pip install -r requirements.txt
py server.py
```
A browser tab opens at http://127.0.0.1:5000 (use `py server.py 8080` for another port). Stop with Ctrl+C.

## Files
```
server.py            web server + JSON API (standard library only)
spell_service.py     hybrid checker: our engine + pyspellchecker
autocomplete.py      Trie, Levenshtein, BK-tree, SpellEngine
words.txt            dictionary: "word frequency" per line (English + Manglish)
web/                 index.html, style.css, script.js
test_autocomplete.py engine tests (unit + hypothesis property tests)
test_server.py       API + HTTP tests
test_ui.py           optional browser tests (need playwright; skipped otherwise)
benchmark.py         trie / BK-tree vs naive list scan
```

## Tests
```powershell
py -m pytest -q
```
Optional browser tests: `py -m pip install playwright` then `py -m playwright install chromium`.

## API
| Route | Purpose |
|---|---|
| `GET /api/suggest?q=word` | completions + corrections for the popup |
| `POST /api/misspelled` | which of the given words look misspelled (underlines) |
| `POST /api/check` | words with corrections (Check spelling button) |
| `POST /api/learn` | add words to the dictionary |
