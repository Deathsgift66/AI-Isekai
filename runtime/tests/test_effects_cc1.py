"""CC-1: one effect core. A static AST scan of runtime/ for carrier event kinds staged outside the allow-list
(outclass_ai_dungeon_v1.md 3.2 and 3.7; docs/systems/effect_core.md).

Carrier kinds are the events the effect algebra compiles to (rules/effects.json `families`, every `carriers` list).
The scan finds every place that stages one: a call to `mechanics.ev` with a literal carrier kind, a call to any
wrapper that passes one of its own parameters on as the kind (found to a fixpoint, so `offscreen.raw`,
`turn._raw` and the like count), an event dict literal (`kind` and `payload` keys), an assignment of a carrier
kind to `x["kind"]`, and the turn engine's `_relate` marker.

`runtime/effects.py` may stage any carrier. Every other emitter is a legacy one that predates the core and is
listed below by module and function: later stages (combat stage 1, quest Q2, Genesis G3, Author Mode) move them onto
the core, and the list may only shrink. The test fails on an emitter not in the list, and on a listed emitter that
no longer exists (so the list is tightened as code moves).
"""
import ast
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FXR = json.loads((ROOT / "rules" / "effects.json").read_text())
CARRIERS = frozenset(k for d in FXR["families"].values() for k in d["carriers"])
CORE = "effects.py"

# module:function -> carrier kinds it stages today (legacy, frozen at 1dcce21 plus the E0 move). "<dynamic>" is a kind
# computed at run time, not a parameter of the function, so the scan cannot name it.
ALLOW = {
    "autonomy.py:_walk_home": {"move"},
    "autonomy.py:settle": {"move"},
    "factions.py:_effect": {"relate"},
    "factions.py:amends": {"faction"},
    "factions.py:expose": {"faction", "tell"},
    "factions.py:join": {"faction", "relate"},
    "home.py:keepsake_events": {"create_entity"},
    "language.py:explain_custom": {"claim", "learn"},
    "language.py:lesson": {"transfer"},
    "lifecourse.py:_births": {"create_entity"},
    "lifecourse.py:_last_wish": {"create_entity"},
    "lifecourse.py:_leave_to_pc": {"create_entity"},
    "lifecourse.py:_pass_clues": {"learn"},
    "lifecourse.py:_refill": {"create_entity"},
    "lifecourse.py:_succession": {"create_entity", "learn"},
    "lifecourse.py:bedside": {"transfer"},
    "lifecourse.py:delivery": {"relate", "transfer"},
    "lifecourse.py:heir_events": {"create_entity", "faction", "learn", "transfer"},
    "lifecourse.py:move": {"transfer"},
    "mechanics.py:_give": {"consume", "transfer"},
    "mechanics.py:_move": {"move"},
    "mechanics.py:_stash": {"transfer"},
    "mechanics.py:_talk": {"claim", "learn", "tell", "time_pass"},
    "mechanics.py:_wait": {"time_pass"},
    "mystery.py:blame": {"claim", "learn", "relate"},
    "mystery.py:build": {"create_entity", "learn"},
    "mystery.py:burglary": {"claim", "create_entity", "learn"},
    "mystery.py:claim": {"claim"},
    "mystery.py:judge": {"claim", "learn", "relate", "transfer"},
    "offscreen.py:faction_ev": {"faction"},
    "offscreen.py:pc_ev": {"faction"},
    "offscreen.py:relate": {"relate"},
    "offscreen.py:ruling": {"create_entity", "move", "transfer"},
    "offscreen.py:signal": {"claim", "learn"},
    "offscreen.py:tell_pc": {"claim", "learn"},
    "offscreen.py:town_ev": {"faction"},
    "progression.py:discipline_event": {"ability"},
    "progression.py:teach_ability": {"ability"},
    "psychology.py:decide": {"condition", "create_entity", "transfer"},
    "seed.py:create": {"create_entity"},
    "seed.py:seed_campaign": {"claim", "learn", "relate", "schedule"},
    "turn.py:_custom_claim": {"claim", "learn"},
    "turn.py:bond": {"relate"},
    "turn.py:customs": {"claim", "learn", "relate", "tell"},
    "turn.py:dependant_life": {"claim", "learn"},
    "turn.py:faction_standing": {"faction"},
    "turn.py:home_life": {"claim", "learn", "transfer"},
    "turn.py:immersion": {"claim", "learn"},
    "turn.py:justice": {"claim", "create_entity", "learn", "move", "transfer"},
    "turn.py:populate": {"create_entity"},
    "turn.py:promote_dependant": {"create_entity", "relate"},
    "turn.py:put": {"condition"},
    "turn.py:stage": {"relate"},
    "turn.py:tell": {"claim", "learn", "tell"},
    "turn.py:witness_alive": {"claim", "learn"},
    "turn.py:world_events": {"relate", "time_pass"},
    "turn.py:world_life": {"claim", "learn", "relate"},
    # W1-CU (built in parallel with the core) split far-town talk and healing out of world_life/conditions into its causal
    # sync: the same carriers in new helpers, not new behaviour. Coordinator exception; migrate both to the core in Wave 2.
    "turn.py:_talk": {"claim", "learn"},
    "turn.py:_heal": {"condition"},
    "watch.py:custody": {"move", "time_pass"},
    "watch.py:pay": {"transfer"},
    "watch.py:report": {"claim", "tell"},
    "watch.py:respond": {"transfer"},
    "world.py:spread": {"claim"},
}


def _name(call: ast.Call) -> str | None:
    f = call.func
    return f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else None


def _kind_arg(call: ast.Call, pos: int):
    if len(call.args) > pos:
        return call.args[pos]
    return next((k.value for k in call.keywords if k.arg == "kind"), None)


def _defs(tree):
    """(function node, its name) for every def, innermost names for nested ones."""
    out = []

    def walk(node):
        for ch in ast.iter_child_nodes(node):
            if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef)):
                out.append(ch)
            walk(ch)
    walk(tree)
    return out


def _owner_map(tree) -> dict:
    """Each node's innermost enclosing function name."""
    owner = {}

    def walk(node, fn):
        for ch in ast.iter_child_nodes(node):
            f = ch.name if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef)) else fn
            owner[id(ch)] = f
            walk(ch, f)
    walk(tree, "<module>")
    return owner


def scan(sources: dict[str, str]) -> dict[str, set[str]]:
    """module:function -> carrier kinds it stages."""
    trees = {m: ast.parse(src) for m, src in sources.items()}
    stagers = {"ev": 0}                                   # callable name -> positional index of its kind argument
    changed = True
    while changed:                                        # wrappers that pass a parameter on as the kind, to a fixpoint
        changed = False
        for tree in trees.values():
            for fn in _defs(tree):
                params = [a.arg for a in fn.args.args]
                shift = 1 if params[:1] in (["self"], ["cls"]) else 0
                for node in ast.walk(fn):
                    arg = None
                    if isinstance(node, ast.Call) and _name(node) in stagers:
                        arg = _kind_arg(node, stagers[_name(node)])
                    elif isinstance(node, ast.Dict):            # builds the event dict itself: {"kind": kind, "payload": ...}
                        keys = {k.value: v for k, v in zip(node.keys, node.values) if isinstance(k, ast.Constant)}
                        arg = keys.get("kind") if "payload" in keys else None
                    if isinstance(arg, ast.Name) and arg.id in params and fn.name not in stagers:
                        stagers[fn.name] = params.index(arg.id) - shift
                        changed = True
    found: dict[str, set[str]] = {}
    for mod, tree in trees.items():
        owner = _owner_map(tree)
        for node in ast.walk(tree):
            kinds = set()
            if isinstance(node, ast.Call) and _name(node) in stagers:
                arg = _kind_arg(node, stagers[_name(node)])
                if isinstance(arg, ast.Constant) and arg.value in CARRIERS:
                    kinds.add(arg.value)
            elif isinstance(node, ast.Dict):
                keys = {k.value: v for k, v in zip(node.keys, node.values) if isinstance(k, ast.Constant)}
                if "_relate" in keys:
                    kinds.add("relate")
                v = keys.get("kind")
                if "payload" in keys and isinstance(v, ast.Constant) and v.value in CARRIERS:
                    kinds.add(v.value)
            elif isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant) and node.value.value in CARRIERS:
                if any(isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant) and t.slice.value == "kind" for t in node.targets):
                    kinds.add(node.value.value)
            if kinds:
                found.setdefault(f"{mod}:{owner.get(id(node), '<module>')}", set()).update(kinds)
    return found


def runtime_sources() -> dict[str, str]:
    return {p.name: p.read_text() for p in sorted((ROOT / "runtime").glob("*.py"))}


def test_cc1_no_carrier_is_staged_outside_the_core_and_the_legacy_list():
    found = scan(runtime_sources())
    outside = {k: v - ALLOW.get(k, set()) for k, v in found.items() if not k.startswith(CORE + ":")}
    outside = {k: v for k, v in outside.items() if v}
    assert not outside, f"carrier events staged outside the effect core: {outside}"
    stale = {k: v - found.get(k, set()) for k, v in ALLOW.items()}
    assert not {k: v for k, v in stale.items() if v}, f"tighten the legacy list: {stale}"
    assert found.get(f"{CORE}:compile_legacy") and found.get(f"{CORE}:_events_for")       # the core itself is seen


def test_cc1_the_referee_stages_no_carrier_of_its_own():
    """E0 moved the referee's emitters into the core: only its `roll` remains (not a carrier)."""
    found = scan(runtime_sources())
    assert not any(k.startswith("referee.py:") and v for k, v in found.items()), found


def test_cc1_negative_control_the_scan_sees_new_emitters():
    """A carrier staged directly, through a wrapper, as a dict literal, by assignment or as a `_relate` marker in a
    module outside the list is caught; a non-carrier kind and a beat dict are not."""
    src = '''
from . import mechanics as M
def wrap(st, kind, payload):
    return M.ev(kind, payload)
class G:
    def _raw(self, st, kind, payload):
        return wrap(st, kind, payload)
    def sneaky(self, st):
        return [M.ev("transfer", {}), self._raw(st, "damage", {}), wrap(st, kind="move", payload={}),
                {"kind": "create_entity", "payload": {}}, {"_relate": (1, 2, 3)}]
def assign(e):
    e["kind"] = "condition"
def harmless():
    return [M.ev("utterance", {}), {"kind": "observe", "fact": "x"}]
'''
    found = scan({"newmod.py": src})
    assert found == {"newmod.py:sneaky": {"transfer", "damage", "move", "create_entity", "relate"}, "newmod.py:assign": {"condition"}}, found
