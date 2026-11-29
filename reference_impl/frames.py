"""Split-visibility turn frames: per-turn zstd frames with shared dictionary, AES-GCM per frame,
10-byte index rows (offset u32, length u16, crc32 u32). One archived turn = one range read."""
import os, struct, zlib, json
import zstandard as z
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ROW = struct.Struct("<IHI")  # offset, length, crc32 -> 10 bytes
KIND_PUBLIC, KIND_PRIVATE = 0, 1

def nonce(campaign_salt: bytes, seq: int, kind: int) -> bytes:
    # 96-bit nonce: 4 bytes campaign salt + 7 bytes seq + 1 byte kind. Unique per (campaign, seq, kind).
    return campaign_salt[:4] + seq.to_bytes(7, "big") + bytes([kind])

class ChapterWriter:
    def __init__(self, key: bytes, salt: bytes, dictionary: z.ZstdCompressionDict, level=19):
        self.aead, self.salt = AESGCM(key), salt
        self.c = z.ZstdCompressor(level=level, dict_data=dictionary)
        self.blob, self.index = bytearray(), []  # index: (seq, kind, offset, length, crc)

    def add(self, seq: int, kind: int, payload: bytes):
        comp = self.c.compress(payload)
        enc = self.aead.encrypt(nonce(self.salt, seq, kind), comp, None)
        off = len(self.blob); self.blob += enc
        assert len(enc) < 65536, "frame over 64 KB; split the scene"
        self.index.append((seq, kind, off, len(enc), zlib.crc32(enc)))

    def finish(self):
        rows = b"".join(ROW.pack(o, l, c) for _, _, o, l, c in self.index)
        return bytes(self.blob), rows, [(s, k) for s, k, *_ in self.index]

def read_turn(range_get, index_row, key, salt, seq, kind, dictionary):
    """range_get(offset, length) -> bytes, e.g. an HTTP Range request."""
    off, length, crc = ROW.unpack(index_row)
    enc = range_get(off, length)
    if zlib.crc32(enc) != crc:
        raise IOError("frame checksum mismatch; read the B2 copy")
    comp = AESGCM(key).decrypt(nonce(salt, seq, kind), enc, None)
    return z.ZstdDecompressor(dict_data=dictionary).decompress(comp)

if __name__ == "__main__":
    import random, statistics as st
    random.seed(3)
    # synthetic turns: public = scene prose, private = event columns
    words = open(os.path.join(os.path.dirname(__file__), "..", "corpus", "gutenberg", "austen-emma.txt"), encoding="latin-1").read().split()
    def scene(): return " ".join(random.choice(words) for _ in range(430)).encode()
    def events(): return json.dumps({"kinds": [random.choice(["move","tell","relate"]) for _ in range(7)], "t": [random.randint(1,40) for _ in range(7)]}).encode()
    train = [scene() for _ in range(300)]
    d = z.train_dictionary(112_640, train)
    key, salt = AESGCM.generate_key(256), os.urandom(4)
    w = ChapterWriter(key, salt, d)
    turns = [(s, scene(), events()) for s in range(1000, 1150)]
    for s, pub, priv in turns:
        w.add(s, KIND_PUBLIC, pub); w.add(s, KIND_PRIVATE, priv)
    blob, rows, order = w.finish()
    # fetch one turn by range read
    i = order.index((1077, KIND_PUBLIC))
    got = read_turn(lambda o, l: blob[o:o + l], rows[i * 10:(i + 1) * 10], key, salt, 1077, KIND_PUBLIC, d)
    assert got == turns[77][1]
    pub_sizes = [l for (s, k, o, l, c) in w.index if k == KIND_PUBLIC]
    priv_sizes = [l for (s, k, o, l, c) in w.index if k == KIND_PRIVATE]
    print(f"150 turns: blob {len(blob):,} B, index {len(rows)} B ({len(rows)//len(order)} B/frame)")
    print(f"public frame mean {st.mean(pub_sizes):.0f} B (raw {st.mean(len(t[1]) for t in turns):.0f}), private mean {st.mean(priv_sizes):.0f} B")
    print(f"one-turn fetch = {pub_sizes[77]} B range read; AES-GCM overhead 16 B/frame")
    # tamper check
    bad = bytearray(blob); bad[w.index[i][2] + 5] ^= 1
    try:
        read_turn(lambda o, l: bytes(bad[o:o + l]), rows[i*10:(i+1)*10], key, salt, 1077, KIND_PUBLIC, d); print("tamper NOT caught")
    except (IOError, Exception) as e:
        print("tamper caught:", type(e).__name__)
