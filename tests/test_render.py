import os
import shutil
from pathlib import Path

from taste_compendium.board import load_board
from taste_compendium.render import HEADER, render, write_out

GOLDEN = Path(__file__).parent / 'data' / 'golden'


def test_matches_golden_files(repo: Path) -> None:
  files = render(load_board(repo))
  if os.environ.get('UPDATE_GOLDEN'):
    for rel, text in files.items():
      (GOLDEN / rel).parent.mkdir(parents=True, exist_ok=True)
      (GOLDEN / rel).write_text(text, encoding='utf-8')
  on_disk = {p.relative_to(GOLDEN).as_posix() for p in GOLDEN.rglob('*.md')}
  assert set(files) == on_disk
  for rel, text in files.items():
    assert text == (GOLDEN / rel).read_text(encoding='utf-8'), rel


def test_every_file_starts_with_the_header(repo: Path) -> None:
  assert all(t.startswith(HEADER + '\n') for t in render(load_board(repo)).values())


def test_render_is_deterministic_and_build_is_byte_identical(repo: Path, tmp_path: Path) -> None:
  board = load_board(repo)
  assert render(board) == render(load_board(repo))
  write_out(board, tmp_path / 'a')
  write_out(board, tmp_path / 'b')
  write_out(board, tmp_path / 'a')  # rebuilding over an existing build
  for p in (tmp_path / 'a').rglob('*.md'):
    assert p.read_bytes() == (tmp_path / 'b' / p.relative_to(tmp_path / 'a')).read_bytes()


def test_write_out_removes_only_stale_generated_files(repo: Path, tmp_path: Path) -> None:
  out = tmp_path / 'out'
  board = load_board(repo)
  write_out(board, out)
  stale = out / 'works' / 'film' / 'gone-1999.md'
  stale.write_text(f'{HEADER}\n\nold\n')
  (out / 'works' / 'empty-dir').mkdir()
  mine = out / 'notes-of-mine.md'
  mine.write_text('# hand written\n')
  write_out(board, out)
  assert not stale.exists()
  assert not (out / 'works' / 'empty-dir').exists()
  assert mine.read_text() == '# hand written\n'


def test_kinds_without_works_get_no_page(repo: Path) -> None:
  files = render(load_board(repo))
  assert 'book.md' in files
  shutil.rmtree(repo / 'journal')  # test copy, not the real repo
  (repo / 'board.yaml').write_text('schema: 1\nnotes: {}\n')
  empty = render(load_board(repo))
  assert set(empty) == {'queue.md', 'journal.md'}
  assert 'Nothing queued.' in empty['queue.md']
  assert 'No entries yet.' in empty['journal.md']


def test_prose_is_copied_verbatim(repo: Path) -> None:
  body = '\n'.join(
    [
      '# not a structural heading',
      '---',
      '  indented line',
      'two trailing spaces  ',
      '*stars* <b>',
    ]
  )
  (repo / 'journal' / 'film' / 'minari-2020.yaml').write_text(
    '- date: "2026-11-15"\n  body: |-\n' + ''.join(f'    {line}\n' for line in body.split('\n'))
  )
  files = render(load_board(repo))
  assert body in files['works/film/minari-2020.md']
  assert body in files['journal.md']


def test_markdown_characters_in_titles_are_escaped(repo: Path) -> None:
  text = (repo / 'board.yaml').read_text().replace('title: Minari', "title: '*Mi_na[ri]*'")
  (repo / 'board.yaml').write_text(text)
  files = render(load_board(repo))
  assert r'*\*Mi\_na\[ri\]\**' in files['film.md']


def test_see_links_to_pages_that_exist_and_are_relative(repo: Path) -> None:
  (repo / 'journal' / 'film' / 'harry-potter-2001.yaml').write_text(
    '- {date: "2026-11-20", body: x, see: [series/example-show-2020, film/minari-2020]}\n'
  )
  files = render(load_board(repo))
  page = files['works/film/harry-potter-2001.md']
  assert '[*Example: Show* (2020)](../series/example-show-2020.md)' in page
  assert '[*Minari* (2020)](minari-2020.md)' in page
  assert '[notes](works/film/harry-potter-2001.md)' in files['film.md']
  assert '(works/film/minari-2020.md)' in files['journal.md']


def test_component_entries_follow_component_order_then_date(repo: Path) -> None:
  (repo / 'journal' / 'series' / 'example-show-2020.yaml').write_text(
    '- {date: "2026-12-01", at: S2E1, body: b}\n'
    '- {date: "2026-12-02", label: z, body: c}\n'
    '- {date: "2026-12-03", at: S1E10, body: a}\n'
    '- {date: "2026-12-04", at: S1E2, body: a}\n'
  )
  page = render(load_board(repo))['works/series/example-show-2020.md']
  order = [page.index(s) for s in ('S1E2', 'S1E10', 'S2E1', '“z”')]
  assert order == sorted(order)
