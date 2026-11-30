import random

import pytest

from runtime import codes

SAMPLE = [codes.encode(i) for i in range(0, 32 ** 4, 997)]


def test_round_trip_sampled():
    rnd = random.Random(7)
    ns = [0, 1, 31, 32, 32 ** 4 - 1] + [rnd.randrange(32 ** 4) for _ in range(20000)]
    for n in ns:
        assert codes.decode(codes.encode(n)) == n


def test_all_single_substitutions_caught():
    caught = total = 0
    for c in SAMPLE[:400]:
        for pos in range(1, 6):
            for ch in codes.ALPHABET:
                if ch != c[pos]:
                    total += 1
                    caught += not codes.is_valid(c[:pos] + ch + c[pos + 1:])
    assert caught == total


def test_adjacent_transpositions_caught():
    caught = total = 0
    for c in SAMPLE[:400]:
        for pos in range(1, 5):
            if c[pos] != c[pos + 1]:
                total += 1
                caught += not codes.is_valid(c[:pos] + c[pos + 1] + c[pos] + c[pos + 2:])
    assert caught / total >= 0.998


@pytest.mark.parametrize("bad", ["§abcde", "abcdef", "§0000", "§0000ii", "§ilou0"])
def test_invented_or_malformed_rejected(bad):
    assert not codes.is_valid(bad)


def test_out_of_range():
    """The short form ends at 32**4; the counter continues in the long form (no campaign runs out), which has its own
    ceiling. Short codes keep their spelling, and a small counter has exactly one spelling."""
    long = codes.encode(32 ** 4)
    assert len(long) == 9 and codes.decode(long) == 32 ** 4 and codes.encode(32 ** 4 - 1) == "§zzzz4"
    with pytest.raises(ValueError):
        codes.encode(32 ** 7)
    with pytest.raises(ValueError):
        codes.decode("§0000000" + codes.luhn32("0000000"))
