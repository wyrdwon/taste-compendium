"""Find works in a board: resolve a user-typed reference, and list the closed set."""

from __future__ import annotations

import re

from .board import Board
from .model import sort_key


class RefError(Exception):
  """A reference matched no work, or more than one."""


def _norm(text: str) -> str:
  text = text.casefold().strip()
  for article in ('the ', 'a ', 'an '):
    if text.startswith(article):
      text = text[len(article) :]
      break
  return ' '.join(re.sub(r'\W+', ' ', text).split())


def resolve_ref(board: Board, ref: str) -> str:
  """Resolve `ref` to exactly one work id, or raise RefError (never guesses).

  Tiers, first tier with any match decides: exact id; exact `slug-year` or `slug`;
  exact title; title substring. Titles ignore case, punctuation and a leading article.
  """
  ref = ref.strip()
  if ref in board.works:
    return ref

  key = ref.casefold()
  wanted = _norm(ref)
  if not wanted:
    raise RefError(f'{ref!r} has nothing to match on')

  def by_slug(work_id: str) -> bool:
    rest = work_id.split('/', 1)[1]
    return key in (rest, rest.rsplit('-', 1)[0])

  tiers = (
    [i for i in board.works if by_slug(i)],
    [i for i in board.works if _norm(board.works[i].title) == wanted],
    [i for i in board.works if wanted in _norm(board.works[i].title)],
  )
  for matches in tiers:
    if len(matches) == 1:
      return matches[0]
    if matches:
      shown = ', '.join(matches[:10]) + (' …' if len(matches) > 10 else '')
      raise RefError(f'{ref!r} matches {len(matches)} works: {shown}')
  raise RefError(f'{ref!r} matches no work; list them with: taste list')


def list_ids(board: Board, *, kind: str | None = None, status: str | None = None) -> list[str]:
  """Work ids in view order (title without leading article, then year)."""
  ids = [
    i
    for i, w in board.works.items()
    if (kind is None or w.kind == kind) and (status is None or w.status == status)
  ]
  return sorted(ids, key=lambda i: sort_key(i, board.works[i]))
