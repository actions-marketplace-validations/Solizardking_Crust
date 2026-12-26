# R17-03 · What did the check establish?

A **trusted computing base (TCB)** is the set of components we rely on for a result to hold.
For each claim, ask which object someone checked, what they assumed and who did the checking.
The five labels answer different questions. One report can use several.

## Documented

A named source says something at a specific revision.

The CLI states “For education only.”
[`9aa6ff63b8` README.md L6](https://github.com/aeyakovenko/percolator-cli/blob/9aa6ff63b80e403426ba4390a1e23ddefb0c7159/README.md#L6)

Finding that sentence establishes the wording. It gives no result for a build or test.

## Model-level proof

A theorem establishes a stated property within a model, subject to its assumptions.

The Core guide lists “what holds for capital, isolation, new markets and the pools.”
[`8504f03c9f` AUDIT.md L34–36](https://github.com/aeyakovenko/percolator-lean/blob/8504f03c9fceba94c1f2bf6dcb0d2b74b3236329/AUDIT.md#L34-L36)
It says “The promises are proved about the Lean programs.”
[`8504f03c9f` AUDIT.md L112–116](https://github.com/aeyakovenko/percolator-lean/blob/8504f03c9fceba94c1f2bf6dcb0d2b74b3236329/AUDIT.md#L112-L116)

A theorem about the model alone cannot show that a particular executable implements it.

## Compiled-code certificate

A checker records which compiled bytes passed a particular set of checks. Here ELF refers to the executable file.

The earlier README describes a `CheckedArtifact` as evidence that “the compiler's validators accepted an ELF” and adds that “no `CheckedArtifact` of a Percolator program is constructed in Lean.”
[`54c7ebe641` README.md L21–26](https://github.com/aeyakovenko/percolator-lean/blob/54c7ebe641d4ea6b3f3f0e343fb0c023d74c83cd/README.md#L21-L26)

The checked artifact is a premise here. Describing the certificate does not supply one. Validator acceptance alone does not identify the source program or prove an exact-ELF theorem.

## Reproduced

Someone repeated a specified procedure and matched a stated result. Say who, which inputs and what matched.

For nine listed programs, the later README reports “`programs.json` pins the size and SHA-256 of each of the 9, the compile reproduces them”.
[`8504f03c9f` README.md L50–56](https://github.com/aeyakovenko/percolator-lean/blob/8504f03c9fceba94c1f2bf6dcb0d2b74b3236329/README.md#L50-L56)

This is the authors’ report. We did not repeat their build. Matching sizes and hashes or replaying a receipt cannot prove a program property or identify a deployment.

## Independent audit

An outside reviewer examines an identified target and reports the scope, methods, findings and limitations.

The explicit negative example is “No independent production audit is claimed.”
[`8504f03c9f` README.md L3](https://github.com/aeyakovenko/percolator-lean/blob/8504f03c9fceba94c1f2bf6dcb0d2b74b3236329/README.md#L3)
The CLI adds “proofs in Lean are not an audit.”
[`9aa6ff63b8` README.md L6](https://github.com/aeyakovenko/percolator-cli/blob/9aa6ff63b80e403426ba4390a1e23ddefb0c7159/README.md#L6)

Record **no independent production audit claimed** here. A file called `AUDIT.md` or an independent rerun cannot stand in for an auditor’s report. The disclaimer alone cannot establish whether any other review exists.

## Check the quotations offline

Use the four Markdown files from the [Round 17 pins](README.md#published-document-pins).
Stage their exact bytes under `OWNER/REPOSITORY/REVISION/FILE` as listed below.
From that directory, verify the **document** hashes, then read the cited passages.
The commands use Bash 5.2.37, GNU coreutils 8.32 and GNU sed 4.9.

```sh
(
set -e
sha256sum -c - <<'SUMS'
85e555fc4b1445e10b94eb72e153d9fe1b36431f141215cabcee253c751c994e  aeyakovenko/percolator-lean/54c7ebe641d4ea6b3f3f0e343fb0c023d74c83cd/README.md
f2457df614f703e557f2671ad9a9c57bd986d9825e6bc3cd9171799a8ce2dfe7  aeyakovenko/percolator-lean/8504f03c9fceba94c1f2bf6dcb0d2b74b3236329/AUDIT.md
0292aa02d955d63abd2d0523cbf84b8154dff504b506f505e60d682f341ad39d  aeyakovenko/percolator-lean/8504f03c9fceba94c1f2bf6dcb0d2b74b3236329/README.md
faf0ede1386621ae47c994a64f3cf47460c079ef9b319a0f0a14070739e81d56  aeyakovenko/percolator-cli/9aa6ff63b80e403426ba4390a1e23ddefb0c7159/README.md
SUMS

early=aeyakovenko/percolator-lean/54c7ebe641d4ea6b3f3f0e343fb0c023d74c83cd
later=aeyakovenko/percolator-lean/8504f03c9fceba94c1f2bf6dcb0d2b74b3236329
cli=aeyakovenko/percolator-cli/9aa6ff63b80e403426ba4390a1e23ddefb0c7159
sed -n '6p' "$cli/README.md"
sed -n '34,36p;112,116p' "$later/AUDIT.md"
sed -n '21,26p' "$early/README.md"
sed -n '50,56p' "$later/README.md"
sed -n '3p' "$later/README.md"
)
```

We checked four document digests and the quoted text. We produced no executable or proof artifact.
This independent documentation review makes no audit, deployment or affiliation claim.

| Build | Runtime replay (LiteSVM/Agave) | Scoped proof | Lean exact-ELF proof | Deployment |
| --- | --- | --- | --- | --- |
| Not run | Not run | Not run | Not run | Not run |
