---
id: offline-cargo-registry-blocker
category: toolchain
scope: ctc1-preview
verified_at: 2026-12-21
evidence: crust-onboarding-notes/RECORD.md and /tmp/crust-agent.BfUP6l/preview/ctc1-client-tests.log ("no matching package named `solana-address` found ... required by package `ctc1-client`"); /tmp/crust-agent.BfUP6l/preview/ctc1-transfer.so is 880 bytes, SHA-256 3dcd429c04de41885be6747ee3b79aa0c55a5a2dd14e0aae2d3753dea1f20793
saves: avoids misdiagnosing a dependency-cache gap as a compiler failure, and avoids silently going online
---

# Offline Cargo registry gap stops ctc1-client tests at 41ac10e

Observed on 2026-12-21 at pinned commit `41ac10e` with `CARGO_NET_OFFLINE=true`:

- The Python side built the exact 880-byte `ctc1-transfer.so`, SHA-256 `3dcd429c04de41885be6747ee3b79aa0c55a5a2dd14e0aae2d3753dea1f20793`.
- `ctc1-preview` then failed in the `ctc1-client` tests because `~/.cargo/registry` was not populated: "no matching package named `solana-address` found".
- No `receipt.json` was produced, so runtime replay and Lean were not completed in that run.

Rules:

- Report this as a setup blocker (missing offline Cargo cache), not a compiler defect.
- Never silently drop offline mode (for example by removing `--offline` or `CARGO_NET_OFFLINE=true`) to make the run pass; ask dev before fetching dependencies.
- Report build as succeeded for the ELF, and the later stages by what actually ran.
