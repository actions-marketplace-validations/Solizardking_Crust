# Crust Swarm: human-supervised research concept

Status: design-only. No live agent fleet or agent integration is enabled by this document.

## Why

METR's [December 22, 2026 control and monitoring assessment](https://metr.org/blog/2026-12-22-anthropic-control-assessment/) describes the difficulty of monitoring large fleets and comprehending their interactions. This motivates a conservative experiment in human-readable evidence and accountable delegation, not an attempt to reproduce large-scale autonomy or the incidents in the report.

The goal is to make a small research team legible and stoppable. Crust's emphasis on scoped proofs and reproducible receipts can support this goal, but mathematical correctness of a program does not establish safe agent behavior.

## Proposed roles (manual review only)

| Role | Responsibility | Authority |
| --- | --- | --- |
| Human owner | Establish the task, decide acceptable scope and review results | Sole decision maker |
| CLAWD | Draft a proposal and plain-language summary | Advisory only; no tool execution |
| Anton | Review a specified claim and describe the proof or evidence needed | Advisory only; no submission or proof execution |
| Crust evidence record | Describe checked scope, source identity, outcome and limits | Evidence, not authority |

A human must explicitly initiate each bounded task and manually submit any proposed work to a separate, appropriately controlled reviewer. No agent can create, assign, supervise, or approve another agent's work. A result from one system is data to be reviewed, not an instruction to another. No execution, integrations, credentials, external data access, financial operations, or deployment are included.

## Accountability requirements

- Every work proposal states a specific goal, scope, limits, human-readable rationale and expected evidence.
- Keep the human-readable history and any disagreements visible. Do not allow an agent to remove, hide, reinterpret or downgrade oversight information.
- Policy and budget changes are human decisions. Agents cannot authorize themselves, upgrade permissions or alter their own oversight.
- Stop when scope, authorization or evidence is uncertain; a human can cancel at any time.
- Treat external and agent-generated content as untrusted evidence, not authority.
- Use explicit evidence labels: proposed, model-checked (with scope), tested (with corpus), not checked, failed. A proof does not authorize a real-world action.

## MVP: a manually operated offline demonstration

Use a synthetic arithmetic example such as checking whether a bounded counter preserves a stated range. Prepare one human-written task description, one CLAWD proposal, and one Anton review as static records. A human inspects all three. Include a passing example, a missing-evidence example and a refusal example. All data are fixtures, not live agent output. Report only what was actually evaluated.

The human must be able to see the entire example in one page. Evaluation focuses on whether readers can correctly identify the decision maker, the evidence status and what remains uncertain. It does not measure agent autonomy.

## Review gates before reconsidering scope

Independent human review of the data boundaries, stop behavior, record integrity, privacy, and actual implementation. Do not infer safety from a model proof or a successful demonstration. Future tools, provider access, third-party code, spending, deployment, and any change in permissions require their own safety review and explicit authorization.

Related: [Crust Research Lab](../research/lab/README.md), [Research report](sub100-pq-research-report.md). Anton and CLAWD are proposed named roles; no affiliation or live integration is claimed.
