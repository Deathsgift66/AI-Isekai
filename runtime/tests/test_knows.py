"""Ticket 2.4: the 7 cases from Implementation Spec 8.1; 10k random queries under 0.2 ms median."""
import random
import statistics
import time

import pytest

from runtime import index as I, knows as K


@pytest.fixture
def db():
    db = I.open_db()
    db.executemany("INSERT INTO entity(id,type,home_loc,isolated) VALUES (?,?,?,?)",
                   [("NPC14", "npc", "CITY1", 0), ("NPC22", "npc", "CITY2", 0), ("NPC31", "npc", "CITY1", 1), ("NPC40", "npc", "CITY1", 0)])
    db.execute("INSERT INTO membership VALUES ('NPC40','FAC2',0,NULL)")
    db.execute("INSERT INTO claim VALUES ('C31','PC carries the royal seal','true','secret',NULL,NULL)")
    db.execute("INSERT INTO claim VALUES ('C31b','PC stole the royal seal','false','local',NULL,'C31')")
    db.execute("INSERT INTO belief VALUES ('NPC14','C31','knows','guilty',0.9,'witnessed',61,1000,NULL,'§00000')")
    db.execute("INSERT INTO belief VALUES ('NPC40','C31','denies','bitter',0.8,'exception',70,1200,NULL,'§00001')")
    db.execute("INSERT INTO group_claim VALUES ('FAC2','C31',1100,NULL)")
    db.execute("INSERT INTO place_claim VALUES ('CITY1','C31','C31b',1500)")
    db.execute("INSERT INTO entity(id,type,home_loc,isolated) VALUES ('NPC50','npc','CITY1',0)")
    return db


CASES = [
    ("NPC14", 1001, (1, "knows", "guilty", "C31")),        # witness
    ("NPC40", 1150, (2, "believes", "neutral", "C31")),    # faction member before the exception
    ("NPC40", 1250, (1, "denies", "bitter", "C31")),       # personal denial overrides faction
    ("NPC22", 1600, (4, "unknown", None, None)),           # other city
    ("NPC31", 1600, (4, "unknown", None, None)),           # isolated hermit in the rumor's city
    ("NPC14", 999, (4, "unknown", None, None)),            # before witnessing
    ("NPC50", 1600, (3, "heard", "neutral", "C31b")),      # ordinary resident after the rumor arrives, distorted variant
]


@pytest.mark.parametrize("npc,t,expect", CASES)
def test_seven_cases(db, npc, t, expect):
    k = K.knows(db, npc, "C31", t)
    assert (k.layer, k.stance, k.slant, k.variant) == expect


def test_latency_10k(db):
    rng = random.Random(1)
    npcs = ["NPC14", "NPC22", "NPC31", "NPC40", "NPC50"]
    samples = []
    for _ in range(10_000):
        npc, t = rng.choice(npcs), rng.randint(900, 1700)
        t0 = time.perf_counter()
        K.knows(db, npc, "C31", t)
        samples.append(time.perf_counter() - t0)
    assert statistics.median(samples) < 0.0002, statistics.median(samples)


def test_corroboration():
    assert K.corroborate([("rumor", 0), ("rumor", 0)]) == 0.36
    assert K.corroborate([("witnessed", 0)]) == 0.9
    assert K.corroborate([("told", 0)]) == 0.35
    assert K.corroborate([]) == 0.0
    assert K.corroborate([("rumor", 1)]) == round(0.2 * 0.7, 4)


def test_leads(db):
    db.execute("INSERT INTO relationship VALUES ('NPC40','PC1',0,2,0,0,0,'{}',1,1,1)")
    assert K.leads(db, "C31", 1600, "PC1") == [("NPC40", 1, 2), ("NPC14", 1, 0), ("NPC50", 3, 0)]


def test_knows_on_seeded_campaign(stream500, indexed):
    res, events, final = stream500
    major = res["npcs"][0]
    cid = major["secrets"][0]["claim_id"]
    k = K.knows(indexed, major["id"], cid, res["start"]["t"])
    assert k.layer == 1 and k.stance == "true"
    assert K.knows(indexed, major["id"], cid, res["start"]["t"] - 1).layer == 4
    assert K.knows(indexed, res["pc_id"], "CLM-999999", final["clock"]) == K.UNKNOWN
