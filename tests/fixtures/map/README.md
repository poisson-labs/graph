# Fixtures of the system map

Every expected value here is written by hand, except the files marked "computed" below, which hold
a document's exact bytes and so its real id.

| file | what it holds | where it comes from |
|---|---|---|
| `demo/declaration.toml` | the demo's declaration, with its two scenarios | by hand |
| `demo/given.json`, `platform/given.json`, `lab/given.json` | the environment, the granted repos and the time of confirmation | illustrative |
| `demo/runs.json`, `platform/runs.json` | one record per run: its scenario, time and tool names | written to give exactly the scenario rows the tests expect |
| `demo/printed-map.json`, `demo/printed-walk.json` | the demo's map and its change-set walk as printed documents, with illustrative ids | by hand |
| `demo/map.json`, `demo/walk-change-set.json` | the same two documents, one line each, with their real ids | **computed** by `tests/map_reference.py`; `test_gr1_reference.py` holds them equal to the printed ones but for the ids |
| `demo/walks.json` | the demo's walks 1 to 12, each as input and expected output | by hand |
| `demo/pin.json`, `platform/pin.json` | what `versioned`, `missing`, `pin_nodes` and `watched_paths` give | by hand |
| `platform/declaration.toml` | the platform's declaration, with its three scenarios | by hand |
| `platform/declaration-k.toml`, `platform/declaration-l.toml` | the two changed declarations of walks K and L | by hand |
| `platform/edges.json` | the platform's fifteen edges, each with whether it is released | by hand |
| `platform/walks.json` | the platform's walks A to L | by hand |
| `platform/spans.json`, `platform/after-spans.json` | a batch of thirteen spans, and what the batch gives: the edges, the new nodes, the counts, and walk A after it | by hand |
| `lab/declaration.toml`, `lab/runs.json`, `lab/walks.json` | a third declaration, small enough to walk by hand, with a case for every rule of the walk | by hand; each case says which invariant it shows |
| `spans/*.json` | further batches of spans on the platform's map, each with the edges, new nodes and counts it gives | by hand |
| `pr/*.json` | pull request file lists as GitHub's API gives them (`filename`, `previous_filename`, `status`), on the platform's map | by hand |
| `bad/_good.toml`, `bad/*.toml`, `bad/expect.json` | a declaration that loads, and one declaration per refusal, each one fault away from it; which table and key each refusal names, and what it must not show | by hand |
| `earlier-form/*.toml`, `earlier-form/expect.json` | `[depends]` tables in the earlier five-key form (`kind`, `tools`, `repo`, `version_from`, `cited`), and the nodes, edges and versions each gives | by hand; each must load unchanged |
| `public/demo-*.json`, `public/platform-*.json` | the public form and the receipt of each example | **computed** by the reference; the tests check by hand-written rules that they hold no dropped key, no citation and, for a receipt, no name |
| `public/planted.json` | a URL, a host name and an absolute path to plant as names, with their SHA-256 (by `shasum`) | by hand |
| `markers.json` | the marker strings, as the change sets' marker test uses them | the same four |

`../map_surface.json` is the public surface: the public names, every object's fields, every
function's parameters, the constants' values and the keys of the JSON documents in their order.

A hash written in a fixture (`sha256:` and 64 characters) was computed with `shasum -a 256`, not by
the reference.
