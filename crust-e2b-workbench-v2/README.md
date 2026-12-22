## Crust Workbench v2: standalone CLI, Solana readiness and Alpha replay
Copy the included e2b_runtime files into an authorized Crust checkout at c8dcd25657eb0941f9e1ac47e78cf3f3a296a567. The evidence folder records the local Linux test, not a hosted E2B build. The standalone binary is built by the template; the kit includes its local build checksum, not the executable.

This is a separate template definition, not a replacement for the live
desktop template. It packages a Linux x64 standalone Crust CLI and its
third-party notices, Lean 4.36.0 verified against the release archive
digest, and pinned Solders and ML-DSA library dependencies.
The workbench starts as an unprivileged user, with no HTTP service,
wallet or user key. Supported named jobs are compiler smoke,
offline Solana readiness, and synthetic Alpha checkpoint replay.
The runner disables guest network access and kills the VM on exit.

Preview the bootstrap script without a token or provider call:
```sh
python3 -m e2b_runtime.workbench_template --print-install
```

For an authorized team-only E2B build, use a fresh API key from a local
secret store. Do not paste the key or put it in the image, source or logs.
Confirm E2B may process this pinned Crust revision under your terms.
Verify workspace visibility and your build limits before starting.
Run from the repository root in an environment with E2B 2.67.1:
```sh
python3 -m e2b_runtime.workbench_template --alias crust-workbench-v2 \
  --confirm-build --ack-authorized-source-upload
python3 -m e2b_runtime.workbench_run alpha-replay \
  --template 7raurck3ln1r2nwo1tl0 --out /tmp/crust-alpha-e2b --confirm-run
```
Use the returned immutable template ID rather than a mutable alias for
production configuration. Do not publicly share the snapshot, embedded
sources or compiled artifacts. Build receipts are local conformance
evidence, not external attestation, a chain deployment or a proof of all
Crust execution. The desktop/VNC template is unchanged.
