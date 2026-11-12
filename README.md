# poisson-upstream

Poisson Upstream: what changed under your agent, from every change source.

A **change** is one thing that moved under an agent: a deploy of a service, a model snapshot, a
prompt, a tool schema, a retrieval index, a memory store, a flag, a config value. A **change
source** is anything that can tell you a change happened: git, a deploy hook, a flag service.
This package is the one record every source emits, the interface a source implements, and how
reports of the same change from several sources become one record.

It is the standard library only. It makes no network call, reads no key and no environment
variable, runs no daemon, and decides nothing about your agent: a source reports that something
changed, never what it caused.

Not yet published. Install it from this repository:

```
pip install -e .
```

Python 3.11 and up. MIT.

## What is in it

| | |
|---|---|
| `Change`, `Sighting`, `Scope`, `Evidence`, `Pin` | the record: what moved, where, when, how precisely the time is known, and whether each side can be reproduced |
| `load_source` | finds a source by its import path, `module:Name`, and asks it what it is |
| `run_poll`, `run_receive`, `run_pin`, `run_evidence` | the only way a source is called; they hold the rules so no source has to be trusted to |
| `join` | one change from many reports of it |
| `to_json`, `from_json`, `public` | one change per line of JSON; `public` is the form that may leave your side |
| `poisson_upstream.testing` | the kit for adapter authors, below |

Three things worth knowing before you use it:

- **A source that fails is never read as "nothing changed".** A poll that raised gives an intake
  with an error and no covered interval. Only a poll that worked says "I vouch for this interval".
- **Always join from the sources' own reports.** `join` records a disagreement between two
  sources in `Joined.conflicts` and keeps neither value on the change. The joined change does not
  carry that disagreement, so do not feed an earlier join's changes back into `join`.
- **Findings stay on your side.** A source's own findings (`Evidence.detail`) are kept verbatim
  and are dropped by `public(change)`. Only the source's one word for the change leaves.

## For adapter authors

An adapter is a class, in your own module, that turns one upstream (a deploy service, a flag
service, a git host) into changes. Nothing registers it: it is found by the import path the user
writes in their settings, such as `my_package.deploys:DeployLog`.

### What a source implements

One method always, and up to four more that it declares:

| method | what it does | needed when |
|---|---|---|
| `describe()` | returns a `SourceInfo`: the source's name, the kinds of change it can report, whether it polls or takes pushes, the worst time precision it will report, and whether it can pin and judge | always |
| `poll(*, since, until)` | returns a list of every change that took effect in `[since, until)` | `"poll"` is in `modes` |
| `receive(*, headers, body)` | verifies a pushed request, then returns the list of changes it reports; raises `Rejected` when verification fails | `"push"` is in `modes` |
| `pin(*, change, side)` | returns a `Pin` saying how that side (`"before"` or `"after"`) can be reproduced, or `None` | `pins` is true |
| `evidence(*, change)` | returns the source's own judgement as an `Evidence`, or `None` if it has none yet | `judges` is true |

A source implements only what it declares. A poll-only source needs `describe` and `poll` and
nothing else.

The rules a source keeps, each of which is checked when it is called:

- **Each change has exactly one sighting, and the sighting names this source.**
- **A sighting's `id` names the event, never the version.** Use the upstream's id for this
  deploy or this push. If the upstream has none, hash the version together with the time it
  took effect. The version itself is `after`. A source that uses the version as its id loses the
  second deploy when a version is deployed, rolled back and deployed again.
- **Everything that names something is an identifier:** 1 to 200 printable ASCII characters
  with no space. A value that does not fit (a flag variant called `new checkout flow`) is hashed
  by the adapter before it goes in the record.
- **Times are timezone-aware and in UTC.** A time with no zone is refused, not guessed.
- **Say how precisely you know the time:** `"exact"`, `"minute"` or `"approximate"`. There is no
  default, and a source never reports a better precision than it declared.
- **Say what you know and nothing else.** `before=None` when you do not know the earlier
  version. `Scope(fraction=1.0, random=None)` when you do not know who got the change. An empty
  `pinnable` when you cannot reproduce either side.
- **No content in the record.** No prompt text, payload, file path, key, token or user name.
  Versions are hashes and ids.
- **Secrets are yours to read.** Take the *name* of an environment variable as a setting
  (`token_env="DEPLOYS_TOKEN"`) and read it when you need it. The core never reads one.
- **Raise when the upstream fails.** Do not return an empty list for an upstream that timed out:
  an exception becomes an instrument error, which says the measurement has a hole. An empty
  list says nothing changed.

### One worked example source

A source for a made-up deploy log. Its upstream is a list of rows; a real adapter would fetch
them from its service. It polls, takes signed pushes, and can pin the image of each side.

```python
# deploy_log.py
import hashlib
import hmac

from poisson_upstream import Change, Pin, Rejected, Scope, Sighting, SourceInfo


class DeployLog:
    def __init__(self, *, rows, secret):
        # rows: dicts with "event", "service", "env", "from", "to", "at" (aware UTC datetime)
        self._rows = list(rows)
        self._secret = secret

    def describe(self):
        return SourceInfo(
            name="deploy-log",
            kinds=frozenset({"code_deploy"}),
            modes=frozenset({"poll", "push"}),
            precision="minute",   # the log stamps each deploy to the minute
            pins=True,            # it can say which image each side ran
            judges=False,         # it has no opinion on whether a deploy was good
        )

    def _change(self, row):
        return Change(
            service=row["service"],
            kind="code_deploy",
            environment=row["env"],
            before=row["from"],            # None if the log does not know
            after=row["to"],
            scope=Scope(fraction=1.0, random=None),   # all traffic, as far as the log knows
            pinnable=frozenset({"before", "after"} if row["from"] else {"after"}),
            sightings=(
                Sighting(
                    source="deploy-log",
                    id=row["event"],       # the deploy's own id, never the commit
                    effective_at=row["at"],
                    precision="minute",
                    evidence=None,
                ),
            ),
        )

    def poll(self, *, since, until):
        return [self._change(r) for r in self._rows if since <= r["at"] < until]

    def receive(self, *, headers, body):
        signed = hmac.new(self._secret.encode(), body, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(headers.get("X-Deploy-Signature", ""), signed):
            raise Rejected("the signature does not match")
        event = body.decode()
        return [self._change(r) for r in self._rows if r["event"] == event]

    def pin(self, *, change, side):
        commit = change.before if side == "before" else change.after
        return Pin(side=side, kind="image", ref=f"registry.example/{change.service}:{commit}")
```

Using it:

```python
from datetime import UTC, datetime
from poisson_upstream import join, load_source, run_poll

rows = [
    {"event": "dep-1", "service": "pricing", "env": "production",
     "from": "aaa1", "to": "bbb2", "at": datetime(2026, 11, 12, 14, 3, tzinfo=UTC)},
]
loaded = load_source("deploy_log:DeployLog", settings={"rows": rows, "secret": "s3cret"})

intake = run_poll(loaded, since=datetime(2026, 11, 12, tzinfo=UTC),
                  until=datetime(2026, 11, 13, tzinfo=UTC))
intake.changes    # the valid changes, in order
intake.refused    # what the source returned that was not taken, each with a one-line reason
intake.error      # set when the call itself failed
intake.covered    # the interval this intake vouches for, or None

joined = join(intake.changes)   # add other sources' reports to the list before joining
```

### How to run the kit against it

`check_source` is what your adapter's own test suite calls, with the adapter pointed at a fake of
its upstream. It runs nothing against a real service.

```python
# test_deploy_log.py
import hashlib
import hmac
from datetime import UTC, datetime

from poisson_upstream import load_source
from poisson_upstream.testing import check_source

SECRET = "MARKED-KEY-for-the-test"
DAY = datetime(2026, 11, 12, tzinfo=UTC)
ROWS = [
    # A version deployed, rolled back and deployed again: every adapter's fixtures need this.
    {"event": "dep-1", "service": "pricing", "env": "production",
     "from": "aaa1", "to": "bbb2", "at": DAY.replace(hour=9)},
    {"event": "dep-2", "service": "pricing", "env": "production",
     "from": "bbb2", "to": "aaa1", "at": DAY.replace(hour=11)},
    {"event": "dep-3", "service": "pricing", "env": "production",
     "from": "aaa1", "to": "bbb2", "at": DAY.replace(hour=15)},
]


def test_the_deploy_log_passes_the_kit():
    loaded = load_source("deploy_log:DeployLog", settings={"rows": ROWS, "secret": SECRET})
    body = b"dep-1"
    signature = hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()

    report = check_source(
        loaded,
        window=(DAY, DAY.replace(hour=23)),                         # an interval the fake has changes in
        sample_push=({"X-Deploy-Signature": signature}, body),      # a request the source should accept
        markers=[SECRET],                                           # strings that must never be emitted
    )

    assert report.failed == (), report.failed
    assert set(report.passed) == {"1", "2", "3", "4", "5", "6", "7", "9", "10"}
    assert len(report.skipped) == 1   # check 8: this source does not judge
```

`report.passed` lists the checks that passed by number, `report.failed` holds a `Failure` for each
that did not (its `check` number and a one-line `reason`), and `report.skipped` says which checks
did not apply and why. The ten checks:

| # | what it checks |
|---|---|
| 1 | `describe()` gives the same answer when asked again |
| 2 | every method the source declares is there |
| 3 | a poll over the window returns only changes the source may report: declared kinds, inside the window, one sighting each naming this source |
| 4 | two polls over the same window give the same answer |
| 5 | two polls over the two halves of the window give, joined, what one poll over the whole window gives: nothing lost or doubled at the seam |
| 6 | the sample push is accepted; the same request with one byte changed is rejected; the same request sent twice does not become two changes |
| 7 | for each change returned and each side it offers, `pin` returns a `Pin` for that side or `None` |
| 8 | `evidence` returns an `Evidence` or `None` |
| 9 | none of your `markers` appears in anything that may leave: the public form of each change, each pin, each evidence word |
| 10 | an id names one event: no change comes back under the same id at two different times |

For check 9, plant marked strings (a prompt, a payload, a file path, a key) in your fake upstream
and in the environment your adapter reads, and pass the same strings as `markers`. A marker
inside a source's findings (`Evidence.detail`) is allowed, because findings never leave.

A check is skipped, with its reason, when it does not apply: no `window` given, no `sample_push`
given, no `markers` given, or a source that does not poll, take pushes, pin or judge.

### A fake source for your own tests

If you are building something that consumes changes, `ScriptedSource` is a source that returns
what you script it with:

```python
from poisson_upstream import load_source, run_poll
from poisson_upstream.testing import ScriptedSource

loaded = load_source(
    "poisson_upstream.testing:ScriptedSource",
    settings={"info": info, "polls": [change_1, change_2]},
)
```

`polls` is the changes it holds (`poll` returns those in the interval asked for); `pushes` is
`(body, changes)` pairs (any other body is rejected); `pins` and `evidences` are
`(change key, answer)` pairs; `raises` is an exception that every call raises.

## Development

```
uv venv && uv pip install -e ".[dev]"
python -m pytest -q
ruff check .
mypy
```
