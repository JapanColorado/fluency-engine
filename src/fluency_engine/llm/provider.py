"""LLM providers behind one interface, so a policy or pricing change is a config flip.

* ``ClaudeCLIProvider`` runs ``claude -p`` (Claude Code, signed in with your own Claude
  plan) with no tools, no settings, no MCP and a replaced system prompt, so each call
  carries ~2k tokens of overhead. Draws on your plan's usage limits. Suitable for
  batch generation (overnight episodes, Echo contexts), not for real-time voice.
* ``AnthropicAPIProvider`` uses the Messages API with ``ANTHROPIC_API_KEY`` (needed
  later for low-latency Cast calls; usable for batch too).
* ``FakeProvider`` returns scripted responses for tests.

All providers take a JSON Schema and return parsed JSON (structured outputs).
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol


class LLMError(RuntimeError):
    pass


@dataclass
class LLMResult:
    data: dict[str, Any]
    model: str
    duration_s: float
    usage: dict[str, Any] = field(default_factory=dict)
    cost_usd: float | None = None

    def meta(self) -> dict[str, Any]:
        return {"model": self.model, "duration_s": round(self.duration_s, 2), "usage": self.usage,
                "cost_usd": self.cost_usd}


class LLMProvider(Protocol):
    name: str

    def complete_json(self, *, system: str, prompt: str, schema: dict[str, Any], model: str,
                      effort: str | None = None, max_tokens: int = 16000) -> LLMResult: ...


class ClaudeCLIProvider:
    name = "claude_cli"

    def __init__(self, binary: str = "claude", timeout_s: int = 600) -> None:
        self.binary = binary
        self.timeout_s = timeout_s
        # Run in an empty directory so no CLAUDE.md / project settings leak into prompts.
        self._cwd = tempfile.mkdtemp(prefix="fe-claude-")

    def complete_json(self, *, system: str, prompt: str, schema: dict[str, Any], model: str,
                      effort: str | None = None, max_tokens: int = 16000) -> LLMResult:
        cmd = [
            self.binary, "-p",
            "--model", model,
            "--system-prompt", system,
            "--tools", "",
            "--output-format", "json",
            "--json-schema", json.dumps(schema, ensure_ascii=False),
            "--no-session-persistence",
            "--setting-sources", "",
            "--strict-mcp-config",
            "--disable-slash-commands",
        ]
        if effort:
            cmd += ["--effort", effort]
        t0 = time.monotonic()
        try:
            proc = subprocess.run(cmd, input=prompt, capture_output=True, text=True,
                                  timeout=self.timeout_s, cwd=self._cwd, env=os.environ.copy())
        except FileNotFoundError as e:
            raise LLMError(f"`{self.binary}` not found; install Claude Code and sign in") from e
        except subprocess.TimeoutExpired as e:
            raise LLMError(f"claude -p timed out after {self.timeout_s}s") from e
        dt = time.monotonic() - t0
        try:
            out = json.loads(proc.stdout)
        except json.JSONDecodeError as e:
            raise LLMError(f"claude -p returned non-JSON (exit {proc.returncode}): "
                           f"{proc.stdout[-500:]} {proc.stderr[-500:]}") from e
        if out.get("is_error") or out.get("subtype") != "success":
            raise LLMError(f"claude -p error: {out.get('subtype')} {str(out.get('result'))[:500]}")
        data = out.get("structured_output")
        if data is None:
            try:
                data = json.loads(out.get("result") or "")
            except json.JSONDecodeError as e:
                raise LLMError("claude -p returned no structured output") from e
        used = list((out.get("modelUsage") or {}).keys())
        return LLMResult(data=data, model=used[0] if used else model, duration_s=dt,
                         usage=out.get("usage") or {}, cost_usd=out.get("total_cost_usd"))


class AnthropicAPIProvider:
    name = "anthropic_api"
    # Server-side refusal fallback is available for these models (opt-in beta).
    _FALLBACK_MODELS = {"claude-sonnet-5-5", "claude-opus-5-5", "claude-opus-5", "claude-fable-5-2"}

    def __init__(self, timeout_s: int = 600) -> None:
        import anthropic

        self._anthropic = anthropic
        self.client = anthropic.Anthropic(timeout=float(timeout_s))

    def complete_json(self, *, system: str, prompt: str, schema: dict[str, Any], model: str,
                      effort: str | None = None, max_tokens: int = 16000) -> LLMResult:
        output_config: dict[str, Any] = {"format": {"type": "json_schema", "schema": schema}}
        if effort:
            output_config["effort"] = effort
        kwargs: dict[str, Any] = dict(
            model=model,
            max_tokens=max_tokens,
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": prompt}],
            output_config=output_config,
        )
        t0 = time.monotonic()
        try:
            if model in self._FALLBACK_MODELS:
                resp = self.client.beta.messages.create(
                    betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs
                )
            else:
                resp = self.client.messages.create(**kwargs)
        except self._anthropic.APIError as e:
            raise LLMError(f"Messages API error: {e}") from e
        dt = time.monotonic() - t0
        if resp.stop_reason == "refusal":
            raise LLMError(f"model refused: {getattr(resp, 'stop_details', None)}")
        if resp.stop_reason == "max_tokens":
            raise LLMError("response hit max_tokens")
        text = next((b.text for b in resp.content if b.type == "text"), "")
        try:
            data = json.loads(text)
        except json.JSONDecodeError as e:
            raise LLMError(f"invalid JSON from model: {text[:300]}") from e
        usage = resp.usage.model_dump() if hasattr(resp.usage, "model_dump") else {}
        return LLMResult(data=data, model=resp.model, duration_s=dt, usage=usage)


class FakeProvider:
    """Scripted provider for tests: ``handler(system, prompt, schema) -> dict``."""

    name = "fake"

    def __init__(self, handler: Callable[[str, str, dict], dict]) -> None:
        self.handler = handler
        self.calls: list[dict] = []

    def complete_json(self, *, system: str, prompt: str, schema: dict[str, Any], model: str,
                      effort: str | None = None, max_tokens: int = 16000) -> LLMResult:
        self.calls.append({"system": system, "prompt": prompt, "schema": schema, "model": model})
        return LLMResult(data=self.handler(system, prompt, schema), model=f"fake:{model}", duration_s=0.0)


def make_provider(cfg) -> LLMProvider:
    if cfg.llm.provider == "claude_cli":
        return ClaudeCLIProvider(cfg.llm.claude_binary, cfg.llm.timeout_s)
    if cfg.llm.provider == "anthropic_api":
        return AnthropicAPIProvider(cfg.llm.timeout_s)
    raise ValueError(f"unknown llm.provider {cfg.llm.provider!r} (use claude_cli or anthropic_api)")
