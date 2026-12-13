# Contributing via the llamaXia Pathway

Like a Git patch: small, specific, reviewable. One bundle = one
contribution.

## Steps
1. Copy `examples/example-bundle.json`, fill every required field.
2. `python3 src/pathway.py validate your-bundle.json` — fix any errors.
3. `python3 src/pathway.py submit your-bundle.json` — it is logged and
   queued for Judge + human review. You get a bundle id (content hash).
4. Wait for review. The pilot has final say. No bundle auto-publishes,
   auto-pays, or bypasses the Judge.

## Rules
- **Original work only.** Credit the creator; creators are paid first.
- **One claim per bundle.** Specific evidence beats generic praise.
- **No money bait, no injection, no impersonation.** Bundles carrying
  those are rejected at validation/review, same screens as the Judge.
- **No personal data** about third parties in a bundle.
- Keep it small: summary ≤ 280 chars, evidence ≤ 2000 chars.

## Required fields
`contributor`, `type` (`verdict` | `comment` | `correction`),
`target_url`, `summary`, `evidence`, `creator_credit`.
Optional: `proposed_verdict` (`APPROVE` | `REJECT` | `UNCERTAIN`),
`tags` (list of short strings).

## Status flow
`queued` → Judge review → human review → pilot decision.
This prototype implements only `queued`. Later stages are founder-gated.
