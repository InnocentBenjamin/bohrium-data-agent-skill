# Expected output (any case, v3)

`/app/output/` contains the complete five-stage delivery: report.md,
cleaned.csv (with `_row_id`,`_flags`), anomaly_list.csv, cleaning_log.json,
profile_before.json, profile_after.json, stats_results.json, stats_table.md,
stats_descriptives.csv, stats_primary.csv, stats_correlations.csv,
stats_posthoc.csv, figure.svg, figure.png, caption.md, manifest.json
(SHA-256 for every artifact), reproduce.sh, run_pipeline.py,
validate_output.py, checkpoints/01..05.json, result.json (case_id + all
output_contract fields + status/analysis_mode/primary_result/
regression_summary/quality_metrics/deliverable_completeness/workflow_gain/
runtime_metrics/non_fabrication_guards).

status=ok means all five stages completed — including Concrete-like data
with no grouping column (analysis_mode=descriptive_correlation_ols, group
p/effect = not_reported, no fake groups). Verify:
`python3 validate_output.py --input /input --output /app/output` prints
`"ok": true`. Package self-check: `python3 scripts/self_test.py` runs
synthetic Concrete-1030 / Iris-150 / Wine-178-SQLite (integer cultivar)
shapes end-to-end (all status ok) plus negative cases, all PASS.

On bad/empty input the pipeline still exits 0 with a contract-complete
partial result.json (error in limits) plus minimal artifacts — never no output.
