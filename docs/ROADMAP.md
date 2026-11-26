# What's left

Status as of this build: **MVP weeks 1–3 of the design doc are done** (foundations,
Edge Stream, Echo) plus a minimal progress page and a paste-text coverage tool.
This file lists everything else, ordered by what I'd do next, followed by known
limitations and decisions that need your input.

## 0. First: use it, and calibrate the model on your data

The coverage numbers are only as good as the knowledge model, and its constants are
reasoned defaults, not fitted values. Before building more features:

1. **Import your Anki collection and take the placement test.** This gives the model
   thousands of item-level observations.
2. **Fit the prior** (`model/fit.py`, not written yet):
   - fit a logistic regression of observed knowledge on ln(rank) and features (katakana, kanji count, POS, compound transparency), using CAT answers, Anki FSRS states and gloss taps;
   - re-estimate the discrimination `a` (currently 1.5), the loanword bonus and the evidence weights;
   - show a calibration plot (predicted P(know) against observed tap rate in episodes).
   - Why this matters: the first real dialogue episode stalled at 92–94% expected coverage. Two fixes went in during this build:
     - a JLPT curriculum prior (来月 had corpus rank ~8,000 but is an N5 word);
     - compound transparency via Sudachi split-mode-A parts (何枚 = 何 + 枚).
   - Plus a sharper revision prompt; the same dialogue then landed at 95.3%. The remaining constants are still unfitted.
3. **Compound transparency gaps.** Some transparent compounds are a single A-unit in Sudachi (帰り道 = 帰り + 道), so the prior still underrates them. Add a JMdict/character-level decomposition fallback.
4. **FSRS parameters.** Optimize on your own review history: `fsrs[optimizer]`, or import the parameters Anki already optimized.
5. **N-of-1 experiment logging** (design doc, MVP week 5). Randomize new items into conditions (fresh-context Echo vs. fixed sentence; later prompts vs. recasts) and report 30-day retention per condition.

## 1. Remaining MVP (design doc weeks 4–5)

### Cast — one character, text first, then push-to-talk voice (week 4)
- **Needs** an `ANTHROPIC_API_KEY` for low-latency calls (Haiku 5.5). The `AnthropicAPIProvider` already exists; add streaming.
- Character bible, register and memory summary: a new `character` table and storyline state.
- **Feedback policy:** prompts (clarification request, elicitation, metalinguistic hint) for errors on current target structures; recast if you can't self-repair; let out-of-scope errors pass. Classify feedback asynchronously with Sonnet after each turn so the conversation isn't blocked.
- **Needs grammar items first** (see §2) so "target structures" exist.
- **Voice:** streaming ASR (Whisper on the server), end-of-speech detection, first-clause TTS, filler acknowledgements; target < 1.2 s to first audio.
- Log utterances (`utterance` table in the design doc) with error tags and whether you self-repaired. These are productive-knowledge evidence.

### Honest dashboard (week 5) — partially done
- Done: vocabulary estimate with a 90% interval, frontier rank, activity counts.
- Missing:
  - **coverage of a chosen target text** ("you know 96.4% of tokens in *Frieren* vol. 1; ~420 words to 98%");
  - true retention rate over time from Echo logs;
  - projected hours to goal, using your measured learning rate and labelled as a projection;
  - re-run placement every ~4 weeks with fresh items, compared against the model's predictions (guards against Goodhart).

## 2. Knowledge model gaps
- **Grammar/construction items** (`gram:` keys):
  - multiword units that Sudachi B-mode splits (について → に/つく/て; わけにはいかない, ことになっている), detected by patterns over token sequences;
  - a JLPT-tagged grammar inventory;
  - construction probes in placement.
  - Until then, glosses on the pieces of compound particles can mislead. For example, つく in について shows "to be lit".
- **Kanji items** and a separate kanji-reading test (the design doc tests words and kanji readings separately).
- Productive evidence from output (Cast, Forge, typed recall in Echo is already logged).
- Domain lexicons: weight targets toward your goal domains (economics, CS). Currently this only happens through topic choice.

## 3. Edge Stream improvements
- **Shift toward authentic content as coverage rises.** Add ingestion and selection (NHK News Web / NHK Easy, Aozora Bunko, articles you paste or share), scored by your coverage.
- **Corpus grounding:** first introduction of a target from a vetted human sentence (e.g. Tatoeba, CC-BY) when one fits.
- **Listening:**
  - a speech-rate ladder (find the mora/second where comprehension drops; nudge it up);
  - per-line timing;
  - Opus transcoding (WAV is ~50 KB/s);
  - audio for Echo contexts (synthesized on demand today).
- **Verification:**
  - the editor pass is probabilistic. It rejected 「チケットが当選した」 in one batch and passed a near-identical sentence in another;
  - add a second opinion when the generator and editor disagree, track report rates per model, and export flagged lines for occasional native review.
- **Naturalness vs. vocabulary budget:** the editor sometimes restores rarer natural words that the budget had paraphrased away (お風呂の店 → 銭湯). The revision prompt now lets essential words become extra targets. Watch whether that keeps episodes in band.
- **Topic model** from your interests: Claude memory export, reading and watch history, Kindle highlights (design doc Step 3).
- **Series and narrative continuity** across episodes (feeds the Cast).

## 4. Echo improvements
- **Offline review queue:** run FSRS in the browser (ts-fsrs), queue reviews in IndexedDB, sync on reconnect.
- Listening-only cards (audio prompt), interleaving of confusable items, leech handling, and a daily review cap with load balancing.
- More context variety controls (register, speaker, form) and per-item context budgets.

## 5. Later modalities (design doc roadmap)
- **v0.2 Ear Gym:**
  - HVPT minimal pairs and pitch-accent identification (箸/橋/端, 雨/飴, long vs. short vowels, geminates) across many VOICEVOX voices;
  - accent driven by a pitch-accent dictionary (e.g. Kanjium, CC BY-SA) by editing `accent_phrases` in VOICEVOX audio queries;
  - validate synthetic speaker variability against human talkers.
- **v0.2 Forge:**
  - 4/3/2 retellings of the day's episode, recorded and run through ASR;
  - speech rate, mean length of run and pauses;
  - shadowing with an F0 overlay against the target accent (akusento-style scorer).
- **v0.3 Capture:**
  - photo OCR and a share target for real-world text, mining unknown items with their real context;
  - `/api/text/analyze` and the Progress page tool are the starting point.
- **v0.3** Multi-character Cast with persistent storylines.
- **v0.4:**
  - beginner mode with the Metamorphosis on-ramp, as an A/B-tested experiment;
  - a second language (Spanish), which needs per-language tokenizer, lexicon and frequency modules.
- **v1.0:**
  - monthly re-placement validation;
  - projected-hours model calibrated on your data;
  - export of recordings to a human tutor.

## 6. Infrastructure and tech debt
- Native Android app, only if the PWA's limits bite (background audio, mic capture for voice calls, offline).
- Anki import via upload in the web app (CLI only today), and a clear Anki ↔ Echo sync story.
- Nightly `sqlite3 .backup` of learner.sqlite.
- CI (GitHub Actions: pytest, ruff, web build).
- Auth is a single optional bearer token. Fine behind Tailscale; don't expose the port publicly.
- Real VOICEVOX was not reachable from the build environment. The adapter is tested against a mock of its HTTP API, so run `fe tts speakers` once on the server to confirm.
- The Agent SDK / plan-usage policy has changed several times. The provider abstraction makes switching to an API key a one-line config change.

## Known limitations (today)
- **Vocabulary size** counts Sudachi lemmas, not word families, so it isn't comparable to English VST numbers. Placement accuracy is about ±25% on the frontier rank.
- **Frequency list skews:** translated foreign films (subtitles), web spam (CC-100), encyclopedic topics (Wikipedia, down-weighted to 20%).
- **Glosses are English only** (JMdict). Japanese definitions exist only for episode targets (LLM-written, editor-checked).
- **Coverage is an expectation under the model.** Without placement it uses a default ability (frontier rank 3,000).

## Decisions I need from you
1. **Anki: keep reviewing there, or move to Echo?** The importer defaults to evidence-only (no double reviews). `fe import anki --migrate` makes the imported cards active in Echo.
2. **Below-band episodes:** serve them flagged, as now, or hide them until a regeneration lands in band?
3. **Daily budget:** new cards per day (15), episodes per night (3) and episode length (~900 characters, ~3 min).
4. **Voices:** which VOICEVOX narrator and dialogue voices you like (`fe tts speakers`, then set them in `fluency.toml`).
5. **Line translations:** keep English translations available behind the EN button, or remove that L1 crutch?
