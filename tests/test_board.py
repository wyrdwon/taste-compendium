from pathlib import Path

import pytest

from taste_compendium.board import (
  BoardError,
  dump_board,
  format_board,
  load_board,
  parse_board,
  parse_journal,
)

HEAD = 'schema: 1\nnotes:\n'


def note(key: str = 'film/a-2000', **fields: str) -> str:
  base = {
    'kind': 'film',
    'title': 'A',
    'year': '2000',
    'by': '[X]',
    'status': 'queued',
    'added': '"2026-11-15"',
  }
  base.update(fields)
  return f'  {key}:\n' + ''.join(f'    {k}: {v}\n' for k, v in base.items())


def test_fixture_loads(repo: Path) -> None:
  board = load_board(repo)
  assert len(board.works) == 7
  assert board.entry_count == 7
  assert list(board.works) == sorted(board.works)


def test_fixture_is_formatter_clean(repo: Path) -> None:
  text = (repo / 'board.yaml').read_text()
  assert format_board(text) == text


def test_duplicate_ids_are_a_parse_error() -> None:
  with pytest.raises(BoardError, match='duplicate'):
    parse_board(HEAD + note() + note())


@pytest.mark.parametrize(
  ('key', 'message'),
  [
    ('film/Minari-2020', 'id must look like'),
    ('film/minari', 'id must look like'),
    ('film/minari-20200', 'id must look like'),
    ('minari-2020', 'id must look like'),
    ('book/minari-2020', 'does not match kind'),
  ],
)
def test_id_rules(key: str, message: str) -> None:
  with pytest.raises(BoardError, match=message):
    parse_board(HEAD + note(key))


def test_top_level_problems() -> None:
  with pytest.raises(BoardError, match='mapping'):
    parse_board('- a\n- b\n')
  with pytest.raises(BoardError, match='schema'):
    parse_board('notes: {}\n')
  with pytest.raises(BoardError, match='schema'):
    parse_board('schema: 2\nnotes: {}\n')
  with pytest.raises(BoardError, match='Extra inputs'):
    parse_board('schema: 1\nnotes: {}\nextra: 1\n')


def test_all_problems_are_reported_together() -> None:
  text = HEAD + note('film/a-2000', status='done') + note('film/b-2000', language='XX')
  with pytest.raises(BoardError) as exc:
    parse_board(text)
  assert len(exc.value.problems) == 2


def test_orphan_journal_file(repo: Path) -> None:
  (repo / 'journal' / 'film' / 'ghost-2001.yaml').write_text('- {date: "2026-11-15", body: x}\n')
  with pytest.raises(BoardError, match='ghost-2001'):
    load_board(repo)


def test_see_must_exist_and_not_be_self(repo: Path) -> None:
  p = repo / 'journal' / 'film' / 'minari-2020.yaml'
  p.write_text('- {date: "2026-11-15", body: x, see: [film/nope-1999]}\n')
  with pytest.raises(BoardError, match='unknown work'):
    load_board(repo)
  p.write_text('- {date: "2026-11-15", body: x, see: [film/minari-2020]}\n')
  with pytest.raises(BoardError, match='own work'):
    load_board(repo)


def test_journal_at_is_checked_against_the_work(repo: Path) -> None:
  p = repo / 'journal' / 'series' / 'example-show-2020.yaml'
  p.write_text('- {date: "2026-11-15", body: x, at: S4}\n')
  with pytest.raises(BoardError, match=r'example-show-2020.yaml\[0\].*3 season'):
    load_board(repo)


def test_journal_shape_errors() -> None:
  assert parse_journal('', 'j') == []
  with pytest.raises(BoardError, match='list of entries'):
    parse_journal('a: 1\n', 'j')
  with pytest.raises(BoardError, match=r'j\[1\]: body'):
    parse_journal('- {date: "2026-11-15", body: x}\n- {date: "2026-11-15", body: " "}\n', 'j')


def test_missing_board(tmp_path: Path) -> None:
  with pytest.raises(BoardError, match='not found'):
    load_board(tmp_path)


def test_bad_yaml_is_a_board_error() -> None:
  with pytest.raises(BoardError, match='board.yaml'):
    parse_board('schema: 1\nnotes: [\n')


MESSY = """schema: 1
notes:
  series/b-2020: {title: B, kind: series, year: 2020, by: [Z], status: active, added: 2026-11-15,
    ended: null}
  film/a-2000:
      by:
        - Y
        - X
      year: 2000
      title: 'The "A"'
      kind: film
      status: done
      tier: notable
      added: '2026-11-15'
      finished: 2024
"""

CANON = """# yaml-language-server: $schema=schema/board.schema.json
schema: 1
notes:
  film/a-2000:
    kind: film
    title: The "A"
    year: 2000
    by: [Y, X]
    status: done
    tier: notable
    added: "2026-11-15"
    finished: "2024"

  series/b-2020:
    kind: series
    title: B
    year: 2020
    by: [Z]
    status: active
    added: "2026-11-15"
    ended: null
"""


def test_formatter_canonicalises_messy_input() -> None:
  assert format_board(MESSY) == CANON
  assert format_board(CANON) == CANON


def test_formatter_refuses_comments_but_not_blank_lines() -> None:
  with pytest.raises(BoardError, match='comments'):
    format_board(CANON.replace('kind: film', 'kind: film  # nice'))
  with pytest.raises(BoardError, match='comments'):
    format_board(CANON.replace('notes:', '# hello\nnotes:'))
  assert format_board(CANON.replace('\n\n', '\n\n\n\n')) == CANON


def test_formatter_refuses_invalid_boards() -> None:
  with pytest.raises(BoardError):
    format_board(CANON.replace('tier: notable', ''))


def test_empty_board_round_trips() -> None:
  out = dump_board(parse_board('schema: 1\nnotes: {}\n'))
  assert out.endswith('notes: {}\n')
  assert format_board(out) == out


NASTY_TITLES = [
  'F1: The Movie',
  'Dylan & Zoey',
  '*Starred*',
  '[bracket] title',
  '# hash first',
  '- dash first',
  'trailing colon:',
  'a #b c',
  'null',
  'true',
  '123',
  '1.0',
  '2026-11-15',
  "'single'",
  'say "hi"',
  'ünïcode “curly” — dash',
  'tab\there',
  '%percent',
  '@at',
  '!bang',
  'yes',
  'no',
]


@pytest.mark.parametrize('title', NASTY_TITLES)
def test_hostile_titles_survive_a_format_round_trip(title: str) -> None:
  import io

  from taste_compendium.board import make_yaml

  buf = io.StringIO()
  make_yaml().dump({'t': title}, buf)  # the quoting ruamel picks for this scalar
  value = buf.getvalue().removeprefix('t: ').rstrip('\n')
  text = HEAD + note(title=value)
  out = format_board(text)
  assert parse_board(out).notes['film/a-2000'].title == title
  assert format_board(out) == out


def test_language_no_is_a_string_not_a_boolean() -> None:
  bf = parse_board(HEAD + note(language='no'))
  assert bf.notes['film/a-2000'].language == 'no'  # type: ignore[union-attr]
  assert 'language: no' in dump_board(bf)
