// Thin offline Rust host CLI wrapping the Crust-generated checked Rust module
// (`crust_mod`, emitted by compiler/codegen_rust.py from state_journal.crust).
// Delegates all state-transition, bounds, and integrity-tag arithmetic to
// `crust_mod::*` and fails closed on `None` (Crust trap).
// Strictly offline fictional u64 fixtures only.

use std::env;
use std::io::{self, BufRead, Write};
use std::process::ExitCode;
use std::time::Instant;

#[allow(dead_code)]
mod crust_mod;

fn parse_u64_strict(s: &str) -> Option<u64> {
    if s.is_empty() || !s.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    s.parse::<u64>().ok()
}

fn usage() {
    let _ = writeln!(
        io::stderr(),
        "usage: journal-cli step <17 u64 args> | snapshot-check <13 u64 args> | batch | bench <N>"
    );
}

fn run_step(args: &[u64]) -> Result<String, &'static str> {
    // Args: schema op kind len max_len min_tomb slot prev_slot live tomb cap acc rej max_rec bytes max_bytes seq
    if args.len() != 17 {
        return Err("step expects 17 u64 arguments");
    }
    let (schema, op, kind, rlen, max_len, min_tomb) =
        (args[0], args[1], args[2], args[3], args[4], args[5]);
    let (slot, prev_slot, live, tomb, cap) = (args[6], args[7], args[8], args[9], args[10]);
    let (acc, rej, max_rec, bytes, max_bytes, seq) =
        (args[11], args[12], args[13], args[14], args[15], args[16]);

    let code = crust_mod::classify_op(
        schema, op, kind, rlen, max_len, min_tomb, slot, prev_slot, live, tomb, cap, acc, rej,
        max_rec, bytes, max_bytes,
    )
    .ok_or("crust trap in classify_op")?;
    let n_live = crust_mod::next_live(code, op, live, cap).ok_or("crust trap in next_live")?;
    let n_tomb = crust_mod::next_tombstones(code, op, live, tomb, cap)
        .ok_or("crust trap in next_tombstones")?;
    let n_acc =
        crust_mod::next_accepted(code, op, acc, max_rec).ok_or("crust trap in next_accepted")?;
    let n_rej = crust_mod::next_rejected(code, op, acc, rej, max_rec)
        .ok_or("crust trap in next_rejected")?;
    let n_bytes = crust_mod::next_bytes_used(code, op, bytes, rlen, max_bytes)
        .ok_or("crust trap in next_bytes_used")?;
    let n_slot = crust_mod::next_slot(code, slot, prev_slot).ok_or("crust trap in next_slot")?;
    let n_seq = crust_mod::next_seq(code, seq).ok_or("crust trap in next_seq")?;
    let used = crust_mod::used_slots(n_live, n_tomb, cap).ok_or("crust trap in used_slots")?;
    let free = crust_mod::free_slots(n_live, n_tomb, cap).ok_or("crust trap in free_slots")?;
    let rem_bytes =
        crust_mod::remaining_bytes(n_bytes, max_bytes).ok_or("crust trap in remaining_bytes")?;
    let tag = crust_mod::journal_integrity_tag(
        1, n_slot, n_seq, n_live, n_tomb, cap, n_acc, n_rej, max_rec, n_bytes, max_bytes,
    )
    .ok_or("crust trap in journal_integrity_tag")?;

    Ok(format!(
        "{{\"code\":{},\"live\":{},\"tombstones\":{},\"used_slots\":{},\"free_slots\":{},\"accepted\":{},\"rejected\":{},\"bytes_used\":{},\"remaining_bytes\":{},\"prev_slot\":{},\"seq\":{},\"tag\":{}}}",
        code, n_live, n_tomb, used, free, n_acc, n_rej, n_bytes, rem_bytes, n_slot, n_seq, tag
    ))
}

fn run_snapshot_check(args: &[u64]) -> Result<String, &'static str> {
    // Args: expected_tag schema_ver slot prev_slot seq live tomb cap acc rej max_rec bytes max_bytes
    if args.len() != 13 {
        return Err("snapshot-check expects 13 u64 arguments");
    }
    let (expected_tag, schema, slot, prev_slot, seq) =
        (args[0], args[1], args[2], args[3], args[4]);
    let (live, tomb, cap, acc, rej, max_rec, bytes, max_bytes) = (
        args[5], args[6], args[7], args[8], args[9], args[10], args[11], args[12],
    );

    let compatible = crust_mod::snapshot_compatible(
        schema, live, tomb, cap, acc, rej, max_rec, bytes, max_bytes, slot, prev_slot,
    )
    .ok_or("crust trap in snapshot_compatible")?;
    let tag_ok = crust_mod::snapshot_tag_matches(
        expected_tag,
        schema,
        slot,
        seq,
        live,
        tomb,
        cap,
        acc,
        rej,
        max_rec,
        bytes,
        max_bytes,
    )
    .ok_or("crust trap in snapshot_tag_matches")?;
    let ok = compatible && tag_ok;
    Ok(format!(
        "{{\"compatible\":{},\"tag_ok\":{},\"ok\":{}}}",
        if compatible { "true" } else { "false" },
        if tag_ok { "true" } else { "false" },
        if ok { "true" } else { "false" }
    ))
}

fn handle_batch_line(line: &str) -> Result<String, &'static str> {
    let parts: Vec<&str> = line.split_whitespace().collect();
    if parts.is_empty() {
        return Err("empty batch line");
    }
    match parts[0] {
        "step" if parts.len() == 18 => {
            let mut vals = [0u64; 17];
            for i in 0..17 {
                vals[i] = parse_u64_strict(parts[i + 1]).ok_or("invalid u64")?;
            }
            run_step(&vals)
        }
        "snapshot-check" if parts.len() == 14 => {
            let mut vals = [0u64; 13];
            for i in 0..13 {
                vals[i] = parse_u64_strict(parts[i + 1]).ok_or("invalid u64")?;
            }
            run_snapshot_check(&vals)
        }
        _ => Err("unknown or malformed batch command"),
    }
}

fn run_bench(n: u64) -> Result<(), &'static str> {
    let max_len = 512u64;
    let min_tomb = 4u64;
    let cap = 64u64;
    let max_rec = 128u64;
    let max_bytes = 32768u64;

    let mut live = 0u64;
    let mut tomb = 0u64;
    let mut acc = 0u64;
    let mut rej = 0u64;
    let mut bytes = 0u64;
    let mut prev_slot = 0u64;
    let mut seq = 0u64;
    let mut tag = 0u64;
    let mut applied = 0u64;
    let mut refused = 0u64;

    let start = Instant::now();
    for i in 0..n {
        if i % 128 == 0 {
            acc = 0;
            rej = 0;
            bytes = 0;
        }
        let schema = if i % 37 == 0 { 2 } else { 1 };
        let op = match i % 10 {
            0..=5 => 1,
            6..=7 => 2,
            8 => 3,
            _ => if i % 20 == 9 { 4 } else { 1 },
        };
        let kind = (i % 4) + 1;
        let rlen = if i % 23 == 0 {
            700
        } else {
            ((i * 53) % 450) + 1
        };
        let slot = if i % 31 == 0 && prev_slot > 0 {
            prev_slot - 1
        } else {
            prev_slot + (i % 3)
        };
        let code = crust_mod::classify_op(
            schema, op, kind, rlen, max_len, min_tomb, slot, prev_slot, live, tomb, cap, acc, rej,
            max_rec, bytes, max_bytes,
        )
        .ok_or("crust trap in classify_op")?;
        if code == 0 {
            applied += 1;
        } else {
            refused += 1;
        }
        let n_live = crust_mod::next_live(code, op, live, cap).ok_or("crust trap")?;
        let n_tomb = crust_mod::next_tombstones(code, op, live, tomb, cap).ok_or("crust trap")?;
        let n_acc = crust_mod::next_accepted(code, op, acc, max_rec).ok_or("crust trap")?;
        let n_rej = crust_mod::next_rejected(code, op, acc, rej, max_rec).ok_or("crust trap")?;
        let n_bytes = crust_mod::next_bytes_used(code, op, bytes, rlen, max_bytes).ok_or("crust trap")?;
        let n_slot = crust_mod::next_slot(code, slot, prev_slot).ok_or("crust trap")?;
        let n_seq = crust_mod::next_seq(code, seq).ok_or("crust trap")?;
        tag = crust_mod::journal_integrity_tag(
            1, n_slot, n_seq, n_live, n_tomb, cap, n_acc, n_rej, max_rec, n_bytes, max_bytes,
        )
        .ok_or("crust trap")?;
        live = n_live;
        tomb = n_tomb;
        acc = n_acc;
        rej = n_rej;
        bytes = n_bytes;
        prev_slot = n_slot;
        seq = n_seq;
    }
    let elapsed_ns = start.elapsed().as_nanos();
    let ops_per_sec = if elapsed_ns > 0 {
        (n as f64) * 1e9 / (elapsed_ns as f64)
    } else {
        0.0
    };
    println!(
        "{{\"ops\":{},\"elapsed_ns\":{},\"ops_per_sec\":{:.1},\"applied\":{},\"refused\":{},\"final_state\":[{},{},{},{},{},{},{},{}]}}",
        n, elapsed_ns, ops_per_sec, applied, refused, live, tomb, acc, rej, bytes, prev_slot, seq, tag
    );
    Ok(())
}

fn main() -> ExitCode {
    let args: Vec<String> = env::args().collect();
    if args.len() < 2 {
        usage();
        return ExitCode::from(2);
    }
    match args[1].as_str() {
        "step" if args.len() == 19 => {
            let mut vals = [0u64; 17];
            for i in 0..17 {
                match parse_u64_strict(&args[i + 2]) {
                    Some(v) => vals[i] = v,
                    None => {
                        usage();
                        return ExitCode::from(2);
                    }
                }
            }
            match run_step(&vals) {
                Ok(out) => {
                    println!("{}", out);
                    ExitCode::SUCCESS
                }
                Err(e) => {
                    let _ = writeln!(io::stderr(), "error: {}", e);
                    ExitCode::from(3)
                }
            }
        }
        "snapshot-check" if args.len() == 15 => {
            let mut vals = [0u64; 13];
            for i in 0..13 {
                match parse_u64_strict(&args[i + 2]) {
                    Some(v) => vals[i] = v,
                    None => {
                        usage();
                        return ExitCode::from(2);
                    }
                }
            }
            match run_snapshot_check(&vals) {
                Ok(out) => {
                    println!("{}", out);
                    ExitCode::SUCCESS
                }
                Err(e) => {
                    let _ = writeln!(io::stderr(), "error: {}", e);
                    ExitCode::from(3)
                }
            }
        }
        "batch" if args.len() == 2 => {
            let stdin = io::stdin();
            let stdout = io::stdout();
            let mut out = io::BufWriter::new(stdout.lock());
            for line in stdin.lock().lines() {
                let line = match line {
                    Ok(l) => l,
                    Err(_) => {
                        let _ = writeln!(io::stderr(), "error: stdin read failed");
                        return ExitCode::from(2);
                    }
                };
                match handle_batch_line(&line) {
                    Ok(resp) => {
                        if writeln!(out, "{}", resp).is_err() {
                            return ExitCode::from(1);
                        }
                    }
                    Err(e) => {
                        let _ = writeln!(io::stderr(), "error: {}", e);
                        return ExitCode::from(2);
                    }
                }
            }
            if out.flush().is_err() {
                return ExitCode::from(1);
            }
            ExitCode::SUCCESS
        }
        "bench" if args.len() == 3 => {
            let Some(n) = parse_u64_strict(&args[2]) else {
                usage();
                return ExitCode::from(2);
            };
            match run_bench(n) {
                Ok(()) => ExitCode::SUCCESS,
                Err(e) => {
                    let _ = writeln!(io::stderr(), "error: {}", e);
                    ExitCode::from(3)
                }
            }
        }
        _ => {
            usage();
            ExitCode::from(2)
        }
    }
}
