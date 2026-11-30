"""Ticket 1.5: 1,000 names per culture, no exact duplicates within a city, edit-distance-<=2 collisions flagged."""
import random

import pytest

from runtime import names as N

CULTURES = sorted(N.CULTURES)


@pytest.mark.parametrize("culture", CULTURES)
def test_thousand_names_unique_within_city(culture):
    book = N.NameBook(culture, "t15")
    got = [book.person("capital") for _ in range(1000)]
    assert len({g.lower() for g in got}) == 1000
    assert all(3 <= len(g.split()[0]) <= 12 for g in got)


@pytest.mark.parametrize("culture", CULTURES)
def test_near_collisions_flagged_exhaustively(culture):
    book = N.NameBook(culture, "t15b")
    got = [book.person("port") for _ in range(300)]
    low = [g.lower() for g in got]
    expected = {frozenset((low[i], low[j])) for i in range(len(low)) for j in range(i + 1, len(low))
                if N.levenshtein(low[i], low[j]) <= 2}
    flagged = {frozenset((a.lower(), b.lower())) for _, a, b, _ in book.collisions}
    assert flagged == expected
    assert all(1 <= d <= 2 for *_, d in book.collisions)


def test_duplicates_allowed_across_cities_but_flagged_within():
    book = N.NameBook("harrow", "x")
    book.names["a"] = {"Tam Boford"}
    book.names["b"] = set()
    book._flag("a", "Tam Boford")
    assert book.person("b")  # another city may reuse names; no exception
    book._flag("a", "Tan Boford")
    assert ("a", "Tan Boford", "Tam Boford", 1) in book.collisions


def test_deterministic_from_seed():
    a = [N.NameBook("vael", 7).person("c") for _ in range(20)]
    b = [N.NameBook("vael", 7).person("c") for _ in range(20)]
    assert a == b
    assert a != [N.NameBook("vael", 8).person("c") for _ in range(20)]


def test_levenshtein():
    assert N.levenshtein("mara", "marra") == 1
    assert N.levenshtein("mara", "mira") == 1
    assert N.levenshtein("mara", "tobin") == 3  # capped: anything over 2 reports cap+1
    assert N.levenshtein("abc", "abc") == 0


def test_derived_culture_generates():
    cult = N.derive_culture("s", "marshfolk")
    assert cult["label"] == "marshfolk" and "" not in cult["nuclei"]
    book = N.NameBook(cult, "s")
    assert len({book.person("v") for _ in range(50)}) == 50


@pytest.mark.parametrize("culture", CULTURES)
def test_sociolect_shape(culture):
    lex = N.sociolect(culture, "t15", "Thornwick")
    assert 10 <= len(lex) <= 20
    kinds = {w["kind"] for w in lex}
    assert kinds == {"greeting", "oath", "slang", "idiom"}
    assert all(0 < w["rate"] <= 1 and w["term"] and w["meaning"] for w in lex)
    assert len({w["term"] for w in lex}) == len(lex)
    assert lex == N.sociolect(culture, "t15", "Thornwick")
    assert lex != N.sociolect(culture, "t15", "Elsewhere")


def test_sociolect_count_bounds():
    assert len(N.sociolect("harrow", 1, n=10)) == 10
    assert len(N.sociolect("harrow", 1, n=20)) == 20
