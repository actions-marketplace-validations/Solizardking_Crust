// Host harness. `run.py` compiles this file with rustc after generating the *.rs files named below.
//   host compare CASES OUT_DIR   one output file per implementation, one line per case
//   host bench CASES ROUNDS      raw timings as JSON
use std::{fs, hint::black_box, io::Write, time::Instant};

mod reference;
mod port;
mod floors_both;
mod remainder_to_stakers;
mod no_clamp;

type Split = Option<(u64, u64, bool)>; // None is a Crust trap

#[inline]
fn agave(bps: u16, on: u64) -> Split {
    Some(reference::commission_split_preserve_lamports(bps, on))
}
macro_rules! crust {
    ($name:ident, $module:ident, $voter:ident, $staker:ident) => {
        #[inline]
        fn $name(bps: u16, on: u64) -> Split {
            let bps = u64::from(bps);
            Some(($module::$voter(bps, on)?, $module::$staker(bps, on)?, $module::was_split(bps)?))
        }
    };
}
crust!(crust_split, port, voter_part, staker_part);
crust!(crust_muldiv, port, voter_part_muldiv, staker_part_muldiv);
crust!(control_floors, floors_both, voter_part, staker_part);
crust!(control_stakers, remainder_to_stakers, voter_part, staker_part);
crust!(control_clamp, no_clamp, voter_part, staker_part);

fn read_cases(path: &str) -> Vec<(u16, u64)> {
    fs::read_to_string(path)
        .expect("cases")
        .lines()
        .map(|line| {
            let (bps, on) = line.split_once(' ').expect("two numbers");
            (bps.parse().expect("u16"), on.parse().expect("u64"))
        })
        .collect()
}

fn write(path: String, cases: &[(u16, u64)], f: impl Fn(u16, u64) -> Split) {
    let mut out = std::io::BufWriter::new(fs::File::create(path).expect("output"));
    for &(bps, on) in cases {
        match f(bps, on) {
            Some((voter, staker, split)) => writeln!(out, "{voter} {staker} {}", split as u8),
            None => writeln!(out, "trap"),
        }
        .expect("write");
    }
    out.flush().expect("flush");
}

/// Nanoseconds for one pass over the cases, and a checksum so that nothing is optimised away.
#[inline(never)]
fn pass(cases: &[(u16, u64)], f: impl Fn(u16, u64) -> Split) -> (u128, u64) {
    let (start, mut sum) = (Instant::now(), 0u64);
    for &case in cases {
        let (bps, on) = black_box(case);
        let (voter, staker, split) = black_box(f(bps, on)).expect("no trap");
        sum = sum.wrapping_mul(31).wrapping_add(voter ^ staker.rotate_left(17) ^ u64::from(split));
    }
    (start.elapsed().as_nanos(), sum)
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let start = Instant::now();
    let cases = read_cases(&args[2]);
    let read_ns = start.elapsed().as_nanos();
    if args[1] == "compare" {
        let to = |name: &str| format!("{}/{name}.txt", args[3]);
        write(to("reference"), &cases, agave);
        write(to("crust_split"), &cases, crust_split);
        write(to("crust_muldiv"), &cases, crust_muldiv);
        write(to("control_floors_both"), &cases, control_floors);
        write(to("control_remainder_to_stakers"), &cases, control_stakers);
        write(to("control_no_clamp"), &cases, control_clamp);
        return;
    }
    let rounds: usize = args[3].parse().expect("rounds");
    // `loop_only` does the same loop, black boxes and checksum without any split.
    let names = ["loop_only", "reference", "crust_split", "crust_muldiv"];
    let mut raw: Vec<Vec<u128>> = vec![vec![]; names.len()];
    let mut sums = [0u64; 4];
    for round in 0..rounds + 1 {
        for step in 0..names.len() {
            // Rotate the starting point and flip the direction every other round.
            let k = if round % 2 == 0 { (round / 2 + step) % 4 } else { (round / 2 + 3 - step) % 4 };
            let (ns, sum) = match k {
                0 => pass(&cases, |bps, on| Some((on, u64::from(bps), false))),
                1 => pass(&cases, agave),
                2 => pass(&cases, crust_split),
                _ => pass(&cases, crust_muldiv),
            };
            sums[k] = sum;
            if round > 0 {
                raw[k].push(ns); // round 0 is the warm-up
            }
        }
    }
    assert!(sums[1] == sums[2] && sums[1] == sums[3], "checksums differ");
    print!("{{\"calls_per_round\": {}, \"input_read_ns\": {read_ns}", cases.len());
    for (name, values) in names.iter().zip(&raw) {
        print!(", \"{name}\": {values:?}");
    }
    println!("}}");
}
