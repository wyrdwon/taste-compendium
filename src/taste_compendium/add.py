"""`taste add`: put one new work on the board.

With `--by` every required field comes from flags and nothing opens. Otherwise the editor
opens a yaml template for the kind, pre-filled from whatever flags were given. The id is made
from the title and year unless one is given, and it is printed, because it can never change.
"""

from __future__ import annotations

import datetime as dt
import os
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel, TypeAdapter, ValidationError

from .board import (
  BoardError,
  dump_board,
  format_errors,
  load_board,
  load_yaml_text,
  parse_board_strict,
  plain,
)
from .model import (
  ID_RE,
  KEY_ORDER,
  Album,
  BoardFile,
  Book,
  Film,
  Game,
  Painting,
  Series,
  Work,
)
from .note import _err, _scalar, find_editor, run_editor, save_draft, strip_errors, with_errors

KIND_MODELS: dict[str, type[BaseModel]] = {
  'film': Film,
  'series': Series,
  'book': Book,
  'album': Album,
  'game': Game,
  'painting': Painting,
}
_REQUIRED = ('kind', 'title', 'year', 'by', 'status')
_WORK = TypeAdapter(Work)


@dataclass
class AddArgs:
  kind: str
  title: str | None = None
  year: int | None = None
  by: list[str] = field(default_factory=list)
  status: str | None = None
  tier: str | None = None
  id: str | None = None


def slugify(title: str) -> str:
  """'Dylan & Zoey' -> 'dylan-and-zoey', 'Amélie' -> 'amelie'. Empty if nothing latin is left."""
  text = unicodedata.normalize('NFKD', title.replace('&', ' and '))
  text = ''.join(ch for ch in text if not unicodedata.combining(ch)).casefold()
  return '-'.join(re.findall(r'[a-z0-9]+', text))


def make_id(kind: str, title: str, year: int) -> str | None:
  slug = slugify(title)
  return f'{kind}/{slug}-{year}' if slug else None


def optional_fields(kind: str) -> list[str]:
  model = KIND_MODELS[kind]
  names = [n for n in model.model_fields if n not in _REQUIRED and n not in ('tier', 'added')]
  return sorted(names, key=KEY_ORDER.index)


def make_template(args: AddArgs) -> str:
  lines = [
    f'# a new {args.kind} for the board: save to add it, quit without saving to abort',
    '# id: left empty, it is made from title and year; it can never change later',
    f'id: {_scalar(args.id)}'.rstrip(),
    f'kind: {args.kind}',
    f'title: {_scalar(args.title)}'.rstrip(),
    f'year: {args.year or ""}'.rstrip(),
    f'by: [{", ".join(_scalar(b) for b in args.by)}]',
    f'status: {args.status or "queued"}',
  ]
  if args.tier:
    lines.append(f'tier: {args.tier}')
  else:
    lines.append('# tier: cut-above or notable, only when status is done')
  lines.append(f'# optional: {", ".join(optional_fields(args.kind))}')
  return '\n'.join(lines) + '\n'


def fields_from_args(args: AddArgs) -> dict[str, Any]:
  fields: dict[str, Any] = {'kind': args.kind}
  if args.title is not None:
    fields['title'] = args.title
  if args.year is not None:
    fields['year'] = args.year
  fields['by'] = list(args.by)
  fields['status'] = args.status or ('done' if args.tier else 'queued')
  if args.tier:
    fields['tier'] = args.tier
  if args.id:
    fields['id'] = args.id
  return fields


def parse_template(text: str) -> dict[str, Any]:
  try:
    data = plain(load_yaml_text(text, 'template'))
  except BoardError as exc:
    raise ValueError(f'not valid yaml: {exc.problems[0]}') from exc
  if not isinstance(data, dict):
    raise ValueError('the template must stay a mapping of fields')
  return {k: v for k, v in data.items() if v not in (None, '')}


def _clean(messages: list[str], work_id: str, kind: str) -> list[str]:
  out = []
  for m in messages:
    for prefix in (f'notes.{work_id}.{kind}.', f'notes.{work_id}.', f'{kind}.', f'{kind}: '):
      m = m.removeprefix(prefix)
    out.append(m)
  return out


def check_work(fields: dict[str, Any], board: BoardFile, today: str) -> tuple[str, BoardFile]:
  """(work id, board with the work added) or ValueError carrying every problem."""
  fields = dict(fields)
  given_id = fields.pop('id', None)
  fields.setdefault('added', today)
  kind = fields.get('kind')
  try:
    work = _WORK.validate_python(fields)
  except ValidationError as exc:
    raise ValueError('\n'.join(_clean(format_errors('', exc), '', str(kind)))) from exc
  if given_id is not None:
    work_id = str(given_id)
    if not ID_RE.fullmatch(work_id) or not work_id.startswith(f'{work.kind}/'):
      raise ValueError(f'id {work_id!r} must look like {work.kind}/<slug>-<year>')
  else:
    made = make_id(work.kind, work.title, work.year)
    if made is None:
      raise ValueError(f'cannot make an id from the title {work.title!r}: set id yourself')
    work_id = made
  if work_id in board.notes:
    old = board.notes[work_id]
    raise ValueError(f'{work_id} is already on the board ({old.title}, {old.year}); set another id')
  notes = {k: v.model_dump(exclude_unset=True) for k, v in board.notes.items()}
  notes[work_id] = work.model_dump(exclude_unset=True)
  return work_id, BoardFile.model_validate({'schema': 1, 'notes': notes})


def _write_board(path: Path, expected: str, new: str) -> str:
  """Atomic write; refuses when the file changed since `expected` was read."""
  if path.read_text(encoding='utf-8') != expected:
    return 'board.yaml changed on disk while the work was being added'
  tmp = path.with_name(path.name + '.tmp')
  tmp.write_text(new, encoding='utf-8', newline='\n')
  os.replace(tmp, path)
  return ''


def run_add(root: Path, args: AddArgs, env: Mapping[str, str]) -> int:
  """Exit codes: 0 added, 1 nothing written (invalid, duplicate or aborted), 2 usage."""
  load_board(root)  # the whole board must be valid before it is rewritten
  path = root / 'board.yaml'
  text = path.read_text(encoding='utf-8')
  board = parse_board_strict(text)
  today = dt.date.today().isoformat()

  if args.by:
    try:
      work_id, new_board = check_work(fields_from_args(args), board, today)
    except ValueError as exc:
      for problem in str(exc).split('\n'):
        _err(f'error: {problem}')
      return 1
    draft_text: str | None = None
  else:
    editor = find_editor(env)
    if editor is None:
      _err('error: no editor: set $VISUAL or $EDITOR, or give every field with flags (--by)')
      return 2
    result = _edit_loop(args, board, today, editor, env)
    if result is None:
      return 1
    work_id, new_board, draft_text = result

  reason = _write_board(path, text, dump_board(new_board))
  if reason:
    kept = save_draft(draft_text or make_template(args), env)
    _err(f'error: {reason}; nothing written; your text is kept in {kept}')
    return 1
  print(f'added {work_id}')
  return 0


def _edit_loop(
  args: AddArgs, board: BoardFile, today: str, editor: list[str], env: Mapping[str, str]
) -> tuple[str, BoardFile, str] | None:
  buffer = make_template(args)
  previous: str | None = None
  while True:
    code, edited = run_editor(editor, buffer, suffix='.yaml', prefix='taste-add-')
    changed = edited != buffer and bool(edited.strip())
    no_progress = previous is not None and strip_errors(edited) == previous
    if code != 0 or not changed or no_progress:
      _err('aborted: nothing written' if code == 0 else 'editor exited with an error')
      if changed:
        _err(f'your text is kept in {save_draft(edited, env)}')
      return None
    try:
      work_id, new_board = check_work(parse_template(edited), board, today)
    except ValueError as exc:
      previous = strip_errors(edited)
      buffer = with_errors(edited, str(exc).split('\n'))
      continue
    return work_id, new_board, edited
