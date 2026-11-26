# Fluency Engine

A personal Japanese-acquisition engine built from [the design review](docs/design-review.md):
a token-level model of what you know drives generated input pitched at 95–98%
known words, FSRS reviews that never show the same card twice, and an adaptive
placement test. It runs as a single-user home server (FastAPI + SQLite) with an
installable web app you open on your phone over Tailscale.

**Status: MVP stages 1–3 of the design doc are built** — foundations (lexicon,
tokenizer, knowledge model, placement test, Anki import), Edge Stream (generated
episodes with coverage enforcement and an independent editor pass) and Echo
(spaced reviews in fresh, verified contexts). The Cast (voice conversation
partner), Ear Gym, Forge and Capture are not built yet; see
[docs/ROADMAP.md](docs/ROADMAP.md) for everything that's left.

## What it does today

| Piece | What you get |
|---|---|
| **Placement** | ~50-item adaptive yes/no test with made-up words and meaning checks. Estimates your vocabulary frontier (the frequency rank where you know half the words) and a guess rate. |
| **Knowledge model** | Every lemma gets P(know) from your ability and its frequency, corrected for textbook words (JLPT lists), transparent compounds and loanwords. That prior is overridden by FSRS states (Anki, Echo) and evidence (gloss taps, "I knew this", comprehension checks). Receptive and productive are tracked separately. |
| **Anki import** | Reads `.apkg`/`.colpkg` in all export formats, auto-detects word/reading/sentence fields for premade vocab and mined sentence decks, replays review history into FSRS. Default: evidence only (keep using Anki); `--migrate` moves reviews to Echo. |
| **Edge Stream** | Explainers, fiction, dialogues and news at your coverage frontier, built around 6–8 new words from your frontier, each used 2+ times. Coverage is measured by the tokenizer against your model, not taken from the LLM; drafts are revised until in band, then checked by a second model acting as a native editor. Audio-first reader with tap-to-gloss (English + easy-Japanese definitions), furigana only on words you probably don't know, line translations, comprehension questions. |
| **Echo** | FSRS (py-fsrs, FSRS-6) review queue. Each review shows the word in a newly generated, verified sentence; recognition first, recall (typed) once stability ≥ 7 days. |
| **Text check** | Paste any Japanese text to see your expected coverage and the words you probably don't know (precursor to Capture). |

Measured on this build (real model, assumed N2 learner):
- One explainer episode took 5 LLM calls and ~110 s. That was 1 generation, 2 coverage revisions, 1 editor critique and 1 fix pass. It ended at 96.1% expected coverage, with all 8 targets used at least twice.
- Dialogues are harder: everyday speech needs words corpus frequency underrates. The first dialogue stalled at 94%; after the fixes below, the same seed landed at 95.3% in about 160 s.
- The editor pass caught a collocation error a learner would have absorbed (お金を**溜める** → 貯める) and two logic problems.
- Echo contexts: about 60–70% of generated sentences pass the vocabulary check plus the editor check, and only those are served.
- Placement: in simulations with synthetic learners, it recovers the true frontier within about ±25%, across levels and guess rates.

## Setup (home server, Pop!_OS)

Requirements: Python 3.12+, [uv](https://docs.astral.sh/uv/), Node 18+ (to build the
web app), Claude Code signed in with your plan (for generation), optionally Docker
(for VOICEVOX).

```bash
git clone <this repo> ~/fluency-engine && cd ~/fluency-engine
uv sync                              # Python deps into .venv
cp fluency.example.toml fluency.toml # edit interests, voices, etc.

.venv/bin/fe data fetch              # JMdict (10 MB) + JLPT lists
.venv/bin/fe data build              # → var/lexicon.sqlite (~20 s)

(cd web && npm install && npm run build)

deploy/voicevox.sh &                 # optional: Japanese TTS on 127.0.0.1:50021
.venv/bin/fe serve                   # http://<tailscale-host>:8765
```

Then on your phone, open the server's Tailscale address in Chrome and choose
"Add to Home screen".

First steps:
1. Take the placement test (web app or `fe placement`).
2. Import Anki: export your deck with **"Include scheduling information"** checked. Run `fe import anki deck.apkg --dry-run` to check the detected fields, then run it again without `--dry-run`.
3. Generate an episode from the Today screen (about 2 minutes), or with `fe generate episode`.
4. Install the systemd units in `deploy/` to run the server permanently. The nightly timer tops up episodes and Echo contexts at 03:17.

### LLM access

The default provider runs `claude -p` with your own Claude plan. That is personal,
single-user use, which the Agent SDK/Claude Code terms allow as of the design
review. Don't expose it to other users. Each call strips tools, settings and MCP
and replaces the system prompt, so the overhead is about 2k tokens per call. To use an API
key instead, set `provider = "anthropic_api"` and export `ANTHROPIC_API_KEY`. The
API path enables server-side refusal fallback for Sonnet/Opus models. A key will
be needed for the real-time Cast anyway.

## CLI

```
fe status                         ability, vocabulary estimate, Echo queue, episodes
fe placement [--level n2]         adaptive vocabulary test in the terminal
fe import anki FILE [--dry-run] [--migrate] [--map "Type:word=F,sentence=G"]
fe generate episode [--genre dialogue] [--topic ...] [--n 3]
fe generate echo [--days 3]       fresh contexts for cards due soon
fe nightly                        what the timer runs
fe coverage "日本語のテキスト"       expected coverage + probably-unknown words
fe data lookup 単語               tokenization, key, rank, P(know), gloss
fe data build-frequency           rebuild the bundled frequency list (needs `fe data fetch --corpora`, 2.8 GB)
fe serve                          API + web app
```

## Development

```bash
uv sync && .venv/bin/pytest -q     # 39 tests, ~6 s, no network or downloads needed
.venv/bin/ruff check src tests
cd web && npm run dev              # Vite dev server proxying /api to fe serve
```

Docs: [architecture](docs/ARCHITECTURE.md) · [what's left](docs/ROADMAP.md) ·
[data sources & licences](docs/DATA.md) · [original design review](docs/design-review.md)
