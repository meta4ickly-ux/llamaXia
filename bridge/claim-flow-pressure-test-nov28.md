# Claim-Flow Pressure Test — Nov 28, 2026

Pasted by the founder in chat, Nov 28, 2026. Saved verbatim here first,
then integrated (see `rewards_ledger.py`, `claim-portal-design-nov28.md`,
Judge spec v1.3 §16, and the Xander test-plan note).

---

Here is a pressure-test of the claim flow before you build the portal and hit devnet:

1. The Solana Rent & Micro-Payout Trap (0.00001 SOL)

• The friction: On Solana, an uninitialized system account requires ~0.00089 SOL (~890,880 lamports) to be rent-exempt. If a commenter links a brand-new, empty wallet and your system tries to send 0.00001 SOL, the transaction will fail unless your treasury also pays the rent-exempt minimum (nearly 90x the reward itself).
• The fix: Don't stream 0.00001 SOL on-chain per comment. Accumulate rewards off-chain in your local ledger (you already have the 422-record log architecture) and set a minimum claim threshold (e.g., 0.002 SOL or 0.005 SOL) before triggering a devnet/mainnet settlement. Creators will hit this fast; casual commenters will batch their payouts naturally.

2. Zero-Friction Verification (Without OAuth Hell)

Google's YouTube Data API OAuth verification process for production apps is slow, invasive, and overkill for an MVP. You have two cleaner ways to prove a YouTube handle owns a Solana address during your claim portal build:
• Option A: The Bio/About Challenge (Best for Creators). The creator connects their Phantom/Solflare wallet on your claim portal, signs a message (Sign-In With Solana), and gets a short verification code (e.g., llama-8f92). They paste it into their YouTube channel's "About" description, your watcher script verifies it once via public scrape/API, and the mapping locks.
• Option B: Reply-to-Pin / Verification Video (Best for Commenters). Commenters often don't want to edit their channel bio. You can host a dedicated "Wallet Link" unlisted/public video on the llamaXia YouTube channel. The user signs a message on your portal, gets a one-time hash, and posts it as a comment on that specific video. Your existing folder/comment watcher already ingests comments—it simply catches the hash, binds YouTube Channel ID -> Pubkey, and marks it verified.

3. Retroactive Accrual (Solving the Cold-Start UX)

• The flow: Nobody will link a wallet before knowing they earned something. Your current architecture actually enables the best possible UX: earn first, claim later.
• Because your watcher evaluates comments and logs YouTube Channel ID regardless of wallet status, rewards sit in an "Unclaimed Escrow" state in your database. When a user checks the portal (or gets a reply/ping), seeing "You already have 0.0045 SOL waiting from 3 videos" converts far better than "Connect your wallet to maybe earn pennies later."

4. Creator-First Settlement & Toll Accounting

• With your Creator Pay rule (creators paid first, toll on platform side) and a 1 SOL/day cap (0.1 SOL floor), watch out for unclaimed creator balances skewing your daily cap.
• If a big creator earns 0.8 SOL in a day from viral engagement but hasn't linked a wallet yet, decide whether that 0.8 SOL is reserved against the 1 SOL/day cap immediately upon evaluation, or only deducted from the cap upon claim. Reserving it at evaluation time protects your treasury from sudden claim spikes exceeding your daily budget.
For Tests 1 and 2 on the simulated tips, how are you planning to handle identity verification—are you testing YouTube OAuth, a comment/bio challenge hash, or manual mapping first? Knowing that will help map out the exact schema for the claim portal.
