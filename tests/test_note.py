import io
import re
from pathlib import Path

import pytest

from conftest import Stub
from taste_compendium.board import load_board, parse_journal
from taste_compendium.cli import run
from taste_compendium.model import Entry

SHOW = 'journal/series/example-show-2020.yaml'
MINARI = 'journal/film/minari-2020.yaml'


def note(repo: Path, *args: str) -> int:
  return run(['--root', str(repo), 'note', *args])


def entries(repo: Path, rel: str) -> list[Entry]:
  return list(parse_journal((repo / rel).read_text(encoding='utf-8'), rel))


# --- non-interactive -------------------------------------------------------------------------


def test_message_flag_appends_and_keeps_old_text_as_prefix(repo: Path) -> None:
  before = (repo / MINARI).read_text()
  code = note(repo, 'minari', '-m', 'new thought', '--date', '2026-12-01', '--at', 't5:00')
  assert code == 0
  after = (repo / MINARI).read_text()
  assert after.startswith(before)
  assert after[len(before) :] == (
    '\n- date: "2026-12-01"\n  at: t5:00\n  body: |-\n    new thought\n'
  )
  assert run(['--root', str(repo), 'validate']) == 0
  assert not list(repo.rglob('*.tmp'))


def test_creates_the_journal_file_for_a_work_without_one(repo: Path) -> None:
  assert not (repo / 'journal/film/harry-potter-2001.yaml').exists()
  assert note(repo, 'harry', '-m', 'x', '--at', 'pt3', '--date', '2026-12-01') == 0
  assert (repo / 'journal/film/harry-potter-2001.yaml').read_text().startswith('- date:')
  assert load_board(repo).entry_count == 8


def test_see_refs_are_resolved_to_ids(repo: Path) -> None:
  assert (
    note(repo, 'minari', '-m', 'x', '--see', 'starry', '--see', 'harry', '--date', '2026-12-01')
    == 0
  )
  assert (
    'see: [painting/the-starry-night-1889, film/harry-potter-2001]' in (repo / MINARI).read_text()
  )


def test_stdin_body(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
  monkeypatch.setattr('sys.stdin', io.StringIO('from stdin\r\nsecond\r\n'))
  assert note(repo, 'minari', '--stdin', '--date', '2026-12-01') == 0
  assert '    from stdin\n    second\n' in (repo / MINARI).read_text()


def test_default_date_is_today(repo: Path) -> None:
  assert note(repo, 'minari', '-m', 'x') == 0
  assert re.search(r'date: "\d{4}-\d{2}-\d{2}"\n  body: \|-\n    x\n$', (repo / MINARI).read_text())


@pytest.mark.parametrize(
  'args',
  [
    [],  # no ref
    ['zzz', '-m', 'x'],  # unknown work
    ['r', '-m', 'x'],  # ambiguous work
    ['minari', '-m', 'x', '--see', 'zzz'],  # unknown see
    ['minari', '-m', 'x', '--date', '2026-13-01'],  # bad date
  ],
)
def test_usage_errors_exit_2_and_write_nothing(repo: Path, args: list[str]) -> None:
  before = (repo / MINARI).read_text()
  assert note(repo, *args) == 2
  assert (repo / MINARI).read_text() == before


@pytest.mark.parametrize(
  ('args', 'message'),
  [
    (['minari', '-m', 'x', '--at', 'S1'], 'film takes'),
    (['minari', '-m', 'x', '--at', 't99:99'], 'film takes'),
    (['example-show', '-m', 'x', '--at', 'S4'], '3 season'),
    (['minari', '-m', 'x', '--see', 'minari'], 'own work'),
    (['minari', '-m', '  \n '], 'empty'),
    (['minari', '-m', 'bell\x07'], 'cannot store'),
    (['minari', '-m', 'x', '--label', 'two\nlines'], 'single line'),
    (['starry', '-m', 'x', '--at', 't1:00'], 'no component numbering'),
  ],
)
def test_invalid_entries_exit_1_and_write_nothing(
  repo: Path, args: list[str], message: str, capsys: pytest.CaptureFixture[str]
) -> None:
  snapshot = {p: p.read_bytes() for p in repo.rglob('*.yaml')}
  assert note(repo, *args, '--date', '2026-12-01') == 1
  assert message in capsys.readouterr().err
  assert {p: p.read_bytes() for p in repo.rglob('*.yaml')} == snapshot


def test_file_without_trailing_newline_is_extended_not_rewritten(repo: Path) -> None:
  p = repo / MINARI
  p.write_text('- {date: "2026-11-15", body: old}', encoding='utf-8')
  assert note(repo, 'minari', '-m', 'new', '--date', '2026-12-01') == 0
  assert p.read_text().startswith('- {date: "2026-11-15", body: old}\n\n- date:')


# --- editor ----------------------------------------------------------------------------------


def test_editor_gets_a_prefilled_buffer_and_the_entry_is_saved(repo: Path, editor: Stub) -> None:
  editor.edit(1, '---\nat: S1E2\nlabel: second one\nsee: []\n---\nmy words\n\nmore words\n')
  assert note(repo, 'example-show', '--at', 'S1E1', '--date', '2026-12-01') == 0
  buffer = editor.seen(1)
  assert buffer.startswith('---\n# work: series/example-show-2020 — Example: Show (2020)\n')
  assert 'at: S1E1  # S<n> or S<n>E<m>' in buffer
  assert buffer.endswith('---\n')  # no placeholder prose is ever inserted
  last = entries(repo, SHOW)[-1]
  assert (last.at, last.label, last.body) == ('S1E2', 'second one', 'my words\n\nmore words')
  assert not editor.draft.exists()


def test_front_matter_in_the_buffer_can_set_see_by_title(repo: Path, editor: Stub) -> None:
  editor.edit(1, '---\nsee: [starry, harry]\n---\nwords\n')
  assert note(repo, 'minari', '--date', '2026-12-01') == 0
  assert entries(repo, MINARI)[-1].see == [
    'painting/the-starry-night-1889',
    'film/harry-potter-2001',
  ]


def test_visual_wins_over_editor(repo: Path, editor: Stub, monkeypatch: pytest.MonkeyPatch) -> None:
  import os

  monkeypatch.setenv('VISUAL', os.environ['EDITOR'])
  monkeypatch.setenv('EDITOR', 'false')  # would exit 1 if it were used
  editor.edit(1, '---\n---\nwords\n')
  assert note(repo, 'minari', '--date', '2026-12-01') == 0


def test_no_editor_is_a_clear_error(
  repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
  monkeypatch.delenv('VISUAL', raising=False)
  monkeypatch.delenv('EDITOR', raising=False)
  assert note(repo, 'minari') == 2
  assert 'set $VISUAL or $EDITOR' in capsys.readouterr().err


def test_unchanged_or_empty_buffer_aborts_without_a_draft(repo: Path, editor: Stub) -> None:
  before = (repo / MINARI).read_text()
  assert note(repo, 'minari') == 1  # the stub saves the template untouched
  editor.edit(2, '')  # a completely empty buffer
  assert note(repo, 'minari') == 1
  assert editor.calls == 2
  assert (repo / MINARI).read_text() == before
  assert not editor.draft.exists()


def test_front_matter_without_prose_aborts(repo: Path, editor: Stub) -> None:
  editor.edit(1, '---\nat: t1:00\n---\n\n   \n')
  assert note(repo, 'minari') == 1
  assert len(entries(repo, MINARI)) == 2


def test_validation_error_reopens_with_the_error_and_the_text_then_succeeds(
  repo: Path, editor: Stub
) -> None:
  editor.edit(1, '---\nat: S9\n---\nprecious prose\n')
  editor.edit(2, '---\nat: S2\n---\nprecious prose\n')
  assert note(repo, 'example-show', '--date', '2026-12-01') == 0
  second = editor.seen(2)
  assert second.startswith("# error: at 'S9': the series has 3 season(s)\n---")
  assert 'precious prose' in second
  assert editor.calls == 2
  assert entries(repo, SHOW)[-1].body == 'precious prose'
  assert not editor.draft.exists()  # removed after success


def test_aborting_after_an_error_keeps_the_prose_in_a_draft(
  repo: Path, editor: Stub, capsys: pytest.CaptureFixture[str]
) -> None:
  before = (repo / SHOW).read_text()
  editor.edit(1, '---\nat: S9\n---\nprecious prose\n')  # call 2 leaves the buffer unchanged
  assert note(repo, 'example-show', '--date', '2026-12-01') == 1
  assert (repo / SHOW).read_text() == before
  assert 'precious prose' in editor.draft.read_text()
  assert str(editor.draft) in capsys.readouterr().err


def test_editor_failure_keeps_what_was_typed(repo: Path, editor: Stub) -> None:
  editor.edit(1, '---\n---\ntyped before quitting\n', exit_code=1)
  assert note(repo, 'minari') == 1
  assert len(entries(repo, MINARI)) == 2
  assert 'typed before quitting' in editor.draft.read_text()


def test_broken_front_matter_is_reported_and_retried(repo: Path, editor: Stub) -> None:
  editor.edit(1, '---\nat: [unclosed\n---\nprose\n')
  editor.edit(2, '---\n---\nprose\n')
  assert note(repo, 'minari', '--date', '2026-12-01') == 0
  assert editor.seen(2).startswith('# error: front matter is not valid yaml')
  editor.edit(3, 'no front matter at all\n')
  assert note(repo, 'minari', '--date', '2026-12-02') == 1
  assert editor.seen(4).startswith('# error: the buffer must start with a front matter block')


def test_prose_that_looks_like_front_matter_is_kept_verbatim(repo: Path, editor: Stub) -> None:
  body = '# a heading\n---\nat: not metadata\n---\n  indented\ntrailing  \n\n\nend'
  editor.edit(1, '---\n---\n' + body + '\n')
  assert note(repo, 'minari', '--date', '2026-12-01') == 0
  assert entries(repo, MINARI)[-1].body == body


def test_windows_line_endings_from_the_editor_are_normalised(repo: Path, editor: Stub) -> None:
  editor.edit(1, '---\r\nat: t1:00\r\n---\r\none\r\ntwo\r\n')
  assert note(repo, 'minari', '--date', '2026-12-01') == 0
  last = entries(repo, MINARI)[-1]
  assert (last.at, last.body) == ('t1:00', 'one\ntwo')


def test_first_line_indentation_is_preserved(repo: Path, editor: Stub) -> None:
  editor.edit(1, '---\n---\n    indented first line\nsecond\n')
  assert note(repo, 'minari', '--date', '2026-12-01') == 0
  assert entries(repo, MINARI)[-1].body == '    indented first line\nsecond'


def test_hostile_flag_values_survive_the_buffer(repo: Path, editor: Stub) -> None:
  editor.edit(1, "---\nlabel: 'it''s: a \"title\" # not a comment'\n---\nprose\n")
  assert note(repo, 'minari', '--date', '2026-12-01', '--label', 'a: b') == 0
  assert editor.seen(1).count("label: 'a: b'") == 1
  assert entries(repo, MINARI)[-1].label == 'it\'s: a "title" # not a comment'


def test_an_editor_that_keeps_saving_the_same_invalid_text_does_not_loop_forever(
  repo: Path, editor: Stub
) -> None:
  for n in range(1, 8):  # rewrites the same text every time, ignoring the error lines
    editor.edit(n, '---\nat: S9\n---\nstubborn prose\n')
  assert note(repo, 'example-show', '--date', '2026-12-01') == 1
  assert editor.calls == 2
  assert 'stubborn prose' in editor.draft.read_text()
  assert len(entries(repo, SHOW)) == 3
