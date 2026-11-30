"""Canon codes: 4 base32 chars from a per-campaign counter + 1 Luhn mod-32 check char, written §xxxxc.
Alphabet drops i, l, o, u to avoid misreads. The short form covers 20 bits (1,048,576 atoms). Beyond that a long form
§xxxxxxxc (7 base32 chars, 35 bits) continues the same counter, so no campaign ever runs out and every short code
written earlier keeps its exact spelling."""
ALPHABET = "0123456789abcdefghjkmnpqrstvwxyz"
assert len(ALPHABET) == 32
IDX = {c: i for i, c in enumerate(ALPHABET)}
SIGIL = "§"
CODE_PATTERN = "^§(?:[0-9a-hj-km-np-tv-z]{5}|[0-9a-hj-km-np-tv-z]{8})$"
SHORT = 32 ** 4
LONG_CHARS = 7

def luhn32(body: str) -> str:
    """Luhn mod N (N=32) check character for a base32 body."""
    factor, total, n = 2, 0, 32
    for ch in reversed(body):
        add = IDX[ch] * factor
        total += add // n + add % n
        factor = 1 if factor == 2 else 2
    return ALPHABET[(n - total % n) % n]

def encode(counter: int) -> str:
    if not 0 <= counter < 32 ** LONG_CHARS:
        raise ValueError("counter out of range")
    body = ""
    for _ in range(4 if counter < SHORT else LONG_CHARS):
        body = ALPHABET[counter % 32] + body
        counter //= 32
    return SIGIL + body + luhn32(body)

def decode(code: str) -> int:
    """Returns the counter, or raises ValueError on a malformed or mistyped code."""
    if not code.startswith(SIGIL) or len(code) not in (6, 2 + LONG_CHARS):
        raise ValueError("bad shape")
    body, check = code[1:-1], code[-1]
    if any(c not in IDX for c in body + check):
        raise ValueError("bad alphabet")
    if luhn32(body) != check:
        raise ValueError("check failed")
    n = 0
    for c in body:
        n = n * 32 + IDX[c]
    if len(body) == LONG_CHARS and n < SHORT:
        raise ValueError("bad shape")                   # one spelling per counter: small values use the short form
    return n


def is_valid(code: str) -> bool:
    """Well-formed and check character correct. Says nothing about whether the code was shown."""
    try:
        decode(code)
        return True
    except ValueError:
        return False
