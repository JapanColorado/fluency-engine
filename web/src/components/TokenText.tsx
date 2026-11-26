import type { Tok } from "../api";
import { useSettings } from "../settings";

interface Props {
  tokens: Tok[];
  text?: string; // original text, to preserve characters between tokens
  onTap?: (t: Tok) => void;
  hideRubyFor?: Set<string>;
  blankKey?: string; // render this item as a blank (productive recall)
  highlightKey?: string;
}

export function TokenText({ tokens, text, onTap, hideRubyFor, blankKey, highlightKey }: Props) {
  const s = useSettings();
  const out: JSX.Element[] = [];
  let pos = 0;
  tokens.forEach((t, i) => {
    if (text && t.b > pos) out.push(<span key={`g${i}`}>{text.slice(pos, t.b)}</span>);
    pos = t.e;
    const showRuby =
      t.count &&
      !hideRubyFor?.has(t.key) &&
      (s.furigana === "all" || (s.furigana === "unknown" && t.p < s.furiganaThreshold));
    const cls = ["tok", t.count ? "tap" : "", t.t ? "target" : "", t.key === highlightKey ? "hl" : "", t.p < 0.5 && t.count ? "unk" : ""]
      .filter(Boolean)
      .join(" ");
    if (blankKey && (t.key === blankKey)) {
      out.push(
        <span key={i} className="tok blank">
          {"＿".repeat(Math.max(2, t.s.length))}
        </span>
      );
      return;
    }
    out.push(
      <span key={i} className={cls} onClick={t.count && onTap ? () => onTap(t) : undefined}>
        {t.ruby.map(([seg, r], j) =>
          showRuby && r ? (
            <ruby key={j}>
              {seg}
              <rt>{r}</rt>
            </ruby>
          ) : (
            <span key={j}>{seg}</span>
          )
        )}
      </span>
    );
  });
  if (text && pos < text.length) out.push(<span key="tail">{text.slice(pos)}</span>);
  return <>{out}</>;
}
