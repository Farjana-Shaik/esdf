# ESDF Verification & Benchmark Results

All numbers below are directly measured against `esdf_test` seeded with the 31 baseline policies.

## Scenario & Conflict Resolution Accuracy (42 Scenarios)

| Metric / Resolver | Correct | Total | Accuracy |
| :--- | :---: | :---: | :---: |
| Decision Accuracy (MEPCR Verdict + Winner) | 42 | 42 | 100.00% |
| Conflict / Verdict Accuracy — MEPCR | 42 | 42 | 100.00% |
| Verdict Accuracy — First-Match Baseline | 42 | 42 | 100.00% |
| Verdict Accuracy — Deny-Overrides Baseline | 17 | 42 | 40.48% |
| Default-Deny Correctness | 6 | 6 | 100.00% |

## Evaluation Latency (100 Measured Runs via `/evaluate`)

| Metric | Measured Value |
| :--- | :---: |
| Mean Latency | 164.40 ms |
| Median Latency | 157.25 ms |
| p95 Latency | 219.41 ms |

## Audit Chain Verification (`verify_audit_chain()`)

| Chain Size | Valid | Measured Verification Time |
| :---: | :---: | :---: |
| 1,000 entries | True | 9.65 ms |
| 10,000 entries | True | 60.17 ms |
