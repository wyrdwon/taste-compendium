import sys
from pathlib import Path

import pytest

from taste_compendium import cli
from taste_compendium.cli import run, schema_text


def tc(repo: Path, *args: str) -> int:
  return run(['--root', str(repo), *args])


def test_validate_reports_counts_and_every_problem(
  repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
  assert tc(repo, 'validate') == 0
  assert capsys.readouterr().out == 'ok: 7 works, 7 entries\n'
  text = (repo / 'board.yaml').read_text()
  (repo / 'board.yaml').write_text(
    text.replace('tier: notable', '').replace('year: 1985', 'year: 0')
  )
  assert tc(repo, 'validate') == 1
  assert capsys.readouterr().err.count('error:') == 2


def test_fmt_check_and_write(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
  clean = (repo / 'board.yaml').read_text()
  assert tc(repo, 'fmt', '--check') == 0
  journal = {p: p.read_bytes() for p in (repo / 'journal').rglob('*.yaml')}
  messy = clean.replace(
    '    title: Kind of Blue\n    year: 1959\n', '    year: 1959\n    title: Kind of Blue\n'
  )
  assert messy != clean
  (repo / 'board.yaml').write_text(messy)
  assert tc(repo, 'fmt', '--check') == 1
  assert (repo / 'board.yaml').read_text() == messy  # --check never writes
  capsys.readouterr()
  assert tc(repo, 'fmt') == 0
  assert (repo / 'board.yaml').read_text() == clean
  assert capsys.readouterr().out == 'formatted board.yaml\n'
  assert tc(repo, 'fmt') == 0
  assert capsys.readouterr().out == ''  # idempotent and quiet
  assert {p: p.read_bytes() for p in (repo / 'journal').rglob('*.yaml')} == journal


def test_fmt_refuses_a_board_with_comments_and_leaves_it_alone(
  repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
  text = (repo / 'board.yaml').read_text() + '# trailing thought\n'
  (repo / 'board.yaml').write_text(text)
  assert tc(repo, 'fmt') == 1
  assert 'comments' in capsys.readouterr().err
  assert (repo / 'board.yaml').read_text() == text


def test_build_writes_out_and_is_repeatable(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
  assert tc(repo, 'build') == 0
  assert capsys.readouterr().out == 'built 12 files in out/\n'
  first = {p: p.read_bytes() for p in (repo / 'out').rglob('*.md')}
  assert tc(repo, 'build') == 0
  assert {p: p.read_bytes() for p in (repo / 'out').rglob('*.md')} == first


def test_build_refuses_an_invalid_board_and_leaves_out_alone(repo: Path) -> None:
  assert tc(repo, 'build') == 0
  before = {p: p.read_bytes() for p in (repo / 'out').rglob('*.md')}
  (repo / 'journal/film/ghost-2001.yaml').write_text('- {date: "2026-11-15", body: x}\n')
  assert tc(repo, 'build') == 1
  assert {p: p.read_bytes() for p in (repo / 'out').rglob('*.md')} == before


def test_schema_write_and_check(repo: Path) -> None:
  assert tc(repo, 'schema', '--check') == 1  # missing
  assert tc(repo, 'schema') == 0
  assert tc(repo, 'schema', '--check') == 0
  (repo / 'schema/board.schema.json').write_text('{}\n')
  assert tc(repo, 'schema', '--check') == 1


def test_list_formats_and_filters(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
  assert tc(repo, 'list', '--format', 'ids', '--kind', 'film') == 0
  assert capsys.readouterr().out.split() == ['film/harry-potter-2001', 'film/minari-2020']
  assert tc(repo, 'list', '--status', 'done') == 0
  rows = [line.split('\t') for line in capsys.readouterr().out.splitlines()]
  assert [r[0] for r in rows] == ['album/kind-of-blue-1959', 'film/minari-2020']  # by title
  assert rows[1] == ['film/minari-2020', 'film', '2020', 'done', 'cut-above', 'Minari']
  assert all(len(r) == 6 for r in rows)
  assert tc(repo, 'list', '--status', 'queued', '--kind', 'film') == 0
  assert '2001–2011' in capsys.readouterr().out


def test_build_to_another_folder(
  repo: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
  out = tmp_path / 'views'
  assert tc(repo, 'build', '-o', str(out)) == 0
  assert capsys.readouterr().out == f'built 12 files in {out}\n'
  assert (out / 'queue.md').is_file()
  assert not (repo / 'out').exists()


def test_build_refuses_the_board_folder_as_output(repo: Path) -> None:
  assert tc(repo, 'build', '-o', str(repo)) == 2


def test_root_comes_from_taste_root(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
  monkeypatch.setenv('TASTE_ROOT', str(repo))
  monkeypatch.chdir(repo.parent)
  assert run(['validate']) == 0


def test_root_flag_wins_over_taste_root(
  repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
  monkeypatch.setenv('TASTE_ROOT', str(tmp_path / 'nowhere'))
  assert tc(repo, 'validate') == 0


def test_the_current_folder_is_not_searched(
  repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
  monkeypatch.chdir(repo)
  assert run(['validate']) == 2
  assert 'from the default location' in capsys.readouterr().err


def test_a_taste_root_without_a_board_is_named_in_the_error(
  tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
  monkeypatch.setenv('TASTE_ROOT', str(tmp_path / 'typo'))
  assert run(['list']) == 2
  err = capsys.readouterr().err
  assert 'from TASTE_ROOT' in err and str(tmp_path / 'typo') in err
  assert not (tmp_path / 'typo').exists()  # never created behind your back


def test_default_root_is_under_xdg_data_home(tmp_path: Path) -> None:
  env = {'XDG_DATA_HOME': str(tmp_path)}
  if sys.platform != 'darwin':
    assert cli.default_root(env) == tmp_path / 'taste-compendium'
    assert cli.default_root({'XDG_DATA_HOME': 'relative'}).is_absolute()


def test_where_prints_the_folder_and_its_source(
  repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
  monkeypatch.setenv('TASTE_ROOT', str(repo))
  assert run(['where']) == 0
  out, err = capsys.readouterr()
  assert out == f'{repo}\n'
  assert 'from TASTE_ROOT; a board' in err


def test_init_creates_an_empty_valid_board_and_refuses_twice(
  tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
  root = tmp_path / 'new' / 'board'
  assert run(['--root', str(root), 'init']) == 0
  assert (root / 'journal').is_dir()
  assert (root / '.gitignore').read_text() == 'out/\n'
  assert (root / 'schema' / 'board.schema.json').read_text() == schema_text()
  assert run(['--root', str(root), 'fmt', '--check']) == 0
  capsys.readouterr()
  assert run(['--root', str(root), 'validate']) == 0
  assert capsys.readouterr() == ('ok: 0 works, 0 entries\n', '')
  board = (root / 'board.yaml').read_bytes()
  assert run(['--root', str(root), 'init']) == 1
  assert (root / 'board.yaml').read_bytes() == board


def test_init_keeps_an_existing_gitignore(tmp_path: Path) -> None:
  (tmp_path / '.gitignore').write_text('secrets\n')
  assert run(['--root', str(tmp_path), 'init']) == 0
  assert (tmp_path / '.gitignore').read_text() == 'secrets\n'


def test_validate_notes_a_stale_schema(repo: Path, capsys: pytest.CaptureFixture[str]) -> None:
  assert tc(repo, 'schema') == 0
  (repo / 'schema/board.schema.json').write_text('{}\n')
  capsys.readouterr()
  assert tc(repo, 'validate') == 0
  assert 'out of date' in capsys.readouterr().err


def test_a_closed_pipe_exits_quietly(monkeypatch: pytest.MonkeyPatch) -> None:
  def boom(*_: object) -> int:
    raise BrokenPipeError

  monkeypatch.setattr(cli, 'run', boom)
  with pytest.raises(SystemExit) as exc:
    cli.main()
  assert exc.value.code == 1


def test_unknown_command_is_rejected() -> None:
  with pytest.raises(SystemExit) as exc:
    run(['frobnicate'])
  assert exc.value.code == 2
