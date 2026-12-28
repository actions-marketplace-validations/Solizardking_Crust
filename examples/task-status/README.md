# BUILD-03 — Task status state machine (#727)

Original fictional local model. No funds, wallets, keys, signing, broadcasts,
live APIs or deployment. AI assistance (Muse) disclosed; the contributor
reviews and tests everything before submission.

## Model

States: `0 draft, 1 open, 2 in_progress, 3 in_review, 4 done, 5 cancelled`.
Done and cancelled are terminal.

| Action | From | To |
| --- | --- | --- |
| publish | draft | open |
| start | open | in_progress |
| submit | in_progress | in_review |
| approve | in_review | done |
| request_changes | in_review | in_progress |
| cancel | draft/open/in_progress/in_review | cancelled |

Every other state/action pair is refused by a `require`; a refused
instruction saves nothing, so the record is unchanged. Only the task owner
may transition it. A board holds at most 16 tasks (`create_task` refuses at
16). `always` rules: state code ≤ 5, board count ≤ 16, owners immutable.
Each instruction carries `ensure` rules pinning old state, new state and the
transition counter.

Source: `examples/programs/task_status.crust`.

## Reproduce

Base commit `880df33384e25b23af40e5b6dc9d0a031343828c`, Python 3.10+,
z3-solver 5.5.0 via the pinned lock file. From repository root:

```bash
python3 -m pip install --only-binary=:all: --require-hashes -r native/requirements-install.lock
./crust program examples/programs/task_status.crust --out-dir /tmp/task-status-build
python3 examples/task-status/reference.py
python3 tools/negative_tests.py --case task-status
sha256sum examples/programs/task_status.crust examples/task-status/broken_*.crust examples/task-status/reference.py examples/task-status/expected.json
```

Observed locally (2026-12-27):

```
task_status: PROVED. 38 of 38 rules, 4440 bytes
Wrote task_status.idl.json, task_status.proof.json, task_status.so
reference sweep: 66 rows, 12 accepted, all match expected.json
good examples/programs/task_status.crust: PROVED. 38 of 38 rules
broken broken_skip_review.crust: refused, first: approve: ensure old(task.state) == 3
broken broken_terminal_cancel.crust: refused, first: cancel: ensure old(task.state) <= 3
broken broken_publish_done.crust: refused, first: publish: ensure task.state == 1
broken broken_unbounded_board.crust: refused, first: create_task: always task_count <= 16
OK
```

Proof receipt: schema `crust/program-proof/v1`, status `proved`,
ELF 4440 bytes, ELF SHA-256
`876ee11c2a70f073d513c7f491767ab6c8c1d7c6357200d713f5fbeee122c277`.

## Independent reference

`reference.py` imports no Crust code. It sweeps every state (including
unknown codes 6 and 999) × every action (including an unknown action),
board counts 0/1/15/16/17, and five named sequences, against the separate
pinned `expected.json`.

## SHA-256 (at writing)

- task_status.crust `76cf037628ecc1b587ecadf2eacb6e1933c52d1ba41040fbe0a4cb1f3cfd9676`
- broken_publish_done.crust `e074fe114e84f49f98f061dba53726b78f3051fc3f3be31cbab03c54ef32ebb6`
- broken_skip_review.crust `7208f62899c34da3e247d01c011c6e5980baf8d9e73b3a2685c9f47dd7fdc9bc`
- broken_terminal_cancel.crust `7ed158e8372844c5f449aa1b3e965f162e4a62def2583deb784a7a71ff115a4b`
- broken_unbounded_board.crust `4257ebb22c24585d45a7f7c3829381788acf6a8787ad3ff6bf5514172351c3f7`
- reference.py `b1125afb791dbaad8a58cf03b817ed2929ea5b0c481c0620e7d198d3c870c3a3`
- expected.json `76fbe1fe6f335cb183c34ea267290b7a5877cc7a2e3dc90240fc967c926d2b8c`

## Honest limits

- Proof covers only the rules written in the source, on compiled bytes,
  under the documented Crust/Z3 trust assumptions. Not a security audit.
- No deployment, runtime, compute-unit or network behaviour is claimed.
