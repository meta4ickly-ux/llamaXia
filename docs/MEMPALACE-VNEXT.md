# MemPalace — new-version plan (vNext)

Status: PLAN ONLY. Publish HOLD. Pay OFF. No migration has run.

## Goal
A versioned memory palace: every memory room carries provenance,
version, and a receipt, so an agent can prove where a fact came from
before it acts on it.

## Versioning rules
1. Immutable versions: a published room version never edits in place;
   corrections create a new version that supersedes the old one.
2. Provenance on every entry: source, date, author lane, receipt link.
3. Dual cannon read: Jev (evil/build) + Pikachu (good/counter-
   check) must agree on the current version before it is used;
   Jem is the only verdict. Neither cannon is Judge/Pay.
4. Creators first: creator-contributed rooms keep creator name,
   credit, and ownership; removal requests create a tombstone version,
   never a silent rewrite.
5. No secrets, private, family, or financial information in any room
   intended for a public repo. Private rooms stay local/offline.

## Migration plan (not authorized to run yet)
- [ ] Inventory current rooms and assign v1 identifiers.
- [ ] Add provenance fields; mark entries without receipts UNVERIFIED.
- [ ] Dry-run migration on a copy; diff report reviewed by owner.
- [ ] Checker lane re-reads migrated copy (dual cannon) and signs log.
- [ ] Owner exact go naming repo, branch, and version before any push.
- [ ] Publish remains HOLD and Pay remains OFF after migration until
      separately authorized.

## Receipts
Each step above lands with a dated log entry and, where code changes,
a test run. No receipt, no claim of completion.
