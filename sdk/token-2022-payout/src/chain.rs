//! The two local runtimes that replay the same transactions.

use std::fs;
use std::net::TcpListener;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::thread::sleep;
use std::time::{Duration, Instant};

use base64::{engine::general_purpose::STANDARD, Engine};
use litesvm::LiteSVM;
use serde_json::{json, Value};
use solana_address::Address;
use solana_clock::Clock;
use solana_hash::Hash;
use solana_instruction::Instruction;
use solana_keypair::Keypair;
use solana_message::Message;
use solana_signer::Signer;
use solana_transaction::Transaction;

/// `Ok(units)` when accepted. `Err` holds the runtime's error text.
pub type Outcome = Result<u64, String>;

pub trait Chain {
    fn name(&self) -> String;
    fn epoch(&mut self) -> Result<u64, String>;
    /// Lamports, owner and data; `None` when the account does not exist.
    fn account(&mut self, address: &Address) -> Result<Option<(u64, Address, Vec<u8>)>, String>;
    /// Sends one transaction. The fee payer always signs.
    fn send(&mut self, instructions: &[Instruction], signers: &[&Keypair]) -> Result<Outcome, String>;
}

pub fn fee_payer() -> Keypair {
    Keypair::new_from_array([0xfe; 32])
}

fn sign(instructions: &[Instruction], signers: &[&Keypair], hash: Hash) -> Transaction {
    let payer = fee_payer();
    let message = Message::new(instructions, Some(&payer.pubkey()));
    let mut keys = vec![&payer];
    keys.extend(signers);
    Transaction::new(&keys, message, hash)
}

// -- LiteSVM -------------------------------------------------------------------
pub struct Lite(LiteSVM);

impl Lite {
    pub fn start(program: Address, elf: &[u8]) -> Result<Self, String> {
        let mut svm = LiteSVM::new();
        svm.add_program(program, elf).map_err(|e| format!("load program: {e}"))?;
        svm.airdrop(&fee_payer().pubkey(), 100_000_000_000).map_err(|e| format!("airdrop: {e:?}"))?;
        Ok(Self(svm))
    }
}

impl Chain for Lite {
    fn name(&self) -> String {
        "litesvm 0.18.4".into()
    }

    fn epoch(&mut self) -> Result<u64, String> {
        Ok(self.0.get_sysvar::<Clock>().epoch)
    }

    fn account(&mut self, address: &Address) -> Result<Option<(u64, Address, Vec<u8>)>, String> {
        Ok(self.0.get_account(address).map(|a| (a.lamports, a.owner, a.data)))
    }

    fn send(&mut self, instructions: &[Instruction], signers: &[&Keypair]) -> Result<Outcome, String> {
        self.0.expire_blockhash();
        let transaction = sign(instructions, signers, self.0.latest_blockhash());
        Ok(match self.0.send_transaction(transaction) {
            Ok(meta) => Ok(meta.compute_units_consumed),
            Err(failed) => Err(format!("{:?}", failed.err)),
        })
    }
}

// -- Local Agave ---------------------------------------------------------------
pub struct Agave {
    child: Child,
    work: PathBuf,
    port: u16,
    version: String,
}

impl Drop for Agave {
    fn drop(&mut self) {
        let _ = self.child.kill();
        let _ = self.child.wait();
        let _ = fs::remove_dir_all(&self.work);
    }
}

fn free_port() -> Result<u16, String> {
    let socket = TcpListener::bind("127.0.0.1:0").map_err(|e| e.to_string())?;
    Ok(socket.local_addr().map_err(|e| e.to_string())?.port())
}

impl Agave {
    /// Starts a fresh loopback-only validator with the check program in genesis.
    pub fn start(validator: &Path, program: Address, elf: &Path, work: PathBuf) -> Result<Self, String> {
        fs::create_dir(&work).map_err(|e| format!("create {}: {e}", work.display()))?;
        let port = free_port()?;
        let mut command = Command::new(validator);
        command
            .args(["--bind-address", "127.0.0.1", "--reset", "--quiet"])
            .arg("--ledger").arg(work.join("ledger"))
            .arg("--rpc-port").arg(port.to_string())
            .arg("--faucet-port").arg(free_port()?.to_string())
            .arg("--gossip-port").arg(free_port()?.to_string())
            .arg("--mint").arg(fee_payer().pubkey().to_string())
            .arg("--bpf-program").arg(program.to_string()).arg(elf)
            .stdout(Stdio::null())
            .stderr(Stdio::null());
        let child = command.spawn().map_err(|e| format!("start validator: {e}"))?;
        let mut chain = Self { child, work, port, version: String::new() };
        let deadline = Instant::now() + Duration::from_secs(90);
        loop {
            if let Some(status) = chain.child.try_wait().map_err(|e| e.to_string())? {
                return Err(format!("validator exited early: {status}"));
            }
            if chain.rpc("getHealth", json!([])).map(|v| v == "ok").unwrap_or(false)
                && chain.rpc("getSlot", json!([{"commitment": "confirmed"}])).ok().and_then(|v| v.as_u64()).unwrap_or(0) > 1
            {
                break;
            }
            if Instant::now() > deadline {
                return Err("validator did not become healthy in 90 seconds".into());
            }
            sleep(Duration::from_millis(300));
        }
        chain.version = chain.rpc("getVersion", json!([]))?["solana-core"].as_str().unwrap_or("unknown").into();
        Ok(chain)
    }

    fn rpc(&self, method: &str, params: Value) -> Result<Value, String> {
        let url = format!("http://127.0.0.1:{}", self.port);
        let reply: Value = ureq::AgentBuilder::new()
            .timeout(Duration::from_secs(10))
            .build()
            .post(&url)
            .send_json(json!({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}))
            .map_err(|e| format!("{method}: {e}"))?
            .into_json()
            .map_err(|e| format!("{method}: {e}"))?;
        match reply.get("error") {
            Some(error) => Err(format!("{method}: {error}")),
            None => Ok(reply["result"].clone()),
        }
    }
}

impl Chain for Agave {
    fn name(&self) -> String {
        format!("agave {} (local validator)", self.version)
    }

    fn epoch(&mut self) -> Result<u64, String> {
        self.rpc("getEpochInfo", json!([{"commitment": "confirmed"}]))?["epoch"].as_u64().ok_or_else(|| "no epoch".into())
    }

    fn account(&mut self, address: &Address) -> Result<Option<(u64, Address, Vec<u8>)>, String> {
        let reply = self.rpc("getAccountInfo", json!([address.to_string(), {"encoding": "base64", "commitment": "confirmed"}]))?;
        let value = &reply["value"];
        if value.is_null() {
            return Ok(None);
        }
        let data = STANDARD.decode(value["data"][0].as_str().ok_or("no data")?).map_err(|e| e.to_string())?;
        let owner = value["owner"].as_str().ok_or("no owner")?.parse::<Address>().map_err(|e| e.to_string())?;
        Ok(Some((value["lamports"].as_u64().ok_or("no lamports")?, owner, data)))
    }

    fn send(&mut self, instructions: &[Instruction], signers: &[&Keypair]) -> Result<Outcome, String> {
        let reply = self.rpc("getLatestBlockhash", json!([{"commitment": "confirmed"}]))?;
        let hash = reply["value"]["blockhash"].as_str().ok_or("no blockhash")?.parse::<Hash>().map_err(|e| e.to_string())?;
        let transaction = sign(instructions, signers, hash);
        let raw = bincode::serialize(&transaction).map_err(|e| e.to_string())?;
        let signature = self.rpc("sendTransaction", json!([STANDARD.encode(raw), {"encoding": "base64", "skipPreflight": true}]))?;
        let deadline = Instant::now() + Duration::from_secs(30);
        while Instant::now() < deadline {
            let found = self.rpc("getTransaction", json!([signature, {"commitment": "confirmed", "maxSupportedTransactionVersion": 0}]))?;
            if !found.is_null() {
                let units = found["meta"]["computeUnitsConsumed"].as_u64().unwrap_or(0);
                let error = &found["meta"]["err"];
                return Ok(if error.is_null() { Ok(units) } else { Err(error.to_string()) });
            }
            sleep(Duration::from_millis(100));
        }
        Err("transaction was not confirmed in 30 seconds".into())
    }
}

/// Which instruction failed, and its custom error code, from a LiteSVM or RPC error.
pub fn failed_at(text: &str) -> Option<(u32, u32)> {
    let number = |after: &str| -> Option<u32> {
        let rest = text.split(after).nth(1)?;
        rest.chars().skip_while(|c| !c.is_ascii_digit()).take_while(char::is_ascii_digit).collect::<String>().parse().ok()
    };
    Some((number("InstructionError")?, number("Custom")?))
}
