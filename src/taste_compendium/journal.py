"""Serialise journal entries. Appending never rewrites what is already in the file."""

from __future__ import annotations

import unicodedata
from typing import Any

from ruamel.yaml.comments import CommentedSeq
from ruamel.yaml.scalarstring import DoubleQuotedScalarString, LiteralScalarString

from .board import dump_node, node
from .model import Entry


def normalize_body(text: str) -> str:
  """Unix newlines, no leading blank lines, no trailing whitespace. Nothing else."""
  lines = text.replace('\r\n', '\n').replace('\r', '\n').split('\n')
  while lines and not lines[0].strip():
    lines.pop(0)
  return '\n'.join(lines).rstrip()


def unsafe_chars(text: str) -> list[str]:
  """Characters yaml cannot carry faithfully (control characters, NEL, line/paragraph
  separators). Tab and newline are fine. Refused rather than silently altered."""
  bad = {
    f'U+{ord(ch):04X}'
    for ch in text
    if ch not in '\t\n' and (unicodedata.category(ch) == 'Cc' or ch in '\u2028\u2029')
  }
  return sorted(bad)


def entry_yaml(entry: Entry) -> str:
  item: dict[str, Any] = {'date': DoubleQuotedScalarString(entry.date)}
  if entry.at:
    item['at'] = entry.at
  if entry.label:
    item['label'] = entry.label
  if entry.see:
    item['see'] = list(entry.see)
  item['body'] = LiteralScalarString(entry.body)
  return dump_node(CommentedSeq([node(item, block=True)]))


def append_entry(old: str, entry: Entry) -> str:
  """`old` plus one entry; `old` is always an exact prefix of the result."""
  new = entry_yaml(entry)
  if not old:
    return new
  if old.endswith('\n\n'):
    return old + new
  return old + ('\n' if old.endswith('\n') else '\n\n') + new
