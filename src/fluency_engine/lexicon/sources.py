"""Download locations for source data. All are free for personal use; see docs/DATA.md."""

from __future__ import annotations

import shutil
import urllib.request
from importlib import resources
from pathlib import Path

SOURCES = {
    # EDRDG JMdict (English glosses), CC BY-SA 4.0
    "jmdict": ("http://ftp.edrdg.org/pub/Nihongo/JMdict_e.gz", "JMdict_e.gz"),
}

# JLPT vocabulary lists (Jonathan Waller's lists, CC BY, via the MIT-licensed
# open-anki-jlpt-decks project). Used as a curriculum prior: learners know textbook
# words (来月, 何枚) far better than their corpus frequency suggests.
JLPT = {
    level: (f"https://raw.githubusercontent.com/jamsinclair/open-anki-jlpt-decks/main/src/n{level}.csv",
            f"jlpt_n{level}.csv")
    for level in (5, 4, 3, 2, 1)
}

# Only needed to rebuild the committed frequency list (`fe data build-frequency`).
CORPORA = {
    "subs": ("https://object.pouta.csc.fi/OPUS-OpenSubtitles/v2018/mono/ja.txt.gz", "opensubtitles_ja.txt.gz"),
    "web": ("https://huggingface.co/api/datasets/range3/cc100-ja/parquet/default/train/0.parquet", "cc100_ja_0.parquet"),
    "wiki": ("https://huggingface.co/api/datasets/wikimedia/wikipedia/parquet/20231101.ja/train/0.parquet", "wikipedia_ja_0.parquet"),
}


def resource_path(name: str) -> Path:
    return Path(str(resources.files("fluency_engine.resources") / name))


def download(url: str, dest: Path, progress=print) -> Path:
    if dest.exists() and dest.stat().st_size > 0:
        progress(f"  have {dest.name}")
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    progress(f"  downloading {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "fluency-engine/0.1"})
    with urllib.request.urlopen(req, timeout=60) as r, tmp.open("wb") as fh:
        shutil.copyfileobj(r, fh, length=1 << 20)
    tmp.replace(dest)
    return dest
