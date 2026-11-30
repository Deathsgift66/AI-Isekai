"""Phase 50, idea 6 of the film research, the cheap form (OpenArt's "test a short scene against a checklist before the full
production"): every new template line and every look table entry renders through the scripted provider and the real
validators without a blocking or repair finding. Offline; no model call.
"""
import dataclasses
import itertools

import pytest

from runtime import llm, narration as N, scenecraft as SC, variety as V
from runtime.tests.scenecraft_util import new_game

CF = SC.CFG["establishing"]


@pytest.fixture(scope="module")
def base():
    g = new_game("smoke")
    g.play("go to the inn")
    g.play("look around")
    c = N.NarrationContract(**g.store.get_meta("last_contract")["contract"])
    assert len([r for r in c.refs if r["id"] in c.present]) >= 1
    return g, dataclasses.replace(c, lane="express")


def at(c, part=None, weather=None):
    """The contract with the clock and the weather the validators judge a time or weather sentence against."""
    k = dict(c.continuity)
    k.update({x: y for x, y in (("part", part), ("weather", weather)) if y})
    return dataclasses.replace(c, continuity=k)


def findings_for(c, text, manner=None):
    """Render `text` as the arrival beat of the contract through the scripted narrator and the validators."""
    place = c.location.split(":")[0]
    text = text if place in text else f"{place}. {text}"
    beat = {"id": "b1", "kind": "arrive", "fact": text, "plain": text, "anchors": [place], "mandatory": True}
    refs = [dict(r, manner=manner) if manner is not None and i == 0 else r for i, r in enumerate(c.refs)]
    c2 = dataclasses.replace(c, beats=[beat], stop="b1", refs=refs, word_target=200)
    r = N.narrate(c2, llm.ScriptedProvider(N.scripted_narrator))
    assert r.path in ("model", "shipped_with_style_findings"), (r.path, text, [f.kind + ":" + f.detail for f in r.findings])      # never a dropped sentence
    return [f for f in r.findings if f.severity in ("block", "repair")]


def fill(tmpl, place, light="a colourless, even light", detail="a bench by the wall", who="the innkeeper", doing="wiping down the counter",
         sound="the rain on the roofs", part="morning", weather="drizzle"):
    return V.Template(tmpl).format(place=place, part=part, weather=weather, light=light, light_cap=light[:1].upper() + light[1:],
                                   part_cap=part.capitalize(), detail=detail, detail_cap=detail[:1].upper() + detail[1:], who=who,
                                   doing=doing, sound=sound)


def test_every_scene_template_line_renders_clean(base):
    g, c = base
    place = g.state["entities"][g.state["entities"][g.pc]["loc"]]["name"]
    bad = []
    for key in ("full", "mid", "wake", "indoor", "detail", "doing", "still"):
        for tmpl in CF[key]:
            text = SC._cap(fill(tmpl, place, who=c.refs[0]["epithet"], part=c.continuity["part"], weather=c.continuity["weather"],
                                light=CF["light"][CF["classes"][c.continuity["weather"]]][c.continuity["part"]][0]))
            bad += [(key, tmpl, f.kind) for f in findings_for(c, f"{place}. " + text)]
    assert not bad, bad


def test_every_light_phrase_renders_clean(base):
    g, c = base
    place = g.state["entities"][g.state["entities"][g.pc]["loc"]]["name"]
    bad = []
    for cls, parts in CF["light"].items():
        for part, phrases in parts.items():
            for ph in phrases:
                wx = next(w for w, k in CF["classes"].items() if k == cls)
                for tmpl in (CF["full"][0], CF["wake"][0]):
                    bad += [(cls, part, ph, f.kind) for f in findings_for(at(c, part, wx), SC._cap(fill(tmpl, place, light=ph, part=part, weather=wx)))]
    assert not bad, bad[:5]


def test_every_activity_and_stillness_entry_renders_clean(base):
    g, c = base
    place = g.state["entities"][g.state["entities"][g.pc]["loc"]]["name"]
    acts = [a for pool in CF["activity"]["post"].values() for a in pool] + CF["activity"]["inn"] + CF["activity"]["rest"] + CF["activity"]["away"]
    bad = []
    for a in acts:
        for tmpl in CF["doing"]:
            bad += [(a, tmpl, f.kind) for f in findings_for(c, f"{place}. " + SC._cap(fill(tmpl, place, who=c.refs[0]["epithet"], doing=a)))]
    for wx, snd in CF["sounds"].items():
        for tmpl in CF["still"]:
            bad += [(wx, tmpl, f.kind) for f in findings_for(at(c, weather=wx), f"{place}. " + SC._cap(fill(tmpl, place, sound=snd)))]
    assert not bad, bad[:5]


def test_every_look_table_entry_renders_clean_in_the_sheet(base):
    g, c = base
    cf = SC.CFG["look"]
    values = [f"{v} hair" for vs in cf["hair"]["show"].values() for v in [vs]] + [f"{v} eyes" for v in cf["eyes"]["show"].values()] + \
             [f"{v} build" for vs in cf["build"]["show"].values() for v in vs] + list(cf["mark"]["show"].values())
    bad = []
    for v in values:
        text = f"{c.refs[0]['epithet'].capitalize()} is here."
        bad += [(v, f.kind) for f in findings_for(c, text, manner=v)]
    assert not bad, bad[:5]


def test_every_place_look_entry_renders_clean(base):
    g, c = base
    pl = SC.CFG["look"]["place"]
    place = g.state["entities"][g.state["entities"][g.pc]["loc"]]["name"]
    bad = []
    for kind, accents in pl["accents"].items():
        for a in accents:
            for col in pl["colours"]:
                bad += [(a, col, f.kind) for f in findings_for(dataclasses.replace(c, location=c.location + f" Look: {a.format(c=col)}."), f"{place} has {a.format(c=col)}.")]
    for kind, fins in pl["finishes"].items():
        for f_ in fins:
            bad += [(f_, f.kind) for f in findings_for(c, f"{place} has {f_}.")]
    assert not bad, bad[:5]


def test_every_style_bible_preset_builds_a_valid_request(base):
    g, c = base
    for name, pre in SC.CFG["style_bible"]["presets"].items():
        tone = (pre["match"] or ["plain"])[0]
        block = SC.style_bible(tone)
        assert block.startswith("STYLE BIBLE") and all(w in block for w in pre["words"]) and pre["rhythm"] in block
        req = N.build_request(dataclasses.replace(c, tone=tone))
        assert block in req.system[1].text and req.system[1].cache == "5m"
        assert llm.estimate_tokens(block) < 130
