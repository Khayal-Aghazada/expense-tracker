from typing import Annotated, Literal

from pydantic import AfterValidator, Field, StringConstraints, TypeAdapter, model_validator

from app.schemas.base import ORMModel, StrictModel

MAX_TAG_LENGTH = 30
MAX_TAGS_PER_TRANSACTION = 10
MAX_TAGS_PER_USER = 200
MAX_FILTER_LENGTH = 400
TAG_SEPARATOR = ","


def tag_key(name: str) -> str:
    return name.casefold()


def _unique(names: list[str]) -> list[str]:
    first: dict[str, str] = {}
    for name in names:
        first.setdefault(tag_key(name), name)
    return list(first.values())


TagName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_TAG_LENGTH, pattern=r"^[\w \-]+$")]
TagNames = Annotated[list[TagName], AfterValidator(_unique), Field(max_length=MAX_TAGS_PER_TRANSACTION)]
TagMode = Literal["any", "all"]

_NAMES = TypeAdapter(TagNames)


class TagFilter(StrictModel):
    tags: Annotated[str, StringConstraints(max_length=MAX_FILTER_LENGTH)] | None = None
    tag_mode: TagMode = "any"

    @model_validator(mode="after")
    def _valid_tags(self):
        _NAMES.validate_python(self.tag_names)
        return self

    @property
    def tag_names(self) -> list[str]:
        return [part.strip() for part in (self.tags or "").split(TAG_SEPARATOR) if part.strip()]

    @property
    def tag_keys(self) -> frozenset[str]:
        return frozenset(tag_key(name) for name in self.tag_names)


class TagRename(StrictModel):
    name: TagName


class TagMerge(StrictModel):
    target_id: int


class TagOut(ORMModel):
    id: int
    name: str
    usage_count: int
