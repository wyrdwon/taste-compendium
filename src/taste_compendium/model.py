"""Board schema: one pydantic model per kind of work, plus journal entries.

Rules decidable from a single record live here. Rules that need the whole
board (unique ids, orphan journal files, ``see`` targets) live in ``board.py``.
"""

from __future__ import annotations

import datetime as dt
import re
from typing import Annotated, Any, ClassVar, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Status = Literal['queued', 'active', 'done', 'dropped']
Tier = Literal['cut-above', 'notable']
NonEmpty = Annotated[str, Field(min_length=1)]

KINDS: tuple[str, ...] = ('film', 'series', 'book', 'album', 'game', 'painting')

ID_RE = re.compile(r'(?:film|series|book|album|game|painting)/[a-z0-9]+(?:-[a-z0-9]+)*-\d{3,4}')
_ISO_DATE = re.compile(r'\d{4}-\d{2}-\d{2}')
_PARTIAL_DATE = re.compile(r'\d{4}(?:-\d{2}(?:-\d{2})?)?')
_LANG = re.compile(r'[a-z]{2}')

# canonical key order for the formatter; a test asserts it covers every model field
KEY_ORDER: list[str] = [
    "kind", "title", "year", "by", "status", "tier", "added", "finished", "sort_title",
    "scope", "to", "parts",
    "language", "seasons", "seasons_done", "ended", "translator", "read_in",
    "release_type", "platforms", "circa", "medium", "held_at", "seen",
    "ids",
]  # fmt: skip


def coerce_date(value: Any) -> Any:
  """YAML 1.2 parses an unquoted 2026-11-15 as a date object; keep it as text."""
  if isinstance(value, dt.datetime):
    return value.date().isoformat()
  if isinstance(value, dt.date):
    return value.isoformat()
  return value


def check_date(value: str, *, partial: bool = False) -> str:
  pattern = _PARTIAL_DATE if partial else _ISO_DATE
  expected = 'YYYY, YYYY-MM or YYYY-MM-DD' if partial else 'YYYY-MM-DD'
  if not pattern.fullmatch(value):
    raise ValueError(f'expected {expected}, got {value!r}')
  year, month, day = (int(p) for p in (value.split('-') + ['1', '1'])[:3])
  try:
    dt.date(year, month, day)
  except ValueError as exc:
    raise ValueError(f'not a real date: {value!r}') from exc
  return value


def check_lang(value: str | None) -> str | None:
  if value is not None and not _LANG.fullmatch(value):
    raise ValueError(f'expected a two-letter iso 639-1 code in lowercase, got {value!r}')
  return value


class BaseWork(BaseModel):
  model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
  ALLOWED_IDS: ClassVar[frozenset[str]] = frozenset({'wikidata'})

  kind: str
  title: str = Field(min_length=1)
  year: int = Field(ge=1, strict=True)
  by: list[NonEmpty] = Field(min_length=1)
  status: Status
  tier: Tier | None = None
  added: str
  finished: str | None = None
  sort_title: str | None = Field(default=None, min_length=1)
  ids: dict[str, NonEmpty] | None = None

  @field_validator('added', 'finished', mode='before')
  @classmethod
  def _coerce(cls, value: Any) -> Any:
    value = coerce_date(value)
    if isinstance(value, int) and not isinstance(value, bool):
      return str(value)  # finished: 2024
    return value

  @field_validator('added')
  @classmethod
  def _check_added(cls, value: str) -> str:
    return check_date(value)

  @field_validator('finished')
  @classmethod
  def _check_finished(cls, value: str | None) -> str | None:
    return None if value is None else check_date(value, partial=True)

  @field_validator('ids')
  @classmethod
  def _check_ids(cls, value: dict[str, str] | None) -> dict[str, str] | None:
    if value is not None:
      unknown = sorted(set(value) - cls.ALLOWED_IDS)
      if unknown:
        allowed = ', '.join(sorted(cls.ALLOWED_IDS))
        raise ValueError(f'unknown external id key(s) {unknown}; allowed: {allowed}')
    return value

  @model_validator(mode='after')
  def _cross_field(self) -> Self:
    if self.status == 'done' and self.tier is None:
      raise ValueError('a done work needs a tier')
    if self.status != 'done' and self.tier is not None:
      raise ValueError(f'tier is only allowed on done works (status is {self.status})')
    if self.finished is not None and int(self.finished[:4]) < self.year:
      raise ValueError(f'finished ({self.finished}) is before year ({self.year})')
    return self


class Collectable(BaseWork):
  """A work that can stand for a whole franchise or run: one entry, many parts."""

  scope: Literal['single', 'collection'] = 'single'
  to: int | None = Field(default=None, strict=True)
  parts: int | None = Field(default=None, strict=True)

  @model_validator(mode='after')
  def _collection(self) -> Self:
    if self.scope == 'collection':
      if self.to is None or self.parts is None:
        raise ValueError("a collection needs 'to' and 'parts'")
      if self.to < self.year:
        raise ValueError(f'to ({self.to}) is before year ({self.year})')
      if self.parts < 2:
        raise ValueError('a collection needs at least 2 parts')
    elif self.to is not None or self.parts is not None:
      raise ValueError("'to' and 'parts' are only allowed when scope is collection")
    return self


class Film(Collectable):
  ALLOWED_IDS: ClassVar[frozenset[str]] = frozenset({'wikidata', 'imdb'})
  kind: Literal['film']
  language: str | None = None

  _lang = field_validator('language')(check_lang)


class Series(BaseWork):
  ALLOWED_IDS: ClassVar[frozenset[str]] = frozenset({'wikidata', 'imdb'})
  kind: Literal['series']
  seasons: Annotated[int, Field(ge=1, strict=True)] | Literal['limited'] | None = None
  seasons_done: int | None = Field(default=None, ge=0, strict=True)
  ended: int | None = Field(default=None, strict=True)  # null means still running

  @model_validator(mode='after')
  def _series_rules(self) -> Self:
    if self.ended is not None and self.ended < self.year:
      raise ValueError(f'ended ({self.ended}) is before year ({self.year})')
    if self.seasons_done is not None and self.seasons is not None:
      limit = 1 if self.seasons == 'limited' else self.seasons
      if self.seasons_done > limit:
        raise ValueError(f'seasons_done ({self.seasons_done}) exceeds seasons ({limit})')
    return self


class Book(Collectable):
  ALLOWED_IDS: ClassVar[frozenset[str]] = frozenset({'wikidata', 'isbn'})
  kind: Literal['book']
  translator: list[NonEmpty] | None = Field(default=None, min_length=1)
  read_in: str | None = None

  _lang = field_validator('read_in')(check_lang)


class Album(BaseWork):
  ALLOWED_IDS: ClassVar[frozenset[str]] = frozenset({'wikidata', 'musicbrainz'})
  kind: Literal['album']
  release_type: Literal['album', 'ep', 'compilation', 'live'] | None = None


class Game(Collectable):
  kind: Literal['game']
  platforms: list[NonEmpty] | None = Field(default=None, min_length=1)


class Painting(BaseWork):
  kind: Literal['painting']
  circa: bool | None = None
  medium: str | None = Field(default=None, min_length=1)
  held_at: str | None = Field(default=None, min_length=1)
  seen: Literal['in-person', 'reproduction'] | None = None


WorkModel = Film | Series | Book | Album | Game | Painting
Work = Annotated[WorkModel, Field(discriminator='kind')]


class Entry(BaseModel):
  """One journal entry: the user's own words, about a work or a part of it."""

  model_config = ConfigDict(extra='forbid')

  date: str
  body: str
  at: str | None = Field(default=None, min_length=1)
  label: str | None = Field(default=None, min_length=1)
  see: list[NonEmpty] = Field(default_factory=list)

  @field_validator('date', mode='before')
  @classmethod
  def _coerce(cls, value: Any) -> Any:
    return coerce_date(value)

  @field_validator('date')
  @classmethod
  def _check_date(cls, value: str) -> str:
    return check_date(value)

  @field_validator('body')
  @classmethod
  def _check_body(cls, value: str) -> str:
    if not value.strip():
      raise ValueError('body is empty')
    return value

  @field_validator('see')
  @classmethod
  def _check_see(cls, value: list[str]) -> list[str]:
    if len(set(value)) != len(value):
      raise ValueError('see lists the same work twice')
    return value


class BoardFile(BaseModel):
  model_config = ConfigDict(extra='forbid', populate_by_name=True)

  schema_version: Literal[1] = Field(alias='schema')
  notes: dict[str, Work]

  @model_validator(mode='after')
  def _ids(self) -> Self:
    problems: list[str] = []
    for key, work in self.notes.items():
      if not ID_RE.fullmatch(key):
        problems.append(f'{key}: id must look like <kind>/<slug>-<year>')
      elif key.split('/', 1)[0] != work.kind:
        problems.append(f'{key}: id prefix does not match kind {work.kind!r}')
    if problems:
      raise ValueError('; '.join(problems))
    return self


# --- components (the `at` locator of a journal entry) -------------------------------------

_SERIES_AT = re.compile(r'S(\d+)(?:E(\d+))?')
_BOOK_AT = re.compile(r'(ch|pt|p)(\d+)')
_PART_AT = re.compile(r'pt(\d+)')
_TRACK_AT = re.compile(r'tr(\d+)')
_FILM_AT = re.compile(r't(?:(\d+):([0-5]\d):([0-5]\d)|(\d{1,3}):([0-5]\d))')


def at_position(work: WorkModel, at: str) -> tuple[int, int]:
  """Validate ``at`` against the work's kind and return a sortable position.

  Raises ValueError with a human-readable message when ``at`` is not valid.
  """
  if isinstance(work, Collectable) and work.scope == 'collection':
    m = _PART_AT.fullmatch(at)
    if not m:
      raise ValueError(f'at {at!r}: a collection takes pt<n>, n being the part index')
    n = int(m.group(1))
    if work.parts is not None and not 1 <= n <= work.parts:
      raise ValueError(f'at {at!r}: the collection has {work.parts} parts')
    return (0, n)
  if isinstance(work, Film):
    m = _FILM_AT.fullmatch(at)
    if not m:
      raise ValueError(f'at {at!r}: a film takes t[H:]MM:SS, for example t1:12:30')
    h, mi, s, mi2, s2 = m.groups()
    if h is not None:
      return (0, int(h) * 3600 + int(mi) * 60 + int(s))
    return (0, int(mi2) * 60 + int(s2))
  if isinstance(work, Series):
    m = _SERIES_AT.fullmatch(at)
    if not m:
      raise ValueError(f'at {at!r}: a series takes S<n> or S<n>E<m>')
    season = int(m.group(1))
    episode = int(m.group(2)) if m.group(2) is not None else 0
    if m.group(2) is not None and episode < 1:
      raise ValueError(f'at {at!r}: episodes start at 1')
    limit = 1 if work.seasons == 'limited' else work.seasons
    if limit is not None and season > limit:
      raise ValueError(f'at {at!r}: the series has {limit} season(s)')
    return (season, episode)
  if isinstance(work, Book):
    m = _BOOK_AT.fullmatch(at)
    if not m:
      raise ValueError(f'at {at!r}: a book takes ch<n>, pt<n> or p<n>')
    return ({'pt': 0, 'ch': 1, 'p': 2}[m.group(1)], int(m.group(2)))
  if isinstance(work, Album):
    m = _TRACK_AT.fullmatch(at)
    if not m or int(m.group(1)) < 1:
      raise ValueError(f'at {at!r}: an album takes tr<n>, tracks starting at 1')
    return (0, int(m.group(1)))
  raise ValueError(f'at {at!r}: a {work.kind} has no component numbering; use label instead')


def entry_problems(
  work_id: str, work: WorkModel, entry: Entry, all_ids: set[str] | frozenset[str]
) -> list[str]:
  """Checks that need the work (and the set of known ids) beyond the entry itself."""
  problems: list[str] = []
  if entry.at is not None:
    try:
      at_position(work, entry.at)
    except ValueError as exc:
      problems.append(str(exc))
  for ref in entry.see:
    if ref == work_id:
      problems.append('see: an entry cannot point at its own work')
    elif ref not in all_ids:
      problems.append(f'see: unknown work {ref!r}')
  return problems


def sort_key(work_id: str, work: WorkModel) -> tuple[str, int, str]:
  """Casefolded title without a leading article, then year, then id."""
  title = (work.sort_title or work.title).casefold().strip()
  for article in ('the ', 'a ', 'an '):
    if title.startswith(article):
      title = title[len(article) :]
      break
  return (title, work.year, work_id)
