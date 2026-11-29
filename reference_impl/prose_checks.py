"""Code-side prose checks: agency screen, naming ladder, echo check, style fingerprint distance."""
import re, statistics as st
from collections import Counter

AGENCY_VERBS = r"(say|says|said|agree|agreed|decide|decided|feel|felt|think|thought|promise|promised|nod|nodded|reply|replied|answer|answered|whisper|whispered)"
AGENCY_RE = re.compile(rf"\byou\s+(?:\w+\s+){{0,2}}{AGENCY_VERBS}\b", re.I)
PC_QUOTE_RE = re.compile(r'"([^"]{3,})"\s*,?\s*you\s+(?:say|said|ask|asked|whisper|reply|replied)', re.I)

def agency_violations(text, player_input, allowed_actions=()):
    """Returns list of (kind, span). allowed_actions: involuntary consequences listed by the outcome."""
    out = []
    for m in AGENCY_RE.finditer(text):
        span = m.group(0)
        if any(a in span.lower() for a in allowed_actions):
            continue
        out.append(("pc_agency", span))
    for m in PC_QUOTE_RE.finditer(text):
        if m.group(1).strip().lower() not in player_input.lower():
            out.append(("pc_speech_invented", m.group(0)))
    return out

def naming_fixes(text, entities):
    """entities: [{'full':'Elara Venn','short':'Elara','pronoun':'she'}]. Returns (fixed_text, flags)."""
    flags = []
    for e in entities:
        full, short = e["full"], e["short"]
        hits = [m.start() for m in re.finditer(re.escape(full), text)]
        if len(hits) > 1:  # keep first full mention, shorten the rest
            first = hits[0]
            text = text[:first + len(full)] + text[first + len(full):].replace(full, short)
            flags.append(("full_name_repeated", len(hits) - 1))
        for para in text.split("\n\n"):
            n = len(re.findall(rf"\b{re.escape(short)}\b", para))
            if n > 2:
                flags.append(("short_name_dense", n))
            if re.search(rf"\b{re.escape(short)}\b[^.!?]*\b{e['pronoun']}\b[^.!?]*\b{re.escape(short)}\b", para, re.I):
                flags.append(("name_pronoun_name_same_sentence", short))
    return text, flags

STOP = set("the a an and or but to of in on at for with you your i me my it its is was were be been he she they them his her their this that".split())
def echo_ratio(reply, player_input):
    def cw(s): return {w for w in re.findall(r"[a-z']+", s.lower()) if w not in STOP and len(w) > 2}
    a, b = cw(reply), cw(player_input)
    return len(a & b) / max(1, len(b))

def fingerprint(text):
    sents = [s for s in re.split(r"[.!?]+", text) if s.strip()]
    words = re.findall(r"[A-Za-z']+", text)
    latin = sum(1 for w in words if len(w) >= 9)  # crude formality proxy
    return {
        "sent_len": st.mean(len(s.split()) for s in sents) if sents else 0,
        "contraction": sum(1 for w in words if "'" in w) / max(1, len(words)),
        "question": text.count("?") / max(1, len(sents)),
        "formality": latin / max(1, len(words)),
    }

def fingerprint_distance(fp, target, tol):
    """Sum of normalized exceedances beyond tolerance; 0 means within profile."""
    return sum(max(0, abs(fp[k] - target[k]) - tol[k]) / tol[k] for k in target)

if __name__ == "__main__":
    scene = ('Elara Venn sets the hammer down. "You still owe me," she says. Elara Venn looks at the seal.\n\n'
             'You nod and decide to trust her. "Fine, I\'ll do it," you say. The cold bites at your hands.')
    player = "I show her the seal and ask what she wants for the repair."
    print("agency:", agency_violations(scene, player))
    fixed, flags = naming_fixes(scene, [{"full": "Elara Venn", "short": "Elara", "pronoun": "she"}])
    print("naming flags:", flags); print("fixed:", fixed.split("\n\n")[0])
    print(f"echo ratio: {echo_ratio('You show her the seal and ask what she wants for the repair.', player):.2f} (reject > 0.40)")
    smith = "Mend it? Aye. Eight copper. Don't touch the bellows."
    scholar = "I believe the appropriate remuneration, considering the deterioration, would approximate eight copper pieces."
    tgt = {"sent_len": 4, "contraction": 0.1, "question": 0.25, "formality": 0.02}; tol = {"sent_len": 3, "contraction": 0.1, "question": 0.3, "formality": 0.05}
    print(f"smith vs smith profile: {fingerprint_distance(fingerprint(smith), tgt, tol):.2f}; scholar line vs smith profile: {fingerprint_distance(fingerprint(scholar), tgt, tol):.2f}")
