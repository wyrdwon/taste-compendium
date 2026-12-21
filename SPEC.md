# taste-compendium: spec

A board is a folder (see the README for how `taste` finds it). One yaml file in it, `board.yaml`, is
the single source of truth for works worth noting. Each entry is a "sticky note" for one work. Your
own writing about a work lives in `journal/<id>.yaml`. Everything under `out/` is generated.

## layout

```
board.yaml                 the only hand-edited structured data
journal/<kind>/<slug>.yaml journal entries for one work; the path mirrors the work's id
schema/board.schema.json   generated (taste init, taste schema), for editor autocomplete
out/                       generated .md views (taste build; gitignored by taste init)
```

## board.yaml

A `schema: 1` line and a `notes` mapping keyed by id, sorted by key, one blank line between notes.
Duplicate ids are a parse error. Comments are not supported: the formatter would have to drop them,
so it refuses files that contain any. Put the thought in a journal entry instead.

### id

`<kind>/<slug>-<year>`: lowercase letters, digits and hyphens, then a 3 to 4 digit year. The id is
immutable once created. Titles and years may be corrected later; the id stays.

### core fields (every kind)

  | field        | required   | meaning                                                                |
  | ---          | ---        | ---                                                                    |
  | `kind`       | yes        | `film` `series` `book` `album` `game` `painting`                       |
  | `title`      | yes        | official english title, original capitalization, article kept          |
  | `year`       | yes        | integer, year of first release or creation                             |
  | `by`         | yes        | list; the primary creator, whose role depends on kind (below)          |
  | `status`     | yes        | `queued` `active` `done` `dropped`                                     |
  | `tier`       | iff `done` | `cut-above` or `notable`                                               |
  | `added`      | yes        | iso date the note was created                                          |
  | `finished`   | no         | `YYYY`, `YYYY-MM` or `YYYY-MM-DD`; first completion, not before `year` |
  | `sort_title` | no         | overrides the sort key                                                 |
  | `ids`        | no         | external ids; `wikidata` everywhere, plus the keys listed per kind     |

Only `done` works carry a tier: a work you have not experienced cannot be ranked.

> Tier meanings are more or less self-explanatory, though do note that 'notable' is still an
> achievement, despite the term's flaccid real-world use as well as its underflattering use here

### collections

`film`, `book` and `game` accept `scope: collection` for a franchise or run kept as one entry. A
collection requires `to` (last year, not before `year`) and `parts` (at least 2) and may list
several people in `by`. `to` and `parts` are rejected on anything that is not a collection.

### kind-specific fields (all optional, unknown fields rejected)

  | kind     | `by` means | extra fields                                                                                         |
  | ---      | ---        | ---                                                                                                  |
  | film     | director   | `language` (original, iso 639-1); `ids.imdb`                                                         |
  | series   | creator    | `seasons` (int or `limited`), `seasons_done`, `ended` (year; `null` means still running); `ids.imdb` |
  | book     | author     | `translator` (list), `read_in` (language); `ids.isbn`                                                |
  | album    | artist     | `release_type`: `album` `ep` `compilation` `live`; `ids.musicbrainz`                                 |
  | game     | developer  | `platforms` (list, played on)                                                                        |
  | painting | painter    | `circa` (bool), `medium`, `held_at`, `seen`: `in-person` or `reproduction`                           |

A series' `year` is its first air year.

## journal

`journal/<id>.yaml` is a list of entries in the order they were written. Entries are your words; no
tool rewrites one (`taste note` only appends), and `taste fmt` does not touch journal files. Keep
the board folder in git if you want a revision history.

  | field   | required | meaning                                                                |
  | ---     | ---      | ---                                                                    |
  | `date`  | yes      | date written, quoted `"YYYY-MM-DD"`                                    |
  | `body`  | yes      | markdown prose, as a literal block (`\|-`)                             |
  | `at`    | no       | component locator; absent means the entry is about the work as a whole |
  | `label` | no       | human name of the component (track title, episode title)               |
  | `see`   | no       | list of other work ids, for comparisons                                |

An entry is allowed on a work of any status. A note on a `queued` work says why it is queued; a note
on a `dropped` work says why it was dropped.

### component grammar (`at`)

  | kind | grammar | example |
  | --- | --- | --- |
  | film | `t[H:]MM:SS` | `t1:12:30` |
  | film, book, game (collection) | `pt<n>`, n is the part index | `pt3` |
  | series | `S<n>` or `S<n>E<m>` | `S1E3` |
  | book | `ch<n>`, `pt<n>` or `p<n>` | `ch7` |
  | album | `tr<n>` | `tr4` |
  | game (single), painting | not used; use `label` |  |

`S<n>` may not exceed an integer `seasons` (or 1 for `limited`); `pt<n>` may not exceed `parts`.
Film timestamps depend on the cut, so give a `label` too.

## validation

Parse-level: duplicate ids, unknown fields. Per record: the tables above. Whole board: id format, id
kind prefix equals `kind`, journal file path matches an existing work, `see` ids exist and are not
the work itself, `at` is valid for the work.

## ordering

Works: sorted by id in the file. In views: casefolded title without a leading the/a/an (or
`sort_title`), then year, then id. Journal entries stay in write order in the file; views sort them.
