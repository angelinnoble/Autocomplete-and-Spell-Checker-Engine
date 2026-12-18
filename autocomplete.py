"""Autocomplete and spell-checking engine: Trie, Levenshtein DP and BK-tree."""
from __future__ import annotations

import argparse
import re
import unicodedata
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Iterable, Iterator


@lru_cache(maxsize=100_000)
def levenshtein(a: str, b: str, max_dist: int | None = None) -> int:
    """Levenshtein distance with two rolling rows and optional early cutoff.

    If max_dist is supplied and the true distance exceeds it, returns max_dist + 1.
    """
    if a == b:
        return 0
    if len(a) > len(b):
        a, b = b, a
    if max_dist is not None and len(b) - len(a) > max_dist:
        return max_dist + 1
    previous = list(range(len(a) + 1))
    for i, char_b in enumerate(b, 1):
        current = [i] + [0] * len(a)
        row_min = current[0]
        for j, char_a in enumerate(a, 1):
            current[j] = min(
                current[j - 1] + 1,
                previous[j] + 1,
                previous[j - 1] + (char_a != char_b),
            )
        row_min = min(current)
        if max_dist is not None and row_min > max_dist:
            return max_dist + 1
        previous = current
    result = previous[-1]
    return result if max_dist is None or result <= max_dist else max_dist + 1


class TrieNode:
    __slots__ = ("children", "frequency", "terminal", "word")

    def __init__(self):
        self.children: dict[str, TrieNode] = {}
        self.frequency = 0
        self.terminal = False
        self.word = ""


class Trie:
    def __init__(self):
        self.root = TrieNode()
        self.words: dict[str, int] = {}

    def insert(self, word: str, frequency: int = 1) -> None:
        word = word.casefold()
        if not word:
            return
        node = self.root
        for char in word:
            node = node.children.setdefault(char, TrieNode())
        node.terminal = True
        node.word = word
        node.frequency = max(0, frequency)
        self.words[word] = node.frequency

    def freq(self, word: str) -> int:
        return self.words.get(word.casefold(), 0)

    def _prefix_node(self, prefix: str) -> TrieNode | None:
        node = self.root
        for char in prefix.casefold():
            node = node.children.get(char)
            if node is None:
                return None
        return node

    def iter_prefix(self, prefix: str) -> Iterator[tuple[str, int]]:
        """Yield matching (word, frequency) pairs lazily in trie traversal order."""
        start = self._prefix_node(prefix)
        if start is None:
            return
        stack = [start]
        while stack:
            node = stack.pop()
            if node.terminal:
                yield node.word, node.frequency
            for char in sorted(node.children, reverse=True):
                stack.append(node.children[char])

    def top_k(self, prefix: str, k: int = 5) -> list[tuple[str, int]]:
        if k <= 0:
            return []
        return sorted(self.iter_prefix(prefix), key=lambda item: (-item[1], item[0]))[:k]

    def iter_fuzzy(self, query: str, max_dist: int = 2) -> Iterator[tuple[str, int, int]]:
        """Yield (word, frequency, distance), carrying one DP row per DFS path."""
        query = query.casefold()
        initial = list(range(len(query) + 1))
        stack: list[tuple[TrieNode, list[int]]] = [(self.root, initial)]
        while stack:
            node, previous = stack.pop()
            if node.terminal and previous[-1] <= max_dist:
                yield node.word, node.frequency, previous[-1]
            for char in sorted(node.children, reverse=True):
                child = node.children[char]
                current = [previous[0] + 1]
                for j, query_char in enumerate(query, 1):
                    current.append(min(
                        current[j - 1] + 1,
                        previous[j] + 1,
                        previous[j - 1] + (char != query_char),
                    ))
                if min(current) <= max_dist:
                    stack.append((child, current))


class BKNode:
    __slots__ = ("word", "frequency", "children")

    def __init__(self, word: str, frequency: int):
        self.word = word
        self.frequency = frequency
        self.children: dict[int, BKNode] = {}


class BKTree:
    def __init__(self):
        self.root: BKNode | None = None
        self.words: dict[str, int] = {}

    def insert(self, word: str, frequency: int = 1) -> None:
        word = word.casefold()
        if not word:
            return
        self.words[word] = max(0, frequency)
        if self.root is None:
            self.root = BKNode(word, max(0, frequency))
            return
        node = self.root
        while True:
            distance = levenshtein(word, node.word)
            if distance == 0:
                node.frequency = max(0, frequency)
                return
            if distance not in node.children:
                node.children[distance] = BKNode(word, max(0, frequency))
                return
            node = node.children[distance]

    def search(self, query: str, max_dist: int = 2) -> list[tuple[str, int, int]]:
        if self.root is None:
            return []
        found = []
        stack = [self.root]
        while stack:
            node = stack.pop()
            distance = levenshtein(query.casefold(), node.word)
            if distance <= max_dist:
                found.append((node.word, node.frequency, distance))
            low, high = distance - max_dist, distance + max_dist
            for edge, child in node.children.items():
                if low <= edge <= high:
                    stack.append(child)
        return found


class NaiveIndex:
    """Simple list-scan baseline and correctness oracle."""
    def __init__(self):
        self.words: dict[str, int] = {}

    def insert(self, word: str, frequency: int = 1) -> None:
        self.words[word.casefold()] = max(0, frequency)

    def top_k(self, prefix: str, k: int = 5) -> list[tuple[str, int]]:
        prefix = prefix.casefold()
        return sorted(
            ((w, f) for w, f in self.words.items() if w.startswith(prefix)),
            key=lambda item: (-item[1], item[0]),
        )[:max(0, k)]

    def search(self, query: str, max_dist: int = 2) -> list[tuple[str, int, int]]:
        return [
            (word, frequency, distance)
            for word, frequency in self.words.items()
            if (distance := levenshtein(query.casefold(), word, max_dist)) <= max_dist
        ]


class SpellEngine:
    def __init__(self, use_bk: bool = False):
        self.trie = Trie()
        self.bk_tree = BKTree()
        self.naive = NaiveIndex()
        self.use_bk = use_bk

    def _invalidate(self) -> None:
        self.autocomplete.cache_clear()
        self.corrections.cache_clear()

    def add_word(self, word: str, frequency: int = 1) -> None:
        word = word.casefold().strip()
        if not word:
            return
        total = self.trie.freq(word) + max(0, frequency)
        self.trie.insert(word, total)
        self.bk_tree.insert(word, total)
        self.naive.insert(word, total)
        self._invalidate()

    def load_dictionary(self, path: str | Path) -> int:
        count = 0
        with open(path, "r", encoding="utf-8") as file:
            for line in file:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                parts = line.split()
                if len(parts) < 2:
                    continue
                try:
                    frequency = int(parts[-1])
                except ValueError:
                    continue
                word = " ".join(parts[:-1]).casefold()
                self.add_word(word, frequency)
                count += 1
        return count

    @staticmethod
    def tokenize(text: str) -> list[str]:
        """Keep Unicode letters/marks (including Malayalam combining marks)."""
        tokens, current = [], []
        for char in unicodedata.normalize("NFC", text).casefold():
            category = unicodedata.category(char)
            if category.startswith("L") or category.startswith("M") or category == "Nd":
                current.append(char)
            elif current:
                tokens.append("".join(current))
                current = []
        if current:
            tokens.append("".join(current))
        return tokens

    def learn(self, text: str) -> int:
        counts = Counter(self.tokenize(text))
        for word, count in counts.items():
            self.add_word(word, count)
        return sum(counts.values())

    @lru_cache(maxsize=4096)
    def autocomplete(self, prefix: str, k: int = 5) -> list[tuple[str, int]]:
        return self.trie.top_k(prefix, k)

    def iter_autocomplete(self, prefix: str) -> Iterator[tuple[str, int]]:
        return self.trie.iter_prefix(prefix)

    @lru_cache(maxsize=4096)
    def corrections(self, word: str, max_dist: int = 2) -> list[tuple[str, int, int]]:
        if self.use_bk:
            results = self.bk_tree.search(word, max_dist)
        else:
            results = list(self.trie.iter_fuzzy(word, max_dist))
        # Exact dictionary matches are valid words, not spelling corrections.
        results = [item for item in results if item[2] > 0]
        return sorted(results, key=lambda item: (item[2], -item[1], item[0]))

    def did_you_mean(self, word: str, max_dist: int = 2, k: int = 5) -> list[str]:
        return [item[0] for item in self.corrections(word, max_dist)[:k]]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Autocomplete and spell-check engine")
    parser.add_argument("--bk", action="store_true", help="use BK-tree for fuzzy search")
    parser.add_argument("--dictionary", default=str(Path(__file__).with_name("words.txt")))
    args = parser.parse_args(argv)
    engine = SpellEngine(use_bk=args.bk)
    loaded = engine.load_dictionary(args.dictionary)
    print(f"Loaded {loaded} dictionary entries. Type text, or :learn <text>, :quit.")
    while True:
        try:
            line = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if line == ":quit":
            break
        if line.startswith(":learn "):
            print(f"Learned {engine.learn(line[7:])} token(s).")
            continue
        if not line:
            continue
        for token in engine.tokenize(line):
            suggestions = engine.autocomplete(token, 5)
            corrections = engine.did_you_mean(token)
            print(f"{token}: completions={suggestions} | corrections={corrections}")


if __name__ == "__main__":
    main()
