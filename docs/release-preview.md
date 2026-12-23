# Crust release preview

The release-preview workflow builds and smoke-tests separate Linux x64
(glibc), Apple Silicon macOS, Intel macOS, and Windows x64 CLI packages.
A pull request builds without publishing artifacts. An explicit workflow
dispatch preserves archives, SHA-256 files, and a VSIX as Actions artifacts.
This does not create a GitHub Release or publish to the Marketplace.

The standalone CLI includes Python and the frozen gate corpus. Use the
pinned Lean 4.36.0 executable via CRUST_LEAN or an existing Lean installation
for prove, verify, and gate. The CLI does not install Lean. Run proofs only
on trusted Crust specs and receipts: they contain Lean code. No native
Solana, Bitcoin, Ethereum, or Zcash bytecode is produced. Preview binaries
are not signed or notarized.

## VS Code

Install the VSIX with Extensions → Install from VSIX. Open a .crust file
for highlighting or insert crust-spec, crust-fn, or crust-obligation.
Set Crust: Executable in User Settings to an absolute trusted CLI binary
path to get source errors on open or save. The extension disables
diagnostics in untrusted workspaces and does not send source anywhere.

## Before a public release

- Check branch CI on all target OSes and install the VSIX in desktop VS Code.
- Verify checksums and archives outside the source tree.
- Confirm distribution terms for the project and its packaged
  dependencies, the Marketplace publisher identity, and platform signing.
- Publish only after review. Do not treat CI previews as production releases.
