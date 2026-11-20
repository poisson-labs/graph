# The kit of DWN1's frozen tests

Frozen by Session A on branch `dwn1-a` (2026-11-20). Session B changes none of it. The spec is
`Change Attribution — Spec DWN1 Downstream`, as revised on 2026-11-20, with all three of its
rulings sections. The session's log is `log/dwn1-a/README.md` in the vault.

| file | what it is |
|---|---|
| `build.py` | `D()`, the lazy door to `poisson_upstream_downstream`, so a missing package fails the test that needs it and nothing fails at collection; `G()`, GR1's module; the fixtures' readers; `ask(...)`, the one way a test calls `downstream`, with the suite's usual values for what a test does not vary; `command(...)`, the console script's dispatcher in a fresh interpreter; a small TOML writer for generated declarations |
| `reference.py` | what an answer must be. The map and the walk are GR1's own functions called directly, which is what DWN1.1 compares with. Everything DWN1 adds is worked out a second time from plain values: the home checkout's name, `granted`, the run layer's bytes, the stale time, `asked`, `layer`, every count (from the walk's and the map's JSON), `declared`, the envelope's text and id. It imports nothing of the package under test |
| `repos.py` | `World` and `Repo`: temporary git repositories built from the recipes under `tests/fixtures/downstream/repos/`; the programs planted in them; the stand-in `git` that writes down every call and then runs the real one (and can report another version); §4.5's table and rule as patterns; the oracles that run no git (a commit's files and parents are written down as the commit is made) |
| `surface.json` | the spec's §10: the 28 public names, the 8 constants with their values, each object's fields, each function's parameters, the errors and their reason words, the keys of §9's documents in their order, the command's exits, defaults and options |

## How a test reads back which paths an ask found

`more/solo.toml` and `more/trio.toml` give every node `paths` of its own. A changed path outside
them is an unmatched path, and GR1's walk lists it by name in `walk.input.unmatched_paths`. So a
working-tree or pull-request test reads the exact set of paths from the answer itself.

## Rows G5 and G5a: held back by Session A, frozen 2026-11-20

The session's git check found that `git diff-index`, run exactly as §4.5's row G5 was first
written and under §4.5's rule, runs the repo's own clean filter on every tracked file whose
recorded time is not earlier than the second its index was written (every git tried, 2.24.0 to
2.50.1). That is the state of any checkout right after a clone, a checkout, an add or a commit.
Taylor ruled on 2026-11-20 that tracked changes are read with the repo's filters switched off
for that one call, and the spec's §4.5 and DWN1.23 were revised:

- `repos.py`'s table holds thirteen rows. **G5a** lists the folder's filter drivers. **G5** is
  `diff-index` as before, after `-c filter.<name>.clean= -c filter.<name>.process= -c
  filter.<name>.required=false` for each driver, the names sorted, each once. `which_row` names
  the row a call is. `which_command`, which the tests frozen first use, answers "G5" for both
  calls, so those tests still name twelve commands and none of them changed (ruling 2 on the
  filter fix). `filters_broken` holds one ask's calls to the rule: every G5 after a G5a in the
  same folder, its settings exactly that folder's drivers, and no setting on any other command.
- **A driver whose name holds `=`** cannot be switched off, because git cuts `-c` at the first
  `=`. Where G5a names one, no G5 is run in that folder: `RepoError`, `git_failed`, for a repo
  that is read, and a submodule's path counted as changed (ruling 1 on the filter fix).
- the builder still dates every file it commits or stages in the past, with a new time on each
  pass, so no index entry is racily clean, and the tests frozen first are in that state. The
  tests of the other state are at the end of `test_dwn1_git_calls.py`. They build with
  `racy=True` and then call `Repo.unsettle`, which dates the index file earlier than any file,
  so every entry is racily clean whatever second the builder ran in. A control there shows the
  state bites: row G5 as first written leaves the planted filter's mark.
- `World.process_filter` plants a long-running filter process that works. `World.plant` is as
  Session A left it, with a clean filter and no filter process.

## Readings the tests are frozen under

They are listed in full, each with the ruling it rests on, in the session's log ("Every reading
of the spec"). The ones a builder meets first:

- **Bytes.** The envelope is `json.dumps` of the keys before `receipt` (GR1's separators, ASCII
  with escapes), then `, "receipt": `, `, "walk": ` and `, "map": ` with each GR1 text as it is.
  The id is GR1 §11.1's rule over that text.
- **`asked`.** `unplaced` is `[]` when there is none. `repos` entries are sorted by name. With a
  map file `environment` and `as_of` are `null`, and `declared` on a repo's entry means some node
  has that repo. For a pull request every repo but its own reads `other_repo`, known or not.
- **`layer`.** `runs` is the runs counted in the file, `scenarios` the distinct scenario ids in
  it, `since` and `last_at` its first and last run times. With a map file they are over its rows.
- **`counts`.** `statuses` and `changed` count each changed node once, as the receipt does.
  `scenarios.classified` is the walk's `connected`. `with_runs` is over the walk's scenarios.
- **`declared`.** A mapping from a node's id to the table's `cited`, sorted, its keys sorted.
- **Errors.** A wrong argument is `ValueError` or `TypeError` and never one of the package's own
  errors. A reader's refusal of an envelope may be GR1's `InvalidMap` or any `ChangeError`.
- **Left to the builder:** the types of the values inside `Asked`, `LayerUse` and `Tally` beyond
  what `to_json` writes; the words of every error line; the id an `Answer` carries when it was
  read from a text with a key this version does not know.
