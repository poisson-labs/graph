# The kit of the downstream tests

Shared by `tests/test_dwn1_*.py`, the tests of `poisson_graph.downstream` (the downstream
function and command).

| file | what it is |
|---|---|
| `build.py` | `D()`, the lazy door to `poisson_graph.downstream`, so a missing package fails the test that needs it and nothing fails at collection; `G()`, the system map's module; the fixtures' readers; `ask(...)`, the one way a test calls `downstream`, with the suite's usual values for what a test does not vary; `command(...)`, the console script's dispatcher in a fresh interpreter; a small TOML writer for generated declarations |
| `reference.py` | what an answer must be. The map and the walk are the system map's own functions called directly, which is what DWN1.1 compares with. Everything the package adds is worked out a second time from plain values: the home checkout's name, `granted`, the run layer's bytes, the stale time, `asked`, `layer`, every count (from the walk's and the map's JSON), `declared`, the envelope's text and id. It imports nothing of the package under test |
| `repos.py` | `World` and `Repo`: temporary git repositories built from the recipes under `tests/fixtures/downstream/repos/`; the programs planted in them; the stand-in `git` that writes down every call and then runs the real one (and can report another version); the table of git commands and the git-environment rule as patterns; the oracles that run no git (a commit's files and parents are written down as the commit is made) |
| `surface.json` | the public surface: the 28 public names, the 8 constants with their values, each object's fields, each function's parameters, the errors and their reason words, the keys of the envelope's documents in their order, the command's exits and defaults |

## How a test reads back which paths an ask found

`more/solo.toml` and `more/trio.toml` give every node `paths` of its own. A changed path outside
them is an unmatched path, and the walk lists it by name in `walk.input.unmatched_paths`. So a
working-tree or pull-request test reads the exact set of paths from the answer itself.

## Rows G5a, G5 and G5b: tracked changes are read with the repo's filters switched off

Tracked changes are read with two questions. **G5**, `git diff-index --cached`, compares the
commit with the index and opens no file of the work tree. **G5b**, `git ls-files --modified
--deleted`, compares the index with the files on disk. Run with no filter settings under the
git-environment rule, G5b runs the repo's own clean filter on every tracked file that git has
to read: one whose recorded time is not earlier than the second its index was written (the
state of any checkout right after a clone, a checkout, an add or a commit), and one whose time
is not the one recorded (every file of a checkout that was copied). So G5b is run with the
repo's filters switched off for that one call:

- `repos.py`'s table holds fourteen rows. **G5a** lists the folder's filter drivers. **G5** is
  given no setting. **G5b** comes after `-c filter.<name>.clean= -c filter.<name>.process= -c
  filter.<name>.required=false` for each driver, the names sorted, each once. `which_row` names
  the row a call is. `which_command` answers "G5" for all three calls, so the tests that use it
  name twelve commands. `filters_broken` holds one ask's calls to the rule: every G5 after a
  G5a in the same folder, every G5b after a G5 there, G5b's settings exactly that folder's
  drivers, and no setting on any other command.
- **A driver whose name holds `=`** cannot be switched off, because git cuts `-c` at the first
  `=`. Where G5a names one, neither G5 nor G5b is run in that folder: `RepoError`,
  `git_failed`, for a repo that is read, and a submodule's path counted as changed.
- the builder dates every file it commits or stages in the past, with a new time on each
  pass, so no index entry is racily clean, and most tests are in that state. The
  tests of the other state are at the end of `test_dwn1_git_calls.py`. They build with
  `racy=True` and then call `Repo.unsettle`, which dates the index file earlier than any file,
  so every entry is racily clean whatever second the builder ran in. A control there shows the
  state bites: row G5b with no filter settings leaves the planted filter's mark.
- `World.process_filter` plants a long-running filter process that works. `World.plant`
  plants a clean filter and no filter process.
- `index.py` makes the copy of a checkout that `cp -R` makes, lists the tracked files whose
  time is not the one the index recorded, and works out a second time which paths differ
  between a commit and the index, between the index and the files, and between the commit and
  the files, from `ls-tree`, `ls-files --stage` and the directory. `test_downstream_git_read.py`
  holds the read to it, in a checkout as built and in a copy.

## What the tests hold the package to

The points a reader meets first:

- **Bytes.** The envelope is `json.dumps` of the keys before `receipt` (the system map's separators, ASCII
  with escapes), then `, "receipt": `, `, "walk": ` and `, "map": ` with each embedded text as it is.
  The id is the first 16 hexadecimal characters of the SHA-256 of that text with its id empty.
- **`asked`.** `unplaced` is `[]` when there is none. `repos` entries are sorted by name. With a
  map file `environment` and `as_of` are `null`, and `declared` on a repo's entry means some node
  has that repo. For a pull request every repo but its own reads `other_repo`, known or not.
- **`layer`.** `runs` is the runs counted in the file, `scenarios` the distinct scenario ids in
  it, `since` and `last_at` its first and last run times. With a map file they are over its rows.
- **`counts`.** `statuses` and `changed` count each changed node once, as the receipt does.
  `scenarios.classified` is the walk's `connected`. `with_runs` is over the walk's scenarios.
- **`declared`.** A mapping from a node's id to the table's `cited`, sorted, its keys sorted.
- **Errors.** A wrong argument is `ValueError` or `TypeError` and never one of the package's own
  errors. A reader's refusal of an envelope may be the system map's `InvalidMap` or any `ChangeError`.
- **Not held by the tests:** the types of the values inside `Asked`, `LayerUse` and `Tally` beyond
  what `to_json` writes; the words of every error line; the id an `Answer` carries when it was
  read from a text with a key this version does not know.
