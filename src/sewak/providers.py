"""Model providers: one streaming interface over Claude, OpenAI, Gemini and local models.

    --model claude-opus-5-5            Claude (default; also anthropic:<model>)
    --model claude-code:sonnet         Claude through your signed-in Claude Code CLI (no key)
    --model openai:<model>             OpenAI             OPENAI_API_KEY
    --model gemini:<model>             Google Gemini      GEMINI_API_KEY (or GOOGLE_API_KEY)
    --model ollama:<model>             Ollama on this Mac (no key)
    --model local:<model>              LM Studio or any OpenAI-compatible server (--base-url)

Everything but Claude goes through the OpenAI chat-completions format, which
OpenAI, Gemini, Ollama, LM Studio and vLLM all accept. The model must accept images.
"""

from __future__ import annotations

import os
from collections.abc import Iterator

# vendor: (default base URL, API key variables in order of preference)
OPENAI_COMPATIBLE = {
    "openai": (None, ("OPENAI_API_KEY",)),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai/", ("GEMINI_API_KEY", "GOOGLE_API_KEY")),
    "ollama": ("http://localhost:11434/v1", ()),
    "local": ("http://localhost:1234/v1", ()),  # LM Studio's default
}
VENDORS = {"anthropic", "claude-code", *OPENAI_COMPATIBLE}

Part = tuple[str, str]  # ("text", text) or ("image", base64 JPEG)


class Refused(Exception):
    """The model declined the request."""


class ProviderError(Exception):
    """Missing key, unreachable server: a message the user can act on."""


def split(spec: str) -> tuple[str, str]:
    """'ollama:qwen2.5vl:3b' -> ('ollama', 'qwen2.5vl:3b'); a bare name is Claude."""
    if spec.lower() == "claude-code":
        return "claude-code", "sonnet"
    vendor, _, model = spec.partition(":")
    if model and vendor.lower() in VENDORS:
        return vendor.lower(), model
    return "anthropic", spec


def stream(spec: str, system: str, parts: list[Part], effort: str = "low",
           base_url: str | None = None) -> Iterator[str]:
    """Yield the reply's text as it is generated."""
    vendor, model = split(spec)
    if vendor == "anthropic":
        yield from _anthropic(model, system, parts, effort)
    elif vendor == "claude-code":
        from . import claude_code

        try:
            yield from claude_code.stream(model, system, claude_content(parts), effort)
        except claude_code.Failed as e:
            raise ProviderError(str(e)) from None
    else:
        yield from strip_thinking(_openai_compatible(vendor, model, system, parts, base_url))


def end_task() -> None:
    """Forget the conversation, for providers that keep one."""
    from . import claude_code

    claude_code.restart()


def prewarm(spec: str, system: str, effort: str = "low") -> None:
    """Get a model ready before the first request, where that helps."""
    vendor, model = split(spec)
    if vendor == "claude-code":
        from . import claude_code

        try:
            claude_code.prewarm(model, system, effort)
        except claude_code.Failed:
            pass  # reported properly on the first real request


def claude_content(parts: list[Part]) -> list[dict]:
    return [
        {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": v}} if k == "image"
        else {"type": "text", "text": v}
        for k, v in parts
    ]


def _anthropic(model: str, system: str, parts: list[Part], effort: str) -> Iterator[str]:
    import anthropic

    try:
        with anthropic.Anthropic().beta.messages.stream(
            model=model,
            max_tokens=4000,
            system=system,
            output_config={"effort": effort},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            messages=[{"role": "user", "content": claude_content(parts)}],
        ) as s:
            yield from s.text_stream
            if s.get_final_message().stop_reason == "refusal":
                raise Refused
    except anthropic.AuthenticationError:
        raise ProviderError("Claude: no valid credentials. Run `ant auth login` or set ANTHROPIC_API_KEY.") from None
    except anthropic.APIConnectionError:
        raise ProviderError("Claude: cannot reach the API. Check your internet connection.") from None


def _openai_compatible(vendor: str, model: str, system: str, parts: list[Part],
                       base_url: str | None) -> Iterator[str]:
    import openai

    default_url, key_vars = OPENAI_COMPATIBLE[vendor]
    key = next((os.environ[v] for v in key_vars if os.environ.get(v)), None)
    if key_vars and not key:
        raise ProviderError(f"{vendor}: set {key_vars[0]} to your API key.")
    url = base_url or default_url
    client = openai.OpenAI(base_url=url, api_key=key or vendor)  # local servers ignore the key
    content = [
        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{v}"}} if k == "image"
        else {"type": "text", "text": v}
        for k, v in parts
    ]
    try:
        chunks = client.chat.completions.create(
            model=model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": content}],
            stream=True,
            **({"temperature": 0} if not key_vars else {}),  # steadier small local models; some cloud models reject it
        )
        for chunk in chunks:
            if not chunk.choices:
                continue
            choice = chunk.choices[0]
            if choice.delta and choice.delta.content:
                yield choice.delta.content
            if choice.finish_reason == "content_filter":
                raise Refused
    except openai.AuthenticationError:
        raise ProviderError(f"{vendor}: the API key was rejected.") from None
    except openai.NotFoundError:
        hint = f" Pull it first: ollama pull {model}" if vendor == "ollama" else ""
        raise ProviderError(f"{vendor}: no model named {model!r}.{hint}") from None
    except openai.APIConnectionError:
        hint = " Is Ollama running? Start it with: ollama serve" if vendor == "ollama" else ""
        raise ProviderError(f"{vendor}: cannot reach {url or 'the API'}.{hint}") from None
    except openai.BadRequestError as e:
        raise ProviderError(f"{vendor}: request rejected ({e.message}). The model must accept images.") from None


def strip_thinking(chunks: Iterator[str]) -> Iterator[str]:
    """Drop <think>...</think> blocks that reasoning models (Qwen3, DeepSeek-R1) stream as text.

    Their reasoning can contain command-shaped lines; only the answer may run.
    """
    buf, thinking = "", False
    for chunk in chunks:
        buf += chunk
        while True:
            if thinking:
                end = buf.find("</think>")
                if end < 0:
                    buf = buf[-len("</think>"):]  # keep a possible partial closing tag
                    break
                buf, thinking = buf[end + len("</think>"):], False
            else:
                start = buf.find("<think>")
                if start < 0:
                    keep = _partial_tag(buf, "<think>")
                    if len(buf) > keep:
                        yield buf[: len(buf) - keep]
                    buf = buf[len(buf) - keep:]
                    break
                if start:
                    yield buf[:start]
                buf, thinking = buf[start + len("<think>"):], True
    if buf and not thinking:
        yield buf


def _partial_tag(text: str, tag: str) -> int:
    """Length of the longest suffix of text that is a prefix of tag."""
    for n in range(min(len(tag) - 1, len(text)), 0, -1):
        if text.endswith(tag[:n]):
            return n
    return 0
