# Fixtures of the system map (GR1)

Frozen by Session A on branch `gr1-a`. Session B changes none. The spec is
`Change Attribution — Spec GR1 System Map` (revised 2026-11-17, with every ruling of its §19).

Every expected value here is written by hand from the spec, except the five kinds of file marked
"computed" below, which hold a document's exact bytes and so its real id.

| file | what it holds | where it comes from |
|---|---|---|
| `demo/declaration.toml` | the demo's declaration | the spec's §7.2, first block, verbatim, with the two scenarios of §12.1 |
| `demo/given.json`, `platform/given.json`, `lab/given.json` | the environment, the granted repos and the time of confirmation | §12.1; illustrative |
| `demo/runs.json`, `platform/runs.json` | one record per run: its scenario, time and tool names | written to give exactly the rows §12.2 and §12.5 print |
| `demo/spec-12-2.json`, `demo/spec-12-3.json` | the two documents the spec prints, with its illustrative ids | the spec's §12.2 and §12.3, verbatim |
| `demo/map.json`, `demo/walk-change-set.json` | the same two documents, one line each, with their real ids | **computed** by `tests/map_reference.py`; `test_gr1_reference.py` holds them equal to the spec's but for the ids |
| `demo/walks.json` | §12.4's walks 1 to 12, each as input and expected output | by hand |
| `demo/pin.json`, `platform/pin.json` | §12.6's `versioned`, `missing`, `pin_nodes` and `watched_paths` | by hand |
| `platform/declaration.toml` | the platform shape of ruling 2 | §7.2, second block, verbatim, with the three scenarios of §12.5 |
| `platform/declaration-k.toml`, `platform/declaration-l.toml` | the two changed declarations of walks K and L | §12.5 |
| `platform/edges.json` | the fifteen edges e1 to e15, each with whether it is released | §12.5, by hand |
| `platform/walks.json` | §12.5's walks A to L | by hand |
| `platform/spans.json`, `platform/after-spans.json` | §12.7's thirteen spans, and what the batch gives: the edges, the new nodes, the counts, and walk A after it | by hand |
| `lab/declaration.toml`, `lab/runs.json`, `lab/walks.json` | a third declaration, the session's own, small enough to walk by hand, with a case for every rule of §8 | by hand; each case says which invariant it shows |
| `spans/*.json` | further batches of spans on the platform's map, each with the edges, new nodes and counts it gives | by hand |
| `pr/*.json` | pull request file lists as GitHub's API gives them (`filename`, `previous_filename`, `status`), on the platform's map | by hand |
| `bad/_good.toml`, `bad/*.toml`, `bad/expect.json` | a declaration that loads, and one declaration per refusal of §7.5, each one fault away from it; which table and key each refusal names, and what it must not show | by hand |
| `b2/*.toml`, `b2/expect.json` | every `[depends]` table C2's frozen fixtures hold today (demo-stack `tests/test_c2_depends.py`, local-stack `tests/test_c2_depends_confirm.py`) | copied; each must load unchanged |
| `public/demo-*.json`, `public/platform-*.json` | the public form and the receipt of each example | **computed** by the reference; the tests check by hand-written rules that they hold no dropped key, no citation and, for a receipt, no name |
| `public/planted.json` | a URL, a host name and an absolute path to plant as names, with their SHA-256 (by `shasum`) | by hand |
| `markers.json` | the marker strings, as CS4's marker test uses them | CS4's four |

`../map_surface.json` is the spec's §10: the public names, every object's fields, every function's
parameters, the constants' values and the keys of §11's documents in their order.

A hash written in a fixture (`sha256:` and 64 characters) was computed with `shasum -a 256`, not by
the reference.
