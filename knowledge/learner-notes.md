# Learner notes, 2027-01-01

## What I looked at
- 12 judged ideas (005 to 022), all Kill, scores 12 to 48. 8 more ideas failed or needed input.
- `data/decisions.csv` does not exist yet, so I have no /go or /kill calls to check against. No demos have been run, so I could not compare demo results with verdicts either.

## What I found

1. **Research skipped on repeats (007, 008).** Intake marked both as duplicates of 004. The researcher, sceptic and economist all said "I did no new searches" because 004 was "killed". But 004 never got a verdict: it failed with a schema error. 008's evidence list was empty and 007's had nothing usable. The judge still gave both **high** confidence (scores 19 and 12) and hit `no_buyers` because "the evidence list is empty". The Kill is probably right, but those verdicts rest on no checked evidence.
2. **`course_seller` fires on the creator, not the business.** It hit in 7 of 12 verdicts. In 005, 007, 008 and 010 the judge mainly quoted the card's `selling_a_course` flag. In 017 it said the money "likely" came from the funnel. Intake's flag is broader than the rule: it is true for any linked guide or "comment X" offer. In 017, 018 and 019 the business (a video or clipping service) is not a course, though other rules would have killed them anyway.
3. **Scores are low but not unreasonably bunched.** `competition_gap` is 1 to 3 in every verdict and no idea has scored above 48. That fits the rubric's advice that social-media ideas land at 30 to 60. With no owner decisions I cannot say whether it is too harsh.
4. **Empty findings in 022.** The researcher and sceptic returned 0 findings, yet their summaries quote prices (ShipYourPod and others). The evidence seems to have stayed in the summary text. The verdict used only the economist's 16 items.
5. **Gap quality.** The 018 gap ("no verifiable buyer demand found... no pricing for vidlow.ai") is missing data, not unmet demand. I have left it but stopped this happening again.

## What I changed
- `agents/_shared.md`: only call an idea "killed" if it is in `graveyard_match`, and never skip searching because an idea is a repeat. (Finding 1.)
- `agents/judge.md`: `course_seller` needs evidence that the income mainly comes from the course, not just the card flag or "likely". An empty evidence list means low confidence, a note in the one-liner, and no `no_buyers` hit on that alone. (Findings 1 and 2.)
- `agents/theme.md`: missing data is not a gap; no idea ids or "repeat of X" notes in `bad`. (Finding 5, and the patterns below.)
- `knowledge/patterns.json`: removed two "repeat of 004" lines. They were not lessons, and they were wrong because 004 was never killed. Merged two duplicate simulated-trading FCA lines, two content-retainer time lines and two comment-to-DM trading funnel lines. The lists are now 4 / 20 / 16.
- Themes: no merges. Podcast, LinkedIn and sermon clipping are separate buyer niches, not near-duplicates. No gaps are filled yet.

## Recommendations for the owner (I did not change these)
- **Duplicate handling (code):** `duplicate_of` can point at a failed idea (004). Consider ignoring duplicates whose target has no verdict, or clearing the failed 001, 003 and 004 from `past_ideas`.
- **`course_seller` rule wording (settings):** say whose income it means: the creator's, or the business you would run. As written, any creator with a guide link can trigger an automatic kill.
- **Findings with no URL (code):** check why 022's researcher and sceptic returned no findings even though their summaries quote sourced prices.
- **Patterns in the brief (code):** `brief()` passes only the last 12 lines of each pattern list. The older trading lessons no longer reach agents, so the trading lessons might be missed if a trading idea comes in again.
- **Start logging decisions:** `data/decisions.csv` is missing. Without your /go and /kill calls, calibration can only be checked against the agents' own reasoning.
