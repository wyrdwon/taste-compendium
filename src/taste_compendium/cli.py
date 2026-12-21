"""The `taste` command line."""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from .add import AddArgs, run_add
from .board import BoardError, dump_board, format_board, load_board
from .model import KINDS, BoardFile
from .note import NoteArgs, run_note
from .query import RefError, list_ids
from .render import write_out, years

STATUSES = ('queued', 'active', 'done', 'dropped')


TIERS = ('cut-above', 'notable')
SCHEMA_PATH = Path('schema') / 'board.schema.json'


def default_root(env: Mapping[str, str]) -> Path:
  """The per-user data folder: XDG on Linux, Application Support on macOS."""
  if sys.platform == 'darwin':
    return Path.home() / 'Library' / 'Application Support' / 'taste-compendium'
  base = env.get('XDG_DATA_HOME', '')
  if not base or not Path(base).is_absolute():  # the XDG spec says to ignore relative paths
    base = str(Path.home() / '.local' / 'share')
  return Path(base) / 'taste-compendium'


def resolve_root(flag: Path | None, env: Mapping[str, str]) -> tuple[Path, str]:
  """(board folder, where it came from): --root, then $TASTE_ROOT, then the default."""
  if flag is not None:
    return flag.expanduser(), '--root'
  value = env.get('TASTE_ROOT', '').strip()
  if value:
    return Path(value).expanduser(), 'TASTE_ROOT'
  return default_root(env), 'the default location'


def schema_text() -> str:
  return json.dumps(BoardFile.model_json_schema(), indent=2, ensure_ascii=False) + '\n'


def build_parser() -> argparse.ArgumentParser:
  p = argparse.ArgumentParser(prog='taste', description='taste-compendium: a yaml board of works')
  p.add_argument(
    '--root', type=Path, help='board folder (default: $TASTE_ROOT, else the per-user data folder)'
  )
  sub = p.add_subparsers(dest='command', required=True)

  sub.add_parser('init', help='create an empty board in the board folder')
  sub.add_parser('where', help='print the board folder in use and where that came from')

  sub.add_parser('validate', help='validate board.yaml and every journal file')

  fmt = sub.add_parser('fmt', help='write board.yaml in canonical form')
  fmt.add_argument('--check', action='store_true', help='exit 1 if it would change')

  build = sub.add_parser('build', help='generate the markdown views')
  build.add_argument('-o', '--out', type=Path, help='output folder (default: out/ in the board)')

  schema = sub.add_parser('schema', help='write schema/board.schema.json, for editor completion')
  schema.add_argument('--check', action='store_true', help='exit 1 if it would change')

  ls = sub.add_parser('list', help='print works as plain text, for pipes and pickers')
  ls.add_argument('--kind', choices=KINDS)
  ls.add_argument('--status', choices=STATUSES)
  ls.add_argument('--format', choices=('tsv', 'ids'), default='tsv')

  note = sub.add_parser('note', help='append a journal entry (prose is written in $EDITOR)')
  note.add_argument('ref', nargs='?', help='work: id, slug, or part of the title')
  note.add_argument('--at', help='component: S1E3, ch7, tr4, t1:12:30, pt3 (depends on kind)')
  note.add_argument('--label', help='human name of the component')
  note.add_argument('--see', action='append', default=[], metavar='REF', help='related work')
  note.add_argument('--date', help='YYYY-MM-DD (default: today)')
  body = note.add_mutually_exclusive_group()
  body.add_argument('-m', '--message', help='the prose, without opening an editor')
  body.add_argument('--stdin', action='store_true', help='read the prose from stdin')

  add = sub.add_parser('add', help='add a work; opens a template in $EDITOR unless --by is given')
  add.add_argument('kind', choices=KINDS)
  add.add_argument('title', nargs='?')
  add.add_argument('year', nargs='?', type=int)
  add.add_argument('--by', action='append', default=[], metavar='NAME', help='creator; repeatable')
  add.add_argument('--status', choices=STATUSES, help='default: queued (done with --tier)')
  add.add_argument('--tier', choices=TIERS, help='implies --status done')
  add.add_argument('--id', help='override the id made from title and year')
  return p


def run(argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None) -> int:
  env = os.environ if env is None else env
  args = build_parser().parse_args(argv)
  root, source = resolve_root(args.root, env)
  if args.command == 'where':
    print(root)
    found = 'a board' if (root / 'board.yaml').is_file() else 'no board yet (run: taste init)'
    print(f'from {source}; {found}', file=sys.stderr)
    return 0
  if args.command == 'init':
    return _init(root)
  if not (root / 'board.yaml').is_file():
    hint = 'run: taste init' if source == 'the default location' else 'check it, or run: taste init'
    print(f'error: no board at {root} (from {source}); {hint}', file=sys.stderr)
    return 2
  try:
    return _dispatch(args, root, env)
  except BoardError as exc:
    for problem in exc.problems:
      print(f'error: {problem}', file=sys.stderr)
    return 1
  except RefError as exc:
    print(f'error: {exc}', file=sys.stderr)
    return 2


def _dispatch(args: argparse.Namespace, root: Path, env: Mapping[str, str]) -> int:
  match args.command:
    case 'validate':
      board = load_board(root)
      print(f'ok: {len(board.works)} works, {board.entry_count} entries')
      schema = root / SCHEMA_PATH
      if schema.is_file() and schema.read_text(encoding='utf-8') != schema_text():
        print('note: schema/board.schema.json is out of date (run: taste schema)', file=sys.stderr)
    case 'fmt':
      path = root / 'board.yaml'
      text = path.read_text(encoding='utf-8')
      formatted = format_board(text)
      if args.check:
        if formatted != text:
          print('board.yaml: not formatted (run: taste fmt)', file=sys.stderr)
          return 1
      elif formatted != text:
        path.write_text(formatted, encoding='utf-8', newline='\n')
        print('formatted board.yaml')
    case 'build':
      out = (args.out or root / 'out').expanduser()
      if out.resolve() == root.resolve():
        print('error: the output folder cannot be the board folder itself', file=sys.stderr)
        return 2
      names = write_out(load_board(root), out)
      shown = 'out/' if args.out is None else str(out)
      print(f'built {len(names)} files in {shown}')
    case 'schema':
      return _schema(root, check=args.check)
    case 'list':
      board = load_board(root)
      for work_id in list_ids(board, kind=args.kind, status=args.status):
        work = board.works[work_id]
        if args.format == 'ids':
          print(work_id)
        else:
          row = [
            work_id,
            work.kind,
            years(work),
            work.status,
            work.tier or '',
            work.title,
          ]
          print('\t'.join(row))
    case 'note':
      body = sys.stdin.read() if args.stdin else args.message
      note = NoteArgs(args.ref, args.at, args.label, args.see, args.date, body)
      return run_note(root, note, env)
    case 'add':
      new = AddArgs(args.kind, args.title, args.year, args.by, args.status, args.tier, args.id)
      return run_add(root, new, env)
  return 0


def _init(root: Path) -> int:
  board = root / 'board.yaml'
  if board.exists():
    print(f'error: there is already a board at {root}', file=sys.stderr)
    return 1
  root.mkdir(parents=True, exist_ok=True)
  (root / 'journal').mkdir(exist_ok=True)
  empty = BoardFile.model_validate({'schema': 1, 'notes': {}})
  board.write_text(dump_board(empty), encoding='utf-8', newline='\n')
  gitignore = root / '.gitignore'
  if not gitignore.exists():
    gitignore.write_text('out/\n', encoding='utf-8', newline='\n')
  _schema(root, check=False, quiet=True)
  print(f'created a board at {root}')
  return 0


def _schema(root: Path, *, check: bool, quiet: bool = False) -> int:
  path = root / SCHEMA_PATH
  text = schema_text()
  current = path.read_text(encoding='utf-8') if path.exists() else None
  if check:
    if current != text:
      print('schema/board.schema.json is out of date (run: taste schema)', file=sys.stderr)
      return 1
    return 0
  if current != text:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8', newline='\n')
    if not quiet:
      print('wrote schema/board.schema.json')
  return 0


def main() -> None:
  try:
    code = run()
    sys.stdout.flush()
  except BrokenPipeError:  # the reader quit early (head, fzf): exit quietly, no traceback
    with contextlib.suppress(OSError, ValueError):
      os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    code = 1
  raise SystemExit(code)
