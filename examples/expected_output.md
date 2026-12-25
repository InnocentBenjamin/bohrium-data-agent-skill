# Expected output (any case)

`/app/output/` contains: report.md, cleaned.csv (with `_row_id`,`_flags`),
anomaly_list.csv, cleaning_log.json, profile_before.json,
profile_after.json, stats_results.json, stats_table.md, figure.svg,
figure.png, caption.md, run_pipeline.py, validate_output.py,
checkpoints/01..05, result.json (case_id + all output_contract fields).

Verify: `python3 validate_output.py --input /input --output /app/output`
prints `"ok": true`. Package self-check: `python3 scripts/self_test.py`
runs synthetic Concrete-1030 / Iris-150 / Wine-178-SQLite shapes
end-to-end (pipeline + validator + assertions), all PASS.

On bad/empty input the pipeline still exits 0 with a contract-complete partial result.json (error in limits) plus minimal artifacts — never no output.
