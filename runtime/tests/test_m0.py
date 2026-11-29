import importlib.util
from pathlib import Path

ROOT = Path(__file__).parents[2]
spec = importlib.util.spec_from_file_location("m0_play", ROOT / "m0" / "m0_play.py")
m0 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m0)


def test_world_loads_and_prompt_builds():
    world = m0.load_world(ROOT / "m0" / "world.yaml")
    assert world["pc"]["name"] == "Ren"
    msgs = m0.build_messages([], "look around", "")
    assert msgs[-1]["role"] == "user" and "look around" in msgs[-1]["content"]
    hist = [{"action": f"a{i}", "outcome": "ok", "prose": f"p{i}"} for i in range(12)]
    msgs = m0.build_messages(hist, "next", "it works")
    assert len(msgs) == 2 * m0.HISTORY_TURNS + 1
    assert [m["role"] for m in msgs[:2]] == ["user", "assistant"]
    assert "Ren" in m0.system_blocks(world)[0]["text"]
