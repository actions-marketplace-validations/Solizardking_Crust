# `crust bench`

`crust bench` replays compiled sBPF ELFs that share one ABI in local
LiteSVM and writes a verifiable receipt. Comparison rules follow
[native/PERFORMANCE.md](../native/PERFORMANCE.md): same runtime,
identical inputs, full observable behavior before any CU claim, whole
ELF bytes, accepted and rejected CU separately, and exact SHA-256
hashes.

```sh
python3 -m pip install --only-binary=:all: -r native/requirements-replay.txt
python3 -m crustcli bench draft-amm
python3 -m crustcli bench schedule-b --json --out /tmp/schedule-b.bench.json
python3 -m crustcli bench draft-amm --against anchor=/path/to/anchor.so
```

Ready-to-run demos:

| Demo | What it replays |
| --- | --- |
| `draft-amm` | Current `sbpf-draft-amm` ELF on the 0tx controls and 100-swap sequence |
| `schedule-b` | Curve v2 Schedule B kernel: `total = floor(G*100/10000)`, `creator = floor(G*50/10000)`, `protocol = total - creator` | <!-- pragma: allowlist secret -->

`--against name=elf` adds another image with the same ABI (Anchor,
Pinocchio, Rootbit, or a second Crust build). If behaviors differ, the
command exits 2 and does not treat the CU columns as a comparison.

The draft AMM demo also cites `native/receipts/draft-amm-802.json`.
Those Rootbit figures were measured on LiteSVM 0.13.1 and are labeled
as external receipts. A same-VM run of Crust, Rootbit and Rattle is in
`native/receipts/draft-amm-same-vm.json`.

The receipt JSON includes ELF SHA-256, byte size, instruction count,
and accepted/rejected CU. The default stdout is a markdown table.
These are local development measurements on synthetic fixtures. They
are not a leaderboard result, an audit, or a deployment.
