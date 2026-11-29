"""Epistemic inheritance in SQLite: knows(npc, claim, t) by layers, first match wins."""
import sqlite3

DDL = """
CREATE TABLE entity(id TEXT PRIMARY KEY, kind TEXT, home_loc TEXT, isolated INTEGER DEFAULT 0);
CREATE TABLE membership(entity_id TEXT, group_id TEXT, valid_from INTEGER, valid_to INTEGER);
CREATE TABLE claim(id TEXT PRIMARY KEY, statement TEXT, truth TEXT, sensitivity TEXT);
-- layer 1: personal rows (witnessed/told/read/inferred/exception)
CREATE TABLE belief(holder_id TEXT, claim_id TEXT, stance TEXT, slant TEXT, source_kind TEXT,
  source_event INTEGER, valid_from INTEGER, valid_to INTEGER, PRIMARY KEY(holder_id, claim_id, valid_from));
-- layer 2: group knowledge (faction/household) with policy delay already applied in valid_from
CREATE TABLE group_claim(group_id TEXT, claim_id TEXT, valid_from INTEGER, valid_to INTEGER);
-- layer 3: place arrival rows written by rumor spread: one per (city, claim)
CREATE TABLE place_claim(loc_id TEXT, claim_id TEXT, variant_id TEXT, arrived_t INTEGER);
CREATE INDEX b1 ON belief(holder_id, claim_id); CREATE INDEX g1 ON group_claim(claim_id, group_id);
CREATE INDEX p1 ON place_claim(claim_id, loc_id); CREATE INDEX m1 ON membership(entity_id);
"""

KNOWS = """
WITH personal AS (
  SELECT 1 AS layer, stance, slant, claim_id AS variant FROM belief
  WHERE holder_id=:npc AND claim_id=:claim AND valid_from<=:t AND (valid_to IS NULL OR valid_to>:t)
), grp AS (
  SELECT 2 AS layer, 'believes' AS stance, 'neutral' AS slant, gc.claim_id AS variant
  FROM group_claim gc JOIN membership m ON m.group_id=gc.group_id
  WHERE m.entity_id=:npc AND gc.claim_id=:claim AND gc.valid_from<=:t
    AND (gc.valid_to IS NULL OR gc.valid_to>:t) AND m.valid_from<=:t AND (m.valid_to IS NULL OR m.valid_to>:t)
), place AS (
  SELECT 3 AS layer, 'heard' AS stance, 'neutral' AS slant, pc.variant_id AS variant
  FROM place_claim pc JOIN entity e ON e.home_loc=pc.loc_id
  WHERE e.id=:npc AND e.isolated=0 AND pc.claim_id=:claim AND pc.arrived_t<=:t
)
SELECT layer, stance, slant, variant FROM (
  SELECT * FROM personal UNION ALL SELECT * FROM grp UNION ALL SELECT * FROM place
) ORDER BY layer LIMIT 1;
"""

def knows(db, npc, claim, t):
    r = db.execute(KNOWS, {"npc": npc, "claim": claim, "t": t}).fetchone()
    return r or (4, "unknown", None, None)

if __name__ == "__main__":
    db = sqlite3.connect(":memory:"); db.executescript(DDL)
    db.executemany("INSERT INTO entity VALUES (?,?,?,?)", [
        ("NPC14", "npc", "CITY1", 0), ("NPC22", "npc", "CITY2", 0), ("NPC31", "npc", "CITY1", 1), ("NPC40", "npc", "CITY1", 0)])
    db.execute("INSERT INTO membership VALUES ('NPC40','FAC2',0,NULL)")
    db.execute("INSERT INTO claim VALUES ('C31','PC carries the royal seal','true','secret')")
    db.execute("INSERT INTO claim VALUES ('C31b','PC stole the royal seal','false','local')")  # distorted variant
    db.execute("INSERT INTO belief VALUES ('NPC14','C31','knows','guilty','witnessed',61,1000,NULL)")
    db.execute("INSERT INTO belief VALUES ('NPC40','C31','denies','bitter','exception',70,1200,NULL)")
    db.execute("INSERT INTO group_claim VALUES ('FAC2','C31',1100,NULL)")
    db.execute("INSERT INTO place_claim VALUES ('CITY1','C31','C31b',1500)")
    tests = [("NPC14", 1001, "witness -> knows/guilty"), ("NPC40", 1150, "faction member before exception -> believes"),
             ("NPC40", 1250, "personal denial overrides faction -> denies"), ("NPC22", 1600, "other city, nothing -> unknown"),
             ("NPC31", 1600, "isolated hermit in CITY1 -> unknown"), ("NPC14", 999, "before witnessing -> unknown")]
    for npc, t, label in tests:
        print(f"{label:48} {knows(db, npc, 'C31', t)}")
    db.execute("INSERT INTO entity VALUES ('NPC50','npc','CITY1',0)")
    print(f"{'ordinary resident after rumor arrives -> heard':48} {knows(db, 'NPC50', 'C31', 1600)}")
    print("rows needed: belief 2, group 1, place 1 = 4 rows cover 5 characters")
