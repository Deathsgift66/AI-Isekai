import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

FIX = Path(__file__).parent / "fixtures"
SCHEMA = json.loads((Path(__file__).parents[1] / "schemas" / "event.schema.json").read_text())
V = Draft202012Validator(SCHEMA)
VALID = json.loads((FIX / "events" / "valid.json").read_text())
INVALID = json.loads((FIX / "events" / "invalid.json").read_text())


def test_schema_is_valid():
    Draft202012Validator.check_schema(SCHEMA)


def test_fixture_counts():
    assert len(VALID) == 22 and len({e["kind"] for e in VALID}) == 22
    assert len(INVALID) == 22


@pytest.mark.parametrize("ev", VALID, ids=lambda e: e["kind"])
def test_valid(ev):
    assert list(V.iter_errors(ev)) == []


@pytest.mark.parametrize("case", INVALID, ids=lambda c: c["name"])
def test_invalid_fails_at_path(case):
    errors = list(V.iter_errors(case["event"]))
    assert errors, "mutated event should fail"
    paths = {tuple(e.absolute_path) for e in errors}
    # if/then and oneOf wrap the real error; look inside their context too
    for e in errors:
        paths |= {tuple(c.absolute_path) for c in e.context}
    assert tuple(case["expect_path"]) in paths, paths


def test_seed_events_valid():
    for line in (FIX / "seed_30.jsonl").read_text().splitlines():
        assert list(V.iter_errors(json.loads(line))) == []
