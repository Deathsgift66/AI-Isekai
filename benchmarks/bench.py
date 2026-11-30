"""Compression bench for the design review. Usage: python3 -I bench.py <gutenberg_dir>"""
import json, random, sys, os, statistics as st
import zstandard as z

random.seed(7)
D = sys.argv[1]
TRAIN = ["austen-emma", "austen-sense", "melville-moby_dick", "edgeworth-parents", "bryant-stories", "chesterton-ball"]
TEST = ["austen-persuasion", "chesterton-thursday", "chesterton-brown", "carroll-alice", "burgess-busterbrown"]

def scenes(name, target=2400):
    txt = open(os.path.join(D, name + ".txt"), encoding="latin-1").read()
    paras = [p.strip().replace("\n", " ") for p in txt.split("\n\n") if len(p.strip()) > 40]
    out, cur = [], ""
    for p in paras:
        cur = (cur + "\n\n" + p) if cur else p
        if len(cur) >= target:
            out.append(cur[: target + 600]); cur = ""
    return out

train = [s for n in TRAIN for s in scenes(n)]
test_by_book = {n: scenes(n) for n in TEST}
test = [s for v in test_by_book.values() for s in v]
raw_avg = st.mean(len(s.encode()) for s in test)
print(f"PROSE: train scenes {len(train)}, test scenes {len(test)}, avg raw {raw_avg:.0f} B")

def per_scene(level, d=None):
    c = z.ZstdCompressor(level=level, dict_data=d)
    return st.mean(len(c.compress(s.encode())) for s in test)

for lvl in (3, 19):
    b = per_scene(lvl); print(f"  per-scene zstd-{lvl}: {b:.0f} B  ({raw_avg/b:.2f}x)")
samples = [s.encode() for s in random.sample(train, min(3000, len(train)))]
for size in (32_768, 112_640):
    d = z.train_dictionary(size, samples)
    for lvl in (3, 19):
        b = per_scene(lvl, d); print(f"  per-scene zstd-{lvl} + {size//1024} KB dict: {b:.0f} B  ({raw_avg/b:.2f}x)")

def chapter_blobs(n_scenes, level, long=False):
    params = z.ZstdCompressionParameters.from_level(level, enable_ldm=long, window_log=27 if long else 0)
    c = z.ZstdCompressor(compression_params=params)
    tot_raw = tot_c = 0
    for scs in test_by_book.values():
        for i in range(0, len(scs) - n_scenes + 1, n_scenes):
            blob = "\n\n".join(scs[i:i + n_scenes]).encode()
            tot_raw += len(blob); tot_c += len(c.compress(blob))
    return tot_raw / tot_c if tot_c else float("nan")

for n in (50, 150):
    for lvl, lng in ((3, False), (19, False), (19, True)):
        r = chapter_blobs(n, lvl, lng); print(f"  chapter blob {n} scenes zstd-{lvl}{' long' if lng else ''}: {r:.2f}x  (~{raw_avg/r:.0f} B/scene)")

# ---------------- events: row JSONL vs columnar streams ----------------
KINDS = ["move", "transfer", "tell", "learn", "relate", "damage", "time_pass", "roll", "consume", "promise", "thread_update"]
ENTS = [f"NPC-{i:06d}" for i in range(1, 400)] + [f"LOC-{i:06d}" for i in range(1, 120)] + [f"ITEM-{i:06d}" for i in range(1, 300)]
FIELDS = ["location_id", "condition", "copper", "hp", "stance", "status", "owner_id", "stamina"]
words = " ".join(train[:400]).split()

def mk_event(seq, t):
    k = random.choice(KINDS); parts = ["PC-000001"] + random.sample(ENTS, random.randint(1, 3))
    ch = []
    for _ in range(random.randint(1, 3)):
        f = random.choice(FIELDS)
        b, a = (random.randint(0, 200), random.randint(0, 200)) if f in ("copper", "hp", "stamina") else (random.choice(ENTS), random.choice(ENTS))
        ch.append({"entity": random.choice(parts), "path": f, "op": "set", "before": b, "after": a})
    summ = " ".join(random.choice(words) for _ in range(random.randint(8, 18)))
    return {"id": f"EVT-{seq:06d}", "seq": seq, "turn": f"TURN-{seq//7:06d}", "t_start": t, "t_end": t + random.randint(1, 30),
            "kind": k, "location_id": random.choice(ENTS[399:518]), "participants": parts, "changes": ch,
            "causes": [f"EVT-{max(1, seq - random.randint(1, 40)):06d}"], "salience": random.randint(0, 5),
            "visibility": random.choice(["public", "private"]), "summary": summ}

evs, t = [], 10_000
for s in range(1, 1126):  # ~150 turns x 7.5
    evs.append(mk_event(s, t)); t += random.randint(1, 40)
raw = "\n".join(json.dumps(e, separators=(",", ":")) for e in evs).encode()
c19 = z.ZstdCompressor(level=19)
print(f"\nEVENTS (synthetic, {len(evs)} = one 150-turn chapter): raw {len(raw)/len(evs):.0f} B/event")
print(f"  JSONL chapter zstd-19: {len(c19.compress(raw))/len(evs):.0f} B/event")
nb = [{k: v for k, v in e.items()} for e in evs]
for e in nb:
    e["changes"] = [{k: v for k, v in c.items() if k != "before"} for c in e["changes"]]
raw_nb = "\n".join(json.dumps(e, separators=(",", ":")) for e in nb).encode()
print(f"  JSONL without 'before' zstd-19: {len(c19.compress(raw_nb))/len(evs):.0f} B/event")
cols = {}
for e in evs:
    for k, v in e.items():
        cols.setdefault(k, []).append(v)
cols["seq"] = [cols["seq"][0]] + [b - a for a, b in zip(cols["seq"], cols["seq"][1:])]
cols["t_start"] = [cols["t_start"][0]] + [b - a for a, b in zip(cols["t_start"], cols["t_start"][1:])]
cols["t_end"] = [e - s for e, s in zip([x["t_end"] for x in evs], [x["t_start"] for x in evs])]
cols.pop("id"); cols.pop("turn")  # derivable from seq / turn table
blob = b"".join(json.dumps(v, separators=(",", ":")).encode() + b"\n" for v in cols.values())
print(f"  columnar streams (delta seq/time, derived IDs dropped) zstd-19: {len(c19.compress(blob))/len(evs):.0f} B/event")

# ---------------- manifest size ----------------
man = [{"id": random.choice(ENTS + [e["id"] for e in evs[:300]]), "revision": random.randint(1, 90),
        "rendering": random.choice(["full", "card", "line"]), "score": round(random.random(), 3), "step": random.randint(2, 6)} for _ in range(80)]
mj = json.dumps(man, separators=(",", ":")).encode()
print(f"\nMANIFEST (80 items/turn): JSON {len(mj)} B, zstd-3 {len(z.ZstdCompressor(level=3).compress(mj))} B; "
      f"compact binary (u32 id, u16 rev, u8 render+step, u8 score) {80*8} B")

# ---------------- mention postings ----------------
post = {}
for e in evs:
    for p in e["participants"]:
        post.setdefault(p, []).append(e["seq"])
def varint(n):
    out = bytearray()
    while True:
        b = n & 0x7F; n >>= 7
        out.append(b | (0x80 if n else 0))
        if not n: return bytes(out)
pb = b"".join(varint(s - prev) for lst in post.values() for prev, s in zip([0] + lst, lst))
npost = sum(len(v) for v in post.values())
print(f"POSTINGS: {npost} entity-event links, delta+varint {len(pb)/npost:.2f} B/link, zstd {len(c19.compress(pb))/npost:.2f} B/link")
