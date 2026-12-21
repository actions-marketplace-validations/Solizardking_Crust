# Crust Model Check for GitHub Actions

The action needs Python 3.10+ and Bash. Check and compile use no prover,
service token, wallet, or network. Gate additionally requires Lean 4.36.0
preinstalled on the runner; it only runs the frozen corpus bundled with
the action, never Lean text supplied by the caller's workspace.

For the first internal test, check out the Crust preview in GitHub
Actions and use the local action. The sample repository workflow does
this and checks the compile artifacts. Consumers should pin the public
action to a reviewed full commit SHA once distribution is approved.

```yaml
- uses: ./
  id: crust
  with:
    mode: compile
    spec: chains/examples/solana_transfer.crust
    chain: solana
```

Check mode parses and type-checks a Crust file. Compile emits a Lean model,
proof obligations and compact source into the path in the package-dir
output. Neither claims a proof was checked. Gate verifies the bundled
model-only corpus locally. None of those modes verifies native or deployed
bytecode.

`verify-artifact` is opt-in. It checks a workspace-relative sBPF `.so` or
ELF against an ABI profile and writes a receipt. See
[verify-artifact.md](verify-artifact.md). The fidelity output is
`artifact-proved-model`, `artifact-replay-only`, or `artifact-unknown`.
Those labels are not an on-chain verification claim.

```yaml
- uses: ./
  with:
    mode: verify-artifact
    artifact: dist/program.so
    abi: abi.json
```

Use an ordinary pull_request job with minimal permissions and no secrets.

## Marketplace release

After the PR and CI are reviewed, use GitHub's release form and its
Marketplace option. The root action.yml declares the name, branding,
inputs and outputs. Confirm the Marketplace name, the copyright holder's
proprietary distribution terms and any terms that require acceptance
before publishing. No release, tag, or listing is created by this code.
