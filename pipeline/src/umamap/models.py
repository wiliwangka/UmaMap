"""Pydantic models: the public dataset contract and the internal ingestion format."""

from __future__ import annotations

from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel

from .hours import is_valid_rule

Category = Literal[
    "ramen", "sushi", "yakiniku", "wagyu", "tonkatsu", "gyukatsu", "hamburg_steak", "curry", "udon", "soba", "tempura",
    "unagi", "yakitori", "izakaya", "kaisendon", "gyoza", "chinese", "italian", "western", "matcha", "dessert", "cafe",
    "bakery", "street_food", "other",
]  # fmt: skip
Platform = Literal["youtube", "instagram", "tiktok", "xiaohongshu", "facebook", "threads", "blog", "official", "user"]
Audience = Literal["taiwan", "hongkong", "japan", "international"]
Reservation = Literal["required", "recommended", "accepted", "not_accepted"]
Payment = Literal["cash_only", "cash", "card", "ic", "qr"]


def _http_url(value: str) -> str:
    if not value.startswith(("https://", "http://")) or any(c in value for c in " \"'<>\\\n\r\t"):
        raise ValueError("must be a plain http(s) URL")
    urlsplit(value)  # raises ValueError for a host such as [broken
    return value


def _seed_hours(value: str) -> str:
    if not is_valid_rule(value):
        raise ValueError(f"not a supported opening_hours value: {value}")
    return value


Url = Annotated[str, Field(max_length=2000), AfterValidator(_http_url)]
SeedHours = Annotated[str, AfterValidator(_seed_hours)]
Text = Annotated[str, Field(min_length=1, max_length=300)]


class Model(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel, populate_by_name=True, extra="forbid", str_strip_whitespace=True
    )


# ---------------------------------------------------------------- ingestion


class Dish(Model):
    name_ja: Text | None = None
    name_zh: Text | None = None
    name_en: Text | None = None


class SeedPrice(Model):
    min_jpy: int = Field(gt=0)
    max_jpy: int | None = Field(default=None, gt=0)
    note: Text | None = None


class Candidate(Model):
    """One restaurant named by one source. Every value must be stated by that source."""

    name_ja: Text | None = None
    name_zh: Text | None = None
    name_en: Text | None = None  # for display only
    aliases: list[Text] = Field(default=[], max_length=10)
    branch_ja: Text | None = None
    restaurant_slug: str | None = Field(default=None, pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=60)
    branch_slug: str | None = Field(default=None, pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=60)
    single_branch: bool | None = None
    address: Text | None = None
    category: Category = "other"
    secondary_categories: list[Category] = []
    dishes: list[Dish] = Field(default=[], max_length=20)
    price: SeedPrice | None = None
    opening_hours: SeedHours | None = None
    last_order: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    walk_in: bool | None = None
    reservation: Reservation | None = None
    payment: list[Payment] | None = None
    solo_friendly: bool | None = None
    ticket_machine: bool | None = None
    website: Url | None = None
    reservation_url: Url | None = None
    timestamp_seconds: int | None = Field(default=None, ge=0)
    review_note: Text | None = None

    def names(self) -> list[str]:
        """The names used for matching. name_en is left out: short Latin names are similar too easily."""
        return [n for n in (self.name_ja, self.name_zh, *self.aliases) if n]


class SourceCreator(Model):
    id: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9_-]*$", max_length=80)
    name: Text | None = None  # YouTube names are left out of files and filled through oEmbed
    url: Url | None = None
    audience: Audience | None = None

    @model_validator(mode="after")
    def _identifiable(self):
        if not (self.id or self.name or self.url):
            raise ValueError("a creator needs an id, a name or a URL")
        return self


class SourcePost(Model):
    platform: Platform
    url: Url
    id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$", max_length=80)
    title: Annotated[str, Field(max_length=500)] | None = None
    creator: SourceCreator
    language: Annotated[str, Field(max_length=20)] | None = None
    published_at: Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}")] | None = None
    checked_at: Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}T[\d:]+Z$")] | None = None
    embeddable: bool = False
    candidates: list[Candidate] = []

    @model_validator(mode="after")
    def _creator_is_named(self):
        if self.platform != "youtube" and not self.creator.name:
            raise ValueError("the creator needs a name")
        return self


class SourceCollection(Model):
    collection: Text
    posts: list[SourcePost]


# ---------------------------------------------------------------- public dataset


class Names(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    zh_hant: Text = Field(alias="zh-Hant")
    en: Text
    ja: Text


class Attribution(Model):
    name: str
    url: Url
    license: str


class Area(Model):
    id: str
    names: Names
    lat: float
    lng: float
    zoom: float


class Station(Model):
    id: str
    name_ja: str
    name_en: str | None
    name_zh: str | None
    lat: float
    lng: float


class PublicCreator(Model):
    id: str
    name: str
    platform: Platform
    url: Url | None
    audience: Audience | None


class PublicPost(Model):
    id: str
    platform: Platform
    url: Url
    title: str | None
    creator_id: str
    language: str | None
    published_at: str | None
    checked_at: str
    embeddable: bool


class PublicDish(Model):
    name_ja: str | None
    name_zh: str | None
    name_en: str | None


class Price(Model):
    min_jpy: int
    max_jpy: int | None
    note: str | None
    post_id: str


class OpeningHours(Model):
    osm: str
    source: Literal["osm", "post", "official"]
    checked_at: str


class NearestStation(Model):
    station_id: str
    distance_m: int = Field(ge=0)


class PublicMention(Model):
    post_id: str
    timestamp_seconds: int | None


class Verification(Model):
    status: Literal["two_sources", "human_reviewed"]
    checked_at: str
    osm_url: Url | None


class Reason(Model):
    code: Literal["creators", "platforms", "recent", "verified", "single_source"]
    value: int | None


class Ranking(Model):
    score: float = Field(ge=0, le=1)
    reasons: list[Reason]


class Branch(Model):
    id: str
    restaurant_id: str
    name_ja: Text
    name_zh: str | None
    name_en: str | None
    branch_ja: str | None
    category: Category
    secondary_categories: list[Category]
    address: Text
    lat: float = Field(ge=24, le=46)
    lng: float = Field(ge=122, le=154)
    area_id: str | None
    nearest_station: NearestStation | None
    dishes: list[PublicDish]
    price: Price | None
    opening_hours: OpeningHours | None
    last_order: str | None
    walk_in: bool | None
    reservation: Reservation | None
    payment: list[Payment] | None
    solo_friendly: bool | None
    ticket_machine: bool | None
    website: Url | None
    reservation_url: Url | None
    mentions: list[PublicMention] = Field(min_length=1)
    verification: Verification
    added_at: str
    ranking: Ranking


class Dataset(Model):
    schema_version: Literal[1]
    generated_at: str
    # The oldest of the numbers that ordered the reels, or None if the newest come first. They may be used for 30 days.
    popularity_checked_at: str | None
    attributions: list[Attribution]
    areas: list[Area]
    stations: list[Station]
    creators: list[PublicCreator]
    posts: list[PublicPost]
    branches: list[Branch]
