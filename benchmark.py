"""Reproducible trie/BK-tree/naive benchmark on synthetic Zipf-like data."""
import random
import string
import time
from autocomplete import Trie, BKTree, NaiveIndex


def random_word(rng, min_len=5, max_len=10):
    return "".join(rng.choice(string.ascii_lowercase) for _ in range(rng.randint(min_len, max_len)))


def timed(fn, repeats=5):
    start = time.perf_counter()
    for _ in range(repeats):
        fn()
    return (time.perf_counter() - start) / repeats * 1000


def main():
    rng = random.Random(20261211)
    count = 30_000
    words = set()
    while len(words) < count:
        words.add(random_word(rng))
    ordered = sorted(words)
    # Zipf-like rank frequencies (many low-frequency words, few high-frequency words).
    frequencies = {word: max(1, 100_000 // (rank + 1)) for rank, word in enumerate(ordered)}
    trie, bk, naive = Trie(), BKTree(), NaiveIndex()
    for word, freq in frequencies.items():
        trie.insert(word, freq); bk.insert(word, freq); naive.insert(word, freq)

    prefixes = [word[:3] for word in ordered[::3000]]
    queries = [word[:6] for word in ordered[::3000]]
    prefix_k = lambda: [trie.top_k(p, 5) for p in prefixes]
    prefix_bk = lambda: [bk.search(p, 1) for p in prefixes]  # BK has no prefix index; shown as not applicable below.
    prefix_naive = lambda: [naive.top_k(p, 5) for p in prefixes]
    fuzzy_trie = lambda: [sorted(trie.iter_fuzzy(q, 2)) for q in queries]
    fuzzy_bk = lambda: [bk.search(q, 2) for q in queries]
    fuzzy_naive = lambda: [naive.search(q, 2) for q in queries]

    print(f"Synthetic dictionary: {count:,} words; {len(prefixes)} prefix/fuzzy queries; average milliseconds per batch")
    print(f"{'Operation / index':<24} {'Time (ms)':>12} {'Speed-up vs naive':>20}")
    print("-" * 60)
    p_t = timed(prefix_k); p_n = timed(prefix_naive)
    print(f"{'Prefix / Trie':<24} {p_t:>12.3f} {p_n/p_t:>19.2f}x")
    print(f"{'Prefix / Naive':<24} {p_n:>12.3f} {1.0:>19.2f}x")
    print(f"{'Prefix / BK-tree':<24} {'N/A':>12} {'N/A':>20}")
    f_t = timed(fuzzy_trie); f_b = timed(fuzzy_bk); f_n = timed(fuzzy_naive)
    print(f"{'Fuzzy / Trie':<24} {f_t:>12.3f} {f_n/f_t:>19.2f}x")
    print(f"{'Fuzzy / BK-tree':<24} {f_b:>12.3f} {f_n/f_b:>19.2f}x")
    print(f"{'Fuzzy / Naive':<24} {f_n:>12.3f} {1.0:>19.2f}x")
    print("\\nNote: BK-tree is a fuzzy-search index, not a prefix index; prefix is N/A, not a fabricated comparison.")


if __name__ == "__main__":
    main()
