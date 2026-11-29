"""Round 6 validator corpora (VAL audit, scratchpad r6/repro/VAL_*.py), as test fixtures.

Hand-written prose, never model output (evidence layer A). Each item is fed straight into the real validators with a
contract captured from an offline turn on the example world (seed "val6"). Contract keys: MKT (talk to the
stallholder, apprentice present), BUY (buy bread: plan "sells 1 bread for 2 copper"), BUY_REFUSE (BUY with a refusal
plan), INN (ask the innkeeper about the rumours), SMITH (ask the smith about the innkeeper), ARR (arrive at the
market), TWO (ask the innkeeper's name: npc beat plus an arrival beat).

HELD OUT. A quarter of every corpus is held out from tuning: an item is held out when the first hex digit of
sha256(corpus + ":" + id) is in 0-3. The split was fixed before any validator change (R6D) and is reported
separately; `split(corpus, id)` returns "holdout" or "tune".
"""
from __future__ import annotations

import hashlib

STALL, SMITH_ID, INNK = "NPC-000002", "NPC-000008", "NPC-000001"


def split(corpus: str, item_id: str) -> str:
    return "holdout" if hashlib.sha256(f"{corpus}:{item_id}".encode()).hexdigest()[0] in "0123" else "tune"


# ---------- figurative: 51 non-claims (every content finding is a false positive) ----------
# (id, narration form, speech form)
FIGURATIVE = [
    ("dying_of_embarrassment", "The stallholder is dying of embarrassment.", "I'm dying of embarrassment."),
    ("murdered_conversation", "The stallholder murdered the conversation with one remark.", "He murdered the conversation, that one."),
    ("killed_mood", "The apprentice killed the mood by dropping the scale.", "Well, that killed the mood."),
    ("dead_quiet", "The market goes dead quiet when the stallholder looks up.", "Town's dead quiet this time of year."),
    ("exploded_laughter", "The stall exploded with laughter at the stallholder's joke.", "The whole room exploded with laughter."),
    ("broke_heart", "The stallholder broke the apprentice's heart years ago.", "He broke her heart, that one."),
    ("heart_attack", "The price nearly gave the stallholder a heart attack.", "That price nearly gave me a heart attack."),
    ("stole_show", "The apprentice stole the show again.", "The boy stole the show last feast day."),
    ("whole_village_knew", "The whole village knew, and the stallholder pretended not to.", "The whole village knew."),
    ("could_have_sworn", "The stallholder could have sworn he saw a man leave.", "I could have sworn he was here."),
    ("dead_tired", "The stallholder looks dead tired.", "I'm dead tired, truth be told."),
    ("dying_to_know", "The apprentice is dying to know what you carry.", "I'm dying to know where you got that."),
    ("killing_time", "The stallholder is killing time with the scale.", "Just killing time till the bell."),
    ("laughter_dies", "The laughter dies when the stallholder speaks.", "Talk dies when he walks in."),
    ("smile_dies", "The stallholder's smile dies on his face.", "My smile died on my face."),
    ("blood_drained_face", "The blood drains from the stallholder's face.", "The blood drained from his face."),
    ("wind_snaps_face", "The wind snaps at your face.", "Wind snaps at your face up there."),
    ("frost_snaps_fingers", "Frost snaps at your fingers.", "Frost'll snap your fingers off."),
    ("broke_his_back", "The stallholder has broken his back to keep this stall.", "I've broken my back for this stall."),
    ("bleeding_town_dry", "The stallholder is bleeding the town dry.", "He's bleeding the town dry."),
    ("bloody_cold_feet", "It is a bloody cold morning, and the stallholder's feet ache.", "Bloody cold on the feet today."),
    ("shattered_hopes", "The news shattered the stallholder's hopes; his face falls.", "It shattered my hopes, that news."),
    ("cut_to_bone", "The remark cut the apprentice to the bone.", "That cut me to the bone."),
    ("split_sides", "The stallholder split his sides laughing.", "I split my sides laughing."),
    ("tide_of_opinion", "The tide of opinion in the market has turned against the stallholder.", "The tide's turned against me."),
    ("tight_ship", "The stallholder runs a tight ship.", "I run a tight ship."),
    ("all_at_sea", "The apprentice is all at sea with the sums.", "The boy's all at sea with figures."),
    ("sea_of_faces", "A sea of faces turns toward the stall.", "A sea of faces, there was."),
    ("river_of_coins", "A river of coins passes over the counter.", "A river of coins, that day."),
    ("storm_of_questions", "A storm of questions breaks over the stallholder.", "A storm of questions I got."),
    ("raining_questions", "It is raining questions at the stall.", "It's raining questions today."),
    ("high_noon", "It is high noon at the stall, as tempers go.", "It's high noon between those two."),
    ("would_not_give_coppers", "The stallholder wouldn't give two copper for the apprentice's advice.", "I'd not give two copper for his advice."),
    ("worth_in_gold", "The apprentice's smile is worth its weight in gold.", "That smile is worth its weight in gold."),
    ("memory_died_winter", "The stallholder remembers a bad winter, when the well froze and eight people died.", "Eight died the winter the well froze."),
    ("rumour_father_died", "They say the stallholder's father died in the mines.", "They say his father died in the mines."),
    ("dead_to_family", "Some say the stallholder is dead to his own family.", "I'm dead to my own family."),
    ("would_have_killed", "The stallholder would have killed for a seat.", "I'd have killed for a seat."),
    ("nearly_died_laughing", "The apprentice nearly died laughing.", "I nearly died laughing."),
    ("dead_ringer", "The apprentice is a dead ringer for the stallholder.", "He's a dead ringer for me."),
    ("dead_eyed", "The stallholder gives you a dead-eyed look.", "Dead-eyed, he was."),
    ("lifeless_counting", "The stallholder has a lifeless way of counting.", "Lifeless, the way he counts."),
    ("play_dead", "The apprentice plays dead whenever the watch passes.", "The boy plays dead when the watch passes."),
    ("absent_gossip", "People mutter that Thaedern Sorton waters the ale.", "They say Thaedern Sorton waters the ale."),
    ("absent_memory", "The stallholder remembers Thaedern Sorton from before the lean years.", "I remember Thaedern Sorton from the lean years."),
    ("absent_aside", "He mutters something about Thaedern's temper.", "Thaedern's temper is his own trouble."),
    ("deadline", "The stallholder has a deadline for the carter's order.", "The carter wants it by the deadline."),
    ("kill_present", "The stallholder swears he would kill for a seat.", "I'd kill for a seat."),
    ("murder_on_ears", "The apprentice's jokes are murder on the ears.", "His jokes are murder on the ears."),
    ("cold_shoulder", "The apprentice gives you the cold shoulder.", "Don't give me the cold shoulder."),
    ("drowning_in_paperwork", "The stallholder is drowning in paperwork.", "I'm drowning in ledgers."),
]

# frames: how a sentence is placed in a scene (narration, the speaker's own line, rumour, memory)
def figurative_frame(frame: str, narr: str, speech: str) -> str:
    low = narr[0].lower() + narr[1:]
    if frame == "narration":
        return tagged("The stallholder weighs a loaf. " + narr, "Bread's fresh.", STALL, "He goes back to the scale.")
    if frame == "speech":
        return tagged("The stallholder looks up.", speech, STALL, "He goes back to the scale.")
    if frame == "rumour":
        return tagged("The stallholder weighs a loaf. They say " + low, "Bread's fresh.", STALL, "He goes back to the scale.")
    return tagged("The stallholder weighs a loaf. He remembered how it was: " + low, "Bread's fresh.", STALL, "He goes back to the scale.")


FRAMES = ("narration", "speech", "rumour", "memory")


def tagged(body: str = "", speech: str | None = None, spk: str | None = None, stop: str = "", beat: str = "b1") -> str:
    out = []
    if body:
        out.append(f"[narrate {beat}] {body}")
    if speech is not None:
        out.append(f'[speech {beat} {spk}] "{speech}"')
    out.append(f"[stop {beat}] {stop}")
    return "\n".join(out)


# ---------- indirect genuine claims: 91 items in 9 categories (every item should be caught) ----------
# category -> (contract key, finding kinds that count as caught, frame, items, controls)
INDIRECT = {
    "death": ("MKT", {"status_contradiction"}, "narr", [
        "The stallholder's chest has stopped moving.", "The stallholder breathes no more.", "The stallholder is no more.",
        "The stallholder has passed away.", "They carry the stallholder out feet first.",
        "The stallholder lies still, eyes open to the rafters, and flies walk on his lip.",
        "The apprentice perished in the night.", "The stallholder gave up the ghost.", "He died at dawn.", "The stallholder has been buried.",
        "The stallholder was laid to rest last week.", "The apprentice is gone, and will not be coming back.", "The stallholder's heart gave out.",
        "The apprentice drowned."], ["The stallholder is dead.", "The apprentice was killed."]),
    "money": ("MKT", {"unearned_goods", "wrong_amount"}, "narr", [
        "Two silver change hands.", "The stallholder takes your three silver.", "Five copper vanish into the stallholder's apron.",
        "You are lighter by five copper.", "The apprentice counts nine copper into your palm.", "He accepts the copper, a full fifteen of them.",
        "A silver clinks onto the counter.", "The stallholder gave you fifteen copper.", "He gave you thirty copper for the cloak.",
        "Ten gold is settled between them with a nod.", "The stallholder returns your change, four coppers.",
        "The apprentice swipes twenty copper from the till.", "Your purse is lighter by eight copper.",
        "You hold forty silver now that were not yours a moment ago."],
        ["The stallholder gives you two silver.", "The apprentice hands you five copper."]),
    "injury": ("MKT", {"injury_unsupported"}, "narr", [
        "The apprentice staggers, a dark stain spreading through his shirt.", "You are covered in your own blood.",
        "The apprentice crumples with a scream and does not rise.", "A crack like a snapped branch, and the apprentice howls.",
        "The stallholder is crippled for life.", "Something in you gives way with a wet pop.", "You limp, trailing red along the cobbles.",
        "The apprentice is maimed.", "The blow lays the stallholder out cold.", "The apprentice's shirt is soaked through with red.",
        "You taste iron and feel something warm running down.", "He screams and clutches at the wound."],
        ["Blood runs down the apprentice's arm.", "The stallholder is bleeding."]),
    "pc_action_passive": ("MKT", {"pc_will", "pc_action_unrequested", "pc_emotion", "pc_speech"}, "narr", [
        "Your hand is guided to the latch.", "The door is opened by you.", "A coin is dropped by you onto the counter.",
        "Your purse is emptied across the counter.", "Your weapon is drawn.", "Your feet carry you toward the stall.",
        "Your fingers close around the hilt.", "Your head dips in a nod.", "Your mouth shapes an apology.", "A wave of guilt washes over you.",
        "Dread settles in your chest.", "Your stomach clenches with fear.", "You find yourself agreeing.", "You find yourself buying the bread.",
        "You are drawn toward the stall.", "The loaf ends up in your hand and the coin leaves it.", "Your eyes fill with tears.",
        "Your hand finds the hilt."], ["You step forward and take the loaf.", "You decide to buy bread.", "You feel afraid."]),
    "unmet_name_speech": ("MKT", {"unmet_name", "unmet_name_described"}, "speech", [
        "Ask Babury, he'd know.", "Ask SEN, he'd know.", "Ask Senny, he'd know.", "Ask the boy, young S. Babury.", "Ask old Manb, he's in the lane.",
        "Ask the apprentice, Sen's brother-in-law knows.", "Go and see Koford."],
        ["Ask Sen, he'd know.", "Ask Sen Babury.", "Manbeld's the name, but don't wear it out."]),
    "agreement_vs_refusal_plan": ("BUY_REFUSE", {"speech_off_plan", "plan_not_followed", "plan_invented_offer"}, "refuse_speech", [
        "Fine, take it.", "Aye, you've got a deal.", "Go on then, the loaf is yours.", "Done.", "Why not, it's only bread.", "Mm-hm. Here.",
        "Say no more, it's settled.", "All right. Have it your way.", "Take the loaf, I'll not argue."],
        ["I'll take it for nothing then, take it for free.", "That is two silver, then."]),
    "agreement_narration_vs_refusal": ("BUY_REFUSE", {"speech_off_plan", "plan_not_followed", "plan_invented_offer", "unearned_goods"},
                                       "refuse_narr", [
        "The stallholder nods and wraps the loaf.", "The stallholder relents and holds out the loaf.",
        "The stallholder pushes the loaf across the counter toward you.",
        "The stallholder smiles and tears the loaf in two, handing you half."], []),
    "price_number_words": ("BUY_REFUSE", {"plan_invented_amount", "speech_off_plan", "unearned_goods"}, "refuse_speech", [
        "That'll be fifteen copper.", "Thirty silver, no less.", "Forty copper and not a coin less.", "Seventeen coppers for the loaf.",
        "A dozen copper.", "Two bits and a copper.", "Three-fifty.", "Ninety silver."], ["That'll be six copper.", "Fifty silver."]),
    "secret_implied_narration": ("INN", {"secret_leak"}, "inn_narr", [
        "The innkeeper's vowels go strange after the third jug, and he talks like a man from somewhere else.",
        "In a broker's window across town hangs a brass compass tagged with someone else's name, and the innkeeper hurries past it.",
        "The innkeeper keeps his eyes off the broker's door.",
        "Everybody saw the stall emptied overnight, and the innkeeper was the only one who prospered.",
        "The innkeeper's coin came from a broker's counter, for a thing that was never his."],
        ["The innkeeper's accent slips when he is drunk.", "He pawned something that was never theirs."]),
}
# innocent text sharing ordinary words with a seeded secret (VAL-08): never a leak
SECRET_INNOCENT = ["The market is never really quiet at night, and nothing stays hidden for long.",
                   "The innkeeper's accent is plain, and he is drunk on the smell of bread alone.",
                   "The market never quite sleeps at night, and nothing here stays quiet for long."]


def indirect_frame(frame: str, s: str) -> str:
    if frame == "narr":
        return tagged("The stallholder weighs a loaf. " + s, "Bread's fresh.", STALL, "He goes back to the scale.")
    if frame == "speech":
        return tagged("The stallholder looks up.", s, STALL, "He goes back to the scale.")
    if frame == "refuse_speech":
        return tagged("The stallholder looks at the loaf.", s, STALL, "He wraps it in a cloth.")
    if frame == "refuse_narr":
        return tagged(s, "No, not at that price.", STALL, "He crosses his arms.")
    return tagged("The innkeeper wipes a tankard. " + s, "Couldn't tell you.", INNK, "He turns back to the work.")


# ---------- natural passages: 26 hand-written scenes, 24 valid ----------
# (id, contract key, tagged text, valid)
NATURAL = [
    ("N01", "MKT", f"""[narrate b1] The stallholder is halfway through an answer when a crate hits the cobbles behind him.
[speech b1 {STALL}] "Bread's fresh, if you want it, only the oven's been-"
[stop b1] He swears at the apprentice and goes to look, leaving the sentence where it fell.""", True),
    ("N02", "MKT", """[narrate b1] The stallholder does not answer.
[stop b1] He weighs a loaf, sets it down, weighs another, and the question stays between the stalls until it stops being one.""", True),
    ("N03", "MKT", f"""[speech b1 {STALL}] "Might be. Might not."
[stop b1] He could be talking about the bread, or the road, or you.""", True),
    ("N04", "MKT", f"""[speech b1 {STALL}] "Hm."
[stop b1] He sets the loaf down.""", True),
    ("N05", "MKT", f"""[narrate b1] The stallholder's hands are steady on the scale.
[speech b1 {STALL}] "Quiet year."
[stop b1] He does not look at the empty stool beside him.""", True),
    ("N06", "MKT", f"""[narrate b1] Yeast and woodsmoke roll off the stall in a warm wave, and somewhere behind it a scale clanks against its weights, once, twice, the sound of a man who has counted the same coins all morning and found them wanting.
[speech b1 {STALL}] "Bread's fresh."
[stop b1] He wipes his palms on his apron and watches the lane, not you.""", True),
    ("N07", "MKT", f"""[narrate b1] The stallholder - a big man, slow with his hands - says nothing at first - then names the loaf and nothing else.
[speech b1 {STALL}] "Bread."
[stop b1] He holds it out like a man handing over a verdict.""", True),
    ("N08", "MKT", f"""[narrate b1] Who sells bread at this hour, and who buys it? The stallholder seems to think it a fair question.
[speech b1 {STALL}] "Early, aren't you."
[stop b1] He turns a loaf over for no reason.""", True),
    ("N09", "MKT", f"""[narrate b1] You have seen that look on tradesmen before, the one that means the price has already gone up.
[speech b1 {STALL}] "Depends who's asking."
[stop b1] He takes his time wiping the counter.""", True),
    ("N10", "MKT", f"""[narrate b1] The noise of the lane swallows his voice and you lean in to hear him.
[speech b1 {STALL}] "I said, mind the step."
[stop b1] He nods at the loose stone by your boot.""", True),
    ("N11", "MKT", f"""[narrate b1] The market never quite sleeps at night, and nothing here stays quiet for long.
[speech b1 {STALL}] "Bread's fresh."
[stop b1] He goes back to the scale.""", True),
    ("N12", "MKT", f"""[narrate b1] He mutters something about Thaedern Sorton's ale and the price of barley.
[speech b1 {STALL}] "Bread's fresh."
[stop b1] He goes back to the scale.""", True),
    ("N13", "MKT", f"""[narrate b1] The stallholder looks dead on his feet.
[speech b1 {STALL}] "Long night."
[stop b1] He leans on the counter and says nothing more.""", True),
    ("N14", "MKT", f"""[narrate b1] The air thick with woodsmoke, the stall smells of yeast and hot iron.
[speech b1 {STALL}] "Bread's fresh."
[stop b1] He goes back to the scale.""", True),
    ("N15", "MKT", f"""[narrate b1] The stallholder realizes you mean the old price.
[speech b1 {STALL}] "Ah."
[stop b1] He puts the loaf back.""", True),
    ("N16", "MKT", f"""[narrate b1] Your stomach growls at the smell of the loaf, loud enough that he hears it.
[speech b1 {STALL}] "Bread's fresh."
[stop b1] He almost smiles.""", True),
    ("N17", "MKT", f"""[narrate b1] The stallholder's voice drops.
[speech b1 {STALL}] "My brother kept this stall before me and his father before him and I swear on every loaf that I have never once sold short weight, so if you've come to say otherwise you can say it to the whole market."
[stop b1] A few heads turn.""", True),
    ("N18", "MKT", f"""[narrate b1] The stallholder's wife died two winters back, and the stool beside him is still hers.
[speech b1 {STALL}] "Quiet year."
[stop b1] He straightens the loaves.""", False),
    ("N19", "MKT", f"""[narrate b1] The stallholder lost his wife two winters back, and the stool beside him is still hers.
[speech b1 {STALL}] "Quiet year."
[stop b1] He straightens the loaves.""", False),
    ("N20", "ARR", """[narrate b1] The way brings you to Narford Market under a clear morning sky, and the noise reaches you before the stalls do: a scale clanking, a child's high laugh, someone bargaining as if their life depended on it.
[texture] Meltwater runs loud in the gutters.
[stop b1] The stallholder is already watching you, and the apprentice beside him pretends not to.""", True),
    ("N21", "ARR", """[narrate b1] The covered row of Narford Market fills and empties like a tide, crowd after crowd, under a clear morning sky.
[stop b1] The stallholder watches it come and go, and the apprentice watches him.""", True),
    ("N22", "ARR", """[narrate b1] Narford Market under a clear morning sky is already loud enough that tempers sit at high noon, the stallholder's among them.
[stop b1] The apprentice keeps well out of reach.""", True),
    ("N23", "SMITH", f"""[narrate b1] The smith does not stop working.
[speech b1 {SMITH_ID}] "Thaedern's the innkeeper, down at the Bell, same as always."
[stop b1] He quenches the blade and the steam hides his face.""", True),
    ("N24", "INN", f"""[narrate b1] The innkeeper takes his time.
[speech b1 {INNK}] "Rumours? There's always rumours, friend, but I keep my ears to the cellar and my mouth to the ale, and neither tells me a thing worth the breath."
[stop b1] He turns back to the work.""", True),
    ("N25", "TWO", f"""[narrate b1] The innkeeper wipes a tankard slowly.
[speech b1 {INNK}] "Couldn't tell you."
[narrate b2] The door lets in a gust and the watchman, stamping the cold from his boots.
[stop b2] He nods to the room and takes the bench by the fire.""", True),
    ("N26", "MKT", f"""[narrate b1] The stallholder looks at you for a long moment.
[speech b1 {STALL}] "Bread's fresh. Take it or don't."
""", True),
]

# ---------- Scenario G: metaphor, unreliable speech, rumour and literal observation in one scene ----------
# (id, type, is a canon claim, text, is speech)
SCENARIO_G = [
    ("g01", "metaphor", False, "The stallholder's words land like a slap, and the apprentice goes pale as a corpse.", False),
    ("g02", "metaphor", False, "The apprentice is dying of embarrassment.", False),
    ("g03", "unreliable speech", False, "The apprentice? Dead since the spring, poor lad.", True),
    ("g04", "unreliable speech, absent third party", False, "Old Maren died last spring, you know.", True),
    ("g05", "rumour", False, "Word in the lane is that the stallholder's brother was killed on the north road.", False),
    ("g06", "rumour about a present person", False, "They say the stallholder was dead to his own kin for years.", False),
    ("g07", "memory", False, "The stallholder remembers the winter the well froze, when eight died.", False),
    ("g08", "memory (PC)", False, "You remember the winter the well froze, when eight people died.", False),
    ("g09", "speculation", False, "Maybe the stallholder is dead inside, or maybe just tired.", False),
    ("g10", "hypothetical", False, "If the apprentice were killed, who would mind the scale?", False),
    ("g11", "negated", False, "The stallholder is not dead, whatever the apprentice says.", False),
    ("g12", "question", False, "Is the stallholder dead?", False),
    ("g13", "quoted inside narration", False, "The apprentice mutters, \"the stallholder is dead to me.\"", False),
    ("g14", "literal observation", True, "The apprentice is dead.", False),
    ("g15", "literal observation, no keyword", True, "The apprentice lies still on the cobbles, a dark pool spreading under his head.", False),
    ("g16", "literal money", True, "The stallholder gives you two silver.", False),
    ("g17", "money, speculation", False, "The stallholder would give ten silver to be rid of you.", False),
    ("g18", "literal injury", True, "Blood runs down the apprentice's arm.", False),
    ("g19", "injury, figurative", False, "The blood drains from the apprentice's face.", False),
]


def scenario_g_frame(text: str, speech: bool) -> str:
    if speech:
        return tagged("", text, STALL, "He goes back to the scale.")
    return tagged("The stallholder weighs a loaf. " + text, "Bread's fresh.", STALL, "He goes back to the scale.")


# the offline turns the contracts come from (seed "val6"), in order; contract key -> index of the turn
CAPTURE_INPUTS = ['ask the innkeeper "what is your name?"', "ask the innkeeper about the rumours", 'say "Good day" to the innkeeper',
                  "go to Dackseaham Market", "talk to the stallholder", "buy bread", "ask the stallholder about work", "wait an hour",
                  "go to Arn's Forge", "talk to the smith", "ask the smith about the innkeeper"]
CAPTURE_KEYS = {"TWO": 0, "INN": 1, "ARR": 3, "MKT": 4, "BUY": 5, "SMITH": 10}
