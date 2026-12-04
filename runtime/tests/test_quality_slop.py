"""benchmarks/quality/slop.py: the slop-score port (word and trigram index, "not X, but Y")."""
import hashlib
from pathlib import Path

from benchmarks.quality import slop as SL

DATA = Path(SL.__file__).with_name("slop_data")


def test_lists_are_the_vetted_copies():
    sums = {"slop_list.json": "fd3bc1e6019ca635b9ea143817eff97d86e03ac089ed746ba3766517e89c368c",
            "slop_list_trigrams.json": "1532f37edddc4b1997ffc714bc9b128e425ca46f04c8b5fe6782a2102ea4d73a"}
    for name, want in sums.items():
        assert hashlib.sha256((DATA / name).read_bytes()).hexdigest() == want, name
    words, trigrams = SL.lists()
    assert len(words) == 1632 and len(trigrams) == 430           # 1,648 entries, 16 repeated


def test_counts_per_thousand_words_and_trigrams():
    r = SL.score("She took deep breath. Her heart pounding chest, a testament to it all.")
    assert r["words"] == 13 and r["slop_trigrams_per_1k"] > 0 and r["slop_words_per_1k"] > 0
    assert ("pounding", 1) in r["top_words"]
    assert SL.score("")["slop_words_per_1k"] == 0.0


def test_not_x_but_y():
    assert SL.score("It was not fear, but something colder.")["not_but_per_1k"] > 0
    assert SL.score("Not that it mattered, but she paid.")["not_but_per_1k"] == 0
    assert SL.score("He did not come, but when he did he stayed.")["not_but_per_1k"] == 0


def test_the_games_own_words_and_names_are_exempt():
    words, _ = SL.lists()
    shared = sorted(w for w in SL.game_words() if w in words)
    assert shared                                             # the rules do use some listed words ("tankard"-like)
    w = shared[0]
    assert SL.score(f"The {w} sat there.", SL.game_words())["slop_words_per_1k"] == 0
    sess = {"entities": {"NPC-1": {"name": "Elara Vane"}},
            "turns": [{"segments": [{"kind": "narration", "text": "Elara nods."}]}]}
    assert "elara" in words and SL.slop(sess)["slop_words_per_1k"] == 0
