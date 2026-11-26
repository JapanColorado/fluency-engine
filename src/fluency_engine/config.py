"""Configuration.

Settings come from (lowest to highest precedence): built-in defaults, a TOML file
(``$FE_CONFIG`` or ``<data_dir>/fluency.toml`` or ``./fluency.toml``), and a few
environment variables (``FE_DATA_DIR``, ``FE_LLM_PROVIDER``, ``FE_TOKEN``).
See ``fluency.example.toml`` in the repo root for every option.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field, fields, is_dataclass
from pathlib import Path
from typing import Any


@dataclass
class LLMConfig:
    # "claude_cli": `claude -p` signed in with your own Claude plan (batch generation).
    # "anthropic_api": Messages API with ANTHROPIC_API_KEY (needed later for real-time Cast calls).
    # "fake": deterministic offline provider for tests.
    provider: str = "claude_cli"
    generate_model: str = "claude-sonnet-5-5"
    critique_model: str = "claude-opus-5-5"
    realtime_model: str = "claude-haiku-5-5"
    claude_binary: str = "claude"
    timeout_s: int = 600
    # Effort for generation calls. Lower is faster/cheaper; raise if quality drops.
    effort: str = "medium"


@dataclass
class TTSConfig:
    provider: str = "voicevox"  # "voicevox" | "none" (client falls back to browser TTS)
    voicevox_url: str = "http://127.0.0.1:50021"
    narrator_speaker: int = 13  # 青山龍星 ノーマル; change to taste (see `fe tts speakers`)
    dialogue_speakers: list[int] = field(default_factory=lambda: [2, 13, 8, 3])
    speed_scale: float = 1.0


@dataclass
class LearnerConfig:
    native_language: str = "en"
    target_language: str = "ja"
    interests: list[str] = field(
        default_factory=lambda: [
            "economics",
            "computer science",
            "rationalist-style argument and decision making",
        ]
    )
    genres: list[str] = field(
        default_factory=lambda: ["explainer", "fiction", "dialogue", "news"]
    )
    # Coverage band for Edge Stream (expected fraction of known running tokens).
    coverage_min: float = 0.95
    coverage_target: float = 0.97
    targets_per_episode: int = 8
    episode_chars: int = 900  # approximate length of an episode body in characters
    new_cards_per_day: int = 15
    desired_retention: float = 0.9
    # Discrimination of the frequency-based prior (logit units per ln(rank)).
    prior_discrimination: float = 1.5


@dataclass
class ServerConfig:
    host: str = "0.0.0.0"
    port: int = 8765
    # Optional bearer token. Strongly recommended if the server is reachable beyond Tailscale.
    token: str = ""


@dataclass
class Config:
    data_dir: Path = field(default_factory=lambda: Path("var"))
    llm: LLMConfig = field(default_factory=LLMConfig)
    tts: TTSConfig = field(default_factory=TTSConfig)
    learner: LearnerConfig = field(default_factory=LearnerConfig)
    server: ServerConfig = field(default_factory=ServerConfig)

    @property
    def lexicon_path(self) -> Path:
        return self.data_dir / "lexicon.sqlite"

    @property
    def learner_path(self) -> Path:
        return self.data_dir / "learner.sqlite"

    @property
    def sources_dir(self) -> Path:
        return self.data_dir / "sources"

    @property
    def audio_dir(self) -> Path:
        return self.data_dir / "audio"

    def ensure_dirs(self) -> None:
        for p in (self.data_dir, self.sources_dir, self.audio_dir):
            p.mkdir(parents=True, exist_ok=True)


def _merge(obj: Any, data: dict[str, Any]) -> None:
    for f in fields(obj):
        if f.name not in data:
            continue
        cur = getattr(obj, f.name)
        val = data[f.name]
        if is_dataclass(cur) and isinstance(val, dict):
            _merge(cur, val)
        elif isinstance(cur, Path):
            setattr(obj, f.name, Path(val).expanduser())
        else:
            setattr(obj, f.name, val)


def load_config(path: str | os.PathLike[str] | None = None) -> Config:
    cfg = Config()
    if env_dir := os.environ.get("FE_DATA_DIR"):
        cfg.data_dir = Path(env_dir).expanduser()
    candidates: list[Path] = []
    if path:
        candidates.append(Path(path))
    if env_cfg := os.environ.get("FE_CONFIG"):
        candidates.append(Path(env_cfg))
    candidates += [cfg.data_dir / "fluency.toml", Path("fluency.toml")]
    for c in candidates:
        if c.is_file():
            with c.open("rb") as fh:
                _merge(cfg, tomllib.load(fh))
            break
    if env_dir:  # env wins over file for the data dir
        cfg.data_dir = Path(env_dir).expanduser()
    if prov := os.environ.get("FE_LLM_PROVIDER"):
        cfg.llm.provider = prov
    if tok := os.environ.get("FE_TOKEN"):
        cfg.server.token = tok
    return cfg
