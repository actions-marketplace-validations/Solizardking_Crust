# Independent audit guide

This guide is for an outside security reviewer. It covers:

- what to review;
- where the trust boundaries are;
- how to build and test the code;
- what the owner's self-review found before the audit.

Crust is [part open source, part proprietary](../LICENSING.md). The owner grants a named auditor the rights needed to review, build and test this repository for the engagement. Agree any publication of findings with the owner first. See [SECURITY.md](../SECURITY.md) for how to report findings.

## Revision

Audit one frozen commit of `main`. Record its full SHA in the report. Findings against any other revision should name that revision.

## What Crust is

Crust is an experimental language and compiler for small on-chain programs. A `.crust` source file can compile to:

- Python, run by the reference interpreter;
- Lean model files and proof obligations;
- native Solana sBPF ELF programs.

The repository also contains:

- **Crust Studio**: a web IDE that runs on loopback by default and in a hosted public mode inside the Docker image;
- **an E2B sandbox runtime**;
- **a GitHub App integration**;
- **CI workflows**, including one that can deploy programs to Solana.

| Component | Paths | Untrusted input | Worst realistic outcome |
|---|---|---|---|
| Compiler front end and interpreter | `compiler/`, `crust.py`, `stdlib/` | `.crust` source | Miscompilation; denial of service through deep nesting or large input |
| Native sBPF back end | `native/`, `crustcli/compile*`, targets `sbpf-*` | `.crust` source, then on-chain accounts and instructions | **A deployed program accepts an account, signer, owner or arithmetic case it should refuse. Funds at risk.** |
| Crust Studio HTTP server | `studio/`, `crustcli/` | Any HTTP client when `CRUST_STUDIO_PUBLIC=1` | Use of the operator's E2B, Trigger or GitHub credentials; SSRF; handling of user keys |
| E2B runtime | `e2b_runtime/` | Code and commands sent to sandboxes | Compute billed to the operator; cross-user sandbox access |
| GitHub App and OAuth | `crustcli/github_app.py`, `crustcli/github_ops.py` | Webhooks, OAuth callbacks | Theft of a user's repository token; forged webhooks |
| CI and deployment | `.github/workflows/`, `Dockerfile`, `render.yaml`, `railway.toml` | Pull requests, `workflow_dispatch` inputs | Leak of the deployer keypair; unintended mainnet deploy |

The native back end is the highest-value target. Its programs are what would hold value on chain. Lean files and receipts in this repository are model-level evidence, not proofs about a specific ELF. The README and the receipts state their scope, so read those statements as claims to verify, not as guarantees.

## Assets and trust assumptions

- **Operator secrets:** `SOLANA_DEPLOYER_KEYPAIR`, `E2B_API_KEY`, Trigger keys, the GitHub App private key and client secret, and RPC provider keys. They live in CI secrets or the hosting environment, never in the tree. A scan of all 321 commits on every branch found no committed keys or tokens. The only hit is a fake `BEGIN RSA PRIVATE KEY` header in a test that checks key material is refused.
- **User secrets:** GitHub OAuth access tokens, held in server memory, and any Solana keypair a user pastes into Studio.
- **On-chain state:** accounts owned by programs Crust compiled.
- **Assumed trustworthy:** Python 3.12, the Agave 2.2.14 release tarball, NodeSource, PyPI packages listed in the `requirements*.txt` files, and E2B's sandbox isolation.

## Build and test

Requirements: Python 3.12 or later. The core suite needs no network and no credentials.

```sh
python3 -m unittest discover -p 'test_*.py'                          # 221 tests, 1 skipped
python3 -m unittest discover -s conformance/tests -p 'check_*.py' -v
python3 -m crustcli compile native/examples/finance_amm.crust --target sbpf-finance-full --out /tmp/full.so
sha256sum /tmp/full.so   # b7cb6b15…e3d1 at 23cb4c6; the bytes are reproducible offline
python3 -m studio        # local Studio on 127.0.0.1:8040
```

The suite above passed on this revision. Agave, LiteSVM and E2B tests are opt-in and need the tools or credentials named in their workflows. Never run them with production keys.

## Owner self-review

### Fixed in this revision

1. **Command injection in the deploy workflow.** `solana-deploy.yml` interpolated the `source` input directly into a shell script, in the job that holds the deployer keypair.
   - Inputs now pass through environment variables.
   - The source path must be a repo-relative file.
   - A test checks that no `${{ }}` expression appears inside any script in that workflow.
2. **Unpinned actions in jobs that handle secrets.** `solana-deploy.yml` and `crust-e2b-ci.yml` used `@v4` and `@v5` tags.
   - Every action in every workflow is now pinned to a commit, and a test enforces it.
   - Checkout no longer persists credentials in those jobs.
3. **Keypair file cleanup.** The deployer keypair was removed only if deployment succeeded. It now goes to a `mktemp` file removed by an `EXIT` trap.
4. **Least privilege.** `crust-e2b-ci.yml` no longer requests `pull-requests: write`, which it never used.
5. **SSRF from the hosted Studio.** User-supplied RPC URLs could point at `http://localhost`, private IP addresses or cloud metadata addresses.
   - In public mode, loopback, private, link-local and unspecified addresses, `*.localhost`, `*.internal` and URLs with embedded credentials are now refused.
   - Local mode keeps `http://localhost` validators.
   - Regression tests cover both modes.
6. **Deploy workflow split.** The build job has no secrets. The deploy job checks the build's SHA-256 before it reads the keypair, and each cluster gets only its own RPC secrets. Mainnet is closed until the owner creates the `solana-mainnet-beta` environment and sets `MAINNET_DEPLOY_ENABLED` there.
7. **Container.** The image is pinned by digest, checks the SHA-256 of the Solana tools, installs hash-locked Python packages and runs as user 10001. Node.js and `curl | bash` are gone.
8. **Installer.** Lean's version manager is a fixed release checked by SHA-256 before it runs, and Python packages are hash-locked.

### Open, for the auditor to assess

1. **Costly hosted routes: sign-in added, please confirm.**
   - On the hosted Studio, every `/api/e2b/*` and `/api/trigger/*` route needs a GitHub session, as do prover and rehearsal requests that use a cloud machine. Without GitHub OAuth set up, those routes stay closed.
   - The GitHub account owns its machines. Starting one is limited to 10 in 10 minutes for each account. The count is in memory, so it restarts with the server.
   - Any GitHub account is accepted, so someone with many accounts can still run up cost. Actions inside a running machine are not counted. When 12 machines are running, a new one closes the oldest.
   - A Studio running on your own computer needs no sign-in, because it uses your own keys.
2. **Keys in transit through the hosted server: closed in the code, please confirm.**
   - `/api/solana/keygen` is gone. `/api/solana/deploy` returns commands to run locally and never signs or sends.
   - Every other Studio request is refused if it carries a field named like a key, or 32 or 64 bytes written as a JSON array. `POST /mcp` has its own argument schemas and is not scanned. This is a safety net: a key pasted as base58 or as words into an unrelated field is not detected.
3. **DNS-based SSRF.** Fix 5 checks hostnames and IP literals but does not resolve names. A public hostname that resolves to a private address still passes. Recommendation: resolve, check and pin the address per request, or use an egress proxy.
4. **Proxy header trust.** The public-mode same-origin check trusts `X-Forwarded-Host`. That is safe only if the hosting proxy overwrites the header, so confirm this for Render and Railway.
5. **Hosted app files are world-readable in the image.** The image runs as an unprivileged user and is pinned by digest and hash, but `COPY . /app` still ships tests and docs. Recommendation: copy only what Studio serves.
6. **CI dependencies without hashes.** The image and the installer use hash-locked files. Most workflows still install `solders` and `z3-solver` by version only, and Lean from Ubuntu's `elan` package.
7. **Repositories generated earlier.** Workflows that Crust writes now have the same split and pins as `solana-deploy.yml`. Repositories created before that still have the old one, which kept the keypair in `/tmp` and ran the latest Crust and Agave. Their owners need to generate it again. New ones run the commit in `CRUST_COMMIT` (`crustcli/github_ops.py`), which has to be raised by hand.
8. **Reporting channel.** `SECURITY.md` names no concrete private channel. Recommendation: enable GitHub private vulnerability reporting before the audit starts.

## Suggested focus, in order

1. Native sBPF code generation: account validation, signer and owner checks, PDA derivation, integer overflow, and CPI. Compare each target against its source semantics and the receipts.
2. Hosted Studio: open items 1 to 4, OAuth state handling, webhook signature checks, and resource limits on compile requests.
3. CI and supply chain: the deploy workflow, secret exposure on pull requests, and the Docker build.
4. Compiler robustness: fuzz the parser and type checker for crashes, hangs and inconsistent results between the interpreter and the generated Python.

## Out of scope unless agreed

- Third-party services: E2B, Trigger.dev, GitHub, RPC providers.
- Any live network, mainnet funds or real keys.
- Marketing material and benchmark claims. These are covered by their own receipts.
