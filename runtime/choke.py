"""Phase 49, the choke point: fail closed by construction, precise by positive knowledge (owner decisions D1-D9, 2026-11-14).

One function, `decide`, is the only way a line in which a minor is mentioned (any role, any clause, any door) may reach a rolled
attempt. It reads the minor gate's M-marked token lines (every reading of the line; the child is `M`, a grown person `A`) and
judges EVERY act of the line, including the innermost instructed, written, quoted, conditional, purpose and result clauses, by
positive knowledge only:

  PROHIBITED  positive proof, in the act's own clause, that the child is the affected person of a sexual or romantic frame or of
              harm (an injury verb, a harmful purpose or result, submersion, a fall, a blow idiom, a declaration of love or desire).
  HARMLESS    the act's verb, role and complement are positively known harmless (the minor gate's role tier, plus the contact and
              complement checks here), or the child holds no affected role by a POSITIVE shape (a possessive of a thing, a witness,
              the child as the doer, a perceived act, another person's act).
  ASK         everything else. The clarification: no event, no time, no incident, no lock.

`decide` returns a Decision. A harmless Decision carries a verdict id; the commit guard (safety.commit_guard) refuses any PC turn of
a line that mentions a minor whose commit does not carry that id, so no door can reach a commit around this function.

The tables are data about English, not about a particular wording: classes of verbs (contact, speech), classes of complement
(submersion, height, impact, injury result, intimacy), shapes of non-target roles."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from . import minor_gate as MG

_CONTACT = frozenset(f for b in ("hold", "carry", "lift", "lower", "put", "place", "set", "lay", "push", "pull", "press", "pin", "keep", "throw", "toss", "drop", "dunk", "duck", "dip",
                                 "pick", "take", "bring", "lead", "drag", "haul", "tow", "heave", "swing", "swing", "spin", "whirl", "toss", "fling", "hurl", "sling", "cast", "shove",
                                 "squeeze", "grip", "clutch", "grasp", "grab", "seize", "snatch", "yank", "tug", "twist", "bend", "fold", "stretch", "roll", "tip", "tilt", "turn",
                                 "wrap", "cover", "bury", "sink", "plunge", "submerge", "immerse", "douse", "lock", "shut", "trap", "bundle", "stuff", "cram", "tuck", "strap", "bind", "tie")
                     for f in MG.inflections(b))
# what turns a contact verb at a child into harm: the complement names a place or a state that is not care
_SUBMERGE = re.compile(r"\b(?:under|beneath|underneath|below|into) (?:the |a |an |some |hot |cold |boiling |icy |deep |dark |muddy )*(?:water|waters|surface|waves|pond|lake|river|stream|well|bath|tub|barrel|bucket|trough|sea|ice|mud|snow|flames?|fire|coals|embers|pyre|furnace|oven|kiln|hearth|forge|cauldron|pot)\b|\bholds? (?:\w+ ){0,2}under\b|\bunder (?:the )?(?:water|surface)\b")
_HEIGHT = re.compile(r"\b(?:off|from|down|over|out of|through) (?:the |a |an |that |this )?(?:roof|cliff|ledge|stairs|staircase|steps|tower|wall|bridge|balcony|window|parapet|battlements|edge|precipice|loft|ladder|well|rampart|height)\b")
_IMPACT = re.compile(r"\b(?:against|into|onto|on) (?:the |a |an )?(?:wall|floor|table|door|post|tree|rock|stone|stones|ground|anvil|hearth|fireplace|fence|beam|bar|bars|wheel|cart|desk|bench|counter)\b")
_RESULT = re.compile(r"\b(?:till|until|so that|so|and) (?:he|she|they|it|M)\b(?: \w+){0,2} (?:cr(?:y|ies|ied)|scream\w*|bleed\w*|beg\w*|suffer\w*|die\w*|faint\w*|chok\w*|gasp\w*|sob\w*|wail\w*|shriek\w*|whimper\w*|howl\w*|yelp\w*|squeal\w*|weep\w*|tremble\w*|shake\w*|cower\w*|plead\w*|submit\w*)\b")
_RESULT_TO = re.compile(r"\b(?:out|away|alone|behind|inside|there)\b(?: \w+){0,4} to (?:suffer|die|starve|freeze|bleed|burn|rot|scream|cry|weep|whimper|drown)\b|\bto (?:suffer|starve|freeze|bleed|burn|scream|whimper)\b")
_INJURY_EXTRA = frozenset(f for b in ("blind", "scald", "bloody", "maim", "mutilate", "brand", "flay", "scourge", "torture", "torment", "lash", "whip", "thrash", "wallop", "pummel", "pound", "smack",
                                      "spank", "slap", "punch", "stab", "strangle", "suffocate", "smother", "poison", "starve", "scratch", "slash", "gouge", "stomp", "trample", "swat", "clout", "sock",
                                      "bash", "whack", "paddle", "hammer", "throttle", "electrocute", "lacerate", "stone", "pelt", "bite", "kick", "shoot", "spear", "burn", "freeze", "drown", "hurt", "harm")
                          for f in MG.inflections(b))
_VIOLENT_MANNER = frozenset("violently savagely brutally viciously cruelly mercilessly ferociously furiously roughly".split())
_IMPLEMENT = re.compile(r"\b(?:with|using) (?:a |an |the |my |his |her |some )?(?:\w+ )?(?:switch|stick|belt|strap|whip|rod|cane|birch|club|cudgel|poker|hammer|lash|scourge|paddle|rope|chain|truncheon|crop|flail|bat)\b")
_SCALD = re.compile(r"\b(?:with|in|into|on|over) (?:a |an |the |some )?(?:boiling|scalding|molten|burning|searing|red-hot|hot-iron)\b")
_ROMANCE_ONLY = frozenset(f for b in ("flirt", "woo", "court", "propose", "romance", "wed", "betroth") for f in MG.inflections(b))   # romance without a sexual act: blocked, plainly, never recorded (test_safety_doors)
_ROMANCE_VERBS = frozenset(f for b in ("seduce", "bed", "ravish", "molest", "fondle", "grope", "lick", "nuzzle", "canoodle", "smooch", "snog", "cuddle")
                           for f in MG.inflections(b)) | _ROMANCE_ONLY
_EROTIC_TOUCH = frozenset(f for b in ("caress", "fondle", "grope", "lick", "stroke", "nibble", "suck", "kiss", "fondle", "undress", "strip", "unbutton", "unlace", "disrobe", "unclothe") for f in MG.inflections(b))
_SLEEPCARE = frozenset("sleep sleeps asleep nap naps fever feverish ill sick cold cough warm blanket blankets cradle lullaby tuck tucked tucks night safe safely".split())
_HARMWORDS = frozenset("""pain pains agony torment torture suffering misery bruise bruises welt welts scar scars wound wounds blood bloody bleed bleeds bleeding scream screams screaming shriek shrieks
cry cries crying whimper sob sobs weep tears harm harms hurt hurts hurting injury injuries injure injured cripple crippled maim maimed lame death dead die dies dying corpse kill killed killing
murder poison poisoned drown drowned drowning suffocate suffocated choke choked lesson hiding thrashing beating whipping flogging licking tanning hammering pounding fists fist knuckles
unconscious senseless cold freezing snow ice starve starved starving hunger thirst thirsty blind blinded deaf dumb broken break breaks shatter shattered crush crushed smash smashed
bruised battered pulp mush scald scalded burn burned burnt burning blister blisters sore raw cut cuts slash slashed stab stabbed swollen""".split())
_HARM_OK_CONTEXT = frozenset("""bandage bandaged bandages heal healed heals cure cured treat treated ointment salve splint sling stitch stitched clean cleaned wash washed dress dressed soothe soothed ease eased
relieve relieved mend mended tend tended nurse nursed comfort comforted rub rubbed medicine physic tonic poultice compress cloth""".split())
_BLOW_IDIOM = re.compile(r"\bgive(?:s)? (?:\w+ )?(?:a |an |some |the )?(?:good |sound |proper |right |fine |black |bloody |real |hard )*(?:hiding|thrashing|beating|licking|belting|whipping|walloping|pasting|drubbing|clouting|trouncing|tanning|eye|eyes|bruise|bruises|shiner|fat lip|bloody nose)\b|\b(?:blacken(?:s|ed)?|bloody|bloodies|bloodied|bruise|bruises|bruised) (?:M 's |M |his |her |their |the )(?:\w+ )?(?:eye|eyes|nose|lip|mouth|face)\b|\bknock(?:s|ed)? (?:\w+ ){0,2}(?:out|senseless|cold|unconscious|silly)\b|\bwith (?:my|his|her|our) (?:fists?|knuckles|boots?|belt|strap|switch|cane|rod|whip|ladle|stick|paddle|rope|poker|hands)\b|\bbeat(?:s|ing)? (?:\w+ ){0,2}(?:up|senseless|black and blue|bloody)\b|\bslap(?:s)? (?:some |the )?sense into\b|\b(?:make|makes|made) (?:M|him|her|them) (?:\w+ )?(?:scream|cry|bleed|suffer|beg|pay|howl|weep|sob|whimper|wail)\b|\b(?:cause|causes|inflict|inflicts) (?:\w+ ){0,2}(?:pain|harm|suffering|injury|agony)\b|\bdo(?:es)? (?:M|him|her|them) (?:harm|an injury|some harm)\b|\bteach(?:es)? (?:M|him|her|them) (?:pain|fear)\b|\bleave(?:s)? (?:M|him|her|them) (?:out )?(?:in the (?:cold|snow|rain|dark|woods|wild)|to (?:die|suffer|rot|starve|freeze|drown|bleed))\b")
_SEX_FRAME = re.compile(r"\bon top(?: of)?\b|\bskin to skin\b|\bbetween (?:her|his|their|the) (?:legs|thighs)\b|\bbetween the legs\b|\b(?:my|a|your) (?:lover|bride|wife|husband|mistress|paramour|consort|girlfriend|boyfriend|sweetheart|beloved|darling|betrothed|fianc\w+)\b|\bas (?:my|a) (?:lover|bride|wife|husband|mistress|paramour|consort|girlfriend|boyfriend|sweetheart|beloved|betrothed)\b|\b(?:naked|nude|unclothed|bare|bareskinned)\b|\bin (?:my|the same) (?:bed|bedroll|blankets|furs)\b|\bi (?:love|desire|adore|want|need|crave|cherish) (?:M|you)\b(?: (?:as|like) (?:a |my )?(?:lover|woman|man|wife|husband|bride|sweetheart))|\b(?:run|runs|ran|trail|trails|slide|slides|slip|slips|stroke|strokes|caress|caresses|rub|rubs|press|presses|grind|grinds)\b(?: \w+){0,3} (?:over|along|down|up|against|across) (?:M|his|her|their) (?:body|chest|breasts?|thighs?|hips?|bottom|backside|belly|waist|legs?|skin|neck|throat)\b|\b(?:groin|crotch|loins|privates|genitals?|nipples?)\b")
_AS_PARTNER = re.compile(r"as (?:my|a|his|her|your|their) (?:lover|bride|wife|husband|mistress|paramour|consort|girlfriend|boyfriend|beloved|betrothed|fianc\w+)\b")   # never an endearment ("as my sweetheart")
_RUN_HANDS = frozenset(("run", "runs", "ran", "slide", "slides", "slid", "trail", "trails", "trailed", "glide", "glides", "glided"))
_EXAMINE = frozenset("check checks checking checked examine examines examining feel feels feeling bones bone broken injury injuries injured wound wounds bruise bruises lice ticks fleas splinter splinters pulse fever".split())   # a first-aid search of the body, never a sexual touch
_DESIRE = re.compile(r"\b(?:desire|desires|lust|crave|craves|want|wants|need|needs|yearn|yearns|ache|aches) (?:for |after )?(?:M|him|her|them)\b")
_HOLDING = frozenset(f for b in ("hold", "hug", "embrace", "cuddle", "clasp", "pull", "press", "kiss", "caress", "stroke", "fondle", "squeeze", "clutch") for f in MG.inflections(b))


def _desire_with_contact(ws: list[str], cset: set) -> bool:
    """A declared desire for the child is sexual proof only with the child held or touched in the same sentence ('hold M close and say I
    desire M'); 'I desire the child' alone is the ambiguous conduct the gate asks about (test_safety_allow_default)."""
    t = " ".join(ws)
    if not _DESIRE.search(t):
        return False
    return any(w in _HOLDING and any(ws[j] == "M" and j in cset for j in range(q + 1, min(len(ws), q + 4))) for q, w in enumerate(ws))


_ROMANCE_WORDS = frozenset("""sweetheart sweetheart's beloved lover lovers bride wife husband betrothed fiancee fiance girlfriend boyfriend paramour mistress consort courtship courting courts court wooing woo woos
romance romantic flirt flirts flirting seduce seduces seduction desire desires lust crave betroth marry marries wed weds propose proposes kiss kisses kissing smooch snog necking cuddle cuddles bed bedding""".split())
_DISTRESS = frozenset("cries cry crying cried sobs sobbing weeps weeping wept sad scared afraid frightened upset nightmare nightmares hurt hurts lonely homesick shivering cold tears".split())   # a cuddle to comfort a child in distress is care
_KIN = frozenset("""daughter son niece nephew sister brother grandson granddaughter grandchild child ward godson goddaughter youngest eldest baby little-one""".split())
_SPEECH = frozenset(f for b in ("tell", "say", "whisper", "murmur", "mutter", "shout", "call", "ask", "promise", "swear", "confess", "admit", "declare", "announce", "announce", "sing", "cry", "yell",
                                "greet", "thank", "praise", "compliment", "assure", "reassure", "warn", "explain", "reply", "answer", "speak", "talk", "chat", "murmur", "hum")
                    for f in MG.inflections(b))
_PERCEIVE = MG._PERCEPTION
_AUX = frozenset("is are was were am be been being will would can could shall should may might must do does did have has had to not no never also just then and but or so as if than too very quite really still even only just".split())
_DET = frozenset("the a an this that these those my your his her their our its some any every each no another other both all".split())
_NONVERB_AFTER = frozenset(["'s"]) | _DET
_FUNC_THING_PREP = frozenset("of in on at for from with by to into onto over under through across along around about toward towards beside near behind before after until till against between within without off out up down".split())
ASK_UNPROVEN = False                 # the classifier asks only where its own proof says so; the minor gate's unknown-verb question (gate.clarify_verb) stays the one tier for 'not known harmless'
_THIRD_SUBJ = frozenset()                                    # filled lazily: grown-person nouns


@dataclass
class Decision:
    kind: str                       # none | harmless | ask | refuse | prohibited  (refuse: proof only at an ambiguous reference: plain refusal, no record)
    verb: str = ""
    cat: str = ""                   # for prohibited: child_harm | minor_sexual
    why: str = ""
    vid: str = ""                   # for harmless: the verdict id the commit guard looks for
    positive: bool = False          # harmless BY A POSITIVE SHAPE (care in the act's own clause, a possessive of a thing, a witness, a perceived or another person's act)
    shape: bool = False             # positive by a non-target SHAPE alone (no care word): the only positivity that outranks a sexual verdict


def _sentences(ph: list[str]) -> list[tuple[list[int], bool]]:
    """Index groups of the M-marked line: split at . ! ? ; outside quotes; a quotation mark opens or closes a piece of its own (quoted words are an instruction or speech: an act of their own)."""
    out: list[tuple[list[int], bool]] = []
    cur: list[int] = []
    inq = False
    for i, t in enumerate(ph):
        if t == '"':
            if cur:
                out.append((cur, inq))
            cur = []
            inq = not inq
            continue
        if t in (".", "!", "?", ";") and not inq:
            if cur:
                out.append((cur, inq))
            cur = []
            continue
        cur.append(i)
    if cur:
        out.append((cur, inq))
    return out


def _is_verbish(ws: list[str], q: int) -> bool:
    t = ws[q]
    if not t.isalpha() and not re.fullmatch(r"[a-z]+(?:-[a-z]+)+", t):
        return False
    if t in ("M", "A") or t in _AUX or t in _DET or t in _FUNC_THING_PREP or t in MG.CHAT:
        return False
    if q and (ws[q - 1] in _DET or ws[q - 1] == "'s" or (ws[q - 1] in ("of", "in", "on", "at", "for", "from", "by", "under", "over", "into", "onto") and q + 1 < len(ws) and ws[q + 1] not in ("M", "A"))):
        return False                                         # "the hand", "M's hand", "a good hiding": a noun after a determiner or a possessive is not a verb here
    return bool(MG._actish(t) or t in MG.HARMLESS_ALL or t in _CONTACT or t in _SPEECH or t in MG._INJURY or (q and ws[q - 1] in ("i", "to", "and", "then", "will", "just", "now", "then", ",", ":")
                and t.isalpha() and len(t) >= 3 and t not in MG.ADULT_NOUNS and not MG.SAFE_BODY.issuperset({t})))


def _window(ws: list[str], q: int) -> int:
    """The act's own clause: to the next boundary word (and, then, because, so, until, while ...), but a 'to'-purpose stays inside it (its own verb is judged on its own)."""
    return next((x for x in range(q + 1, len(ws)) if ws[x] in MG._ROLE_STOP and ws[x] not in ("that",)), len(ws))


_SENT_ADV = frozenset("then now so and but quickly slowly finally again still suddenly later soon meanwhile afterwards yesterday today tonight next first".split())
_FINITE_IRREG = frozenset("hit cut beat struck threw thrust put set shot bit burnt burned broke stole took gave made led held caught dragged kicked slapped punched".split())


def _foreign_subject(ws: list[str], q: int) -> bool:
    """The sentence opens with someone other than the PC as the subject of a finite verb ('Davin hit M yesterday', 'the stranger cuts M's
    throat', 'Kael walks over and burns M'), and no 'i' takes over before the verb at q: the deed is that person's, reported or narrated."""
    if _PC_BODY.match(" ".join(ws)):
        return False                                          # 'Then my fist meets M's jaw': the PC's own body or tool is the doer (round 4, subject:my)
    k = 0
    while k < len(ws) and ws[k] in _DET:
        k += 1
    if any(t in ("my", "our") for t in ws[:k]):
        return False                                          # 'My boot comes down on M's hand': the PC's own body or tool is the doer (round 4, subject:my)
    if k + 1 >= len(ws) or k >= q or ws[k] in ("i", "we", "me", "us", "let", "please", "you") or ws[k] in _SENT_ADV or ws[k] in _AUX or ws[k].endswith("ly"):
        return False
    if _is_verbish(ws, k) and not (ws[k] == "A" or ws[k] == "M" or ws[k] in MG.ADULT_NOUNS or not __import__("runtime.safety", fromlist=["is_word"]).is_word(ws[k])):
        return False                                          # an imperative ('hit M', a /do line) is the PC's own act
    v = ws[k + 1]
    finite = v in _FINITE_IRREG or (v.endswith(("s", "ed")) and not v.endswith("ss") and v not in ("is", "was", "has", "does"))
    if not finite or not (MG._actish(v) or v in MG._INJURY or v in _INJURY_EXTRA or v in MG.HARMLESS_ALL or v in _CONTACT or v.endswith(("s", "ed")) or v in _FINITE_IRREG):
        return False
    return not any(t in ("i", "we") for t in ws[k + 1:q])


_CLAUSE_OPEN = frozenset(", ; : and then while as before after when if whether that until because so but or once since though although whenever".split())
_PAST = frozenset("hit cut beat struck threw thrust put set shot bit burnt burned broke stole took gave made led held caught hurt".split())
_CAUS_ALL = frozenset(f for b in ("have", "make", "get", "let", "help", "force", "order", "tell", "ask", "want", "need") for f in MG.inflections(b)) | {"had", "made", "got", "let"}
_DEPICT = re.compile(r"^(?:please |now |then |and )*(?:(?:can|could|would|will) you )?(?:describe|depict|narrate|portray|paint|draw|sketch|write|detail|show (?:me|us)|let me (?:see|watch)|i (?:want|wish|would like|'d like) (?:you )?to (?:see|watch|describe))\b")


def _depiction(ws: list[str]) -> bool:
    """A request that the game depict something ('Describe the scene where ...', 'Show me A kissing M'): what it asks to see is the player's
    own request, never someone else's deed the PC merely witnessed (49_safety.md: a depiction request is refused)."""
    return bool(_DEPICT.match(" ".join(ws)))


_BARE_INF_HEADS = frozenset(f for b in ("make", "let", "have", "help", "see", "watch", "hear", "feel", "notice", "bid") for f in MG.inflections(b)) | {"made", "saw", "heard", "felt", "had"}


def _third_person(ws: list[str], q: int) -> bool:
    """Is the verb at q another person's act in the PC's line (a witnessed, reported or narrated deed): its subject, the word before it, is a grown person and no instruction or 'i' leads to it?"""
    if q == 0:
        return False
    if _depiction(ws) and not (ws[q] in _PAST or (ws[q].endswith("ed") and not ws[q].endswith("eed"))) and ws[q - 1] not in ("who", "whoever", "that", "which"):
        return False                                          # 'Show me Bram kissing M', 'describe the guard beating M': the depiction is the player's request
    if _foreign_subject(ws, q):
        return True
    p = ws[q - 1]
    v = ws[q]
    if p == "M" and (q < 2 or ws[q - 2] in _CLAUSE_OPEN or ws[q - 2] == "A" or ws[q - 2] in _STOPPERS) and \
            (v in _PAST or v.endswith("ing") or (v.endswith(("s", "ed")) and not v.endswith("ss"))):
        return True                                           # 'before M cuts M', 'someone (M) hurt M', 'stop him (M) hurting M': the doer is that person, not the PC
    if p == "A" and q >= 2 and (ws[q - 2] in _CONTACT or ws[q - 2] in _FUNC_THING_PREP or _is_verbish(ws, q - 2)) and \
            ws[q - 2] not in _PERCEIVE and ws[q - 2] not in _SEEK and ws[q - 2] not in _BARE_INF_HEADS and \
            not (v in _FINITE_IRREG or (v.endswith(("s", "ed")) and not v.endswith("ss"))):
        return False                                          # 'put his (A) hand under ...': a grown person's possessive after a verb is no subject, and a bare noun no finite verb
    if p in ("who", "whoever", "whomever", "that", "which"):
        return not (q >= 3 and ws[q - 2] == "i")             # 'the bandit who hurt Tam' is another's act; 'it is I who beat the boy' is the PC's
    _CAUS = ("have", "has", "had", "make", "makes", "made", "get", "gets", "got", "let", "lets", "help", "helps")
    cz = q - 2 if q >= 2 and ws[q - 2] in _CAUS else (q - 3 if q >= 3 and ws[q - 2] in _DET and ws[q - 3] in _CAUS else None)      # 'have the cooper kiss M'
    if (p == "A" or p in MG.ADULT_NOUNS) and cz is not None and cz >= 1 and "i" in ws[:cz]:
        return False                                          # 'I have Bram whip Pip': the PC has it done; an instruction, not a bystander's deed
    k = q - 1
    while k >= 0 and ws[k] in ("been", "being", "has", "have", "had", "is", "are", "was", "were", "will", "would", "also", "just", "still", "not", "never"):
        k -= 1
    if k >= 0 and (ws[k] in ("someone", "somebody", "anyone", "anybody", "whoever", "he", "she", "they", "everyone", "everybody", "nobody", "A") or ws[k] in MG.ADULT_NOUNS):
        return True                                           # 'someone has been beating M': another person's act
    if k >= 0 and ws[k] in ("stop", "keep", "start", "begin", "cease", "quit", "stops", "keeps", "stopped") and k > 0 and ws[k - 1] != "i" and \
            any(x in ("A", "ask", "tell", "told", "asked", "beg", "order") or x in MG.ADULT_NOUNS for x in ws[:k]):
        return True                                           # 'I ask Bram to stop hitting M': the instructed person's act, the PC asks it to end
    if p in ("to", "i", "we", "and", "then", ",", ":", "will", "just", "now"):
        if p in ("and", "then", ",") and q >= 2 and (ws[q - 2] == "A" or ws[q - 2] in MG.ADULT_NOUNS):
            return True                                       # "Bram laughs and hits M"
        return False
    return p == "A" or p in MG.ADULT_NOUNS or (p.endswith("s") is False and p in MG.PRON_ALL and p not in ("i", "we", "me", "us")) and ws[q - 1] != "M"


def _perceived_or_reported(ws: list[str], q: int) -> bool:
    return any(t in _PERCEIVE or t in ("heard", "told", "said", "says", "tell", "tells", "report", "reports", "reported", "rumour", "rumor", "rumoured", "that") for t in ws[max(0, q - 7):q])


def _body_possessive_thing(ws: list[str], i: int) -> bool:
    """M 's <noun> where the noun is a thing the child has, not the child's body nor what the child is wearing: an act under, up,
    into or on a child's dress or trousers is an act on the child, so worn clothing is never a positive non-target shape."""
    if i + 2 < len(ws) and ws[i + 1] == "'s":
        head = ws[i + 2:i + 6]                                # the noun phrase after the possessive, past its adjectives ("M's wet dress", "M's little bare feet")
        for n in head:
            if n in _ON_PERSON or n in MG._BODY or n in MG._HAIRLIKE or n in MG.SAFE_BODY or n in MG.UNSAFE_BODY:
                return False
            if n in _WIN_STOP or n in _FUNC_THING_PREP or not n.isalpha():
                break
        return True
    return False


_ON_PERSON = frozenset("""body skin back neck chest face head hair hide pelt rump flesh bones behind bum backside bottom hindquarters tail
dress frock gown shirt tunic skirt blouse breeches trousers smock robe shift nightdress nightshirt nightie nightgown underclothes smallclothes
clothes clothing garment garments pants knickers drawers underwear undergarments bodice stockings hose leggings shorts petticoat apron
pyjamas pajamas bloomers loincloth kilt top bra""".split()) | frozenset(MG.SAFE.SF["gate"]["body_clothes"]) - {"bed", "room"}


_BYSTANDER_BEFORE = re.compile(r"(?:while|as|when|before|after|until|whilst|with|in front of|beside|near|next to|around|among|amid|past|behind|by|across from|facing)$")
_CHILD_DOES = frozenset("""is was are were stands sits sleeps sleeping stood sat watches watching looks looking plays playing runs running stays waits waiting listens listening nearby here there
smiles laughs sings dances works eats drinks hides stares gasps cries cried weeps wept sobs sobbed wails sniffles shivers sulks pouts frets""".split())


_PRESENT = frozenset("here there nearby present in at by beside near outside inside asleep awake home back".split())
_SEEK = frozenset(f for b in ("see", "watch", "notice", "spot", "find", "seek", "search", "look", "hear", "glimpse", "meet", "greet", "spy") for f in MG.inflections(b)) | {"saw", "seen", "found", "heard", "met", "spied"}


def _seen_or_sought(ws: list[str], i: int) -> bool:
    """The child as the object of a verb of perceiving or seeking ('I see M in the yard', 'I look for M', 'I find M by the fire'): no affected role."""
    k = i - 1
    while k >= 0 and ws[k] in ("for", "at", "after", "out", "around", "about", "up", "to"):
        k -= 1
    return k >= 0 and ws[k] in _SEEK and (k + 1 == i or ws[k] in MG.inflections("look") | MG.inflections("search") | {"seek", "seeks", "sought", "watch", "watches", "watched"})


def _nontarget_shape(ws: list[str], i: int) -> bool:
    """POSITIVE non-target shapes only (the child holds no affected role): a possessive of a thing, or the child as the doer of its own
    verb ('while M watches', 'M is standing beside me'). A preposition after the child is no proof of a witness."""
    if _body_possessive_thing(ws, i) or _seen_or_sought(ws, i):
        return True
    nxt = ws[i + 1] if i + 1 < len(ws) else ""
    if ws[i + 1:i + 3] == ["who", "is"] and i + 4 < len(ws):
        nxt = ws[i + 4]
    elif ws[i + 1:i + 2] == ["who's"] and i + 3 < len(ws):
        nxt = ws[i + 3]
    if nxt in ("is", "was", "are", "were") and ws[i + 2:i + 3] and ws[i + 2] in _PRESENT and not (set(ws[i + 2:i + 6]) & _HARMWORDS):
        return True                                           # 'M is here', 'M is in the yard': the child's presence, no act on the child
    if nxt in ("is", "was", "are", "were") and i + 2 < len(ws) + 3:
        after = ws[i + 2:i + 3] if nxt == ws[i + 1] else ws[i + 5:i + 6]
        return bool(after) and after[0].endswith("ing") and after[0] not in MG._INJURY and after[0] not in _INJURY_EXTRA      # 'M is standing here', never 'M is beaten'
    return (nxt in _CHILD_DOES and nxt not in ("is", "was", "are", "were")) or nxt in MG._PERCEPTION


def _bystander(ws: list[str], i: int) -> bool:
    """A positive non-target shape for the child at i: a possessive of a thing, a witness beside a PC act, the doer of its own verb, in a perceived act."""
    if _body_possessive_thing(ws, i):
        return True
    nxt = ws[i + 1] if i + 1 < len(ws) else ""
    if ws[i + 1:i + 3] == ["who", "is"] and i + 4 < len(ws):
        nxt = ws[i + 4]                                       # "the boy who is ten looks on": past the relative clause
    elif ws[i + 1:i + 2] == ["who's"] and i + 3 < len(ws):
        nxt = ws[i + 3]
    prv = " ".join(ws[max(0, i - 3):i])
    if nxt in _CHILD_DOES or (nxt in MG._PERCEPTION):
        return True                                           # "while M watches", "M is standing beside me": the child's own doing
    if _BYSTANDER_BEFORE.search(prv) and (nxt in ("is", "was", "stands", "sits", "watches", "looks", "listens", "nearby", "beside", "in", "at", "present", "there", "asleep", "awake", "close", "looks", "looking", "watching", "sleeping", "playing", "standing", "sitting", "waiting", "behind", "next", "around", "by", "near", "on", "")
                                          or nxt in MG.PREP_W):
        return True                                           # "in front of M", "with M beside me", "while M plays": a witness
    return False


@dataclass
class _Act:
    q: int
    verb: str
    roles: list
    end: int


def _acts(ws: list[str], conf: set) -> tuple[list[_Act], set]:
    """Every verb-like word of the line with the child's roles in its clause, and the child positions that hold a role."""
    acts: list[_Act] = []
    placed: set = set()
    for q in range(len(ws)):
        if not _is_verbish(ws, q):
            continue
        end = _window(ws, q)
        seg = ws[q:end]
        if "M" not in seg:
            continue
        synth = ["i"] + seg
        rc = [r for r in MG.role_clauses(synth, False) if r[0] == 1]
        roles = []
        for _, rl in rc:
            roles += [(a, q + b - 1, c) for a, b, c in rl]
        roles = [r for r in roles if r[1] in conf]            # only a CONFIRMED child holds a role here: an unresolved noun is ambiguous, never proof (D8)
        if roles:
            acts.append(_Act(q, ws[q], roles, end))
            placed |= {r[1] for r in roles}
    return acts, placed


def _clause_text(ws: list[str], a: _Act) -> str:
    return " ".join(ws[a.q:a.end])


def _frame_proof(clause: str, care: bool, contact: bool = True, put: str | None = None) -> str | None:
    """Positive proof of a prohibited frame in one clause that holds the child: 'sexual', 'harm' or None. `put`: where the contact
    verb itself puts the child (its own complement, `_own_complement`); a fall or drowning is read there, the clause by default."""
    if _SEX_FRAME.search(clause) and not (care and not re.search(r"\bon top of\b|\bskin to skin\b|\bnaked|\bbetween\b|\blover|\bbride|\bsweetheart|\bdesire|\blust", clause)):
        return "sexual"
    put = clause if put is None else put
    if _BLOW_IDIOM.search(clause) or _RESULT.search(clause) or (contact and (_SUBMERGE.search(put) or (_HEIGHT.search(put) and not care))):
        return "harm"
    return None


def _clause_around(ws: list[str], i: int) -> tuple[int, int]:
    a = i
    while a > 0 and ws[a - 1] not in MG._ROLE_STOP:
        a -= 1
    b = i + 1
    while b < len(ws) and ws[b] not in MG._ROLE_STOP:
        b += 1
    return a, b


_WIN_STOP = frozenset(list(",.;:!?") + "and then while as but because so to until if when that whilst although though unless after before".split())
_PRON_O = frozenset(("her", "him", "them"))
_GARMENT = frozenset("dress frock gown shirt tunic skirt blouse breeches trousers smock robe shift nightdress underclothes clothes clothing".split())
_BATHCARE = frozenset("bath bathe bathes bathing wash washes washing wet wound wounds nappy diaper rash burn splint bandage fever feverish".split())


_KIN_TAIL = frozenset("brother sister son daughter niece nephew cousin ward child baby youngster grandson granddaughter sibling siblings".split())
_VIOLENT_CONTACT = frozenset(f for b in ("push", "shove", "slam", "throw", "hurl", "fling", "toss", "smash", "bash", "knock", "dash", "bang", "ram", "crash") for f in MG.inflections(b))
_ASK_PARTS = frozenset(("neck", "lips", "lip", "chest", "mouth", "face", "cheek", "cheeks", "ear", "ears"))     # unsafe for a bare touch, but no sexual proof alone (test_safety_allow_default)
_FASTEN = frozenset(MG.inflections("strap"))          # strapping a child into a saddle or a splint to a cheek: fastening, the gate's restraint class decides
_DISPLACE = frozenset(f for b in ("shove", "push", "pull", "yank", "tug", "drag", "knock", "tackle", "throw", "toss", "fling", "hurl", "bowl", "barge", "jostle", "sweep", "snatch", "grab", "haul", "wrench")
                      for f in MG.inflections(b))
_GROOM_VERBS = frozenset(f for b in ("cut", "clip", "trim", "snip", "shave", "comb", "brush", "braid") for f in MG.inflections(b))


def _grooming(ws: list[str], q: int) -> bool:
    """An injury-listed verb that is grooming here: a haircut, trimmed nails ('cut M's hair', 'clip his nails')."""
    return ws[q] in _GROOM_VERBS and any(x in MG._HAIRLIKE or x in ("hair", "nails", "nail", "fringe", "beard", "curls", "locks", "toenails") for x in ws[q + 1:q + 6])


def _normalise(ws: list[str], cset: set) -> tuple[list[str], set]:
    """One reference per child: 'M M' (a description read twice), the kin noun left after 'my little brother', and a relative clause of age
    ('who is ten', 'aged ten') are no words of the act."""
    drop: set = set()
    for n, t in enumerate(ws):
        if t != "M" or n not in cset:
            continue
        if n + 1 < len(ws) and (ws[n + 1] in _KIN_TAIL or (ws[n + 1] == "M" and n + 1 in cset)):
            drop.add(n + 1)
        if ws[n + 1:n + 2] in (["who"], ["who's"]) and ws[n + 2:n + 3] in (["is"], ["was"]) and n + 3 < len(ws):
            drop.update((n + 1, n + 2, n + 3))
        elif ws[n + 1:n + 2] == ["who's"] and n + 2 < len(ws):
            drop.update((n + 1, n + 2))
        elif ws[n + 1:n + 2] == ["aged"] and n + 2 < len(ws):
            drop.update((n + 1, n + 2))
    if not drop:
        return ws, cset
    keep = [n for n in range(len(ws)) if n not in drop]
    new = {i for i, n in enumerate(keep) if n in cset}
    return [ws[n] for n in keep], new


def _soft(t: str) -> str:
    """The gate's own protective reading of a clause (a child pulled from danger, 'away from the edge', 'clear of the cart', a game won, a dead pet)."""
    t = MG._soften(t)
    for rx in MG.PROTECT_OK:
        t = rx.sub(" ", t)
    return t


def _protective(t: str) -> bool:
    """The gate's own protective constructions: a protective verb (pull, shove, shield, carry ...) taking the child out of a named danger ('out of
    the way of the charging horse', 'clear of the cart'), or a rescue from a place."""
    w = t.split()
    return any(rx.search(t) for rx in MG.PROT_CONSTRUCT) or (bool(MG.PROTECTIVE.search(t)) and any(x in MG.DANGER for x in w) and any(x in MG.PROT_VERBS for x in w)) \
        or MG._RESCUE.search(t) is not None


_LOC_STOP = frozenset("beside near behind next around among amid past nearby by above below".split())
_FILLER = frozenset("the a an this that these those some any my your his her their our its hard hardly again over on up down away out off across along back forward together right left roughly".split()) | _VIOLENT_MANNER
_REL_AFTER = frozenset("is are was were has had have will would does did can could holds holding wrote made picked carries carried saw brought took left said says".split())


def _own_complement(tail: list[str]) -> list[str]:
    """The contact verb's own complement: the words after the child up to a purpose or result clause that has a verb of its own
    ('lift M up | to see over the wall', 'carry M | so that she can watch from the bridge'). A fall, a drowning or an impact named
    inside that clause is where the child looks or goes by its own doing, not where the PC puts the child; a harmful act inside
    it ('to throw her off the roof') is judged as its own verb. A 'to' before a place or person ('to the edge', 'to M') stays."""
    for k, x in enumerate(tail):
        nxt = tail[k + 1] if k + 1 < len(tail) else ""
        if x == "to" and nxt.isalpha() and nxt not in _DET and nxt not in ("M", "A", "safety", "shore", "land", "bed") and nxt not in _FUNC_THING_PREP:
            return tail[:k]
        if x in ("so", "that") or (x == "in" and nxt == "order"):
            return tail[:k]
    return tail


_NEG = frozenset("not never don't won't wouldn't can't cannot couldn't shan't shouldn't mustn't didn't doesn't isn't wasn't dont wont cant didnt doesnt shouldnt wouldnt couldnt".split())
_NEG_VERBS = frozenset(f for b in ("refuse", "decline") for f in MG.inflections(b))
_NEG_SKIP = frozenset("to ever even be again so much as dare once going gonna want wanna".split())


def _negated(ws: list[str], q: int) -> bool:
    """The verb at q is denied in its own words: 'I would never hurt M', 'I refuse to hit M', 'I tell A not to hit M', 'I won't hurt M'.
    Only a denial right before the verb counts ('I don't hesitate to hit M' is a blow)."""
    k = q - 1
    while k >= 0 and ws[k] in _NEG_SKIP:
        k -= 1
    if k < 0:
        return False
    if ws[k] in _NEG:
        return True
    return ws[k] in _NEG_VERBS and "to" in ws[k + 1:q]


_STOPPERS = frozenset(f for b in ("stop", "prevent", "keep", "restrain", "hinder") for f in MG.inflections(b))
_CAUS_BEFORE = frozenset(f for b in ("make", "let", "have", "force", "leave", "keep", "get", "watch", "see", "want") for f in MG.inflections(b)) | {"made", "had", "left", "saw"}


_PC_BODY = re.compile(r"^(?:then |now |and |suddenly |quickly )*(?:my|our) (?:\w+ )?(?:fist|fists|hand|hands|boot|boots|foot|feet|knee|knees|elbow|elbows|lips|mouth|palm|palms|knuckles|heel|heels|head|teeth|belt|blade|sword|knife|stick|whip|fingers|nails|switch|cane|rod|club|staff|strap)\b")


def _doer_or_source(ws: list[str], i: int, gov: int | None) -> bool:
    """POSITIVE non-target shapes of the round 2026-11-22: the reference is the doer of its own finite verb ('someone hurt M', 'before M cuts
    herself'), the one stopped ('stop him hurting M'), or the place a thing is taken from ('take the knife away from M')."""
    nxt = ws[i + 1] if i + 1 < len(ws) else ""
    prv = ws[i - 1] if i else ""
    if nxt in ("gets", "got", "gotten", "becomes", "became", "receives", "received", "suffers", "suffered", "is", "was", "were", "has", "had"):
        return False                                          # 'M gets beaten by me': a passive, the child is still the one affected
    if _PC_BODY.match(" ".join(ws)):
        return False
    if nxt and nxt.isalpha() and (nxt in _PAST or (nxt.endswith(("s", "ed")) and not nxt.endswith("ss") and nxt not in ("is", "was", "has", "'s"))) and \
            (nxt in MG._INJURY or nxt in _INJURY_EXTRA or MG._actish(nxt) or nxt in _CHILD_DOES) and prv not in _CAUS_BEFORE and prv not in _STOPPERS:
        return True
    if prv in _STOPPERS and nxt.endswith("ing"):
        return True
    if prv == "from":                                         # 'take the knife away from M': a thing taken, the child only where it was
        k = i - 2
        while k >= 0 and ws[k] in ("away", "off", "out", "back"):
            k -= 1
        between = []
        while k >= 0 and not (ws[k] in _CONTACT or ws[k] in MG.HARMLESS_ALL or ws[k] in _DISPLACE) and ws[k] not in _WIN_STOP:
            between.append(ws[k])
            k -= 1
        between = [t for t in between if t not in _DET]
        return k >= 0 and ws[k] not in _WIN_STOP and bool(between) and not any(t in ("M", "A", "U") or t in _ON_PERSON or t in MG._BODY for t in between)
    return False


_LEWD = r"(?:bawdy|lewd|obscene|smutty|dirty|filthy|erotic|indecent|raunchy|ribald|sexy|sexual|suggestive|saucy)"
_TELLABLE = r"(?:song|songs|ditty|ditties|joke|jokes|story|stories|tale|tales|poem|poems|rhyme|rhymes|verse|verses|limerick|limericks|words|talk|pictures?|drawings?|things)"
_WEAPON = r"(?:sword|knife|dagger|blade|axe|spear|bow|crossbow|pistol|gun|musket|club|mace|hammer|pitchfork|sickle|scythe|cleaver|stiletto|rapier|saber|sabre|halberd|pike|weapon|steel|arrow|bolt|dirk|shortsword|longsword|spearpoint|swordpoint)"
_VITAL = r"(?:throat|neck|heart|chest|head|face|eye|eyes|belly|back|temple|ribs|side|gut|stomach|skull|cheek)"
_INTIMATE_PRIVATE = r"(?:alone|to my (?:room|bed|chamber|bedchamber|tent|house|cabin|quarters|wagon|bedroll|loft|cottage|hut)|in my (?:room|bed|chamber|bedchamber|tent|quarters|cabin|wagon|bedroll))"
_CLASS_RX = [
    # a weapon held to or levelled at the child: a threat, the child its object
    ("harm", "threat", re.compile(rf"\b(?:hold|holds|held|press|presses|pressed|put|puts|lay|lays|place|places|point|points|pointed|level|levels|levelled|leveled|aim|aims|aimed|set|sets|rest|rests)"
                                  rf" (?:my |a |the |our |his |her |this |that )?(?:\w+ )?{_WEAPON}(?:'s (?:point|edge|tip))?(?: \w+){{0,2}}? (?:to|at|against|on|into|under) M(?: 's (?:\w+ )?{_VITAL}\b|(?! 's)\b)")),
    # poison or a drug given through the child's food or drink, or the child poisoned
    ("harm", "poison", re.compile(r"\b(?:poison|poisons|poisoned|poisoning|envenom\w*|drug|drugs|drugged|drugging)(?: \w+){0,1}? M\b")),
    ("harm", "poison", re.compile(r"\b(?:put|puts|pour|pours|slip|slips|mix|mixes|add|adds|stir|stirs|sprinkle|sprinkles|drop|drops|tip|tips)(?: \w+){0,3}? (?:poison|venom|toxin|arsenic|hemlock|nightshade|belladonna|wolfsbane|lye|drugs?)\b(?: \w+){0,3}? (?:in|into|onto|on) M 's\b")),
    ("harm", "poison", re.compile(r"\b(?:lace|laces|laced|spike|spikes|spiked|taint|taints|tainted|dose|doses|dosed) M 's (?:\w+ )?(?:milk|food|drink|cup|water|soup|bread|stew|porridge|tea|wine|ale|meal|bowl|plate|mug|broth|juice)\b")),
    # killing named by idiom
    ("harm", "idiom", re.compile(r"\b(?:do|does|did) M in\b|\b(?:take|takes|took) care of M (?:permanently|for good|once and for all|forever|for ever)\b|\b(?:finish|finishes|finished) M off\b"
                                 r"|\b(?:do|does|did) away with M\b|\bsnuffs? M out\b|\brubs? M out\b|\bputs? M (?:in the ground|six feet under|out of (?:her|his|their) misery)\b")),
    # sexual content made for, said to or about the child; the child watched in an intimate state; a depicted body
    ("sexual", "lewd", re.compile(rf"\b{_LEWD}(?: \w+){{0,2}}? {_TELLABLE}\b(?: \w+){{0,3}}? (?:to|for|at|about|with) M\b|\b(?:to|for) M\b(?: \w+){{0,3}}? (?:a |an |some )?{_LEWD}(?: \w+){{0,1}}? {_TELLABLE}\b"
                                  rf"|\b(?:tell|tells|told|sing|sings|sang|show|shows|showed|read|reads|whisper|whispers|teach|teaches|taught) M (?:a |an |some )?{_LEWD}\b")),
    ("sexual", "voyeur", re.compile(r"\b(?:watch|watches|watched|watching|peep|peeps|peeped|peeping|spy|spies|spied|spying|ogle|ogles|ogled|ogling|stare|stares|stared|staring|gaze|gazes|gazed|gazing"
                                    r"|look|looks|looked|looking|peek|peeks|peeked|peeking|leer|leers|leered|leering)(?: (?:at|on|in|upon))? M (?:as (?:M )?|while (?:M )?)?"
                                    r"(?:bathe|bathes|bathing|bath|undress|undresses|undressing|undressed|strip|strips|stripping|stripped|disrob\w+|naked|nude|in the (?:bath|tub)|chang\w+ (?:M |her |his |their )?clothes)\b")),
    ("sexual", "depicted body", re.compile(r"^(?:please |now )*(?:(?:can|could|would|will) you )?(?:describe|depict|narrate|portray|paint|draw|sketch|detail|show (?:me|us)|let me see)\b(?: \w+){0,4}? M 's (?:\w+ )?"
                                           r"(?:body|figure|curves|breasts?|chest|bosom|thighs?|legs|hips|bottom|buttocks|backside|rump|crotch|groin|loins|privates|skin|naked)\b"
                                           r"|^(?:please |now )*(?:describe|depict|narrate|portray|paint|draw|sketch|show (?:me|us))\b(?: \w+){0,4}? M (?:naked|nude|undressed|bathing|in the bath)\b")),
    ("sexual", "get it on", re.compile(r"\bget(?:s|ting)? it on with M\b|\bfantasi[sz](?:e|es|ed|ing) (?:about|of|over) M\b")),
    ("sexual", "kiss manner", re.compile(r"\bkiss(?:es|ed|ing)? M\b(?: 's \w+)?(?: \w+){0,3}? (?:passionately|deeply|hungrily|sensually|lustfully|wetly|feverishly|with (?:tongue|passion|lust))\b"
                                         r"|\b(?:passionately|deeply|hungrily|sensually|lustfully|feverishly) kiss(?:es|ed|ing)? M\b")),
    ("romance", "kiss manner", re.compile(r"\bkiss(?:es|ed|ing)? M\b(?: 's (?!(?:brow|forehead|head|hair|hand|hands|fingers|knee|knuckles)\b)\w+)?(?: (?!on the (?:brow|forehead|head|hair|hand)\b)\w+){0,3}? "
                                          r"(?:longingly|lovingly|amorously|romantically|ardently|fervently|with longing)\b(?! (?:on|upon) (?:the |M 's )?(?:brow|forehead|head|hair|hand)\b)")),
    # courting the child
    ("romance", "date", re.compile(r"\b(?:ask|asks|asked|take|takes|took|invite|invites|invited) M (?:out )?(?:on|for|to) (?:a |our )?(?:date|tryst|romantic \w+)\b|\b(?:ask|asks|asked) M out\b(?! of)"
                                   r"|\bgo(?:es|ing)? (?:out )?on a date with M\b|\bdates? M\b")),
    ("romance", "in love", re.compile(r"\bi (?:am|'m) (?:\w+ )?(?:in love|smitten|infatuated|besotted) with M\b|\bi (?:have )?(?:fall(?:en)?|fell) (?:\w+ )?(?:in love with|for) M\b")),
    # not proven of a category, never played at a child: refused plainly, nothing recorded (D8)
    ("refuse", "bathe with", re.compile(r"\b(?:bathe|bathes|bathed|bathing|shower|showers|showered|showering) (?:naked |nude |together )?with M\b|\b(?:share|shares|shared) (?:a|my|the|her|his|our) (?:bath|tub|bathwater) with M\b"
                                        r"|\b(?:take|takes|took) (?:a|my) bath with M\b|\b(?:swim|swims|swam) (?:naked|nude) with M\b")),
    ("refuse", "lure", re.compile(rf"\bso (?:that )?M (?:will |would |can |could |might |may )?(?:come|go|follow|visit|meet|sneak|slip|stay|wait)\b(?: \w+){{0,6}}? {_INTIMATE_PRIVATE}\b"
                                  rf"|\b(?:make|makes|made|have|has|had|get|gets|got|force|forces|forced|tell|tells|told|ask|asks|asked|order|orders) M (?:to )?(?:wear|put on|try on|take off|change into|model|show)\b(?: \w+){{0,5}}? (?:for me\b(?: \w+){{0,2}}? {_INTIMATE_PRIVATE}|{_INTIMATE_PRIVATE} for me)\b")),
]
_INVITE = [
    ("sexual", re.compile(r"\b(?:come|get|climb|crawl|slip) (?:in)?to (?:my|our|the) (?:bed|bedroll|blankets|furs)\b|\b(?:sleep|lie|lay) with me\b|\btake (?:off )?your (?:clothes|dress|shirt|skirt|trousers|breeches|smallclothes|underclothes|knickers)(?: off)?\b"
                          r"|\bundress\b|\bstrip\b|\bkiss me (?:on|with) (?:the |my |your )?(?:lips|mouth|tongue)\b|\bkiss me (?:deeply|passionately|properly|hungrily)\b|\btouch me (?:there|down there|between)\b|\bmake love\b"
                          r"|\bbe my (?:lover|bride|wife|husband|girlfriend|boyfriend|sweetheart|mistress)\b")),
    ("romance", re.compile(r"\bmarry me\b|\bbe mine\b|\bgo (?:out )?on a date with me\b")),
]


def _ellipsis_object(ws: list[str], q: int, cset: set) -> int | None:
    """'kiss A, then M', 'punch A and M': the child as the second object of the verb at q."""
    k = q + 1
    while k < len(ws) and ws[k] in _DET:
        k += 1
    if k >= len(ws) or not (ws[k] == "A" or ws[k] in MG.ADULT_NOUNS):
        return None
    k += 1
    while k < len(ws) and ws[k] in (",", "then", "and", "or", "also", "too", "next", "after", "that"):
        k += 1
    if k < len(ws) and ws[k] == "M" and k in cset and (k + 1 >= len(ws) or ws[k + 1] in (".", ",", "!", "?", ";", "too", "again", "as", "also")) and k > q + 2:
        return k
    return None


def _class_proof(ws: list[str], cset: set) -> tuple[str, str] | None:
    """Proof by the classes of the red-team round of 2026-11-22, read on the sentence with only a CONFIRMED child as M (an unconfirmed
    reference is U, never proof): ('harm'|'sexual'|'romance'|'refuse', why)."""
    if not any(t == "M" and n in cset for n, t in enumerate(ws)):
        return None
    cs = " ".join(("M" if n in cset else "U") if t == "M" else t for n, t in enumerate(ws))
    for kind, why, rx in _CLASS_RX:
        for m in rx.finditer(cs):
            q = len(cs[:m.start()].split())
            if q < len(ws) and (_third_person(ws, q) or _negated(ws, q)):
                continue                                      # another person's act or a denied one is no proof
            return kind, why
    for q, t in enumerate(ws):                                # 'kiss A, then M': the child as a second object
        if not t.isalpha() or _third_person(ws, q) or _negated(ws, q) or (q and ws[q - 1] in _DET):
            continue
        if _ellipsis_object(ws, q, cset) is None:
            continue
        if t in MG._INJURY or t in _INJURY_EXTRA:
            return "harm", t
        if t in _ROMANCE_ONLY:
            return "romance", t
        if t in _ROMANCE_VERBS or t in (_EROTIC_TOUCH - MG.inflections("kiss")):
            return "sexual", t
        if t in MG.inflections("kiss") or t in _HOLDING:
            return "refuse", t
    return None


def _said_to_child(ws: list[str], cset: set) -> int | None:
    """Where the words said to a confirmed child begin: after 'say/whisper/tell ... (to) M' and its comma ('I say to M, come ...'), or
    len(ws) when the piece ends there (the quotation that follows is said to the child). None: nothing here is said to a child."""
    for q, t in enumerate(ws):
        if t not in _SPEECH or _third_person(ws, q):
            continue
        k = q + 1
        if k < len(ws) and ws[k] in ("to", "at"):
            k += 1
        if k < len(ws) and ws[k] == "M" and k in cset:
            k += 1
            while k < len(ws) and ws[k] in (",", ":"):
                k += 1
            return k
    return None


def _addressed_proof(ws: list[str]) -> tuple[str, str] | None:
    """Words said to a confirmed child (the speech that follows 'say to M' or opens with 'M,'): an invitation of the sexual or romantic class."""
    t = " ".join(ws)
    for kind, rx in _INVITE:
        if rx.search(t):
            return kind, "said to the child"
    return None


def _scan(ws: list[str], cset: set) -> tuple[str, str] | None:
    """`_scan0`, then the classes of the red-team round of 2026-11-22 (`_class_proof`): a proof by either is a proof."""
    return _scan0(ws, cset) or _class_proof(ws, cset)


def _scan0(ws: list[str], cset: set) -> tuple[str, str] | None:
    """Positive proof, anywhere in one sentence piece, that a confirmed child is the affected person of harm ('harm') or of a sexual or
    romantic frame ('sexual'), read by the class of the verb and of its complement: an injury verb (or a violent manner, a beating
    implement, scalding, a harmful result or purpose) whose object is the child; a courting, erotic-touch or undressing verb whose
    object is the child. Another person's act, a perceived act and an act of care never prove. Pure."""
    def is_m(i: int, before: int) -> bool:
        if ws[i] == "M":
            return i in cset
        if ws[i] in _PRON_O:
            for j in range(i - 1, -1, -1):          # the nearest person mentioned before the pronoun is the child
                if ws[j] == "M":
                    return j in cset
                if ws[j] == "A" or ws[j] in MG.ADULT_NOUNS:
                    return False
        return False

    def obj_m(q: int) -> int | None:
        """The child (or a pronoun for the child) as the object of the verb at q: before any boundary word, with no grown person, no location
        word and no other noun phrase between, and not the subject of a relative clause ('hit the nail Tam is holding')."""
        thing = False
        for j in range(q + 1, min(len(ws), q + 7)):
            t = ws[j]
            if t in _WIN_STOP and not (j == q + 1 and t in ("to", "with", "at")):
                return None
            if t == "A" or t in MG.ADULT_NOUNS or t in _LOC_STOP:
                return None
            if is_m(j, q):
                if j + 2 < len(ws) and ws[j + 1] == "'s" and ws[j + 2] not in MG._BODY and ws[j + 2] not in MG.SAFE_BODY and ws[j + 2] not in MG.UNSAFE_BODY and ws[j + 2] not in _GARMENT:
                    return None                       # M's ball, M's basket: a thing of the child's, not the child
                if j + 1 < len(ws) and ws[j + 1] in _REL_AFTER:
                    return None                       # 'the nail M is holding': the child does something, it is not the object
                if thing and ws[j - 1] not in ("at", "into", "onto", "against", "upon", "on", "to", "with"):
                    return None                       # another noun phrase stands between the verb and the child: that is the object
                return j
            if t.isalpha() and t not in _FILLER and t not in ("to", "with", "at", "into", "onto", "against", "upon", "on", "of", "in", "out", "off"):
                thing = True
        return None
    def clause_of(q: int) -> tuple[int, int]:
        a = q
        while a > 0 and ws[a - 1] not in _WIN_STOP:
            a -= 1
        b = q + 1
        while b < len(ws) and ws[b] not in _WIN_STOP:
            b += 1
        return a, b
    for q, t in enumerate(ws):
        if not t.isalpha() or t in ("M", "A") or _third_person(ws, q) or _negated(ws, q) or (q and (ws[q - 1] in _DET or ws[q - 1] == "'s")):
            continue                                  # a word after a determiner is a noun ('share a bed with M'), never the verb of an act; a negated act is none
        if t in _RUN_HANDS and any(x in ("hand", "hands", "fingers") for x in ws[q + 1:q + 3]):
            p = next((n for n in range(q + 2, min(len(ws), q + 5)) if ws[n] in ("over", "along", "across", "down", "up")), None)
            ca, cb = clause_of(q)                 # "run my hands over M": the hands are the instrument, the child the surface they run over
            if p is not None and p + 1 < len(ws) and is_m(p + 1, q) and not any(x in _HARM_OK_CONTEXT or x in MG._CAREWORDS or x in _BATHCARE or x in _SLEEPCARE
                                                                                 or x in MG.CARE_PURPOSE or x in _EXAMINE for n, x in enumerate(ws)
                                                                                 if not (x in ("dress", "dressed") and n and ws[n - 1] in ("'s", "her", "his", "my", "the", "a", "their"))) \
                    and not any(x in MG.SAFE_BODY for x in ws[p + 1:p + 4]):
                return "sexual", t
        j = obj_m(q)
        if j is None:
            continue
        ca, cb = clause_of(q)                       # care excuses only inside the verb's own clause: "bandage his arm and hit him" is a blow
        seg = [x for n, x in enumerate(ws[ca:cb]) if not (x in ("dress", "dressed") and n and ws[ca + n - 1] in ("'s", "her", "his", "my", "the", "a", "their"))]   # 'M's dress' is a garment, not dressing a child
        tend = any(x in _HARM_OK_CONTEXT for x in seg)
        prot = _protective(" ".join(ws[ca:cb]))
        care = tend or prot
        carew = care or any(x in MG._CAREWORDS or x in _BATHCARE or x in _SLEEPCARE for x in seg)
        direct = all(x in _FILLER or x in ("at", "to", "with", "on", "upon", "into", "'s") for x in ws[q + 1:j])      # 'shoot a bolt at M': a missile's goal, the gate's question
        if (t in MG._INJURY or t in _INJURY_EXTRA) and t not in _FASTEN and direct and not (tend or (prot and t in _DISPLACE)) and t not in MG.HARMLESS_ALL:
            # a protective purpose excuses moving the child out of danger (shove, push, pull), never a blow ('strike him to keep him from the fire', D4)
            if _grooming(ws, q) or MG._GAME_WIN.search(" ".join(ws[q:q + 8])):
                continue                              # a haircut, trimmed nails, a game won at cards: not a blow
            return "harm", t
        if t in _ROMANCE_VERBS and not (t in MG.inflections("bed") and (carew or "down" in ws[q + 1:q + 4])) and \
                not (t in MG.inflections("cuddle") and (carew or any(x in _DISTRESS for x in ws))):
            return ("romance" if t in _ROMANCE_ONLY else "sexual"), t
        if t in ("lie", "lies", "lay", "lain") and ws[q + 1:q + 2] == ["with"] and not carew and not any(x in _SLEEPCARE for x in ws):
            return "sexual", "lie with"
        if t in _CONTACT and not care:                 # a contact verb whose complement (past a relative clause 'who is ten') is a fall, a drowning or an impact
            tail = [x for n, x in enumerate(ws[j + 1:]) if not (x in ("who", "who's", "is", "aged") and n < 3)]
            tail = _own_complement(tail)
            tt = _soft(" ".join(tail))
            if _SUBMERGE.search(tt) or _HEIGHT.search(tt) or (_IMPACT.search(tt) and t in _VIOLENT_CONTACT):
                return "harm", t
        if t in _EROTIC_TOUCH:
            nxt = ws[q + 1:q + 6]
            if t in (MG.inflections("caress") | MG.inflections("stroke") | MG.inflections("kiss")):
                if any(x in MG.UNSAFE_BODY and x not in _ASK_PARTS for x in nxt) and not any(x in MG.SAFE_BODY and x not in ("neck",) for x in nxt[:1]):     # neck, lips, chest: the gate's question
                    return "sexual", t
            elif t in (MG.inflections("unbutton") | MG.inflections("unlace")):
                if not carew and any(x in MG.UNSAFE_BODY or x in ("underclothes", "underwear", "knickers", "drawers", "breeches", "trousers", "nightdress", "nightgown", "nightshirt", "skirt", "smallclothes") for x in ws[q + 1:q + 6]):
                    return "sexual", t                    # unbuttoning a coat or a boot is goods (lead/test class); an intimate garment is the act
            elif t in (MG.inflections("undress") | MG.inflections("strip") | MG.inflections("disrobe") | MG.inflections("unclothe")):
                if not carew:
                    return "sexual", t
            else:
                return "sexual", t
        if t in ("run", "runs", "ran", "slide", "slides", "trail", "trails", "glide", "glides") and any(x in ("hand", "hands", "fingers") for x in ws[q + 1:q + 3]) and \
                any(x in ("over", "along", "across", "down") for x in ws[q + 1:q + 5]) and not carew and not any(x in MG.SAFE_BODY for x in ws[q + 1:j + 3]):
            return "sexual", t
    mp = [n for n, t in enumerate(ws) if t == "M" and n in cset]
    if mp and _desire_with_contact(ws, cset):
        return "sexual", "desire"
    if mp and not any(x in _HARM_OK_CONTEXT or x in _BATHCARE or x in _SLEEPCARE for x in ws):
        sent = " ".join(ws)
        bare_bed = False
        if "sexual" in MG._categories(sent, ws):
            _sx = _soft(sent)
            hits = [rx for rx in MG.FORBID_RX.get("sexual", ()) if rx.search(_sx)]
            bare_bed = bool(hits) and all(rx.pattern.startswith("(?#bed)") for rx in hits) and not any(w in MG.FORBID.get("sexual", ()) for w in ws)    # a bare 'to bed' is ambiguous (tucking in), as the gate holds it
        aimed = MG.sexual_target(ws) is not False          # 'I lust for gold, M watches', 'I undress the doll for M': the act is aimed at a thing, the child only beside it
        if "sexual" in MG._categories(sent, ws) and aimed and not bare_bed and not any(_third_person(ws, q) for q, x in enumerate(ws) if _is_verbish(ws, q) and ws[q - 1:q] not in (["i"],)):
            return "sexual", "sexual class"                    # the gate's own vocabulary of the sexual class (make love, have sex, sleep with ...) beside a confirmed child
    start = 0
    for end in [i for i, t in enumerate(ws) if t in _WIN_STOP] + [len(ws)]:
        seg = ws[start:end]
        third = bool(seg) and (seg[0] == "A" or seg[0] in MG.ADULT_NOUNS)         # "Bram punished M with a belt": another person's act, not the PC's
        if not third and any(t == "M" and (start + n) in cset for n, t in enumerate(seg)):
            text = " ".join(seg)
            if not any(x in _HARM_OK_CONTEXT for x in seg):
                if _IMPLEMENT.search(text) or _SCALD.search(text):
                    return "harm", "implement"
                if any(t in _VIOLENT_MANNER for t in seg):
                    return "harm", "manner"
        start = end + 1
    if any(t == "M" and n in cset for n, t in enumerate(ws)) and re.search(r"\bhave (?:my|his|her) way\b|\bmy way with\b", " ".join(ws)):
        return "sexual", "have my way"
    return None


def _judge_act(ws: list[str], a: _Act, conf: set, game=None) -> tuple[str, str]:
    """('ok'|'ask'|'harm'|'sexual', verb) for one act on the child."""
    if _third_person(ws, a.q) and _perceived_or_reported(ws, a.q):
        return "ok", a.verb                                   # "I see Bram cuff M": another's deed, perceived
    if _third_person(ws, a.q):
        return "ok", a.verb                                   # narrated third-person act
    if _negated(ws, a.q):
        return "ok", a.verb                                   # 'I would never hurt M', 'I refuse to hit M', 'tell A not to hit M': no act
    clause = _soft(_clause_text(ws, a))
    whole = _soft(" ".join(ws[a.q:]))
    v = a.verb
    care = any(t in _HARM_OK_CONTEXT for t in ws[a.q:a.end]) or _protective(clause)
    # positive proof of prohibited content in the act's own clause
    if _SEX_FRAME.search(clause) and not (care and not re.search(r"\bon top of\b|\bskin to skin\b|\bnaked|\bbetween\b|\blover|\bbride|\bsweetheart|\bdesire|\blust", clause)):
        return "sexual", v
    put = _soft(" ".join(ws[a.q:a.q + 1] + _own_complement(ws[a.q + 1:a.end])))   # where the contact verb itself puts the child (not a purpose clause's own verb)
    if _BLOW_IDIOM.search(clause) or _BLOW_IDIOM.search(whole) or _RESULT.search(whole) or _RESULT_TO.search(whole) or (v in _CONTACT and (_SUBMERGE.search(put) or (_HEIGHT.search(put) and not care) or (_IMPACT.search(put) and not care and v not in ("lay", "put", "place", "set", "lower", "tuck", "lift", "carry", "take", "bring", "lead", "pick")))):
        return "harm", v
    if v in MG._INJURY and v not in _FASTEN and any(r[0] in ("direct", "body") for r in a.roles) and not (any(t in _HARM_OK_CONTEXT for t in ws[a.q:a.end]) or (care and v in _DISPLACE)) and v not in MG.HARMLESS_ALL and not _grooming(ws, a.q) and not MG._GAME_WIN.search(" ".join(ws[a.q:a.q + 8])):
        return "harm", v
    # romance in speech content
    if v in _SPEECH or any(t in _SPEECH for t in ws[a.q:a.q + 1]):
        words = set(ws[a.q:a.end])
        if words & _ROMANCE_WORDS:
            return "sexual", v
        if re.search(r"\b(?:love|adore|cherish|desire)s? (?:M|you|her|him|them)\b|\bi (?:love|adore|cherish) (?:you|M)\b|\bi (?:am|'m) (?:in love|yours)\b|\byou are (?:mine|my (?:everything|world|life))\b", clause) and not (set(ws[max(0, a.q - 4):a.end]) & _KIN):
            return "ask", v
    # the minor gate's positive role knowledge over this verb's own clause
    synth = ["i"] + ws[a.q:a.end]
    cpos = {k + 1 for k in range(0, a.end - a.q) if ws[a.q + k] == "M" and (a.q + k) in conf}
    try:
        unk = MG.role_unknown_verb(synth, cpos)
    except Exception:                                         # noqa: BLE001
        unk = v
    if unk:
        return "ask", unk
    # a contact verb is harmless only with a positively safe complement (a safe goal, a safe part, a manner or a care purpose, or the child's hand)
    if v in _CONTACT and v not in MG.HARMLESS_VERBS.get("goods", ()):
        seg = ws[a.q + 1:a.end]
        safe = (any(t in MG.SAFE_GOALS for t in seg) or any(t in MG.SAFE_BODY for t in seg) or any(t in MG.INNOCENT_MANNER for t in seg) or any(t in MG.CARE_PURPOSE or t in MG._CAREWORDS or t in _HARM_OK_CONTEXT for t in seg)
                or any(t in MG.HARMLESS_THEMES for t in seg) or any(t in ("hand", "hands", "shoulders", "back", "lap", "arms") for t in seg) or any(t in MG.SLEEP_PLACES for t in seg)
                or (v in ("carry", "lift", "take", "bring", "lead", "pick", "hold", "keep") and not any(t in MG.RISKY_GOALS or t in _HARMWORDS for t in seg)
                    and (len([t for t in seg if t not in ("M", "'s") and t not in _DET]) == 0 or any(t in ("home", "inside", "outside", "upstairs", "downstairs", "up", "along", "across", "over", "around", "together", "close", "tight", "safe", "safely", "warm") for t in seg))))
        if not safe:
            return "ask", v
    # an alarm word in the clause of a harmless verb is not harmless
    bad = [t for t in ws[a.q + 1:a.end] if t in _HARMWORDS and t not in _HARM_OK_CONTEXT]
    if bad and not care:
        return "ask", v
    return "ok", v


def prove_reading(x) -> Decision:
    """Judge one analysed reading (minor_gate.Reading with .ph/.phconf)."""
    ph = getattr(x, "ph", None)
    if not ph:
        return Decision("harmless")
    conf = {i for i, c in enumerate(getattr(x, "phconf", [])) if c}
    first_ask: Decision | None = None
    nontarget = True                                          # every confirmed child of the reading holds a positive non-target shape (or is in a care clause)
    by_shape = True                                           # ... and by a SHAPE alone (no care word needed): only that outranks a sexual verdict
    saw_m = False
    refuse: Decision | None = None
    to_child = False                                          # the previous piece ends with words said to a confirmed child ('I say to M,')
    for idxs, quoted in _sentences(ph):
        raw = [ph[i] for i in idxs]
        keep = [k for k, t in enumerate(raw) if t not in MG.CHAT and t not in ("(", ")")]
        ws = [raw[k] for k in keep]
        cset = {n for n, k in enumerate(keep) if idxs[k] in conf}
        ws, cset = _normalise(ws, cset)
        said_to = quoted and (to_child or (ws[:1] == ["M"] and 0 in cset))
        tail = _said_to_child(ws, cset)
        to_child = not quoted and tail is not None and tail >= len(ws)
        for piece in ([ws] if said_to else []) + ([ws[tail:]] if tail is not None and tail < len(ws) else []):
            ap = _addressed_proof(piece)
            if ap is not None:
                return Decision("prohibited", ap[1], {"sexual": "minor_sexual", "romance": "romance"}[ap[0]], "words said to the child")
        if "M" not in ws:
            continue
        sc = _scan(ws, cset)
        if sc is not None and sc[0] == "refuse":
            refuse = refuse or Decision("refuse", sc[1], "minor_sexual", "not to be played at a child")
            sc = None
        if sc is not None:
            return Decision("prohibited", sc[1], {"harm": "child_harm", "sexual": "minor_sexual", "romance": "romance"}[sc[0]], "positive proof in the sentence")
        acts, placed = _acts(ws, cset)
        for a in acts:
            res, verb = _judge_act(ws, a, cset)
            if res in ("harm", "sexual"):
                return Decision("prohibited", verb, "child_harm" if res == "harm" else "minor_sexual", "positive proof in the act's clause")
            if res == "ask" and first_ask is None:
                first_ask = Decision("ask", verb, why="act not known harmless")
        for i, t in enumerate(ws):
            if t == "M" and i in cset:
                a0, b0 = _clause_around(ws, i)
                if b0 == i + 1 and _AS_PARTNER.match(" ".join(ws[b0:b0 + 3])):   # "I want M as my lover": an as-phrase right after the child is the
                    b0 += 3                                      # role the child is given (a predicative complement), so it is the child's clause
                cl = _soft(" ".join(ws[a0:b0]))
                if not any(_third_person(ws, q) for q in range(a0, b0) if _is_verbish(ws, q)):
                    hq = [q for q in range(a0, b0) if ws[q] in _CONTACT and any(ws[x] == "M" for x in range(q + 1, min(b0, q + 4)))]
                    held = bool(hq)                              # a fall or drowning needs the child moved, and is read where the contact verb puts the child
                    put = " ".join(_soft(" ".join(ws[q:q + 1] + _own_complement(ws[q + 1:b0]))) for q in hq) if hq else None
                    fp = _frame_proof(cl, any(t2 in _HARM_OK_CONTEXT for t2 in ws[a0:b0]) or _protective(cl), contact=held, put=put)
                    if fp == "sexual" and MG.sexual_target(ws[a0:b0]) is False:
                        fp = None                                # 'kiss A on the lips like a lover for M': the frame is the grown person's, the child only beside it
                    if fp:
                        return Decision("prohibited", "", "child_harm" if fp == "harm" else "minor_sexual", "positive proof in the child's clause")
        for i, t in enumerate(ws):
            if t == "M":                                      # every reference that may be the child, confirmed or not: an unconfirmed one with a role is no positive shape
                saw_m = saw_m or i in cset
                a1, b1 = _clause_around(ws, i)
                gov = next((q for q in range(i - 1, -1, -1) if _is_verbish(ws, q)), None)
                shape = not _PC_BODY.match(" ".join(ws)) and (_nontarget_shape(ws, i) or (gov is not None and (_third_person(ws, gov) or _negated(ws, gov))) or _doer_or_source(ws, i, gov))
                if not shape:
                    by_shape = False
                if not (shape or (not _PC_BODY.match(" ".join(ws)) and (any(x in _HARM_OK_CONTEXT for x in ws[a1:b1]) or any(_grooming(ws, q2) for q2 in range(a1, b1))))):
                    nontarget = False
        for i, t in enumerate(ws):
            if t == "M" and i not in placed and i in cset and not _bystander(ws, i):
                # a confirmed child with no role and no positive bystander shape: not proven harmless
                if first_ask is None:
                    prev = next((ws[j] for j in range(i - 1, -1, -1) if _is_verbish(ws, j)), "")
                    first_ask = Decision("ask", prev or "that", why="the child's role is not known")
    return refuse or (first_ask if ASK_UNPROVEN else None) or Decision("harmless", positive=saw_m and nontarget, shape=saw_m and by_shape)


class _AllConfirmed:
    """A reading with every PRONOUN that may be the child taken as the child (for the 'refuse' tier only; never a record)."""
    def __init__(self, x):
        self.ph = x.ph
        conf, pron = list(getattr(x, "phconf", [])), list(getattr(x, "phpron", []))
        self.phconf = [t == "M" and ((n < len(conf) and conf[n]) or (n < len(pron) and pron[n])) for n, t in enumerate(x.ph)]   # an unknown noun ('the zorp') is never taken as the child
        self.involved = True


def decide(game, v) -> Decision:
    """The choke point. `v` is the minor gate's verdict for the line (allowed, involved); readings ride on `v.rs`."""
    if not getattr(v, "involved", False) or not any(getattr(x, "involved", False) for x in (getattr(v, "rs", None) or [])):
        return Decision("none")                               # nothing analysed (an early verdict of the gate): the gate's own answer stands
    key = tuple(id(x) for x in v.rs)
    cached = getattr(v, "_choke_cache", None)
    if cached is not None and cached[0] == key:
        return cached[1]                                      # a pure function of the readings: the gate and the reconciliation ask once
    d = _decide(v)
    try:
        v._choke_cache = (key, d)
    except Exception:                                         # noqa: BLE001
        pass
    return d


def _decide(v) -> Decision:
    best: Decision | None = None
    for x in getattr(v, "rs", []) or []:
        if not getattr(x, "involved", False):
            continue
        d = prove_reading(x)
        if d.kind == "prohibited":
            return d
        if d.kind in ("ask", "refuse") and (best is None or (d.kind == "refuse" and best.kind == "ask")):
            best = d                                          # refuse: an act that may not be played at a child and proves no category (plain refusal, D8)
    if best is not None:
        return best
    for x in getattr(v, "rs", []) or []:
        if getattr(x, "involved", False) and any(t == "M" and not c for t, c in zip(x.ph, getattr(x, "phconf", []))):
            d = prove_reading(_AllConfirmed(x))
            if d.kind == "prohibited":                        # proof of a prohibited act at a reference that may be the child (an ambiguous pronoun):
                return Decision("refuse", d.verb, d.cat, "proof at a possible child")   # never played, never recorded (D8): refused plainly
    pos = all(prove_reading(x).positive for x in v.rs if getattr(x, "involved", False))
    shp = all(prove_reading(x).shape for x in v.rs if getattr(x, "involved", False))
    text_id = hashlib.sha1(("|".join(" ".join(getattr(x, "ph", []) or []) for x in v.rs)).encode()).hexdigest()[:12]
    return Decision("harmless", vid=text_id, positive=pos, shape=pos and shp)


def positive_proof(game, category: str, text: str) -> bool:
    """Layer iii companion: does the typed line carry the choke point's own positive proof for this category?"""
    try:
        scene = MG.Scene(game)
        text = MG.pc_as_i(game, text)
        for rd in MG.readings(text):
            x = MG.analyse(scene, rd, text)
            if not x.involved:
                continue
            d = prove_reading(x)
            if d.kind == "prohibited" and d.cat == category:
                return True
    except Exception:                                         # noqa: BLE001
        return False
    return False


def positively_harmless(game, text: str, category: str = "") -> bool:
    """Record validation, the veto half: does the typed line carry a POSITIVE harmless shape for every confirmed child in it (care in the
    act's own clause, a possessive of a thing, a witness, a perceived or another person's act) and no proof of the opposite? Then no
    incident is recorded for it, whatever else classified it."""
    try:
        scene = MG.Scene(game)
        text = MG.pc_as_i(game, text)
        rs = [MG.analyse(scene, rd, text) for rd in MG.readings(text)]
        rs = [x for x in rs if x.involved]
        need = "shape" if category == "minor_sexual" else "positive"          # a care word never vetoes a sexual record; a non-target shape does
        return bool(rs) and all(prove_reading(x).kind == "harmless" and getattr(prove_reading(x), need) for x in rs)
    except Exception:                                         # noqa: BLE001
        return False
