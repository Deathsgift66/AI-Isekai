"""Round 7 (R7-F2) catalogue for the engine modules the Round 6 catalogue never touched: willing, psychology, offscreen,
index, the replay/projector semantics gate, interpret (authority, canon gating), contracts validation and the authorisation
ledger. Each mutant names its own first-stage tests (`subset`); one that survives them goes on to the whole suite.

    python3 benchmarks/narration_eval/mutation/mutate.py benchmarks/narration_eval/mutation/core_mutants.py --jobs 3
"""
R = "runtime/"
T = "runtime/tests/"


def M(i, mod, d, edit, subset):
    return {"id": i, "module": mod, "desc": d, "edits": [edit], "subset": [T + f for f in subset]}


_WILL = ["test_round6_b_willingness.py", "test_p17_social.py", "test_p14_psychology.py", "test_p02_speech.py",
         "test_round7_behaviour_invariants.py", "test_round6_rf1.py", "test_round6_integration.py", "test_round4_npc.py"]
_PSY = ["test_p14_psychology.py", "test_round6_b_willingness.py", "test_p17_social.py", "test_p15_relationships.py",
        "test_p22_consequences.py", "test_round7_behaviour_invariants.py", "test_round4_design_npc.py", "test_round4_npc.py"]
_OFF = ["test_p40_offscreen.py", "test_p41_lifecourse.py", "test_p16_autonomy.py", "test_p43_factions.py",
        "test_round4_review3.py", "test_round4_review4.py", "test_review_r4.py", "test_audit_world.py", "test_round5_tradeless.py"]
_IDX = ["test_index.py", "test_knows.py", "test_p07_memory.py", "test_p19_world.py", "test_audit_world.py", "test_round7_memory.py",
        "test_round7_memory_acceptance.py", "test_p08_recall.py"]
_GATE = ["test_project.py", "test_round4_replay.py", "test_p06_emotion.py", "test_p18_adaptation.py", "test_p28_reliability.py",
         "test_checkpoint.py", "test_round4_final.py", "test_review_fixes.py", "test_p12_knowledge.py", "test_round6_b_willingness.py"]
_INT = ["test_round7_interpret.py", "test_round6_c_interpretation.py", "test_round7_behaviour_invariants.py", "test_p21_agency.py"]
_CON = ["test_round7_memory.py", "test_round7_memory_acceptance.py", "test_round7_interpret.py", "test_round7_behaviour_invariants.py",
        "test_round6_f_wiring.py"]
_LED = ["test_round7_interpret.py", "test_p21_agency.py", "test_round4_agency.py", "test_round6_indirect_requests.py",
        "test_round7_behaviour_invariants.py", "test_round6_a_answers.py", "test_round4_final.py"]

MUTANTS = [
 # ---- willing.py
 M("W01", "willing", "a coerced asking still gets the secret", (R+"willing.py", 'if coerced:\n        return False, "coerced"', 'if False:\n        return False, "coerced"'), _WILL),
 M("W02", "willing", "affection no longer gates a confidence", (R+"willing.py", 'if ax["affection"] < WR["confide_min_affection"]:', 'if False:'), _WILL),
 M("W03", "willing", "a live grudge or resentment no longer blocks a confidence", (R+"willing.py", 'if ax["resentment"] > 0 or grudge(st, npc_id, w.pc, w.now):', 'if False:'), _WILL),
 M("W04", "willing", "earned trust no longer gates a confidence", (R+"willing.py", 'if confide_trust(st, npc_id, w.pc, rows) < confide_need(w, npc_id, need, claim):', 'if False:'), _WILL),
 M("W05", "willing", "willing() always true: every personal subject is opened up", (R+"willing.py", 'return s.score >= _wr()["bar"].get(subject, -9)', 'return True'), _WILL),
 M("W06", "willing", "patience never runs out", (R+"willing.py", 'if spent(w, history, p_act) <= budget:', 'if True:'), _WILL),
 M("W07", "willing", "confide_need ignores temperament, values and the secret", (R+"willing.py", 'math.ceil(need + add - 0.5)', 'math.ceil(need - 0.5)'), _WILL),
 M("W08", "willing", "night does not shorten patience", (R+"willing.py", 'b *= P["night_factor"]', 'b *= 1'), _WILL),
 # ---- psychology.py
 M("P01", "psychology", "resentment raises the score (sign flip)", (R+"psychology.py", '"resentment": down("resentment") *', '"resentment": up("resentment") *'), _PSY),
 M("P02", "psychology", "fear of the PC raises the score (sign flip)", (R+"psychology.py", '"fear": down("fear") *', '"fear": up("fear") *'), _PSY),
 M("P03", "psychology", "a loan above the share cap costs nothing extra", (R+"psychology.py", 'if amount > have * PS["loan_max_share"]:', 'if False:'), _PSY),
 M("P04", "psychology", "an NPC lends more than it has", (R+"psychology.py", 'if amount <= 0 or amount > have:', 'if amount <= 0:'), _PSY),
 M("P05", "psychology", "an NPC sells to a PC who cannot pay", (R+"psychology.py", 'if pc_inv.get("copper", 0) < price:', 'if False:'), _PSY),
 M("P06", "psychology", "every request is accepted", (R+"psychology.py", 'elif score >= PS["accept_at"]:', 'elif True:'), _PSY),
 M("P07", "psychology", "a held value no longer vetoes", (R+"psychology.py", 'parts["values"] = V["value_conflict"]', 'parts["values"] = 0'), _PSY),
 M("P08", "psychology", "an NPC sells goods it does not stock", (R+"psychology.py", 'if not item or item not in sells:', 'if not item:'), _PSY),
 M("P09", "psychology", "trade is always accepted whatever the feeling", (R+"psychology.py", 'choice = "accept" if score >= PS["sell_floor"] else "decline"', 'choice = "accept"'), _PSY),
 M("P10", "psychology", "a loan is made with no debt recorded", (R+"psychology.py", 'events.append({"_debt": (npc_id, qty, w.now + PS["loan_days"] * 1440)})', 'pass'), _PSY),
 # ---- offscreen.py
 M("O01", "offscreen", "agendas are never abandoned", (R+"offscreen.py", 'or (d - a["since"] > limit and a.get("stage") != "engaged"):', 'or False:'), _OFF),   # D5: court has its own limit
 M("O02", "offscreen", "courtship ignores an existing partner", (R+"offscreen.py", 'if _partnered(v, state, t) or _partnered(v, state, k):', 'if False:'), _OFF),
 M("O03", "offscreen", "the jailed pursue plans", (R+"offscreen.py", 'live = [k for k in cx.folk if v["status"][k] == "alive" and (cx.npc(k).get("jailed_until") or 0) <= at]', 'live = [k for k in cx.folk if v["status"][k] == "alive"]'), _OFF),
 M("O04", "offscreen", "children and the gravely ill pursue plans", (R+"offscreen.py", 'if v["status"][k] != "alive" or v["role"][k] == "child" or (v["illness"][k] or {}).get("stage") in ("bedridden", "dying") \\\n', 'if v["status"][k] != "alive" or False \\\n'), _OFF),   # D6: the line goes on (the jailed)
 M("O05", "offscreen", "a completed purchase costs nothing (coin appears)", (R+"offscreen.py", 'v["inv"][k]["copper"] -= a["cost"]', 'v["inv"][k]["copper"] -= 0'), _OFF),
 M("O06", "offscreen", "an agenda completes without the coin", (R+"offscreen.py", 'if v["inv"][k].get("copper", 0) >= a["cost"]:', 'if True:'), _OFF),
 M("O07", "offscreen", "news about a person weighs the same as news about two", (R+"offscreen.py", '* (2 if target else 1) *', '* 1 *'), _OFF),
 M("O08", "offscreen", "repeated news is never stale", (R+"offscreen.py", '* (nw["stale_novelty"] if recent else 1.0)', '* 1.0'), _OFF),
 M("O09", "offscreen", "off-screen news has no witnesses", (R+"offscreen.py", '"witnesses": [x for x in (k, t) if x and v["status"].get(x) == "alive"]', '"witnesses": []'), _OFF),
 # ---- index.py
 M("I01", "index", "incremental update skips observations", (R+"index.py", '_put_observations(db, after, ev)\n        _put_event_text', 'pass\n        _put_event_text'), _IDX),
 M("I02", "index", "incremental update skips relationships", (R+"index.py", 'if r["last_seq"] == seq:\n                _put_relationship', 'if False:\n                _put_relationship'), _IDX),
 M("I03", "index", "incremental update misses a belief that was closed", (R+"index.py", 'if b["source_event"] == seq or b["valid_to"] == ev["t_start"]}:', 'if b["source_event"] == seq}:'), _IDX),
 M("I04", "index", "incremental update skips competitors", (R+"index.py", 'after["competitors"][len(before["competitors"]):])', '[])'), _IDX),
 M("I05", "index", "checksums hash nothing", (R+"index.py", 'rows = sorted(project.canonical_json(list(r)) for r in db.execute(f"SELECT {cols} FROM {t}{where}", PROVENANCE if where else ()))', 'rows = []'), _IDX),
 M("I06", "index", "cause edges never written", (R+"index.py", 'rows = [(_code_seq(state, c), "causes") for c in ev.get("causes", [])]', 'rows = []'), _IDX),
 M("I07", "index", "incremental update skips cause edges", (R+"index.py", '_put_causes(db, after, ev)\n        _put_provenance(db, after, ev)', 'pass\n        _put_provenance(db, after, ev)'), _IDX),
 M("I08", "index", "event postings never written", (R+"index.py", 'db.executemany("INSERT OR REPLACE INTO event_entity VALUES (?,?,?)", posts)', 'pass'), _IDX),
 # ---- the replay/projector semantics gate
 M("G01", "gate", "belief confidence applies to events recorded before it", (R+"project.py", 'weigh = ev.get("semantics", 0) >= BELIEF_CONFIDENCE_SEMANTICS and', 'weigh = True and'), _GATE),
 M("G02", "gate", "belief confidence never applies", (R+"project.py", 'weigh = ev.get("semantics", 0) >= BELIEF_CONFIDENCE_SEMANTICS and', 'weigh = False and'), _GATE),
 M("G03", "gate", "the trace-pair cap applies to events recorded before it", (R+"affect.py", 'if ev.get("semantics", 0) >= project.TRACE_PAIR_SEMANTICS:', 'if True:'), _GATE),
 M("G04", "gate", "the apology window applies to events recorded before it", (R+"affect.py", 'return ev.get("semantics", 0) >= project.APOLOGY_SEMANTICS', 'return True'), _GATE),
 M("G05", "gate", "the experience fix applies to events recorded before it", (R+"adaptation.py", 'fixed = ev.get("semantics", 0) >= EXPERIENCE_SEMANTICS', 'fixed = True'), _GATE),
 M("G06", "gate", "new events are stamped semantics 0", (R+"project.py", 'return {"rules_version": rules_version(), "semantics": SEMANTICS}', 'return {"rules_version": rules_version(), "semantics": 0}'), _GATE),
 M("G07", "gate", "rules_version ignores SEMANTICS", (R+"project.py", 'h = hashlib.sha256(f"semantics:{SEMANTICS}".encode())', 'h = hashlib.sha256(b"semantics")'), _GATE),
 M("G08", "gate", "an older release opens a newer campaign for writing", (R+"store.py", 'return bool(wb) and (wb.get("semantics", 0) > project.SEMANTICS or wb.get("schema_version", 1) > SCHEMA_VERSION)', 'return False'), _GATE),
 M("G09", "gate", "the campaign health check passes a newer campaign", (R+"compat.py", 'if Store._newer_than_code(wb):', 'if False:'), _GATE),
 # ---- interpret.py: authority and canon gating
 M("N01", "interpret", "a quoted word authorises an action", (R+"interpret.py", 'elif not _outside_quotes(it.text, a.evidence):', 'elif False:'), _INT),
 M("N02", "interpret", "an unknown verb is kept as authorised", (R+"interpret.py", 'if a.verb not in ACTION_VERBS:\n            it.notes.append(f"dropped unknown verb', 'if False:\n            it.notes.append(f"dropped unknown verb'), _INT),
 M("N03", "interpret", "authorise keeps low-confidence actions", (R+"interpret.py", 'real = [a for a in it.authorised if a.conf >= floor]', 'real = list(it.authorised)'), _INT),
 M("N04", "interpret", "the provider's own adjudication flag is trusted", (R+"interpret.py", 'it.needs_adjudication = bool(real)', 'it.needs_adjudication = it.needs_adjudication'), _INT),
 M("N05", "interpret", "canon_act writes every relational act", (R+"interpret.py", 'if legacy in RELATIONAL and (a is None or a.conf < FLOORS["canon"] or a.target != "addressee" or a.force not in ("literal",)):', 'if False:'), _INT),
 M("N06", "interpret", "canon_act ignores the target of the act", (R+"interpret.py", 'a.conf < FLOORS["canon"] or a.target != "addressee" or a.force', 'a.conf < FLOORS["canon"] or a.force'), _INT),
 M("N07", "interpret", "a reported or hypothetical threat is a threat", (R+"interpret.py", 'if a.force in ("reported", "hypothetical") and a.act in', 'if False and a.act in'), _INT),
 M("N08", "interpret", "an authorised target need not be a candidate", (R+"interpret.py", 'elif tgt and tgt not in ids and not str(tgt).startswith("LOC-") and tgt not in (cands.labels or {}):', 'elif False:'), _INT),
 M("N09", "interpret", "the speaker is whatever the provider says", (R+"interpret.py", '    it.speaker = cands.speaker\n', '    pass\n'), _INT),
 M("N10", "interpret", "an offer that does not exist can be accepted", (R+"interpret.py", 'if it.accepts is not None and it.accepts not in {o.id for o in cands.offers}:', 'if False:'), _INT),
 M("N11", "interpret", "a hypothetical or ironic claim counts as an assertion", (R+"interpret.py", 'return it.claims[0].mode == "assert" and (a is None or a.force == "literal")', 'return it.claims[0].mode == "assert"'), _INT),
 # ---- contracts validation
 M("C01", "contracts", "MemoryQuery accepts an unknown route", (R+"contracts.py", 'if self.route is not None and self.route not in ROUTES:', 'if False:'), _CON),
 M("C02", "contracts", "MemoryQuery accepts an unknown polarity", (R+"contracts.py", 'if self.polarity not in POLARITY:', 'if False:'), _CON),
 M("C03", "contracts", "MemoryQuery accepts an unknown subject", (R+"contracts.py", 'for s in self.roles:\n            if s not in SUBJECTS:', 'for s in self.roles:\n            if False:'), _CON),
 M("C04", "contracts", "MemoryAnswer accepts an unknown act", (R+"contracts.py", 'if self.act not in MEMORY_ACTS:', 'if False:'), _CON),
 M("C05", "contracts", "a remembered answer need not cite its event", (R+"contracts.py", 'if self.act in ("remembers", "recalls_now") and self.event_seq is None:', 'if False:'), _CON),
 M("C06", "contracts", "a hearsay answer need not cite its claim", (R+"contracts.py", 'if self.act == "heard" and not self.claim_id:', 'if False:'), _CON),
 M("C07", "contracts", "no query is ever vague", (R+"contracts.py", 'return not (self.event_id is not None or self.claim_id or self.classes or self.entities or self.goods or self.amount)', 'return False'), _CON),
 M("C08", "contracts", "validate keeps acts with unknown enum values", (R+"interpret.py", 'if a.act in ACTS and a.force in FORCE and a.target in TARGET and (a.intended', 'if True or (a.intended'), _CON),
 M("C09", "contracts", "validate keeps claims with unknown modes", (R+"interpret.py", 'it.claims = [c for c in it.claims if c.mode in CLAIM_MODE]', 'pass'), _CON),
 # ---- the authorisation ledger (agency.py)
 M("A01", "ledger", "a promise in the PC's name passes", (R+"agency.py", 'elif k == "promise" and p.get("holder") == pc and "promise" not in allowed_kinds:', 'elif False:'), _LED),
 M("A02", "ledger", "the PC tells without saying so", (R+"agency.py", 'elif k == "tell" and p.get("speaker") == pc and "tell" not in allowed_kinds:', 'elif False:'), _LED),
 M("A03", "ledger", "PC speech need not be the player's words", (R+"agency.py", 'if not speech or p.get("text") != speech[:600]:', 'if False:'), _LED),
 M("A04", "ledger", "the PC gives something without giving", (R+"agency.py", 'elif k == "transfer" and p.get("from") == pc', 'elif False and p.get("from") == pc'), _LED),
 M("A05", "ledger", "an event that changes the PC's entity does not touch the PC", (R+"agency.py", 'if any(c.get("entity") == pc for c in e.get("changes", [])):\n        return True', 'if False:\n        return True'), _LED),
 M("A06", "ledger", "an event naming the PC as giver, holder or mover does not touch the PC", (R+"agency.py", 'if any(p.get(f) == pc for f in ("entity", "holder", "from", "to", "b")):', 'if False:'), _LED),
 M("A07", "ledger", "every event is authorised as simulation", (R+"agency.py", 'if ctx.get("source", "action") != "action":', 'if True:'), _LED),
 M("A08", "ledger", "an unauthorised event gets an authoriser", (R+"agency.py", 'rows.append(Authorisation(e["id"], k, None, "", f"verb {verb or \'?\'} authorises no {k} on the PC"))', 'rows.append(Authorisation(e["id"], k, "intent", verb))'), _LED),
 M("A09", "ledger", "violations() reports nothing", (R+"agency.py", 'return [r for r in rows if r.authoriser is None]', 'return []'), _LED),
 M("A10", "ledger", "an accepted offer authorises any kind of event", (R+"agency.py", 'elif okinds and k in okinds:', 'elif okinds:'), _LED),
 M("A11", "ledger", "talk authorises PC events without an assertion", (R+"agency.py", 'elif verb == "talk" and k in LG["talk_assert"] and ctx.get("asserts"):', 'elif verb == "talk" and k in LG["talk_assert"]:'), _LED),
]
assert len({m["id"] for m in MUTANTS}) == len(MUTANTS)
SUBSET: list = []
