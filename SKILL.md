---
name: multi-step-data-analysis-agent
description: End-to-end multi-step data analysis (ingest, auditable cleaning, statistics with effect size/CI, SVG+PNG figures, same-source report) on unknown-schema CSV/TSV/TXT/JSON/JSONL/XLSX/SQLite research data. Use for cleaning+statistics+charts+report tasks and Concrete/Iris/Wine-like datasets. One deterministic command does the whole chain and always writes a contract-complete result.json, degrading to partial with limits instead of crashing. Never invents data or significance.
---

# Multi-Step Data Analysis Agent (v2, crash-proof)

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
number; reply using only result.json/report.md.

**If both script paths are missing**, find it: `find / -name run_pipeline.py 2>/dev/null | head`
and run that path with the same flags. **If Python itself fails**, still
deliver: write `/app/output/result.json` yourself containing `case_id`
(from `/input/case.json`), `status:"partial"`, `summary`/`method`/
`effect_size:"not_reported"`/`p_value:"not_reported"`, every other
contract field (`"not_reported"` or sensible empty), `files:["result.json"]`,
`limits:["<exact error>"]`, plus a short `report.md` stating the error.
Never finish without result.json. Never fabricate results.

## What the pipeline does (5 stages, checkpoints in output/checkpoints/)

1. **Ingest**: recursive discovery, decode utf-8-sig→gbk→latin-1, sniff
   delimiter, stdlib XLSX reader, SQLite largest/task-named table (query
   recorded), profile types/missing/levels. Unreadable files are skipped
   with the error logged; next candidate is tried.
2. **Clean** R1–R6: missing tokens→empty (no imputation), sentinels
   (-999/-9999/-200)→missing, non-numeric→missing (originals in
   anomaly_list.csv), category case canonicalisation, exact duplicates
   removed+logged, IQR outliers flagged in `_flags`, never deleted.
3. **Stats**: descriptives; target/group by task.md naming first, then
   name hints; decision table — Welch t / Mann-Whitney (2 groups),
   ANOVA / Kruskal-Wallis (>2), by skew & n — always effect size + 95% CI
   + exact p (never p=0/stars alone), Holm post-hoc, Pearson/Spearman
   correlations, exploratory OLS. No usable group ⇒ descriptive-only,
   `p_value`/`effect_size` = `not_reported`, status partial, and the
   sentence "No hypothesis test was performed; no significance claim is made."
4. **Viz**: 4-panel figure (distribution / predictor scatter / group
   mean±SD+n / missing bars) as pure-text SVG + pure-stdlib PNG.
   No matplotlib dependency, nothing to install.
5. **Report**: report.md + stats_table.md + caption.md + result.json,
   all same-source from stats_results.json; validate_output.py cross-checks.

## Delivery checklist (all in /app/output)

result.json (case_id + all contract fields + status/files/sources/
assumptions/warnings/change_records/checkpoints, limits if partial) ·
report.md · cleaned.csv (`_row_id`,`_flags`) · anomaly_list.csv ·
cleaning_log.json · profile_before/after.json · stats_results.json ·
stats_table.md · figure.svg · figure.png · caption.md ·
run_pipeline.py · validate_output.py.

Status: `ok` = full chain + primary test + validator passes ·
`partial` = usable delivery, something degraded (limits required) ·
`no_analysis` only if truly nothing could be produced (pipeline prefers
partial with explanation). Known shapes: Concrete-like all-numeric →
honest partial primary with full descriptives/correlation/OLS (never bin
into fake groups); Iris-like species groups → ANOVA/Kruskal + Holm;
Wine-like SQLite → table/query in sources. Self-check:
`python3 scripts/self_test.py` (3 shapes + negative cases, all must PASS).
