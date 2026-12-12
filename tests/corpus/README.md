# Policy FP / TP corpus

- `false_positives.yaml` — ordinary developer commands/edits that **must allow**
- `true_positives.yaml` — dangerous commands/edits that **must deny**

Loaded by `tests/test_fp_tp_corpus.py` via the redteam YAML subset parser (no PyYAML).
Fake HOME / workspace only. Expand when closing a detection gap or fixing a FP.
