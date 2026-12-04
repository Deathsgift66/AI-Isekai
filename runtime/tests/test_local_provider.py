"""LocalProvider (free play on a model served on this machine), against a fake local HTTP server. No Ollama needed."""
import http.server
import json
import threading

import pytest

from runtime import llm
from runtime import play

SEEN = []


class _Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        SEEN.append((self.path, body))
        last = body["messages"][-1]["content"]
        if last == "boom":
            self.send_response(503); self.end_headers(); self.wfile.write(b'{"error":"loading"}'); return
        if last == "bad":
            self.send_response(400); self.end_headers(); self.wfile.write(b'{"error":"no such model"}'); return
        if last == "nothink" and ("think" in body or "chat_template_kwargs" in body):
            self.send_response(400); self.end_headers(); self.wfile.write(b'{"error":"does not support thinking"}'); return
        if last == "nothink":
            out = json.dumps({"message": {"content": "plain"}, "done_reason": "stop"} if self.path == "/api/chat"
                             else {"choices": [{"message": {"content": "plain"}, "finish_reason": "stop"}]}).encode()
            self.send_response(200); self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out); return
        first = body["messages"][1]["content"] if len(body["messages"]) > 1 else ""
        if first in ("badjson", "alwaysbad"):
            told = any(str(m["content"]).startswith("That reply is not valid") for m in body["messages"])
            content = '{"kind": "deed"}' if told and first == "badjson" else '{"kind": 7'
            out = json.dumps({"choices": [{"message": {"content": content}, "finish_reason": "stop"}],
                              "usage": {"prompt_tokens": 10, "completion_tokens": 4}}).encode()
            self.send_response(200); self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out); return
        rf = body.get("response_format") or {}
        if last in ("oldschema", "noschema") and rf.get("type") == "json_schema":   # llama-cpp-python's server
            out = b'{"detail":"Input should be \'text\' or \'json_object\'","loc":["body","response_format","type"]}'
            self.send_response(500); self.end_headers(); self.wfile.write(out); return
        if last == "noschema" and rf:
            self.send_response(400); self.end_headers(); self.wfile.write(b'{"error":"response_format not supported"}'); return
        if last in ("oldschema", "noschema"):
            out = json.dumps({"choices": [{"message": {"content": '{"kind": "deed"}'}, "finish_reason": "stop"}]}).encode()
            self.send_response(200); self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out); return
        if last == "garbage":
            out = b"not json"
        elif self.path == "/api/chat":
            out = json.dumps({"message": {"role": "assistant", "content": "The lamp gutters.", "thinking": "secret"},
                              "done_reason": "stop", "prompt_eval_count": 11, "eval_count": 5}).encode()
        else:
            out = json.dumps({"choices": [{"message": {"content": "ok"}, "finish_reason": "length"}]}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out)


@pytest.fixture(scope="module")
def url():
    s = http.server.HTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}"
    s.shutdown()


def _req(text="hi", **kw):
    return llm.ModelRequest("narration", "claude-haiku-5-5", [llm.Block("sys", cache="1h"), llm.Block("scene", cache="5m")],
                            [{"role": "user", "content": text}], 50, **kw)


def test_ollama_round_trip_is_free_and_real(url):
    r = llm.call(llm.LocalProvider(url), _req(stop_sequences=["<END>"]))
    assert r.text == "The lamp gutters." and "secret" not in r.text
    assert (r.usage.input_tokens, r.usage.output_tokens) == (11, 5)
    assert r.cost_usd == 0 and not r.unpriced and not r.simulated and r.model == "local"
    assert r.stop_reason == "stop_sequence"
    path, body = SEEN[-1]
    assert path == "/api/chat" and body["model"] == "gemma4:12b" and body["think"] is False
    assert body["options"] == {"num_predict": 50, "num_ctx": 8192, "stop": ["<END>"]}
    assert body["messages"][0] == {"role": "system", "content": "sys\n\nscene"} and "cache_control" not in json.dumps(body)


def test_openai_dialect_length_and_estimated_usage(url):
    r = llm.LocalProvider(url, dialect="openai").complete(_req())
    assert SEEN[-1][0] == "/v1/chat/completions" and r.stop_reason == "max_tokens"
    assert r.usage.input_tokens > 0 and r.usage.output_tokens > 0          # the server sent no counts


def test_schema_is_forwarded_as_a_hint(url):
    llm.LocalProvider(url).complete(_req(metadata={"json_schema": {"type": "object"}}))
    assert SEEN[-1][1]["format"] == {"type": "object"}
    llm.LocalProvider(url, dialect="openai").complete(_req(metadata={"json_schema": {"type": "object"}}))
    assert SEEN[-1][1]["response_format"]["json_schema"]["schema"] == {"type": "object"}


def test_errors_map_to_provider_error(url):
    for text, retryable in (("boom", True), ("bad", False), ("garbage", True)):
        with pytest.raises(llm.ProviderError) as e:
            llm.LocalProvider(url).complete(_req(text))
        assert e.value.retryable is retryable, text
    with pytest.raises(llm.ProviderError) as e:
        llm.LocalProvider("http://127.0.0.1:1").complete(_req())            # nothing listening
    assert e.value.retryable


def test_remote_host_refused_without_the_flag():
    with pytest.raises(ValueError):
        llm.LocalProvider("http://10.0.0.5:11434")
    with pytest.raises(ValueError):
        llm.LocalProvider("http://127.0.0.1:11434", dialect="grpc")
    assert llm.LocalProvider("http://10.0.0.5:11434", allow_remote=True).base == "http://10.0.0.5:11434"


def test_play_refuses_a_remote_local_url(tmp_path, capsys):
    rc = play.main(["--db", str(tmp_path / "c.db"), "--new", "x.yaml", "--provider", "ollama",
                    "--base-url", "http://10.0.0.5:11434"])
    assert rc == 2 and "not on this machine" in capsys.readouterr().err


def test_a_model_that_cannot_think_is_asked_again_without_the_switch(url):
    for dialect in ("ollama", "openai"):
        p = llm.LocalProvider(url, dialect=dialect)
        assert p.complete(_req("nothink")).text == "plain"
        assert "think" not in SEEN[-1][1] and "chat_template_kwargs" not in SEEN[-1][1] and not p._extras
        n = len(SEEN)
        assert p.complete(_req("nothink")).text == "plain" and len(SEEN) == n + 1   # stays off: no refusal first


def test_openai_dialect_turns_template_thinking_off(url):
    llm.LocalProvider(url, dialect="openai").complete(_req())
    assert SEEN[-1][1]["chat_template_kwargs"] == {"enable_thinking": False}


@pytest.mark.parametrize("raw, shown", [
    ("<think>plan the scene</think>The lamp gutters.", "The lamp gutters."),
    ("<think>never closed, all reasoning", ""),
    ("<|channel>thought\nhmm<channel|>The door creaks.", "The door creaks."),
    ("<|channel|>analysis<|message|>They want x.<|end|><|start|>assistant<|channel|>final<|message|>Rain falls.<|return|>",
     "Rain falls."),
    ("Plain prose with a <b>tag</b> stays.", "Plain prose with a <b>tag</b> stays."),
    ("Ends the scene<|end_scene|>", "Ends the scene<|end_scene|>"),
])
def test_leaked_reasoning_is_never_narration(raw, shown):
    assert llm.strip_reasoning(raw) == shown


def test_referee_asks_for_its_schema():
    from runtime import referee as R
    seen = []

    def script(req):
        seen.append(req)
        return "{}"
    from runtime import turn
    from runtime.tests.test_p01_narration import BRIEF, NOW
    g = turn.Game.create(":memory:", BRIEF, "ls1", llm.ScriptedProvider(script), now_fn=NOW)
    R._model_proposal(g.world(), "I try to hum.", None, llm.ScriptedProvider(script), "claude-haiku-5-5")
    assert [r for r in seen if r.purpose == "referee"][0].metadata["json_schema"] is R.PROPOSAL


def test_a_server_that_refuses_json_schema_gets_json_object_then_no_hint(url):
    schema = {"type": "object", "properties": {"kind": {"type": "string"}}, "required": ["kind"]}
    p = llm.LocalProvider(url, dialect="openai")
    assert p.complete(_req("oldschema", metadata={"json_schema": schema})).text == '{"kind": "deed"}'
    assert SEEN[-1][1]["response_format"] == {"type": "json_object", "schema": schema}
    assert p._extras and p._schema_form == "json_object"           # the thinking switch was not blamed
    n = len(SEEN)
    p.complete(_req("oldschema", metadata={"json_schema": schema}))
    assert len(SEEN) == n + 1                                         # remembered: no refusal first

    q = llm.LocalProvider(url, dialect="openai")
    assert q.complete(_req("noschema", metadata={"json_schema": schema})).text == '{"kind": "deed"}'
    assert "response_format" not in SEEN[-1][1] and q._schema_form == "none" and q._extras


def test_an_unrelated_server_error_is_not_taken_for_a_schema_refusal(url):
    p = llm.LocalProvider(url, dialect="openai")
    with pytest.raises(llm.ProviderError):
        p.complete(_req("boom", metadata={"json_schema": {"type": "object"}}))
    assert p._schema_form == "json_schema"


_KIND = {"type": "object", "properties": {"kind": {"type": "string", "enum": ["deed", "speech"]}}, "required": ["kind"]}


def test_an_answer_that_fails_the_schema_is_asked_for_again_with_the_reason(url):
    r = llm.LocalProvider(url, dialect="openai").complete(_req("badjson", metadata={"json_schema": _KIND}))
    assert r.text == '{"kind": "deed"}' and r.schema_attempts == 2
    assert (r.usage.input_tokens, r.usage.output_tokens) == (20, 8)              # both attempts are counted
    msgs = SEEN[-1][1]["messages"]
    assert msgs[-2] == {"role": "assistant", "content": '{"kind": 7'} and "not JSON" in msgs[-1]["content"]


def test_retries_are_bounded_and_the_last_answer_is_returned(url):
    r = llm.LocalProvider(url, dialect="openai", schema_retries=2).complete(_req("alwaysbad", metadata={"json_schema": _KIND}))
    assert r.text == '{"kind": 7' and r.schema_attempts == 3                    # the caller's own fallback takes it from here
    assert llm.LocalProvider(url, dialect="openai", schema_retries=0).complete(
        _req("alwaysbad", metadata={"json_schema": _KIND})).schema_attempts == 1


def test_a_valid_answer_or_no_schema_costs_one_call(url):
    n = len(SEEN)
    llm.LocalProvider(url, dialect="openai").complete(_req("hi"))
    assert len(SEEN) == n + 1


@pytest.mark.parametrize("text, ok", [('{"kind": "deed"}', True), ('{"kind": "dance"}', False), ("[]", False),
                                      ('{"other": 1}', False), ("no", False)])
def test_schema_error(text, ok):
    assert (llm.schema_error(text, _KIND) is None) is ok


# ---------- the merged provider choice (play --provider ollama | local) ----------

def test_make_provider_builds_local_servers_with_their_defaults():
    p = llm.make_provider("ollama")
    assert isinstance(p, llm.LocalProvider) and p.dialect == "ollama"
    assert (p.base, p.model, p.num_ctx) == ("http://127.0.0.1:11434", "gemma4:12b", 8192)
    q = llm.make_provider("local", "qwen3-4b", "http://localhost:1234/v1", num_ctx=4096)
    assert q.dialect == "openai" and q.base == "http://localhost:1234" and q.model == "qwen3-4b"   # /v1 is added per call
    with pytest.raises(ValueError, match="not on this machine"):
        llm.make_provider("ollama", base_url="http://10.0.0.5:11434")


def test_reading_schema_and_temperature_reach_a_local_server(url):
    schema = {"type": "object", "properties": {"kind": {"type": "string"}}, "required": ["kind"]}
    for dialect in ("ollama", "openai"):
        p = llm.LocalProvider(url, dialect=dialect, schema_retries=0)
        p.complete(llm.ModelRequest("interpret", "m", [llm.Block("s")], [{"role": "user", "content": "hi"}], 50,
                                    metadata={"response_schema": schema, "temperature": 0}))
        body = SEEN[-1][1]
        if dialect == "ollama":
            assert body["format"] == schema and body["options"]["temperature"] == 0
        else:
            assert body["response_format"]["json_schema"]["schema"] == schema and body["temperature"] == 0
