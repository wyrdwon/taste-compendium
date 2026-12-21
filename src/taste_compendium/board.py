"""Load, validate and format the board and its journal files."""

from __future__ import annotations

import io
import textwrap
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.error import YAMLError
from ruamel.yaml.scalarstring import DoubleQuotedScalarString

from .model import KEY_ORDER, BoardFile, Entry, WorkModel, entry_problems

MODELINE = '# yaml-language-server: $schema=schema/board.schema.json'
_QUOTED_DATE_KEYS = frozenset({'added', 'finished'})


class BoardError(Exception):
  """Raised with every problem found, not just the first."""

  def __init__(self, problems: list[str]) -> None:
    super().__init__('\n'.join(problems))
    self.problems = problems


@dataclass(frozen=True)
class Board:
  root: Path
  works: dict[str, WorkModel]  # sorted by id
  journals: dict[str, list[Entry]]  # work id -> entries in file order

  @property
  def entry_count(self) -> int:
    return sum(len(v) for v in self.journals.values())


# --- yaml plumbing -------------------------------------------------------------------------


def make_yaml() -> YAML:
  y = YAML(typ='rt')  # yaml 1.2 by default: `no` stays a string, dates are not magic
  y.width = 4096
  y.allow_unicode = True
  y.default_flow_style = False
  y.indent(mapping=2, sequence=2, offset=0)
  # write an explicit `null` (the default is an empty value, which hides `ended: null`)
  y.representer.add_representer(
    type(None), lambda r, _: r.represent_scalar('tag:yaml.org,2002:null', 'null')
  )
  return y


def load_yaml_text(text: str, source: str) -> Any:
  try:
    return make_yaml().load(text)
  except YAMLError as exc:
    raise BoardError([f'{source}: {" ".join(str(exc).split())}']) from exc


def plain(obj: Any) -> Any:
  """Commented maps/seqs and ruamel scalar subclasses -> plain python."""
  if isinstance(obj, dict):
    return {k: plain(v) for k, v in obj.items()}
  if isinstance(obj, list):
    return [plain(v) for v in obj]
  if isinstance(obj, bool):
    return obj
  if isinstance(obj, int):
    return int(obj)
  if isinstance(obj, float):
    return float(obj)
  if isinstance(obj, str):
    return str(obj)
  return obj


def _tokens(obj: Any) -> Iterator[str]:
  if obj is None:
    return
  if isinstance(obj, list):
    for item in obj:
      yield from _tokens(item)
  elif hasattr(obj, 'value') and isinstance(obj.value, str):
    yield obj.value


def has_comments(node: Any) -> bool:
  """True if the tree carries a real `#` comment (blank lines do not count)."""
  if isinstance(node, CommentedMap | CommentedSeq):
    ca = node.ca
    tokens = [*_tokens(ca.comment), *_tokens(ca.end)]
    for item in ca.items.values():
      tokens.extend(_tokens(item))
    if any('#' in t for t in tokens):
      return True
    children = node.values() if isinstance(node, CommentedMap) else node
    return any(has_comments(c) for c in children)
  return False


def node(obj: Any, *, block: bool = False) -> Any:
  """Plain python -> ruamel nodes; leaf collections are flow style, the top stays block."""
  if isinstance(obj, dict):
    m = CommentedMap((k, node(v)) for k, v in obj.items())
    if not block and not any(isinstance(v, dict | list) for v in obj.values()):
      m.fa.set_flow_style()
    return m
  if isinstance(obj, list):
    s = CommentedSeq(node(v) for v in obj)
    if not block and not any(isinstance(v, dict | list) for v in obj):
      s.fa.set_flow_style()
    return s
  return obj


def dump_node(value: Any) -> str:
  buf = io.StringIO()
  make_yaml().dump(value, buf)
  return buf.getvalue()


def format_errors(prefix: str, exc: ValidationError) -> list[str]:
  out = []
  for err in exc.errors():
    loc = '.'.join(str(part) for part in err['loc'])
    msg = err['msg'].removeprefix('Value error, ')
    out.append(f'{prefix}{loc}: {msg}' if loc else f'{prefix}{msg}')
  return out


# --- board.yaml ----------------------------------------------------------------------------


def _strip_modeline(text: str) -> str:
  first, sep, rest = text.partition('\n')
  return rest if sep and first.strip() == MODELINE else text


def _parse_board(text: str, source: str, *, reject_comments: bool) -> BoardFile:
  data = load_yaml_text(_strip_modeline(text), source)
  if not isinstance(data, dict):
    raise BoardError([f'{source}: expected a mapping at the top level'])
  if reject_comments and has_comments(data):
    raise BoardError(
      [
        f'{source}: contains comments, which the formatter cannot keep; '
        'move the thought into a journal entry'
      ]
    )
  try:
    return BoardFile.model_validate(plain(data))
  except ValidationError as exc:
    raise BoardError(format_errors(f'{source}: ', exc)) from exc


def parse_board(text: str, source: str = 'board.yaml') -> BoardFile:
  return _parse_board(text, source, reject_comments=False)


def parse_board_strict(text: str, source: str = 'board.yaml') -> BoardFile:
  """Like parse_board, but refuses comments: for callers that rewrite the file."""
  return _parse_board(text, source, reject_comments=True)


def dump_board(bf: BoardFile) -> str:
  chunks: list[str] = []
  for key in sorted(bf.notes):
    raw = bf.notes[key].model_dump(exclude_unset=True)
    ordered = {
      k: DoubleQuotedScalarString(raw[k])
      if k in _QUOTED_DATE_KEYS and isinstance(raw[k], str)
      else raw[k]
      for k in sorted(raw, key=KEY_ORDER.index)
    }
    wrapper = CommentedMap({key: node(ordered, block=True)})
    chunks.append(textwrap.indent(dump_node(wrapper), '  '))
  body = 'notes:\n' + '\n'.join(chunks) if chunks else 'notes: {}\n'
  return f'{MODELINE}\nschema: 1\n{body}'


def format_board(text: str) -> str:
  """Canonical text for board.yaml; refuses input it would have to lose (comments)."""
  return dump_board(parse_board_strict(text))


# --- journal/<id>.yaml ---------------------------------------------------------------------


def parse_journal(text: str, source: str) -> list[Entry]:
  data = load_yaml_text(text, source)
  if data is None:
    return []
  if not isinstance(data, list):
    raise BoardError([f'{source}: expected a list of entries'])
  entries: list[Entry] = []
  problems: list[str] = []
  for i, item in enumerate(plain(data)):
    try:
      entries.append(Entry.model_validate(item))
    except ValidationError as exc:
      problems.extend(format_errors(f'{source}[{i}]: ', exc))
  if problems:
    raise BoardError(problems)
  return entries


def journal_path(root: Path, work_id: str) -> Path:
  return root / 'journal' / f'{work_id}.yaml'


def load_board(root: Path) -> Board:
  path = root / 'board.yaml'
  try:
    text = path.read_text(encoding='utf-8')
  except FileNotFoundError:
    raise BoardError([f'{path}: not found']) from None
  bf = parse_board(text)
  works = {k: bf.notes[k] for k in sorted(bf.notes)}

  problems: list[str] = []
  journals: dict[str, list[Entry]] = {}
  jdir = root / 'journal'
  for p in sorted(jdir.rglob('*.yaml')) if jdir.is_dir() else []:
    wid = p.relative_to(jdir).with_suffix('').as_posix()
    source = p.relative_to(root).as_posix()
    if wid not in works:
      problems.append(f'{source}: no work with id {wid!r} in board.yaml')
      continue
    try:
      entries = parse_journal(p.read_text(encoding='utf-8'), source)
    except BoardError as exc:
      problems.extend(exc.problems)
      continue
    for i, entry in enumerate(entries):
      problems.extend(
        f'{source}[{i}]: {msg}' for msg in entry_problems(wid, works[wid], entry, frozenset(works))
      )
    if entries:
      journals[wid] = entries
  if problems:
    raise BoardError(problems)
  return Board(root=root, works=works, journals=journals)
