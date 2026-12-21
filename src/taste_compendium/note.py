"""`taste note`: append one journal entry; the prose is written in $VISUAL or $EDITOR.

The editor buffer is a small front matter block (at, label, see) followed by the prose, so
flags are only shorthand. Nothing is written unless the whole result validates, and typed
prose is never lost: after a failed attempt it is kept in a draft file.
"""

from __future__ import annotations

import datetime as dt
import os
import shlex
import subprocess
import sys
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from .board import (
  Board,
  BoardError,
  dump_node,
  format_errors,
  journal_path,
  load_board,
  load_yaml_text,
  parse_journal,
  plain,
)
from .journal import append_entry, normalize_body, unsafe_chars
from .model import (
  Album,
  Book,
  Collectable,
  Entry,
  Film,
  Series,
  WorkModel,
  check_date,
  entry_problems,
)
from .query import RefError, resolve_ref

_META_KEYS = {'at', 'label', 'see'}


@dataclass
class NoteArgs:
  ref: str | None = None
  at: str | None = None
  label: str | None = None
  see: list[str] = field(default_factory=list)
  date: str | None = None
  body: str | None = None  # set by -m / --stdin: no editor


def _err(message: str) -> None:
  print(message, file=sys.stderr)


def at_hint(work: WorkModel) -> str:
  if isinstance(work, Collectable) and work.scope == 'collection':
    return f'pt<n>, n = part index, 1 to {work.parts}'
  if isinstance(work, Film):
    return 't[H:]MM:SS, e.g. t1:12:30'
  if isinstance(work, Series):
    return 'S<n> or S<n>E<m>'
  if isinstance(work, Book):
    return 'ch<n>, pt<n> or p<n>'
  if isinstance(work, Album):
    return 'tr<n>'
  return f'not used for a {work.kind}; use label'


def _scalar(value: str | None) -> str:
  if not value:
    return ''
  return dump_node({'k': value}).removeprefix('k: ').rstrip('\n')


def make_buffer(
  work_id: str,
  work: WorkModel,
  *,
  at: str | None,
  label: str | None,
  see: list[str],
  errors: list[str] | None = None,
  body: str = '',
) -> str:
  lines = [f'# error: {e}' for e in errors or []]
  lines += ['---', f'# work: {work_id} — {work.title} ({work.year})']
  lines.append(f'at: {_scalar(at)}'.rstrip() + f'  # {at_hint(work)}')
  lines.append(f'label: {_scalar(label)}'.rstrip())
  lines.append(f'see: [{", ".join(see)}]')
  lines.append('---')
  return '\n'.join(lines) + '\n' + body


def strip_errors(text: str) -> str:
  """Drop the leading `# error:` lines that a previous attempt put at the top."""
  lines = text.split('\n')
  i = 0
  while i < len(lines) and lines[i].startswith('# error:'):
    i += 1
  return '\n'.join(lines[i:])


def with_errors(text: str, errors: list[str]) -> str:
  return '\n'.join([*(f'# error: {e}' for e in errors), strip_errors(text)])


def parse_buffer(text: str) -> tuple[dict[str, Any], str]:
  """Split the editor buffer into (front matter mapping, normalised prose)."""
  lines = text.replace('\r\n', '\n').replace('\r', '\n').split('\n')
  i = 0
  while i < len(lines) and (not lines[i].strip() or lines[i].startswith('# error:')):
    i += 1
  if i >= len(lines) or lines[i].rstrip() != '---':
    raise ValueError("the buffer must start with a front matter block between two '---' lines")
  close = next((k for k in range(i + 1, len(lines)) if lines[k].rstrip() == '---'), None)
  if close is None:
    raise ValueError("front matter is not closed: add a second '---' line")
  try:
    meta = plain(load_yaml_text('\n'.join(lines[i + 1 : close]), 'front matter')) or {}
  except BoardError as exc:
    raise ValueError(f'front matter is not valid yaml: {exc.problems[0]}') from exc
  if not isinstance(meta, dict):
    raise ValueError('front matter must be a mapping of at, label and see')
  unknown = sorted(set(meta) - _META_KEYS)
  if unknown:
    raise ValueError(f'unknown front matter key(s): {", ".join(map(str, unknown))}')
  return meta, normalize_body('\n'.join(lines[close + 1 :]))


def _text_field(meta: dict[str, Any], key: str) -> str | None:
  value = meta.get(key)
  if value is None:
    return None
  if isinstance(value, int) and not isinstance(value, bool):
    return str(value)
  if not isinstance(value, str):
    raise ValueError(f'{key} must be text')
  return value


def _see_field(meta: dict[str, Any]) -> list[str]:
  value = meta.get('see')
  if value is None:
    return []
  if isinstance(value, str):
    return [value]
  if isinstance(value, list) and all(isinstance(v, str) for v in value):
    return list(value)
  raise ValueError('see must be a list of works')


def build_entry(
  board: Board,
  work_id: str,
  *,
  date: str,
  at: str | None,
  label: str | None,
  see: list[str],
  body: str,
) -> tuple[Entry | None, list[str]]:
  problems: list[str] = []
  refs: list[str] = []
  for ref in see:
    try:
      refs.append(resolve_ref(board, ref))
    except RefError as exc:
      problems.append(f'see: {exc}')
  for name, text in (('body', body), ('label', label or ''), ('at', at or '')):
    bad = unsafe_chars(text)
    if bad:
      problems.append(f'{name} has characters yaml cannot store faithfully: {", ".join(bad)}')
    if name != 'body' and '\n' in text:
      problems.append(f'{name} must be a single line')
  if problems:
    return None, problems
  try:
    entry = Entry(
      date=date, body=body, at=at or None, label=label or None, see=list(dict.fromkeys(refs))
    )
  except ValidationError as exc:
    return None, format_errors('', exc)
  problems = entry_problems(work_id, board.works[work_id], entry, frozenset(board.works))
  return (None, problems) if problems else (entry, [])


def find_editor(env: Mapping[str, str]) -> list[str] | None:
  for var in ('VISUAL', 'EDITOR'):
    value = env.get(var, '').strip()
    if value:
      return shlex.split(value)
  return None


def run_editor(
  editor: list[str], text: str, *, suffix: str = '.md', prefix: str = 'taste-note-'
) -> tuple[int, str]:
  """Open `text` in the editor; returns (exit code, resulting text)."""
  fd, name = tempfile.mkstemp(suffix=suffix, prefix=prefix)
  os.close(fd)
  path = Path(name)
  try:
    path.write_text(text, encoding='utf-8', newline='\n')
    code = subprocess.run([*editor, name], check=False).returncode
    try:
      return code, path.read_text(encoding='utf-8')
    except FileNotFoundError:
      return code, ''
  finally:
    path.unlink(missing_ok=True)


def draft_path(env: Mapping[str, str]) -> Path:
  state = env.get('XDG_STATE_HOME') or str(Path.home() / '.local' / 'state')
  return Path(state) / 'taste-compendium' / 'draft.md'


def save_draft(text: str, env: Mapping[str, str]) -> Path:
  path = draft_path(env)
  path.parent.mkdir(parents=True, exist_ok=True)
  path.write_text(text, encoding='utf-8', newline='\n')
  return path


def _edit_loop(
  board: Board,
  work_id: str,
  args: NoteArgs,
  see: list[str],
  date: str,
  editor: list[str],
  env: Mapping[str, str],
) -> tuple[Entry | None, Path | None]:
  """Edit until the entry validates (-> entry) or the user aborts (-> None).

  Returns (entry, draft). A draft is saved whenever text that is not just the template
  could otherwise be lost: after a failed attempt, and when aborting.
  """
  buffer = make_buffer(work_id, board.works[work_id], at=args.at, label=args.label, see=see)
  draft: Path | None = None
  previous: str | None = None  # the last failed attempt, without its error lines
  while True:
    code, edited = run_editor(editor, buffer)
    entry: Entry | None = None
    problems: list[str] = []
    body = ''
    try:
      meta, body = parse_buffer(edited)
      if body:
        entry, problems = build_entry(
                    board, work_id, date=date, at=_text_field(meta, "at"),
                    label=_text_field(meta, "label"), see=_see_field(meta), body=body,
                )  # fmt: skip
    except ValueError as exc:
      problems = [str(exc)]
    changed = edited != buffer and bool(edited.strip())
    no_progress = previous is not None and strip_errors(edited) == previous
    if code != 0 or not changed or no_progress or (not problems and not body):
      _err('aborted: nothing written' if code == 0 else 'editor exited with an error')
      if changed:
        draft = save_draft(edited, env)
      return None, draft
    if entry is not None:
      return entry, draft
    draft = save_draft(edited, env)
    previous = strip_errors(edited)
    buffer = with_errors(edited, problems)


def _write_entry(root: Path, work_id: str, entry: Entry) -> tuple[Path | None, str]:
  """Append and verify by re-parsing; returns (path, '') or (None, reason). Atomic."""
  path = journal_path(root, work_id)
  source = path.relative_to(root).as_posix()
  old = path.read_text(encoding='utf-8') if path.exists() else ''
  try:
    before = parse_journal(old, source) if old else []
    new = append_entry(old, entry)
    after = parse_journal(new, source)
  except BoardError as exc:
    return None, '; '.join(exc.problems)
  if not (new.startswith(old) and after[:-1] == before and after[-1:] == [entry]):
    return None, 'the entry did not survive a yaml round trip'
  path.parent.mkdir(parents=True, exist_ok=True)
  tmp = path.with_name(path.name + '.tmp')
  tmp.write_text(new, encoding='utf-8', newline='\n')
  os.replace(tmp, path)
  return path, ''


def run_note(root: Path, args: NoteArgs, env: Mapping[str, str]) -> int:
  """Exit codes: 0 written, 1 nothing written (invalid or aborted), 2 usage."""
  board = load_board(root)
  if not args.ref:
    _err('no work given: taste note REF (find one with: taste list)')
    return 2
  try:
    work_id = resolve_ref(board, args.ref)
    see = [resolve_ref(board, s) for s in args.see]
    date = check_date(args.date) if args.date else dt.date.today().isoformat()
  except (RefError, ValueError) as exc:
    _err(f'error: {exc}')
    return 2

  draft: Path | None = None
  entry: Entry | None
  if args.body is not None:
    entry, problems = build_entry(
            board, work_id, date=date, at=args.at, label=args.label, see=see,
            body=normalize_body(args.body),
        )  # fmt: skip
    for problem in problems:
      _err(f'error: {problem}')
  else:
    editor = find_editor(env)
    if editor is None:
      _err('error: no editor: set $VISUAL or $EDITOR, or pass -m / --stdin')
      return 2
    entry, draft = _edit_loop(board, work_id, args, see, date, editor, env)
  if entry is None:
    if draft is not None:
      _err(f'your text is kept in {draft}')
    return 1

  path, reason = _write_entry(root, work_id, entry)
  if path is None:
    draft = save_draft(entry.body, env)
    _err(f'error: {reason}; nothing written; your text is kept in {draft}')
    return 1
  if draft is not None:
    draft.unlink(missing_ok=True)
  print(f'appended entry to {path.relative_to(root).as_posix()}')
  return 0
