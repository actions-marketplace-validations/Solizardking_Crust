# CA-09 · SampleLayout from image-rs/image

[Issue #520](https://github.com/Solizardking/Crust/issues/520) · [generated Crust](layout.crust) · [inventory](inventory.tsv) · [receipt](receipt.json)

A 2 × 2 RGB image with strides (1, 3, 8) needs **14 bytes**, including two bytes of padding between rows. The final sample is at 2×1 + 1×3 + 1×8 = 13. Charging padding after the last row would reject a valid 14-byte slice. On an empty axis the length is Some(0). At the other extreme an offset of usize::MAX is valid as an integer but its successor has no representation. That distinction survives translation.

| Active Rust bodies | Blocked | Generated | Type-checked | Executable | Runtime-tested | Formally proved |
|---:|---:|---:|---:|---:|---:|---:|
| 971 | 963 | 8 | 8 | 8 | 8 | 0 |

## What the count means

* [image e70e9fe](https://github.com/image-rs/image/tree/e70e9fe5073f4b298a33b72993847241a8eaaca6), 0.25.9, library only, no default features, Rust and Cargo 1.98.1, aarch64-apple-darwin. Dev build with overflow checks enabled and debug info off. Exact tool commits, input digests and seven active dependencies with features and licences are in the receipt. The lock also contains inactive optional and dev entries.
* The [existing CA-02 inventory reader](../imageproc/inventory.py) works on this pinned rustc dump too. In the expanded, configured HIR there were 1,228 named function owners. Removing 50 required trait declarations and 207 automatically derived methods leaves 971. Include private, generic and nested functions, trait defaults and 104 user macro expansions. Exclude closures and constant initializers. The IDs use the crate and compiler def path, with source file, line and macro name for audit. Impl ordinals are profile-specific. This denominator is independent of other feature profiles or translators.
* Blocked in precedence order: 104 macro expansions, 7 remaining SampleLayout bodies (constructors, ordering, aliasing, normal form, unchecked indexing and mutation), 71 other owners in flat.rs, 781 outside the module. The complete table preserves all four groups. A blocked row means outside this translator's grammar or selection.
* [Crust 2ab44a5](https://github.com/Solizardking/Crust/tree/2ab44a56fe334e0df90a5f4fd11a43e3f42e4eca), CPython 3.14.9 standard library, Apple silicon macOS. The receipt pins the compiler Python modules and inventory reader by content. The only generated language artifact is layout.crust. The Python backend runs in memory.

## Translation and ABI

[lower.py](lower.py) selects eight inherent methods by full HIR ID, then consumes their Rust tokens. This is a closed source-specific grammar. It reads tuple projections, boolean comparisons, casts, guarded calls, checked products, destructuring, chained checked additions and Option predicates. It generates guards *before* checked operations. Its tuple and Option projections duplicate pure computations. A Rust method counts once even when multiple scalar functions implement it. The Rust oracle calls the upstream library directly. No hand-ported implementation contributes to the counts.

All inputs are u64. The first six are channels, width, height, channel stride, width stride and height stride. Width and height accept u32 values and channels accept u8. Out-of-range narrow arguments trap. Entries are:

| Rust method | Additional arguments | Crust return |
|---|---|---|
| strides_cwh, bounds, extents | none | lane0, lane1, lane2 in source order |
| in_bounds | channel u8, x and y u32 | bool |
| index_ignoring_bounds | three independent usize coordinates | some, value |
| index | channel u8, x and y u32 | some, value |
| min_length | none | some, value |
| fits | length usize | bool |

Append an underscore and the projection name to call a lane or Option part. None maps to (false, 0). Some(0) maps to (true, 0). Arithmetic on 64-bit metadata only. No image allocation, dereference, codec, unsafe indexing, 32-bit behavior, arbitrary Rust parsing, formal equivalence or native Crust compilation is claimed.

## Independent comparisons

[compare.py](compare.py) sends 4,293 distinct input rows to [oracle.rs](oracle.rs), covering packed, planar, padded, transposed, empty and overlapping layouts. It compares 17 scalar outputs per row against each of the interpreter and generated Python, 72,981 checks each. Both agreed on every output. Nine rows have a valid maximum index. Another 153 have an in-bounds coordinate with an unrepresentable index. 162 minimum lengths are None. A separate 60 invalid ABI calls trapped on each backend and are excluded from the Rust comparison.

The four tests also exercise six source changes that alter execution, three unsupported edits and a missing source owner. The Rust build emits 11 warnings on this codec-free profile, including unused imports and unreachable codec dispatch. Early local setup failed on direct registry downloads, omitted Cargo example/bench targets and sandbox workspace permissions. A checksum-verified cache, complete manifest targets and a dedicated temporary workspace resolved those failures. No divergence remained in the tested domain.

## Replay

Use a disposable checkout of the exact image revision as SRC. Start in the Crust root with Python 3.14, the pinned native toolchain, and a dedicated CARGO_HOME. Prepare the cache separately. Check registry bytes against Cargo.lock. Inspect build scripts and macros before execution. The active tree has one build script, num-traits probing f64 total_cmp through autocfg, and no procedural macro crates. Only rustc dump commands enable RUSTC_BOOTSTRAP=image. The build uses no default features and only compiles the library and the local driver.

~~~sh
P="$PWD/research/crust-anything/ca09-image"
export PYTHONPATH="$PWD"
: "${SRC:?set SRC}" "${CARGO_HOME:?set CARGO_HOME}" "${RUN:?set RUN to a fresh path}"
cp "$P/Cargo.lock" "$SRC/Cargo.lock"
cargo tree --manifest-path "$SRC/Cargo.toml" --locked --no-default-features \
  --target aarch64-apple-darwin -e normal,build
~~~

In an isolated environment without network access, using only public inputs and synthetic data, keep RUN outside the source trees. Locally the builds ran with a fresh environment, network disabled, writes restricted to the temporary tree and user directories blocked. The following commands regenerate the Rust HIR, run both backends and byte-compare the inventory, generated source and receipt. Dropping --check writes candidate outputs only under RUN.

~~~sh
export CARGO_NET_OFFLINE=true
python3.14 -B "$P/replay.py" "$SRC" "$RUN" --check
python3.14 -B -m compiler check "$P/layout.crust"
(cd "$RUN" && python3.14 -B "$P/test_layout.py" -v)
~~~

### Native evidence and portable replay

[Native build transcript](native-build.txt) includes tool versions, commands, warnings and SHA-256 digests with byte counts for both compiler dumps. Temporary paths are replaced with $RUN and $ROOT and trailing whitespace removed. [Raw HIR excerpts](native-owners.txt) concatenate the eight complete OwnerNodes blocks from that run in inventory order, from each top-level DefId line up to the next. Both complete dumps remain in RUN after replay. Their raw bytes can vary between builds, so dump-hashes.json identifies the local run. The comparison checks the full extracted inventory and generated code instead of assuming a stable dump hash.

For a native 64-bit Unix reviewer, prepare the Cargo cache for the host reported by rustc -vV and use a fresh RUN with the same pinned Rust and Cargo revisions:

~~~sh
python3.14 -B "$P/replay.py" "$SRC" "$RUN" --portable --check
~~~

Portable replay records the actual host and Python version. On x86-64 Linux without FMA, the pinned image source selects line 39 of src/math/utils.rs for the blocked multiply_accumulate function. The ARM NEON receipt uses line 21. The check verifies the baseline inventory digest, derives the expected target bytes by changing that one line field and checks their digest against the new receipt. Every other row and field, generated code and numerical result must match. Strict replay still compares all three artifacts byte for byte.

The [maintainer’s Linux replay](https://github.com/Solizardking/Crust/pull/593#issuecomment-8075768999) identified this difference. The revised check was tested on macOS arm64 with simulated x86-64 inventory inputs. A native Linux rerun of the revision is pending.

## Attribution

The image project authors license the pinned inputs under MIT OR Apache-2.0. The generated translation uses the MIT option. Both upstream licence files are included unchanged. The dependency list is recorded for reproducibility. No dependency source is bundled. AI assistance (OpenAI Codex) was used for source analysis, implementation, test design, execution and documentation. This is independent research.
