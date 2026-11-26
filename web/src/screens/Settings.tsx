import { useState } from "react";
import { api } from "../api";
import { setSettings, useSettings } from "../settings";

export function Settings() {
  const s = useSettings();
  const [token, setToken] = useState("");
  const [msg, setMsg] = useState("");
  return (
    <div className="card stack">
      <h2>Settings</h2>
      <label>
        Furigana
        <select value={s.furigana} onChange={(e) => setSettings({ furigana: e.target.value as any })}>
          <option value="unknown">only on words I probably don't know</option>
          <option value="all">on every kanji word</option>
          <option value="none">never</option>
        </select>
      </label>
      {s.furigana === "unknown" && (
        <label>
          Show furigana below P(know) = {s.furiganaThreshold.toFixed(2)}
          <input type="range" min={0.5} max={0.99} step={0.01} value={s.furiganaThreshold}
            onChange={(e) => setSettings({ furiganaThreshold: parseFloat(e.target.value) })} />
        </label>
      )}
      <label>
        Glosses
        <select value={s.gloss} onChange={(e) => setSettings({ gloss: e.target.value as any })}>
          <option value="both">Japanese + English</option>
          <option value="ja">Japanese definitions (targets), English otherwise</option>
          <option value="en">English only</option>
        </select>
      </label>
      <label className="check">
        <input type="checkbox" checked={s.listenFirst} onChange={(e) => setSettings({ listenFirst: e.target.checked })} />
        Listen first (text hidden until revealed)
      </label>
      <label>
        Playback speed {s.rate.toFixed(2)}×
        <input type="range" min={0.6} max={1.6} step={0.05} value={s.rate}
          onChange={(e) => setSettings({ rate: parseFloat(e.target.value) })} />
      </label>
      <hr />
      <label>
        Server token (only if the server has one configured)
        <input type="password" value={token} onChange={(e) => setToken(e.target.value)} />
      </label>
      <button
        className="ghost"
        onClick={async () => {
          try {
            await api.login(token);
            setMsg("Saved.");
          } catch (e) {
            setMsg(String(e));
          }
        }}
      >
        Save token
      </button>
      {msg && <p className="muted small">{msg}</p>}
    </div>
  );
}
