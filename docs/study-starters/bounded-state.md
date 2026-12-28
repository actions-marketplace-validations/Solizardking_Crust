# Crust Studio study starter: bounded counters and exact arithmetic

Proposed educational companion to [BUILD-10 #900](https://github.com/Solizardking/Crust/pull/900) by Sir1usZ. No contributor source is copied here; the example below is original and intentionally narrow. The upstream contribution is still under review. No live network, wallets, custody, signing, payments or deployment.

## Lesson 1 — Write a pure function

Create `study.crust` in Studio and type:

```crust
fn midpoint(a: u64, b: u64) -> u64 {
    if a <= b { a + (b - a) / 2 }
    else { b + (a - b) / 2 }
}
```

This computes the floor midpoint without forming a potentially overflowing sum. Run `crust check study.crust` and use the Studio evaluator or `crust eval` to compare (4, 10) → 7, (10, 4) → 7, (3, 10) → 6 and equal inputs (42, 42) → 42. Consult `crust eval --help` for your pinned CLI syntax.

## Lesson 2 — Prove a fictional ledger

When #900 is merged, open its `examples/build10-reusable-starter/quota_starter.crust` in Studio. Read the invariant `used <= cap`, postconditions and monotonic epoch rules. Run:

```sh
crust program examples/build10-reusable-starter/quota_starter.crust --out-dir build/study
```

Inspect the generated IDL, ELF and proof receipt. A green receipt means the written rules passed under the checker's model, not that all possible behavior was audited.

## Independent reviewer evidence (Dec 27)

At submitted head 0071a8abd8a6153fb8f9d766d49f12d22033b831:
- 3,600 ordinary positive cases across 18 helpers, interpreter/generated Python/separate arithmetic oracle, no mismatches.
- 2,776-byte ELF SHA-256 `508ad013481be15a33ded5f0042fa9049f4c0e8d4eefcf055d16095cf4b7d170`.
- IDL SHA-256 `8f2b815e769085af559d62584623ed1456deb218eaa092c31dc2a4513743a8b0`.
- Z3 5.5.0: 27/27 written rules, 134 paths, 2,254 queries; receipt matched except elapsed time.
- Local runtime, contributor control suite and hosted CI not completely checked. No whole-program safety or production claim.

## Studio integration acceptance checklist

- [ ] #900 reviewed and merged with original contributor attribution.
- [ ] Study card points to immutable merged source; do not duplicate the standard library in the front end.
- [ ] Show source, expected exercises, compilation, IDL, and written-rule receipt in separate tabs.
- [ ] Verify desktop and mobile, one-click local compile/check, honest errors and accessible controls.
- [ ] No wallet connection required; no deploy button in study mode.
- [ ] Independently verify supported language features and update docs before enabling.

Credit: Sir1usZ for the BUILD-10 contribution and the Crust community.