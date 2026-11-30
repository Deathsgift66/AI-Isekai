"""A word the reader does not know is never dropped to leave a different deed: "I flibber" is not "I" (the inventory
shorthand), so it is asked about, never played as a check of the pack. A swear respelt any way is still dropped where the
rest of the line is a deed ("I gawddamn kick the door")."""
import pytest

from runtime import intent as I


@pytest.mark.parametrize("line", ["I flibber", "I zorp", "i flibber"])
def test_an_unknown_verb_alone_is_not_tidied_into_the_inventory_shorthand(line):
    assert I.tidy(line).strip().lower() not in ("i", "inventory", "inv")


def test_a_respelt_swear_before_a_deed_is_still_dropped():
    assert "kick" in I.tidy("I gawddamn kick the door").lower() and "gawddamn" not in I.tidy("I gawddamn kick the door").lower()
