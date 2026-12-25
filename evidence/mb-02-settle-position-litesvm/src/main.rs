use std::fs;
use std::process::ExitCode;

use mb_02_settle_position_litesvm::run_suite;

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let path = match args.iter().position(|arg| arg == "--elf") {
        Some(index) => match args.get(index + 1) {
            Some(path) => path.clone(),
            None => {
                eprintln!("--elf needs a path");
                return ExitCode::from(2);
            }
        },
        None => match std::env::var("LEVER_ELF") {
            Ok(path) => path,
            Err(_) => {
                eprintln!("usage: mb-02-settle-position-litesvm --elf /path/to/leveraged_prediction.so");
                return ExitCode::from(2);
            }
        },
    };
    let elf = match fs::read(&path) {
        Ok(bytes) => bytes,
        Err(error) => {
            eprintln!("read {path}: {error}");
            return ExitCode::from(2);
        }
    };
    match run_suite(&elf) {
        Ok(report) => {
            println!(
                "{}",
                serde_json::to_string_pretty(&report).expect("suite report is JSON")
            );
            ExitCode::SUCCESS
        }
        Err(error) => {
            eprintln!("FAILED: {error}");
            ExitCode::FAILURE
        }
    }
}
