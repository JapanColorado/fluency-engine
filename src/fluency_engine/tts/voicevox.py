"""Text-to-speech via a local VOICEVOX engine (https://voicevox.hiroshiba.jp/).

Run the engine on the home server, e.g.::

    docker run --rm -p 127.0.0.1:50021:50021 voicevox/voicevox_engine:cpu-latest

API: POST /audio_query?text=…&speaker=ID → AudioQuery JSON (accent phrases with
per-mora pitch — later used for pitch-accent work), then POST /synthesis?speaker=ID
with that JSON → WAV. Audio is synthesised per line so the reader can highlight
the current line and replay single lines.

VOICEVOX voices have per-character terms of use; personal use is generally fine but
check the credit requirements for the voices you pick.
"""

from __future__ import annotations

import json
from pathlib import Path

import httpx


class TTSError(RuntimeError):
    pass


class NullTTS:
    name = "none"

    def available(self) -> bool:
        return False

    def speakers(self) -> list[dict]:
        return []

    def synthesize(self, text: str, speaker: int, speed: float = 1.0) -> bytes:
        raise TTSError("TTS disabled (tts.provider = 'none'); the web app falls back to browser TTS")


class VoicevoxTTS:
    name = "voicevox"

    def __init__(self, base_url: str, timeout: float = 60.0, transport: httpx.BaseTransport | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        # VOICEVOX runs on localhost; never send it through the HTTPS proxy.
        self.client = httpx.Client(base_url=self.base_url, timeout=timeout, trust_env=False, transport=transport)

    def available(self) -> bool:
        try:
            return self.client.get("/version", timeout=3).status_code == 200
        except httpx.HTTPError:
            return False

    def speakers(self) -> list[dict]:
        r = self.client.get("/speakers")
        r.raise_for_status()
        return r.json()

    def audio_query(self, text: str, speaker: int) -> dict:
        r = self.client.post("/audio_query", params={"text": text, "speaker": speaker})
        if r.status_code != 200:
            raise TTSError(f"audio_query failed ({r.status_code}): {r.text[:200]}")
        return r.json()

    def synthesize(self, text: str, speaker: int, speed: float = 1.0, query: dict | None = None) -> bytes:
        q = query or self.audio_query(text, speaker)
        q["speedScale"] = speed
        r = self.client.post("/synthesis", params={"speaker": speaker}, content=json.dumps(q),
                             headers={"Content-Type": "application/json"})
        if r.status_code != 200:
            raise TTSError(f"synthesis failed ({r.status_code}): {r.text[:200]}")
        return r.content


def make_tts(cfg):
    if cfg.tts.provider == "voicevox":
        return VoicevoxTTS(cfg.tts.voicevox_url)
    return NullTTS()


def speaker_for(cfg, speaker_name: str, cast: list[str]) -> int:
    if not speaker_name:
        return cfg.tts.narrator_speaker
    voices = cfg.tts.dialogue_speakers or [cfg.tts.narrator_speaker]
    idx = cast.index(speaker_name) if speaker_name in cast else len(cast)
    return voices[idx % len(voices)]


def synthesize_episode(app, content_id: int, progress=print) -> str:
    """Synthesize each line; store relative paths in the episode body. Returns audio_status."""
    tts = app.tts
    row = app.conn.execute("SELECT body_json FROM content WHERE id = ?", (content_id,)).fetchone()
    body = json.loads(row[0])
    if not tts.available():
        progress("[tts] engine not reachable; episode will use browser TTS")
        app.conn.execute("UPDATE content SET audio_status='none' WHERE id=?", (content_id,))
        app.conn.commit()
        return "none"
    cast = [s["name"] for s in body.get("speakers", [])]
    out_dir: Path = app.cfg.audio_dir / f"ep{content_id}"
    out_dir.mkdir(parents=True, exist_ok=True)
    status = "ready"
    for i, line in enumerate(body["lines"]):
        spk = speaker_for(app.cfg, line.get("speaker", ""), cast)
        try:
            wav = tts.synthesize(line["text"], spk, app.cfg.tts.speed_scale)
        except (TTSError, httpx.HTTPError) as e:
            progress(f"[tts] line {i} failed: {e}")
            status = "failed"
            continue
        (out_dir / f"{i}.wav").write_bytes(wav)
        line["audio"] = f"ep{content_id}/{i}.wav"
        line["voice"] = spk
    app.conn.execute("UPDATE content SET body_json=?, audio_status=? WHERE id=?",
                     (json.dumps(body, ensure_ascii=False), status, content_id))
    app.conn.commit()
    progress(f"[tts] episode {content_id}: {status}")
    return status
