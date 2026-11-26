import { useEffect, useRef, useState } from "react";
import { api, ttsUrl, type EchoCard } from "../api";
import { browserSpeak, playUrl } from "../components/speech";
import { TokenText } from "../components/TokenText";
import { go } from "../router";
import { useSettings } from "../settings";

const toHira = (s: string) => s.replace(/[ァ-ヶ]/g, (c) => String.fromCharCode(c.charCodeAt(0) - 0x60));
const norm = (s: string) => toHira(s.trim().replace(/\s+/g, ""));

function accepted(card: EchoCard): string[] {
  const out = new Set<string>([card.lemma, card.reading]);
  const ctx = card.context;
  if (ctx?.answer) out.add(ctx.answer);
  ctx?.tokens.filter((t) => t.key === card.key || t.lemma === card.lemma).forEach((t) => {
    out.add(t.s);
    out.add(t.sr);
  });
  return [...out].map(norm);
}

export function Echo() {
  const s = useSettings();
  const [queue, setQueue] = useState<EchoCard[] | null>(null);
  const [i, setI] = useState(0);
  const [shown, setShown] = useState(false);
  const [typed, setTyped] = useState("");
  const [check, setCheck] = useState<null | boolean>(null);
  const [done, setDone] = useState(0);
  const t0 = useRef(Date.now());
  const audio = useRef<HTMLAudioElement | null>(null);

  useEffect(() => {
    api.echoQueue().then(setQueue);
    audio.current = new Audio();
  }, []);
  useEffect(() => {
    t0.current = Date.now();
    setShown(false);
    setTyped("");
    setCheck(null);
  }, [i]);

  if (!queue) return <div className="muted">Loading…</div>;
  const card = queue[i];
  if (!card)
    return (
      <div className="card stack">
        <h2>Echo done</h2>
        <p>{done} reviews this session.</p>
        <button onClick={() => go("/")}>Home</button>
      </div>
    );

  const ctx = card.context;
  const produce = card.direction === "produce";
  const speak = async () => {
    if (!ctx) return;
    try {
      await playUrl(audio.current!, ttsUrl(ctx.sentence), s.rate);
    } catch {
      await browserSpeak(ctx.sentence, s.rate);
    }
  };
  const rate = async (r: number) => {
    await api.review(card.card_id, r, ctx?.id ?? null, Date.now() - t0.current);
    setDone(done + 1);
    setI(i + 1);
  };
  const doCheck = () => {
    const ok = accepted(card).includes(norm(typed));
    setCheck(ok);
    setShown(true);
  };

  return (
    <div className="stack echo">
      <div className="muted small center">
        {i + 1} / {queue.length} · {produce ? "recall" : "recognise"} · {card.reps === 0 ? "new" : `review ${card.reps}`}
      </div>
      <div className="card">
        {ctx ? (
          <p className="sentence" onClick={speak}>
            <TokenText
              tokens={ctx.tokens}
              text={ctx.sentence}
              highlightKey={produce ? undefined : card.key}
              blankKey={produce && !shown ? card.key : undefined}
              hideRubyFor={shown ? undefined : new Set([card.key])}
            />
          </p>
        ) : (
          <p className="sentence">{produce ? "＿＿" : card.lemma}</p>
        )}
        <div className="row">
          <button className="ghost" onClick={speak}>
            ▶
          </button>
          {produce && ctx?.cue && <span className="cue">hint: {ctx.cue}</span>}
        </div>
        {produce && !shown && (
          <div className="row">
            <input
              autoFocus
              value={typed}
              onChange={(e) => setTyped(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && doCheck()}
              placeholder="type the word"
              lang="ja"
            />
            <button onClick={doCheck}>Check</button>
          </div>
        )}
        {!produce && !shown && <button onClick={() => setShown(true)}>Show meaning</button>}
        {shown && (
          <div className="answer">
            {check !== null && <div className={check ? "ok" : "bad"}>{check ? "✓ correct" : `✗ ${typed || "—"}`}</div>}
            <div>
              <span className="lemma">{card.lemma}</span> <span className="reading">{card.reading}</span>
            </div>
            {s.gloss !== "en" && card.definition_ja && <p className="def-ja">{card.definition_ja}</p>}
            {s.gloss !== "ja" && <p className="def-en">{card.gloss_en}</p>}
            {ctx?.translation && <p className="muted small">{ctx.translation}</p>}
          </div>
        )}
      </div>
      {shown && (
        <div className="ratings">
          <button className={`r1 ${check === false ? "suggest" : ""}`} onClick={() => rate(1)}>Again</button>
          <button className="r2" onClick={() => rate(2)}>Hard</button>
          <button className={`r3 ${check === true ? "suggest" : ""}`} onClick={() => rate(3)}>Good</button>
          <button className="r4" onClick={() => rate(4)}>Easy</button>
        </div>
      )}
      {ctx?.id && (
        <button className="ghost small" onClick={async () => { await api.report("context", ctx.id!); setI(i + 1); }}>
          This sentence sounds wrong — skip and remove it
        </button>
      )}
    </div>
  );
}
