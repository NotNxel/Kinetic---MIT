"""Step 7 — Experiment, ROC Analysis, and Statistical Validation.

For each drone, each second, each buffer shape (steps 4-6): checks whether
any real aircraft is inside the buffer (an alert), and compares against the
Step 3 ground truth to produce True Positive / False Positive / True
Negative / False Negative counts, then True Positive Rate and False Positive
Rate per shape.

Plots TPR vs FPR (ROC) for all three shapes, separately for each of Step 2's
three traffic densities (sparse/medium/dense) — the key question is whether
the winning shape (closest to the top-left corner) changes with density.

Statistical validation: McNemar's test to confirm the shapes' performance
differences aren't just noise; bootstrap confidence intervals via 1000
resamples; a sensitivity analysis shifting the Step 3 ground-truth threshold
by +/-20% to check whether the ranking holds.

Not yet implemented — depends on steps 2-6.
"""
