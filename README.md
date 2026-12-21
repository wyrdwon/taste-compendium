# taste-compendium

Keep the films, series, books, albums, games and paintings you care about in one yaml file, add a
journal of your own notes per work, and render it all to markdown. The command is `taste`.

It is opinionated on purpose: six kinds of work, four statuses (`queued`, `active`, `done`,
`dropped`) and two tiers for finished works (`cut-above`, `notable`). None of that is configurable.
See [SPEC.md](https://github.com/wyrdwon/taste-compendium/blob/main/SPEC.md) for the data model.

## install

Needs Python 3.12 or newer. Linux and macOS are supported; on Windows, use it inside WSL.

```sh
uv tool install taste-compendium
# or
pipx install taste-compendium
```

To install from a checkout instead: `uv tool install .`

## getting started

```sh
taste init                                          # create an empty board
taste add film "Isle of Dogs" 2018 --by "Wes Anderson"
taste add series                                    # no --by: fill in a template in $EDITOR
taste note isle -m "first watch, the score carries it"
taste build                                         # markdown views in out/
```

`add` prints the id it made from the title and year, for example `film/isle-of-dogs-2018`. Ids never
change, so pass `--id` if the generated one is not what you want. `--tier` implies `--status done`.

Everything else is an edit to `board.yaml`: finishing a work means setting `status: done` and a
`tier`. `taste fmt` puts the file back in canonical order, and `taste validate` checks it.

## where the board lives

A board is a folder: `board.yaml`, a `journal/` folder, and generated files. `taste` uses the first
of these:

1. `--root DIR`
2. `$TASTE_ROOT`
3. the per-user data folder: `$XDG_DATA_HOME/taste-compendium` (usually
   `~/.local/share/taste-compendium`) on Linux, `~/Library/Application Support/taste-compendium` on
   macOS

`taste where` prints the folder in use and where that came from. The folder you are in does not
matter, and a missing board is an error: only `taste init` creates one.

The board folder works well as a git repository (`init` writes a `.gitignore` for `out/`). Your
journal is personal writing, so think before pushing it anywhere public, such as a public dotfiles
repository.

## commands

```sh
taste init                 # empty board, journal/, .gitignore, schema for editor completion
taste where                # the board folder in use
taste add KIND [TITLE] [YEAR] [--by NAME]... [--status S] [--tier T] [--id ID]
taste note REF             # append a journal entry, written in $VISUAL or $EDITOR
taste list                 # tab-separated: id kind year status tier title
taste validate             # board.yaml and every journal file
taste fmt [--check]        # canonical board.yaml
taste build [-o DIR]       # markdown views (default: out/ in the board folder)
taste schema [--check]     # refresh schema/board.schema.json after an upgrade
```

`build` only ever deletes files it generated itself (they start with a marker line), so pointing
`-o` at a folder of your own markdown is safe.

## writing notes

```sh
taste note whiplash                             # opens $VISUAL or $EDITOR
taste note severance --at S1E3 --label "..."    # flags pre-fill the front matter
taste note minari -m "one line" --see fight     # no editor
echo "text" | taste note minari --stdin
```

`REF` is an id, a slug, or part of the title; an ambiguous or unknown ref is an error, never a
guess. The editor buffer starts with a small front matter block (`at`, `label`, `see`), then your
prose. Quit without writing any prose to abort. If an entry fails validation the editor reopens with
the error at the top and your text intact; text that could otherwise be lost is kept in
`$XDG_STATE_HOME/taste-compendium/draft.md` (default `~/.local/state`).

`taste note` only appends to `journal/<id>.yaml`; it never rewrites existing entries and never
commits. It refuses control characters, NEL and U+2028/2029 in prose, which yaml cannot carry
faithfully.

## editor completion

`init` writes `schema/board.schema.json` into the board folder, and `board.yaml` points to it, so
editors with the yaml language server complete and check fields as you type. After upgrading
`taste`, run `taste schema`; `taste validate` tells you when it is out of date.

## picking a work with fzf

`taste` has no picker of its own; `taste list` is the set of works as plain text. For example, in
zsh or bash:

```sh
tn() { taste note "$(taste list --format ids | fzf)" "$@"; }
```

(`taste list --status queued --format ids` narrows it. Needs `fzf` on `PATH`.)

## why not `tc`

`taste` was briefly `tc`, but iproute2 ships a `tc` (traffic control) on nearly every Linux system.
If you want the short name, `alias tc=taste` in your shell config hides the system one for your
interactive shells only.

## development

```sh
uv sync
uv run pytest && uv run ruff check . && uv run ruff format --check . && uv run mypy
```
