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

## Held back: §4.5's row G5

The session's git check found that `git diff-index`, run exactly as §4.5's row G5 writes it and
under §4.5's rule, runs the repo's own clean filter on every tracked file whose recorded time is
not earlier than the second its index was written (git 2.48.1 and Apple git 2.50.1). That is the
state of any checkout right after a clone, a checkout, an add or a commit. The spec says the
command starts no program of the repo's. It is put to Taylor as a yes/no; until it is ruled:

- `repos.py`'s table holds eleven rows. A `diff-index` call is named "G5" whatever its other
  arguments, and is held to the rule (no shell, the environment, the two guards, the root as the
  working folder, full ids), to DWN1.56 (`--ignore-submodules=dirty`, never git's own check inside
  a submodule) and to `--name-only`, `-z` and `--no-renames`. It is not held to its row.
- the builder dates every file it commits or stages in the past, with a new time on each pass,
  so no index entry is racily clean. In that state the spec's commands run nothing, and the
  tests that no planted program runs are frozen in that state.
- the tests of the other state are not in the repository. They are in the vault, beside the
  session's log, with what each does today.

`G5_AS_THE_SPEC_WRITES_IT` in `repos.py` is the row, kept for the ruling's commit.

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
