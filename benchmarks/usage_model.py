"""Packet-format size comparison and per-turn model cost model. Usage: python3 -I usage_model.py"""
import json

card = {
    "id": "NPC-000014", "name": "Elara Venn", "aliases": ["Elara", "The Copper Smith"], "status": "alive",
    "location_id": "LOC-000003", "faction_id": "FAC-000002", "tier": "major",
    "relationships": [{"target_id": "PC-000001", "stance": "distrustful_but_indebted", "reason_event_ids": ["EVT-000042", "EVT-000061"]}],
    "beliefs": [{"claim_id": "CLAIM-000031", "statement": "PC carries the royal seal", "stance": "believes", "since": "EVT-000061"}],
    "goals": ["Recover the family forge", "Keep apprentice out of faction politics"],
    "voice": "Direct. Examines objects while listening. Avoids praise.",
    "appearance": {"hands": "scarred left", "hair": "cropped grey"},
}
fmt_json = json.dumps(card, indent=2)
fmt_json_min = json.dumps(card, separators=(",", ":"))
fmt_yaml = """id: NPC-000014
name: Elara Venn
aliases: [Elara, The Copper Smith]
status: alive
location_id: LOC-000003
faction_id: FAC-000002
tier: major
relationships:
  - target_id: PC-000001
    stance: distrustful_but_indebted
    reason_event_ids: [EVT-000042, EVT-000061]
beliefs:
  - claim_id: CLAIM-000031
    statement: PC carries the royal seal
    stance: believes
    since: EVT-000061
goals: [Recover the family forge, Keep apprentice out of faction politics]
voice: Direct. Examines objects while listening. Avoids praise.
appearance: {hands: scarred left, hair: cropped grey}"""
fmt_compact = """NPC14 Elara Venn ("The Copper Smith") | alive | at LOC3 | FAC2 | major
→PC: distrustful but indebted [E42,E61]
believes C31 "PC carries the royal seal" since E61
goals: recover family forge; keep apprentice out of politics
voice: direct, examines objects while listening, no praise
looks: scarred left hand, cropped grey hair"""

def est_tokens(s):  # rough proxy: ~4 chars/token prose, punctuation-heavy text tokenizes worse
    punct = sum(s.count(c) for c in '{}[]":,')
    return round((len(s) - punct) / 4 + punct * 0.9)

print("FORMAT       chars  est_tokens")
for n, s in [("json-indent", fmt_json), ("json-min", fmt_json_min), ("yaml", fmt_yaml), ("compact", fmt_compact)]:
    print(f"{n:12} {len(s):5}  {est_tokens(s):5}")

# ---------------- cost model ----------------
P = {  # $/MTok: input, output, cache write 5m, cache read (platform pricing page, 2026-11-01)
    "opus": (4, 20, 5, 0.20), "sonnet": (2, 10, 2.5, 0.10), "haiku": (0.10, 0.50, 0.125, 0.01),
}
def call(m, uncached=0, write=0, read=0, out=0):
    i, o, w, r = P[m]
    return (uncached * i + write * w + read * r + out * o) / 1e6

def baseline():
    intent = call("haiku", uncached=1500, out=150)
    resolver = call("opus", uncached=20000, out=1200)  # all three bands, no caching
    narrator = call("sonnet", uncached=6000, out=350)
    return intent + resolver + narrator, {"intent": intent, "resolver": resolver, "narrator": narrator}

def optimized():
    # turn mix: 40% light path (no Resolver), 45% Sonnet Resolver, 15% Opus Resolver
    intent = 0.4 * call("haiku", read=1000, uncached=500, out=120)  # 60% of turns parsed by rules
    def resolver(m):
        # packet: static 6k + chapter 2k + scene-stable 4k cached reads; 2k per-turn delta written to cache
        c1 = call(m, read=12000, write=2000, out=120)        # proposes checks, calls roll tool
        c2 = call(m, read=14000, uncached=60, out=450)       # writes the one rolled band
        return c1 + c2
    res = 0.45 * resolver("sonnet") + 0.15 * resolver("opus")
    narr_full = call("sonnet", read=5000, write=1500, out=330)
    narr_light = call("haiku", read=3000, uncached=1200, out=220)
    narrator = 0.6 * narr_full + 0.4 * narr_light
    review = 0.2 * call("haiku", read=1500, uncached=900, out=80)
    return intent + res + narrator + review, {"intent": intent, "resolver": res, "narrator": narrator, "review": review}

def single_call_three_bands(m):
    return call(m, read=12000, uncached=2000, out=1200)

b, bd = baseline(); o, od = optimized()
print(f"\nCOST PER TURN  baseline ${b:.4f}  optimized ${o:.4f}  ({b/o:.1f}x lower)")
print("  baseline parts :", {k: round(v, 4) for k, v in bd.items()})
print("  optimized parts:", {k: round(v, 4) for k, v in od.items()})
print(f"  Sonnet Resolver, cached, 3 bands single call: ${single_call_three_bands('sonnet'):.4f}"
      f" vs roll-tool two calls: ${call('sonnet', read=12000, write=2000, out=120) + call('sonnet', read=14000, uncached=60, out=450):.4f}")
for turns in (1000, 10000):
    print(f"  {turns:>6} turns: baseline ${b*turns:,.0f}  optimized ${o*turns:,.0f}")
# async summaries via Batch API: chapter close every 150 turns, ~40k in / 2k out on Sonnet
ch = call("sonnet", uncached=40000, out=2000)
print(f"  chapter summary ${ch:.3f} realtime vs ${ch/2:.3f} batch (per 150 turns = ${ch/2/150:.5f}/turn)")
