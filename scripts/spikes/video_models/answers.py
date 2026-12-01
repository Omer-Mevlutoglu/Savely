"""Where a type's escalation answer holds the named thing and the area, read from its declaration.

Never from the type's name: the named thing is the text fields of the type's
mentions that are neither a vocabulary value nor the area (a place's `name`, a
movie's `title`), and the area is the mention field an `AREA` search filter
reads (a place's `area_hint`).
"""

from dataclasses import dataclass
from typing import get_args

from app.types.base import (
    MENTIONS_FIELD,
    EntityExtraction,
    EntityMention,
    FilterKind,
    vocabulary_fields,
)
from app.types.registry import CONTENT_TYPES


@dataclass(frozen=True)
class AnswerFields:
    """The mention fields of a type's answer that the scores read.

    Attributes:
        name_fields: The fields that hold a name or title.
        area_fields: The fields that hold where the thing is; empty when the
            type's answer says nothing about places.
    """

    name_fields: frozenset[str]
    area_fields: frozenset[str]


def answer_fields(type_name: str) -> AnswerFields:
    """Read from a type's declaration where its mentions hold names and areas.

    Args:
        type_name: A registered type whose schema lists mentions.

    Returns:
        The fields.

    Raises:
        UnknownContentTypeError: If the type is not registered.
        ValueError: If the type's schema lists no mentions.
    """
    content_type = CONTENT_TYPES.get(type_name)
    schema = content_type.extraction_schema
    if not issubclass(schema, EntityExtraction):
        raise ValueError(f"type {type_name} lists no mentions")
    area_fields = frozenset(
        search_filter.mention_field
        for search_filter in content_type.search_filters
        if search_filter.kind is FilterKind.AREA and search_filter.mention_field is not None
    )
    name_fields = frozenset(
        name
        for mention in _mention_models(schema)
        for name, field in mention.model_fields.items()
        if name not in area_fields
        and name not in vocabulary_fields(mention)
        and str in (field.annotation, *get_args(field.annotation))
    )
    return AnswerFields(name_fields=name_fields, area_fields=area_fields)


def _mention_models(schema: type[EntityExtraction]) -> tuple[type[EntityMention], ...]:
    annotation = schema.model_fields[MENTIONS_FIELD].annotation
    return tuple(
        mention
        for mention in get_args(annotation)
        if isinstance(mention, type) and issubclass(mention, EntityMention)
    )
