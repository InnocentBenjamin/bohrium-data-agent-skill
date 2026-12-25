---
name: multi-step-data-analysis-agent
description: Run a complete multi-step data analysis chain on unknown-schema research data (CSV/TSV/JSON/SQLite): ingest and profile, auditable cleaning, descriptive and inferential statistics with a decision-table-chosen test, effect sizes and 95% CIs, Holm-corrected post-hoc comparisons, correlation and exploratory regression, publication-style SVG+PNG figures, and a same-source report whose every number recomputes from the cleaned table. Use when a task asks for end-to-end / multi-step data analysis, cleaning plus statistics plus charts plus report, or analysis of datasets such as UCI Concrete (1030 rows), Iris (150 rows, bezdek labels) or Wine (178 rows). Stage checkpoints allow resume; failures degrade explicitly to partial, never silently. Never invents data, units, n, or significance.
---

# Multi-Step Data Analysis Agent Skill (v1)

> **Execution contract first**: input `/input/case.json` + `/input/task.md`
> (+ data file in `/input`); skill mounted at `/skills/weekly-skill`;
> deliver to `/app/output/result.json` containing `case_id` + **every**
> `output_contract` field verbatim, plus the artifacts below. Budget:
> 64 requests / 900 s / 16384 tokens — the deterministic pipeline below
> does the whole chain in **one** command; spend tokens only on reading
> task.md, running it, validating, and writing the final summary. Do not
> hand-compute or hand-copy any number.

## Harbor execution contract (exact sequence)

```bash
mkdir -p /app/work /app/output
cp /skills/weekly-skill/scripts/run_pipeline.py /skills/weekly-skill/scripts/validate_output.py /app/work/ 2>/dev/null || true
python3 /skills/weekly-skill/scripts/run_pipeline.py --input /input --output /app/output
python3 /app/output/validate_output.py --input /input --output /app/output
cat /app/output/result.json
```

If `/skills/weekly-skill` is absent, locate `run_pipeline.py` in the
submission (`/app/submission/scripts/`) and run it from there. If the
pipeline exits non-zero, read the traceback, fix only the invocation
(path/permission), retry once; if it still fails, deliver `status:
partial` result.json with the error in `limits` — never fabricate
results. After validation passes, reply with the summary, status, and
file list from result.json only.

## The chain (5 checkpointed stages)

| Stage | Does | Artifacts | Checkpoint |
|---|---|---|---|
| 01_ingest | discover data file, decode (utf-8-sig→gbk→latin-1), parse CSV/TSV/JSON/SQLite (largest table, or task-named table; query recorded), profile types/missing/levels | profile_before.json | checkpoints/01_ingest.json |
| 02_clean | rules R1–R6 below | cleaned.csv (`_row_id`,`_flags`), anomaly_list.csv, cleaning_log.json, profile_after.json | 02_clean.json |
| 03_stats | descriptives, decision-table primary test, post-hoc Holm, correlations, OLS | stats_results.json, stats_table.md | 03_stats.json |
| 04_viz | 4-panel figure: (a) distribution (b) strongest predictor scatter+OLS (c) group mean±SD+n (d) missing bars | figure.svg (always), figure.png (matplotlib if present, else pure-Python PNG), caption.md | 04_viz.json |
| 05_report | same-source report + result.json with all contract fields | report.md, result.json, copied run_pipeline.py/validate_output.py | 05_report.json |

**Resume / failure fallback**: each checkpoint stores the source SHA-256;
re-running with unchanged input reuses stage state, `--force` recomputes.
Stage failures degrade explicitly: PNG renderer missing → pure-Python
PNG; stats failure → descriptive-only; no grouping column → no test,
`p_value`/`effect_size` = `not_reported`, status `partial` with
`limits`. A degraded delivery is never labelled `ok`.

## Hard rules (never break)

1. **No invented numbers.** Every statistic recomputes from the source
   via `run_pipeline.py`. Unknown unit/n → `not_reported`.
2. **No significance without a test**: named test + statistic + df +
   exact p (never p=0, never stars alone) + effect size + 95% CI.
   No test ⇒ "No hypothesis test was performed; no significance claim
   is made."
3. **Same-source rule**: report, tables, figures, result.json are
   generated from one results dict (`stats_results.json`);
   `validate_output.py` cross-checks p/effect/rows. Never edit numbers
   in prose by hand.
4. **No silent cleaning**: no imputation by default; outliers flagged,
   never deleted/truncated; duplicates removed only when exact and
   logged with originals in anomaly_list.csv.
5. **Method by decision table, declared before p** (below); rejected
   alternative recorded. Never switch tests for a smaller p.
6. **Multiple comparisons corrected**: Holm by default, family size m
   named; raw p never shown alone.
7. **Contract completeness**: result.json = case_id + all
   output_contract fields + status/files/sources/assumptions/warnings/
   change_records/checkpoints (+limits when partial).

## Cleaning rules R1–R6

R1 missing tokens (`NA/null/?/未知/…`) → empty, counted, not imputed ·
R2 sentinel codes (-999/-9999/-200) → missing, original logged ·
R3 non-numeric in numeric column → missing, original logged ·
R4 category case/whitespace canonicalisation (e.g. `IRIS-SETOSA` →
`Iris-setosa`, majority spelling wins) · R5 exact duplicate rows
removed + logged · R6 IQR-fence outliers flagged in `_flags`, kept.

## Statistical decision table

Variable selection (deterministic): column named in task.md wins →
target name hints (target/strength/score/…) → last numeric column;
group: task-named → group/class/species/type hints → fewest-level
categorical (2–12 levels). Then:

| Situation | Primary test | Effect |
|---|---|---|
| 2 groups, both \|skew\|<1, n≥8/group | Welch t | Hedges g + 95% CI, mean-diff CI |
| 2 groups, skew/small n | Mann-Whitney U | rank-biserial r |
| >2 groups, all \|skew\|<1 | One-way ANOVA | eta² (+omega²), Holm post-hoc |
| >2 groups, skew | Kruskal-Wallis | epsilon², Holm post-hoc |
| no usable group | none (descriptive+corr+OLS) | r/R² with CI; status partial |

Plus Pearson+Spearman correlations vs target (ranked by |r|, CI, exact
p) and exploratory single-predictor OLS on the strongest predictor
(slope CI/p, R²/adj-R², residual SD; association ≠ causation stated).

## Known case shapes (handled, not hard-coded)

- **UCI Concrete (1030 rows, 8 numeric inputs + strength)**: no group
  column → honest partial primary, full descriptives, correlation
  ranking, OLS (expect water/cement-ratio signal), distribution +
  scatter panels. Do not invent groups by binning unless task asks.
- **Iris (150 rows, bezdek labels `Iris-setosa` etc.)**: species =
  group, task-named measurement = target → ANOVA/Kruskal + Holm
  post-hoc; case variants merged by R4.
- **Wine (178 rows, often SQLite)**: largest/task-named table chosen,
  query recorded in sources; cultivar = group, task-named analyte =
  target. Other tables listed, not silently merged.

These shapes are exercised by `scripts/self_test.py` with synthetic
data of identical shape (no UCI data bundled); run it to verify:
`python3 scripts/self_test.py` → 3/3 PASS expected.

## Minimum complete delivery (per case)

report.md (provenance+hash, cleaning table, descriptives, primary
result with effect/CI/p, post-hoc, correlations, regression, figure
guide, anomalies, interpretation boundaries, reproducibility+
checkpoints) · cleaned.csv · anomaly_list.csv · cleaning_log.json ·
profile_before/after.json · stats_results.json · stats_table.md ·
figure.svg · figure.png · caption.md · run_pipeline.py ·
validate_output.py · result.json. Missing artifact ⇒ partial + limits.

## Status table

`ok` = all stages ok + primary test run + validator passes ·
`partial` = delivery usable but a stage degraded / no test possible
(limits required) · `no_analysis` = no usable data rows.
