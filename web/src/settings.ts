import { useEffect, useState } from "react";

export interface Settings {
  furigana: "unknown" | "all" | "none";
  furiganaThreshold: number; // show furigana when P(know) is below this
  gloss: "both" | "en" | "ja";
  listenFirst: boolean;
  rate: number;
}

const DEFAULTS: Settings = { furigana: "unknown", furiganaThreshold: 0.85, gloss: "both", listenFirst: true, rate: 1 };
const KEY = "fe.settings.v1";

function load(): Settings {
  try {
    const raw = localStorage.getItem(KEY);
    return raw ? { ...DEFAULTS, ...JSON.parse(raw) } : DEFAULTS;
  } catch {
    return DEFAULTS;
  }
}

let current = load();
const listeners = new Set<(s: Settings) => void>();

export function setSettings(patch: Partial<Settings>) {
  current = { ...current, ...patch };
  try {
    localStorage.setItem(KEY, JSON.stringify(current));
  } catch {
    /* private mode */
  }
  listeners.forEach((l) => l(current));
}

export function useSettings(): Settings {
  const [s, set] = useState(current);
  useEffect(() => {
    listeners.add(set);
    return () => {
      listeners.delete(set);
    };
  }, []);
  return s;
}
