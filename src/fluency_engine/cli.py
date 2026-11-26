"""`fe` command-line interface."""

from __future__ import annotations

import json
import sys
import warnings
from pathlib import Path

import typer

warnings.filterwarnings("ignore", category=DeprecationWarning, module="sudachipy")

app = typer.Typer(no_args_is_help=True, add_completion=False, help="Fluency Engine")
data_app = typer.Typer(no_args_is_help=True, help="Build and inspect source data")
import_app = typer.Typer(no_args_is_help=True, help="Import learning history")
gen_app = typer.Typer(no_args_is_help=True, help="Generate content with the LLM")
tts_app = typer.Typer(no_args_is_help=True, help="Text-to-speech utilities")
app.add_typer(data_app, name="data")
app.add_typer(import_app, name="import")
app.add_typer(gen_app, name="generate")
app.add_typer(tts_app, name="tts")


def _cfg():
    from .config import load_config

    cfg = load_config()
    cfg.ensure_dirs()
    return cfg


def _app():
    from .services import build_app

    return build_app(_cfg())


# ---- data ------------------------------------------------------------------------------------


@data_app.command("fetch")
def data_fetch(corpora: bool = typer.Option(False, help="Also fetch the ~2.8 GB of corpora needed "
                                            "only to rebuild the frequency list")):
    """Download JMdict (and optionally the frequency corpora)."""
    from .lexicon.sources import CORPORA, JLPT, SOURCES, download

    cfg = _cfg()
    for _name, (url, fname) in SOURCES.items():
        download(url, cfg.sources_dir / fname)
    for _level, (url, fname) in JLPT.items():
        download(url, cfg.sources_dir / fname)
    if corpora:
        for _name, (url, fname) in CORPORA.items():
            download(url, cfg.sources_dir / fname)


@data_app.command("build")
def data_build():
    """Build lexicon.sqlite from JMdict + the bundled frequency list and pseudo-words."""
    from .lexicon.build import build_lexicon
    from .lexicon.sources import JLPT, SOURCES, resource_path

    cfg = _cfg()
    jm = cfg.sources_dir / SOURCES["jmdict"][1]
    if not jm.exists():
        typer.echo("JMdict missing; run `fe data fetch` first", err=True)
        raise typer.Exit(1)
    jlpt = {lvl: cfg.sources_dir / fname for lvl, (_u, fname) in JLPT.items()}
    res = build_lexicon(cfg.lexicon_path, jm, resource_path("ja_lemma_freq.tsv.gz"),
                        resource_path("ja_pseudowords.tsv.gz"), jlpt_files=jlpt)
    typer.echo(json.dumps(res))


@data_app.command("build-frequency")
def data_build_frequency(
    out_dir: Path = typer.Option(Path("src/fluency_engine/resources"), help="Where to write the TSVs"),
    workers: int = 4,
    web_chars: int = 30_000_000,
    wiki_chars: int = 30_000_000,
    pseudowords: int = 1000,
):
    """Rebuild the lemma frequency list and pseudo-words from the corpora (slow; ~3 min on 4 cores)."""
    import gzip
    import time

    from .lexicon.frequency import (
        Corpus,
        count_documents,
        line_parquet_documents,
        parquet_documents,
        read_frequency_tsv,
        subtitle_documents,
        write_frequency_tsv,
    )
    from .lexicon.jmdict import iter_entries
    from .lexicon.pseudowords import generate_pseudowords
    from .lexicon.sources import CORPORA, SOURCES
    from .nlp.tokenizer import get_tokenizer

    cfg = _cfg()
    src = cfg.sources_dir
    t0 = time.time()

    def prog(c):
        typer.echo(f"  {time.time() - t0:.0f}s docs={c.n_docs} tokens={c.total / 1e6:.2f}M")

    plan = [
        ("subs", 0.45, subtitle_documents(src / CORPORA["subs"][1]), 50),
        ("web", 0.35, line_parquet_documents(src / CORPORA["web"][1], max_chars=web_chars), 100),
        ("wiki", 0.20, parquet_documents(src / CORPORA["wiki"][1], max_chars=wiki_chars), 100),
    ]
    corpora = []
    for name, weight, docs, bs in plan:
        typer.echo(f"counting {name}…")
        corpora.append(Corpus(name, weight, count_documents(docs, workers=workers, batch_size=bs, progress=prog)))
    out_dir.mkdir(parents=True, exist_ok=True)
    n = write_frequency_tsv(corpora, out_dir / "ja_lemma_freq.tsv.gz")
    typer.echo(f"{n} lemmas")
    bigrams = set().union(*(c.counts.bigrams for c in corpora))
    _hdr, rows = read_frequency_tsv(out_dir / "ja_lemma_freq.tsv.gz")
    forms = [k for e in iter_entries(src / SOURCES["jmdict"][1]) for k in e.kanji]
    tok = get_tokenizer()
    pw = generate_pseudowords(rows, bigrams, forms, tok.lookup, n=pseudowords)
    with gzip.open(out_dir / "ja_pseudowords.tsv.gz", "wt", encoding="utf-8") as fh:
        fh.write("# two-kanji non-words: never observed as a bigram in the frequency corpora, "
                 "not inside any JMdict headword, not a Sudachi entry\n")
        for form, level in pw:
            fh.write(f"{form}\t{level}\n")
    typer.echo(f"{len(pw)} pseudo-words; done in {time.time() - t0:.0f}s")


@data_app.command("lookup")
def data_lookup(word: str):
    """Show how a word is tokenized, keyed, ranked and glossed."""
    a = _app()
    for t in a.tokenizer.tokenize(word):
        info = a.lexicon.get(t.key)
        typer.echo(f"{t.surface}\t{t.key}\trank={info.rank}\tp={a.model.token_p(t):.2f}\t{info.gloss_en}")


# ---- import ----------------------------------------------------------------------------------


@import_app.command("anki")
def import_anki(
    path: Path,
    dry_run: bool = typer.Option(False, help="Only show detected field mappings and samples"),
    migrate: bool = typer.Option(False, help="Make imported cards active Echo cards (stop using Anki for them)"),
    map: list[str] = typer.Option([], help='Override mapping: "Note Type:word=Expression,sentence=Sentence"'),
):
    """Import an Anki .apkg/.colpkg (exported *with scheduling information*)."""
    from .importers.anki import import_apkg, parse_map_overrides

    a = _app()
    s = import_apkg(path, a.model, a.tokenizer, migrate=migrate, overrides=parse_map_overrides(map),
                    dry_run=dry_run, desired_retention=a.cfg.learner.desired_retention)
    typer.echo(json.dumps(s.to_dict(), ensure_ascii=False, indent=2))


# ---- learner ---------------------------------------------------------------------------------


@app.command()
def status():
    """Ability estimate, vocabulary size, cards due, content queue."""
    from .echo.scheduler import queue_counts

    a = _app()
    out = {
        "ability": a.model.ability.__dict__,
        "vocabulary": a.model.vocabulary_interval(),
        "echo": queue_counts(a),
        "episodes_ready": a.conn.execute("SELECT COUNT(*) FROM content WHERE status='ready'").fetchone()[0],
    }
    typer.echo(json.dumps(out, ensure_ascii=False, indent=2))


@app.command()
def placement(level: str = typer.Option("n3", help="Self-reported level: none, beginner, n4, n3, n2, n1, native_media")):
    """Run the adaptive vocabulary test in the terminal (the web app has the same test)."""
    from .placement.cat import PlacementTest

    a = _app()
    test = PlacementTest(a.lexicon, a.model)
    st = test.start(level)
    typer.echo("Answer y if you know the word well enough to say what it means, n otherwise.\n")
    while st.pending:
        item = st.pending
        if item["type"] == "yesno":
            ans = typer.prompt(f"  {item['display']}  [y/n]").strip().lower()
            st = test.answer(st, "yes" if ans.startswith("y") else "no")
        else:
            typer.echo(f"  What does {item['display']} mean?")
            for i, o in enumerate(item["options"]):
                typer.echo(f"    {i + 1}. {o}")
            ans = typer.prompt("  choice", type=int)
            st = test.answer(st, ans - 1)
    res = test.commit(st)
    typer.echo(json.dumps(res, ensure_ascii=False, indent=2))


@app.command()
def coverage(text: str = typer.Argument(None), file: Path = typer.Option(None)):
    """Your expected coverage of a text and the words you probably don't know."""
    a = _app()
    body = file.read_text(encoding="utf-8") if file else (text or sys.stdin.read())
    cov = a.model.coverage(a.tokenizer.tokenize(body))
    typer.echo(f"coverage {cov['coverage']:.1%} over {cov['tokens']} tokens")
    for u in cov["unknown"][:40]:
        info = a.lexicon.get(u["key"])
        typer.echo(f"  {u['lemma']}\t×{u['count']}\tp={u['p']:.2f}\trank={info.rank}\t{(info.gloss_en or '')[:60]}")


# ---- generation ---------------------------------------------------------------------------------


@gen_app.command("episode")
def gen_episode(genre: str = typer.Option(None), topic: str = typer.Option(None), n: int = 1,
                audio: bool = typer.Option(True, help="Synthesize audio with the configured TTS")):
    """Generate Edge Stream episode(s) at your coverage frontier."""
    from .stream.generate import generate_episode

    a = _app()
    for _ in range(n):
        ep = generate_episode(a, genre=genre, topic=topic, progress=typer.echo, audio=audio)
        typer.echo(json.dumps({"id": ep["id"], "title": ep["title"], "coverage": ep["coverage"],
                               "targets": [t["lemma"] for t in ep["targets"]]}, ensure_ascii=False))


@gen_app.command("echo")
def gen_echo(days: int = 3, limit: int = 60):
    """Generate fresh review contexts for cards due in the next N days."""
    from .echo.contexts import generate_contexts

    a = _app()
    res = generate_contexts(a, days=days, limit=limit, progress=typer.echo)
    typer.echo(json.dumps(res, ensure_ascii=False))


@app.command()
def nightly(episodes: int = 3, echo_days: int = 3):
    """Overnight batch: top up the episode queue and Echo contexts (run from a systemd timer)."""
    from .echo.contexts import generate_contexts
    from .stream.generate import generate_episode

    a = _app()
    ready = a.conn.execute("SELECT COUNT(*) FROM content WHERE status='ready'").fetchone()[0]
    for _ in range(max(0, episodes - ready)):
        try:
            generate_episode(a, progress=typer.echo)
        except Exception as e:  # keep going; one failed episode shouldn't stop the batch
            typer.echo(f"episode failed: {e}", err=True)
    typer.echo(json.dumps(generate_contexts(a, days=echo_days, progress=typer.echo)))


# ---- tts ---------------------------------------------------------------------------------------


@tts_app.command("speakers")
def tts_speakers():
    """List VOICEVOX speakers and style ids."""
    a = _app()
    for s in a.tts.speakers():
        typer.echo(f"{s['name']}: " + ", ".join(f"{st['name']}={st['id']}" for st in s["styles"]))


# ---- server ------------------------------------------------------------------------------------


@app.command()
def serve(host: str = typer.Option(None), port: int = typer.Option(None), reload: bool = False):
    """Run the API + web app."""
    import uvicorn

    cfg = _cfg()
    uvicorn.run("fluency_engine.api.app:create_app", factory=True, host=host or cfg.server.host,
                port=port or cfg.server.port, reload=reload)


if __name__ == "__main__":
    app()
