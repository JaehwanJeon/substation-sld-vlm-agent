"""Every model the server's accounts can see, for the launch dialog, each labelled with
what is known of whether this harness can run it.

Only the providers' model-list endpoints are called (Anthropic GET /v1/models, OpenAI
GET /v1/models): metadata, no inference, no cost. The keys are the ones the extraction
itself reads from the environment (config.KEY_ENV); nothing here returns or logs them,
and a provider's error text never reaches the page -- it gets a reference to quote, and
the server log gets the reference with the error's type.

The labels claim nothing the evidence does not show:
  compatible    a run of this harness with the model was submitted here (runs/); the
                label names the run. Nothing else makes a model compatible: a model
                list cannot say that a whole run works.
  incompatible  the provider's list itself says the model rejects something the
                driver always sends (drivers.py, baseline.py). Only Anthropic's list
                says enough: no image input, no thinking type "adaptive", or a
                max_tokens cap below ANTHROPIC_MAX_TOKENS.
  unknown       everything else, with what is known in the reason: for Anthropic the
                checks the list passed (a cap the list leaves out is "not reported",
                never assumed); for OpenAI, whose list is id, created and owned_by only,
                a name that suggests a specialised family (embeddings, audio, images,
                moderation, realtime, legacy completions) is given as `hint`, marked
                unverified, and the model stays selectable.
Every ID the provider lists is kept.
"""
from __future__ import annotations

import logging
import os
import re
import threading
import time
import uuid

from nf import ROOT
from nf.runs import read_run
from .config import ANTHROPIC_MAX_TOKENS, DEFAULT_MODELS, KEY_ENV

logger = logging.getLogger("uvicorn.error")

RUNS = ROOT / "runs"
TIMEOUT_S = 15          # per request; a listing is a few small pages
RETRIES = 1
TTL_S = 600             # a list is kept this long unless refreshed
MAX_PAGES = 50          # Anthropic pages of 1000; far beyond any account


class NoKey(Exception):
    """The server's environment has no key for this provider."""


def _key(provider: str) -> None:
    if not os.environ.get(KEY_ENV[provider]):
        raise NoKey(KEY_ENV[provider])


def _anthropic():
    _key("anthropic")
    import anthropic
    return anthropic.Anthropic(timeout=TIMEOUT_S, max_retries=RETRIES)


def _openai():
    _key("openai-responses")
    import openai
    return openai.OpenAI(timeout=TIMEOUT_S, max_retries=RETRIES)


CLIENTS = {"anthropic": _anthropic, "openai-responses": _openai}


def _plain(m) -> dict:
    if isinstance(m, dict):
        return m
    return m.to_dict() if hasattr(m, "to_dict") else dict(m)


def _list_anthropic(client) -> list[dict]:
    """Every page, by the documented cursor: after_id = the last page's last_id."""
    out, seen, after = [], set(), None
    for _ in range(MAX_PAGES):
        page = client.models.list(limit=1000, **({"after_id": after} if after else {}))
        for m in page.data:
            m = _plain(m)
            if m["id"] not in seen:
                seen.add(m["id"])
                out.append(m)
        after = page.last_id
        if not page.has_more or not after:
            return out
    raise RuntimeError(f"model list longer than {MAX_PAGES} pages")


def _list_openai(client) -> list[dict]:
    """The list is not paginated as documented; iterating the SDK's page follows any
    next page it reports all the same."""
    return [_plain(m) for m in client.models.list()]


LISTERS = {"anthropic": _list_anthropic, "openai-responses": _list_openai}


# ── labels ──────────────────────────────────────────────────────────────────

def _ran_here() -> dict[tuple[str, str], str]:
    """(provider, model) -> a run of this harness here that ended submitted."""
    out = {}
    for d in sorted(RUNS.iterdir()) if RUNS.exists() else []:
        try:
            rec = read_run(d) if d.is_dir() else {}
        except ValueError:
            continue
        if rec.get("outcome") != "submitted" or rec.get("condition", "tools") != "tools":
            continue
        for m in {rec.get("model"), *(rec.get("model_served") or [])} - {None}:
            out.setdefault((rec.get("provider", "anthropic"), m), d.name)
    return out


def _yes(caps: dict, *path) -> bool | None:
    for k in path:
        caps = caps.get(k) if isinstance(caps, dict) else None
    return caps.get("supported") if isinstance(caps, dict) else None


UNTRIED = "never run with this harness here"


def _anthropic_label(m: dict) -> tuple[str, str, str | None]:
    caps = m.get("capabilities") or {}
    if _yes(caps, "image_input") is False:
        return "incompatible", "listed without image input: the harness sends the drawing as images", None
    if _yes(caps, "thinking", "types", "adaptive") is False:
        return "incompatible", ("listed without thinking type 'adaptive', which the harness "
                                "always sends (running it would take a driver change)"), None
    cap = m.get("max_tokens")
    if isinstance(cap, int) and cap < ANTHROPIC_MAX_TOKENS:
        return "incompatible", (f"listed output cap {cap} is below the max_tokens "
                                f"{ANTHROPIC_MAX_TOKENS} the harness sends"), None
    if not caps:
        return "unknown", f"the model list gives no capabilities for it; {UNTRIED}", None
    said = {True: "yes", False: "no", None: "not reported"}
    checks = [f"image input {said[_yes(caps, 'image_input')]}",
              f"adaptive thinking {said[_yes(caps, 'thinking', 'types', 'adaptive')]}",
              f"output cap {cap} ≥ {ANTHROPIC_MAX_TOKENS}" if isinstance(cap, int)
              else "output cap not reported"]
    return "unknown", (f"listed: {', '.join(checks)}; tool use is not in the list; {UNTRIED}"), None


# Name patterns that SUGGEST a model for another endpoint. A suggestion only: a name is
# not evidence, so a match is a hint on an unknown model, never a reason to disable it.
OPENAI_HINTS = [
    (re.compile(r"embedding"), "an embeddings model"),
    (re.compile(r"whisper|transcribe|(^|-)tts(-|$)|audio"), "an audio model"),
    (re.compile(r"realtime"), "a realtime (speech) model"),
    (re.compile(r"dall-e|gpt-image|sora"), "an image or video generation model"),
    (re.compile(r"moderation"), "a moderation model"),
    (re.compile(r"^(babbage|davinci)-\d+$|-instruct\b"), "a legacy completions model"),
]


def _openai_label(m: dict) -> tuple[str, str, str | None]:
    reason = ("the OpenAI model list carries no capability data: image input, tools on the "
              f"Responses API and reasoning effort 'high' are untried for it; {UNTRIED}")
    for pat, what in OPENAI_HINTS:
        if pat.search(m["id"]):
            return "unknown", f"its name suggests {what} (not verified); " + reason, what
    return "unknown", reason, None


def label(provider: str, m: dict, ran: dict) -> dict:
    status, reason, hint = (_anthropic_label if provider == "anthropic" else _openai_label)(m)
    run = ran.get((provider, m["id"]))
    if run and status != "incompatible":
        status, reason = "compatible", f"a run of this harness with it was submitted here ({run})"
    life = m.get("lifecycle")
    if life and life != "active":
        reason += f" · {life}"
    if m.get("shutdown_date"):
        reason += f" · shutdown {m['shutdown_date']}"
    return {"id": m["id"], "name": m.get("display_name") or "",
            "created": m.get("created_at") or m.get("created"),
            "status": status, "reason": reason, "hint": hint,
            "default": m["id"] == DEFAULT_MODELS[provider]}


# ── the cache ───────────────────────────────────────────────────────────────

_cache: dict[str, dict] = {}                 # provider -> the last good answer
_locks = {p: threading.Lock() for p in CLIENTS}


def listing(provider: str, refresh: bool = False) -> dict:
    """The provider's models, labelled. Cached per provider for TTL_S; refresh lists
    afresh. A failed listing keeps the last good one, marked stale."""
    if provider not in CLIENTS:
        raise KeyError(provider)
    with _locks.setdefault(provider, threading.Lock()):
        hit = _cache.get(provider)
        if hit and not refresh and time.time() - hit["fetched"] < TTL_S:
            return {**hit["answer"], "cached": True}
        error = None
        try:
            raw = LISTERS[provider](CLIENTS[provider]())
            ran = _ran_here()
            ms = [label(provider, m, ran) for m in raw]
            order = {"compatible": 0, "unknown": 1, "incompatible": 2}
            ms.sort(key=lambda x: (not x["default"], order[x["status"]], bool(x["hint"]), x["id"]))
            answer = {"provider": provider, "ok": True, "stale": False, "error": None,
                      "default_model": DEFAULT_MODELS[provider], "models": ms,
                      "fetched_at": time.strftime("%Y-%m-%d %H:%M:%S")}
            _cache[provider] = {"fetched": time.time(), "answer": answer}
            return {**answer, "cached": False}
        except NoKey as e:
            error = f"no API key for {provider} on the server ({e.args[0]} is not set)"
        except Exception as e:      # the provider's own words stay in the server log
            ref = uuid.uuid4().hex[:8]
            logger.warning("reference %s: listing %s models failed: %s (status %s)", ref,
                           provider, type(e).__name__, getattr(e, "status_code", "-"))
            error = f"the model list could not be fetched from {provider} (reference {ref})"
        if hit:
            return {**hit["answer"], "stale": True, "error": error, "cached": True}
        return {"provider": provider, "ok": False, "stale": False, "error": error,
                "default_model": DEFAULT_MODELS[provider], "models": [],
                "fetched_at": None, "cached": False}
