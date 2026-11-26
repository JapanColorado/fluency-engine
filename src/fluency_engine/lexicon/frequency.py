"""Build a lemma frequency list from corpora, using the same tokenizer as the app.

Default corpora (downloaded by ``fe data fetch --corpora``):

* subs (weight 0.45): OpenSubtitles 2018 Japanese monolingual text (OPUS), ~35M chars.
  Subtitle frequencies are the best single predictor of word familiarity (SUBTLEX).
* web (weight 0.35): one shard of CC-100 Japanese (general web text), sampled.
* wiki (weight 0.20): one shard of Japanese Wikipedia, stride-sampled, capped per
  article to limit burstiness; down-weighted because its topics are encyclopedic
  (railway stations, historical figures) rather than everyday.

Frequencies are per million countable tokens in each corpus, combined as a
weighted arithmetic mean so words common in *any* register rank reasonably.
The output TSV is small and committed to the repo (``data/frequency/``), so a
normal install never needs to re-run this.

The same pass records every kanji-kanji character bigram that occurs anywhere in
the corpora, which is the strongest available check that a pseudo-word is not a
real word (see ``pseudowords.py``).
"""

from __future__ import annotations

import gzip
import io
import itertools
import math
from collections import Counter
from collections.abc import Iterable, Iterator
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from ..nlp.kana import is_kanji

_tokenizer = None


def _init_worker() -> None:
    global _tokenizer
    from ..nlp.tokenizer import Tokenizer

    _tokenizer = Tokenizer()


@dataclass
class ChunkCounts:
    counts: Counter = field(default_factory=Counter)  # (key, pos_detail) -> n
    docs: Counter = field(default_factory=Counter)  # key -> number of docs containing it
    total: int = 0
    n_docs: int = 0
    bigrams: set[str] = field(default_factory=set)
    chars: int = 0

    def merge(self, other: ChunkCounts) -> None:
        self.counts.update(other.counts)
        self.docs.update(other.docs)
        self.total += other.total
        self.n_docs += other.n_docs
        self.bigrams |= other.bigrams
        self.chars += other.chars


def _count_docs(docs: list[str]) -> ChunkCounts:
    assert _tokenizer is not None
    out = ChunkCounts()
    for doc in docs:
        seen: set[str] = set()
        out.n_docs += 1
        out.chars += len(doc)
        prev = ""
        for c in doc:
            if prev and is_kanji(prev) and is_kanji(c):
                out.bigrams.add(prev + c)
            prev = c
        for t in _tokenizer.tokenize(doc):
            if not t.countable:
                continue
            detail = "-".join(p for p in t.pos[:3] if p != "*")
            out.counts[(t.key, detail)] += 1
            out.total += 1
            seen.add(t.key)
        out.docs.update(seen)
    return out


def _batched(it: Iterable[str], n: int) -> Iterator[list[str]]:
    it = iter(it)
    while batch := list(itertools.islice(it, n)):
        yield batch


def count_documents(
    docs: Iterable[str], *, workers: int = 4, batch_size: int = 200, progress=None
) -> ChunkCounts:
    total = ChunkCounts()
    with ProcessPoolExecutor(max_workers=workers, initializer=_init_worker) as ex:
        for i, res in enumerate(ex.map(_count_docs, _batched(docs, batch_size), chunksize=1)):
            total.merge(res)
            if progress and i % 50 == 0:
                progress(total)
    return total


def subtitle_documents(path: Path, lines_per_doc: int = 400) -> Iterator[str]:
    """OPUS mono subtitles have no document markers; group consecutive lines."""
    with gzip.open(path, "rt", encoding="utf-8", errors="replace") as fh:
        for batch in _batched((line.strip() for line in fh), lines_per_doc):
            yield "\n".join(x for x in batch if x)


def parquet_documents(
    path: Path,
    *,
    chars_per_doc: int = 1500,
    max_chars: int = 30_000_000,
    min_chars: int = 40,
    column: str = "text",
) -> Iterator[str]:
    """Stride-sample documents across all row groups of a parquet shard."""
    import pyarrow.parquet as pq

    pf = pq.ParquetFile(path)
    total_rows = pf.metadata.num_rows
    # Estimate average doc length from the first row group to pick a stride.
    first = [t for t in pf.read_row_group(0, columns=[column]).column(column).to_pylist() if t]
    avg = max(min(sum(min(len(t), chars_per_doc) for t in first) / max(len(first), 1), chars_per_doc), 1)
    stride = max(1, int(total_rows * avg / max_chars))
    emitted = 0
    idx = 0
    for rg in range(pf.num_row_groups):
        for text in pf.read_row_group(rg, columns=[column]).column(column).to_pylist():
            idx += 1
            if idx % stride:
                continue
            if not text or len(text) < min_chars:
                continue
            doc = text[:chars_per_doc]
            emitted += len(doc)
            yield doc
            if emitted >= max_chars:
                return


def line_parquet_documents(
    path: Path, *, chars_per_doc: int = 1500, max_chars: int = 30_000_000, column: str = "text"
) -> Iterator[str]:
    """CC-100 style shards store one paragraph per row with blank rows between documents.

    Samples whole row groups at a stride so that the sample spans the shard.
    """
    import pyarrow.parquet as pq

    pf = pq.ParquetFile(path)
    n_groups = pf.num_row_groups
    first = pf.read_row_group(0, columns=[column]).column(column).to_pylist()
    chars_per_group = max(sum(len(t or "") for t in first), 1)
    stride = max(1, int(n_groups * chars_per_group / max_chars))
    emitted = 0
    for rg in range(0, n_groups, stride):
        buf = ""
        for line in pf.read_row_group(rg, columns=[column]).column(column).to_pylist():
            line = (line or "").strip()
            if not line or len(buf) >= chars_per_doc:
                if buf:
                    emitted += len(buf)
                    yield buf
                buf = ""
                if emitted >= max_chars:
                    return
                if not line:
                    continue
            buf += line + "\n"
        if buf:
            emitted += len(buf)
            yield buf
        if emitted >= max_chars:
            return


@dataclass
class Corpus:
    name: str  # short id used in column names, e.g. "subs", "web", "wiki"
    weight: float
    counts: ChunkCounts


def write_frequency_tsv(corpora: list[Corpus], out: Path, min_count: int = 3) -> int:
    """Write the combined list. Score = weighted mean of per-million frequencies."""
    wsum = sum(c.weight for c in corpora)
    by_key: dict[str, dict] = {}
    for ci, c in enumerate(corpora):
        for (key, detail), n in c.counts.counts.items():
            row = by_key.setdefault(key, {"n": [0] * len(corpora), "details": Counter()})
            row["n"][ci] += n
            row["details"][detail] += n
    rows = []
    for key, r in by_key.items():
        if sum(r["n"]) < min_count:
            continue
        pm = sum(
            c.weight * r["n"][i] / max(c.counts.total, 1) * 1e6 for i, c in enumerate(corpora)
        ) / wsum
        cds = [c.counts.docs.get(key, 0) for c in corpora]
        rows.append((key, r["details"].most_common(1)[0][0], pm, r["n"], cds))
    rows.sort(key=lambda x: -x[2])
    out.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(out, "wt", encoding="utf-8") as fh:
        desc = " ".join(
            f"{c.name}:weight={c.weight},tokens={c.counts.total},docs={c.counts.n_docs},chars={c.counts.chars}"
            for c in corpora
        )
        fh.write(f"# corpora {desc}\n")
        names = [c.name for c in corpora]
        fh.write(
            "key\tpos_detail\tper_million\t"
            + "\t".join(f"count_{n}" for n in names)
            + "\t"
            + "\t".join(f"cd_{n}" for n in names)
            + "\n"
        )
        for key, detail, pm, ns, cds in rows:
            fh.write("\t".join([key, detail, f"{pm:.4f}", *map(str, ns), *map(str, cds)]) + "\n")
    return len(rows)


@dataclass
class FrequencyRow:
    key: str
    pos_detail: str
    per_million: float
    rank: int
    counts: dict[str, int]
    cds: dict[str, int]

    @property
    def zipf(self) -> float:
        return math.log10(max(self.per_million, 1e-6)) + 3


def read_frequency_tsv(path: Path) -> tuple[str, list[FrequencyRow]]:
    header = ""
    rows: list[FrequencyRow] = []
    names: list[str] = []
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as fh:  # type: ignore[operator]
        assert isinstance(fh, io.TextIOBase)
        for line in fh:
            if line.startswith("#"):
                header += line[1:].strip()
                continue
            parts = line.rstrip("\n").split("\t")
            if parts[0] == "key":
                names = [c.removeprefix("count_") for c in parts if c.startswith("count_")]
                continue
            k = len(names)
            rows.append(
                FrequencyRow(
                    key=parts[0],
                    pos_detail=parts[1],
                    per_million=float(parts[2]),
                    rank=len(rows) + 1,
                    counts={n: int(parts[3 + i]) for i, n in enumerate(names)},
                    cds={n: int(parts[3 + k + i]) for i, n in enumerate(names)},
                )
            )
    return header, rows
