import { useEffect, useState } from "react";
import { api, type AppState, type Job } from "../api";
import { go } from "../router";

export function useJob(onDone: (j: Job) => void) {
  const [job, setJob] = useState<Job | null>(null);
  useEffect(() => {
    if (!job || job.status === "done" || job.status === "failed") return;
    const t = setTimeout(async () => {
      const j = await api.job(job.id);
      setJob(j);
      if (j.status === "done" || j.status === "failed") onDone(j);
    }, 2000);
    return () => clearTimeout(t);
  }, [job]); // eslint-disable-line react-hooks/exhaustive-deps
  return { job, start: (id: string) => setJob({ id, status: "queued", progress: "", result: null, error: null, kind: "" }) };
}

export function Home() {
  const [st, setSt] = useState<AppState | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [genre, setGenre] = useState("");
  const [topic, setTopic] = useState("");
  const refresh = () => api.state().then(setSt).catch((e) => setErr(String(e)));
  useEffect(() => {
    refresh();
  }, []);
  const gen = useJob(() => refresh());
  const echoGen = useJob(() => refresh());

  if (err) return <div className="card error">{err}</div>;
  if (!st) return <div className="muted">Loading…</div>;
  const v = st.vocabulary;
  const due = st.echo.due_now + st.echo.new_waiting;
  const busy = gen.job && (gen.job.status === "queued" || gen.job.status === "running");
  return (
    <div className="stack">
      {!st.placement_done && (
        <div className="card cta">
          <h3>Start with a 4-minute placement test</h3>
          <p className="muted">
            It estimates where your vocabulary frontier is, so every episode is pitched at 95–98% known words. (Currently
            using: {st.ability.source}.)
          </p>
          <button onClick={() => go("/placement")}>Take the test</button>
        </div>
      )}
      <div className="grid2">
        <div className="card stat" onClick={() => go("/progress")}>
          <div className="big">{v.estimate.toLocaleString()}</div>
          <div className="muted">
            words (90%: {v.low.toLocaleString()}–{v.high.toLocaleString()})
          </div>
        </div>
        <div className="card stat" onClick={() => go("/echo")}>
          <div className="big">{due}</div>
          <div className="muted">
            Echo due · {st.echo.due_24h} in 24h
          </div>
        </div>
      </div>

      <div className="card">
        <div className="row spread">
          <h3>Edge Stream</h3>
          <span className="muted">{st.episodes_completed} completed</span>
        </div>
        {st.episodes.length === 0 && <p className="muted">No episodes yet — generate one below.</p>}
        <ul className="list">
          {st.episodes.map((e) => (
            <li key={e.id} onClick={() => go(`/episode/${e.id}`)}>
              <div className="title">{e.title}</div>
              <div className="muted small">
                {e.genre} · {(e.coverage * 100).toFixed(1)}% known · {e.status}
                {e.audio_status === "ready" ? " · 🔊" : ""}
              </div>
            </li>
          ))}
        </ul>
        <div className="gen">
          <select value={genre} onChange={(e) => setGenre(e.target.value)}>
            <option value="">any genre</option>
            {st.genres.map((g) => (
              <option key={g}>{g}</option>
            ))}
          </select>
          <input placeholder="topic (optional)" value={topic} onChange={(e) => setTopic(e.target.value)} />
          <button
            disabled={!!busy}
            onClick={async () => gen.start((await api.generateEpisode(genre || undefined, topic || undefined)).job_id)}
          >
            {busy ? "Generating…" : "Generate"}
          </button>
        </div>
        {gen.job && (
          <pre className="joblog">
            {gen.job.status}
            {"\n"}
            {gen.job.progress}
            {gen.job.error ? `\n${gen.job.error.split("\n")[0]}` : ""}
          </pre>
        )}
        {gen.job?.status === "done" && gen.job.result && (
          <button onClick={() => go(`/episode/${gen.job!.result.id}`)}>Open 「{gen.job.result.title}」</button>
        )}
      </div>

      <div className="card">
        <div className="row spread">
          <h3>Echo</h3>
          <button onClick={() => go("/echo")} disabled={due === 0}>
            Review {due}
          </button>
        </div>
        <p className="muted small">
          {st.echo.active_cards} active cards · {st.echo.evidence_only_cards} imported as evidence only ·{" "}
          {st.echo_reviews} reviews so far
        </p>
        <button className="ghost" onClick={async () => echoGen.start((await api.generateEcho()).job_id)}>
          Prepare fresh contexts
        </button>
        {echoGen.job && <pre className="joblog">{echoGen.job.status} {echoGen.job.progress.split("\n").slice(-1)[0]}</pre>}
      </div>
      <p className="muted small center">
        LLM: {st.llm_provider} · TTS: {st.tts ? "VOICEVOX" : "browser fallback"}
      </p>
    </div>
  );
}
