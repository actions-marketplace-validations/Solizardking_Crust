//! Metaplex Core's own decision on an execution delegate, one case per input line.
//!
//! In:  RECORD_PROGRAM RECORD_DATA AGENT_KEY DELEGATE_KEY AGENT_DATA   (hex, `-` for empty)
//! Out: answer approves|abstains|error OWNER                                  OWNER is read from AGENT_DATA
//!
//! `AgentIdentity::verify_execution_delegate` runs from mpl-core at the commit in Cargo.toml. Core
//! checks the delegate's signature in `execute`, before it reaches this function.
//!
//! core_check --asset OWNER   prints a Core asset account for that owner, serialized by Core.
use std::io::stdin;

use borsh::{to_vec, BorshDeserialize};
use mpl_core_program::plugins::{AgentIdentity, ValidationResult};
use mpl_core_program::state::{AssetV1, UpdateAuthority};
use solana_program::account_info::AccountInfo;
use solana_program::pubkey::Pubkey;

fn bytes(text: &str) -> Vec<u8> {
    if text == "-" {
        return vec![];
    }
    (0..text.len()).step_by(2).map(|i| u8::from_str_radix(&text[i..i + 2], 16).expect("hex")).collect()
}

fn hex(raw: &[u8]) -> String {
    raw.iter().map(|b| format!("{b:02x}")).collect()
}

fn key(text: &str) -> Pubkey {
    Pubkey::new_from_array(bytes(text).try_into().expect("32 bytes"))
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.first().map(String::as_str) == Some("--asset") {
        let owner = key(&args[1]);
        let asset = AssetV1::new(owner, UpdateAuthority::Address(owner), "Demo agent".into(), "https://example.com/agent.json".into());
        println!("{}", hex(&to_vec(&asset).expect("serialize")));
        return;
    }
    for line in stdin().lines() {
        let line = line.expect("line");
        let words: Vec<&str> = line.split(' ').collect();
        let (program, mut data, address) = (key(words[0]), bytes(words[1]), Pubkey::new_from_array([9; 32]));
        let mut lamports = 1;
        let record = AccountInfo::new(&address, false, false, &mut lamports, &mut data, &program, false);
        let answer = match AgentIdentity::verify_execution_delegate(&key(words[2]), &key(words[3]), &record) {
            Ok(ValidationResult::Approved) => "approves",
            Ok(ValidationResult::Pass) => "abstains",
            Ok(_) => "other",
            Err(_) => "error",
        };
        let owner = AssetV1::deserialize(&mut bytes(words[4]).as_slice()).map(|a| hex(a.owner.as_ref())).unwrap_or("-".into());
        println!("answer {answer} {owner}");
    }
}
