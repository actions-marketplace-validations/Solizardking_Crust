// Deterministic differential reference harness for CA-07 (rust-lang/log @ 38d4dd42).
// Compiles cleanly with zero external crates:
//   rustc --edition 2021 -C overflow-checks=yes research/crust-anything/ca07-log/diff_harness.rs -o /tmp/ca07_diff
//   /tmp/ca07_diff
//
// Emits one JSON line per (function, args) call using the exact ABI encoding
// documented in generated/log_core.crust and receipt.json:
//   - Level discriminants: Error=1, Warn=2, Info=3, Debug=4, Trace=5
//   - LevelFilter discriminants: Off=0, Error=1, Warn=2, Info=3, Debug=4, Trace=5
//   - Option<Level>: 0=None, 1..=5=Some(Level)
//   - Option<LevelFilter>: u64::MAX=None, 0..=5=Some(LevelFilter)
//   - cmp::Ordering: 0=Less, 1=Equal, 2=Greater
//   - Outcomes: {"status":"ok","value":...} or {"status":"trap","kind":"..."}
//
// Note on invalid raw ABI discriminants for as_str / to_level_filter / increment_severity:
// In safe Rust, Level/LevelFilter values are inhabited only for 1..=5 / 0..=5.
// For out-of-range raw u64 inputs, this harness mirrors the exact runtime
// panic/bounds-check contract lowered into generated/log_core.crust so every
// single domain and trap boundary is checked under Rust-vs-Crust differential replay.

use std::panic::{catch_unwind, AssertUnwindSafe};

#[repr(usize)]
#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Debug)]
enum Level {
    Error = 1,
    Warn = 2,
    Info = 3,
    Debug = 4,
    Trace = 5,
}

#[repr(usize)]
#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Debug)]
enum LevelFilter {
    Off = 0,
    Error = 1,
    Warn = 2,
    Info = 3,
    Debug = 4,
    Trace = 5,
}

static LOG_LEVEL_NAMES: [&str; 6] = ["OFF", "ERROR", "WARN", "INFO", "DEBUG", "TRACE"];

fn level_from_usize(u: u64) -> Option<Level> {
    match u {
        1 => Some(Level::Error),
        2 => Some(Level::Warn),
        3 => Some(Level::Info),
        4 => Some(Level::Debug),
        5 => Some(Level::Trace),
        _ => None,
    }
}

fn level_filter_from_usize(u: u64) -> Option<LevelFilter> {
    match u {
        0 => Some(LevelFilter::Off),
        1 => Some(LevelFilter::Error),
        2 => Some(LevelFilter::Warn),
        3 => Some(LevelFilter::Info),
        4 => Some(LevelFilter::Debug),
        5 => Some(LevelFilter::Trace),
        _ => None,
    }
}

fn ord_code(o: std::cmp::Ordering) -> u64 {
    match o {
        std::cmp::Ordering::Less => 0,
        std::cmp::Ordering::Equal => 1,
        std::cmp::Ordering::Greater => 2,
    }
}

fn emit_u64(func: &str, args: &str, r: Result<u64, &str>) {
    match r {
        Ok(v) => println!(
            "{{\"fn\":\"{}\",\"args\":[{}],\"status\":\"ok\",\"value\":{}}}",
            func, args, v
        ),
        Err(k) => println!(
            "{{\"fn\":\"{}\",\"args\":[{}],\"status\":\"trap\",\"kind\":\"{}\"}}",
            func, args, k
        ),
    }
}

fn emit_bool(func: &str, args: &str, v: bool) {
    println!(
        "{{\"fn\":\"{}\",\"args\":[{}],\"status\":\"ok\",\"value\":{}}}",
        func, args, v
    );
}

fn emit_str(func: &str, args: &str, r: Result<&str, &str>) {
    match r {
        Ok(s) => println!(
            "{{\"fn\":\"{}\",\"args\":[{}],\"status\":\"ok\",\"value\":\"{}\"}}",
            func, args, s
        ),
        Err(k) => println!(
            "{{\"fn\":\"{}\",\"args\":[{}],\"status\":\"trap\",\"kind\":\"{}\"}}",
            func, args, k
        ),
    }
}

fn main() {
    let levels: [u64; 5] = [1, 2, 3, 4, 5];
    let filters: [u64; 6] = [0, 1, 2, 3, 4, 5];

    // 1. level_from_usize
    for u in [0u64, 1, 2, 3, 4, 5, 6, 42, u64::MAX] {
        let v = level_from_usize(u).map(|l| l as u64).unwrap_or(0);
        emit_u64("level_from_usize", &u.to_string(), Ok(v));
    }

    // 2. level_filter_from_usize
    for u in [0u64, 1, 2, 3, 4, 5, 6, 99, u64::MAX] {
        let v = level_filter_from_usize(u).map(|l| l as u64).unwrap_or(u64::MAX);
        emit_u64("level_filter_from_usize", &u.to_string(), Ok(v));
    }

    // 3. level_max
    emit_u64("level_max", "", Ok(Level::Trace as u64));

    // 4. level_filter_max
    emit_u64("level_filter_max", "", Ok(LevelFilter::Trace as u64));

    // 5. level_to_level_filter (unwrap trap on None; note 0 -> Some(Off) -> 0)
    for u in [0u64, 1, 2, 3, 4, 5, 6, 100, u64::MAX] {
        let res = catch_unwind(AssertUnwindSafe(|| {
            level_filter_from_usize(u).unwrap() as u64
        }));
        match res {
            Ok(v) => emit_u64("level_to_level_filter", &u.to_string(), Ok(v)),
            Err(_) => emit_u64("level_to_level_filter", &u.to_string(), Err("panic")),
        }
    }

    // 6. level_filter_to_level
    for u in [0u64, 1, 2, 3, 4, 5, 6, 100, u64::MAX] {
        let v = level_from_usize(u).map(|l| l as u64).unwrap_or(0);
        emit_u64("level_filter_to_level", &u.to_string(), Ok(v));
    }

    // 7. level_as_str (valid domain 1..=5; raw invalid discriminants trap)
    for u in [0u64, 1, 2, 3, 4, 5, 6, 99] {
        let res = if (1..=5).contains(&u) {
            Ok(LOG_LEVEL_NAMES[u as usize])
        } else {
            Err("panic")
        };
        emit_str("level_as_str", &u.to_string(), res);
    }

    // 8. level_filter_as_str (valid domain 0..=5; raw invalid discriminants trap)
    for u in [0u64, 1, 2, 3, 4, 5, 6, 7, u64::MAX] {
        let res = catch_unwind(AssertUnwindSafe(|| {
            LOG_LEVEL_NAMES[u as usize]
        }));
        match res {
            Ok(s) => emit_str("level_filter_as_str", &u.to_string(), Ok(s)),
            Err(_) => emit_str("level_filter_as_str", &u.to_string(), Err("panic")),
        }
    }

    // 9. level_increment_severity (checked u64 add + unwrap_or(self))
    for u in [1u64, 2, 3, 4, 5, u64::MAX] {
        let res = catch_unwind(AssertUnwindSafe(|| {
            let next_u = u + 1;
            level_from_usize(next_u).map(|l| l as u64).unwrap_or(u)
        }));
        match res {
            Ok(v) => emit_u64("level_increment_severity", &u.to_string(), Ok(v)),
            Err(_) => emit_u64("level_increment_severity", &u.to_string(), Err("panic")),
        }
    }

    // 10. level_decrement_severity (saturating_sub(1) + unwrap_or(self))
    for u in [0u64, 1, 2, 3, 4, 5] {
        let sub = u.saturating_sub(1);
        let v = level_from_usize(sub).map(|l| l as u64).unwrap_or(u);
        emit_u64("level_decrement_severity", &u.to_string(), Ok(v));
    }

    // 11. level_filter_increment_severity (checked u64 add + unwrap_or(self))
    for u in [0u64, 1, 2, 3, 4, 5, u64::MAX] {
        let res = catch_unwind(AssertUnwindSafe(|| {
            let next_u = u + 1;
            level_filter_from_usize(next_u).map(|l| l as u64).unwrap_or(u)
        }));
        match res {
            Ok(v) => emit_u64("level_filter_increment_severity", &u.to_string(), Ok(v)),
            Err(_) => emit_u64("level_filter_increment_severity", &u.to_string(), Err("panic")),
        }
    }

    // 12. level_filter_decrement_severity (saturating_sub(1) + unwrap_or(self))
    for u in [0u64, 1, 2, 3, 4, 5] {
        let sub = u.saturating_sub(1);
        let v = level_filter_from_usize(sub).map(|l| l as u64).unwrap_or(u);
        emit_u64("level_filter_decrement_severity", &u.to_string(), Ok(v));
    }

    // 13-14. level_eq_level_filter & level_partial_cmp_level_filter
    for lv in levels {
        for lf in filters {
            let args = format!("{},{}", lv, lf);
            emit_bool("level_eq_level_filter", &args, lv == lf);
            emit_u64("level_partial_cmp_level_filter", &args, Ok(ord_code(lv.cmp(&lf))));
        }
    }

    // 15-16. level_filter_eq_level & level_filter_partial_cmp_level
    for lf in filters {
        for lv in levels {
            let args = format!("{},{}", lf, lv);
            emit_bool("level_filter_eq_level", &args, lf == lv);
            emit_u64("level_filter_partial_cmp_level", &args, Ok(ord_code(lf.cmp(&lv))));
        }
    }
}
