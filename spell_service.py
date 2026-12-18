"""Hybrid spell checking: our own Trie/Levenshtein engine + the `pyspellchecker` library.

A word is considered correct if EITHER source knows it:
  * our dictionary (words.txt + anything learned)   -> Manglish words, learned words
  * pyspellchecker's English word-frequency list    -> ~100k real English words
Corrections from both sources are merged, de-duplicated and ranked.
"""
from __future__ import annotations

from autocomplete import SpellEngine, Trie, levenshtein

try:                                   # library is optional: the app still runs without it
    from spellchecker import SpellChecker
except ImportError:                    # pragma: no cover
    SpellChecker = None


class HybridSpellChecker:
    def __init__(self, engine: SpellEngine, max_dist: int = 2) -> None:
        self.engine = engine
        self.max_dist = max_dist
        self.lib = SpellChecker(language="en", distance=max_dist) if SpellChecker else None
        # English words from the library, in a second Trie, so autocomplete knows far more
        # than the small project dictionary (our own trie still has priority).
        self.lib_trie = Trie()
        if self.lib:
            for w, f in self.lib.word_frequency.dictionary.items():
                if len(w) >= 2 and w.isascii() and w.isalpha():
                    self.lib_trie.insert(w, f)

    @property
    def library_name(self) -> str:
        return "pyspellchecker" if self.lib else "not installed"

    # ------------------------------------------------------------------
    @staticmethod
    def _checkable(word: str) -> bool:
        """The English library can only judge plain a-z words of length >= 2."""
        return len(word) >= 2 and word.isascii() and word.isalpha()

    def is_valid(self, word: str) -> bool:
        word = word.casefold()
        if self.engine.trie.freq(word) > 0:
            return True
        if not self._checkable(word):
            return True                # numbers, 1-letter words, Malayalam script: don't flag
        return bool(self.lib and word in self.lib)

    def complete(self, prefix: str, k: int = 7) -> list[dict]:
        """Prefix completions. Project/learned words come first, then common English words."""
        prefix = prefix.casefold()
        out = [{"word": w, "frequency": f, "source": "dictionary"}
               for w, f in self.engine.autocomplete(prefix, k)]
        seen = {c["word"] for c in out}
        if self.lib and prefix.isascii():
            for w, f in self.lib_trie.top_k(prefix, k + len(seen)):
                if w not in seen:
                    out.append({"word": w, "frequency": f, "source": "library"})
                    seen.add(w)
        return out[:k]

    def suggest(self, word: str, k: int = 5) -> list[dict]:
        """Merged corrections: [{'word', 'distance', 'source'}], best first."""
        word = word.casefold()
        found: dict[str, dict] = {}

        for w, freq, dist in self.engine.corrections(word, self.max_dist):
            found[w] = {"word": w, "distance": dist, "source": "dictionary", "_rank": (0, -freq)}

        if self.lib and self._checkable(word):
            # Fast path: the library's one-edit candidates (a few ms). Its own two-edit search
            # can take ~1 s on long words, so when nothing is one edit away we use OUR trie
            # fuzzy search over the library's word list instead (<50 ms).
            cands = self.lib.known(self.lib.edit_distance_1(word))
            if not cands:
                cands = {w for w, _, _ in self.lib_trie.iter_fuzzy(word, self.max_dist)}
            for w in cands:
                dist = levenshtein(word, w, self.max_dist)
                if w == word or dist > self.max_dist:
                    continue
                if w in found:
                    found[w]["source"] = "dictionary + library"
                else:
                    found[w] = {"word": w, "distance": dist, "source": "library",
                                "_rank": (1, -self.lib_trie.freq(w))}

        ranked = sorted(found.values(), key=lambda c: (c["distance"], c["_rank"], c["word"]))
        return [{k_: v for k_, v in c.items() if k_ != "_rank"} for c in ranked[:k]]
