//! Oracle for 17 functions of dtolnay/ryu at commit
//! 75f9e707e77c89717ffb9c2a01fe2c28a016cc82 (default features).
//!
//! The ryu sources are pulled in unmodified with include!(). Nothing from the
//! ryu checkout is copied or edited here. Private functions are reached through
//! small wrapper functions defined inside the module that includes the file.

use std::collections::HashSet;
use std::env;
use std::hash::Hash;
use std::io::{self, BufWriter, Write};
use std::panic::{catch_unwind, AssertUnwindSafe};
use std::process;

// ---------------------------------------------------------------------------
// Unmodified ryu sources (default features: "small" is not enabled).
// ---------------------------------------------------------------------------

#[allow(dead_code, unused_imports)]
mod common {
    include!("../../ryu/src/common.rs");
}

#[allow(dead_code, unused_imports)]
mod d2s_full_table {
    include!("../../ryu/src/d2s_full_table.rs");
}

#[allow(dead_code, unused_imports)]
mod d2s_intrinsics {
    include!("../../ryu/src/d2s_intrinsics.rs");
}

#[allow(dead_code, unused_imports)]
mod d2s {
    include!("../../ryu/src/d2s.rs");
}

#[allow(dead_code, unused_imports)]
mod f2s_intrinsics {
    include!("../../ryu/src/f2s_intrinsics.rs");

    // pow5factor_32 and mul_shift_32 are private to their module; these
    // wrappers only forward the call to the original function.
    pub fn call_pow5factor_32(value: u32) -> u32 {
        pow5factor_32(value)
    }

    pub fn call_mul_shift_32(m: u32, factor: u64, shift: i32) -> u32 {
        mul_shift_32(m, factor, shift)
    }
}

// ---------------------------------------------------------------------------
// Fixed-seed SplitMix64.
// ---------------------------------------------------------------------------

const SEED: u64 = 0x75f9_e707_e77c_8982;
const RANDOM_PER_FUNCTION: usize = 2000;

struct SplitMix64 {
    state: u64,
}

impl SplitMix64 {
    fn new(seed: u64) -> Self {
        SplitMix64 { state: seed }
    }

    fn next_u64(&mut self) -> u64 {
        self.state = self.state.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = self.state;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        z ^ (z >> 31)
    }

    fn next_u32(&mut self) -> u32 {
        (self.next_u64() >> 32) as u32
    }
}

/// One deterministic stream per function: seed + function index.
fn stream(index: u64) -> SplitMix64 {
    SplitMix64::new(SEED.wrapping_add(index.wrapping_mul(0x9E37_79B9_7F4A_7C15)))
}

// ---------------------------------------------------------------------------
// Edge-case helpers.
// ---------------------------------------------------------------------------

fn push_unique<T: Eq + Hash + Copy>(list: &mut Vec<T>, seen: &mut HashSet<T>, v: T) {
    if seen.insert(v) {
        list.push(v);
    }
}

/// 0 (if allowed), 1, and p^k - 1, p^k, p^k + 1 for p in {2, 5, 10}, as long
/// as the value is <= max and does not overflow the type.
fn scalar_edges_u64(max: u64, include_zero: bool) -> Vec<u64> {
    let mut list = Vec::new();
    let mut seen = HashSet::new();
    if include_zero {
        push_unique(&mut list, &mut seen, 0);
    }
    push_unique(&mut list, &mut seen, 1);
    for base in [2u64, 5, 10] {
        let mut p: u64 = 1;
        loop {
            for c in [p.checked_sub(1), Some(p), p.checked_add(1)] {
                if let Some(c) = c {
                    if c <= max && (include_zero || c != 0) {
                        push_unique(&mut list, &mut seen, c);
                    }
                }
            }
            match p.checked_mul(base) {
                Some(n) => p = n,
                None => break,
            }
        }
    }
    push_unique(&mut list, &mut seen, max);
    if max >= 1 {
        push_unique(&mut list, &mut seen, max - 1);
    }
    list
}

fn scalar_edges_u32(max: u32, include_zero: bool) -> Vec<u32> {
    scalar_edges_u64(max as u64, include_zero)
        .into_iter()
        .map(|v| v as u32)
        .collect()
}

// ---------------------------------------------------------------------------
// Normal mode.
// ---------------------------------------------------------------------------

fn normal() -> io::Result<()> {
    let stdout = io::stdout();
    let mut out = BufWriter::new(stdout.lock());

    // 1. decimal_length9: debug_assert!(v < 1000000000)
    {
        let mut edges = scalar_edges_u32(999_999_999, true);
        let mut rng = stream(1);
        for _ in 0..RANDOM_PER_FUNCTION {
            edges.push((rng.next_u64() % 1_000_000_000) as u32);
        }
        for v in edges {
            writeln!(out, "decimal_length9\t{}\t{}", v, common::decimal_length9(v))?;
        }
    }

    // 2-4. exhaustive ranges required by the task.
    for e in 0..=3528i32 {
        writeln!(out, "log2_pow5\t{}\t{}", e, common::log2_pow5(e))?;
    }
    for e in 0..=3528i32 {
        writeln!(out, "pow5bits\t{}\t{}", e, common::pow5bits(e))?;
    }
    for e in 0..=3528i32 {
        writeln!(out, "ceil_log2_pow5\t{}\t{}", e, common::ceil_log2_pow5(e))?;
    }
    // 5.
    for e in 0..=1650i32 {
        writeln!(out, "log10_pow2\t{}\t{}", e, common::log10_pow2(e))?;
    }
    // 6.
    for e in 0..=2620i32 {
        writeln!(out, "log10_pow5\t{}\t{}", e, common::log10_pow5(e))?;
    }

    // 7. decimal_length17: debug_assert!(v < 100000000000000000)
    {
        let mut vals = scalar_edges_u64(99_999_999_999_999_999, true);
        let mut rng = stream(7);
        for _ in 0..RANDOM_PER_FUNCTION {
            vals.push(rng.next_u64() % 100_000_000_000_000_000);
        }
        for v in vals {
            writeln!(out, "decimal_length17\t{}\t{}", v, d2s::decimal_length17(v))?;
        }
    }

    // 8-10. div5, div10, div100: no precondition, full u64 range.
    {
        let mut vals = scalar_edges_u64(u64::MAX, true);
        let mut rng = stream(8);
        for _ in 0..RANDOM_PER_FUNCTION {
            vals.push(rng.next_u64());
        }
        for v in &vals {
            writeln!(out, "div5\t{}\t{}", v, d2s_intrinsics::div5(*v))?;
        }
    }
    {
        let mut vals = scalar_edges_u64(u64::MAX, true);
        let mut rng = stream(9);
        for _ in 0..RANDOM_PER_FUNCTION {
            vals.push(rng.next_u64());
        }
        for v in &vals {
            writeln!(out, "div10\t{}\t{}", v, d2s_intrinsics::div10(*v))?;
        }
    }
    {
        let mut vals = scalar_edges_u64(u64::MAX, true);
        let mut rng = stream(10);
        for _ in 0..RANDOM_PER_FUNCTION {
            vals.push(rng.next_u64());
        }
        for v in &vals {
            writeln!(out, "div100\t{}\t{}", v, d2s_intrinsics::div100(*v))?;
        }
    }

    // 11. pow5_factor: debug_assert!(value != 0) inside the loop.
    {
        let mut vals = scalar_edges_u64(u64::MAX, false);
        let mut rng = stream(11);
        for _ in 0..RANDOM_PER_FUNCTION {
            let mut x = rng.next_u64();
            if x == 0 {
                x = 1;
            }
            vals.push(x);
        }
        for v in vals {
            writeln!(out, "pow5_factor\t{}\t{}", v, d2s_intrinsics::pow5_factor(v))?;
        }
    }

    // 12. multiple_of_power_of_5: calls pow5_factor, so value != 0; p any u32.
    {
        let values = scalar_edges_u64(u64::MAX, false);
        let ps = scalar_edges_u32(u32::MAX, true);
        let mut pairs: Vec<(u64, u32)> = Vec::new();
        let mut seen = HashSet::new();
        for &v in &values {
            for &p in &ps {
                push_unique(&mut pairs, &mut seen, (v, p));
            }
        }
        let mut rng = stream(12);
        for _ in 0..RANDOM_PER_FUNCTION {
            let mut v = rng.next_u64();
            if v == 0 {
                v = 1;
            }
            let p = rng.next_u32();
            pairs.push((v, p));
        }
        for (v, p) in pairs {
            writeln!(
                out,
                "multiple_of_power_of_5\t{},{}\t{}",
                v,
                p,
                d2s_intrinsics::multiple_of_power_of_5(v, p)
            )?;
        }
    }

    // 13. multiple_of_power_of_2: value != 0 and p < 64.
    {
        let values = scalar_edges_u64(u64::MAX, false);
        let mut ps: Vec<u32> = (0..64).collect();
        ps.push(63);
        let mut pairs: Vec<(u64, u32)> = Vec::new();
        let mut seen = HashSet::new();
        for &v in &values {
            for &p in &ps {
                push_unique(&mut pairs, &mut seen, (v, p));
            }
        }
        let mut rng = stream(13);
        for _ in 0..RANDOM_PER_FUNCTION {
            let mut v = rng.next_u64();
            if v == 0 {
                v = 1;
            }
            let p = (rng.next_u32() % 64) as u32;
            pairs.push((v, p));
        }
        for (v, p) in pairs {
            writeln!(
                out,
                "multiple_of_power_of_2\t{},{}\t{}",
                v,
                p,
                d2s_intrinsics::multiple_of_power_of_2(v, p)
            )?;
        }
    }

    // 14. pow5factor_32: debug_assert!(value != 0) inside the loop.
    {
        let mut vals = scalar_edges_u32(u32::MAX, false);
        let mut rng = stream(14);
        for _ in 0..RANDOM_PER_FUNCTION {
            let mut x = rng.next_u32();
            if x == 0 {
                x = 1;
            }
            vals.push(x);
        }
        for v in vals {
            writeln!(
                out,
                "pow5factor_32\t{}\t{}",
                v,
                f2s_intrinsics::call_pow5factor_32(v)
            )?;
        }
    }

    // 15. multiple_of_power_of_5_32: calls pow5factor_32, so value != 0.
    {
        let values = scalar_edges_u32(u32::MAX, false);
        let ps = scalar_edges_u32(u32::MAX, true);
        let mut pairs: Vec<(u32, u32)> = Vec::new();
        let mut seen = HashSet::new();
        for &v in &values {
            for &p in &ps {
                push_unique(&mut pairs, &mut seen, (v, p));
            }
        }
        let mut rng = stream(15);
        for _ in 0..RANDOM_PER_FUNCTION {
            let mut v = rng.next_u32();
            if v == 0 {
                v = 1;
            }
            let p = rng.next_u32();
            pairs.push((v, p));
        }
        for (v, p) in pairs {
            writeln!(
                out,
                "multiple_of_power_of_5_32\t{},{}\t{}",
                v,
                p,
                f2s_intrinsics::multiple_of_power_of_5_32(v, p)
            )?;
        }
    }

    // 16. multiple_of_power_of_2_32: no debug_assert, but 1u32 << p requires
    // p < 32. value may be 0.
    {
        let values = scalar_edges_u32(u32::MAX, true);
        let ps: Vec<u32> = (0..32).collect();
        let mut pairs: Vec<(u32, u32)> = Vec::new();
        let mut seen = HashSet::new();
        for &v in &values {
            for &p in &ps {
                push_unique(&mut pairs, &mut seen, (v, p));
            }
        }
        let mut rng = stream(16);
        for _ in 0..RANDOM_PER_FUNCTION {
            let v = rng.next_u32();
            let p = rng.next_u32() % 32;
            pairs.push((v, p));
        }
        for (v, p) in pairs {
            writeln!(
                out,
                "multiple_of_power_of_2_32\t{},{}\t{}",
                v,
                p,
                f2s_intrinsics::multiple_of_power_of_2_32(v, p)
            )?;
        }
    }

    // 17. mul_shift_32(m, factor, shift): debug_assert!(shift > 32);
    // shift - 32 must be < 64 (shift < 96); shifted_sum must be <= u32::MAX.
    {
        let ms = scalar_edges_u32(u32::MAX, true);
        let factors = scalar_edges_u64(u64::MAX, true);
        let shifts: Vec<i32> = vec![33, 34, 40, 48, 56, 63, 64, 65, 80, 94, 95];
        let mut triples: Vec<(u32, u64, i32)> = Vec::new();
        let mut seen = HashSet::new();
        for &m in &ms {
            for &f in &factors {
                for &s in &shifts {
                    if mul_shift_32_safe(m, f, s) {
                        push_unique(&mut triples, &mut seen, (m, f, s));
                    }
                }
            }
        }
        let mut rng = stream(17);
        let mut produced = 0usize;
        while produced < RANDOM_PER_FUNCTION {
            let m = rng.next_u32();
            let f = rng.next_u64();
            let s = 33 + (rng.next_u32() % 63) as i32; // 33..=95
            if mul_shift_32_safe(m, f, s) {
                triples.push((m, f, s));
                produced += 1;
            }
        }
        for (m, f, s) in triples {
            writeln!(
                out,
                "mul_shift_32\t{},{},{}\t{}",
                m,
                f,
                s,
                f2s_intrinsics::call_mul_shift_32(m, f, s)
            )?;
        }
    }

    out.flush()
}

/// Exact precondition check for mul_shift_32, computed independently of the
/// ryu code: 33 <= shift <= 95, and floor(m * factor / 2^shift) <= u32::MAX.
fn mul_shift_32_safe(m: u32, factor: u64, shift: i32) -> bool {
    if shift < 33 || shift > 95 {
        return false;
    }
    (m as u128 * factor as u128) >> shift <= u32::MAX as u128
}

// ---------------------------------------------------------------------------
// Traps mode.
// ---------------------------------------------------------------------------

fn report_trap<F: FnOnce()>(
    out: &mut BufWriter<io::StdoutLock>,
    name: &str,
    args: &str,
    f: F,
) -> io::Result<()> {
    let result = catch_unwind(AssertUnwindSafe(f));
    let status = if result.is_err() { "panic" } else { "no_panic" };
    writeln!(out, "{}\t{}\t{}", name, args, status)
}

fn traps() -> io::Result<()> {
    // Silence panic messages; the result is reported on stdout instead.
    std::panic::set_hook(Box::new(|_| {}));

    let stdout = io::stdout();
    let mut out = BufWriter::new(stdout.lock());

    // decimal_length9: debug_assert!(v < 1000000000)
    for v in [1_000_000_000u32, 1_000_000_001, u32::MAX] {
        report_trap(&mut out, "decimal_length9", &v.to_string(), || {
            std::hint::black_box(common::decimal_length9(v));
        })?;
    }

    // log2_pow5, pow5bits, ceil_log2_pow5: debug_assert!(e >= 0), e <= 3528.
    for e in [-1i32, i32::MIN, 3529, 3530, i32::MAX] {
        report_trap(&mut out, "log2_pow5", &e.to_string(), || {
            std::hint::black_box(common::log2_pow5(e));
        })?;
    }
    for e in [-1i32, i32::MIN, 3529, 3530, i32::MAX] {
        report_trap(&mut out, "pow5bits", &e.to_string(), || {
            std::hint::black_box(common::pow5bits(e));
        })?;
    }
    for e in [-1i32, i32::MIN, 3529, 3530, i32::MAX] {
        report_trap(&mut out, "ceil_log2_pow5", &e.to_string(), || {
            std::hint::black_box(common::ceil_log2_pow5(e));
        })?;
    }
    // log10_pow2: 0 <= e <= 1650.
    for e in [-1i32, i32::MIN, 1651, 1652, i32::MAX] {
        report_trap(&mut out, "log10_pow2", &e.to_string(), || {
            std::hint::black_box(common::log10_pow2(e));
        })?;
    }
    // log10_pow5: 0 <= e <= 2620.
    for e in [-1i32, i32::MIN, 2621, 2622, i32::MAX] {
        report_trap(&mut out, "log10_pow5", &e.to_string(), || {
            std::hint::black_box(common::log10_pow5(e));
        })?;
    }

    // decimal_length17: debug_assert!(v < 100000000000000000)
    for v in [100_000_000_000_000_000u64, 100_000_000_000_000_001, u64::MAX] {
        report_trap(&mut out, "decimal_length17", &v.to_string(), || {
            std::hint::black_box(d2s::decimal_length17(v));
        })?;
    }

    // div5, div10, div100 have no debug_assert and cannot overflow; nothing to trap.

    // pow5_factor: debug_assert!(value != 0). With debug assertions on this
    // panics; with them off it would loop forever, so it is only safe here
    // because debug assertions are enabled in Cargo.toml.
    report_trap(&mut out, "pow5_factor", "0", || {
        std::hint::black_box(d2s_intrinsics::pow5_factor(0));
    })?;

    // multiple_of_power_of_5: reaches pow5_factor's debug_assert!(value != 0).
    for p in [0u32, 1, 27, u32::MAX] {
        report_trap(
            &mut out,
            "multiple_of_power_of_5",
            &format!("0,{}", p),
            || {
                std::hint::black_box(d2s_intrinsics::multiple_of_power_of_5(0, p));
            },
        )?;
    }

    // multiple_of_power_of_2: debug_assert!(value != 0), debug_assert!(p < 64);
    // p >= 64 would also overflow the shift 1u64 << p.
    for p in [0u32, 1, 63] {
        report_trap(
            &mut out,
            "multiple_of_power_of_2",
            &format!("0,{}", p),
            || {
                std::hint::black_box(d2s_intrinsics::multiple_of_power_of_2(0, p));
            },
        )?;
    }
    for (v, p) in [
        (1u64, 64u32),
        (1, 65),
        (u64::MAX, 64),
        (1, u32::MAX),
        (0, 64),
    ] {
        report_trap(
            &mut out,
            "multiple_of_power_of_2",
            &format!("{},{}", v, p),
            || {
                std::hint::black_box(d2s_intrinsics::multiple_of_power_of_2(v, p));
            },
        )?;
    }

    // pow5factor_32: debug_assert!(value != 0); without it, 0 would loop forever.
    report_trap(&mut out, "pow5factor_32", "0", || {
        std::hint::black_box(f2s_intrinsics::call_pow5factor_32(0));
    })?;

    // multiple_of_power_of_5_32: reaches pow5factor_32's debug_assert.
    for p in [0u32, 1, 13, u32::MAX] {
        report_trap(
            &mut out,
            "multiple_of_power_of_5_32",
            &format!("0,{}", p),
            || {
                std::hint::black_box(f2s_intrinsics::multiple_of_power_of_5_32(0, p));
            },
        )?;
    }

    // multiple_of_power_of_2_32: no debug_assert, but 1u32 << p overflows for p >= 32.
    for (v, p) in [
        (1u32, 32u32),
        (1, 33),
        (0, 32),
        (u32::MAX, 32),
        (1, 64),
        (1, u32::MAX),
    ] {
        report_trap(
            &mut out,
            "multiple_of_power_of_2_32",
            &format!("{},{}", v, p),
            || {
                std::hint::black_box(f2s_intrinsics::multiple_of_power_of_2_32(v, p));
            },
        )?;
    }

    // mul_shift_32: debug_assert!(shift > 32); shift - 32 >= 64 (shift >= 96)
    // overflows the right shift; large results fail shifted_sum <= u32::MAX.
    for s in [32i32, 31, 0, -1, i32::MIN] {
        report_trap(&mut out, "mul_shift_32", &format!("1,1,{}", s), || {
            std::hint::black_box(f2s_intrinsics::call_mul_shift_32(1, 1, s));
        })?;
    }
    for s in [96i32, 97, 127, i32::MAX] {
        report_trap(
            &mut out,
            "mul_shift_32",
            &format!("{},{},{}", u32::MAX, u64::MAX, s),
            || {
                std::hint::black_box(f2s_intrinsics::call_mul_shift_32(u32::MAX, u64::MAX, s));
            },
        )?;
    }
    for s in [33i32, 34, 40, 63] {
        report_trap(
            &mut out,
            "mul_shift_32",
            &format!("{},{},{}", u32::MAX, u64::MAX, s),
            || {
                std::hint::black_box(f2s_intrinsics::call_mul_shift_32(u32::MAX, u64::MAX, s));
            },
        )?;
    }

    out.flush()
}

fn main() {
    let mode = env::args().nth(1);
    let result = match mode.as_deref() {
        None | Some("normal") => normal(),
        Some("traps") => traps(),
        Some(other) => {
            eprintln!("unknown mode: {} (expected 'normal' or 'traps')", other);
            process::exit(2);
        }
    };
    if let Err(e) = result {
        eprintln!("output error: {}", e);
        process::exit(1);
    }
}
