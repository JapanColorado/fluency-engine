import { useEffect, useState } from "react";
import { api, type AppState, type Tok } from "../api";
import { TokenText } from "../components/TokenText";

export function Progress() {
  const [st, setSt] = useState<AppState | null>(null);
  useEffect(() => {
    api.state().then(setSt);
  }, []);
  if (!st) return <div className="muted">Loading…</div>;
  const v = st.vocabulary;
  const max = Math.max(v.high * 1.1, 1);
  return (
    <div className="stack">
      <div className="card stack">
        <h3>Vocabulary (receptive)</h3>
        <div className="big">{v.estimate.toLocaleString()}</div>
        <div className="interval">
          <div className="bar" style={{ left: `${(v.low / max) * 100}%`, width: `${((v.high - v.low) / max) * 100}%` }} />
          <div className="mark" style={{ left: `${(v.estimate / max) * 100}%` }} />
        </div>
        <p className="muted small">
          90% interval {v.low.toLocaleString()}–{v.high.toLocaleString()} lemmas. Frontier (50% known): rank{" "}
          {st.ability.frontier_rank.toLocaleString()}. Estimate source: {st.ability.source}. This is a model estimate,
          not a measurement; re-run the placement test every few weeks to check it.
        </p>
      </div>
      <div className="card">
        <h3>Activity</h3>
        <ul className="kv">
          <li>
            <span>Episodes completed</span>
            <b>{st.episodes_completed}</b>
          </li>
          <li>
            <span>Echo reviews</span>
            <b>{st.echo_reviews}</b>
          </li>
          <li>
            <span>Active Echo cards</span>
            <b>{st.echo.active_cards}</b>
          </li>
          <li>
            <span>Imported cards (evidence only)</span>
            <b>{st.echo.evidence_only_cards}</b>
          </li>
        </ul>
      </div>
      <TextTool />
    </div>
  );
}

function TextTool() {
  const [text, setText] = useState("");
  const [res, setRes] = useState<Awaited<ReturnType<typeof api.analyze>> | null>(null);
  return (
    <div className="card stack">
      <h3>How much of this would I understand?</h3>
      <p className="muted small">Paste any Japanese text (an article, a manga page's dialogue, a lecture slide).</p>
      <textarea rows={5} value={text} onChange={(e) => setText(e.target.value)} lang="ja" />
      <button disabled={!text.trim()} onClick={async () => setRes(await api.analyze(text))}>
        Analyze
      </button>
      {res && (
        <>
          <div>
            <b>{(res.coverage * 100).toFixed(1)}%</b> expected coverage over {res.tokens} words
            {res.coverage >= 0.98 ? " — comfortable" : res.coverage >= 0.95 ? " — study level" : " — hard"}
          </div>
          <p className="sentence small-text">
            <TokenText tokens={res.token_list as Tok[]} text={text} />
          </p>
          <ul className="list compact">
            {res.unknown.slice(0, 30).map((u) => (
              <li key={u.key}>
                <b>{u.lemma}</b> ×{u.count} <span className="muted">{u.gloss_en}</span>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
