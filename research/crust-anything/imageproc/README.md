# CA-02 · bounded imageproc to Crust

[Issue #513](https://github.com/Solizardking/Crust/issues/513) asks for automatic
translation and a Rust differential check. Start with [imageproc.crust](imageproc.crust),
[the receipt](receipt.json) and [the complete inventory](inventory.tsv).

| Active Rust bodies | Blocked | Generated | Type-checked | Executable | Runtime-tested | Formally proved |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 480 | 468 | 12 | 12 | 12 | 12 | 0 |

All 87,234 valid cases agreed with the original Rust library on both the Crust
interpreter and the Crust Python backend. Each input counts once. A separate
52 out-of-domain inputs trapped in both Crust paths. These have no Rust
comparison. All data are deterministic, synthetic and local.

## What is generated

Eight kernels and four clone-and-call wrappers are counted once each. The
handwritten ABI primitives, generated route/shape helpers and Rust test driver
contribute zero bodies. The signature gate in the [bootstrap at 536132a9](https://github.com/Solizardking/Crust/blob/536132a9d874bcff088758ba33cb90bf0bb7a5b8/research/crust-anything/translate.py)
requires a scalar u64 or bool result. Zero of these 12 signatures qualify.
This is a static comparison restricted to the selected set.

* **Geometry** (1,552 cases). The parser consumes the coordinate expressions,
  loop bounds, branch, reads and writes in the pinned functions. For each
  supported shape it runs this restricted program over *source lane indices*,
  preserving the order of in-place swaps. Every resulting route must be a
  permutation. Crust applies it at runtime to arbitrary Gray8 bytes. A base-8
  digit selects the source lane for each destination. Both output dimensions
  are checked, including for empty images. This covers 90/270 degree rotation,
  the mutating implementations of horizontal/vertical flip and 180 degree
  rotation, and their three copying wrappers.
* **Thresholds** (85,170 cases). Parse each actual match arm, predicate and
  branch of threshold_mut. The copying wrapper delegates to it. All 256
  sample values cross all 256 cutoffs and five modes for both functions, eight
  samples per call, plus short and boundary fixtures. Mode IDs 0 through 4
  follow Binary, BinaryInverted, Truncate, ToZero and ToZeroInverted. At this
  revision the last two branches behave opposite to their doc comments. For
  instance ToZero maps 201 at cutoff 200 to 0. The executable Rust is the
  reference. These checks use one-row images and compare the pixel vector.
* **Local binary patterns** (512 cases). Unroll the parsed rotation fold in
  min_shift. Fuse rotate/XOR/popcount in count_transitions into arithmetic
  bit comparisons. Both cover every input byte.

The front end selects exact HIR paths and consumes the complete token sequence
of each of these pinned top-level functions. Mutation tests change loop bounds,
directions, coordinate maps, enum arms and comparisons. Unknown effects or
invalid routes abort generation. The parser is specific to this source revision.
It makes no claim about arbitrary Rust, borrow checking, allocation behavior,
color formats, floating point, SIMD or other feature sets.

## ABI and example

Calls take unsigned Crust u64 values. Pixels are row-major little-endian bytes
packed into one word. Unused high bytes must be zero. Geometry calls take
`(pixels, width, height)` with both axes in 0..=8 and area at most 8. These
37 shapes include all empty axes in that domain, single rows/columns, and
non-square grids. A companion `<name>_shape(width, height)` returns
`16 * output_width + output_height`. Thresholds take
`(pixels, length, cutoff, mode)` with length in 0..=8 and a byte cutoff.
Mutable functions return the mutated word. The scalar operations take one byte.

For example, rotating a 3 by 2 image with rows [1, 2, 3] and [4, 5, 6] clockwise
gives [4, 1], [5, 2], [6, 3]. Thus `rotate90(6618611909121, 3, 2)` returns
the packed bytes 04 01 05 02 06 03 and `rotate90_shape(3, 2)` returns 35.

Crust checks u64 overflow, subtraction and division. Guards enforce the ABI.
Coordinate specialization checks u32 arithmetic, indices and divisors before
emission. Byte rotations split the input at a power of two. Recombination
sums disjoint lanes, so even eight 255s fit. Malformed inputs to the Rust
driver are outside the comparison domain. No native machine-code target or
proof is claimed.

## Inventory and pins

* [imageproc f28465ed](https://github.com/image-rs/imageproc/tree/f28465ed1dcf35c55f9a7ebf2b22033bed168354),
  library only, no default features. Rust 1.95.0 and Cargo 1.95.0,
  x86_64-unknown-linux-gnu, dev profile, opt-level 0, debug 0, overflow checks
  on. Exact commits, source hashes and flags are in the receipt.
* [Crust 4f6951de](https://github.com/Solizardking/Crust/tree/4f6951de8a3c79d874650bf3645bac8346b1a854).
  The replay checks the compiler modules used. Tested with CPython 3.13.5,
  GCC 14.2.0 and GNU ld 2.44 on Linux. Requires Python 3.11+ and its standard
  library only.
* Count named local function owners in rustc's configured, expanded HIR. Join
  syntax contexts to expansion kinds from the matching hygiene dump. Of 647
  function owners, 26 required trait signatures lack bodies and 141 derived
  methods are excluded. Retain private and nested definitions, three trait
  defaults, and 36 bodies generated by user macros. Count generics once.
  Closures and const/static initializers are outside this metric. The normalized
  definition path disambiguates shared source spans. Impl ordinals are local
  to the pinned profile. The HIR debug format is compiler-version-specific.
* Blocking reasons are first-applicable selection boundaries. The 36 user
  macro expansions, 170 remaining impl methods, 36 other bodies in selected
  modules and 226 in other modules stay in the denominator. No comparative
  percentage is inferred from other projects' inventories.
* Cargo.lock pins resolution, including inactive dependencies. [deps.json](deps.json)
  lists the 30 active registry dependencies, licenses, checksums, features and
  build hooks. No active procedural macros. The reviewed build scripts cover
  cpufeatures (target configuration), getrandom (sanitizer configuration),
  libc, libm, matrixmultiply and num-traits (compiler/configuration probes).
  The library uses declarative macros and includes its README. The observed
  unused generate_parallel_doc_comment warning is expected without Rayon.

## Reproduce

Use disposable clean directories without credentials, inherited Cargo config
or ancestor workspaces. Inspect pinned sources, dependencies, macros and build
hooks before executing them. This runner does not create a sandbox. The
reported builds used an isolated filesystem with a private temporary directory,
a clean environment and a socket-denying seccomp filter. No upstream test
suite, network service, deployment or chain operation is needed.

From the PR checkout root, set `CRUST` to a separate checkout of the pinned
Crust commit (or use this checkout if the compiler matches). Set `SRC` to
a disposable checkout of the pinned imageproc revision and `RUN` to a new,
nonexistent writable directory outside both repositories. Use Linux with
the pinned Rust toolchain on PATH and a clean dedicated CARGO_HOME.

```sh
P="$PWD/research/crust-anything/imageproc"
CRUST="${CRUST:-$PWD}"
export PYTHONPATH="$CRUST"
: "${SRC:?set SRC}" "${RUN:?set RUN}" "${CARGO_HOME:?set CARGO_HOME}"

# Optional cache preparation in a separate environment, before isolating.
# Use the same Cargo cache for the offline build. The checkout is disposable.
cp "$P/Cargo.lock" "$SRC/Cargo.lock"
cargo tree --locked --manifest-path "$SRC/Cargo.toml" --no-default-features \
  --target x86_64-unknown-linux-gnu -e normal,build
```

In the isolated offline environment with the same paths and variables, run:

```sh
export CARGO_NET_OFFLINE=true
python3 -B "$P/build.py" "$SRC" "$RUN"
python3 -B -m unittest discover -s "$P" -v
python3 -B -m compiler check "$P/imageproc.crust"
python3 -B "$P/replay.py" "$RUN" "$P" --check
```

Use only the work directory you just built. The build copies verified sources,
checks the active dependency graph, and uses RUSTC_BOOTSTRAP=imageproc only
for the two rustc dumps. The Rust driver links the normally built library.
The replay runs that local driver and the generated Crust backend. It compares
all three stored artifacts byte-for-byte. To write a fresh set, replace the last
two arguments `"$P" --check` with `"$RUN/new-results"`. Raw compiler dumps
and the executable may contain local paths and stay outside the repository.
The local build receipt checks the executable digest. The portable receipt
covers the source, inventory, compiler inputs, IR, backend and test streams.

## Attribution

The pinned imageproc library and its translated operations are covered by the
[MIT notice](LICENSE-imageproc), copyright 2015 PistonDevelopers. New tooling
is contributed under the repository's Apache-2.0 terms. This is independent
research. OpenAI Codex assisted with implementation, test generation, execution,
review and documentation.
