import shutil
from pathlib import Path

import pytest

DATA = Path(__file__).parent / 'data'


@pytest.fixture(autouse=True)
def isolated_board_location(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
  """No test may find the real board: $TASTE_ROOT is unset and the default is in tmp."""
  monkeypatch.delenv('TASTE_ROOT', raising=False)
  monkeypatch.setenv('XDG_DATA_HOME', str(tmp_path / 'xdg-data'))


@pytest.fixture
def repo(tmp_path: Path) -> Path:
  """A writable copy of the fixture repo (board.yaml plus journal files)."""
  dest = tmp_path / 'repo'
  shutil.copytree(DATA / 'repo', dest)
  return dest


class Stub:
  """Drives tests/stub_editor.py: queue what each editor invocation should save."""

  def __init__(self, directory: Path) -> None:
    self.dir = directory

  def edit(self, n: int, text: str, *, exit_code: int = 0) -> None:
    (self.dir / f'edit-{n}.txt').write_text(text, encoding='utf-8', newline='')
    if exit_code:
      (self.dir / f'exit-{n}').write_text(str(exit_code))

  def seen(self, n: int) -> str:
    return (self.dir / f'seen-{n}.txt').read_text(encoding='utf-8')

  @property
  def calls(self) -> int:
    return len(list(self.dir.glob('seen-*.txt')))

  @property
  def draft(self) -> Path:
    return self.dir / 'state' / 'taste-compendium' / 'draft.md'


@pytest.fixture
def editor(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Stub:
  import shlex
  import sys

  directory = tmp_path / 'stub'
  directory.mkdir()
  script = Path(__file__).parent / 'stub_editor.py'
  monkeypatch.delenv('VISUAL', raising=False)
  monkeypatch.setenv('EDITOR', shlex.join([sys.executable, str(script)]))
  monkeypatch.setenv('TASTE_STUB_DIR', str(directory))
  monkeypatch.setenv('XDG_STATE_HOME', str(directory / 'state'))
  return Stub(directory)
