# Reference: known case shapes & handling notes

Synthetic shape replicas live in `scripts/self_test.py` (no UCI data bundled,
licence-clean). Shapes mirror the brief: UCI Concrete 1030 rows, Iris 150
rows with bezdek labels (`Iris-setosa/versicolor/virginica`), Wine 178 rows
delivered via SQLite.

- Concrete: all-numeric, target `strength` by name hint; no group column →
  primary test = none, status partial with limits, but descriptives +
  correlation ranking + OLS + figures complete. Never bin age into fake
  groups unless task.md asks.
- Iris: `species` group (R4 merges case variants), target = task-named
  measurement; expect ANOVA (skew small) + Holm post-hoc, eta² large.
- Wine/SQLite: pick task-named table else largest; record table + query in
  result.json sources; `cultivar` group, target = task-named analyte
  (e.g. alcohol). Extra tables are listed in profile, never merged silently.

General: column named in task.md always wins over heuristics for both
target and group; selection + assumption values are written to
result.json assumptions and report §4, so a reviewer can see why a test
was chosen and what was rejected.
