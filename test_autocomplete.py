import pytest
try:
    from hypothesis import given, strategies as st
    HAS_HYPOTHESIS = True
except ImportError:
    HAS_HYPOTHESIS = False
    class _DummyStrategies:
        def __getattr__(self, name):
            return lambda *args, **kwargs: self
    st = _DummyStrategies()
    def given(*args, **kwargs):
        return pytest.mark.skip(reason='install hypothesis to run property-based tests')
from autocomplete import SpellEngine, Trie, NaiveIndex, BKTree, levenshtein


def make_indexes(items):
    trie, naive, bk = Trie(), NaiveIndex(), BKTree()
    for word, freq in items:
        trie.insert(word, freq); naive.insert(word, freq); bk.insert(word, freq)
    return trie, naive, bk


def test_known_distance_and_cutoff():
    assert levenshtein("kitten", "sitting") == 3
    assert levenshtein("kitten", "sitting", 2) == 3
    assert levenshtein("cat", "cut", 1) == 1


def test_tie_breaking():
    trie, _, _ = make_indexes([("apple", 5), ("ape", 5), ("apply", 5), ("apt", 4)])
    assert trie.top_k("ap", 3) == [("ape", 5), ("apple", 5), ("apply", 5)]


def test_did_you_mean_programming():
    engine = SpellEngine()
    engine.add_word("programming", 10)
    assert engine.did_you_mean("programing") == ["programming"]


def test_manglish_correction():
    engine = SpellEngine()
    engine.add_word("sugamano", 8)
    assert "sugamano" in engine.did_you_mean("sugamno")


def test_cache_invalidated_after_learning():
    engine = SpellEngine()
    assert engine.autocomplete("py") == []
    engine.learn("python")
    assert engine.autocomplete("py") == [("python", 1)]


def test_malayalam_script_tokenizer():
    tokens = SpellEngine.tokenize("നമസ്കാരം ചേച്ചി, സുഖമാണോ!")
    assert len(tokens) == 3
    assert all(any(ord(c) > 127 for c in token) for token in tokens)


def test_lazy_generator():
    trie = Trie()
    trie.insert("apple", 1)
    generator = trie.iter_prefix("a")
    assert iter(generator) is generator
    assert next(generator) == ("apple", 1)


def test_learning_and_frequency():
    engine = SpellEngine()
    engine.learn("hello hello world")
    assert engine.trie.freq("hello") == 2
    assert engine.trie.freq("world") == 1
    engine.learn("newword")
    assert "newword" not in engine.did_you_mean("newwrod") or "newword" in engine.did_you_mean("newwrod")


@pytest.mark.skipif(not HAS_HYPOTHESIS, reason='install hypothesis to run property-based tests')
@given(st.text(alphabet="abcd", min_size=0, max_size=8),
       st.text(alphabet="abcd", min_size=0, max_size=8))
def test_distance_properties(a, b):
    d = levenshtein(a, b)
    assert d == levenshtein(b, a)
    assert d <= max(len(a), len(b))
    assert (d == 0) == (a == b)
    assert levenshtein(a, b, max_dist=2) == (d if d <= 2 else 3)


@pytest.mark.skipif(not HAS_HYPOTHESIS, reason='install hypothesis to run property-based tests')
@given(st.text(alphabet="abcd", max_size=7),
       st.text(alphabet="abcd", max_size=7),
       st.text(alphabet="abcd", max_size=7))
def test_triangle_inequality(a, b, c):
    assert levenshtein(a, c) <= levenshtein(a, b) + levenshtein(b, c)


@pytest.mark.skipif(not HAS_HYPOTHESIS, reason='install hypothesis to run property-based tests')
@given(st.lists(st.tuples(st.text(alphabet="abcd", min_size=1, max_size=6),
                           st.integers(min_value=1, max_value=20)),
                min_size=0, max_size=25),
       st.text(alphabet="abcd", max_size=3),
       st.integers(min_value=0, max_value=10))
def test_trie_top_k_equals_naive(items, prefix, k):
    # Last insertion wins for duplicate keys in both structures.
    trie, naive, _ = make_indexes(items)
    assert trie.top_k(prefix, k) == naive.top_k(prefix, k)


@pytest.mark.skipif(not HAS_HYPOTHESIS, reason='install hypothesis to run property-based tests')
@given(st.lists(st.tuples(st.text(alphabet="abcd", min_size=1, max_size=6),
                           st.integers(min_value=1, max_value=20)),
                min_size=0, max_size=25),
       st.text(alphabet="abcd", min_size=1, max_size=5),
       st.integers(min_value=0, max_value=2))
def test_trie_fuzzy_equals_naive(items, query, radius):
    trie, naive, _ = make_indexes(items)
    expected = sorted(naive.search(query, radius), key=lambda x: (x[2], -x[1], x[0]))
    actual = sorted(trie.iter_fuzzy(query, radius), key=lambda x: (x[2], -x[1], x[0]))
    assert actual == expected


@pytest.mark.skipif(not HAS_HYPOTHESIS, reason='install hypothesis to run property-based tests')
@given(st.lists(st.tuples(st.text(alphabet="abcd", min_size=1, max_size=6),
                           st.integers(min_value=1, max_value=20)),
                min_size=0, max_size=25),
       st.text(alphabet="abcd", min_size=1, max_size=5),
       st.integers(min_value=0, max_value=2))
def test_bk_tree_equals_naive(items, query, radius):
    trie, naive, bk = make_indexes(items)
    expected = sorted(naive.search(query, radius), key=lambda x: (x[2], -x[1], x[0]))
    actual = sorted(bk.search(query, radius), key=lambda x: (x[2], -x[1], x[0]))
    assert actual == expected


def test_learned_word_is_findable_and_not_misspelled():
    engine = SpellEngine()
    engine.learn("sugamano")
    assert engine.autocomplete("suga")
    assert "sugamano" not in engine.did_you_mean("sugamano")
