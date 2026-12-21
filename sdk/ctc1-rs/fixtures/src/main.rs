//! CTC1 transfer fixtures: success and rejection cases against a freshly built ELF.
//!
//! Default runner is LiteSVM (no wallet, no RPC). `--runner agave` replays the
//! same cases on a local `solana-test-validator` when Agave is available.

mod agave;
mod cases;
mod litesvm_runner;

use std::env;
use std::fs;
use std::path::PathBuf;
use std::process;

use serde::Serialize;

#[derive(Clone, Debug, Serialize)]
pub struct CaseResult {
    pub name: String,
    pub kind: String,
    pub passed: bool,
    pub accepted: bool,
    pub decoded_error: Option<String>,
    pub reject_reason: Option<String>,
    pub balances_unchanged: Option<bool>,
    pub source_balance_before: u64,
    pub destination_balance_before: u64,
    pub source_nonce_before: u64,
    pub source_balance_after: u64,
    pub destination_balance_after: u64,
    pub source_nonce_after: u64,
    pub detail: Option<String>,
}

#[derive(Clone, Debug, Serialize)]
pub struct SuiteReport {
    pub runner: String,
    pub passed: bool,
    pub cases: Vec<CaseResult>,
}

fn usage() -> ! {
    eprintln!(
        "usage: ctc1-fixtures --elf PATH [--runner litesvm|agave] [--validator PATH] [--json]"
    );
    process::exit(2);
}

fn main() {
    let mut elf = None;
    let mut runner = "litesvm".to_string();
    let mut validator = None;
    let mut json = false;
    let mut args = env::args().skip(1);
    while let Some(arg) = args.next() {
        match arg.as_str() {
            "--elf" => elf = args.next().map(PathBuf::from),
            "--runner" => runner = args.next().unwrap_or_else(|| usage()),
            "--validator" => validator = args.next().map(PathBuf::from),
            "--json" => json = true,
            "-h" | "--help" => usage(),
            other => {
                eprintln!("unknown argument: {other}");
                usage();
            }
        }
    }
    let elf_path = elf.unwrap_or_else(|| usage());
    let image = fs::read(&elf_path).unwrap_or_else(|err| {
        eprintln!("cannot read ELF {}: {err}", elf_path.display());
        process::exit(3);
    });

    let report = match runner.as_str() {
        "litesvm" => litesvm_runner::run(&image),
        "agave" => {
            let validator = validator.unwrap_or_else(|| {
                eprintln!("--runner agave requires --validator PATH");
                process::exit(2);
            });
            agave::run(&image, &validator)
        }
        other => {
            eprintln!("unknown runner {other}");
            process::exit(2);
        }
    };

    match report {
        Ok(report) => {
            if json {
                println!("{}", serde_json::to_string_pretty(&report).unwrap());
            } else {
                println!(
                    "{}: {} ({} cases)",
                    report.runner,
                    if report.passed { "passed" } else { "failed" },
                    report.cases.len()
                );
                for case in &report.cases {
                    println!(
                        "  {} {} accepted={}{}",
                        if case.passed { "ok" } else { "FAIL" },
                        case.name,
                        case.accepted,
                        case.reject_reason
                            .as_ref()
                            .map(|r| format!(" reason={r}"))
                            .unwrap_or_default()
                    );
                }
            }
            if !report.passed {
                process::exit(1);
            }
        }
        Err(err) => {
            eprintln!("{err}");
            process::exit(1);
        }
    }
}
