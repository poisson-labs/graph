# Graph's notes on the command-line look

`cli-look.md`, beside this file, is the page every Poisson Labs tool keeps byte for byte. This
file is Graph's own: each place where `poisson-graph` differs from that page, one dated line
each. The command follows every rule that has no line here.

The copy was taken again on 2026-12-15 and holds the shared page's current text. One cell of it
changed, exit 1 in the exit-code table, which now reads "refused: nothing was spent; a refusal may
write its own records" (it read "refused: nothing was spent or written"). `poisson-graph` writes no
record when it refuses, so its exit 1 is as it was.

- 2026-12-08: rule 3. Without `--json`, standard output is the report line (`deploy`) or the envelope (`downstream`) and no verdict line, because each is made to be stored or parsed. The verdict word and its sentence are in the `--json` document.
- 2026-12-08: rule 4. The line for an unexpected failure names no log file and offers `--debug` instead, because the command writes no log.
- 2026-12-08: rule 6. The `stopped  interrupted:` line goes to standard error, because without `--json` standard output holds only the report line or the envelope.
- 2026-12-08: rule 12. `deploy --out` appends to its file and never overwrites it, so there is no `--force`. What it wrote is in the `--json` document's `delivered`, and without `--json` a success says nothing on standard error.
- 2026-12-08: rule 16. The command prints JSON and uses the standard library only, so it has no second, decorated rendering and takes no `--plain`.
- 2026-12-08: rule 14. Not taken up in this version. How `poisson.toml` is read belongs to the readers of the setup file, which are not part of the command line.
