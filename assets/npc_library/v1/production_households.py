"""Household record integrity for the authored library (not campaign state)."""
import re

TEXT_FIELDS = ("name", "kind", "home", "note", "economy", "routine",
               "traditions", "goals", "tensions", "reputation", "history")
PLACEHOLDER = re.compile(r"\b(todo|tbd|fixme|placeholder|lorem ipsum)\b", re.I)


def meaningful(value):
    return isinstance(value, str) and bool(value.strip()) and not PLACEHOLDER.search(value)


def household_errors(houses, profiles):
    errors = []
    for hid, h in houses.items():
        prefix = f"household {hid}: "
        if not isinstance(h, dict):
            errors.append(prefix + "record must be an object")
            continue
        if h.get("id") != hid:
            errors.append(prefix + "id does not match filename")
        for key in TEXT_FIELDS:
            if not meaningful(h.get(key)):
                errors.append(prefix + "missing or placeholder " + key)
        members = h.get("members")
        if (not isinstance(members, list) or not members
                or any(not isinstance(m, str) or not m for m in members)):
            errors.append(prefix + "members must be a nonempty list of IDs")
        else:
            if len(members) != len(set(members)):
                errors.append(prefix + "duplicate member")
            for cid in members:
                if cid not in profiles or profiles[cid].get("relationships", {}).get("household") != hid:
                    errors.append(prefix + f"member {cid} is missing or names another household")
        shared = h.get("shared")
        if not isinstance(shared, list) or not all(meaningful(v) for v in shared):
            errors.append(prefix + "shared must be a list of actual shared property")
        external = h.get("external_connections")
        if not isinstance(external, list):
            errors.append(prefix + "external_connections must be a list")
        else:
            for link in external:
                if (not isinstance(link, dict) or not meaningful(link.get("relation"))
                        or not isinstance(link.get("id"), str)
                        or link["id"] == hid or link["id"] not in profiles and link["id"] not in houses):
                    errors.append(prefix + "invalid or unresolved external connection")
    return errors
