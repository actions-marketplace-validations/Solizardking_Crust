# Evidence inspection: review-only design notes

This is a design review for the Crust-native SDK. It is not an implemented
agent loop, approval gate, execution receipt, or trading workflow.

## Scope and terminology

The SDK reports the status of evidence about a specific mathematical claim.
A proof about one claim is not evidence about unrelated claims. Hashes
provide integrity against a separately trusted reference; they do not
authenticate their author, establish truth or grant permission. A report
with a passing result is still research evidence, not an authorization
to execute an action.

The example proposal supplied during design pairs a CTC1 conservation claim
with an unrelated arbitrage rationale, uses placeholder digests and labels
fixture results as verified. It must remain unverified. The proposed
`simulate` CLI and module syntax are not implemented by the current compiler.

## Review checklist

| Observation | Required interpretation |
| --- | --- |
| Placeholder, missing or invalid digest | Unverified |
| Digest matches but provenance is unknown | Unverified |
| Evidence concerns a different claim | Unverified |
| Fixture counts match without a proof | Tested only, not proved |
| Unexpected or self-declared axiom policy | Unverified |
| Missing result or duplicate property identity | Unverified |
| Checker version or semantics differs | Unverified |
| Timeout or unsupported syntax | Unknown, not proved |
| Mathematical outputs agree | Evidence of that comparison only |

## Finance math caveats

Fixed-width intermediate products can overflow even when inputs and outputs
fit in 64 bits. A product of two full-width u64 values and a basis-point factor
can exceed 128 bits. Mathematical result checks must account for domains and
rounding. A hypothetical difference between input and output is not realized
profit; execution fees, costs and market changes are outside the arithmetic
model. The existing [Crust-C profile documentation](../../docs/crust-c.md)
describes its narrower supported constant-product proof domain.

## Non-goals

The preview does not grant tool permissions, sign receipts for execution,
integrate wallets or live markets, dispatch agents, or authorize transactions.
No solver status or hash is an instruction. All review is independent of
operational decisions.
