"""VOICEVOX adapter against a mock engine (same HTTP contract as voicevox_engine)."""

import json

import httpx

from fluency_engine.tts.voicevox import VoicevoxTTS, speaker_for, synthesize_episode

WAV = b"RIFF\x24\x00\x00\x00WAVEfmt "


def engine(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/version":
        return httpx.Response(200, json="0.20.0")
    if request.url.path == "/audio_query":
        assert request.url.params["text"]
        return httpx.Response(200, json={"accent_phrases": [], "speedScale": 1.0})
    if request.url.path == "/synthesis":
        q = json.loads(request.content)
        assert q["speedScale"] == 1.0
        return httpx.Response(200, content=WAV, headers={"content-type": "audio/wav"})
    if request.url.path == "/speakers":
        return httpx.Response(200, json=[{"name": "A", "styles": [{"name": "ノーマル", "id": 2}]}])
    return httpx.Response(404)


def test_voicevox_roundtrip():
    tts = VoicevoxTTS("http://engine", transport=httpx.MockTransport(engine))
    assert tts.available()
    assert tts.synthesize("こんにちは", 2) == WAV
    assert tts.speakers()[0]["styles"][0]["id"] == 2


def test_speaker_mapping(cfg):
    assert speaker_for(cfg, "", ["A", "B"]) == cfg.tts.narrator_speaker
    assert speaker_for(cfg, "B", ["A", "B"]) == cfg.tts.dialogue_speakers[1]


def test_synthesize_episode_writes_audio(app):
    body = {"lines": [{"speaker": "", "text": "猫です。", "tokens": []},
                      {"speaker": "", "text": "犬です。", "tokens": []}], "speakers": []}
    app.conn.execute("INSERT INTO content(kind, body_json, targets_json, created_at) VALUES ('episode', ?, '[]', 'now')",
                     (json.dumps(body),))
    app.conn.commit()
    app.__dict__["tts"] = VoicevoxTTS("http://engine", transport=httpx.MockTransport(engine))
    assert synthesize_episode(app, 1, progress=lambda *_: None) == "ready"
    stored = json.loads(app.conn.execute("SELECT body_json FROM content WHERE id=1").fetchone()[0])
    assert stored["lines"][1]["audio"] == "ep1/1.wav"
    assert (app.cfg.audio_dir / "ep1" / "1.wav").read_bytes() == WAV
