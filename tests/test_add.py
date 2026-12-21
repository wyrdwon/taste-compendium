from pathlib import Path

import pytest

from conftest import Stub
from taste_compendium.add import make_id, slugify
from taste_compendium.board import load_board
from taste_compendium.cli import run


def add(repo: Path, *args: str) -> int:
  return run(['--root', str(repo), 'add', *args])


@pytest.mark.parametrize(
  ('title', 'slug'),
  [
    ('Dylan & Zoey', 'dylan-and-zoey'),
    ('F1: The Movie', 'f1-the-movie'),
    ('Love, Death & Robots', 'love-death-and-robots'),
    ('Amélie', 'amelie'),
    ('The Venture Bros.', 'the-venture-bros'),
    ('Superjail!', 'superjail'),
    ('君の名は。', ''),
  ],
)
def test_slugify(title: str, slug: str) -> None:
  assert slugify(title) == slug


def test_make_id() -> None:
  assert make_id('film', 'Isle of Dogs', 2018) == 'film/isle-of-dogs-2018'
  assert make_id('film', '君の名は。', 2016) is None


def test_add_from_flags_writes_a_formatted_board(
  repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
  assert add(repo, 'film', 'Isle of Dogs', '2018', '--by', 'Wes Anderson') == 0
  assert capsys.readouterr().out == 'added film/isle-of-dogs-2018\n'
  work = load_board(repo).works['film/isle-of-dogs-2018']
  assert (work.title, work.year, work.by, work.status) == (
    'Isle of Dogs',
    2018,
    ['Wes Anderson'],
    'queued',
  )
  assert run(['--root', str(repo), 'fmt', '--check']) == 0


def test_tier_implies_done(repo: Path) -> None:
  assert (
    add(repo, 'series', 'Arcane', '2021', '--by', 'Christian Linke', '--tier', 'cut-above') == 0
  )
  work = load_board(repo).works['series/arcane-2021']
  assert (work.status, work.tier) == ('done', 'cut-above')


def test_a_duplicate_id_is_an_error_and_never_suffixed(
  repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
  board = (repo / 'board.yaml').read_bytes()
  assert add(repo, 'film', 'Minari', '2020', '--by', 'Lee Isaac Chung') == 1
  assert 'already on the board' in capsys.readouterr().err
  assert (repo / 'board.yaml').read_bytes() == board
  assert add(repo, 'film', 'Minari', '2020', '--by', 'X', '--id', 'film/minari-again-2020') == 0


def test_an_id_that_cannot_be_made_asks_for_one(
  repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
  assert add(repo, 'film', '君の名は。', '2016', '--by', 'Makoto Shinkai') == 1
  assert 'set id yourself' in capsys.readouterr().err
  assert (
    add(repo, 'film', '君の名は。', '2016', '--by', 'Makoto Shinkai', '--id', 'film/kimi-2016') == 0
  )


def test_a_bad_id_or_record_is_refused(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
  assert add(repo, 'film', 'X', '2020', '--by', 'Y', '--id', 'book/x-2020') == 1
  assert add(repo, 'film', 'X', '2020', '--by', 'Y', '--status', 'queued', '--tier', 'notable') == 1
  assert add(repo, 'film', '--by', 'Y') == 1  # no title, no year
  assert 'tier' in capsys.readouterr().err


def test_a_board_with_comments_is_not_rewritten(repo: Path) -> None:
  text = (repo / 'board.yaml').read_text() + '# a thought\n'
  (repo / 'board.yaml').write_text(text)
  assert add(repo, 'film', 'X', '2020', '--by', 'Y') == 1
  assert (repo / 'board.yaml').read_text() == text


def test_editor_template_is_filled_from_flags(repo: Path, editor: Stub) -> None:
  editor.edit(1, '')  # empty buffer: abort
  assert add(repo, 'film', 'Isle of Dogs', '2018') == 1
  seen = editor.seen(1)
  assert 'kind: film\ntitle: Isle of Dogs\nyear: 2018\nby: []\nstatus: queued\n' in seen
  assert '# optional: finished, sort_title, scope, to, parts, language, ids' in seen


def test_editor_add_then_error_then_fix(repo: Path, editor: Stub) -> None:
  editor.edit(1, 'kind: film\ntitle: Paprika\nyear: 2006\nby: []\nstatus: queued\n')
  editor.edit(2, 'kind: film\ntitle: Paprika\nyear: 2006\nby: [Satoshi Kon]\nstatus: queued\n')
  assert add(repo, 'film') == 0
  assert editor.calls == 2
  assert editor.seen(2).startswith('# error: by:')
  assert load_board(repo).works['film/paprika-2006'].by == ['Satoshi Kon']


def test_editor_unchanged_template_aborts(repo: Path, editor: Stub) -> None:
  board = (repo / 'board.yaml').read_bytes()
  assert add(repo, 'film') == 1
  assert editor.calls == 1
  assert (repo / 'board.yaml').read_bytes() == board


def test_a_board_changed_during_editing_is_not_overwritten(
  repo: Path, editor: Stub, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
  from taste_compendium import add as add_module
  from taste_compendium.note import run_editor as real

  def edit_and_touch(*args: object, **kwargs: object) -> tuple[int, str]:
    result = real(*args, **kwargs)  # type: ignore[arg-type]
    path = repo / 'board.yaml'
    path.write_text(path.read_text().replace('Minari', 'Minari!'))
    return result

  monkeypatch.setattr(add_module, 'run_editor', edit_and_touch)
  editor.edit(1, 'kind: film\ntitle: Paprika\nyear: 2006\nby: [Satoshi Kon]\nstatus: queued\n')
  assert add(repo, 'film') == 1
  assert 'changed on disk' in capsys.readouterr().err
  assert 'Minari!' in (repo / 'board.yaml').read_text()
  assert 'Paprika' in editor.draft.read_text()
