"""pytest plugin (R7-F2, TST7-14): which lines of each TEST FUNCTION body ran, so an `assert` that never executed can be found.

Uses sys.monitoring LINE events on the test's own code object only (cheap). Load with `-p runtime.tests.r7_deadassert_plugin` and set
TST7_DA_OUT to the JSON file to write: {nodeid: [executed line numbers]}. `dead_asserts()` reads that file and the test sources and
returns, per test function, the `assert` statements whose line never executed (union over parametrisations).
"""
from __future__ import annotations

import ast
import collections
import json
import os
import re
import sys
from pathlib import Path

import pytest

TOOL = 4
_cur: dict = {"lines": set()}
_out: dict = {}


def _on_line(code, line):
    _cur["lines"].add(line)


def pytest_sessionstart(session):
    sys.monitoring.use_tool_id(TOOL, "r7da")
    sys.monitoring.register_callback(TOOL, sys.monitoring.events.LINE, _on_line)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item, nextitem):
    _cur["lines"] = set()
    code = getattr(getattr(item, "function", None), "__code__", None)
    if code is not None:
        sys.monitoring.set_local_events(TOOL, code, sys.monitoring.events.LINE)
    yield
    if code is not None:
        sys.monitoring.set_local_events(TOOL, code, 0)
    _out[item.nodeid] = sorted(_cur["lines"])


def pytest_sessionfinish(session):
    path = os.environ.get("TST7_DA_OUT")
    if path:
        Path(path).write_text(json.dumps(_out))
    try:
        sys.monitoring.free_tool_id(TOOL)
    except Exception:                                            # noqa: BLE001
        pass


def dead_asserts(lines_file: str | Path, tests_dir: str | Path) -> dict[str, list[int]]:
    """{'file::test': [line of every assert that never ran]} over the tests recorded in `lines_file`."""
    lines = json.loads(Path(lines_file).read_text())
    byfn = collections.defaultdict(set)
    for nid, ls in lines.items():
        f, rest = nid.split("::", 1)
        byfn[(f.split("/")[-1], re.sub(r"\[.*\]$", "", rest))] |= set(ls)
    out: dict[str, list[int]] = {}
    for (fname, qual), ran in byfn.items():
        tree = ast.parse((Path(tests_dir) / fname).read_text())
        fn = next((n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == qual.split("::")[-1]), None)
        if fn is None:
            continue
        dead = [a.lineno for a in ast.walk(fn) if isinstance(a, ast.Assert) and a.lineno not in ran]
        if dead:
            out[f"{fname}::{qual}"] = sorted(dead)
    return out
