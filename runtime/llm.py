"""Model provider layer: one request shape, usage accounting and a deterministic scripted provider.

Every model call in the game goes through `Provider.complete(ModelRequest)`. The request is built from
ordered prompt blocks, each marked cacheable or not, so the cache layout (static / campaign / scene / delta)
is explicit and testable. `price()` turns provider usage into dollars from `rules/pricing.json`. That table is NOT part of
`rules_version` (it never changes canon); it is operator data, and its `version`/`source` fields name the price table
a cost figure came from. A live model missing from the table is billed at the dearest listed model and flagged.

`ScriptedProvider` runs a Python function instead of a model. Tests and the offline game use it to drive the
real prompt assembly, parsing, validation and repair paths without an API key. It reports token counts
estimated from text length so cost and cache logic are exercised too, with a price of zero.
"""
from __future__ import annotations

import dataclasses
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Protocol

PRICING = json.loads((Path(__file__).resolve().parents[1] / "rules" / "pricing.json").read_text())


@dataclass(frozen=True)
class Block:
    """One prompt block. `cache` marks the end of a cacheable prefix segment ("5m", "1h" or None)."""
    text: str
    cache: str | None = None


@dataclass
class ModelRequest:
    purpose: str                      # narration | repair | speech | referee | intent | ...
    model: str
    system: list[Block]
    messages: list[dict]              # [{"role": "user"|"assistant", "content": str}]
    max_tokens: int
    stop_sequences: list[str] = field(default_factory=list)
    effort: str = "low"
    thinking: bool = False            # narration and voice run without thinking: it is billed as output
    timeout_s: float = 30.0
    metadata: dict = field(default_factory=dict)


@dataclass
class Usage:
    input_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    output_tokens: int = 0

    def add(self, other: "Usage") -> "Usage":
        return Usage(self.input_tokens + other.input_tokens, self.cache_read_tokens + other.cache_read_tokens,
                     self.cache_write_tokens + other.cache_write_tokens, self.output_tokens + other.output_tokens)


@dataclass
class ModelResponse:
    text: str
    stop_reason: str                  # end_turn | stop_sequence | max_tokens | refusal | error
    usage: Usage
    model: str
    latency_ms: int
    cost_usd: float = 0.0
    request_id: str | None = None
    simulated: bool = False           # scripted: token counts are estimates and nothing was spent
    unpriced: bool = False            # a live model missing from the price table, billed at the dearest listed price


class ProviderError(Exception):
    def __init__(self, message: str, retryable: bool):
        super().__init__(message)
        self.retryable = retryable


class Provider(Protocol):
    def complete(self, req: ModelRequest) -> ModelResponse: ...


# ---------- pricing ----------

def estimate_tokens(text: str) -> int:
    """Rough count for budgeting and the scripted provider: ~4 characters per token for English prose."""
    return max(1, (len(text) + 3) // 4)


def price(model: str, usage: Usage, cache_ttl: str = "5m", write_1h_tokens: int | None = None) -> float:
    """Price one call. Cache writes are priced at `cache_ttl`'s rate, unless `write_1h_tokens` gives how many of them were
    one-hour writes: then those are priced at the one-hour rate and the rest at the five-minute rate."""
    table = PRICING["per_million_tokens"].get(model)
    if table is None:
        raise KeyError(f"no price for model {model}")
    prompt = usage.input_tokens + usage.cache_read_tokens + usage.cache_write_tokens
    long_ = "long_prompt_threshold" in table and prompt > table["long_prompt_threshold"]
    inp = table["long_input"] if long_ else table["input"]
    out = table["long_output"] if long_ else table["output"]
    if write_1h_tokens is None:
        writes = usage.cache_write_tokens * (table["cache_write_1h"] if cache_ttl == "1h" else table["cache_write_5m"])
    else:
        w1h = min(max(write_1h_tokens, 0), usage.cache_write_tokens)
        writes = w1h * table["cache_write_1h"] + (usage.cache_write_tokens - w1h) * table["cache_write_5m"]
    usd = (usage.input_tokens * inp + usage.cache_read_tokens * table["cache_read"]
           + writes + usage.output_tokens * out) / 1_000_000
    return round(usd, 8)


def prefix_tokens(req: ModelRequest) -> int:
    """Tokens in the cacheable prefix: everything up to and including the last block marked `cache`."""
    last = max((i for i, b in enumerate(req.system) if b.cache), default=-1)
    return sum(estimate_tokens(b.text) for b in req.system[: last + 1])


# ---------- scripted provider ----------

class ScriptedProvider:
    """Deterministic provider. `script(req)` returns the completion text (or raises ProviderError).

    Emulates the API contract that matters to callers: stop sequences end the text (and are not returned),
    `max_tokens` truncates with stop_reason "max_tokens", and a cache that remembers prefixes it has seen so
    the second identical prefix is reported as a cache read."""

    model_name = "scripted"

    def __init__(self, script: Callable[[ModelRequest], str]):
        self.script = script
        self.calls: list[ModelRequest] = []
        self._cache: set[str] = set()

    def complete(self, req: ModelRequest) -> ModelResponse:
        self.calls.append(req)
        t0 = time.perf_counter()
        raw = self.script(req)
        stop_reason = "end_turn"
        for s in req.stop_sequences:
            if s in raw:
                raw = raw[: raw.index(s)]
                stop_reason = "stop_sequence"
                break
        if estimate_tokens(raw) > req.max_tokens:
            raw = raw[: req.max_tokens * 4]
            stop_reason = "max_tokens"
        # each cache breakpoint is its own entry over the prefix up to it: the longest remembered prefix is read,
        # the rest of the cacheable prefix is written (as the API does), so a changed scene block does not
        # cost the static system prompt its cache
        pre, read, text = prefix_tokens(req), 0, ""
        for b in req.system:
            text += b.text
            if b.cache:
                if text in self._cache:
                    read = estimate_tokens(text)
                self._cache.add(text)
        total_in = sum(estimate_tokens(b.text) for b in req.system) + sum(estimate_tokens(m["content"]) for m in req.messages)
        usage = Usage(input_tokens=total_in - pre, cache_read_tokens=read, cache_write_tokens=pre - read,
                      output_tokens=estimate_tokens(raw))
        # the requested model is recorded so offline runs model real costs; cost_usd stays 0 (nothing was spent)
        return ModelResponse(text=raw, stop_reason=stop_reason, usage=usage, model=req.model or self.model_name,
                             latency_ms=int((time.perf_counter() - t0) * 1000), cost_usd=0.0, simulated=True)


class FailingProvider:
    """Raises on every call; used to test fallbacks."""

    def __init__(self, retryable: bool = True):
        self.retryable = retryable
        self.calls = 0

    def complete(self, req: ModelRequest) -> ModelResponse:
        self.calls += 1
        raise ProviderError("provider unavailable", self.retryable)


# ---------- Anthropic provider ----------

class AnthropicProvider:
    """Anthropic Messages API. Not exercised by the offline test suite (no key in CI); see docs/systems/01_narration.md.

    Thinking: Haiku 5.5 runs with thinking disabled (allowed at effort <= high), Sonnet 5.5 with
    `between_tools` (its thinking-off mode), Opus 5.5 cannot disable thinking and runs at low effort.
    Sampling parameters are never sent (rejected by current API versions)."""

    def __init__(self, client=None, max_retries: int = 0):
        import anthropic  # imported lazily so offline play needs no SDK configuration
        self._anthropic = anthropic
        # one retry layer only: `call()` retries retryable errors; SDK retries on top would multiply attempts and time
        import os
        own = os.environ.get("ISEKAI_ANTHROPIC_API_KEY")   # the game's own key: hosts that reserve ANTHROPIC_* for themselves
        self.client = client or anthropic.Anthropic(max_retries=max_retries, **(
            {"api_key": own, "base_url": os.environ.get("ISEKAI_ANTHROPIC_BASE_URL") or "https://api.anthropic.com"} if own else {}))

    def _thinking(self, req: ModelRequest) -> dict | None:
        if req.thinking:
            return {"type": "adaptive"}
        if req.model.startswith("claude-haiku"):
            return {"type": "disabled"}
        if req.model.startswith("claude-sonnet"):
            return {"type": "between_tools"}
        return None

    def complete(self, req: ModelRequest) -> ModelResponse:
        a = self._anthropic
        system = []
        for b in req.system:
            block = {"type": "text", "text": b.text}
            if b.cache:
                block["cache_control"] = {"type": "ephemeral", "ttl": b.cache}
            system.append(block)
        kwargs = dict(model=req.model, max_tokens=req.max_tokens, system=system, messages=req.messages,
                      output_config={"effort": req.effort})
        if req.stop_sequences:
            kwargs["stop_sequences"] = req.stop_sequences
        th = self._thinking(req)
        if th:
            kwargs["thinking"] = th
        t0 = time.perf_counter()
        try:
            msg = self.client.with_options(timeout=req.timeout_s).messages.create(**kwargs)
        except a.RateLimitError as e:
            raise ProviderError(f"rate limited: {e}", True) from e
        except a.APIStatusError as e:
            raise ProviderError(f"api {e.status_code}: {e.message}", e.status_code >= 500) from e
        except (a.APIConnectionError, a.APITimeoutError) as e:
            raise ProviderError(f"connection: {e}", True) from e
        text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
        u = msg.usage
        usage = Usage(input_tokens=u.input_tokens, cache_read_tokens=u.cache_read_input_tokens or 0,
                      cache_write_tokens=u.cache_creation_input_tokens or 0, output_tokens=u.output_tokens)
        ttl = "1h" if any(b.cache == "1h" for b in req.system) else "5m"
        # The API reports cache writes per TTL; price each at its own rate. Without that breakdown, fall back to the
        # request's longest TTL (an upper bound).
        w1h = getattr(getattr(u, "cache_creation", None), "ephemeral_1h_input_tokens", None)
        try:                                             # the call is paid either way: a missing price must not lose it
            cost = price(req.model, usage, ttl, write_1h_tokens=w1h)
        except Exception:                                # noqa: BLE001
            cost = 0.0
        return ModelResponse(text=text, stop_reason=msg.stop_reason or "end_turn", usage=usage, model=req.model,
                             latency_ms=int((time.perf_counter() - t0) * 1000), cost_usd=cost,
                             request_id=getattr(msg, "_request_id", None))


# ---------- OpenAI and OpenAI-compatible providers ----------

class OpenAIProvider:
    """The Chat Completions API: OpenAI itself, or any compatible server (OpenRouter, Groq, Together, and local ones such
    as Ollama or LM Studio, free and offline). No SDK: one HTTPS POST per call.

    `model` replaces the game's own model names (which name Claude models). Cost comes from rules/pricing.json when the
    model is listed there, from `price_in`/`price_out` (USD per million tokens) when given, else it is reported as 0 and
    flagged `unpriced` (a local model costs nothing; a paid one the table lacks should be given its prices)."""

    self_priced = True                                  # call() must not bill an unlisted model at the dearest price

    def __init__(self, model: str, base_url: str | None = None, api_key: str | None = None,
                 price_in: float | None = None, price_out: float | None = None):
        import os
        self.model = model
        self.base_url = (base_url or os.environ.get("OPENAI_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
        self.api_key = api_key if api_key is not None else os.environ.get("OPENAI_API_KEY", "")
        self.prices = (price_in, price_out) if price_in is not None and price_out is not None else None
        self.official = "api.openai.com" in self.base_url
        import ipaddress
        import urllib.parse
        host = (urllib.parse.urlparse(self.base_url).hostname or "").lower()
        try:
            self.local = host == "localhost" or ipaddress.ip_address(host).is_private or ipaddress.ip_address(host).is_loopback
        except ValueError:
            self.local = host.endswith(".local") or host == "host.docker.internal"   # a model on this computer or this network

    def _post(self, body: dict, timeout: float) -> dict:
        import urllib.error
        import urllib.request
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        req = urllib.request.Request(self.base_url + "/chat/completions", data=json.dumps(body).encode(), headers=headers,
                                     method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            detail = e.read()[:300].decode(errors="replace")
            raise ProviderError(f"api {e.code}: {detail}", e.code == 429 or e.code >= 500) from e
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            raise ProviderError(f"connection: {e}", True) from e

    def complete(self, req: ModelRequest) -> ModelResponse:
        system = "\n\n".join(b.text for b in req.system)
        body = {"model": self.model, "messages": ([{"role": "system", "content": system}] if system else []) + req.messages}
        body["max_completion_tokens" if self.official else "max_tokens"] = req.max_tokens
        if req.stop_sequences:
            body["stop"] = req.stop_sequences[:4]
        if self.local and not req.thinking:              # a local thinking model (qwen3 and the like) otherwise spends the
            body["reasoning_effort"] = "none"           # whole token budget thinking and returns nothing (measured 2026-12-01)
        if (req.metadata or {}).get("temperature") is not None:   # the interpreter reads, it does not create: the same line, the same reading
            body["temperature"] = req.metadata["temperature"]
        md = req.metadata or {}
        schema, strict = md.get("response_schema"), True
        if not schema:                                    # json_schema (the model reader, the referee) is a hint: not strict, validated by the caller
            schema, strict = md.get("json_schema"), False
        if schema:                                        # a structured reply (the interpreter, small narration): the server enforces it
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": req.purpose or "reply", "schema": schema, "strict": strict}}
        t0 = time.perf_counter()
        out = self._post(body, req.timeout_s)
        choice = (out.get("choices") or [{}])[0]
        text = (choice.get("message") or {}).get("content") or ""
        u = out.get("usage") or {}
        cached = (u.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
        usage = Usage(input_tokens=max(0, (u.get("prompt_tokens") or 0) - cached), cache_read_tokens=cached,
                      output_tokens=u.get("completion_tokens") or 0)
        stop = {"length": "max_tokens", "content_filter": "refusal"}.get(choice.get("finish_reason"), "end_turn")
        unpriced = False
        if self.model in PRICING["per_million_tokens"]:
            cost = price(self.model, usage)
        elif self.prices:
            cost = round(((usage.input_tokens + usage.cache_read_tokens) * self.prices[0]
                          + usage.output_tokens * self.prices[1]) / 1_000_000, 8)
        else:                                             # a local model costs nothing; a remote one with no price is unknown, flagged
            cost, unpriced = 0.0, not self.local
        return ModelResponse(text=text, stop_reason=stop, usage=usage, model=self.model,
                             latency_ms=int((time.perf_counter() - t0) * 1000), cost_usd=cost, request_id=out.get("id"),
                             unpriced=unpriced)


class ModelOverride:
    """Any provider, with every request sent to one named model (`--model`)."""

    def __init__(self, inner, model: str):
        self.inner, self.model = inner, model
        self.self_priced = getattr(inner, "self_priced", False)

    def complete(self, req: ModelRequest) -> ModelResponse:
        import dataclasses
        return self.inner.complete(dataclasses.replace(req, model=self.model))


# ---------- local provider (free play) ----------

_LOOPBACK = {"127.0.0.1", "localhost", "::1"}
_REASONING = re.compile(r"<think>.*?</think>|<\|channel>thought.*?<channel\|>"
                        r"|<\|channel\|>analysis.*?(?:<\|end\|>|(?=<\|start\|>)|(?=<\|channel\|>final))", re.S)
_HARMONY_FINAL = re.compile(r"<\|start\|>assistant|<\|channel\|>final<\|message\|>|<\|return\|>|<\|end\|>")


def request_schema(req: ModelRequest) -> dict | None:
    """The JSON schema a request asks its answer to follow: `json_schema` (a decoding hint) or `response_schema`
    (runtime/reading.py, enforced where the server can)."""
    md = req.metadata or {}
    return md.get("json_schema") or md.get("response_schema")


def strip_reasoning(text: str) -> str:
    """A model's private reasoning, when a server leaves it in the answer, is never narration: closed <think> blocks,
    Gemma's thought channel and gpt-oss's harmony analysis channel are cut, and an answer that is only an unclosed
    <think> is empty (the caller treats it as no answer)."""
    if "<" not in text:
        return text
    out = _HARMONY_FINAL.sub("", _REASONING.sub("", text))
    if "<think>" in out:                                 # opened and never closed: all of it is reasoning
        out = out[:out.index("<think>")]
    return out.strip() if out != text else text


class LocalProvider:
    """A model served on this machine: Ollama (`dialect="ollama"`, POST /api/chat) or any OpenAI-compatible server
    (`dialect="openai"`, POST /v1/chat/completions: LM Studio, llama.cpp server, vLLM). Standard library only.

    Cache blocks mean nothing here: they are joined into one system message (the prefix stays byte-stable, so the
    server's own prompt reuse still works). `req.model` names a Claude model and is ignored; the server's model is
    `self.model`. Calls are priced at the zero `local` row of rules/pricing.json and are not `simulated` (they are
    real calls that cost nothing). A non-loopback `base_url` is refused unless `allow_remote`: player text must not
    leave the machine by a typo. `metadata["json_schema"]` is passed on as a decoding hint only; callers still
    validate the answer as they do for every provider."""
    live = True                                          # texture.is_live: a real model

    def __init__(self, base_url: str = "http://127.0.0.1:11434", model: str = "gemma4:12b", dialect: str = "ollama",
                 num_ctx: int = 8192, api_key: str | None = None, allow_remote: bool = False, opener=None,
                 schema_retries: int = 1):
        import urllib.parse
        import urllib.request
        if dialect not in ("ollama", "openai"):
            raise ValueError(f"dialect must be ollama or openai, not {dialect!r}")
        if urllib.parse.urlsplit(base_url).hostname not in _LOOPBACK and not allow_remote:
            raise ValueError(f"{base_url} is not on this machine; pass allow_remote=True to send prompts to it")
        self.base, self.model, self.dialect, self.num_ctx, self.key = base_url.rstrip("/"), model, dialect, num_ctx, api_key
        self._extras = True                              # thinking switches; dropped for good after a server refuses them
        self._schema_form = "json_schema"                # openai dialect: json_schema, then json_object, then no hint
        self.schema_retries = schema_retries             # a schema answer that fails validation is asked for again
        # no environment proxy: a local server must be reached directly
        self._open = opener or urllib.request.build_opener(urllib.request.ProxyHandler({})).open

    def _body(self, req: ModelRequest) -> tuple[str, dict]:
        msgs = [{"role": "system", "content": "\n\n".join(b.text for b in req.system)}] + list(req.messages)
        schema = request_schema(req)
        if self.dialect == "ollama":
            opts = {"num_predict": req.max_tokens, "num_ctx": self.num_ctx}
            if req.stop_sequences:
                opts["stop"] = req.stop_sequences
            if req.metadata.get("temperature") is not None:
                opts["temperature"] = req.metadata["temperature"]
            body = {"model": self.model, "messages": msgs, "stream": False, "keep_alive": "30m", "options": opts}
            if self._extras:
                body["think"] = bool(req.thinking)       # a model that cannot think refuses the key: see complete()
            if schema:
                body["format"] = schema                  # grammar-constrained decoding
            return "/api/chat", body
        body = {"model": self.model, "messages": msgs, "stream": False, "max_tokens": req.max_tokens}
        if req.stop_sequences:
            body["stop"] = req.stop_sequences[:4]        # OpenAI-compatible servers take at most 4
        if req.metadata.get("temperature") is not None:
            body["temperature"] = req.metadata["temperature"]
        if self._extras:                                 # llama.cpp / vLLM: thinking models (Qwen) think unless told not to
            body["chat_template_kwargs"] = {"enable_thinking": bool(req.thinking)}
        if schema and self._schema_form == "json_schema":     # OpenAI wrapper form: llama-server, vLLM, LM Studio
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "out", "schema": schema}}
        elif schema and self._schema_form == "json_object":   # llama-cpp-python's server takes only text / json_object
            body["response_format"] = {"type": "json_object", "schema": schema}
        return "/v1/chat/completions", body

    _SCHEMA_REFUSAL = re.compile(r"response_format|json_schema|json_object", re.I)

    def _schema_refused(self, e: "ProviderError", req: ModelRequest) -> bool:
        """A server that refused the schema hint (400/422, or llama-cpp-python's 500 for a validation error that names
        response_format): step down to the next form and say so. The answer is validated by the caller either way."""
        if self.dialect != "openai" or not request_schema(req) or self._schema_form == "none":
            return False
        if getattr(e, "status", None) not in (400, 422, 500) or not self._SCHEMA_REFUSAL.search(getattr(e, "body", "")):
            return False
        self._schema_form = "json_object" if self._schema_form == "json_schema" else "none"
        return True

    def complete(self, req: ModelRequest) -> ModelResponse:
        """One answer. With `metadata["json_schema"]`, the answer is validated against the schema (servers that claim
        constrained decoding still drop keywords or ignore it under some chat templates) and asked for again, with the
        validation error, up to `schema_retries` times. The last answer is returned either way, with the usage of every
        attempt: the caller validates it as it does for every provider and falls back when it fails."""
        schema = request_schema(req)
        r = self._complete_once(req)
        if not schema:
            return r
        usage, attempts = Usage(input_tokens=r.usage.input_tokens, output_tokens=r.usage.output_tokens), 1
        for _ in range(self.schema_retries):
            err = schema_error(r.text, schema)
            if err is None:
                break
            retry = dataclasses.replace(req, messages=list(req.messages) + [
                {"role": "assistant", "content": r.text[:2000]},
                {"role": "user", "content": f"That reply is not valid: {err}. Reply again with only one JSON object that "
                                            "matches the required schema, and nothing else."}])
            r = self._complete_once(retry)
            usage.input_tokens += r.usage.input_tokens
            usage.output_tokens += r.usage.output_tokens
            attempts += 1
        r.usage = usage
        r.schema_attempts = attempts
        return r

    def _complete_once(self, req: ModelRequest) -> ModelResponse:
        for _ in range(3):                                 # at most: schema form twice, thinking switch once
            try:
                return self._complete(req)
            except ProviderError as e:
                if self._schema_refused(e, req):         # the schema hint, not the thinking switch, was refused
                    continue
                # a server or model that does not take the thinking switch answers 400: ask once more without it, and
                # leave it off from then on
                if not (self._extras and getattr(e, "status", None) == 400):
                    raise
                self._extras = False
        return self._complete(req)

    def _complete(self, req: ModelRequest) -> ModelResponse:
        import urllib.error
        import urllib.request
        path, body = self._body(req)
        headers = {"Content-Type": "application/json"}
        if self.key:
            headers["Authorization"] = f"Bearer {self.key}"
        r = urllib.request.Request(self.base + path, json.dumps(body).encode(), headers, method="POST")
        t0 = time.perf_counter()
        try:
            with self._open(r, timeout=req.timeout_s) as resp:
                data = json.loads(resp.read())
        except urllib.error.HTTPError as e:
            err = ProviderError(f"local {e.code}", e.code >= 500 or e.code in (408, 429))
            err.status = e.code
            try:
                err.body = e.read(4000).decode("utf-8", "replace")
            except Exception:                            # noqa: BLE001 - the body only explains the status
                err.body = ""
            raise err from e
        except (urllib.error.URLError, OSError) as e:    # down, loading a model, or slow: transient
            raise ProviderError(f"connection: {type(e).__name__}", True) from e
        except ValueError as e:                          # not JSON
            raise ProviderError("bad answer from local server", True) from e
        if self.dialect == "ollama":
            text = (data.get("message") or {}).get("content") or ""   # `thinking` is a separate field: never shown
            done = data.get("done_reason")
            usage = Usage(input_tokens=data.get("prompt_eval_count") or 0, output_tokens=data.get("eval_count") or 0)
        else:
            ch = (data.get("choices") or [{}])[0]
            text, done = (ch.get("message") or {}).get("content") or "", ch.get("finish_reason")
            u = data.get("usage") or {}
            usage = Usage(input_tokens=u.get("prompt_tokens") or 0, output_tokens=u.get("completion_tokens") or 0)
        text = strip_reasoning(text)
        if not usage.input_tokens:                       # some servers omit counts
            usage.input_tokens = sum(estimate_tokens(m["content"]) for m in body["messages"])
        if not usage.output_tokens:
            usage.output_tokens = estimate_tokens(text)
        # servers strip a matched stop sequence and report "stop" either way; when one was asked for, report it as hit
        stop = "max_tokens" if done == "length" else "stop_sequence" if req.stop_sequences and done == "stop" else "end_turn"
        return ModelResponse(text=text, stop_reason=stop, usage=usage, model="local",
                             latency_ms=int((time.perf_counter() - t0) * 1000), cost_usd=0.0)


def schema_error(text: str, schema: dict) -> str | None:
    """None when `text` is one JSON object valid against `schema`; else a short reason, fit to show the model."""
    import jsonschema
    try:
        obj = json.loads(text)
    except ValueError as e:
        return f"not JSON ({e.msg} at character {e.pos})"
    try:
        err = jsonschema.exceptions.best_match(jsonschema.Draft202012Validator(schema).iter_errors(obj))
    except jsonschema.exceptions.SchemaError:
        return None                                    # a schema we cannot check is no reason to ask again
    if err is None:
        return None
    where = "/".join(str(x) for x in err.absolute_path) or "the top level"
    return f"at {where}: {err.message}"[:300]


PROVIDERS = {"anthropic": "Claude through the Anthropic API (ANTHROPIC_API_KEY)",
             "openai": "OpenAI (OPENAI_API_KEY); default model gpt-5-mini",
             "compatible": "any OpenAI-compatible server: --base-url, e.g. https://openrouter.ai/api/v1",
             "ollama": "a free model on this machine through Ollama (default http://127.0.0.1:11434, model gemma4:12b)",
             "local": "a free model on this machine through an OpenAI-compatible server: LM Studio, llama.cpp, vLLM "
                      "(default http://127.0.0.1:1234; --model names the server's model)"}

LOCAL_DEFAULTS = {"ollama": ("http://127.0.0.1:11434", "gemma4:12b"), "local": ("http://127.0.0.1:1234", "local-model")}


def make_provider(kind: str, model: str | None = None, base_url: str | None = None, price_in: float | None = None,
                  price_out: float | None = None, num_ctx: int = 8192):
    """The live provider a player chose. `ollama` and `local` are LocalProvider: loopback only, schema fallback and
    validate-and-retry for structured answers, reasoning kept out of narration, priced at zero."""
    if kind == "anthropic":
        p = AnthropicProvider()
        return ModelOverride(p, model) if model else p
    if kind == "openai":
        return OpenAIProvider(model or "gpt-5-mini", base_url, price_in=price_in, price_out=price_out)
    if kind == "compatible":
        if not base_url and not __import__("os").environ.get("OPENAI_BASE_URL"):
            raise ValueError("--provider compatible needs --base-url (a free model on this machine: --provider ollama or local)")
        if not model:
            raise ValueError("--provider compatible needs --model (the model name the server knows, e.g. llama3.1)")
        return OpenAIProvider(model, base_url, price_in=price_in, price_out=price_out)
    if kind in LOCAL_DEFAULTS:
        url, default_model = LOCAL_DEFAULTS[kind]
        url = (base_url or url).rstrip("/")
        if url.endswith("/v1"):                          # LocalProvider adds the API path itself
            url = url[:-3]
        return LocalProvider(url, model or default_model, "ollama" if kind == "ollama" else "openai", num_ctx)
    raise ValueError(f"unknown provider {kind}; choose from {', '.join(PROVIDERS)}")


def call(provider: Provider, req: ModelRequest, retries: int = 1) -> ModelResponse:
    """Complete with bounded retries on retryable errors. Cost is filled from the price table when the
    provider did not compute it (scripted providers report model 'scripted' and cost zero)."""
    last = None
    for _ in range(retries + 1):
        try:
            r = provider.complete(req)
            if not r.cost_usd and not r.simulated and not getattr(provider, "self_priced", False):
                if r.model in PRICING["per_million_tokens"]:
                    r.cost_usd = price(r.model, r.usage)
                else:                                  # never silently free: bill at the dearest known model and flag it
                    r.cost_usd = max(price(m, r.usage) for m in PRICING["per_million_tokens"] if m != "scripted")
                    r.unpriced = True                  # flagged on the response: the game that paid for it reports it
            return r
        except ProviderError as e:
            last = e
            if not e.retryable:
                break
        except (TimeoutError, ConnectionError) as e:   # a client's own timeout or dropped connection is transient (W1-NA)
            last = ProviderError(f"{'timeout' if isinstance(e, TimeoutError) else 'connection'}: {type(e).__name__}", True)
            last.__cause__ = e
    raise last
