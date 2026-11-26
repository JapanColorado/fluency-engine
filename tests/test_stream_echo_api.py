"""Edge Stream, Echo and API flows with a scripted LLM."""

import re

import pytest
from fastapi.testclient import TestClient

from fluency_engine.echo.contexts import (
    CHECK_SYSTEM,
    CONTEXT_SYSTEM,
    context_for,
    generate_contexts,
)
from fluency_engine.echo.scheduler import cards_for_episode, due_cards, queue_counts, review
from fluency_engine.importers.anki import reading_from_field
from fluency_engine.llm.provider import FakeProvider
from fluency_engine.stream.generate import generate_episode
from fluency_engine.stream.prompts import CRITIQUE_SYSTEM, GENERATE_SYSTEM, REVISE_SYSTEM


def _pool_lemmas(prompt: str) -> list[str]:
    return re.findall(r"^- (\S+?)(?:（|\s\[)", prompt, flags=re.M)


class ScriptedLLM:
    """Draft with an off-budget word → revision removes it → editor accepts."""

    def __init__(self, critique_verdict="accept"):
        self.targets: list[str] = []
        self.verdict = critique_verdict

    def episode(self, hard: bool) -> dict:
        lines = []
        for t in self.targets:
            lines.append({"speaker": "", "text": f"今日は{t}について話します。", "translation_en": "x"})
            lines.append({"speaker": "", "text": f"私は{t}が好きです。", "translation_en": "y"})
        if hard:
            lines.append({"speaker": "", "text": "それは難解な話です。難解ですね。", "translation_en": "z"})
        lines.append({"speaker": "", "text": "猫と犬が本を読みます。", "translation_en": "w"})
        return {
            "title": "テスト", "topic": "test", "speakers": [], "lines": lines,
            "targets_used": [{"word": t, "definition_ja": f"{t}のいみ", "definition_en": "def"} for t in self.targets],
            "questions": [{"question": "何？", "options": ["a", "b", "c", "d"], "answer": 1} for _ in range(3)],
        }

    def __call__(self, system: str, prompt: str, schema: dict) -> dict:
        if system == GENERATE_SYSTEM:
            self.targets = _pool_lemmas(prompt)[:3]
            return self.episode(hard=True)
        if system == REVISE_SYSTEM:
            return self.episode(hard=False)
        if system == CRITIQUE_SYSTEM:
            issues = [] if self.verdict == "accept" else [
                {"line": 0, "quote": "x", "problem": "unnatural", "fix": "y", "severity": 3}]
            return {"issues": issues, "naturalness": 5, "register_consistency": 5, "questions_valid": True,
                    "verdict": self.verdict, "summary": "ok"}
        if system == CONTEXT_SYSTEM:
            items = []
            for m in re.finditer(r"^(\d+)\. (\S+?)(?:（|\s\[)", prompt, flags=re.M):
                w = m.group(2)
                items.append({"id": int(m.group(1)), "contexts": [
                    {"sentence": f"昨日、友達と{w}について話した。", "target_surface": w, "cue_en": "c", "translation_en": "t"},
                    {"sentence": f"{w}は難解で抽象的な概念だ。", "target_surface": w, "cue_en": "c", "translation_en": "t"},
                ]})
            return {"items": items}
        if system == CHECK_SYSTEM:
            n = len(re.findall(r"^\d+\. ", prompt, flags=re.M))
            return {"results": [{"index": i, "ok": True, "problem": ""} for i in range(n)]}
        raise AssertionError(f"unexpected system prompt: {system[:60]}")


@pytest.fixture
def scripted(app):
    app.cfg.learner.targets_per_episode = 3
    s = ScriptedLLM()
    app.llm = FakeProvider(s)
    return s


def test_episode_generation_revises_until_in_band(app, scripted):
    ep = generate_episode(app, genre="explainer", audio=False, seed=1)
    assert len(ep["attempts"]) == 2  # draft + one revision
    assert "難解" in ep["attempts"][0]["problems"]
    assert ep["attempts"][1]["problems"] == []
    assert all(t["count"] >= 2 for t in ep["targets"])
    row = app.conn.execute("SELECT status, body_json FROM content WHERE id = ?", (ep["id"],)).fetchone()
    assert row["status"] == "ready"
    import json

    body = json.loads(row["body_json"])
    tkey = ep["targets"][0]["key"]
    assert body["glosses"][tkey]["ja"].endswith("のいみ")
    assert any(t["t"] for ln in body["lines"] for t in ln["tokens"])


def test_editor_rejection_marks_episode(app, scripted):
    scripted.verdict = "reject"
    ep = generate_episode(app, genre="news", audio=False, seed=2)
    # Fixes were applied (the scripted revision keeps coverage), so it is not rejected outright.
    assert ep["verification"]["fixes_applied"] is True


def test_echo_cards_contexts_and_review(app, scripted):
    ep = generate_episode(app, genre="dialogue", audio=False, seed=3)
    ids = cards_for_episode(app, ep["id"])
    assert len(ids) == 3
    assert queue_counts(app)["new_waiting"] == 3
    res = generate_contexts(app, days=1, progress=lambda *_: None)
    # The second sentence per item contains 難解/抽象 (too hard) and must be rejected.
    assert res["stored"] == 3 and res["rejected"] == 3, res["rejections"]
    card = due_cards(app)[0]
    ctx = context_for(app, card)
    assert ctx["source"] == "generated"
    out = review(app, card["id"], 4, context_id=ctx["id"])
    assert out["stability"] > 7
    assert out["produce_card_created"]  # Easy on a new card → stability ≥ 7 → recall card added
    assert app.conn.execute("SELECT used_count FROM echo_context WHERE id=?", (ctx["id"],)).fetchone()[0] == 1


def test_reading_from_furigana_field():
    assert reading_from_field(" 経済[けいざい]") == "けいざい"
    assert reading_from_field("かた") == "かた"


def test_api_flow(cfg, app, scripted):
    from fluency_engine.api.app import create_app

    client = TestClient(create_app(cfg, llm=app.llm))
    st = client.get("/api/state").json()
    assert st["placement_done"] is False
    r = client.post("/api/placement/start", json={"level": "n3"}).json()
    for _ in range(3):
        resp = 0 if r["item"]["type"] == "mcq" else "no"
        r = client.post("/api/placement/answer", json={"session_id": r["session_id"], "response": resp}).json()
    assert r["n"] >= 3 and "b" not in r["item"]

    ep = generate_episode(app, genre="fiction", audio=False, seed=4)
    got = client.get(f"/api/episodes/{ep['id']}").json()
    assert got["status"] in ("ready", "opened") and got["body"]["lines"]
    key = got["targets"][0]["key"]
    assert client.post(f"/api/episodes/{ep['id']}/events",
                       json={"events": [{"type": "gloss_tap", "key": key}]}).json()["applied"] == 1
    done = client.post(f"/api/episodes/{ep['id']}/complete", json={"answers": [1, 1, 1], "tapped": [key]}).json()
    assert done["passed"] and done["cards"] == 3

    q = client.get("/api/echo/queue").json()
    assert len(q) == 3
    rv = client.post("/api/echo/review", json={"card_id": q[0]["card_id"], "rating": 3}).json()
    assert "due" in rv
    assert client.post("/api/echo/review", json={"card_id": q[0]["card_id"], "rating": 9}).status_code == 400

    an = client.post("/api/text/analyze", json={"text": "私は猫が好きです。"}).json()
    assert an["coverage"] > 0.9
    assert client.get("/api/lexeme", params={"key": key}).json()["key"] == key
    assert client.post("/api/report", json={"kind": "line", "id": ep["id"], "line": 0}).json()["ok"]


def test_api_token_required(cfg, app):
    from fluency_engine.api.app import create_app

    cfg.server.token = "s3cret"
    client = TestClient(create_app(cfg, llm=app.llm))
    assert client.get("/api/state").status_code == 401
    assert client.get("/api/state", headers={"Authorization": "Bearer s3cret"}).status_code == 200
    assert client.post("/api/login", json={"token": "s3cret"}).status_code == 200
    assert client.get("/api/state").status_code == 200  # cookie set by login
