import pytest

from taste_compendium.board import parse_journal
from taste_compendium.journal import append_entry, normalize_body, unsafe_chars
from taste_compendium.model import Entry

BODIES = [
  'plain',
  'two\nlines',
  'key: value',
  '- item\n- item two',
  '| pipe',
  '> quote',
  '# heading\n---\nrule',
  '  leading spaces',
  'trailing spaces  \nnext',
  'tab\tinside',
  'ünïcode “quotes” — dash 🎬',
  '\'single\' "double"',
  '{flow: [map]}',
  '&anchor *alias !tag',
  '%directive',
  '...\nend marker',
  'null',
  '123',
  'a\n\n\nb',
  'line1\n    indented code\nline3',
  'ends with colon:',
  'x' * 5000,
]


@pytest.mark.parametrize('body', BODIES)
def test_hostile_bodies_round_trip_and_old_text_is_a_prefix(body: str) -> None:
  entry = Entry(date='2026-11-15', body=normalize_body(body), at='S1', see=['film/x-2000'])
  first = append_entry('', entry)
  second = append_entry(first, entry)
  assert second.startswith(first)
  assert parse_journal(second, 'j') == [entry, entry]
  assert second.count('\n\n- date:') == 1  # entries are separated by one blank line


@pytest.mark.parametrize(
  'old', ["- {date: '2026-11-15', body: a}", "- {date: '2026-11-15', body: a}\n"]
)
def test_append_to_files_with_and_without_trailing_newline(old: str) -> None:
  new = append_entry(old, Entry(date='2026-11-16', body='b'))
  assert new.startswith(old)
  assert [e.body for e in parse_journal(new, 'j')] == ['a', 'b']


@pytest.mark.parametrize('text', ['\x07', 'a\x00b', '\x85', '\u2028', '\u2029', '\x1b[0m'])
def test_unsafe_characters_are_found(text: str) -> None:
  assert unsafe_chars(text)


@pytest.mark.parametrize('text', ['tab\there', 'line\nbreak', 'é', '🎬', '“q”', '\u00a0'])
def test_safe_characters_are_left_alone(text: str) -> None:
  assert unsafe_chars(text) == []


def test_normalize_body_only_trims_the_edges() -> None:
  assert normalize_body('\r\n\r\n  first\r\nsecond  \r\n\r\n') == '  first\nsecond'
  assert normalize_body('a  \nb') == 'a  \nb'  # inner trailing spaces survive
  assert normalize_body(' \n\t\n') == ''


def test_entry_layout_is_stable() -> None:
  entry = Entry(date='2026-11-15', body='one\ntwo', at='S1E3', label='x: y', see=['film/a-2000'])
  assert append_entry('', entry) == (
    '- date: "2026-11-15"\n'
    '  at: S1E3\n'
    "  label: 'x: y'\n"
    '  see: [film/a-2000]\n'
    '  body: |-\n'
    '    one\n'
    '    two\n'
  )
