import { useCallback, useEffect, useState } from "react";
import { api, type PlacementResponse } from "../api";
import { go } from "../router";

const LEVELS: [string, string][] = [
  ["none", "Never studied"],
  ["beginner", "Beginner (kana, a few hundred words)"],
  ["n4", "Elementary (≈N4)"],
  ["n3", "Intermediate (≈N3)"],
  ["n2", "Upper-intermediate (≈N2)"],
  ["n1", "Advanced (≈N1)"],
  ["native_media", "Can follow native TV with effort"],
];

export function Placement() {
  const [r, setR] = useState<PlacementResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const answer = useCallback(
    async (resp: string | number) => {
      if (!r || busy) return;
      setBusy(true);
      try {
        setR(await api.placementAnswer(r.session_id, resp));
      } finally {
        setBusy(false);
      }
    },
    [r, busy]
  );
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      if (!r?.item || r.item.type !== "yesno") return;
      if (e.key === "y" || e.key === "ArrowLeft") answer("yes");
      if (e.key === "n" || e.key === "ArrowRight") answer("no");
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [r, answer]);

  if (!r)
    return (
      <div className="card stack">
        <h2>Placement</h2>
        <p>
          You'll see about 50 words. Answer <b>知ってる</b> only if you could say what the word means. Some items are
          made-up words, which is how the test corrects for guessing. Now and then you'll be asked to pick a meaning.
        </p>
        <p className="muted">Where would you place yourself? (This only sets the starting point.)</p>
        <div className="stack">
          {LEVELS.map(([k, label]) => (
            <button key={k} className="ghost left" onClick={async () => setR(await api.placementStart(k))}>
              {label}
            </button>
          ))}
        </div>
      </div>
    );

  if (r.done && r.result) {
    const res = r.result;
    return (
      <div className="card stack">
        <h2>Result</h2>
        <div className="big">{res.vocabulary.estimate.toLocaleString()} words</div>
        <p className="muted">
          90% interval {res.vocabulary.low.toLocaleString()}–{res.vocabulary.high.toLocaleString()}. You know about half
          the words around frequency rank {res.frontier_rank.toLocaleString()}.
        </p>
        <p className="muted small">
          {res.items} items · said yes to {res.pseudo_false_alarms}/{res.pseudo_items} made-up words · estimated guess
          rate {(res.guess_rate * 100).toFixed(0)}%
        </p>
        <button onClick={() => go("/")}>Continue</button>
      </div>
    );
  }

  const item = r.item!;
  return (
    <div className="card stack placement">
      <div className="progress">
        <div style={{ width: `${Math.min(100, (r.n / 50) * 100)}%` }} />
      </div>
      <div className="word">{item.display}</div>
      {item.type === "yesno" ? (
        <div className="row two">
          <button disabled={busy} onClick={() => answer("yes")}>
            知ってる
          </button>
          <button disabled={busy} className="ghost" onClick={() => answer("no")}>
            知らない
          </button>
        </div>
      ) : (
        <div className="stack">
          <p className="muted">Which meaning?</p>
          {item.options!.map((o, i) => (
            <button key={i} disabled={busy} className="ghost left" onClick={() => answer(i)}>
              {o}
            </button>
          ))}
        </div>
      )}
      <p className="muted small center">{r.n} answered · keys: y / n</p>
    </div>
  );
}
