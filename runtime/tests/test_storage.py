"""Online storage (runtime/storage.py): every backend behaves the same through Synced, and a story played on one device
continues on another. libSQL runs against a fake HTTP server backed by real SQLite; PostgreSQL runs when
ISEKAI_TEST_PG names a server (e.g. postgresql://postgres@localhost:54329/postgres); S3 runs when moto is installed."""
import base64
import os
import sqlite3

import pytest

from runtime import llm, narration as N, seed as S, storage as STO
from runtime.turn import Game


class FakeLibsql(STO.LibsqlBackend):
    """The libSQL pipeline answered by an in-memory SQLite, with the wire format of the real server."""

    def __init__(self):
        super().__init__("libsql://example.turso.io")
        self.db = sqlite3.connect(":memory:")

    def _post(self, body):
        stmt = body["requests"][0]["stmt"]
        args = [base64.b64decode(a["base64"]) if a["type"] == "blob" else int(a["value"]) if a["type"] == "integer"
                else a["value"] for a in stmt["args"]]
        cur = self.db.execute(stmt["sql"], args)
        rows = [[{"type": "blob", "base64": base64.b64encode(v).decode()} if isinstance(v, bytes)
                 else {"type": "integer", "value": str(v)} if isinstance(v, int) else {"type": "text", "value": v}
                 for v in r] for r in cur.fetchall()]
        return {"results": [{"type": "ok", "response": {"type": "execute", "result": {"rows": rows,
                                                                                         "affected_row_count": cur.rowcount}}}]}


def _pg():
    url = os.environ.get("ISEKAI_TEST_PG")
    if not url:
        pytest.skip("ISEKAI_TEST_PG not set")
    pytest.importorskip("psycopg")
    b = STO.PostgresBackend(url)
    b.init()
    with b._conn() as c:
        c.execute(f"DELETE FROM {STO.TABLE}")
    return b


@pytest.fixture(params=["memory", "libsql", "postgres", "s3"])
def remote(request):
    if request.param == "memory":
        yield STO.MemoryBackend()
    elif request.param == "libsql":
        yield FakeLibsql()
    elif request.param == "postgres":
        yield _pg()
    else:
        moto = pytest.importorskip("moto")
        os.environ.update(AWS_ACCESS_KEY_ID="x", AWS_SECRET_ACCESS_KEY="x", AWS_DEFAULT_REGION="us-east-1")
        with moto.mock_aws():
            import boto3
            boto3.client("s3").create_bucket(Bucket="saves")
            yield STO.S3Backend("s3://saves/stories")


def _brief():
    return {**S.load_brief("runtime/tests/fixtures/brief_example.yaml"), "peoples": "mixed"}


def test_a_story_continues_on_another_device(remote, tmp_path):
    a = STO.Synced("mem://", "tale", tmp_path / "device-a", remote=remote)
    a.fresh()
    g = Game.create(str(a.path), _brief(), "demo", llm.ScriptedProvider(N.scripted_narrator))
    a.push(g.store.db)
    g.play("walk to the market")
    a.push(g.store.db)
    head = g.state["seq"]
    g.store.db.close()
    assert remote.list() == ["tale"]

    b = STO.Synced("mem://", "tale", tmp_path / "device-b", remote=remote)
    assert b.pull()
    g2 = Game.open(str(b.path), llm.ScriptedProvider(N.scripted_narrator))
    assert g2.state["seq"] == head and "Market" in g2.state["entities"][g2.state["entities"][g2.pc]["loc"]]["name"]
    g2.play("look around")
    b.push(g2.store.db)

    with pytest.raises(STO.StorageConflict):         # device A's copy is now behind: it may not overwrite B's turn
        a.push()
    assert a.pull() and a.version == b.version        # reopening on A brings B's turn down


def test_a_failed_push_is_kept_and_sent_on_the_next_open(tmp_path):
    remote = STO.MemoryBackend()
    s = STO.Synced("mem://", "tale", tmp_path, remote=remote)
    s.fresh()
    g = Game.create(str(s.path), _brief(), "demo", llm.ScriptedProvider(N.scripted_narrator))
    s.push(g.store.db)
    g.play("look around")
    real_put = remote.put
    remote.put = lambda *a: (_ for _ in ()).throw(STO.StorageError("offline"))
    with pytest.raises(STO.StorageError):
        s.push(g.store.db)
    g.store.db.close()
    remote.put = real_put
    again = STO.Synced("mem://", "tale", tmp_path, remote=remote)
    assert again.pending and again.pull() and not again.pending and remote.get("tale")[1] == 2


def test_names_and_urls_are_checked(tmp_path):
    with pytest.raises(STO.StorageError):
        STO.Synced("mem://", "../x", tmp_path, remote=STO.MemoryBackend())
    with pytest.raises(STO.StorageError):
        STO.backend("ftp://x")
    assert STO.describe("postgres://me:secret@host/db") == "postgres://me:***@host/db"
    s = STO.Synced("mem://", "dup", tmp_path, remote=STO.MemoryBackend())
    s.remote.put("dup", b"x", None)
    with pytest.raises(STO.StorageError):
        s.fresh()                                        # a new story never replaces one already saved


def test_openai_compatible_provider_maps_the_request(monkeypatch):
    p = llm.OpenAIProvider("llama3.1", "http://localhost:11434/v1", api_key="")
    seen = {}

    def post(body, timeout):
        seen.update(body)
        return {"id": "r1", "choices": [{"message": {"content": "Rain on the roof."}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 120, "completion_tokens": 6}}
    monkeypatch.setattr(p, "_post", post)
    req = llm.ModelRequest("narration", "claude-haiku-5-5", [llm.Block("sys", cache="1h")], [{"role": "user", "content": "hi"}],
                           50, stop_sequences=["<|end_scene|>"])
    r = llm.call(p, req)
    assert seen["model"] == "llama3.1" and seen["messages"][0] == {"role": "system", "content": "sys"}
    assert seen["max_tokens"] == 50 and seen["stop"] == ["<|end_scene|>"]
    assert r.text == "Rain on the roof." and r.cost_usd == 0.0 and not r.unpriced and r.usage.input_tokens == 120   # local: free


def test_make_provider_needs_what_it_cannot_guess():
    with pytest.raises(ValueError):
        llm.make_provider("compatible", model="x")
    assert llm.make_provider("openai").model == "gpt-5-mini"


def test_mcp_server_keeps_stories_online(tmp_path):
    from runtime import mcp_server as MS
    remote = STO.MemoryBackend()

    def call(srv, tool, **a):
        return srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": a}})["result"]

    one = MS.Server(tmp_path / "a", storage="mem://", remote=remote)
    assert not call(one, "new_game", accept_terms=True, age_confirmed=True, campaign="web", seed="demo").get("isError")
    call(one, "act", text="walk to the market")
    assert remote.get("web")[1] == 2 and "web" in call(one, "list_games")["content"][0]["text"]
    two = MS.Server(tmp_path / "b", storage="mem://", remote=remote)   # another computer, same online store
    out = call(two, "resume_game", campaign="web")["content"][0]["text"]
    assert "reopened" in out and "Market" in out


def test_the_games_own_anthropic_key_goes_to_the_real_api(monkeypatch):
    monkeypatch.setenv("ISEKAI_ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://some-other-proxy")
    c = llm.AnthropicProvider().client
    assert c.api_key == "test-key" and str(c.base_url).startswith("https://api.anthropic.com")


def test_messages_never_show_a_password():
    assert STO.describe("postgres://:s3cret@host/db") == "postgres://:***@host/db"
    assert STO.describe("libsql://db.turso.io?authToken=abc&x=1") == "libsql://db.turso.io?authToken=***&x=1"
    with pytest.raises(STO.StorageError) as e:
        STO.backend("ftp://me:hunter2@host")
    assert "hunter2" not in str(e.value)
    url = "postgres://me:p%40ss@host/db"
    assert "p@ss" not in STO._scrub(f"invalid dsn {url} near p@ss", url)


def test_libsql_token_never_leaves_over_plain_http(monkeypatch):
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "tok")
    for url in ("http://10.0.0.5:8080", "http://db.example.com"):
        with pytest.raises(STO.StorageError):
            STO.backend(url)
    for url in ("http://localhost:8080", "http://127.0.0.1:8080", "https://db.example.com", "LIBSQL://db.turso.io"):
        assert STO.backend(url).base.startswith(("http://", "https://"))
    monkeypatch.delenv("TURSO_AUTH_TOKEN")
    STO.backend("http://10.0.0.5:8080")                  # no token: nothing to leak


def test_libsql_does_not_follow_a_redirect_with_the_token(monkeypatch):
    import http.server
    import threading
    seen = []

    class Elsewhere(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            seen.append(self.headers.get("Authorization"))
            self.send_response(200); self.end_headers(); self.wfile.write(b"{}")
        do_POST = do_GET

    other = http.server.HTTPServer(("127.0.0.1", 0), Elsewhere)

    class Redirect(Elsewhere):
        def do_POST(self):
            self.send_response(302); self.send_header("Location", f"http://127.0.0.1:{other.server_port}/x"); self.end_headers()

    first = http.server.HTTPServer(("127.0.0.1", 0), Redirect)
    for s in (other, first):
        threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        monkeypatch.setenv("TURSO_AUTH_TOKEN", "tok")
        with pytest.raises(STO.StorageError):
            STO.backend(f"http://127.0.0.1:{first.server_port}")._post({"requests": []})
        assert seen == []
    finally:
        for s in (other, first):
            s.shutdown()


def test_s3_write_is_conditional_on_the_object_read():
    """Two devices saving at once: a write that lands between the version check and the upload is refused (If-Match /
    If-None-Match), never silently overwritten."""
    moto = pytest.importorskip("moto")
    os.environ.update(AWS_ACCESS_KEY_ID="x", AWS_SECRET_ACCESS_KEY="x", AWS_DEFAULT_REGION="us-east-1")
    with moto.mock_aws():
        import boto3
        boto3.client("s3").create_bucket(Bucket="saves")
        b = STO.S3Backend("s3://saves/stories")
        real = b.s3.head_object

        def racing_head(**kw):                          # the other device writes right after this one read
            h = real(**kw)
            b.s3.put_object(Bucket="saves", Key=kw["Key"], Body=b"other", Metadata={"version": "9"})
            return h
        b.put("t", b"mine", None)                       # a new story
        assert b.get("t")[1] == 1
        b.s3.head_object = racing_head
        with pytest.raises(STO.StorageConflict):
            b.put("t", b"mine again", 1)
        assert b.get("t")[0] == b"other"                # the other device's save stands


def test_a_postgres_statement_failure_is_a_storage_error_and_a_conflict_stays_one():
    import types

    class PgError(Exception):
        pass

    class Conn:
        def __init__(self, fail, rows=1):
            self.fail, self.rows = fail, rows

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, *a):
            if self.fail:
                raise PgError("server closed the connection unexpectedly")
            return types.SimpleNamespace(rowcount=self.rows)

    b = STO.PostgresBackend.__new__(STO.PostgresBackend)
    b.url = "postgresql://u:secret@db/x"
    b._pg = types.SimpleNamespace(Error=PgError, connect=lambda *a, **k: Conn(True))
    with pytest.raises(STO.StorageError) as e:
        b.put("s", b"x", 3)
    assert not isinstance(e.value, STO.StorageConflict) and "secret" not in str(e.value)
    b._pg.connect = lambda *a, **k: Conn(False, rows=0)
    with pytest.raises(STO.StorageConflict):
        b.put("s", b"x", 3)


def test_a_new_story_never_deletes_an_unsynced_one_of_the_same_name(tmp_path):
    remote = STO.MemoryBackend()
    s = STO.Synced("mem://", "tale", tmp_path, remote=remote)
    s.fresh()
    g = Game.create(str(s.path), _brief(), "demo", llm.ScriptedProvider(N.scripted_narrator))
    real_put = remote.put
    remote.put = lambda *a: (_ for _ in ()).throw(STO.StorageError("offline"))
    with pytest.raises(STO.StorageError):                         # the first upload fails: the only copy is here
        s.push(g.store.db)
    g.store.db.close()
    remote.put = real_put
    again = STO.Synced("mem://", "tale", tmp_path, remote=remote)
    with pytest.raises(STO.StorageError, match="never saved online"):
        again.fresh()
    assert again.path.exists() and again.pending
    assert again.pull() and remote.get("tale") is not None            # resuming sends it up
