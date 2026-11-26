import { useEffect, useState } from "react";
import { api, type Gloss, type Tok } from "../api";
import { useSettings } from "../settings";

interface Props {
  tok: Tok;
  gloss?: Gloss;
  onClose: () => void;
  onKnown?: (key: string) => void;
}

export function GlossSheet({ tok, gloss, onClose, onKnown }: Props) {
  const s = useSettings();
  const [more, setMore] = useState<any | null>(null);
  const [showMore, setShowMore] = useState(false);
  useEffect(() => {
    setMore(null);
    setShowMore(false);
  }, [tok.key]);
  const loadMore = async () => {
    setShowMore(true);
    if (!more) setMore(await api.lexeme(tok.key));
  };
  const en = gloss?.en_context || gloss?.en;
  return (
    <div className="sheet-backdrop" onClick={onClose}>
      <div className="sheet" onClick={(e) => e.stopPropagation()}>
        <div className="sheet-head">
          <div>
            <span className="lemma">{gloss?.lemma ?? tok.lemma}</span>
            <span className="reading">{gloss?.reading ?? tok.reading}</span>
          </div>
          <button className="ghost" onClick={onClose} aria-label="close">
            ✕
          </button>
        </div>
        <div className="meta">
          {tok.pos} · rank {gloss?.rank ?? "—"} · you probably know this: {Math.round(tok.p * 100)}%
          {tok.t && <span className="badge">target</span>}
        </div>
        {(s.gloss === "both" || s.gloss === "ja") && gloss?.ja && <p className="def-ja">{gloss.ja}</p>}
        {(s.gloss === "both" || s.gloss === "en" || !gloss?.ja) && en && <p className="def-en">{en}</p>}
        {showMore && more && (
          <div className="entries">
            {more.entries.map((e: any) => (
              <div key={e.id} className="entry">
                <div className="entry-head">
                  {e.kanji.join("・")} 【{e.readings.join("・")}】
                </div>
                <ol>
                  {e.senses.map((sn: any, i: number) => (
                    <li key={i}>
                      <span className="pos">{sn.pos.join(", ")}</span> {sn.gloss.join("; ")}
                    </li>
                  ))}
                </ol>
              </div>
            ))}
          </div>
        )}
        <div className="row">
          {!showMore && (
            <button className="ghost" onClick={loadMore}>
              Full entry
            </button>
          )}
          {onKnown && (
            <button
              onClick={() => {
                onKnown(tok.key);
                onClose();
              }}
            >
              I knew this
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
