# Batched arithmetic comparison

Follow-up to the per-input benchmark: both paths return the same ordered
49-pair batch (98 checked-u64 arithmetic outcomes). Monty receives one
fixed expression and one list per batch; Crust invokes the existing
in-process interpreter for each result inside a host list construction.
The warm timing measures each full batch call and result construction;
oracle validation is outside the measured interval. No external calls or
untrusted source are supplied.

Two local executions on AMD EPYC 9V74 / Linux x86-64, Python 3.12.16,
Monty 1.7.0 (client and runtime both 1.7.0; typing-extensions 4.16.0).
Each execution validates a warm-up and then 31 alternating samples per
engine. All results matched in both executions, and the ordered result
digest was identical.

| Run | Crust median | Monty median | Monty/Crust |
| --- | ---: | ---: | ---: |
| 1 | 0.1888 ms | 0.4289 ms | 2.27 |
| 2 | 0.1821 ms | 0.3002 ms | 1.65 |

Batching narrows the observed difference substantially relative to the
98-request comparison in #214. The two interfaces still have unequal
isolation and serialization boundaries. These data do not show isolated
Crust outperforming Monty, and are not a general security or performance
claim. Raw samples, including outliers, are preserved. No timing threshold
is enforced.

Reproduce from the repository root in a Python environment with the
pinned official Monty package and dependencies, using
`python sdk/crust-native/monty-batch-comparison.py`.
The script emits a new observation; timing values will differ, but the
outcome digest should match. The receipt wraps both observations.
