"""JMdict parsing (EDRDG, CC BY-SA 4.0: https://www.edrdg.org/edrdg/licence.html)."""

from __future__ import annotations

import gzip
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from lxml import etree

_COMMON_PRI = {"news1", "ichi1", "spec1", "spec2", "gai1"}


@dataclass
class Sense:
    pos: list[str]
    glosses: list[str]
    misc: list[str] = field(default_factory=list)
    fields: list[str] = field(default_factory=list)
    stagk: list[str] = field(default_factory=list)
    stagr: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        d: dict = {"pos": self.pos, "gloss": self.glosses}
        if self.misc:
            d["misc"] = self.misc
        if self.fields:
            d["field"] = self.fields
        return d


@dataclass
class Entry:
    id: int
    kanji: list[str]
    readings: list[str]
    reading_restr: dict[str, list[str]]  # reading -> kanji forms it is restricted to
    senses: list[Sense]
    common: bool

    def gloss_summary(self, max_senses: int = 3, max_glosses: int = 3) -> str:
        parts = []
        for s in self.senses[:max_senses]:
            parts.append(", ".join(s.glosses[:max_glosses]))
        return "; ".join(parts)

    @property
    def usually_kana(self) -> bool:
        return bool(self.senses) and any("usually written using kana" in m for m in self.senses[0].misc)


def iter_entries(path: Path) -> Iterator[Entry]:
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rb") as fh:  # type: ignore[operator]
        ctx = etree.iterparse(fh, events=("end",), tag="entry", resolve_entities=True, huge_tree=True)
        for _, el in ctx:
            kanji, readings, restr, common = [], [], {}, False
            for k in el.findall("k_ele"):
                kanji.append(k.findtext("keb"))
                if any(p.text in _COMMON_PRI for p in k.findall("ke_pri")):
                    common = True
            for r in el.findall("r_ele"):
                reb = r.findtext("reb")
                readings.append(reb)
                rs = [x.text for x in r.findall("re_restr")]
                if rs:
                    restr[reb] = rs
                if any(p.text in _COMMON_PRI for p in r.findall("re_pri")):
                    common = True
            senses: list[Sense] = []
            last_pos: list[str] = []
            for s in el.findall("sense"):
                pos = [p.text for p in s.findall("pos")] or last_pos
                last_pos = pos
                glosses = [
                    g.text
                    for g in s.findall("gloss")
                    if g.text and g.get("{http://www.w3.org/XML/1998/namespace}lang", "eng") == "eng"
                ]
                if not glosses:
                    continue
                senses.append(
                    Sense(
                        pos=pos,
                        glosses=glosses,
                        misc=[m.text for m in s.findall("misc")],
                        fields=[f.text for f in s.findall("field")],
                        stagk=[x.text for x in s.findall("stagk")],
                        stagr=[x.text for x in s.findall("stagr")],
                    )
                )
            yield Entry(
                id=int(el.findtext("ent_seq")),
                kanji=kanji,
                readings=readings,
                reading_restr=restr,
                senses=senses,
                common=common,
            )
            el.clear()
            while el.getprevious() is not None:
                del el.getparent()[0]
