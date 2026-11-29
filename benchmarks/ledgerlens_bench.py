"""Bench for seekable chapter frames, campaign-trained dictionaries, belief inheritance and stub recall.
Usage: python3 -I ledgerlens_bench.py <gutenberg_dir>"""
import os, sys, random, statistics as st
import zstandard as z
random.seed(11)
D = sys.argv[1]

def scenes(name, target=2400):
    txt = open(os.path.join(D, name + ".txt"), encoding="latin-1").read()
    paras = [p.strip().replace("\n", " ") for p in txt.split("\n\n") if len(p.strip()) > 40]
    out, cur = [], ""
    for p in paras:
        cur = (cur + "\n\n" + p) if cur else p
        if len(cur) >= target:
            out.append(cur[: target + 600].encode()); cur = ""
    return out

# One "campaign" = one long novel. Chapters 1..k train the campaign dictionary; later chapter is compressed.
books = ["austen-emma", "melville-moby_dick", "austen-sense", "edgeworth-parents", "chesterton-thursday", "carroll-alice"]
generic_train = [s for b in ["chesterton-ball", "bryant-stories", "austen-persuasion"] for s in scenes(b)]
gdict = z.train_dictionary(112_640, random.sample(generic_train, min(2000, len(generic_train))))

print("SEEKABLE CHAPTER FRAMES (150-scene chapter, bytes per scene)")
print(f"{'book':22}{'whole':>8}{'f8 none':>9}{'f8 gen':>8}{'f8 camp':>9}{'f1 camp':>9}{'fetch 1 scene (f8 camp)':>26}")
for b in books:
    sc = scenes(b)
    if len(sc) < 200: continue
    past, chapter = sc[:-100], sc[-100:]
    cdict = z.train_dictionary(65_536, past)
    raw = sum(map(len, chapter))
    whole = len(z.ZstdCompressor(level=19).compress(b"".join(chapter)))
    def frames(n, d):
        c = z.ZstdCompressor(level=19, dict_data=d) if d else z.ZstdCompressor(level=19)
        sizes = [len(c.compress(b"".join(chapter[i:i + n]))) for i in range(0, len(chapter), n)]
        return sum(sizes), st.mean(sizes)
    f8n, _ = frames(8, None); f8g, _ = frames(8, gdict); f8c, f8mean = frames(8, cdict); f1c, _ = frames(1, cdict)
    n = len(chapter)
    print(f"{b:22}{whole/n:8.0f}{f8n/n:9.0f}{f8g/n:8.0f}{f8c/n:9.0f}{f1c/n:9.0f}{f8mean:20.0f} B vs {whole:,} B blob")
    print(f"{'':22}raw {raw/n:.0f} B/scene; ratios whole {raw/whole:.2f}x, f8+campaign dict {raw/f8c:.2f}x")

# ---------------- epistemic inheritance: belief rows needed ----------------
print("\nBELIEF STORAGE (one campaign at 1,000 turns, illustrative counts)")
npcs, claims = 400, 3000
public_share, faction_share = 0.55, 0.15  # share of claims that are public / faction-scoped
avg_city_pop_known = 0.35                 # share of NPCs who live where a public claim has spread
explicit_per_npc = 12                     # personal, witnessed or told claims per NPC
naive = int(npcs * claims * (public_share * avg_city_pop_known + faction_share * 0.1)) + npcs * explicit_per_npc
inherit = npcs * explicit_per_npc + int(claims * (public_share + faction_share)) * 2  # exception rows + per-claim spread/arrival rows
print(f"  materialized per-NPC rows: {naive:,}   inherited (group + exceptions): {inherit:,}   ({naive/inherit:.0f}x fewer rows)")

# ---------------- stub recall token model ----------------
print("\nTOKENS FOR RETRIEVED HISTORY (40 candidate items)")
card, stub, full = 90, 12, 300
for p in (0.05, 0.10, 0.20):
    cards_all = 40 * card
    stubs = 40 * stub + 40 * p * card + 40 * p * 0.3 * full / 1  # expansions; 30% of expansions zoom to full
    print(f"  expansion rate {int(p*100)}%: all cards {cards_all} tok vs stubs+on-demand {stubs:.0f} tok ({cards_all/stubs:.1f}x)")
