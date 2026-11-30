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

import json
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
        self.client = client or anthropic.Anthropic(max_retries=max_retries)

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


def call(provider: Provider, req: ModelRequest, retries: int = 1) -> ModelResponse:
    """Complete with bounded retries on retryable errors. Cost is filled from the price table when the
    provider did not compute it (scripted providers report model 'scripted' and cost zero)."""
    last = None
    for _ in range(retries + 1):
        try:
            r = provider.complete(req)
            if not r.cost_usd and not r.simulated:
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
