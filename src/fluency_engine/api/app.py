"""HTTP API + static web app.

Single-user server meant to sit behind Tailscale. If ``server.token`` is set, every
/api request needs ``Authorization: Bearer <token>`` or the ``fe_token`` cookie
(set by POST /api/login, so <audio> elements work too).
"""

from __future__ import annotations

import hashlib
import json
import math
import threading
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from ..config import load_config
from ..db import iso
from ..services import build_app
from .jobs import JobRunner

WEB_DIST = Path(__file__).resolve().parents[3] / "web" / "dist"


class PlacementStart(BaseModel):
    level: str = "n3"


class PlacementAnswer(BaseModel):
    session_id: str
    response: str | int


class Evt(BaseModel):
    type: str  # gloss_tap | mark_known | mark_unknown
    key: str


class EventsIn(BaseModel):
    events: list[Evt]


class CompleteIn(BaseModel):
    answers: list[int] = []
    tapped: list[str] = []


class GenerateIn(BaseModel):
    genre: str | None = None
    topic: str | None = None


class ReviewIn(BaseModel):
    card_id: int
    rating: int
    context_id: int | None = None
    duration_ms: int | None = None


class TextIn(BaseModel):
    text: str


class LoginIn(BaseModel):
    token: str


class ReportIn(BaseModel):
    kind: str  # context | line
    id: int  # echo_context id, or content id for a line
    line: int | None = None
    note: str = ""


def create_app(cfg=None, *, llm=None) -> FastAPI:
    cfg = cfg or load_config()
    core = build_app(cfg, llm=llm)
    # A plain Lock: FastAPI may exit a sync dependency on a different thread than it entered.
    lock = threading.Lock()
    jobs = JobRunner(lambda: build_app(cfg, llm=llm), on_done=lambda: _reload())

    def _reload():
        with lock:
            core.model.reload()

    api = FastAPI(title="Fluency Engine", version="0.1.0")
    api.state.core = core

    def auth(request: Request) -> None:
        tok = cfg.server.token
        if not tok:
            return
        header = request.headers.get("authorization", "")
        if header == f"Bearer {tok}" or request.cookies.get("fe_token") == tok:
            return
        raise HTTPException(401, "token required")

    def locked():
        with lock:
            yield core

    @api.post("/api/login")
    def login(body: LoginIn, response: Response):
        if cfg.server.token and body.token != cfg.server.token:
            raise HTTPException(401, "bad token")
        response.set_cookie("fe_token", body.token, httponly=True, samesite="strict", max_age=3600 * 24 * 365)
        return {"ok": True}

    @api.get("/api/health")
    def health():
        return {"ok": True, "time": iso()}

    # ---- state -----------------------------------------------------------------------------
    @api.get("/api/state", dependencies=[Depends(auth)])
    def state(app=Depends(locked)):
        from ..echo.scheduler import queue_counts

        ab = app.model.ability
        eps = [dict(r) for r in app.conn.execute(
            "SELECT id, title, genre, coverage, status, audio_status, created_at FROM content "
            "WHERE kind='episode' AND status IN ('ready','opened') ORDER BY id DESC LIMIT 20")]
        done = app.conn.execute("SELECT COUNT(*) FROM content WHERE status='completed'").fetchone()[0]
        reviews = app.conn.execute("SELECT COUNT(*) FROM review_log WHERE source='echo'").fetchone()[0]
        return {
            "ability": {**ab.__dict__, "frontier_rank": round(math.exp(ab.theta))},
            "vocabulary": app.model.vocabulary_interval(),
            "placement_done": ab.source == "placement",
            "echo": queue_counts(app),
            "episodes": eps,
            "episodes_completed": done,
            "echo_reviews": reviews,
            "tts": app.tts.available(),
            "llm_provider": cfg.llm.provider,
            "genres": cfg.learner.genres,
        }

    # ---- placement ----------------------------------------------------------------------------
    def _placement_public(st) -> dict:
        item = dict(st.pending) if st.pending else None
        if item:
            item.pop("b", None)
            item.pop("rank", None)
            item.pop("answer", None)
        return {"session_id": st.id, "item": item, "done": st.done, "n": len(st.history)}

    @api.post("/api/placement/start", dependencies=[Depends(auth)])
    def placement_start(body: PlacementStart, app=Depends(locked)):
        from ..placement.cat import PlacementTest

        st = PlacementTest(app.lexicon, app.model).start(body.level)
        app.conn.execute("INSERT INTO placement_session(id, started_at, state_json) VALUES (?,?,?)",
                         (st.id, iso(), json.dumps(st.to_dict())))
        app.conn.commit()
        return _placement_public(st)

    @api.post("/api/placement/answer", dependencies=[Depends(auth)])
    def placement_answer(body: PlacementAnswer, app=Depends(locked)):
        from ..placement.cat import CATState, PlacementTest

        row = app.conn.execute("SELECT state_json, finished_at FROM placement_session WHERE id=?",
                               (body.session_id,)).fetchone()
        if not row:
            raise HTTPException(404, "no such session")
        if row["finished_at"]:
            raise HTTPException(409, "session finished")
        test = PlacementTest(app.lexicon, app.model)
        st = CATState.from_dict(json.loads(row["state_json"]))
        if st.pending and st.pending["type"] == "mcq" and not str(body.response).lstrip("-").isdigit():
            raise HTTPException(400, "meaning check expects the index of the chosen option")
        st = test.answer(st, body.response)
        out = _placement_public(st)
        if st.done:
            res = test.commit(st)
            app.conn.execute("UPDATE placement_session SET state_json=?, finished_at=?, result_json=? WHERE id=?",
                             (json.dumps(st.to_dict()), iso(), json.dumps(res), st.id))
            out["result"] = res
        else:
            app.conn.execute("UPDATE placement_session SET state_json=? WHERE id=?",
                             (json.dumps(st.to_dict()), st.id))
        app.conn.commit()
        return out

    # ---- episodes ------------------------------------------------------------------------------
    @api.get("/api/episodes", dependencies=[Depends(auth)])
    def episodes(app=Depends(locked)):
        return [dict(r) for r in app.conn.execute(
            "SELECT id, title, genre, topic, coverage, status, audio_status, created_at, completed_at "
            "FROM content WHERE kind='episode' ORDER BY id DESC LIMIT 100")]

    @api.get("/api/episodes/{cid}", dependencies=[Depends(auth)])
    def episode(cid: int, app=Depends(locked)):
        row = app.conn.execute("SELECT * FROM content WHERE id=?", (cid,)).fetchone()
        if not row:
            raise HTTPException(404)
        body = json.loads(row["body_json"])
        # Refresh per-token knowledge so furigana/highlighting reflect what you know *now*.
        for ln in body["lines"]:
            for t in ln["tokens"]:
                if t.get("count"):
                    t["p"] = round(app.model.p_known(t["key"]) if not t.get("proper") else 0.98, 3)
        if row["status"] == "ready":
            app.conn.execute("UPDATE content SET status='opened', opened_at=? WHERE id=?", (iso(), cid))
            app.conn.commit()
        return {
            "id": row["id"], "title": row["title"], "genre": row["genre"], "topic": row["topic"],
            "status": row["status"], "coverage": row["coverage"], "audio_status": row["audio_status"],
            "body": body, "targets": json.loads(row["targets_json"]),
            "coverage_detail": json.loads(row["coverage_detail_json"] or "{}"),
            "verification": json.loads(row["verification_json"] or "{}"),
        }

    @api.post("/api/episodes/{cid}/events", dependencies=[Depends(auth)])
    def episode_events(cid: int, body: EventsIn, app=Depends(locked)):
        for e in body.events:
            if e.type not in ("gloss_tap", "mark_known", "mark_unknown"):
                raise HTTPException(400, f"bad event {e.type}")
            app.model.apply_evidence(e.key, e.type, content_id=cid, source="stream", commit=False)
        app.conn.commit()
        return {"ok": True, "applied": len(body.events)}

    @api.post("/api/episodes/{cid}/complete", dependencies=[Depends(auth)])
    def episode_complete(cid: int, body: CompleteIn, app=Depends(locked)):
        from ..echo.scheduler import cards_for_episode

        row = app.conn.execute("SELECT body_json, targets_json, status FROM content WHERE id=?", (cid,)).fetchone()
        if not row:
            raise HTTPException(404)
        ep = json.loads(row["body_json"])
        qs = ep.get("questions", [])
        correct = sum(1 for q, a in zip(qs, body.answers, strict=False) if q["answer"] == a)
        passed = bool(qs) and correct >= math.ceil(len(qs) * 2 / 3)
        evidence_applied = 0
        if row["status"] != "completed":
            targets = {t["key"] for t in json.loads(row["targets_json"])}
            tapped = set(body.tapped)
            seen: set[str] = set()
            for ln in ep["lines"]:
                for t in ln["tokens"]:
                    k = t["key"]
                    if not t.get("count") or t.get("proper") or k in seen or k in tapped or k in targets:
                        continue
                    seen.add(k)
                    app.model.apply_evidence(k, "seen_passed" if passed else "seen_failed", content_id=cid,
                                             source="stream", commit=False)
                    evidence_applied += 1
            app.conn.execute("UPDATE content SET status='completed', completed_at=? WHERE id=?", (iso(), cid))
            app.conn.commit()
        cards = cards_for_episode(app, cid)
        return {"correct": correct, "total": len(qs), "passed": passed, "cards": len(cards),
                "evidence_applied": evidence_applied}

    # ---- generation jobs -----------------------------------------------------------------------
    @api.post("/api/generate/episode", dependencies=[Depends(auth)])
    def generate(body: GenerateIn):
        from ..stream.generate import generate_episode

        def run(app, progress, genre, topic):
            ep = generate_episode(app, genre=genre, topic=topic, progress=progress)
            return {"id": ep["id"], "title": ep["title"], "coverage": ep["coverage"]}

        with lock:
            jid = jobs.submit(core.conn, "episode", run, genre=body.genre, topic=body.topic)
        return {"job_id": jid}

    @api.post("/api/generate/echo", dependencies=[Depends(auth)])
    def generate_echo():
        from ..echo.contexts import generate_contexts

        def run(app, progress):
            r = generate_contexts(app, progress=progress)
            r.pop("rejections", None)
            return r

        with lock:
            jid = jobs.submit(core.conn, "echo", run)
        return {"job_id": jid}

    @api.get("/api/jobs/{jid}", dependencies=[Depends(auth)])
    def job(jid: str, app=Depends(locked)):
        row = app.conn.execute("SELECT * FROM job WHERE id=?", (jid,)).fetchone()
        if not row:
            raise HTTPException(404)
        d = dict(row)
        d["result"] = json.loads(d.pop("result_json") or "null")
        return d

    # ---- echo -------------------------------------------------------------------------------------
    @api.get("/api/echo/queue", dependencies=[Depends(auth)])
    def echo_queue(limit: int = 30, app=Depends(locked)):
        from ..echo.contexts import context_for
        from ..echo.scheduler import due_cards

        out = []
        for c in due_cards(app, limit):
            info = app.lexicon.get(c["item_key"])
            ctx = context_for(app, c)
            ja_def = None
            for (tj,) in app.conn.execute(
                    "SELECT targets_json FROM content WHERE targets_json LIKE ? ORDER BY id DESC LIMIT 1",
                    (f"%{c['item_key']}%",)):
                for t in json.loads(tj):
                    if t["key"] == c["item_key"]:
                        ja_def = t.get("definition_ja")
            out.append({
                "card_id": c["id"], "key": c["item_key"], "direction": c["direction"], "reps": c["reps"],
                "lemma": info.lemma, "reading": info.reading, "gloss_en": info.gloss_en, "definition_ja": ja_def,
                "context": None if not ctx else {
                    "id": ctx.get("id"), "sentence": ctx["sentence"], "answer": ctx.get("answer"),
                    "cue": ctx.get("cue"), "translation": ctx.get("translation"), "source": ctx.get("source"),
                    "tokens": json.loads(ctx["tokens_json"]) if ctx.get("tokens_json") else [],
                },
            })
        return out

    @api.post("/api/echo/review", dependencies=[Depends(auth)])
    def echo_review(body: ReviewIn, app=Depends(locked)):
        from ..echo.scheduler import review

        if body.rating not in (1, 2, 3, 4):
            raise HTTPException(400, "rating must be 1-4")
        try:
            return review(app, body.card_id, body.rating, context_id=body.context_id, duration_ms=body.duration_ms)
        except KeyError as e:
            raise HTTPException(404, "no such card") from e

    @api.post("/api/report", dependencies=[Depends(auth)])
    def report(body: ReportIn, app=Depends(locked)):
        """'This sounds wrong': pull a context out of rotation / flag an episode line for review."""
        if body.kind == "context":
            app.conn.execute("UPDATE echo_context SET verified = 0 WHERE id = ?", (body.id,))
        elif body.kind == "line":
            row = app.conn.execute("SELECT verification_json FROM content WHERE id=?", (body.id,)).fetchone()
            if not row:
                raise HTTPException(404)
            v = json.loads(row[0] or "{}")
            v.setdefault("user_reports", []).append({"line": body.line, "note": body.note, "at": iso()})
            app.conn.execute("UPDATE content SET verification_json=? WHERE id=?", (json.dumps(v, ensure_ascii=False), body.id))
        else:
            raise HTTPException(400, "kind must be context or line")
        app.conn.commit()
        return {"ok": True}

    # ---- text tools -------------------------------------------------------------------------------
    @api.post("/api/text/analyze", dependencies=[Depends(auth)])
    def analyze_text(body: TextIn, app=Depends(locked)):
        if len(body.text) > 20000:
            raise HTTPException(413, "text too long (20k chars max)")
        toks = app.tokenizer.tokenize(body.text)
        cov = app.model.coverage(toks)
        for u in cov["unknown"]:
            u["gloss_en"] = app.lexicon.get(u["key"]).gloss_en
        return {"coverage": cov["coverage"], "tokens": cov["tokens"], "unknown": cov["unknown"][:100],
                "token_list": [t.to_dict() | {"p": round(app.model.token_p(t), 3), "ruby": t.ruby()} for t in toks]}

    @api.get("/api/lexeme", dependencies=[Depends(auth)])
    def lexeme(key: str, app=Depends(locked)):
        info = app.lexicon.get(key)
        entries = [app.lexicon.entry(i) for i in info.jmdict_ids]
        st = app.model.items.get(key)
        return {**info.to_dict(), "p_receptive": round(app.model.p_known(key), 3),
                "p_productive": round(app.model.p_known(key, productive=True), 3),
                "status": st.status if st else "auto", "entries": [e for e in entries if e]}

    @api.get("/api/tts", dependencies=[Depends(auth)])
    def tts(text: str, speaker: int | None = None):
        if len(text) > 300:
            raise HTTPException(413, "text too long")
        spk = speaker if speaker is not None else cfg.tts.narrator_speaker
        h = hashlib.sha1(f"{spk}:{cfg.tts.speed_scale}:{text}".encode()).hexdigest()[:20]
        path = cfg.audio_dir / "cache" / f"{h}.wav"
        if not path.exists():
            if not core.tts.available():
                raise HTTPException(503, "TTS engine not available")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(core.tts.synthesize(text, spk, cfg.tts.speed_scale))
        return FileResponse(path, media_type="audio/wav")

    @api.get("/audio/{path:path}", dependencies=[Depends(auth)])
    def audio(path: str):
        root = cfg.audio_dir.resolve()
        p = (root / path).resolve()
        if root not in p.parents or not p.is_file():
            raise HTTPException(404)
        return FileResponse(p, media_type="audio/wav")

    # ---- web app -------------------------------------------------------------------------------------
    if WEB_DIST.is_dir():
        api.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")

        @api.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            f = (WEB_DIST / path).resolve()
            if path and f.is_file() and WEB_DIST.resolve() in f.parents:
                return FileResponse(f)
            return FileResponse(WEB_DIST / "index.html")
    else:
        @api.get("/", include_in_schema=False)
        def no_web():
            return JSONResponse({"message": "API is running. Build the web app: cd web && npm install && npm run build"})

    return api
