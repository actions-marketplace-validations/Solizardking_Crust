//! Optional Agave localnet replay of the same CTC1 fixtures.
//!
//! Starts a loopback `solana-test-validator`, injects fixture accounts at
//! genesis, and submits signed transactions with ephemeral test keys. This is
//! not a user wallet and does not talk to a public cluster.

use std::fs;
use std::net::TcpListener;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::thread;
use std::time::{Duration, Instant};

use base64::Engine;
use ctc1_client::{
    classify_transfer, decode_instruction_error, inspect_balances, transfer_account_metas,
    InstructionFailure, ProgramError, TransferAccounts,
};
use serde_json::{json, Value};
use solana_instruction::{AccountMeta, Instruction};
use solana_keypair::Keypair;
use solana_message::Message;
use solana_signer::Signer;
use solana_transaction::Transaction;

use crate::cases::{
    all_cases, encode_case_cells, fixture_keypair, fixture_program_id, instruction_bytes, CaseKind,
    FixtureCase,
};
use crate::{CaseResult, SuiteReport};

pub fn run(elf: &[u8], validator: &Path) -> Result<SuiteReport, String> {
    if !validator.is_file() {
        return Err(format!(
            "Agave validator is not an executable file: {}",
            validator.display()
        ));
    }
    let work = tempfile_dir()?;
    let elf_path = work.join("ctc1.so");
    fs::write(&elf_path, elf).map_err(|err| format!("write ELF: {err}"))?;
    let rpc_port = free_port()?;
    let faucet_port = free_port()?;
    let gossip_port = free_port()?;
    let program_id = fixture_program_id();
    let payer = fixture_keypair(0, "agave-payer");

    let cases = all_cases();
    let mut genesis_accounts = Vec::new();
    for (index, case) in cases.iter().enumerate() {
        let source = fixture_keypair(index, "source");
        let destination = fixture_keypair(index, "destination");
        let (source_data, dest_data) = encode_case_cells(case, source.pubkey(), destination.pubkey());
        let owner = if case.wrong_owner {
            solana_address::Address::new_from_array([0u8; 32])
        } else {
            program_id
        };
        genesis_accounts.push((
            source.pubkey(),
            owner,
            source_data.to_vec(),
            work.join(format!("src-{index}.json")),
        ));
        if !case.alias_accounts {
            genesis_accounts.push((
                destination.pubkey(),
                program_id,
                dest_data.to_vec(),
                work.join(format!("dst-{index}.json")),
            ));
        }
    }
    for (address, owner, data, path) in &genesis_accounts {
        write_account_json(path, address, owner, data)?;
    }

    let mut cmd = Command::new(validator);
    cmd.arg("--ledger")
        .arg(work.join("ledger"))
        .arg("--bind-address")
        .arg("127.0.0.1")
        .arg("--rpc-port")
        .arg(rpc_port.to_string())
        .arg("--faucet-port")
        .arg(faucet_port.to_string())
        .arg("--gossip-port")
        .arg(gossip_port.to_string())
        .arg("--mint")
        .arg(payer.pubkey().to_string())
        .arg("--bpf-program")
        .arg(program_id.to_string())
        .arg(&elf_path)
        .arg("--reset")
        .arg("--quiet")
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    for (address, _, _, path) in &genesis_accounts {
        cmd.arg("--account").arg(address.to_string()).arg(path);
    }

    let mut child = cmd
        .spawn()
        .map_err(|err| format!("failed to start validator: {err}"))?;
    let rpc = Rpc { port: rpc_port };
    let result = (|| {
        wait_healthy(&rpc, &mut child)?;
        let mut results = Vec::new();
        let mut passed = true;
        for (index, case) in cases.iter().enumerate() {
            let outcome = run_case(&rpc, index, case, &payer)?;
            if !outcome.passed {
                passed = false;
            }
            results.push(outcome);
        }
        Ok(SuiteReport {
            runner: "agave".into(),
            passed,
            cases: results,
        })
    })();
    let _ = child.kill();
    let _ = child.wait();
    let _ = fs::remove_dir_all(&work);
    result
}

fn run_case(rpc: &Rpc, index: usize, case: &FixtureCase, payer: &Keypair) -> Result<CaseResult, String> {
    let program_id = fixture_program_id();
    let source = fixture_keypair(index, "source");
    let destination = fixture_keypair(index, "destination");
    let dest_address = if case.alias_accounts {
        source.pubkey()
    } else {
        destination.pubkey()
    };
    let before_source = rpc.get_account_data(&source.pubkey())?;
    let before_dest = rpc.get_account_data(&dest_address)?;
    let before = inspect_balances(&before_source, &before_dest)
        .map_err(|err| format!("{}: {err}", case.name))?;
    let raw = instruction_bytes(case);
    let mut metas = transfer_account_metas(&source.pubkey(), &dest_address);
    metas[0].is_signer = case.source_signs;
    metas[1].is_writable = case.destination_writable;
    if case.extra_account {
        metas.push(AccountMeta::new(payer.pubkey(), true));
    }
    let ix = Instruction {
        program_id,
        accounts: metas,
        data: raw.clone(),
    };
    let blockhash = rpc.latest_blockhash()?;
    let mut signers: Vec<&Keypair> = vec![payer];
    if case.source_signs {
        signers.push(&source);
    }
    let tx = Transaction::new(
        &signers,
        Message::new(&[ix], Some(&payer.pubkey())),
        blockhash,
    );
    let classified = classify_transfer(
        &TransferAccounts {
            program_id,
            source: source.pubkey(),
            destination: dest_address,
            source_owner: if case.wrong_owner {
                solana_address::Address::new_from_array([0u8; 32])
            } else {
                program_id
            },
            destination_owner: program_id,
            source_signer: case.source_signs,
            source_writable: true,
            destination_writable: case.destination_writable,
            source_data: &before_source,
            destination_data: &before_dest,
            instruction: &raw,
        },
        None,
    );
    let send = rpc.send_and_confirm(&tx)?;
    let after_source = rpc.get_account_data(&source.pubkey())?;
    let after_dest = rpc.get_account_data(&dest_address)?;
    let after = inspect_balances(&after_source, &after_dest).ok();

    match case.kind {
        CaseKind::Success => {
            let accepted = send.err.is_none();
            let after_ok = after
                .map(|view| {
                    view.source_balance == case.source_balance - case.amount
                        && view.destination_balance == case.destination_balance + case.amount
                        && view.source_nonce == case.source_nonce + 1
                })
                .unwrap_or(false);
            let passed = accepted && after_ok && classified.is_none();
            Ok(CaseResult {
                name: case.name.into(),
                kind: "success".into(),
                passed,
                accepted,
                decoded_error: None,
                reject_reason: None,
                balances_unchanged: None,
                source_balance_before: before.source_balance,
                destination_balance_before: before.destination_balance,
                source_nonce_before: before.source_nonce,
                source_balance_after: after.map(|v| v.source_balance).unwrap_or(0),
                destination_balance_after: after.map(|v| v.destination_balance).unwrap_or(0),
                source_nonce_after: after.map(|v| v.source_nonce).unwrap_or(0),
                detail: if passed {
                    None
                } else {
                    Some(format!("agave success mismatch: {:?}", send.err))
                },
            })
        }
        CaseKind::Rejection => {
            let accepted = send.err.is_none();
            let decoded = send
                .err
                .as_ref()
                .map(|err| decode_instruction_error(&err.to_string()));
            let balances_unchanged = after_source == before_source
                && after_dest == before_dest
                && after
                    .map(|view| {
                        view.source_balance == before.source_balance
                            && view.destination_balance == before.destination_balance
                    })
                    .unwrap_or(false);
            let decoded_ok = matches!(
                decoded,
                Some(InstructionFailure::Program(ProgramError::Rejected))
            );
            let passed = !accepted
                && decoded_ok
                && balances_unchanged
                && classified == case.expected_reason;
            Ok(CaseResult {
                name: case.name.into(),
                kind: "rejection".into(),
                passed,
                accepted,
                decoded_error: decoded.as_ref().map(|err| match err {
                    InstructionFailure::Program(ProgramError::Rejected) => "Rejected".into(),
                    other => other.to_string(),
                }),
                reject_reason: classified.map(|reason| reason.as_str().into()),
                balances_unchanged: Some(balances_unchanged),
                source_balance_before: before.source_balance,
                destination_balance_before: before.destination_balance,
                source_nonce_before: before.source_nonce,
                source_balance_after: after
                    .map(|v| v.source_balance)
                    .unwrap_or(before.source_balance),
                destination_balance_after: after
                    .map(|v| v.destination_balance)
                    .unwrap_or(before.destination_balance),
                source_nonce_after: after
                    .map(|v| v.source_nonce)
                    .unwrap_or(before.source_nonce),
                detail: if passed {
                    None
                } else {
                    Some(format!(
                        "agave rejection mismatch accepted={accepted} decoded={decoded:?} classified={classified:?} err={:?}",
                        send.err
                    ))
                },
            })
        }
    }
}

struct Rpc {
    port: u16,
}

struct SendOutcome {
    err: Option<Value>,
}

impl Rpc {
    fn call(&self, method: &str, params: Value) -> Result<Value, String> {
        let body = json!({"jsonrpc": "2.0", "id": 1, "method": method, "params": params});
        let response = ureq::post(&format!("http://127.0.0.1:{}", self.port))
            .set("Content-Type", "application/json")
            .send_json(body)
            .map_err(|err| format!("rpc {method}: {err}"))?;
        let value: Value = response
            .into_json()
            .map_err(|err| format!("rpc {method} json: {err}"))?;
        if let Some(error) = value.get("error") {
            return Err(format!("rpc {method}: {error}"));
        }
        value
            .get("result")
            .cloned()
            .ok_or_else(|| format!("rpc {method}: missing result"))
    }

    fn latest_blockhash(&self) -> Result<solana_hash::Hash, String> {
        let result = self.call("getLatestBlockhash", json!([{"commitment": "confirmed"}]))?;
        let hash = result["value"]["blockhash"]
            .as_str()
            .ok_or("missing blockhash")?;
        hash.parse()
            .map_err(|err| format!("blockhash parse: {err}"))
    }

    fn get_account_data(&self, address: &solana_address::Address) -> Result<Vec<u8>, String> {
        let result = self.call(
            "getAccountInfo",
            json!([address.to_string(), {"encoding": "base64", "commitment": "confirmed"}]),
        )?;
        let data = result["value"]["data"][0]
            .as_str()
            .ok_or_else(|| format!("missing account {address}"))?;
        base64::engine::general_purpose::STANDARD
            .decode(data)
            .map_err(|err| format!("account base64: {err}"))
    }

    fn send_and_confirm(&self, tx: &Transaction) -> Result<SendOutcome, String> {
        let bytes = bincode_serialize(tx)?;
        let encoded = base64::engine::general_purpose::STANDARD.encode(bytes);
        let signature = self.call(
            "sendTransaction",
            json!([encoded, {"encoding": "base64", "skipPreflight": true, "preflightCommitment": "confirmed"}]),
        )?;
        let sig = signature.as_str().ok_or("missing signature")?.to_string();
        let deadline = Instant::now() + Duration::from_secs(30);
        while Instant::now() < deadline {
            let status = self.call("getSignatureStatuses", json!([[sig.clone()]]))?;
            if let Some(entry) = status["value"][0].as_object() {
                let failed = entry.get("err").is_some_and(|err| !err.is_null());
                if entry.get("confirmationStatus").and_then(Value::as_str) == Some("confirmed")
                    || entry.get("confirmationStatus").and_then(Value::as_str) == Some("finalized")
                    || failed
                {
                    return Ok(SendOutcome {
                        err: entry.get("err").cloned().filter(|v| !v.is_null()),
                    });
                }
            }
            thread::sleep(Duration::from_millis(200));
        }
        Err(format!("transaction {sig} did not confirm"))
    }
}

fn bincode_serialize(tx: &Transaction) -> Result<Vec<u8>, String> {
    bincode::serialize(tx).map_err(|err| format!("serialize tx: {err}"))
}

fn wait_healthy(rpc: &Rpc, child: &mut Child) -> Result<(), String> {
    let deadline = Instant::now() + Duration::from_secs(45);
    while Instant::now() < deadline {
        if let Ok(Some(status)) = child.try_wait() {
            return Err(format!("validator exited early: {status}"));
        }
        if rpc.call("getHealth", json!([])).ok().as_ref() == Some(&json!("ok")) {
            return Ok(());
        }
        thread::sleep(Duration::from_millis(400));
    }
    Err("validator health check timed out".into())
}

fn write_account_json(
    path: &Path,
    address: &solana_address::Address,
    owner: &solana_address::Address,
    data: &[u8],
) -> Result<(), String> {
    let encoded = base64::engine::general_purpose::STANDARD.encode(data);
    let body = json!({
        "pubkey": address.to_string(),
        "account": {
            "lamports": 10_000_000,
            "data": [encoded, "base64"],
            "owner": owner.to_string(),
            "executable": false,
            "rentEpoch": 0,
            "space": data.len()
        }
    });
    fs::write(path, serde_json::to_vec_pretty(&body).unwrap())
        .map_err(|err| format!("write account json: {err}"))
}

fn free_port() -> Result<u16, String> {
    TcpListener::bind("127.0.0.1:0")
        .and_then(|listener| listener.local_addr())
        .map(|addr| addr.port())
        .map_err(|err| format!("bind port: {err}"))
}

fn tempfile_dir() -> Result<PathBuf, String> {
    let dir = std::env::temp_dir().join(format!(
        "ctc1-agave-{}",
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap()
            .as_nanos()
    ));
    fs::create_dir_all(&dir).map_err(|err| format!("temp dir: {err}"))?;
    Ok(dir)
}
