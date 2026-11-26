"""Echo: the FSRS review queue.

Cards are created for an episode's targets when you finish the episode (you have
just met them in context; the first retrieval happens in the same session's Echo
block). A productive card is added once the recognition card reaches 7 days of
stability (recognise first, then produce).
"""

from __future__ import annotations

import json
from datetime import timedelta

from fsrs import Card, Rating

from ..db import iso, utcnow

PRODUCE_AFTER_STABILITY = 7.0


def _new_card_count_today(app) -> int:
    start = utcnow().replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    return app.conn.execute(
        "SELECT COUNT(DISTINCT card_id) FROM review_log r JOIN card c ON c.id = r.card_id "
        "WHERE r.source = 'echo' AND r.reviewed_at >= ? AND c.reps <= 1", (start,)
    ).fetchone()[0]


def queue_counts(app) -> dict:
    now = iso()
    end_of_day = iso(utcnow() + timedelta(hours=24))
    q = "SELECT COUNT(*) FROM card WHERE suspended = 0 AND due <= ?"
    due_now = app.conn.execute(q + " AND reps > 0", (now,)).fetchone()[0]
    new = app.conn.execute(q + " AND reps = 0", (now,)).fetchone()[0]
    due_day = app.conn.execute(q + " AND reps > 0", (end_of_day,)).fetchone()[0]
    total = app.conn.execute("SELECT COUNT(*) FROM card WHERE suspended = 0").fetchone()[0]
    evidence_only = app.conn.execute("SELECT COUNT(*) FROM card WHERE suspended = 1").fetchone()[0]
    return {"due_now": due_now, "new_waiting": new, "due_24h": due_day, "active_cards": total,
            "evidence_only_cards": evidence_only}


def ensure_card(app, key: str, direction: str = "recognize", origin: str = "manual",
                due_in: timedelta | None = None) -> int:
    row = app.conn.execute("SELECT id FROM card WHERE item_key = ? AND direction = ?", (key, direction)).fetchone()
    if row:
        return row[0]
    card = Card()
    if due_in:
        card.due = utcnow() + due_in
    cur = app.conn.execute(
        "INSERT INTO card(item_key, direction, fsrs_json, due, state, origin, created_at) VALUES (?,?,?,?,?,?,?)",
        (key, direction, card.to_json(), iso(card.due), int(card.state), origin, iso()),
    )
    app.model.cards[(key, direction)] = card
    return cur.lastrowid


def cards_for_episode(app, content_id: int) -> list[int]:
    row = app.conn.execute("SELECT targets_json FROM content WHERE id = ?", (content_id,)).fetchone()
    ids = []
    for t in json.loads(row[0]):
        if t.get("count", 0) <= 0:
            continue
        ids.append(ensure_card(app, t["key"], "recognize", origin=f"stream:{content_id}"))
    app.conn.commit()
    return ids


def due_cards(app, limit: int = 50) -> list[dict]:
    now = iso()
    rows = list(app.conn.execute(
        "SELECT * FROM card WHERE suspended = 0 AND due <= ? AND reps > 0 ORDER BY due LIMIT ?", (now, limit)))
    new_budget = max(0, app.cfg.learner.new_cards_per_day - _new_card_count_today(app))
    if len(rows) < limit and new_budget:
        rows += list(app.conn.execute(
            "SELECT * FROM card WHERE suspended = 0 AND due <= ? AND reps = 0 ORDER BY id LIMIT ?",
            (now, min(new_budget, limit - len(rows)))))
    return [dict(r) for r in rows]


def review(app, card_id: int, rating: int, *, context_id: int | None = None, duration_ms: int | None = None,
           mode: str | None = None) -> dict:
    row = app.conn.execute("SELECT * FROM card WHERE id = ?", (card_id,)).fetchone()
    if row is None:
        raise KeyError(card_id)
    card = Card.from_json(row["fsrs_json"])
    now = utcnow()
    card, _log = app.model.scheduler.review_card(card, Rating(rating), review_datetime=now,
                                                 review_duration=duration_ms)
    lapses = row["lapses"] + (1 if rating == 1 and row["reps"] > 0 else 0)
    app.conn.execute("UPDATE card SET fsrs_json=?, due=?, state=?, reps=reps+1, lapses=? WHERE id=?",
                     (card.to_json(), iso(card.due), int(card.state), lapses, card_id))
    app.conn.execute(
        "INSERT INTO review_log(card_id, rating, reviewed_at, duration_ms, context_id, mode, source)"
        " VALUES (?,?,?,?,?,?,?)", (card_id, rating, iso(now), duration_ms, context_id, mode or row["direction"], "echo"))
    if context_id:
        app.conn.execute("UPDATE echo_context SET used_count = used_count + 1, last_used = ? WHERE id = ?",
                         (iso(now), context_id))
    app.model.cards[(row["item_key"], row["direction"])] = card
    created_produce = None
    if (row["direction"] == "recognize" and (card.stability or 0) >= PRODUCE_AFTER_STABILITY
            and (row["item_key"], "produce") not in app.model.cards):
        created_produce = ensure_card(app, row["item_key"], "produce", origin=f"promoted:{card_id}",
                                      due_in=timedelta(days=1))
    app.conn.commit()
    return {"card_id": card_id, "due": iso(card.due), "stability": card.stability,
            "difficulty": card.difficulty, "state": int(card.state), "produce_card_created": created_produce}
