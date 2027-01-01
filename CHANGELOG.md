# Changelog

All notable changes to Poisson Graph are written here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[semantic versioning](https://semver.org/).

## Unreleased

### Fixed

- `poisson_graph.from_json` raises `InvalidChange`, and `poisson_graph.sets.from_json` raises
  `InvalidChangeSet`, for a format version of more than 4,300 digits, which Python does not read.
  Both raised a bare `ValueError` in Python's own words. The sentence is the one for a `schema` that
  is not the format's, as the readers of the map, the answer and the run layer say already. A
  version that can be read is answered as before.
- `poisson-graph downstream --min-runs` with a number of more than 4,300 digits says `--min-runs has
  more digits than can be read`. It printed Python's own words, which tell the reader to raise a
  limit inside Python. The exit code is 2, as before.
- The GitHub source refuses a time with an offset past 59 minutes or seconds, and one at either end
  of the calendar that has no equal in UTC, with the sentence of a time that could not be read. It
  took `+01:90` for `+02:30` and reported a deployment at another time, and the other ended in an
  error that did not say what was wrong. GitHub writes its times with a `Z`, and those are read as
  before.

## 0.2.7 — 2026-12-30

**Five things here can reach a script or a file that worked with 0.2.6.** Under `--json`, the
`sentence` of an answer says so when no scenario was looked at.
`poisson_graph.downstream.from_json` refuses an answer whose receipt lacks a part of its format,
which no answer that Graph wrote does. `poisson-graph downstream -- --help` asks about a node named
`--help`. An offset such as `+01:90` is refused, where it was taken for another time and
`poisson-graph deploy --at` wrote a record with that time in it. And some wrong inputs that ended in
exit 2 or 3 now end in 1 or 2. Each is described below.

### Fixed

- `poisson-graph downstream` no longer names a service for a file that is not in it, where a byte
  of the file's path is not UTF-8. The answer writes U+FFFD for such a byte, and the path was looked
  up as it is written. So with a service in a folder whose own name holds U+FFFD, a file of another
  folder whose name is written the same was placed on that service. A path is now placed by the
  name it has, for `--file`, `--working-tree`, `--pr` and a pair given from Python, and U+FFFD is
  only what the answer shows. A file with such a name in a folder a node does hold is placed on
  that node, as before. The two ids of a walk that was wrong this way, the walk's and its
  receipt's, change once.
- `poisson_graph.downstream.write_layer` is safe when two calls write one run layer at the same
  time. Both wrote through a temporary file of the same name when they were in one process, or in
  two that had the same process id. So a layer cut short could be put in place, a call could return
  the id of a layer it had not written, and a call could fail because its file was gone. Each call
  now has a temporary file of its own that no other can open. Two calls that both make the layer's
  folder no longer fail either: the second could be told that the folder holds other things, or
  that it exists. A call that is stopped leaves the old layer whole and no temporary file.
- `poisson-graph downstream --map` gives an answer that can be read back when the stored map holds a
  field this version does not know. Such a map is read, and is written without the field, so its id
  changes; the walk and the receipt named the id it was read with, and `from_json` refused the whole
  answer. All three now name the map as the answer writes it. The same holds for an answer that is
  read and written again. An answer from a map without such a field is unchanged, and a map read and
  written on its own still carries the id of the text it was read from.
- `poisson-graph downstream` refuses two kinds of time it took, or failed on, for `--as-of` and
  `--core-changed-at`. An offset whose minutes or seconds pass 59, such as `+01:90`, was read as
  another offset, here `+02:30`. A time at either end of the calendar that has no equal in UTC,
  such as `9999-12-31T23:59:59-01:00`, ended in exit 3, the exit of a failure inside the command.
  Both are now a wrong argument: exit 2, with the line for a time that is not one.
- `poisson-graph deploy --at` refuses the same two kinds of time. `--at 2026-01-01T02:00:00+01:90`
  exited 0 and wrote a record that says `2025-12-31T23:30:00Z`, on standard output, to the file of
  `--out` and to the URL of `--to`. A time at either end of the calendar that has no equal in UTC
  ended in exit 3. Both now end in exit 2 with `--at is not an ISO 8601 time`, and no record is
  written anywhere.
- `poisson-graph downstream` answers a setup file whose `repo` is no text, such as `repo = ["app"]`,
  as a declaration that is refused, with or without `--here`: exit 1, the sentence `[depends.bot],
  repo: the repo's name does not meet the name rule`, and the document under `--json`. Without
  `--here` it was a wrong argument: exit 2, `unhashable type: 'list'`, and no document. From Python,
  `downstream` raises `InvalidMap` there, where it raised `TypeError`.
- `poisson_graph.downstream.from_json` reads the receipt inside an answer by the receipt's whole
  format. An answer whose receipt lacked a key, or held a `door` that is none, was read as good; it
  is now refused with `InvalidMap`, as is one with a value of the wrong kind. A key the format does
  not have is still ignored. Every answer that Graph wrote, in any version, loads as before.
- `poisson_graph.map.check_setup` returns a problem, and `core_paths` raises `InvalidMap`, for a
  setup file with a number of more than 4,300 digits, which Python does not read. Both raised a
  bare `ValueError`. Such a line in a citation gets the sentence of a citation that is not
  `repo:path:line`; such a number anywhere else gets `the setup file is not TOML`. `poisson-graph
  downstream` refuses the file in the same words with exit 1, where it said the arguments were
  wrong and ended in exit 2.
- `poisson_graph.map.check_setup` returns a problem, and `core_paths` raises `InvalidMap`, for a
  setup file whose values are nested deeper than Python follows, some hundreds of lists or tables
  one inside another. Both raised `RecursionError`. The words are `the setup file is not TOML`, and
  `poisson-graph downstream` refuses the file with them and exit 1, where it ended in exit 3.
- `poisson_graph.map.from_json` raises `InvalidMap` for a stored map with a citation whose line has
  more than 4,300 digits, with the sentence of a citation that is not `repo:path:line`. It raised a
  bare `ValueError`. `poisson-graph downstream --map` refuses such a file with exit 1, where it said
  the arguments were wrong and ended in exit 2.
- `poisson-graph downstream -- --help` asks about a node named `--help`, as `-- -h` does about one
  named `-h`. After a lone `--` every word is a name; the two printed the help and exited 0, so such
  a node could not be asked about. Anywhere before it they still print the help.
- The `sentence` of `poisson-graph downstream --json` says so when no scenario was looked at, which
  is when nothing that changed reaches the agent on the map: `1 changed node; no scenario was
  looked at`, as the first line at a terminal does since 0.2.6. It read `1 changed node; 0 of 3
  scenarios reached, 0 unknown`, which a program that reads the sentence alone takes for an
  all-clear. No key and no count of the document changes.
- At a terminal whose encoding lacks a character of a name, the plain lines of `poisson-graph
  downstream` keep to the terminal's width. Such a character is written as an escape, such as
  `\xe9`, and the lines were wrapped before that, so a line could pass the edge. The escape is now
  written first. At a terminal that writes UTF-8 every line is as it was.
- At a terminal, `poisson-graph downstream` says when the name given with `--here` is no repo of the
  map. Every file of the checkout is then on no node, and the `incomplete` line said that and not
  why. It now goes on: `; the map has no repo named box, it has: harbor`. The JSON is unchanged.

### Documentation

- The README says what the two asks that use git can move under `.git`. It said that nothing there
  is written. No content changes, but git may freshen the time of its own shared index file, which a
  checkout with `core.splitIndex` has. What the command does is unchanged.
- The README's first run writes `answer.json` beside the repository and not in it. The page's own
  file was an uncommitted change on no node of the map, so the next answer on the page opened with
  an `incomplete` line that the page did not speak of.
- The README says above the install lines that Graph needs Python 3.11 or later, and that the one
  macOS ships is older. With that Python, `pip` says only that it finds no version to install.
- The README says that an `incomplete` line comes right under the verdict line. It said that the
  line comes first.

## 0.2.6 — 2026-12-29

**Three things here can reach a script or a setup file that worked with 0.2.5:** a `note:` line on
standard error beside an answer, new words in seven refusals, and a setup file that names a drive
letter behind a dot, such as `./C:/agent`, which is now refused. Each is described below.

### Changed

- **At a terminal, `poisson-graph downstream` prints its answer as a few plain lines** in place
  of one line of JSON: a verdict line, then what was asked, what changed, what it reaches, and
  each group of scenarios (reached, not reached, not known) with the reason in plain words. When
  something could not be placed or read (a changed file on no node of the map, a file in no repo
  the command was told of, a repo that was not read), an `incomplete` line comes first and says
  what was left out. A name that matches no node prints `no match`, the nearest names and what
  is on the map. The lines wrap to the terminal's width, hold no colour and no escape sequence,
  and are for a person: they may gain or change a line in any release.
- **At a terminal the first line says so when no scenario was looked at**, which is when
  `walk.connected` is false on a map that has scenarios: `1 changed node; no scenario was looked
  at`. The `sentence` of the `--json` document for the same ask is as before, `1 changed node; 0 of
  3 scenarios reached, 0 unknown`.
- **For a script, an answer is unchanged.** Sent to a pipe or a file, standard output is the
  same `poisson.downstream/1` line, byte for byte, and under `--json` it is the same
  `poisson-graph.downstream/1` document, at a terminal too. No exit code changes and no document
  gains or loses a key. Only standard output is asked whether it is a terminal, and no option
  and no environment variable changes the form.
- **One `note:` line on standard error where a name or a file given matches nothing.** A
  misspelled node name, or a file on no node of the map or in no repo the command was told of,
  still exits 0. Where the plain lines are not printed (a pipe, a file, or `--json`), standard
  error now holds one `note:` line that says where in the answer to look. It was empty before,
  so a script that takes any word on standard error for a failure will see it. The note names
  nothing that was given.
- **Seven refusal lines say what is wrong, or what to add.** Each keeps its exit code, its class
  and its reason word.
  - A word in an option's place that is no option: `an option is not one of this command's; see
    the usage` is now `an option given is not one of downstream's`, followed where the command
    can tell by the nearest options, or by `a node is asked about by its name alone, with no
    --service before it`. A flag given a value gets `an option given takes no value: --json`.
    The word that was typed is never printed.
  - An abbreviated option: the same `an option is not one of this command's; see the usage` is
    now `an option given is not one of downstream's; options are written in full:
    --working-tree`.
  - `--kind` with a word that is no kind of change: `the arguments are not right: the change kind
    is not one of the change record's kinds` is now `--kind is not a kind of change; the kinds
    are: code_deploy, config, flag, index, memory, model, prompt, tool_schema`. The help lists
    them too.
  - No setup file: `no setup file was found in the current folder or above it in the checkout`
    is now `no setup file (poisson.toml) was found in the current folder or above it in the
    checkout`, with a `next:` line that names the help. The help says where to start.
  - A table joined to nothing: `a service must serve a tool or be an end of at least one edge`
    is followed by what to add, `; give it tools, or list it under calls in the table that calls
    it`, with words of their own for a job, a memory and an index.
  - A key a table may not carry: `a table of kind service may not carry this key` is followed by
    `; it may carry: ` and the keys a table of that kind may carry.
  - A key a table lacks: `a table of kind service must carry this key` is followed by `; it must
    carry: ` and the keys a table of that kind must carry.
- **What a program can see of those lines.** Under `--json`, a refusal's `sentence` follows its
  line, and the `next` of the refusal for a missing setup file holds `poisson-graph downstream
  --help` where it was empty. `poisson_graph.map.check_setup` returns the three longer sentences
  of the setup file, and `InvalidMap` carries them. A reader that matches on the class and the
  reason is not affected. One that compares a whole line is.
- `poisson-graph downstream --working-tree` reads tracked changes with two git commands in place
  of one: `git diff-index --cached`, the commit against git's index, then
  `git ls-files --modified --deleted`, the index against the files on disk. Both only read: no
  filter and no hook of the repo's is started, and nothing under `.git` is written. For a file
  whose time on disk moved, git now reads the file and compares its bytes, so an ask in a large
  checkout that was copied takes longer than it did.

### Fixed

- A copied checkout no longer reads as wholly changed. After `cp -R`, an unpacked archive or a
  restore from a backup, `poisson-graph downstream --working-tree` listed every tracked file as
  changed though nothing was edited, until `git status` had been run there once. Now a copy
  answers as its original does, one edited file in it is the one file listed, and a file saved
  again with the same contents is not listed. A file that one of the repo's own filters rewrites
  (Git LFS is one) is still listed when its time moved, because the filters are never run. One
  path more than before can be listed: a file that git's index holds and the commit does not, and
  that is gone from disk, such as a new file added with `git add` and then deleted. It errs toward
  reaching more.
- The trace source's error and the README no longer say that Poisson Trace keeps no service
  versions: it has kept them since 0.7.0. `poisson_graph.otel:TraceSource` does not read them yet,
  so every poll of it is still an instrument error. `poisson_graph.otel.detect` is unchanged.
- A setup file with a drive letter behind a dot, such as `paths = ["./C:/agent"]`, is refused where
  it is read, with the sentence `C:/agent` gets. Before, such a path in `paths` or `files` loaded:
  `check_setup` found nothing wrong with it, and `core_paths` or `watched_paths` could then raise.
  In a citation it was refused already, with a sentence that named no table. **A file that holds
  such a path stops loading**; write the path relative to the repo's root (#53).
- `poisson-graph downstream --file` writes U+FFFD for each byte of a file's path that is not UTF-8,
  as `--working-tree` and `--pr` do. Before, on Linux, a file in a folder with such a name put half
  of a surrogate pair in the walk's `unmatched_paths`, which strict JSON readers refuse. The id of
  a walk of such a file changes once; walks already written load as before (#54).
- `poisson-graph downstream --help` says that `--here` takes the name of the repo the setup file is
  in. It said "the repo the current folder is in", which is untrue when `--setup` names a file in
  another checkout. What the option does is unchanged.

### Documentation

- The README's first run shows the plain answer. A new section, "The setup file's tables", has a
  table of the keys each kind of table must, may or may not carry, what each key holds, and the
  refusal a first service meets with its cure. The README also says what `walk.connected` means,
  and why an answer's date reads `1970-01-01T00:00:00Z` when no time was given.

## 0.2.5 — 2026-12-23

### Fixed

- The objects of the system map (`poisson_graph.map`) now refuse eight kinds of value that
  break what the map promises. **A map that was built by hand in Python, or a map file that was
  edited by hand, can now be refused** with `InvalidMap`, by the constructor, by `merge` and by
  `from_json`. Every map and walk that Graph wrote, in the full or the public form, in this
  version or any earlier one, loads as before, with the same id, unless a value listed here was
  built by hand and passed to `merge`, or given to `from_setup` in a Python mapping. What is
  refused:
  - A `SystemMap` with no agent node, or with more than one. `merge` could add a second agent,
    and a walk then took the first by name.
  - A `Row` whose `runs` is not the sum of the runs of its `reaches`: a walk could report more
    reaching runs than runs.
  - A `Row` that counts runs and has no `since`: it was never reported as stale.
  - A `Row` whose `last_at` is before its `since`. One whose two times are equal is taken.
  - An `Origin` whose `last_seen` is before its `first_seen`, or that holds one of the two
    without the other, and a declared `Origin` with no `as_of`.
  - A `Watched` entry that is `whole` and names paths, or that holds a path that is not
    relative. `watched_paths` therefore refuses a map whose nodes were given an absolute path, or
    one with a `..` part, by hand.
  - A repo's name with a colon in `PathTouch.repo`, `Node.repo` and `Watched.repo`, as
    `Citation.repo` already did. An unmatched path of a repo named `app:fork` was read as a path
    of the repo `app`, and could mark the walk as connected.
  - Half of a surrogate pair in `Version.key`, `Version.files`, `Node.paths`, `Citation.path` or
    `Citation.repo`. It is not a character, and strict JSON readers do not take it. A setup file
    cannot hold one. The unmatched paths of a walk still can: a file's name that is not UTF-8 is
    kept there as before.
- `poisson_graph.map.changed_from_paths` keeps the name a pull request states a service by.
  Before, a service stated by an alias came back under its node's name, so a walk's `input` said
  `api` where the pull request said `api-v1`. The walk places the item by its alias, on the same
  node, so what it reaches and each scenario's outcome are the same; the item's name is part of
  the walk's document, so **the id of a walk whose services were stated by an alias changes**.
  A service stated by its name gives the same walk and the same id as before. Two results move
  with the name, both where a tool and a service share one. When a tool has the name of a
  service, stating that service's alias no longer changes the tool as well. When a tool has the
  name of a service's alias, stating the alias lists the tool under the service's change kind
  too, as stating a name the two share already did; the nodes changed and reached are the same.
- A `PathTouch` with `whole=True` changes at least what any one of the repo's files changes. An
  agent, service, job or shared node with a repo and no version of its code was changed by one of
  its files and left out for the whole repo, and so was a version read from a file by a reader
  other than `git` and `setup`. Only a map with such a node added through `merge` or built by hand
  was affected; a map made from a setup file and from traces gives the same items as before.
- The path of a file in a registry's `declared` list is read in one form, as the setup file's
  reader keeps it: `./conf/id.txt`, `conf//id.txt` and `conf/id.txt/` are `conf/id.txt`. Before,
  `poisson_graph.setup:SetupSource` looked such a path up as written, found no file, and gave the
  node the version `absent` at every commit, so an edit to the file was never reported. One file
  written two ways is one file, so `["conf/ids.json", "./conf//ids.json"]` beside a `key` is taken,
  as `check_setup` takes it, and so is one path listed twice beside a `key`. An entry whose paths
  were already in that form gives the same version as before, and nothing is newly refused.
- The `paths` of a service in a registry are read in that one form too. Before,
  `poisson_graph.git:BranchSource` compared a path written `./agent` or `services//agent` with
  git's own file names as it stood, so it covered no file and a movement of the branch that
  changed the service was never reported. Such a movement is now a `code_deploy` of the service.
  Paths already in that form, with or without a trailing slash, give the same changes as before,
  and nothing is newly refused.
- `poisson_graph.map.pin_nodes` gives a prompt the agent's unit when no reader of it has a unit, as
  it does for a prompt that nothing reads. A service seen in traces and not in the setup file has
  no unit, so once `merge` added such a service as the prompt's only reader, the prompt's entry
  had empty `units`, and a planner that needs one unit for each part refused a system it could
  plan before the trace. A prompt with a reader that has a unit gives the same entry as before.

## 0.2.4 — 2026-12-22

### Fixed

- Reading a setup file's `[depends]` tables (`poisson_graph.map.check_setup`, `core_paths`,
  `from_setup` and `poisson-graph downstream`) now refuses four settings it used to pass.
  **A setup file that holds one stops loading**, so correct it before upgrading.
  - A `key` beside `read = "hash"`: take the `key` out, or write `read = "id"` if the file
    holds an id at that key.
  - A `key` beside more than one entry in `files`: name the one file that holds the key.
  - A `key` whose file is neither `.json` nor `.toml`: name a `.json` or `.toml` file, or take
    the `key` out to read the whole file.
  - `read = "id"` beside more than one entry in `files`: an id is one file's text. Name the one
    file that holds the id, or write `read = "hash"` so that a change to any of the files is a
    new version.

  The three `key` settings could never be read as a version: the setup source refused them
  later, when it was built from the same settings. With `read = "id"` and several files, the
  setup source read only the first file's text, so an edit to the others was never a new
  version; it now refuses such an entry of a registry's `declared` list when it is built, with
  a sentence that names the entry. All four hold for a table's own `files`, `read` and `key`
  and for an entry of `versions`, and files are counted once their paths are in one form, so
  one file written two ways (`conf/id.txt` and `./conf/id.txt`) is one file. `read = "id"` with
  one file of any kind, with or without a `key` as above, and `read = "hash"` with any number
  of files load as before.
- A path in a setup file is kept in one form however it is written: a trailing slash, a
  doubled slash and a `.` part are dropped, so `./agent`, `agent/`, `agent//` and `a/./b` are
  read as `agent`, `agent`, `agent` and `a/b`. This holds for `paths`, for `files` and for the
  path of a citation, and one path written two ways is listed once. Before, such a path loaded
  as written and, but for a slash at the end of an entry of `paths`, matched nothing: a
  changed file under `./agent` was an unmatched path, a version file written
  `./prompts/greeting.md` was never matched by its path, a citation written that way never
  went stale, and `agent` beside `agent/` listed one directory twice. For a file that used one
  of these forms, `core_paths` now reports the corrected paths and the map `from_setup` gives
  has another id; a file whose paths were already in that form gives the same map and the same
  id as before.
- A path with a backslash, and a path that names nothing once its `.` parts are gone (`.`,
  `./`), are refused; before, each loaded and matched nothing. Write a path with forward
  slashes, from the repo's root; leave `paths` out, or write `paths = []`, for the whole repo.
  An absolute path and a path with a `..` part are refused as before.
- Two tool names that give one node are refused, in one table or across tables, as two such
  scenario ids already were; before, the two were joined without a word and the map held one
  tool fewer. This needs a tool named as the `sha256:` hash of another tool's name. One name
  written in two tables is still one tool.
- The git source ignores a trailing slash on a service's watched path when it decides whether
  a movement touched the service, as the map does for a declared path.
- `poisson_graph.map.edges_from_spans` gives one map for one batch of spans, in every Python
  process and whatever order the spans are given in. Of two spans with one trace id, one span
  id and one start time that differ in anything else, the one kept depended on the process's
  hash seed; the spans are now ordered by every fact they carry, and a fact that is missing
  sorts after one that is given, so the span that says more is kept. A batch with no such pair
  gives the same map as before.
- The trace detector's `only` (`poisson_graph.otel.detect` and the trace source's setting)
  finds a service whose name is not an identifier, such as one with a space or a letter
  outside ASCII, when the name is listed as the traces write it; before, only the `sha256:`
  hash its changes carry matched it. A hash in `only` works as before, and `names` is still
  applied before `only` is read. A name that holds a lone surrogate is hashed as the map
  hashes it, where the detector raised `UnicodeEncodeError`.
- The public form of a map and of a walk (`poisson_graph.map.public_map`, `public_walk`) keeps
  a name only when it is the system's or the environment's name, or the name or an alias of a
  part a setup file declares, and it meets the setup file's name rule. Every other name is
  written as its hash wherever it appears: a part's name, id and aliases, the ends of an edge,
  a scenario row, a changed item, and a unit that is the name or an alias of such a part.
- `public_map` refuses, with `InvalidMap` and a sentence that shows neither, a map that holds
  both a name the public form writes as a hash and that hash as a name of its own: the two
  would be written as one name. Before, only some of these maps were refused, with a sentence
  about an entry held twice. The full form of such a map is written and read as before.
- `public_walk` refuses, with the same `InvalidMap` sentence, a walk that holds a changed item
  on no part of the map whose public name is a name the public map holds: beside the public
  map, that item would read as placed. An item on a part, and two items on no part that the
  public form writes as one, are taken as before.
- `receipt` takes its `counts` from the walk, so a receipt made from a public walk beside its
  public map carries the same ids and the same `counts` as the receipt of the full pair.
- `edges_from_spans`, `merge`, `layer` and `mark_stale` refuse a map in the public form with
  `ValueError`, as `walk` does. Evidence is added to the full map, and `public_map` gives its
  public form afterwards.
- `SystemMap` holds the fields of its own form. In the public form it refuses a `repo`,
  `paths`, `files`, `key` or `cited` that is not `None`; in the full form it refuses `paths`,
  `files` or `cited` of `None`. Every map `from_setup`, `public_map`, `from_json` and the other
  functions of `poisson_graph.map` give is built as before.

A public map or walk made again from the same full one may get a new `id`, where a name is now
written as its hash. The changes to the public form leave a full map, a full walk and the
receipts made from them as they were, and change no format, key, printed line or exit code.

`poisson.system_map/1` and its keys are unchanged, and a stored map that holds a path in an
older form still loads.

## 0.2.3 — 2026-12-18

### Fixed

- With neither `--layer` nor `--no-layer`, `poisson-graph downstream` looks for the run layer
  at `.poisson/graph/layer.json` beside the setup file. `.poisson/upstream/layer.json` there is
  still read when it is the only one; when both exist, `.poisson/graph/layer.json` is read.
  The `--layer` help line names both places.

## 0.2.2 — 2026-12-16

### Fixed

- `refused_pairs`, among the span counts of `poisson_graph.map.edges_from_spans`, means one
  thing: a span pair whose kinds the relation does not allow, or a destination that lands on a
  part that is not a channel, now on the producer's side as well as the consumer's. A
  destination named like the declared service that sends it is still counted once.
- A span pair whose two service names are inside one part of the system, by its name or by an
  alias, is counted nowhere. This takes back what 0.2.0's entry says: 0.2.0 and 0.2.1 counted
  such a pair in `refused_pairs`, so on traces that hold one, that count goes down. For a
  child span in its parent's service under an alias, a client span that names its own service
  and an agent's two names, 0.1.2 also counted nothing.
- `no_destination` can go up where `refused_pairs` goes down: when a linked consumer and
  producer with no destination are inside one part by an alias, each of the two spans that no
  other pair accounts for is counted in `no_destination`, as for such a pair under one name.
- A producer whose destination is named like a declared service no longer gives that service a
  `fed_by` edge from the producer; the sighting is counted in `refused_pairs`.
- Where a channel and another part hold one name, a destination of that name is placed on the
  channel and a service name on the other part. The map `edges_from_spans` returns for a
  producer whose destination is its own undeclared name holds such a pair; reading that
  producer again on it, a consumer of that destination or a call to that service gives the
  same edges as before and no longer counts in `refused_pairs`.

`poisson.system_map/1` and its keys are unchanged, so stored maps read as before.

### Changed

- The source distribution includes `.github/workflows/ci.yml` and
  `.github/workflows/release.yml`, which its tests read.

## 0.2.1 — 2026-12-16

### Changed

- `docs/cli-look.md` holds the current text of the command-line rules the Poisson Labs tools share.
- The README's development steps list `ruff format --check .` beside `ruff check .`, as the lint job runs both.

## 0.2.0 — 2026-12-14

### Changed (breaking)

The `poisson-graph` command now uses the exit codes and the line shapes that every Poisson Labs
command line shares: 0 done, 1 refused, 2 wrong arguments, 3 failed, 130 interrupted. A script
that reads the command's exit code, its error lines or `downstream --json` needs to change.

No public name, argument or document key changes, and the `/1` documents and the library are
unchanged but in three places. The three functions that are the command itself,
`poisson_graph.cli.main`, `poisson_graph.git.main` and `poisson_graph.downstream.run`, return the
new codes, and return 3 after an unexpected failure and 130 after an interrupt, where they
raised. A shared part that no running part uses is `outside` in `poisson.system_map/1` and in the
map inside `poisson.downstream/1`, so both documents' ids change for a map that holds one, and
`poisson_graph.map.pin_nodes` gives such a part an `outside` pin where it gave an `overlay` pin
with no units. And `refused_pairs`, among the span counts of `poisson.system_map/1`, now counts
the span pairs whose two ends land on one part (both under "Fixed").

Without `--json`, standard output is what 0.1.2 printed but in four places: each `--help`
prints the new help; a command given `--debug` runs, where 0.1.2 refused it as wrong arguments;
a word that is not UTF-8 text exits 2 with nothing on standard output, where 0.1.2 printed for
`--version`, `--help` and `downstream`; and `downstream` prints the changed
`poisson.downstream/1` above for a map that holds a shared part no running part uses.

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
- **A refusal for an unknown repo points at the help too.** When `downstream` refuses because it
  does not know which repo to read (the reason `repo_unknown`), its `error:` line has a
  `next: poisson-graph downstream --help` line under it, and under `--json` the refusal document
  names that command in `next`. It still exits 1.
- **`deploy`'s line for an unchanged commit begins `note: `** (was `poisson-graph deploy: `):
  when `--before` and `--commit` are one commit, the line on standard error that says nothing is
  reported.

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
  instead of being dropped without a count. A refused span is counted once, also when a name it
  gives is an alias that several models share.
- `deploy --to` signs the report with the secret variable's own bytes when its value is not UTF-8
  text; it failed with an encoding error before.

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
