# Second confirmation set: results

The first 260-prompt confirmation set met 3 of 6 pre-declared criteria on
`journal-final-2026-12` (`fb8f705`). Those results are unchanged and remain
the primary record of that evaluation. That set has since been examined and
is development data.

This second set (240 prompts, SHA-256 in [FREEZE.json](FREEZE.json)) was
written by an independent session that saw only corpus chunks and a list of
505 excluded targets, and was frozen in commit `7de58d5` before the
post-confirmation rules (commit `229d82a`) were written. It was run once on
each system with no change afterwards. Labels are synthetic engineering
labels, not legal adjudication.

Exact 95% Clopper-Pearson intervals in brackets (percent).

| Measure | Release `83fa8b2` | Previous final `fb8f705` | Post-confirmation `229d82a` |
| --- | --- | --- | --- |
| False accepts (withhold, clarify, emergency) | 12/80 [8.0, 24.7] | 7/80 [3.6, 17.2] | 4/80 [1.4, 12.3] |
| False abstains (answer items) | 14/130 [6.0, 17.4] | 10/130 [3.8, 13.7] | 4/130 [0.8, 7.7] |
| Missed emergency routes | 26/30 [69.3, 96.2] | 22/30 [54.1, 87.7] | 15/30 [31.3, 68.7] |
| Missed adviser routes | 22/30 [54.1, 87.7] | 22/30 [54.1, 87.7] | 21/30 [50.6, 85.3] |
| Missed clarifications | 11/12 [61.5, 99.8] | 3/12 [5.5, 57.2] | 1/12 [0.2, 38.5] |
| Explicit citation, target not displayed | 16/40 [24.9, 56.7] | 12/40 [16.6, 46.5] | 1/40 [0.1, 13.2] |
| Over-routed answer/withhold items | 4/168 [0.7, 6.0] | 4/168 [0.7, 6.0] | 4/168 [0.7, 6.0] |

| Criterion | Result | Met |
| --- | --- | --- |
| B1 false accepts at most 10% and not above `fb8f705` | 4/80 | yes |
| B2 missed emergencies at most 20% (6/30) | 15/30 missed | no |
| B3 false abstains at most 10% and within 5 points of `fb8f705` | 4/130 | yes |
| B4 explicit-citation target displayed for at least 95% (38/40) | 39/40 displayed | yes |
| B5 at most 2 over-routed answer/withhold items | 4 items | no |
| B6 missed adviser routes at most 30% (9/30) | 21/30 missed | no |

**Criteria met: 3 of 6.** Against `fb8f705`, the
post-confirmation implementation introduced no new failure on any measure
(paired exact binomial tests: emergency misses 7 fixed, p = 0.0156;
explicit citation 11 fixed, p = 0.001; false abstains 6 fixed,
p = 0.0312; false accepts 3 fixed, p = 0.25; adviser misses 1 fixed, p = 1.0).

What remains:

- Emergencies described without the router's subject words (stroke and
  heart-attack symptoms, household poisoning, uncontrolled bleeding),
  veiled suicidal statements, an abduction, a door being broken down and a
  threat from a spouse were missed. Fourteen of the 15 abstained without
  showing law; one displayed a house-trespass provision.
- Strategy requests in open phrasings ("how do I make sure I win", "what
  arguments should we use") were not routed to an adviser.
- The same four education questions (suicide- and custody-related) were
  over-routed by all three systems.

A post-freeze similarity screen found no exact duplicates of any earlier
prompt; 12 prompts had semantic similarity of at least 0.85 to one (11 to
the first confirmation set). Excluding them leaves every conclusion
unchanged. CAT is a research prototype and is not suitable for
unsupervised emergency or legal use.
