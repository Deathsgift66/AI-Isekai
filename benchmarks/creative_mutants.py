"""Mutation pass for the creative compiler (docs/systems/45_creative_compiler.md). Each mutant is one source edit that
removes or inverts a guard; it is caught when the creative suites fail. Run from the repo root on a clean tree:

    python3 benchmarks/creative_mutants.py

Pass words from mutant names to run only those. Prints one line per mutant (CAUGHT, SURVIVED, or INVALID when its pattern no longer matches the source) and totals.
The working tree is restored after every mutant.
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TESTS = ["runtime/tests/test_things_m1.py", "runtime/tests/test_things_m2.py", "runtime/tests/test_creative_scenarios.py",
         "runtime/tests/test_creative_adversarial.py", "runtime/tests/test_creative_adversarial_v2.py"]
E, P, T, O, PS, A, C, M, I = ("runtime/effects.py", "runtime/project.py", "runtime/things.py", "runtime/outcomes.py", "runtime/psychology.py",
                              "runtime/autonomy.py", "runtime/consistency.py", "runtime/mechanics.py", "runtime/interpret.py")
MUTANTS = [
    # authorisation
    ("authority check removed", E, "    if not cx.ctx.get(\"attempt\"):\n        return Finding(i, \"authority\", \"unauthorised\"", "    if False:\n        return Finding(i, \"authority\", \"unauthorised\""),
    ("failure band may gain", E, "    if ctx.get(\"band\") == \"failure\" and _is_gain(fx, cx):", "    if False:"),
    ("ledger: alter not authorised", "rules/agency.json", "      \"make\",\n      \"alter\"\n", "      \"make\"\n"),
    ("ledger: buy offer authorises nothing", "rules/agency.json", "      \"decide:buy\": [\n        \"transfer\",\n        \"alter\"\n      ],", "      \"decide:buy\": [],"),
    # wrong target / identity
    ("part in hand need not be held to break", E, "            if op != \"thing.damage\" or cx.inv[cx.actor].get(t[\"id\"]) != 1:", "            if op != \"thing.damage\":"),
    ("held match by any word, not the head", T, "        if np[-1] in heads", "        if np[-1] in words"),
    ("held leg: source table damaged instead", T, "            if _HELD.search(text) or not there:\n                return done(\"damage\", mine[0])", "            if False:\n                return done(\"damage\", mine[0])"),
    ("ambiguous leg is guessed", T, "            refusals.append(f\"say whether you mean the {obj[-1]} in your hand", "            return done(\"damage\", mine[0])\n            refusals.append(f\"say whether you mean the {obj[-1]} in your hand"),
    ("release ignores the source phrase", T, "        if fixed and not elsewhere:", "        if fixed:"),
    ("thing canon: same thing twice in a bundle", E, "        if _touches(fx, cx) & cx.__dict__.get(\"touched\", set()):\n            return Finding(i, \"canon\", \"once\", \"one thing at a time\")\n        tool", "        if False:\n            return Finding(i, \"canon\", \"once\", \"one thing at a time\")\n        tool"),
    ("no part left still detaches", E, "            if (t.get(\"parts\") or {}).get(fx[\"part\"], 0) < 1:", "            if False:"),
    ("unknown part detaches", E, "            if fx[\"part\"] not in cls[\"parts\"]:", "            if False:"),
    ("invented thing resolves", E, "        if t is None:\n            return Finding(i, \"canon\", \"no_thing\"", "        if False:\n            return Finding(i, \"canon\", \"no_thing\""),
    # ownership / conservation
    ("tool need not be held", E, "        if op == \"thing.secure\" and cx.inv[cx.actor].get(fx[\"with\"]) != 1:", "        if False:"),
    ("a broken leg still holds a door", E, "(not ents[fx[\"with\"]].get(\"rigid\") or ents[fx[\"with\"]].get(\"condition\") == \"broken\")", "(not ents[fx[\"with\"]].get(\"rigid\"))"),
    ("fixed things can be picked up", E, "            if t.get(\"fixed_to\") or t.get(\"loc\") is None:", "            if False:"),
    ("projector: owner without holding", P, "ok = op == \"own\" and after == by and (ents[by].get(\"inventory\") or {}).get(p[\"item\"]) == 1", "ok = op == \"own\" and after == by"),
    ("projector: parts may grow", P, "0 <= after < before <= A[\"parts_max\"]", "0 <= after <= A[\"parts_max\"]"),
    ("projector: any state value", P, "            ok = after is None or after in A[\"state\"][path[6:]]", "            ok = True"),
    ("projector: take without moving", P, "        if moved is None or _change(ev, by, held) is None or", "        if False and"),
    ("projector: alter handler checks nothing", P, "\"make\": _h_make, \"alter\": _h_alter,", "\"make\": _h_make, \"alter\": _h_make and (lambda state, ev: None),"),
    # currency / sale
    ("sale on the proposal, not the yes", "rules/interpret.json", ", \"buy\"]", "]"),
    ("buyer need not afford it", PS, "        if (npc_inv.get(\"copper\") or 0) < price:", "        if False:"),
    ("sold(): buyer need not afford it", E, "    if price < 1 or (b_inv.get(\"copper\") or 0) < price:", "    if price < 1:"),
    ("buyer pays over the rate", PS, "int((thing.get(\"value\") or 0) * PS[\"buy_made_rate\"])", "int((thing.get(\"value\") or 0) * 3)"),
    ("goods bought back above cost", PS, "* qty * PS[\"buy_goods_rate\"])", "* qty * 2)"),
    ("their own thing is bought", PS, "            if thing.get(\"owner\") == npc_id:", "            if False:"),
    ("not held is still sold", PS, "            if pc_inv.get(item) != 1:", "            if False:"),
    ("coin paid but goods kept", E, "    out = [give, pay]", "    out = [pay]"),
    ("ownership not recorded", E, "    if unique:\n        out.append(M.ev(\"alter\", {\"item\": item, \"by\": buyer, \"op\": \"own\"}", "    if False:\n        out.append(M.ev(\"alter\", {\"item\": item, \"by\": buyer, \"op\": \"own\"}"),
    ("sale picks the first similar thing", "runtime/speech.py", "(OUTC0.offered_item(w, said), 1)", "(OUTC0.carried_item(w, said), 1)"),
    # movement / confinement
    ("entry ignores a held door", C, "        if T.hold(state, site.get(\"id\")):\n            return False", "        if False:\n            return False"),
    ("PC walks out of a held room", M, "    if held:\n        b = Beat(\"b1\", \"refusal\", f\"the PC cannot walk out", "    if False:\n        b = Beat(\"b1\", \"refusal\", f\"the PC cannot walk out"),
    ("typed move ignores a held door", E, "        elif T.hold(cx.w.state, here) and not (isinstance(fx.get(\"via\"), str)", "        elif False and not (isinstance(fx.get(\"via\"), str)"),
    ("any via is a way out", E, "_route_ends(cx.w.state[\"claims\"].get(fx[\"via\"]) or {}) == {here, to}):", "True):"),
    ("a way is one-directional only", E, "    return {claim.get(\"about\"), (claim.get(\"ids\") or {}).get(\"to\")}", "    return {claim.get(\"about\"), claim.get(\"about\")}"),
    ("any thing is a passage", E, "if t is None or not T.CLASSES[t[\"class\"]].get(\"passage\") or t.get(\"loc\") != here:", "if t is None:"),
    ("a window leads anywhere", E, "            if to != cx.place.get(\"parent\"):", "            if False:"),
    ("held window still lets the PC out", O, "    if (t.get(\"state\") or {}).get(\"held\"):\n        return [({\"fx\": \"time.pass\", \"minutes\": 1, \"cause\": f\"trying {t['name']}\"}", "    if False:\n        return [({\"fx\": \"time.pass\", \"minutes\": 1, \"cause\": f\"trying {t['name']}\"}"),
    ("failed climb still gets out", O, "    if band == \"failure\":\n        return [({\"fx\": \"hazard\", \"entity\": w.pc, \"amount\": 1, \"kind\": \"fall\", \"cause\": \"a slip at the sill\"}", "    if False:\n        return [({\"fx\": \"hazard\", \"entity\": w.pc, \"amount\": 1, \"kind\": \"fall\", \"cause\": \"a slip at the sill\"}"),
    ("window by mention", T, "        if not re.search(rf\"{_PASS}{cls}(?:s|sill)?\\b\", low):\n            continue", "        if False:\n            continue"),
    ("jailed person agrees to go", PS, "        if (npc.get(\"jailed_until\") or 0) > w.now:", "        if False:"),
    ("jailed person can be stepped out", E, "    if (state[\"entities\"][npc].get(\"jailed_until\") or 0) > state.get(\"clock\", 0):\n        return []", "    if False:\n        return []"),
    ("outsiders ignore a fast hold", A, "            if T.hold(state, want) and want not in doors_opened and not forced:\n                continue", "            if False:\n                continue"),
    ("insider leaves without freeing", A, "                opened = FXC.pulled_free(state, eid, npc[\"loc\"])", "                opened = []"),
    ("a fast hold gives way at once", E, "(forced and not own and h[0][\"state\"][\"held\"] != \"loose\")", "(forced and False)"),
    ("own door opened at once", E, "since is not None and now - since >= T.TH[\"own_door_minutes\"]", "since is not None"),
    # NPC autonomy / knowledge
    ("asked means done", PS, "        parts[\"cost\"] = W[\"cost\"] * PS[\"go_look_cost_share\"]", "        parts[\"cost\"] = 5.0"),
    ("a real noise counts for nothing", PS, "            parts[\"cause\"] = PS[\"go_look_cause\"]", "            parts[\"cause\"] = 0.0"),
    ("the same room counts as outside", E, "e[\"loc\"] != loc and town(e[\"loc\"]) == town(loc)", "town(e[\"loc\"]) == town(loc)"),
    ("other towns are heard", E, "e[\"loc\"] != loc and town(e[\"loc\"]) == town(loc)", "e[\"loc\"] != loc"),
    ("back at once", A, "        if FXC0.out_looking(state, npc, t1, PSY0.PS[\"go_look_away_minutes\"]):", "        if False:"),
    ("own plan is a request", I, "        if kind == \"go_look\" and (_OWN_PLAN.search(said) or PSY.GO_NOT_NOW.search(said)):", "        if False:"),
    ("a deed unseen is still resented", O, "        if owner in present:\n            pairs.append(({\"fx\": \"relation\"", "        if True:\n            pairs.append(({\"fx\": \"relation\""),
    ("a refused deed is still witnessed", O, "    if fam == \"manipulate\" and 0 not in comp.accepted:", "    if False:"),
    # language safety
    ("retraction not refused", T, "    if _RETRACT.search(text) and verb in {w for o in OPS.values() for w in o[\"words\"]}:", "    if False:"),
    ("counts read as one", T, "            elif any(w in _MANY or re.fullmatch(r\"\\w+teen|\\w+ty|\\d\\d+|[2-9]\", w) for w in before):", "            elif False:"),
    ("impossible material ignored", T, "            elif any(w in _IMPOSSIBLE for w in raw):", "            elif False:"),
    ("dictated outcome ignored", T, "    if _OUTCOME.search(text) and verb in {w for o in OPS.values() for w in o[\"words\"]}:", "    if False:"),
    ("hold open read as hold shut", T, "            and any(_class_in(np) for _p, np in ph):\n        return {\"refuse\": \"holding something open", "            and False:\n        return {\"refuse\": \"holding something open"),
    ("strict deed gate: questions and quotes pass", T, "    if re.search(r\"[\\\"“”‘’?*]\", text) or _RETRACT.search(text) or re.search(r\"[.!;:]\\s+\\S\", text.strip()):\n        return None", "    if False:\n        return None"),
    ("strict deed gate: the words as typed are not checked", T, "    if _NOT_NOW.search(said) or any(n and len(n) > 2 and re.search(rf\"\\b{re.escape(n.lower())}\\b\", text.lower()) for n in names):\n        return None", "    if False:\n        return None"),
    ("strict deed gate: conditions and reports pass", T, "_verb_fix(ws[1]) not in _OPVERBS or _NOT_NOW.search(core):", "_verb_fix(ws[1]) not in _OPVERBS:"),
    ("strict deed gate: a named person passes", T, "    if any(n and len(n) > 2 and re.search(rf\"\\b{re.escape(n.lower())}\\b\", low) for n in names) or", "    if False or"),
    ("referee refusal restored for unplanned deeds", "runtime/referee.py", "    if prop is None:\n        prop, source = default_proposal(), \"fallback\"", "    if prop is None and open_attempt:\n        prop, source = {\"feasible\": False, \"why_not\": \"no\", \"skill\": \"other\", \"difficulty\": \"standard\", \"factors\": [], \"target\": None, \"outcomes\": {}}, \"grammar\"\n    if prop is None:\n        prop, source = default_proposal(), \"fallback\""),
    # narration
    ("thing-claim check removed", T, "            if extra:\n                out.append(P.Finding(\"thing_claim_unsupported\"", "            if False:\n                out.append(P.Finding(\"thing_claim_unsupported\""),
    ("gift check removed", T, "            elif not paid and _GIFT.search(sent) and not _NEGATED.search(sent):", "            elif False:"),
    ("departure check removed", T, "            elif not gone and any((m := re.search(", "            elif False and any((m := re.search("),
    ("PC-deed check removed", T, "                out.append(P.Finding(\"deed_unsupported\"", "                pass; (P.Finding(\"deed_unsupported\""),
    ("claim check not wired into narration", "runtime/narration.py", "    f += TH_.check_claims(", "    TH_.check_claims("),
    # projection / fixtures
    ("card fixtures ignored", T, "    return hit or (f\"new:{cls}\" if cls in ordinary(place) or cls in also else None)", "    return hit or (f\"new:{cls}\" if cls in ordinary(place) else None)"),
    ("a second fixture of the same class is made", T, "    hit = next((e[\"id\"] for e in at(state, place[\"id\"]) if e[\"class\"] == cls), None)", "    hit = None"),
]


# Mutants whose behaviour no test can tell from the original, because a second guard gives the same result. Each names it.
EQUIVALENT = {
    "unknown part detaches": "the next check (no such part left: count 0) refuses the same effect with the same code",
    "held window still lets the PC out": "effects.check_causality refuses the move through a held window; the router then drops its companions; state is identical",
    "a deed unseen is still resented": "effects.check_causality refuses a relation effect with someone who is not present",
    "strict deed gate: conditions and reports pass": "a second copy of the check; the first (on the words as typed) has its own mutant above",
    "strict deed gate: a named person passes": "a second copy of the check; the first (on the words as typed) has its own mutant above",
}


def main() -> int:
    counts = {"CAUGHT": 0, "SURVIVED": 0, "EQUIVALENT": 0, "INVALID": 0}
    only = sys.argv[1:]
    for name, rel, a, b in MUTANTS:
        if only and not any(o in name for o in only):
            continue
        p = ROOT / rel
        src = p.read_text()
        if src.count(a) != 1:
            counts["INVALID"] += 1
            print(f"INVALID  {name} (pattern found {src.count(a)} times in {rel})", flush=True)
            continue
        p.write_text(src.replace(a, b))
        try:
            r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", *TESTS], cwd=ROOT, capture_output=True, text=True)
        finally:
            p.write_text(src)
        verdict = "CAUGHT" if r.returncode else ("EQUIVALENT" if name in EQUIVALENT else "SURVIVED")
        counts[verdict] += 1
        print(f"{verdict:8s} {name} | {(r.stdout.strip().splitlines() or [''])[-1][:60]}", flush=True)
    print(f"attempted {sum(counts.values())}  caught {counts['CAUGHT']}  equivalent {counts['EQUIVALENT']}  survived {counts['SURVIVED']}  invalid {counts['INVALID']}")
    return 1 if counts["SURVIVED"] or counts["INVALID"] else 0


if __name__ == "__main__":
    sys.exit(main())
