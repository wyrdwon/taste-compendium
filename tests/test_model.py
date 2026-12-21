from typing import Any

import pytest
from pydantic import TypeAdapter, ValidationError

from taste_compendium.model import (
  KEY_ORDER,
  Album,
  Book,
  Entry,
  Film,
  Game,
  Painting,
  Series,
  Work,
  at_position,
  sort_key,
)

CORE: dict[str, Any] = {
  'title': 'T',
  'year': 2000,
  'by': ['A'],
  'status': 'queued',
  'added': '2026-11-15',
}
adapter: TypeAdapter[Any] = TypeAdapter(Work)


def make(kind: str, **extra: Any) -> Any:
  return adapter.validate_python({'kind': kind, **CORE, **extra})


@pytest.mark.parametrize('kind', ['film', 'series', 'book', 'album', 'game', 'painting'])
def test_minimal_record_per_kind(kind: str) -> None:
  assert make(kind).kind == kind


@pytest.mark.parametrize(
  ('kind', 'extra', 'message'),
  [
    ('film', {'status': 'queued', 'tier': 'notable'}, 'only allowed on done'),
    ('film', {'status': 'done'}, 'needs a tier'),
    ('film', {'status': 'done', 'tier': 'best'}, 'tier'),
    ('film', {'colour': True}, 'Extra inputs'),
    ('film', {'language': 'KO'}, 'two-letter'),
    ('film', {'language': 'no_'}, 'two-letter'),
    ('film', {'finished': '1999'}, 'before year'),
    ('film', {'finished': '2024-13'}, 'not a real date'),
    ('film', {'added': '15.11.2026'}, 'YYYY-MM-DD'),
    ('film', {'added': '2026-02-30'}, 'not a real date'),
    ('film', {'year': 0}, 'greater than or equal'),
    ('film', {'year': '2000'}, 'valid integer'),
    ('film', {'by': []}, 'at least 1'),
    ('film', {'by': ['']}, 'at least 1'),
    ('film', {'scope': 'collection'}, "needs 'to' and 'parts'"),
    ('film', {'scope': 'collection', 'to': 1999, 'parts': 2}, 'before year'),
    ('film', {'scope': 'collection', 'to': 2005, 'parts': 1}, 'at least 2 parts'),
    ('film', {'to': 2005}, 'only allowed when scope is collection'),
    ('film', {'ids': {'isbn': 'x'}}, 'unknown external id'),
    ('series', {'scope': 'collection', 'to': 2005, 'parts': 2}, 'Extra inputs'),
    ('series', {'ended': 1999}, 'before year'),
    ('series', {'seasons': 2, 'seasons_done': 3}, 'exceeds seasons'),
    ('series', {'seasons': 'limited', 'seasons_done': 2}, 'exceeds seasons'),
    ('series', {'seasons': 'ongoing'}, 'seasons'),
    ('book', {'translator': []}, 'at least 1'),
    ('album', {'release_type': 'single'}, 'release_type'),
    ('game', {'platforms': []}, 'at least 1'),
    ('painting', {'seen': 'online'}, 'seen'),
    ('painting', {'to': 2000}, 'Extra inputs'),
  ],
)
def test_invalid_records(kind: str, extra: dict[str, Any], message: str) -> None:
  with pytest.raises(ValidationError, match=message):
    make(kind, **extra)


def test_unknown_kind_and_missing_field() -> None:
  with pytest.raises(ValidationError):
    make('podcast')
  with pytest.raises(ValidationError, match='title'):
    adapter.validate_python({'kind': 'film', **{k: v for k, v in CORE.items() if k != 'title'}})


def test_unquoted_date_object_is_accepted_as_text() -> None:
  import datetime as dt

  w = make('film', added=dt.date(2026, 11, 15), status='done', tier='notable', finished=2024)
  assert (w.added, w.finished) == ('2026-11-15', '2024')


def test_ended_null_means_still_running_and_is_distinct_from_unset() -> None:
  assert 'ended' in make('series', ended=None).model_fields_set
  assert 'ended' not in make('series').model_fields_set


def test_key_order_covers_every_field() -> None:
  fields = {f for cls in (Film, Series, Book, Album, Game, Painting) for f in cls.model_fields}
  assert fields <= set(KEY_ORDER), fields - set(KEY_ORDER)
  assert len(KEY_ORDER) == len(set(KEY_ORDER))


@pytest.mark.parametrize(
  ('kind', 'extra', 'at', 'ok'),
  [
    ('film', {}, 't1:12:30', True),
    ('film', {}, 't75:00', True),
    ('film', {}, '1:12:30', False),
    ('film', {}, 't1:75:30', False),
    ('film', {}, 'pt1', False),
    ('film', {'scope': 'collection', 'to': 2011, 'parts': 8}, 'pt3', True),
    ('film', {'scope': 'collection', 'to': 2011, 'parts': 8}, 'pt9', False),
    ('film', {'scope': 'collection', 'to': 2011, 'parts': 8}, 't1:00:00', False),
    ('series', {'seasons': 3}, 'S3E5', True),
    ('series', {'seasons': 3}, 'S4', False),
    ('series', {'seasons': 3}, 'S1E0', False),
    ('series', {'seasons': 3}, 's1e1', False),
    ('series', {'seasons': 'limited'}, 'S2', False),
    ('series', {}, 'S9E1', True),
    ('book', {}, 'ch7', True),
    ('book', {}, 'p112', True),
    ('book', {}, 'tr1', False),
    ('album', {}, 'tr4', True),
    ('album', {}, 'tr0', False),
    ('game', {}, 'ch1', False),
    ('painting', {}, 't1:00', False),
  ],
)
def test_at_grammar(kind: str, extra: dict[str, Any], at: str, ok: bool) -> None:
  work = make(kind, **extra)
  if ok:
    at_position(work, at)
  else:
    with pytest.raises(ValueError, match='at '):
      at_position(work, at)


def test_at_positions_order_components() -> None:
  s = make('series')
  assert (
    at_position(s, 'S1') < at_position(s, 'S1E1') < at_position(s, 'S1E2') < at_position(s, 'S2')
  )
  b = make('book')
  assert at_position(b, 'pt1') < at_position(b, 'ch1') < at_position(b, 'p1')
  f = make('film')
  assert at_position(f, 't59:59') < at_position(f, 't1:00:00')


def test_entry_rules() -> None:
  assert Entry(date='2026-11-15', body='x').see == []
  for bad in (
    {'date': '2026-11-15', 'body': '  \n'},
    {'date': '2026-11-15', 'body': 'x', 'at': ''},
    {'date': '2026-11-15', 'body': 'x', 'see': ['a', 'a']},
    {'date': 'nope', 'body': 'x'},
    {'date': '2026-11-15', 'body': 'x', 'mood': 'good'},
  ):
    with pytest.raises(ValidationError):
      Entry.model_validate(bad)


def test_sort_key_strips_leading_article_and_honours_override() -> None:
  a = make('film', title='The Social Network')
  b = make('film', title='Whiplash')
  c = make('film', title='A Quiet Place', sort_title='Zebra')
  ordered = sorted([('c', c), ('b', b), ('a', a)], key=lambda p: sort_key(*p))
  assert [i for i, _ in ordered] == ['a', 'b', 'c']
