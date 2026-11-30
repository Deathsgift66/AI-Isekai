"""P0-2: interpretation accuracy by category on the regression bank (runtime/tests/interp_bank.py). The target is 99% or
better in every category: actor, target, pronoun, multiple actions, item recognition, OOC. Every case is played through
the real turn path, offline; the misses are printed so a failure names its lines. benchmarks/interp_bank_report.py prints
the same table."""
import pytest

from runtime.tests import interp_bank as B

TARGET = 0.99
MIN_CASES = 15                                            # a category this small says little; the bank only grows


@pytest.fixture(scope="module")
def results():
    return [B.run(c) for c in B.CASES]


def test_bank_covers_every_category_with_enough_cases():
    for cat in B.CATEGORIES:
        assert sum(c.cat == cat for c in B.CASES) >= MIN_CASES, cat
    assert len({(c.line, c.setup, c.people) for c in B.CASES}) == len(B.CASES), "duplicate case"


@pytest.mark.parametrize("cat", B.CATEGORIES)
def test_category_accuracy(results, cat):
    mine = [r for r in results if r["cat"] == cat]
    misses = [r for r in mine if r["verdict"] != "correct"]
    acc = 1 - len(misses) / len(mine)
    assert acc >= TARGET, f"{cat}: {acc:.2%} < {TARGET:.0%}\n" + "\n".join(
        f"  {r['verdict']}: {r['setup']} {r['line']!r} -> {r['kind']} {r['tags']} | {r['text'][:100]}" for r in misses)


def test_scorer_reads_misses_as_misses():
    """The scorer itself: a forbidden transfer, a missing target and a needless question are each a miss."""
    c = B.Case("item", "t", "x", need=("xfer_to:A",), forbid=("move:*",))
    assert B.verdict(c, "turn", {"xfer_to:A"}) == "correct"
    assert B.verdict(c, "turn", {"xfer_to:B"}) == "wrong referent"
    assert B.verdict(c, "turn", {"xfer_to:A", "move:L"}) == "wrong action"
    assert B.verdict(c, "clarify", {"clarify"}) == "needless clarification"
    assert B.verdict(B.Case("ooc", "t", "x", clar=True), "turn", set()) == "missed clarification"
    assert B.verdict(B.Case("actor", "t", "x", clar=None), "clarify", {"clarify"}) == "correct"
