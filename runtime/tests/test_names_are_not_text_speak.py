"""A capitalised word after the first is a name, never text-speak or slang (intent._respell, rules/interpret.json tidy
token_map). The wide-input reader (9fe0fe0) read "I punch Dis" as "I punch this", so the punch at a person named Dis was
asked about instead of done; the location-invariant campaign (seed loc2) diverged there and lost a long absence."""
import pytest

from runtime import intent as I


@pytest.mark.parametrize("line,name", [("I punch Dis", "Dis"), ("I ask Nick about work", "Nick"), ("I give 2 copper to Wit", "Wit"),
                                       ("I wave to Hawk and Pint", "Hawk")])
def test_a_name_that_is_also_slang_stays_a_name(line, name):
    assert name in I._respell(line).split()


@pytest.mark.parametrize("line,want", [("i buy dis rope", "i buy this rope"), ("Dis rope is mine", "this rope is mine"),
                                       ("I nick the purse", "I steal the purse"), ("gimme da rope", "give me the rope")])
def test_text_speak_is_still_read(line, want):
    assert I._respell(line) == want
