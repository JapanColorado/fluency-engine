import { useEffect, useMemo, useRef, useState } from "react";
import { api, type Episode, type Tok } from "../api";
import { GlossSheet } from "../components/GlossSheet";
import { browserSpeak, playUrl, stopAll } from "../components/speech";
import { TokenText } from "../components/TokenText";
import { go } from "../router";
import { useSettings } from "../settings";

export function Reader({ id }: { id: number }) {
  const s = useSettings();
  const [ep, setEp] = useState<Episode | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [revealed, setRevealed] = useState(!s.listenFirst);
  const [current, setCurrent] = useState<number | null>(null);
  const [playing, setPlaying] = useState(false);
  const [tok, setTok] = useState<Tok | null>(null);
  const [showTr, setShowTr] = useState<Set<number>>(new Set());
  const [answers, setAnswers] = useState<Record<number, number>>({});
  const [result, setResult] = useState<{ correct: number; total: number; passed: boolean; cards: number } | null>(null);
  const tapped = useRef<Set<string>>(new Set());
  const audio = useRef<HTMLAudioElement | null>(null);
  const stopFlag = useRef(false);

  useEffect(() => {
    api.episode(id).then(setEp).catch((e) => setErr(String(e)));
    audio.current = new Audio();
    return () => stopAll(audio.current);
  }, [id]);

  const speakers = useMemo(() => ep?.body.speakers.map((x) => x.name) ?? [], [ep]);

  if (err) return <div className="card error">{err}</div>;
  if (!ep) return <div className="muted">Loading…</div>;

  const playFrom = async (start: number) => {
    stopFlag.current = false;
    setPlaying(true);
    for (let i = start; i < ep.body.lines.length; i++) {
      if (stopFlag.current) break;
      setCurrent(i);
      const ln = ep.body.lines[i];
      try {
        if (ln.audio) await playUrl(audio.current!, `/audio/${ln.audio}`, s.rate);
        else await browserSpeak(ln.text, s.rate);
      } catch {
        await browserSpeak(ln.text, s.rate);
      }
    }
    setPlaying(false);
  };
  const stop = () => {
    stopFlag.current = true;
    stopAll(audio.current);
    setPlaying(false);
  };

  const onTap = (t: Tok) => {
    setTok(t);
    if (!tapped.current.has(t.key)) {
      tapped.current.add(t.key);
      api.events(ep.id, [{ type: "gloss_tap", key: t.key }]).catch(() => undefined);
    }
  };
  const onKnown = (key: string) => {
    tapped.current.delete(key);
    api.events(ep.id, [{ type: "mark_known", key }]).catch(() => undefined);
  };

  const submit = async () => {
    const a = ep.body.questions.map((_, i) => answers[i] ?? -1);
    setResult(await api.complete(ep.id, a, [...tapped.current]));
  };

  return (
    <div className="stack reader">
      <div className="card">
        <div className="muted small">
          {ep.genre} · {(ep.coverage * 100).toFixed(1)}% known · {ep.targets.length} new words woven in
        </div>
        <h2>{ep.title}</h2>
        <div className="row">
          {playing ? (
            <button onClick={stop}>■ Stop</button>
          ) : (
            <button onClick={() => playFrom(current ?? 0)}>▶ {current ? "Resume" : "Listen"}</button>
          )}
          {!revealed && (
            <button className="ghost" onClick={() => setRevealed(true)}>
              Show text
            </button>
          )}
        </div>
      </div>

      <div className={`card text ${revealed ? "" : "blurred"}`} onClick={() => !revealed && setRevealed(true)}>
        {ep.body.lines.map((ln, i) => (
          <p key={i} className={`line ${current === i ? "current" : ""}`}>
            <span className="lineno" onClick={(e) => { e.stopPropagation(); playFrom(i); }} title="play from here">
              {i + 1}
            </span>
            {ln.speaker && (
              <span className={`spk spk${speakers.indexOf(ln.speaker) % 4}`}>{ln.speaker}：</span>
            )}
            <TokenText tokens={ln.tokens} text={ln.text} onTap={revealed ? onTap : undefined} />
            <button
              className="tr-toggle"
              onClick={(e) => {
                e.stopPropagation();
                const n = new Set(showTr);
                n.has(i) ? n.delete(i) : n.add(i);
                setShowTr(n);
              }}
              title="translation"
            >
              EN
            </button>
            {showTr.has(i) && <span className="tr">{ln.translation_en}</span>}
          </p>
        ))}
      </div>

      {revealed && (
        <div className="card stack">
          <h3>Check your understanding</h3>
          {ep.body.questions.map((q, qi) => (
            <div key={qi} className="q">
              <div>{q.question}</div>
              {q.options.map((o, oi) => {
                const chosen = answers[qi] === oi;
                const cls = result ? (oi === q.answer ? "correct" : chosen ? "wrong" : "") : chosen ? "chosen" : "";
                return (
                  <button key={oi} className={`ghost left opt ${cls}`} disabled={!!result}
                    onClick={() => setAnswers({ ...answers, [qi]: oi })}>
                    {o}
                  </button>
                );
              })}
            </div>
          ))}
          {!result ? (
            <button onClick={submit} disabled={Object.keys(answers).length < ep.body.questions.length}>
              Finish episode
            </button>
          ) : (
            <div className="stack">
              <p>
                {result.correct}/{result.total} correct. {result.cards} words added to Echo.
              </p>
              <button onClick={() => go("/echo")}>Go to Echo</button>
            </div>
          )}
          <details>
            <summary className="muted small">New words in this episode</summary>
            <ul className="targets">
              {ep.targets.map((t) => (
                <li key={t.key}>
                  <b>{t.lemma}</b>（{t.reading}）{s.gloss !== "en" && <> — {t.definition_ja}</>}
                  {s.gloss !== "ja" && <span className="muted"> · {t.definition_en}</span>}
                </li>
              ))}
            </ul>
          </details>
          <button className="ghost small" onClick={() => {
            const n = prompt("Which line number sounds wrong, and why?");
            if (n) api.report("line", ep.id, parseInt(n, 10) - 1, n);
          }}>
            Report something that sounds wrong
          </button>
        </div>
      )}
      {tok && <GlossSheet tok={tok} gloss={ep.body.glosses[tok.key]} onClose={() => setTok(null)} onKnown={onKnown} />}
    </div>
  );
}
