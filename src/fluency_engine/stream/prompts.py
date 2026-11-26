"""Prompts and JSON schemas for Edge Stream generation, revision and critique.

System prompts are stable strings (cacheable); everything learner- or episode-
specific goes in the user prompt.
"""

from __future__ import annotations

import json

GENRES = {
    "explainer": (
        "An explanatory article (解説記事) in です・ます style, like a well-written blog post or NHK "
        "解説: one idea developed step by step with a concrete example and a short conclusion. "
        "Narration only (speaker is an empty string)."
    ),
    "fiction": (
        "A short story scene (短編小説の一場面) narrated in plain past tense (だ・である調), with some "
        "dialogue lines in 「」 kept inside the narration lines. A concrete setting, a small turn or "
        "realisation at the end. Narration only (speaker is an empty string)."
    ),
    "dialogue": (
        "A natural conversation between two people, like a podcast segment or drama scene. Politeness "
        "level fits their relationship and stays consistent. Spoken forms (〜てる, 〜ちゃう, んだ, etc.) "
        "where natural; occasional fillers (まあ, えっと) but not overused. Each line is one utterance "
        "and names its speaker; define both speakers."
    ),
    "news": (
        "A broadcast news story in NHK style (です・ます, factual, neutral), about a fictional but "
        "plausible event, with who/what/when/where/why and one quoted comment. Narration only "
        "(speaker is an empty string). Do not present it as real news about real people."
    ),
}

GENERATE_SYSTEM = """\
You write Japanese listening and reading material for one specific adult learner whose native \
language is English. Your text will be measured word by word against a model of what the learner \
knows, so the vocabulary budget matters more than anything else.

Rules:
1. Natural, idiomatic Japanese that a careful native editor would accept. No romaji, no English, \
no furigana or readings in parentheses in the Japanese text.
2. Vocabulary budget: apart from the target words, use only words the learner surely knows (the \
prompt gives a frequency rank). When an idea needs a rarer word, say it with common words instead. \
Prefer everyday wago and common kango over literary or technical vocabulary. Proper nouns are fine.
3. Target words: choose the requested number from the candidate list, picking ones that fit the \
topic naturally. Use each chosen target at least twice, in different sentences and ideally in \
different forms, with enough context that its meaning can be inferred.
4. One sentence per line for narration; one utterance per line for dialogue.
5. Write a short Japanese definition for each target in very easy Japanese (learner's-dictionary \
style), and an English gloss of the sense used.
6. Write three multiple-choice comprehension questions in easy Japanese with four options each; \
`answer` is the 0-based index of the correct option. Questions test understanding of the content, \
not vocabulary trivia.
7. translation_en is a faithful English translation of each line, for optional display."""

EPISODE_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "topic": {"type": "string"},
        "speakers": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"name": {"type": "string"}, "description": {"type": "string"}},
                "required": ["name", "description"],
                "additionalProperties": False,
            },
        },
        "lines": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "speaker": {"type": "string"},
                    "text": {"type": "string"},
                    "translation_en": {"type": "string"},
                },
                "required": ["speaker", "text", "translation_en"],
                "additionalProperties": False,
            },
        },
        "targets_used": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "word": {"type": "string"},
                    "definition_ja": {"type": "string"},
                    "definition_en": {"type": "string"},
                },
                "required": ["word", "definition_ja", "definition_en"],
                "additionalProperties": False,
            },
        },
        "questions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "question": {"type": "string"},
                    "options": {"type": "array", "items": {"type": "string"}},
                    "answer": {"type": "integer"},
                },
                "required": ["question", "options", "answer"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["title", "topic", "speakers", "lines", "targets_used", "questions"],
    "additionalProperties": False,
}


def generate_prompt(*, genre: str, topic_hint: str, chars: int, n_targets: int, safe_rank: int,
                    candidates: list, remeet: list, avoid_titles: list[str], level_desc: str) -> str:
    cand_lines = "\n".join(c.line() for c in candidates)
    remeet_lines = "\n".join(c.line() for c in remeet) or "(none)"
    avoid = "\n".join(f"- {t}" for t in avoid_titles) or "(none)"
    return f"""\
Learner: {level_desc}. They reliably know roughly the {safe_rank:,} most frequent Japanese words.

Genre: {genre}
{GENRES[genre]}

Topic: {topic_hint}
Length: about {chars} Japanese characters in total.

Choose {n_targets} target words from these candidates (most useful first):
{cand_lines}

Also weave in each of these recently introduced words once or twice if it fits naturally:
{remeet_lines}

Avoid repeating these recent titles/topics:
{avoid}

List the chosen targets (dictionary form, exactly as written in the candidate list) in targets_used. \
Include re-meet words in targets_used only if you used them."""


REVISE_SYSTEM = GENERATE_SYSTEM + """

You are now revising your own draft. Keep the story or argument, the genre, the targets and the \
JSON structure; make only the requested changes and keep everything else as it was."""


def revise_prompt(draft: dict, *, problem_words: list[dict], target_problems: list[str],
                  editor_fixes: list[dict] | None = None, safe_rank: int, n_targets: int = 8,
                  keep_editor_fixes: bool = False) -> str:
    parts = [f"Here is the current draft as JSON:\n{json.dumps(draft, ensure_ascii=False)}\n"]
    if problem_words:
        words = "\n".join(
            f"- {w['surface']}（dictionary form {w['lemma']}, used {w['count']}×, "
            f"learner knows it with probability ≈{w['p']:.0%}）" for w in problem_words
        )
        parts.append(
            "The text is above the learner's vocabulary budget. These non-target words cost the most; "
            f"replace them with natural, common words (within the ~{safe_rank:,} most frequent) or "
            "rephrase so they are not needed. Do not replace a natural word with an awkward paraphrase: "
            "if a word is essential to the topic and has no natural common substitute, keep it and add it "
            f"to targets_used instead (at most 2 such additions, total targets at most {n_targets + 2}); it "
            f"must then appear at least twice and get a definition.\n{words}\n"
        )
    if keep_editor_fixes:
        parts.append("A native editor already corrected this draft; keep their corrections and keep the "
                     "Japanese natural while reducing the vocabulary load.\n")
    if target_problems:
        parts.append("Fix these target-word problems:\n" + "\n".join(f"- {p}" for p in target_problems) + "\n")
    if editor_fixes:
        fixes = "\n".join(
            f"- line {f['line']}: 「{f['quote']}」 — {f['problem']} → suggested: {f['fix']}" for f in editor_fixes
        )
        parts.append(f"A native editor flagged these problems. Apply the fixes (or better ones):\n{fixes}\n")
    parts.append("Return the full revised episode in the same JSON structure. Update translations, "
                 "definitions and questions if the text changed.")
    return "\n".join(parts)


CRITIQUE_SYSTEM = """\
You are a meticulous native Japanese editor reviewing learning material that was generated by a \
language model. Learners will absorb whatever you let through, so flag anything a native speaker \
would find unnatural: wrong or odd particles, unnatural collocations, register or politeness \
mixing, unidiomatic word choices, translationese, factual nonsense, logic errors, and \
comprehension questions whose answer is wrong or ambiguous. Do not flag stylistic preferences \
that a native writer could reasonably choose. Severity: 1 = minor/stylistic, 2 = noticeably \
unnatural, 3 = wrong (would teach an error) or misleading."""

CRITIQUE_SCHEMA = {
    "type": "object",
    "properties": {
        "issues": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "line": {"type": "integer"},
                    "quote": {"type": "string"},
                    "problem": {"type": "string"},
                    "fix": {"type": "string"},
                    "severity": {"type": "integer"},
                },
                "required": ["line", "quote", "problem", "fix", "severity"],
                "additionalProperties": False,
            },
        },
        "naturalness": {"type": "integer"},
        "register_consistency": {"type": "integer"},
        "questions_valid": {"type": "boolean"},
        "verdict": {"type": "string", "enum": ["accept", "revise", "reject"]},
        "summary": {"type": "string"},
    },
    "required": ["issues", "naturalness", "register_consistency", "questions_valid", "verdict", "summary"],
    "additionalProperties": False,
}


def critique_prompt(episode: dict, genre: str) -> str:
    numbered = "\n".join(
        f"{i}. {(ln['speaker'] + '：') if ln['speaker'] else ''}{ln['text']}" for i, ln in enumerate(episode["lines"])
    )
    qs = "\n".join(
        f"Q{i + 1}. {q['question']} options={q['options']} answer_index={q['answer']}"
        for i, q in enumerate(episode["questions"])
    )
    defs = "\n".join(f"- {t['word']}: {t['definition_ja']}" for t in episode["targets_used"])
    return f"""\
Genre: {genre} — {GENRES[genre]}

Title: {episode['title']}

Lines (0-based numbers):
{numbered}

Target word definitions (should be correct and in easy Japanese):
{defs}

Comprehension questions:
{qs}

Rate naturalness and register consistency from 1 (bad) to 5 (native quality). Verdict: "accept" \
if there are no severity-3 issues and at most minor ones; "revise" if fixes are needed; "reject" \
only if the piece is fundamentally broken."""
