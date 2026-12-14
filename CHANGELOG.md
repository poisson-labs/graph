# Changelog

All notable changes to Poisson Graph are written here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[semantic versioning](https://semver.org/).

## Unreleased

### Changed (breaking)

The `poisson-graph` command now uses the exit codes and the line shapes that every Poisson Labs
command line shares: 0 done, 1 refused, 2 wrong arguments, 3 failed, 130 interrupted. A script
that reads the command's exit code, its error lines or `downstream --json` needs to change. The
`/1` documents and the library are unchanged, but for the three functions that are the command
itself: `poisson_graph.cli.main`, `poisson_graph.git.main` and `poisson_graph.downstream.run`
return the new codes. Without `--json`, standard output is byte for byte what 0.1.1 printed.

- `deploy`: a commit that cannot be resolved to one full id exits 1 (was 3).
- `deploy`: a secret variable that is unset or empty exits 1 (was 5).
- `deploy`: a report made and not delivered exits 3 (was 4).
- `downstream`: a name that matches no node exits 0 (was 1).
- `downstream`: a refused setup file, declaration or map file exits 1 (was 3).
- `downstream`: git that could not answer exits 1 (was 4).
- `downstream`: a refused run layer, or a file in a newer format, exits 1 (was 5).
- `downstream --json` prints one `poisson-graph.downstream/1` document, with the envelope under
  `answer`. In 0.1.x `--json` did nothing and the envelope was the whole output. A reader of
  `downstream --json` that took exit 1 to mean "no match, envelope printed" now gets a refusal
  document with no `answer` on exit 1.
- Every error line begins `error: ` (was `poisson-graph: `, `poisson-graph deploy: ` or
  `poisson-graph downstream: `). The interrupt line is
  `stopped  interrupted: ` and what was kept.
- An unexpected failure prints one `error:` line and exits 3 (was a traceback and exit 1). A word
  of the command line that is not UTF-8 text exits 2. A standard output that cannot be written
  exits 3.

### Changed

- **Each `--help` says more.** The help of `poisson-graph`, `deploy` and `downstream` gives a
  description, every option with its default or the words "no default", and an example command.
  It is the same text on every Python version and at every terminal width.
- **A wrong command line points at the help.** Under its `error:` line, a `next:` line names the
  help command to run.

### Added

- **`deploy --json` and the two command documents.** `deploy --json` prints one
  `poisson-graph.deploy/1` document on standard output: a verdict, a sentence, what was
  delivered, and the report line inside it as `record`. `downstream --json` prints
  `poisson-graph.downstream/1` in the same shape. Each also prints a document for a refusal, an
  interrupt and a failure, and nothing when the arguments are wrong. The README lists both, with
  every key and verdict, under "Documents and refusals".
- **`--debug`.** After an unexpected failure, `--debug` prints the traceback on standard error,
  under the `error:` line. It may stand before or after the subcommand.
- **`docs/cli-look.md` and `docs/cli-look-notes.md`** in the source distribution: the
  command-line rules the command follows, and where Graph differs from them.

### Fixed

- A shared part that no running part uses, even through other shared parts, is now `outside`
  rather than `overlay` in `poisson.system_map/1`, so a map that holds one can be planned.
- A span pair whose two ends are the same part of the system is now counted in `refused_pairs`
  instead of being dropped without a count.

## 0.1.2 — 2026-12-08

### Added

- **`poisson_graph.defects`: which changes later needed a repair.** A new subpackage that counts
  repairs from a branch's own history. It reads landings, the entries on a branch's first-parent
  line, and ties each repair to the landing it repaired on one of four bases, each kept and
  counted on its own: a `Repairs #N` line in a pull request (`labeled`), a revert (`revert`), a
  fix that rewrote an earlier landing's lines (`inferred`, only when asked for) and a pair a
  person confirmed (`confirmed`).
  - `parse_repairs(body, *, repo)` reads the `Repairs #N` and `Repairs owner/name#N` lines of a
    pull request body and counts the lines that came close to being one; `fix_signal(title)`
    says whether a title holds a fix word (`FIX_WORDS`).
  - A `Repairs #N` line with more than 9 digits counts as a near miss and gives no ref.
  - `link(landings, *, known, confirmed, inferred, window_days, min_lines)` returns the links
    and the lines that named something and gave no link, each with its reason. Earlier and later
    mean the order on the branch, never the landings' times.
  - `tally(landings, *, linked, as_of, window_days, by)` counts each family of links over all
    landings, by class of files changed, by system map node, or by the caller's own groups. It
    returns counts only: no rate, no interval and no p-value.
  - `escapes(links, *, landings, releases)` finds the repairs of what a release had already
    shipped without them, and counts them per release.
  - The engine is pure: it reads no git, no network, no clock, no environment and no file. Every
    input is an argument, every argument after the first is keyword-only with no default, and
    the same arguments give the same result. It uses the standard library only.
    `import poisson_graph` does not import it, and it adds no command.
- **A new document, `poisson-graph.landings/1`**, the landings of one branch, written by
  `poisson_graph.defects.to_json` and read by `poisson_graph.defects.from_json`. It is the one
  strict Graph document: its reader refuses a key it does not know, at every level, where every
  other reader ignores one. The format has no key for a title, a body or a person's name. The
  README lists it under "Documents and refusals".

### Fixed

- A test of the downstream drivers no longer fails when its rewrite crosses a second.

## 0.1.1 — 2026-12-06

### Changed

- **Help is the same for the command and both subcommands.** `poisson-graph --help`,
  `poisson-graph downstream --help` and `poisson-graph deploy --help` (and `-h` for each) print
  the usage on standard output, write nothing to standard error and exit 0. Before, the top-level
  help and `downstream --help` printed to standard error and exited 2, and `deploy --help` ended
  the process from inside `poisson_graph.cli.main`. The top-level usage names `deploy`,
  `downstream` and `--version`.
- **Ctrl-C ends the command with exit 130.** An interrupt while `poisson-graph` runs, in the
  command itself, `deploy` or `downstream`, now writes one line, `poisson-graph: interrupted`,
  to standard error and exits 130. Before, it printed a Python traceback and the process died
  from the signal. Nothing more is written to standard output after the interrupt.
- **`downstream` says when it found no setup file.** With no `--setup` and no `poisson.toml` in
  the current folder or above it in the checkout, the command's line now says that no setup file
  was found there, instead of "there is no setup file at the path given", since no path was
  given. The refusal is otherwise the same: `SetupError` with the reason `not_found`, exit 3,
  nothing on standard output. With `--setup` naming a missing file, and for
  `downstream(setup=...)` called as a function, the line is unchanged.
- **The README states the command as it ships**: one command, `poisson-graph`, with its two
  subcommands, `deploy` and `downstream`, and `--version`.
- Exit codes and the formats of the `/1` documents are otherwise unchanged in this release: the
  one new code is 130 on Ctrl-C, where there was a traceback.

### Added

- **`poisson_graph.cli.main` is public.** It is the entry point the `poisson-graph` script runs,
  and the module's one public name: `main(argv=None)` takes the words after the command and
  returns the exit code. The README's "What is in it" table lists it.
- **Python 3.14.** The package is tested on and declares Python 3.11 to 3.14. `requires-python`
  stays `>=3.11`, with no upper bound.
- **`python -m poisson_graph`** runs the `poisson-graph` command: the same words give the same
  output and exit code, for when the script is not on `PATH`. `import poisson_graph` does not
  load it.
- **The README lists Graph's documents and refusals.** "What is in it" lists every JSON document
  Graph prints or writes by its schema id, states the rule they follow within a major (only new
  optional keys; readers ignore keys they do not know, at every level), and lists each refusal
  class of `poisson_graph.downstream` with its closed list of reason words.

## 0.1.0 — 2026-12-02

The first release.

### Added

- **The change record and the source interface** (`poisson_graph`). `Change`, `Sighting`,
  `Scope`, `Evidence` and `Pin` are the one record every change source emits. `load_source` finds
  a source by its import path, and `run_poll`, `run_receive`, `run_pin` and `run_evidence` are the
  only way a source is called. Each returns an `Intake`: the changes taken, what was refused and
  why (`Refused.invariant` is `not_taken` or `not_verified`), and an `InstrumentError` when the
  call itself failed. An `InstrumentError` raised while loading a source carries the source's
  import path. `join` makes one change from several sources' reports of it.
  `to_json`, `from_json` and `public` write and read one change per line of JSON; `public` is the
  form that may leave your side. The core uses the standard library only.
- **A kit for adapter authors** (`poisson_graph.testing`): `check_source` runs ten checks
  against a source pointed at a fake of its upstream, and `ScriptedSource` is a source that
  returns what it is scripted with.
- **Change sets** (`poisson_graph.sets`): the changes since an agent was last measured, as one
  fixed list of candidates, with what was rolled back, what could not be placed, and what each
  expected source did not vouch for.
- **Built-in sources.** `poisson_graph.git` has `BranchSource` (movements of a watched branch,
  from the clone's own ref log, in the files format or a reftable), `PipelineSource` (report
  lines a deploy job wrote or pushed, signed) and `GitHubSource` (successful GitHub deployments).
  `poisson_graph.setup` has `SetupSource` (declared prompt, tool-schema, config, index and
  memory files that changed). `poisson_graph.otel` has `TraceSource` and `detect`, which find
  service-version and model changes in observations taken from spans.
- **The system map** (`poisson_graph.map`): what an agent depends on, read from the
  `[depends]` tables of a setup file and from recorded evidence, and a walk from a change to the
  nodes and scenarios it can reach.
- **`poisson-graph deploy`**: a deploy job runs it to report one code deploy as one line, which
  it can append to a file or POST, signed.
- **`poisson-graph --version`** prints the distribution's name and its installed version on one
  line, `poisson-graph 0.1.0`, and exits 0.
- **`poisson-graph downstream`** and `poisson_graph.downstream`: what one change can reach,
  asked by a node's name, by files, by the working tree's uncommitted changes or by a pull
  request read from the local clone. The answer is one JSON document, `poisson.downstream/1`. It
  is worked out from `poisson.toml` and your recorded runs, runs nothing, and opens no network
  connection. The working-tree and pull-request questions need a full clone; a partial clone
  needs git 2.44 or newer and is refused on older git.
- **`poisson_graph.is_identifier`**: the identifier rule every change record follows (1 to 200
  printable ASCII characters, no space), so a caller can check a name before building a record.
- **`poisson_graph.map.check_setup`**: checks a setup file as Graph reads it (`[system] name`,
  the `[depends]` tables and the scenario ids) and returns Graph's own reason it would refuse the
  file, or nothing.
- **`poisson_graph.map.core_paths`**: the paths in one repo whose change reaches every scenario,
  because they hold the agent's own code or code every run depends on, so a tool can tell when
  runs were made on older core code.
- **`poisson_graph.setup.hash_files`**: the version the setup source gives a declared node from
  its files at one commit (their SHA-256, or HMAC-SHA256 under a key, or `absent` when a file is
  missing), so a person or a tool can work out the same version.

Python 3.11, 3.12 and 3.13, tested on macOS and Linux. The git sources and the downstream
questions that read git need git 2.24 or newer.
