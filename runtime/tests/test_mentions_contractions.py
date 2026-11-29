"""A person's short name is never read out of a contraction: "I don't know" does not name a Don, "won't" no Won, "can't"
no Can (TF in the round-6 harness: the innkeeper answered a question about Don Bamere nobody asked). A possessive
("Don's", "Thomas'") still names them."""
from types import SimpleNamespace

import pytest

from runtime import speech as S


def _world():
    ents = {"PC-000001": {"type": "pc", "name": "Tomas"},
            "NPC-000001": {"type": "npc", "name": "Irn Kodstead", "short": "Irn", "role": "innkeeper"},
            "NPC-000003": {"type": "npc", "name": "Don Bamere", "short": "Don", "role": "gate warden"},
            "NPC-000004": {"type": "npc", "name": "Won Ashby", "short": "Won", "role": "baker"},
            "NPC-000005": {"type": "npc", "name": "Thomas Reed", "short": "Thomas", "role": "carter"}}
    return SimpleNamespace(state={"entities": ents}, pc="PC-000001")


@pytest.mark.parametrize("line", ["I don't know, maybe ask someone", "I won't go", "You don't say", "Don't, please"])
def test_a_contraction_names_nobody(line):
    assert S.mentions(_world(), line.lower(), "NPC-000001", line) == []


@pytest.mark.parametrize("line,who", [("Have you seen Don?", "NPC-000003"), ("Is that Don's cart?", "NPC-000003"),
                                      ("Where is Thomas' cart?", "NPC-000005"), ("Ask Won about bread", "NPC-000004")])
def test_a_name_and_its_possessive_still_name_the_person(line, who):
    got = S.mentions(_world(), line.lower(), "NPC-000001", line)
    assert any(who in ids for _, ids in got), got
