from pathlib import Path

import pytest

from taste_compendium.board import Board, load_board, parse_board
from taste_compendium.query import RefError, list_ids, resolve_ref


@pytest.fixture
def board(repo: Path) -> Board:
  return load_board(repo)


@pytest.mark.parametrize(
  ('ref', 'expected'),
  [
    ('film/minari-2020', 'film/minari-2020'),  # exact id
    ('minari-2020', 'film/minari-2020'),  # slug with year
    ('minari', 'film/minari-2020'),  # slug
    ('MINARI', 'film/minari-2020'),
    ('kind-of-blue', 'album/kind-of-blue-1959'),
    ('The Starry Night', 'painting/the-starry-night-1889'),  # exact title
    ('starry night', 'painting/the-starry-night-1889'),  # article ignored
    ('harry', 'film/harry-potter-2001'),  # substring
    ('example: show', 'series/example-show-2020'),  # punctuation ignored
  ],
)
def test_resolves_unique_matches(board: Board, ref: str, expected: str) -> None:
  assert resolve_ref(board, ref) == expected


def test_ambiguous_and_missing_refs_never_guess(board: Board) -> None:
  with pytest.raises(RefError, match=r'matches \d+ works: .*film/'):
    resolve_ref(board, 'r')
  with pytest.raises(RefError, match='matches no work'):
    resolve_ref(board, 'zzz')
  with pytest.raises(RefError, match='matches no work'):
    resolve_ref(board, 'the')  # titles are compared without their leading article
  for blank in ('  ', '!!', '—'):
    with pytest.raises(RefError, match='nothing to match'):
      resolve_ref(board, blank)


def test_same_slug_in_two_kinds_needs_the_full_id() -> None:
  text = 'schema: 1\nnotes:\n'
  for kind in ('film', 'series'):
    text += (
      f'  {kind}/x-2000:\n    kind: {kind}\n    title: X\n    year: 2000\n    by: [A]\n'
      '    status: queued\n    added: "2026-11-15"\n'
    )
  board = Board(root=Path('.'), works=dict(parse_board(text).notes), journals={})
  with pytest.raises(RefError, match='matches 2 works'):
    resolve_ref(board, 'x')
  assert resolve_ref(board, 'series/x-2000') == 'series/x-2000'


def test_list_ids_filters_and_orders_by_title_without_article(board: Board) -> None:
  assert list_ids(board, kind='film') == ['film/harry-potter-2001', 'film/minari-2020']
  assert list_ids(board, status='queued') == [
    'film/harry-potter-2001',
    'painting/the-starry-night-1889',
  ]
  assert list_ids(board, kind='film', status='done') == ['film/minari-2020']
  assert list_ids(board, kind='book', status='done') == []
