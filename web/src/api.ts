// Typed wrappers around the Fluency Engine HTTP API.

export type Ruby = [string, string | null][];

export interface Tok {
  s: string;
  b: number;
  e: number;
  key: string;
  lemma: string;
  reading: string;
  sr: string;
  pos: string;
  count: boolean;
  proper: boolean;
  p: number;
  t?: boolean;
  ruby: Ruby;
}

export interface Line {
  speaker: string;
  text: string;
  translation_en: string;
  tokens: Tok[];
  audio?: string;
}

export interface Gloss {
  lemma: string;
  reading: string;
  pos: string;
  rank: number | null;
  en: string | null;
  ja?: string;
  en_context?: string;
}

export interface Question {
  question: string;
  options: string[];
  answer: number;
}

export interface Target {
  key: string;
  lemma: string;
  reading: string;
  count: number;
  definition_ja: string;
  definition_en: string;
  remeet: boolean;
}

export interface Episode {
  id: number;
  title: string;
  genre: string;
  topic: string;
  status: string;
  coverage: number;
  audio_status: string;
  body: { lines: Line[]; speakers: { name: string; description: string }[]; questions: Question[]; glosses: Record<string, Gloss> };
  targets: Target[];
  coverage_detail: { coverage_non_target?: number; tokens?: number };
}

export interface EpisodeSummary {
  id: number;
  title: string;
  genre: string;
  coverage: number;
  status: string;
  audio_status: string;
  created_at: string;
}

export interface AppState {
  ability: { theta: number; theta_sd: number; guess_rate: number; source: string; frontier_rank: number };
  vocabulary: { estimate: number; low: number; high: number; frontier_rank: number; source: string };
  placement_done: boolean;
  echo: { due_now: number; new_waiting: number; due_24h: number; active_cards: number; evidence_only_cards: number };
  episodes: EpisodeSummary[];
  episodes_completed: number;
  echo_reviews: number;
  tts: boolean;
  llm_provider: string;
  genres: string[];
}

export interface PlacementItem {
  type: "yesno" | "mcq";
  kind?: "word" | "pseudo";
  id: string;
  display: string;
  options?: string[];
}

export interface PlacementResponse {
  session_id: string;
  item: PlacementItem | null;
  done: boolean;
  n: number;
  result?: {
    frontier_rank: number;
    theta_sd: number;
    guess_rate: number;
    items: number;
    pseudo_false_alarms: number;
    pseudo_items: number;
    vocabulary: { estimate: number; low: number; high: number };
  };
}

export interface EchoCard {
  card_id: number;
  key: string;
  direction: "recognize" | "produce";
  reps: number;
  lemma: string;
  reading: string;
  gloss_en: string | null;
  definition_ja: string | null;
  context: null | {
    id: number | null;
    sentence: string;
    answer: string | null;
    cue: string | null;
    translation: string | null;
    source: string;
    tokens: Tok[];
  };
}

export interface Job {
  id: string;
  kind: string;
  status: "queued" | "running" | "done" | "failed";
  progress: string;
  result: any;
  error: string | null;
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    ...init,
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      detail = (await res.json()).detail ?? detail;
    } catch {
      /* not JSON */
    }
    throw new Error(`${res.status}: ${detail}`);
  }
  return res.json() as Promise<T>;
}

const post = <T>(path: string, body: unknown) => req<T>(path, { method: "POST", body: JSON.stringify(body) });

export const api = {
  state: () => req<AppState>("/api/state"),
  login: (token: string) => post<{ ok: boolean }>("/api/login", { token }),
  placementStart: (level: string) => post<PlacementResponse>("/api/placement/start", { level }),
  placementAnswer: (session_id: string, response: string | number) =>
    post<PlacementResponse>("/api/placement/answer", { session_id, response }),
  episodes: () => req<EpisodeSummary[]>("/api/episodes"),
  episode: (id: number) => req<Episode>(`/api/episodes/${id}`),
  events: (id: number, events: { type: string; key: string }[]) => post(`/api/episodes/${id}/events`, { events }),
  complete: (id: number, answers: number[], tapped: string[]) =>
    post<{ correct: number; total: number; passed: boolean; cards: number }>(`/api/episodes/${id}/complete`, {
      answers,
      tapped,
    }),
  generateEpisode: (genre?: string, topic?: string) => post<{ job_id: string }>("/api/generate/episode", { genre, topic }),
  generateEcho: () => post<{ job_id: string }>("/api/generate/echo", {}),
  job: (id: string) => req<Job>(`/api/jobs/${id}`),
  echoQueue: () => req<EchoCard[]>("/api/echo/queue"),
  review: (card_id: number, rating: number, context_id: number | null, duration_ms: number) =>
    post<{ due: string; stability: number }>("/api/echo/review", { card_id, rating, context_id, duration_ms }),
  report: (kind: "context" | "line", id: number, line?: number, note = "") => post("/api/report", { kind, id, line, note }),
  analyze: (text: string) =>
    post<{ coverage: number; tokens: number; unknown: { key: string; lemma: string; count: number; p: number; gloss_en: string | null }[]; token_list: Tok[] }>(
      "/api/text/analyze",
      { text }
    ),
  lexeme: (key: string) => req<any>(`/api/lexeme?key=${encodeURIComponent(key)}`),
};

export function ttsUrl(text: string): string {
  return `/api/tts?text=${encodeURIComponent(text)}`;
}
