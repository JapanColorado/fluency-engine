# Data sources and licences

All data is used for a personal, single-user application.

| Data | Use | Licence | In repo? |
|---|---|---|---|
| [JMdict](https://www.edrdg.org/jmdict/j_jmdict.html) (EDRDG), English edition | glosses, headwords, POS | CC BY-SA 4.0 — attribution to the Electronic Dictionary Research and Development Group | No; `fe data fetch` downloads it |
| [SudachiPy + SudachiDict core](https://github.com/WorksApplications/sudachi.rs) | tokenization, normalization | Apache-2.0 | No; Python dependency |
| [OpenSubtitles 2018 (OPUS)](https://opus.nlpl.eu/OpenSubtitles/corpus/version/OpenSubtitles) Japanese mono | spoken-register frequency counts | see OPUS / opensubtitles.org terms | Only derived counts |
| [CC-100](https://data.statmt.org/cc-100/) Japanese (via `range3/cc100-ja`), shard 0, 30M-char sample | general written-register counts | Common Crawl terms of use | Only derived counts |
| [Wikipedia](https://huggingface.co/datasets/wikimedia/wikipedia) 20231101.ja, shard 0, 30M-char stride sample | encyclopedic-register counts | CC BY-SA 4.0 | Only derived counts |
| JLPT vocabulary lists (Jonathan Waller, via [open-anki-jlpt-decks](https://github.com/jamsinclair/open-anki-jlpt-decks)) | curriculum prior (N5–N1 levels) | lists CC BY (Waller); repo MIT | No; `fe data fetch` downloads them |
| [VOICEVOX](https://voicevox.hiroshiba.jp/) engine and voices | TTS | engine LGPL-3.0; each voice has its own terms (most allow personal use with credit) | No |
| FSRS ([py-fsrs](https://github.com/open-spaced-repetition/py-fsrs)) | scheduling | MIT | No; Python dependency |

`src/fluency_engine/resources/ja_lemma_freq.tsv.gz` contains only per-lemma counts
and document counts (no text) and records the corpus sizes and weights in its header.
`ja_pseudowords.tsv.gz` contains generated non-words. Rebuild both with
`fe data fetch --corpora && fe data build-frequency` (~2.8 GB download, ~3 min on 4 cores).
