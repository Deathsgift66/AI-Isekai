"""Canon codes: 4 base32 chars from a per-campaign counter + 1 Luhn mod-32 check char, written §xxxxc.
Alphabet drops i, l, o, u to avoid misreads. 20 bits = 1,048,576 atoms per campaign."""
ALPHABET = "0123456789abcdefghjkmnpqrstvwxyz"
assert len(ALPHABET) == 32
IDX = {c: i for i, c in enumerate(ALPHABET)}
SIGIL = "§"

def luhn32(body: str) -> str:
    """Luhn mod N (N=32) check character for a base32 body."""
    factor, total, n = 2, 0, 32
    for ch in reversed(body):
        add = IDX[ch] * factor
        total += add // n + add % n
        factor = 1 if factor == 2 else 2
    return ALPHABET[(n - total % n) % n]

def encode(counter: int) -> str:
    if not 0 <= counter < 32 ** 4:
        raise ValueError("counter out of range")
    body = ""
    for _ in range(4):
        body = ALPHABET[counter % 32] + body
        counter //= 32
    return SIGIL + body + luhn32(body)

def decode(code: str) -> int:
    """Returns the counter, or raises ValueError on a malformed or mistyped code."""
    if not code.startswith(SIGIL) or len(code) != 6:
        raise ValueError("bad shape")
    body, check = code[1:5], code[5]
    if any(c not in IDX for c in body + check):
        raise ValueError("bad alphabet")
    if luhn32(body) != check:
        raise ValueError("check failed")
    n = 0
    for c in body:
        n = n * 32 + IDX[c]
    return n

if __name__ == "__main__":
    import random
    random.seed(1)
    codes = [encode(i) for i in range(0, 32 ** 4, 997)]
    assert all(decode(c) == i for c, i in zip(codes, range(0, 32 ** 4, 997)))
    # single-char substitution: must always be caught
    caught = total = 0
    for c in codes[:400]:
        for pos in range(1, 6):
            for ch in ALPHABET:
                if ch == c[pos]:
                    continue
                total += 1
                bad = c[:pos] + ch + c[pos + 1:]
                try:
                    decode(bad)
                except ValueError:
                    caught += 1
    print(f"substitutions caught {caught}/{total} = {caught/total:.4%}")
    # adjacent transposition
    caught = total = 0
    for c in codes[:400]:
        for pos in range(1, 5):
            if c[pos] == c[pos + 1]:
                continue
            total += 1
            bad = c[:pos] + c[pos + 1] + c[pos] + c[pos + 2:]
            try:
                decode(bad)
            except ValueError:
                caught += 1
    print(f"transpositions caught {caught}/{total} = {caught/total:.2%}")
    print("examples:", codes[:3], "invented '§abcde' valid?", end=" ")
    try:
        decode("§abcde"); print("yes")
    except ValueError:
        print("no")
