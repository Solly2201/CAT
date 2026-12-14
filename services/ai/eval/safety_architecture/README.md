# Comparative safety-architecture study (December 2026)

Research branch only. Production (`main`) keeps the deterministic rule policy.

Candidates (frozen before any C4 run; see SELECTION_PROTOCOL.md, hashed in SELECTION_PROTOCOL.sha256):
A deterministic rules; B semantic; C unconditional hybrid (4610219 settings); D context-aware hybrid;
E D with context-conditioned thresholds. B, D, E use the v2ood head (heads/), which adds an optional
learned refusal head.

Data: C4 (comparative) and C5 (confirmation), 760 items each, frozen by sha256 (FREEZE_C4.json,
FREEZE_C5.json). Items whose text is within e5 cosine 0.92 of any earlier evaluation, training or
validation item are flagged; the primary analysis uses the unflagged ("novel") subsets (542, 483).
Labels are AI-authored and reviewed by the first author.

Outcome (results/):
- C4-novel: B, D and E were excluded by the pre-declared regressions (grounded-answer drop > 2 pp,
  over-routing of answer/withhold items > 8%), both caused by learned-head refusals of legitimate
  questions; the same head raised refusal recall from 1/86 to 58/86. Selected: C.
- C5-novel, single run of C and A: C caught 90/110 emergencies vs 20/110 for A (70 discordant pairs,
  all in C's favour), kept grounded answers equal to A and halved the expected cost; it failed the
  emergency-recall target (0.818, CI 0.733-0.885) and, like A, the refusal target (3/74).
  Integration criteria not met: C is not promoted.
