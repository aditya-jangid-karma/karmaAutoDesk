"""One place that knows about every model, and one function to call any of them.

LiteLLM gives us a single call format for Ollama / vLLM, Claude and Grok.
Model names and endpoints come from settings, so nothing here needs editing
when you swap models.
"""
import time
from dataclasses import dataclass
from typing import Iterator

from .config import get_settings

DEMO_MODEL = "demo/echo"


@dataclass(frozen=True)
class ModelSpec:
    key: str
    label: str
    lane: str  # queue name = concurrency lane
    litellm_model: str
    api_base: str | None
    api_key: str
    available: bool


def registry() -> dict[str, ModelSpec]:
    s = get_settings()
    reg = {
        "local": ModelSpec("local", f"Local ({s.local_model.split('/')[-1]})", "local",
                           s.local_model, s.local_api_base or None, s.local_api_key or "not-needed", True),
        "claude": ModelSpec("claude", "Claude", "anthropic", s.claude_model, None,
                            s.anthropic_api_key, bool(s.anthropic_api_key)),
        "grok": ModelSpec("grok", "Grok", "xai", s.grok_model, None,
                          s.xai_api_key, bool(s.xai_api_key)),
    }
    for key, name in (("setup-claude", "Claude"), ("setup-qwen", "Qwen")):
        reg[key] = ModelSpec(key, f"{name} via Mac mini", "setup", "setup/" + name.lower(), s.setup_url,
                             s.setup_key, bool(s.setup_url and s.setup_key))
    if s.enable_demo_model:
        reg["demo"] = ModelSpec("demo", "Demo (echoes your prompt, no AI)", "local",
                                DEMO_MODEL, None, "", True)
    return reg


def resolve(model: str, private: bool) -> ModelSpec:
    """Pick the model that will run a task. Raises ValueError with a user-facing message."""
    reg = registry()
    if model == "auto":
        if private:
            return reg["local"]
        for key in ("claude", "grok", "local"):
            if reg[key].available:
                return reg[key]
    spec = reg.get(model)
    if spec is None or not spec.available:
        raise ValueError(f"Model '{model}' is not available. Check the API key in the server settings.")
    if private and spec.lane != "local":
        return reg["local"]  # private tasks never leave the local model
    return spec


def _demo_stream(prompt: str) -> Iterator[tuple]:
    text = f"Demo reply. You asked: {prompt}"
    for word in text.split(" "):
        time.sleep(0.03)
        yield ("token", word + " ")
    yield ("usage", (len(prompt.split()), len(text.split())))


SETUP_TIMEOUT_S = 120  # the Mac service answers in seconds when healthy; don't wait 10 minutes when it's stuck


def _setup_stream(spec: ModelSpec, system_prompt: str, prompt: str) -> Iterator[tuple]:
    """The Mac mini's /ask service: POST {model, question}, get {answer}. No streaming, so one chunk."""
    import json
    import urllib.request

    question = (system_prompt.strip() + "\n\n" if system_prompt.strip() else "") + prompt
    body = json.dumps({"model": spec.litellm_model.split("/", 1)[1], "question": question}).encode()
    req = urllib.request.Request(
        spec.api_base, data=body,
        headers={"Authorization": f"Bearer {spec.api_key}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=SETUP_TIMEOUT_S) as r:
            answer = json.loads(r.read()).get("answer") or ""
    except Exception as exc:
        # The Mac service is down or stuck (502 / timeout): answer with the local model instead of failing.
        reason = getattr(exc, "code", None) and f"HTTP {exc.code}" or type(exc).__name__
        yield ("token", f"_Note: {spec.label} did not answer ({reason}), so the local model answered instead._\n\n")
        yield from stream(registry()["local"], system_prompt, prompt)
        return
    yield ("token", answer)
    yield ("usage", (len(question.split()), len(answer.split())))


def stream(spec: ModelSpec, system_prompt: str, prompt: str, max_tokens: int | None = None,
           num_ctx: int | None = None) -> Iterator[tuple]:
    """Yield ("token", text) for each piece of output, then ("usage", (prompt_tokens, completion_tokens)).

    max_tokens caps the reply; num_ctx asks Ollama for a bigger context window than its default.
    """
    if spec.litellm_model == DEMO_MODEL:
        yield from _demo_stream(prompt)
        return

    if spec.litellm_model.startswith("setup/"):
        yield from _setup_stream(spec, system_prompt, prompt)
        return

    import litellm

    litellm.drop_params = True  # ignore params a provider doesn't support
    s = get_settings()
    messages = []
    if system_prompt.strip():
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": prompt})

    kwargs = dict(
        model=spec.litellm_model,
        messages=messages,
        stream=True,
        stream_options={"include_usage": True},
        timeout=s.task_timeout_s,
        max_tokens=max_tokens or s.max_output_tokens,
    )
    if num_ctx and spec.litellm_model.startswith("ollama"):
        kwargs["num_ctx"] = num_ctx  # Ollama's default window (often 4096 tokens) cuts long prompts off
    if spec.api_base:
        kwargs["api_base"] = spec.api_base
    if spec.api_key:
        kwargs["api_key"] = spec.api_key

    # Retry transient errors here. LiteLLM's own num_retries needs the 'tenacity' package, which isn't installed.
    for attempt in range(4):
        try:
            response = litellm.completion(**kwargs)
            break
        except Exception as exc:
            status = getattr(exc, "status_code", None)
            if attempt == 3 or status in (400, 401, 403, 404):
                raise
            time.sleep(2 * (attempt + 1))  # 2 s, 4 s, 6 s: model loading, rate limits, brief network drops

    usage = None
    produced = []
    for chunk in response:
        u = getattr(chunk, "usage", None)
        if u:
            usage = u
        choices = getattr(chunk, "choices", None)
        if choices:
            delta = getattr(choices[0], "delta", None)
            piece = getattr(delta, "content", None) if delta else None
            if piece:
                produced.append(piece)
                yield ("token", piece)

    if usage:
        yield ("usage", (getattr(usage, "prompt_tokens", 0) or 0, getattr(usage, "completion_tokens", 0) or 0))
    else:
        yield ("usage", (0, len("".join(produced).split())))
