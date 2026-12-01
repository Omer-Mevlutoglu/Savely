"""Scores one escalation answer against a case's label.

**Matching.** A wording counts as given when it appears in the answer as whole
words, after both are normalized the same way: Unicode NFKC, case folding,
accents and other combining marks removed, and everything that is not a letter
or digit turned into a space. So "Karakoy" matches "Karaköy", and "restaurant"
matches "seafood restaurant". Letters that are not an accented form of another
letter are kept: the dotless ı stays, so a label that accepts "Kadikoy" for
"Kadıköy" lists both. A label lists every wording it accepts.

**Where each part is looked for** (`answers.py`): the named thing in the name
fields of the answer's mentions (a place's `name`, a movie's `title`), the area
in their area field (a place's `area_hint`), the category in `category`. A name
or area only in the summary does not count: search reads the mention fields.

**A hallucinated name** is a mention with a name when the label says the post
shows none.
"""

import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from app.types.base import MENTIONS_FIELD
from scripts.spikes.video_models.answers import answer_fields
from scripts.spikes.video_models.cases import NONE_LABEL, ExpectedAnswer

_CATEGORY_FIELD: Final = "category"
_WORD_SEPARATOR: Final = " "


@dataclass(frozen=True)
class AnswerScore:
    """How one answer compares with its label.

    Attributes:
        name_correct: An accepted name was given; `None` when the label says none.
        hallucinated_name: A name was given though the label says none; `None`
            when the label names a thing.
        category_correct: The category holds an accepted wording.
        area_correct: An accepted area was given; `None` when the label says none.
    """

    name_correct: bool | None
    hallucinated_name: bool | None
    category_correct: bool
    area_correct: bool | None


def normalize(text: str) -> str:
    """Fold a text for matching: case, accents and punctuation removed, spaces collapsed.

    Args:
        text: Any text.

    Returns:
        Lower-case letters and digits, separated by single spaces.
    """
    folded = unicodedata.normalize("NFKD", unicodedata.normalize("NFKC", text).casefold())
    letters = "".join(
        character if character.isalnum() else _WORD_SEPARATOR
        for character in folded
        if not unicodedata.combining(character)
    )
    return _WORD_SEPARATOR.join(letters.split())


def contains_wording(text: str, wording: str) -> bool:
    """Return whether a wording appears in a text as whole words, both normalized.

    Args:
        text: Where to look.
        wording: What to look for.

    Returns:
        Whether it is there. An empty wording never is.
    """
    target = normalize(wording)
    if not target:
        return False
    return f" {target} " in f" {normalize(text)} "


def score_answer(expected: ExpectedAnswer, document: Mapping[str, object]) -> AnswerScore:
    """Compare a schema-valid answer with the case's label.

    Args:
        expected: The label.
        document: The video model's answer, already checked against the type's schema.

    Returns:
        The score.
    """
    fields = answer_fields(expected.type)
    names = _mention_values(document, fields.name_fields)
    category = document.get(_CATEGORY_FIELD)
    return AnswerScore(
        name_correct=_found(expected.name, names),
        hallucinated_name=(
            any(name.strip() for name in names) if expected.name == NONE_LABEL else None
        ),
        category_correct=isinstance(category, str)
        and any(contains_wording(category, wording) for wording in expected.category),
        area_correct=_found(expected.area, _mention_values(document, fields.area_fields)),
    )


def _found(accepted: str | tuple[str, ...], texts: list[str]) -> bool | None:
    if accepted == NONE_LABEL:
        return None
    return any(contains_wording(text, wording) for text in texts for wording in accepted)


def _mention_values(document: Mapping[str, object], field_names: frozenset[str]) -> list[str]:
    mentions = document.get(MENTIONS_FIELD)
    if not isinstance(mentions, list):
        return []
    return [
        value
        for mention in mentions
        if isinstance(mention, dict)
        for name in sorted(field_names)
        if isinstance(value := mention.get(name), str)
    ]
