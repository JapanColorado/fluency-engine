# Architecture

```
 Phone (PWA, React)  ──HTTPS over Tailscale──►  Home server (FastAPI, `fe serve`)
   Today · Reader · Echo · Placement · Progress     │
   service worker: shell + episodes + audio cache   ├─ KnowledgeModel  (learner.sqlite)
                                                   ├─ Lexicon         (lexicon.sqlite, read-only)
                                                   ├─ Tokenizer       (SudachiPy, split mode B)
                                                   ├─ JobRunner ──► LLMProvider ──► claude -p (your plan)
                                                   │                             └► Messages API (key)
                                                   └─ TTS ──► VOICEVOX engine (localhost:50021)
 systemd timer ──► `fe nightly` (episodes + Echo contexts)
```

Source layout (`src/fluency_engine/`):

| Module | Responsibility |
|---|---|
| `nlp/tokenizer.py` | Sudachi wrapper; **lexeme keys** `lex:<normalized>|<lemma reading>|<POS>` shared by every component; furigana alignment |
| `lexicon/` | frequency counting (`frequency.py`), JMdict parsing (`jmdict.py`), pseudo-words, `build.py` (→ lexicon.sqlite), runtime `store.py` |
| `model/knowledge.py` | P(know) per item: frequency prior + FSRS + evidence; coverage; vocabulary estimate |
| `placement/cat.py` | adaptive yes/no test, grid posterior over (θ, guess rate) |
| `importers/anki.py` | `.apkg` reading (3 formats), field detection, FSRS reconstruction |
| `llm/provider.py` | `ClaudeCLIProvider`, `AnthropicAPIProvider`, `FakeProvider` behind one `complete_json` interface |
| `stream/` | target candidate pool, prompts/schemas, generate → measure → revise → critique pipeline |
| `echo/` | FSRS queue and review, batch context generation + verification |
| `tts/voicevox.py` | VOICEVOX client, per-line episode synthesis |
| `api/` | FastAPI app, background job runner |
| `migrations/` | numbered SQL migrations for learner.sqlite (`PRAGMA user_version`) |
| `resources/` | bundled frequency list and pseudo-words (derived data, ~2.3 MB) |

## Lexeme identity

Everything hinges on one word identity. Sudachi split mode B gives dictionary-sized
units (選挙管理委員会 → 選挙 / 管理 / 委員会). The key uses Sudachi's *normalized form*
(folds 分る/わかる/分かる), the reading of that normalized form (separates 方 ほう/かた),
and the coarse POS. The frequency list, JMdict matching, Anki import and coverage of
generated text all use the same keys, so "do I know this token?" is a dictionary lookup.

JMdict matching ranks candidate entries by POS compatibility, then match specificity,
then kana-headword preference (for kana lemmas), then the common flag. This keeps the
particle に from being glossed as 荷 "load", or the auxiliary た as 多 "multi-".

## Knowledge model

For lexeme w with frequency rank r_w:

```
r'_w = min(r_w, JLPT_RANK[level_w])          curriculum prior: N5→700, N4→1400, N3→3500, N2→5500, N1→8000
b_w = ln(r'_w) − 0.7·[katakana loanword]
prior(w) = σ(a · (θ − b_w))                 a = 1.5 (configurable), θ from placement
prior(w) ← max(prior(w), 0.9 · Π prior(parts))   compound transparency (Sudachi split-mode-A parts)
prior(w) ← max(prior(w), 0.9) for interjections
productive prior uses θ − 1.2
```

Why the corrections exist:
- **Curriculum prior.** Corpus frequency badly underrates textbook vocabulary. 来月 ("next month") is corpus rank ~8,000 but an N5 word, so it was flagged as probably unknown in the first real dialogue.
- **Compounds.** 何枚 is rare as a unit, but 何 + 枚 are basic. Mode-A parts are matched to frequency-list lexemes by lemma and reading, because the POS can differ between split modes.
- **Limits.** Some transparent compounds are single A-units in Sudachi (帰り道) and are still underrated.

θ is the ln of your "frontier rank" (where P(know) = ½). The posterior for an item:

- **FSRS card present** (Anki or Echo): R = retrievability now; recognition in context
  = R + 0.3·(1 − R); non-review evidence is added at half weight.
- **No card**: logit P = logit prior + Σ evidence, where evidence is log-likelihood ratios:
  gloss tap −1.5, "I knew this" +3, seen in a passage whose comprehension check you
  passed +0.25, placement yes/no from the test's own likelihoods (e.g. yes with guess
  rate 0.05 ≈ +3.0), co-occurrence in a mature mined Anki sentence +0.7.
- Proper nouns count as known (0.98), following Nation's coverage convention; Sudachi
  OOV tokens get 0.7 (katakana) or 0.3.

**Coverage** of a text = mean P(know) over countable tokens (punctuation, numerals,
Latin text excluded). It is an *expected* fraction of known running words, which is
what the 95–98% coverage literature (Hu & Nation 2000; Schmitt et al. 2011) measures.

All constants are reasoned defaults. Fitting them to your logs is the first item in
the roadmap.

## Placement test

Grid posterior over θ (135 points, ln 100 … ln 80k) × guess rate g (21 points, 0–0.5).
Response model: P(yes | word) = p(1−s) + (1−p)g with slip s = 0.03; P(yes | pseudo) = g;
meaning checks (4 options) multiply in P(correct | know) = 0.95, P(correct | guess) =
0.25. Each next real item is the difficulty that minimises expected posterior variance;
~20% are pseudo-words matched to the current level. Stops at sd(θ) < 0.22 after ≥30
items or at 60. `scripts/simulate_cat.py` and `tests/test_placement.py` check recovery
with synthetic learners.

Pseudo-words are two-kanji compounds assembled from real compounds of similar
frequency (first kanji of one, second of the other). They are rejected if the bigram
appears anywhere in the ~100M-character frequency corpora, inside any JMdict headword,
or in Sudachi's dictionary.

## Edge Stream pipeline (`stream/generate.py`)

1. **Genre and topic** rotate through `learner.genres` × `learner.interests`.
2. **Candidate pool** of 40 lexemes with posterior P(know) in [0.05, 0.6], in a rank window around θ. Candidates must:
   - have a JMdict gloss;
   - be attested in subtitles or web text (not only Wikipedia);
   - not be targeted in the last 14 days;
   - not be rare readings of common spellings (行く read ゆく).
   - The pool is sorted by frequency with jitter and capped at 60% nouns.
   - Weak targets from the last week are added as "re-meet" items.
3. **Generate** (Sonnet 5.5, JSON schema): the model picks the N targets that fit the topic and uses each 2+ times. It also writes the lines with translations, a short easy-Japanese definition for each target, and 3 comprehension questions.
4. **Analyze** deterministically:
   - tokenize every line;
   - compute expected coverage with the knowledge model;
   - count target uses, resolving homograph keys to the key the text actually uses;
   - list probably-unknown non-target words (P < 0.5).
5. **Revise** up to 2 rounds, naming the offending words and target problems, until coverage ≥ `coverage_target` (0.97) with ≤ 2 unknowns. The best attempt is kept, and it must be ≥ `coverage_min` (0.95) to count as acceptable.
6. **Critique** (Opus 5.5, native-editor prompt). It returns issues with severity, scores and a verdict. If any issue is serious, one fix pass runs. The fixes are kept only if coverage stays within 1.5 points and targets aren't dropped.
7. **Store** the episode: per-token payload (key, readings, ruby, P(know) at generation, target flag), glosses (JMdict + target definitions), coverage detail, all attempts, the critique, and every LLM call's model, duration and cost. Then **synthesize** audio per line with VOICEVOX.

Finishing an episode applies evidence (passed check → +0.25 for every non-tapped
word; failed → −0.05) and creates recognition cards for the targets.

## Echo (`echo/`)

- Cards: one per (item, direction). Recognition cards are created when an episode is
  finished; a recall card is added when recognition stability reaches 7 days.
- Contexts: for cards due within N days, one LLM call per 15 items writes 3 sentences
  each. Each sentence must contain the target (tokenizer-verified) with no other word
  below P = 0.4 and average ≥ 0.92. A batched editor call (Opus) then accepts or
  rejects each one. Only verified, unused contexts are served. Fallbacks: your real
  example sentence (e.g. from an Anki sentence card), then the least-used old context.
- "This sentence sounds wrong" removes a context from rotation; episode lines can be
  reported too (stored in the episode's verification record).

## Storage

- `lexicon.sqlite` (~140 MB, derived; rebuild any time):
  - `lexeme`: 131k rows with rank, per-million frequency, per-corpus counts, flags and gloss;
  - `jmdict_entry` and `jmdict_form`;
  - `pseudoword`.
- `learner.sqlite` (your history; back it up): `learner_item`, `exposure`, `card`, `review_log`, `example`, `content`, `echo_context`, `placement_session`, `job`, `anki_import`. See `migrations/001_initial.sql`.

## Where this deviates from the design doc, and why

| Design doc | Built | Reason |
|---|---|---|
| Native Android (Kotlin/Compose) | PWA served by the home server | Your choice. It's faster to iterate, testable end-to-end here, and the offline cache covers episodes and audio. Native remains an option (roadmap). |
| FSRS runs locally on the phone | FSRS runs on the server (py-fsrs) | One source of truth. An offline review queue is on the roadmap. |
| Agent SDK for batch | `claude -p` subprocess | Same runtime and same plan usage. The CLI flags let every call drop tools, settings and MCP and replace the system prompt (~2k tokens overhead), with no extra dependency. |
| Anki history imports into FSRS | Imported as **evidence only** by default; `--migrate` to move reviews | Avoids double-reviewing if you keep using Anki. Your call (see roadmap questions). |
| Targets chosen by the app | The app builds a pool from your frontier; the LLM picks the ones that fit the topic | Keeps targets both high-utility and topically coherent in one call. |
| Frequency from an existing list | Built from OpenSubtitles + CC-100 + Wikipedia with the app's own tokenizer | Keys must match the tokenizer exactly, and open lemma lists for Japanese are scarce. Wikipedia alone over-weights railway stations and history, so it's down-weighted. |
