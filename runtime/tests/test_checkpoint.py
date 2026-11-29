"""Ticket 2.6: load checkpoint + tail replay equals full replay."""
import pytest

from runtime import chain as C, checkpoint as CP, project


@pytest.mark.parametrize("cut", [1, 57, 300, 555])
def test_resume_equals_full_replay(stream500, tmp_path, cut):
    res, events, final = stream500
    cut = min(cut, len(events))
    state = project.replay(events[:cut])
    header = CP.write(tmp_path / f"cp{cut}.zst", state, C.build(events[:cut]))
    assert header["seq"] == cut - 1 and header["size"] == len(project.records(state))
    assert CP.read_header(tmp_path / f"cp{cut}.zst") == header
    resumed = CP.resume(tmp_path / f"cp{cut}.zst", events)
    assert project.records(resumed) == project.records(final)


def test_corrupt_body_rejected(stream500, tmp_path):
    res, events, final = stream500
    p = tmp_path / "cp.zst"
    CP.write(p, final, C.build(events))
    raw = bytearray(p.read_bytes())
    raw[-1] ^= 0xFF
    p.write_bytes(raw)
    with pytest.raises((ValueError, Exception)):
        CP.load(p)
    p.write_text("not a checkpoint\n")
    with pytest.raises(ValueError):
        CP.read_header(p)


def test_tail_gap_rejected(stream500, tmp_path):
    res, events, final = stream500
    p = tmp_path / "cp.zst"
    CP.write(p, project.replay(events[:100]), [])
    with pytest.raises(project.ProjectError, match="seq_gap"):
        CP.resume(p, events[:50] + events[150:])
