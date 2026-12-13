# llamaXia Pathway (local prototype)

The Git-for-Linux lesson, applied to llamaXia: give other people a safe,
reviewable way to contribute, and let the pilot keep final say.

A contribution is a **patch-like bundle**: one verdict/comment
contribution, in a small JSON file, validated locally, logged, and
queued for Judge + human review. Nothing is published, pushed, sent, or
deployed by this tool. Local only.

## Principles (locked)
- One pilot, one log, one crew. Pilot = maintainer, final say.
- Creators paid first. Toll on the platform side, never the creator's cut.
- Caro-Kann: solid first, flashy never. Validate before queue.
- Judge-in-the-open is still the founder's call — this pathway does not
  open it.
- Phase 1 rate on record: 0.00001 SOL/interaction (devnet-proven,
  mainnet parked). This prototype moves no money.

## Use
```sh
# create a bundle from the example, edit it, then:
python3 src/pathway.py validate examples/example-bundle.json
python3 src/pathway.py submit  examples/example-bundle.json
python3 src/pathway.py list
python3 src/pathway.py show <bundle_id>
python3 src/pathway.py judge <bundle_id>          # Day 2: Judge verdict
python3 src/pathway.py pending                    # Day 3: waiting on pilot
python3 src/pathway.py decide <bundle_id> merge|reject|hold --by <pilot> --reason "..."
```

Day 3 pilot gate: only judged/held bundles can be decided, the decider
must be named, merged/rejected are final, held can be re-decided.
"Merged" = accepted into the local log only — nothing published, pushed,
sent, or paid.

`submit` validates, copies the bundle into `queue/` with a content-hash
id, and appends one line to `queue/log.jsonl`. Duplicate submissions of
identical content are detected by hash and not queued twice.

## Bundle format
See `examples/example-bundle.json` and `CONTRIBUTING.md`.

## Tests
```sh
python3 -m pytest tests/ -q   # or: python3 tests/test_pathway.py
```
