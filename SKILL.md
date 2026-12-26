---
name: multi-step-data-analysis-agent
description: End-to-end multi-step data analysis (ingest, auditable cleaning, statistics with effect size/CI, SVG+PNG figures, same-source report, hash manifest) on unknown-schema CSV/TSV/TXT/JSON/JSONL/XLSX/SQLite research data. Use for cleaning+statistics+charts+report tasks and Concrete/Iris/Wine-like datasets. One deterministic command completes all five stages with status ok (group test, or descriptive+correlation+OLS when no grouping column exists — never fake groups/significance) and always writes a contract-complete result.json, degrading to partial with limits instead of crashing.
---

# Multi-Step Data Analysis Agent (v3, complete delivery + crash-proof)

## FIRST ACTION — run this one command, before reading anything else

```bash
mkdir -p /app/work /app/output
python3 /skills/weekly-skill/scripts/run_pipeline.py --input /input --output /app/output || python3 /app/submission/scripts/run_pipeline.py --input /input --output /app/output
python3 /app/output/validate_output.py --input /input --output /app/output; cat /app/output/result.json
```

That is the whole job. The pipeline auto-discovers data anywhere under
`/input` (nested dirs OK; csv/tsv/txt/json/jsonl/xlsx/sqlite), reads
`case.json`/`task.md` wherever they are, tolerates encoding/delimiter/
decimal-comma/ragged rows, and **always** writes `/app/output/result.json`
with `case_id` + every `output_contract` field — even on bad/empty input
(`status: partial`, error in `limits`, no fabricated numbers). It exits 0
whenever result.json exists. Do not hand-compute, hand-copy, or edit any
number; reply using only result.json/report.md. Quote `status`,
`analysis_mode`, the headline result in `summary`, and the artifact list.

**If both script paths are missing**, find it: `find / -name run_pipeline.py 2>/dev/null | head`
and run that path with the same flags. **If Python itself fails**, still
deliver: write `/app/output/result.json` yourself containing `case_id`
(from `/input/case.json`), `status:"partial"`, `summary`/`method`/
`effect_size:"not_reported"`/`p_value:"not_reported"`, every other
contract field (`"not_reported"` or sensible empty), `files:["result.json"]`,
`limits:["<exact error>"]`, plus a short `report.md` stating the error.
Never finish without result.json. Never fabricate results.

## Status semantics (v3: ok = complete five-stage delivery)

- `ok` — all five stages completed and every artifact below is present.
  `analysis_mode` records what was applicable: `group_test` (between-group
  test ran) · `descriptive_correlation_ols` (no usable grouping column, so
  complete descriptives + correlation ranking + exploratory OLS; group
  `p_value`/`effect_size` = `not_reported`, no significance claim, **never
  bin a numeric column into fake groups**) · `descriptive_only`.
  Absence of a grouping column is a complete delivery, not a failure.
- `partial` — real degradation only (unreadable/empty data, a stage failed,
  too few rows); `limits` required, minimal real artifacts still delivered.
- `no_analysis` — only if truly nothing could be produced.

## What the pipeline does (5 stages, checkpoints in output/checkpoints/)

1. **Ingest**: recursive discovery, decode utf-8-sig→gbk→latin-1, sniff
   delimiter, stdlib XLSX reader, SQLite largest/task-named table (query
   recorded), profile types/missing/levels; integer-coded grouping columns
   (Wine cultivar 1/2/3) recognised by name, task-named columns matched on
   word boundaries. Unreadable files skipped with error logged.
2. **Clean** R1–R6: missing tokens→empty (no imputation), sentinels
   (-999/-9999/-200)→missing, non-numeric→missing (originals in
   anomaly_list.csv), category case canonicalisation, exact duplicates
   removed+logged, IQR outliers flagged in `_flags`, never deleted.
   Full-precision values; canonicalisation map + IQR fences in cleaning_log.
3. **Stats**: descriptives; group selected first and excluded from outcome
   candidates (never target==group; integer label column named `target` is a
   grouping column), outcome by task intent (outcome-name hint, then
   verb-object "predict/compare X", then earliest non-predictor mention —
   "predict strength from cement…" picks strength, not cement), then name
   hints; decision table — Welch t / Mann-Whitney (tie-corrected) for
   2 groups, ANOVA / Kruskal-Wallis (exact chi-square p) for >2, by skew
   & n — always effect size + 95% CI (bootstrap B=500 seed 42 for
   eta²/epsilon²) + exact p (never zero/stars alone), branch-matched Holm
   post-hoc, Pearson/Spearman correlations, exploratory OLS. No group ⇒
   `descriptive_correlation_ols` mode above, still `status: ok`.
4. **Viz**: same 4 panels in labelled SVG and pure-stdlib PNG, both from
   the one stats dict: distribution / predictor scatter + OLS line /
   group mean±SD+n (or |correlation| ranking when no groups) / missing
   bars. SVG and PNG fail independently; both must succeed for `ok`.
5. **Report + evidence**: report.md, stats_table.md, stats_descriptives/
   primary/correlations/posthoc.csv, caption.md, result.json — all
   same-source from stats_results.json; manifest.json hash-lists every
   artifact (SHA-256+bytes, source hash, stage timing, seed);
   reproduce.sh re-runs pipeline+validator in one command;
   validate_output.py cross-checks numbers, hashes and honesty guards.

## Delivery checklist (all in /app/output)

result.json (case_id + all contract fields + status/analysis_mode/
primary_result/regression_summary/quality_metrics/
deliverable_completeness/workflow_gain/runtime_metrics/
non_fabrication_guards/files/sources/assumptions/warnings/
change_records/checkpoints, limits only if partial) · report.md ·
cleaned.csv (`_row_id`,`_flags`) · anomaly_list.csv · cleaning_log.json ·
profile_before/after.json · stats_results.json · stats_table.md ·
stats_descriptives.csv · stats_primary.csv · stats_correlations.csv ·
stats_posthoc.csv · figure.svg · figure.png · caption.md ·
manifest.json · reproduce.sh · run_pipeline.py · validate_output.py ·
checkpoints/01..05.json.

Gain is stated only as measured facts (stages in one command, zero
external dependencies, elapsed seconds, artifacts generated) — no invented
time-saved claims. Known shapes: Concrete-like all-numeric →
`descriptive_correlation_ols`, status ok; Iris-like species → ANOVA/
Kruskal + Holm; Wine-like SQLite (integer cultivar) → group test, table/
query in sources. Self-check: `python3 scripts/self_test.py`
(3 shapes all status ok + negative cases, all must PASS).
