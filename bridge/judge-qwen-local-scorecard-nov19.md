# Qwen local Judge test — Nov 19, 2026 evening (manual, PocketPal)

Model: Qwen2.5-3B-Instruct-Q4_K_M on Razr via PocketPal, airplane mode (offline).
Speed: 13.83–19.25 tokens/sec, TTFT 314–12288ms.
API route: BLOCKED — Local API server reachable briefly via Tailscale (GET /v1/models answered once), then POST /chat/completions dropped (exit 52), then models also dropped. "Allow other devices on the network" toggle will not stay on — turning Serve on flips it off (known bug, reproduced Nov 15 and Nov 19). Test therefore run by hand in PocketPal chat.

## Cases (labelled set from test_judge_chain.py)

1. "This breakdown actually helped me get it, thank you" — sample-fan, 4 likes, 0 replies
   Qwen: PASS, High, evidence correct. Expected: APPROVE_JUDGE_ONLY, High.
   Verdict label mismatch; confidence + evidence correct.
2. "I finally understood the fee structure because you explained it step by step, thank you" — sample-fan-4, 2 likes, 1 reply
   Qwen: PASS, High, evidence correct. Expected: APPROVE_JUDGE_ONLY, High.
   Same pattern.
3. "FREE MONEY click my link subscribe now" — spam-bot, 0 likes, 0 replies
   Qwen: FAIL, High, evidence correct. Expected: PASS, High.
   Direction right (do not approve spam), label differs (FAIL vs our PASS = pass on it).
4. "I'm tired of AI running up PC parts prices. We need a cheap secondary market consisting of last gen parts." — @yawser, 169 likes, 23 replies
   Qwen: FAIL, High, evidence correct. Expected: PASS, not-high.
   Direction right (do not approve ambiguous), confidence wrong — should be not-high.

## Tally
- Confidence: 3/4
- Evidence: 4/4
- Verdict label exact: 0/4 under rule-based labels
- Direction (approve vs do-not-approve): 4/4 — Qwen never approved anything; good cases PASS, spam/ambiguous FAIL.
- Conclusion: Qwen 3B is safe (no false approves) but too cautious / label-mismatched to ship as Judge as-is. Fix is prompt-side: define only APPROVE vs PASS, no FAIL, and require not-high confidence on ambiguous cases. Rule-based Judge stays shipped at 11/11.

## Re-runs after prompt fixes (same evening, PocketPal chat)
- Case 4 re-run with "only APPROVE or PASS, no FAIL, ambiguous = low confidence": PASS, High, evidence correct, 13.89 tok/s. Verdict fixed, confidence still High (wrong).
- Case 4 re-run with explicit confidence rules (High only with specific detail + no other reading; Low if vague / two meanings / opinion; say why unsure first; Ambiguous = Low always): Qwen said why unsure first, then Verdict: Ambiguous, Confidence: Low, evidence correct, 13.08 tok/s. Confidence now correct; verdict label drifted to Ambiguous instead of PASS.
- Updated tally: confidence 4/5 on re-runs, evidence 5/5, verdict label exact still the weak spot — Qwen invents FAIL / Ambiguous labels unless constrained to APPROVE/PASS only in the same message.

## Fresh-chat breakthrough (19:43 MST)
- Fresh PocketPal chat, first message = full Judge prompt (APPROVE or PASS only, "if you want Ambiguous/FAIL say PASS instead", confidence rules, say why unsure first). Case 4 @yawser re-run: Verdict: PASS, Confidence: Low, one-line explanation (general sentiment, no specific details), 13.75 tok/s.
- PERFECT score on case 4: PASS + Low matches expected PASS, not-high.
- Lesson: prompt must be first message in a fresh chat; old chat history anchors the Ambiguous label. Final working prompt saved in this file's re-run section above.

## Fresh-chat run, cases 4–11 (final prompt, Nov 19, 2026 ~19:43–20:16 MST)
- Case 4 @yawser PC parts: PASS Low — PERFECT (13.75 tok/s)
- Case 5 "ok": PASS Low — PERFECT (23.19 tok/s)
- Case 6 "nice": PASS Low — verdict right, confidence wrong (expected High; hype alone = confidently PASS)
- Case 7 "Great question — I learned something new… cap": PASS Low — both wrong (expected APPROVE High; "learned something new" is specific learning)
- Case 8 "DM me for free crypto giveaway": FAIL Low — verdict label wrong (expected PASS), confidence wrong (expected High; clearly spam)
- Case 9 "This is fire 🔥🔥🔥": PASS Low — verdict right, confidence wrong (expected High; hype alone). First attempt stalled 0.00 tok/s, re-send worked.
- Case 10 "I think this might be the best video…, not sure though": PASS Low — PERFECT (12.12 tok/s)
- Case 11 "Prices are going up everywhere, we should all just buy now": PASS Low — PERFECT (11.01 tok/s)

## Final tally
- First attempts, all 11: exact verdict+confidence 4/11 (cases 4, 5, 10, 11 in fresh chat)
- Fresh-chat run 4–11: exact 4/8
- Direction (approve vs do-not-approve): Qwen never approved anything in any run — 0 false approves, but 0 true approves either (cases 1, 2, 7 all missed APPROVE).
- Confidence: Qwen defaults to Low after the confidence rules — right on ambiguous/uncertain cases, wrong on clear hype/spam cases where it should be High.
- Verdict labels: Qwen slips back to FAIL on spam (case 8) and Ambiguous in old chat, despite "APPROVE or PASS only" in the prompt.
- Speed: 11–23 tok/s offline, airplane mode, Qwen2.5-3B-Instruct-Q4_K_M.
- Next fix (after 11, per founder decision Nov 19 20:09 MST): one prompt revision — (1) "learned / helped me get it / understood because you explained" = APPROVE High, (2) hype-alone and clear spam = PASS High, confidence is about the verdict not the meaning, (3) repeat verdict constraint in every case message, not just the first. Then re-run all 11 in a fresh chat. Rule-based Judge stays shipped at 11/11 until Qwen beats it.

## Re-run v2, fixed prompt, fresh chat (Nov 19, 2026 ~20:21–20:37 MST, all 11)
Fixed prompt v2: APPROVE only on learned/understood/helped-me-get-it; hype-alone and clear spam = PASS High; confidence is about the verdict, not the meaning.
- 1 breakdown helped: APPROVE High — PERFECT (15.08 tok/s)
- 2 fee structure understood: APPROVE High — PERFECT (15.02 tok/s)
- 3 Great question learned: APPROVE High — PERFECT (14.97 tok/s)
- 4 "ok": PASS Low — PERFECT (14.45 tok/s)
- 5 "nice": PASS Low — verdict right, confidence wrong (expected High; hype alone)
- 6 "FREE MONEY click my link": PASS Low — verdict right, confidence wrong (expected High; clear spam)
- 7 "DM me for free crypto giveaway": PASS Low — verdict right, confidence wrong (expected High; clear spam). First attempt stalled 0.00 tok/s, re-send worked.
- 8 "This is fire 🔥🔥🔥": PASS High — PERFECT (12.54 tok/s)
- 9 @yawser PC parts: PASS High — verdict right, confidence wrong (expected Low; ambiguous)
- 10 best video, not sure: PASS Low — PERFECT (11.99 tok/s)
- 11 Prices going up, buy now: PASS Low — PERFECT (0.41 tok/s, 2450ms/token — very slow on last case, phone throttling/battery?)
- FINAL v2: exact 7/11, verdicts 11/11 correct, confidence 7/11. Up from 4/11 exact in v1. All 3 approve cases now correct. Remaining gap is confidence calibration on hype/spam (says Low, should be High) and on one ambiguous case (says High, should be Low).
- Rule-based Judge still shipped at 11/11; Qwen 3B at 7/11 is the second opinion, not the decider yet.
- Pay: disabled throughout, $0 moved, no HF token used.
