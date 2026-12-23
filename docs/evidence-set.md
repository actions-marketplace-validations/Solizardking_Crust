# Evidence sets (draft)

A proof about a Lean model and a proof about compiled bytes are different things. An evidence set keeps both in one file and keeps them apart. The format is a draft, so it can still change.

[The example](../examples/evidence-set/agent_budget.json) is a spending limit for an AI agent, checked twice:

| Row | What was checked | By |
| --- | --- | --- |
| `model` | Two theorems about [a model written by hand](../examples/evidence-set/AgentBudget.lean) | The Lean kernel |
| `executable` | The rules in [the Crust program](../examples/programs/agent_budget.crust), and that its bytes do what the source says | Crust, with Z3 |

## Try it

You need Lean 4.36.0 and Z3. No network, wallet or key is used.

```bash
python3 -m verify.evidence_set check examples/evidence-set/agent_budget.json
```

`check` trusts nothing in the file. It does all the work again and lists what differs. It exits with 0 when everything matches and is proved, 1 when something differs or is not proved, and 3 when it could not finish. Checking a Lean file can run code in it, so use a container for files from people you don't trust.

## The format

The schema is `crust/evidence-set/draft-1`. Each row has:

| Field | What it holds |
| --- | --- |
| `kind`, `scope` | `model` or `executable`, and a fixed sentence that says what the row is about |
| `tool` | Names and versions |
| `source` | A relative path and its SHA-256 |
| `artifact` | Size and SHA-256 of the compiled program. Always null for a model |
| `obligations` | Each has an id, a verdict, and a reason if it was not proved |
| `assumptions` | What the result rests on. Never empty |

- **Only `proved` is a pass.** The other verdicts are `refuted`, `unresolved` and `not_run`.
- **There is no overall verdict.** A proved model never vouches for a program.
- **Unknown fields, unknown verdicts and missing parts are refused.** The same evidence always gives the same bytes.

## What it does not tell you

- Whether the model matches the program. A person has to judge that.
- Whether a deployed program has these bytes. Matching hashes are not an audit.

## Next

Anton does not write this format yet. Here the Lean kernel checks the model directly. The next steps are an Anton export and separate rows in Studio.
