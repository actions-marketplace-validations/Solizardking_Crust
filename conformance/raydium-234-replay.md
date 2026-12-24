# Independent replay of the Raydium quote benchmark

Kevin Ehrentraut ([GitHub](https://github.com/kevkaseeker-source), [X @KEBNH123](https://x.com/KEBNH123)), 23 December 2026. Local reproduction with Codex assistance. [Benchmark revisions and SHA-256 digests](raydium-234-replay.json).

I reproduced [#234](https://github.com/Solizardking/Crust/pull/234) using the [pinned procedure](https://github.com/Solizardking/Crust/blob/dc048e76da54b1ec2a3955a68ab72394eab07e2a/docs/raydium-same-vm-benchmark.md). Two unmodified runs and a diagnostic replay produced byte-identical JSON matching the [upstream receipt](https://github.com/Solizardking/Crust/blob/dc048e76da54b1ec2a3955a68ab72394eab07e2a/native/receipts/raydium-cp-swap-same-vm.json). All four ELF hashes matched.

Each run tested 44,636 inputs per program. Of these, 31,752 were accepted, 12,384 were refused within the domain and 500 were rejected outside it. No cases were skipped. There were zero output or acceptance disagreements. The diagnostic run recorded 178,544 program observations. A separate Python integer calculation checked each quote or refusal and recomputed the accepted-case statistics.

| Accepted inputs | Mean CU | Median | p95 | Max | ELF bytes |
|---|---:|---:|---:|---:|---:|
| Crust | 198.97 | 179 | 331 | 374 | 2,576 |
| Rust quote only | 638.21 | 704 | 979 | 1,224 | 8,256 |
| Rust verbatim, opt-z | 995.97 | 974 | 1,338 | 1,525 | 9,328 |
| Rust verbatim, release | 1,371.11 | 1,302 | 1,331 | 1,994 | 10,824 |

Crust used 68.82% fewer mean CU than quote-only Rust on accepted inputs. The verbatim variants include additional accounting in source. The comparison covers synthetic pricing arithmetic. It excludes full swap costs, tuned Rust fast paths, live pools and security review. A shared error code does not establish agreement on the reason for refusal.

### Replay details

Ubuntu 24.04.3 on WSL2 x86_64, Python 3.12.3, solders 0.29.0 (LiteSVM), host Rust 1.97.1, cargo-build-sbf 4.0.0, platform-tools v1.53, sBPF Rust 1.89.0, target v3. Offline after dependency setup. Two initial builds stopped before testing due to missing linker components. With those restored, the cold run took 60.59 seconds and the cached run 32.70 seconds, excluding installation.

To check the input digest, concatenate each 80-byte instruction payload once in generator order, including the 500 outside-domain cases. Each payload consists of ten little-endian u64 words in this order: x, y, gross, trade, creator, creator_on_input, minimum, protocol, fund, zero. Hash the resulting bytes with SHA-256.
