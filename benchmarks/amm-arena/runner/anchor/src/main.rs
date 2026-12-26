// Matched litesvm 0.18.4 (with_mainnet_features) replay for Anchor AMM.
// Reuses the exact same VM, features, 105-call corpus, and 19 boundary
// fixtures as fixture_runner, adapting only Anchor's 8-byte instruction and
// account discriminators per benchmarks/amm-arena/manifest.json.
// Error codes differ by design (Anchor custom codes vs raw-ABI 1..=8), so
// corpus parity checks ok/fail, sol_log_64 numbers, and (reserve_x, reserve_y).
use litesvm::LiteSVM;
use solana_account::Account;
use solana_address::Address;
use solana_instruction::{AccountMeta, Instruction};
use solana_keypair::Keypair;
use solana_message::Message;
use solana_signer::Signer;
use solana_transaction::Transaction;

const DISC_INIT: [u8; 8] = [220, 59, 207, 236, 108, 250, 47, 100];
const DISC_SWAP_X_FOR_Y: [u8; 8] = [47, 207, 220, 222, 220, 208, 46, 240];
const DISC_SWAP_Y_FOR_X: [u8; 8] = [60, 252, 223, 154, 199, 27, 25, 19];
const DISC_ACCOUNT_POOL: [u8; 8] = [241, 154, 109, 4, 17, 177, 109, 188];

fn xorshift64(s: &mut u64) -> u64 {
    let mut x = *s;
    x ^= x << 13;
    x ^= x >> 7;
    x ^= x << 17;
    *s = x;
    x
}

fn log_cu(logs: &[String]) -> u64 {
    let mut total = 0u64;
    for line in logs {
        if let Some(m) = line.strip_prefix("Program log: ") {
            if m.starts_with("0x") {
                total += 100;
            } else {
                total += 100u64.max(m.len() as u64);
            }
        }
    }
    total
}

fn log_count(logs: &[String]) -> usize {
    logs.iter().filter(|l| l.starts_with("Program log: ")).count()
}

fn parse_numbers(logs: &[String]) -> Option<Vec<u64>> {
    for line in logs {
        if let Some(m) = line.strip_prefix("Program log: 0x") {
            let full = format!("0x{}", m);
            let vals: Vec<u64> = full
                .split(", ")
                .map(|s| u64::from_str_radix(s.trim_start_matches("0x"), 16).unwrap())
                .collect();
            return Some(vals);
        }
    }
    None
}

struct Out {
    ok: bool,
    code: Option<u32>,
    cu: u64,
    logs: Vec<String>,
}

struct Vm {
    svm: LiteSVM,
    payer: Keypair,
    pid: Address,
    pool: Address,
    other: Address,
}

impl Vm {
    fn new(elf: &[u8], pid: Address) -> Vm {
        let mut svm = LiteSVM::new().with_mainnet_features();
        let payer = Keypair::new_from_array([
            0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22,
            23, 24, 25, 26, 27, 28, 29, 30, 31,
        ]);
        svm.airdrop(&payer.pubkey(), 1_000_000_000_000).unwrap();
        let pool = Address::new_from_array([7u8; 32]);
        svm.add_program(pid, elf).expect("add_program");
        Vm { svm, payer, pid, pool, other: Address::new_from_array([8u8; 32]) }
    }

    fn set_pool(&mut self, key: Address, data: Vec<u8>, owner: Address) {
        let rent = self.svm.minimum_balance_for_rent_exemption(data.len());
        self.svm
            .set_account(
                key,
                Account { lamports: rent, data, owner, executable: false, rent_epoch: 0 },
            )
            .unwrap();
    }

    fn send(&mut self, data: Vec<u8>, metas: Vec<AccountMeta>) -> Out {
        self.svm.expire_blockhash();
        let ix = Instruction::new_with_bytes(self.pid, &data, metas);
        let bh = self.svm.latest_blockhash();
        let msg = Message::new_with_blockhash(&[ix], Some(&self.payer.pubkey()), &bh);
        let tx = Transaction::new(&[&self.payer], msg, bh);
        match self.svm.send_transaction(tx) {
            Ok(meta) => Out { ok: true, code: None, cu: meta.compute_units_consumed, logs: meta.logs },
            Err(fail) => {
                let s = format!("{:?}", fail.err);
                let code = if let Some(idx) = s.find("Custom(") {
                    let rest = &s[idx + 7..];
                    rest.split(')').next().and_then(|n| n.parse::<u32>().ok())
                } else {
                    None
                };
                Out { ok: false, code, cu: fail.meta.compute_units_consumed, logs: fail.meta.logs }
            }
        }
    }

    fn ix_bytes(tag: u64, a: u64, b: u64) -> Vec<u8> {
        let disc = match tag {
            0 => DISC_INIT,
            1 => DISC_SWAP_X_FOR_Y,
            2 => DISC_SWAP_Y_FOR_X,
            _ => [0xde, 0xad, 0xbe, 0xef, 0, 0, 0, 0],
        };
        let mut data = Vec::with_capacity(24);
        data.extend_from_slice(&disc);
        data.extend_from_slice(&a.to_le_bytes());
        data.extend_from_slice(&b.to_le_bytes());
        data
    }

    fn call(&mut self, tag: u64, a: u64, b: u64) -> Out {
        let pool = self.pool;
        self.send(Self::ix_bytes(tag, a, b), vec![AccountMeta::new(pool, false)])
    }

    fn reserves(&self) -> (u64, u64) {
        let d = self.svm.get_account(&self.pool).unwrap().data;
        if d.len() < 24 {
            return (0, 0);
        }
        (
            u64::from_le_bytes(d[8..16].try_into().unwrap()),
            u64::from_le_bytes(d[16..24].try_into().unwrap()),
        )
    }

    fn raw_state(&self) -> Vec<u64> {
        let d = self.svm.get_account(&self.pool).unwrap().data;
        if d.len() < 24 {
            return vec![];
        }
        let flag = if d[0..8] == DISC_ACCOUNT_POOL { 1 } else if d[0..8] == [0u8; 8] { 0 } else { u64::MAX };
        vec![
            flag,
            u64::from_le_bytes(d[8..16].try_into().unwrap()),
            u64::from_le_bytes(d[16..24].try_into().unwrap()),
        ]
    }
}

fn pack_pool(rx: u64, ry: u64) -> Vec<u8> {
    let mut d = Vec::with_capacity(24);
    d.extend_from_slice(&DISC_ACCOUNT_POOL);
    d.extend_from_slice(&rx.to_le_bytes());
    d.extend_from_slice(&ry.to_le_bytes());
    d
}

fn jnums(v: &Option<Vec<u64>>) -> String {
    match v {
        None => "null".to_string(),
        Some(xs) => format!("[{}]", xs.iter().map(|x| x.to_string()).collect::<Vec<_>>().join(", ")),
    }
}
fn jcode(c: Option<u32>) -> String {
    c.map(|c| c.to_string()).unwrap_or("null".to_string())
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let (label, path, expect_path, out_path) = (&args[1], &args[2], &args[3], &args[4]);
    let elf = std::fs::read(path).expect("read elf");
    let pid: Address = "FCuEXpfr8X3b4RukatCvYejbzgVGbKxFzwvV3rkRfAXy".parse().unwrap();
    let expect_txt = std::fs::read_to_string(expect_path).unwrap();
    let mut expect: Vec<(String, bool, Option<u32>, Option<Vec<u64>>, Vec<u64>)> = Vec::new();
    for line in expect_txt.lines().filter(|l| !l.trim().is_empty()) {
        let f: Vec<&str> = line.split('|').collect();
        let parse_list = |s: &str| -> Option<Vec<u64>> {
            if s == "null" { None } else { Some(s.split(',').filter(|x| !x.is_empty()).map(|x| x.parse().unwrap()).collect()) }
        };
        expect.push((
            f[0].to_string(),
            f[1] == "1",
            if f[2] == "null" { None } else { Some(f[2].parse().unwrap()) },
            parse_list(f[3]),
            parse_list(f[4]).unwrap_or_default(),
        ));
    }
    assert_eq!(expect.len(), 105);

    let mut vm = Vm::new(&elf, pid);
    vm.set_pool(vm.pool, vec![0u8; 24], vm.pid);
    let mut corpus_pass = 0;
    let mut records = Vec::new();
    let mut swap_cus = Vec::new();
    let mut swap_nolog = Vec::new();
    let mut swap_log_counts = Vec::new();
    let mut init_cu = 0;
    let mut seed = 42u64;
    for (i, e) in expect.iter().enumerate() {
        let (tag, a, b) = if i == 0 {
            (1, 10, 0)
        } else if i == 1 {
            (0, 1_000_000_000_000, 5_000_000_000_000)
        } else if i == 2 {
            (0, 1, 1)
        } else if i == 3 {
            (1, 0, 0)
        } else if i == 4 {
            (1, 1_000_000, u64::MAX)
        } else {
            let s = xorshift64(&mut seed);
            let tag = 1 + ((i as u64 - 5) % 2);
            let (rx, ry) = vm.reserves();
            let rin = if tag == 1 { rx } else { ry };
            (tag, 1 + s % (rin / 10), 0)
        };
        let got = vm.call(tag, a, b);
        let st = vm.raw_state();
        let nums = parse_numbers(&got.logs);
        // Anchor is exempt from raw-ABI error codes; check ok/fail, log numbers, and full post-state (incl. initialized discriminator).
        let pass = got.ok == e.1 && nums == e.3 && st == e.4;
        if pass { corpus_pass += 1; } else {
            println!("CORPUS FAIL {} got ok={} code={:?} nums={:?} state={:?} expect ok={} nums={:?} state={:?}",
                e.0, got.ok, got.code, nums, st, e.1, e.3, e.4);
        }
        if i == 1 { init_cu = got.cu; }
        if i >= 5 {
            swap_cus.push(got.cu);
            swap_nolog.push(got.cu - log_cu(&got.logs));
            swap_log_counts.push(log_count(&got.logs));
        }
        records.push(format!(
            "{{\"name\": \"{}\", \"tag\": {}, \"a\": {}, \"b\": {}, \"ok\": {}, \"code\": {}, \"raw_expected_code\": {}, \"cu\": {}, \"log_cu\": {}, \"log_count\": {}, \"numbers\": {}, \"state\": {}, \"pass\": {}}}",
            e.0, tag, a, b, got.ok, jcode(got.code), jcode(e.2), got.cu, log_cu(&got.logs), log_count(&got.logs), jnums(&nums), jnums(&Some(st)), pass
        ));
    }

    // ---- boundary fixtures (adapted for Anchor discriminator & error-code exemption) ----
    let pid = vm.pid;
    let pool = vm.pool;
    let other = vm.other;
    let mut fx_pass = 0;
    let mut fx_total = 0;
    struct Fx<'a> {
        name: &'a str,
        data: Vec<u8>,
        owner_other: bool,
        ix: Vec<u8>,
        metas: Vec<AccountMeta>,
        ok: bool,
        state: Option<Vec<u64>>,
    }
    let std_metas = vec![AccountMeta::new(pool, false)];
    let live = pack_pool(100, 200);
    let tiny = pack_pool(5, 5);
    let mid = pack_pool(100, 100);
    let big = pack_pool(1_000_000_000_000, 5_000_000_000_000);
    let mut odd = vec![0u8; 24];
    odd[0] = 7;
    let fxs = vec![
        Fx { name: "wrong owner", data: vec![0; 24], owner_other: true, ix: Vm::ix_bytes(0, 1, 1), metas: std_metas.clone(), ok: false, state: None },
        Fx { name: "read-only pool", data: vec![0; 24], owner_other: false, ix: Vm::ix_bytes(0, 1, 1), metas: vec![AccountMeta::new_readonly(pool, false)], ok: false, state: None },
        Fx { name: "two accounts", data: vec![0; 24], owner_other: false, ix: Vm::ix_bytes(0, 1, 1), metas: vec![AccountMeta::new(pool, false), AccountMeta::new(other, false)], ok: true, state: None },
        Fx { name: "zero accounts", data: vec![0; 24], owner_other: false, ix: Vm::ix_bytes(0, 1, 1), metas: vec![], ok: false, state: None },
        Fx { name: "short instruction", data: vec![0; 24], owner_other: false, ix: Vm::ix_bytes(0, 1, 1)[..16].to_vec(), metas: std_metas.clone(), ok: false, state: None },
        Fx { name: "long instruction", data: vec![0; 24], owner_other: false, ix: { let mut v = Vm::ix_bytes(0, 1, 1); v.extend_from_slice(&0u64.to_le_bytes()); v }, metas: std_metas.clone(), ok: true, state: None },
        Fx { name: "short pool data", data: vec![0; 16], owner_other: false, ix: Vm::ix_bytes(0, 1, 1), metas: std_metas.clone(), ok: false, state: None },
        Fx { name: "pool data 25 bytes", data: vec![0; 25], owner_other: false, ix: Vm::ix_bytes(0, 1000, 2000), metas: std_metas.clone(), ok: true, state: Some(vec![1, 1000, 2000]) },
        Fx { name: "pool data 32 bytes", data: vec![0; 32], owner_other: false, ix: Vm::ix_bytes(0, 1000, 2000), metas: std_metas.clone(), ok: true, state: Some(vec![1, 1000, 2000]) },
        Fx { name: "unknown tag, no pool", data: vec![0; 24], owner_other: false, ix: Vm::ix_bytes(7, 1, 1), metas: std_metas.clone(), ok: false, state: None },
        Fx { name: "swap y before init", data: vec![0; 24], owner_other: false, ix: Vm::ix_bytes(2, 10, 0), metas: std_metas.clone(), ok: false, state: None },
        Fx { name: "init with a = 0", data: vec![0; 24], owner_other: false, ix: Vm::ix_bytes(0, 0, 5), metas: std_metas.clone(), ok: false, state: None },
        Fx { name: "init with b = 0", data: vec![0; 24], owner_other: false, ix: Vm::ix_bytes(0, 5, 0), metas: std_metas.clone(), ok: false, state: None },
        Fx { name: "unknown tag, live pool", data: live.clone(), owner_other: false, ix: Vm::ix_bytes(7, 1, 1), metas: std_metas.clone(), ok: false, state: None },
        Fx { name: "quote rounds to zero", data: tiny.clone(), owner_other: false, ix: Vm::ix_bytes(1, 1, 0), metas: std_metas.clone(), ok: false, state: None },
        Fx { name: "min_out equal to quote", data: mid.clone(), owner_other: false, ix: Vm::ix_bytes(1, 10, 9), metas: std_metas.clone(), ok: true, state: Some(vec![1, 110, 91]) },
        Fx { name: "min_out one above quote", data: mid.clone(), owner_other: false, ix: Vm::ix_bytes(1, 10, 10), metas: std_metas.clone(), ok: false, state: None },
        Fx { name: "u64max amount aborts", data: big.clone(), owner_other: false, ix: Vm::ix_bytes(1, u64::MAX, 0), metas: std_metas.clone(), ok: false, state: None },
        Fx { name: "nonzero flag is initialized", data: odd.clone(), owner_other: false, ix: Vm::ix_bytes(0, 1, 1), metas: std_metas.clone(), ok: false, state: None },
    ];
    vm.set_pool(other, vec![0u8; 24], pid);
    for f in &fxs {
        fx_total += 1;
        let owner = if f.owner_other { other } else { pid };
        vm.set_pool(pool, f.data.clone(), owner);
        let got = vm.send(f.ix.clone(), f.metas.clone());
        let mut pass = got.ok == f.ok;
        if let Some(s) = &f.state {
            pass = pass && &vm.raw_state() == s;
        }
        if pass { fx_pass += 1; } else {
            println!("FIXTURE NOTE {} got ok={} code={:?} (anchor-expected ok={})", f.name, got.ok, got.code, f.ok);
        }
        records.push(format!(
            "{{\"name\": \"fixture: {}\", \"ok\": {}, \"code\": {}, \"cu\": {}, \"log_count\": {}, \"numbers\": {}, \"pass\": {}}}",
            f.name, got.ok, jcode(got.code), got.cu, log_count(&got.logs), jnums(&parse_numbers(&got.logs)), pass
        ));
    }

    let mut sorted = swap_cus.clone();
    sorted.sort();
    let mean = swap_cus.iter().sum::<u64>() as f64 / swap_cus.len() as f64;
    let mean_nolog = swap_nolog.iter().sum::<u64>() as f64 / swap_nolog.len() as f64;
    let median = (sorted[49] + sorted[50]) as f64 / 2.0;
    let min_logs = *swap_log_counts.iter().min().unwrap();
    let max_logs = *swap_log_counts.iter().max().unwrap();
    println!(
        "{}: corpus {}/105 fixtures {}/{} (incl. Anchor remaining-accounts/trailing-bytes behavior) elf={}B init={} swap_logged mean={:.2} median={:.1} min={} max={} nolog mean={:.2} log_lines_per_swap={}..{}",
        label, corpus_pass, fx_pass, fx_total, elf.len(), init_cu, mean, median, sorted[0], sorted[99], mean_nolog, min_logs, max_logs
    );
    let json = format!(
        "{{\n \"label\": \"{}\",\n \"runtime\": \"litesvm 0.18.4 with_mainnet_features\",\n \"abi_note\": \"Anchor 8-byte discriminators and Anchor error codes (exempt per manifest.json)\",\n \"elf_bytes\": {},\n \"corpus_passed\": {},\n \"corpus_total\": 105,\n \"fixtures_passed\": {},\n \"fixtures_total\": {},\n \"init_cu\": {},\n \"swap_mean_cu\": {:.2},\n \"swap_median_cu\": {:.1},\n \"swap_min_cu\": {},\n \"swap_max_cu\": {},\n \"swap_mean_nolog_cu\": {:.2},\n \"swap_log_lines_min\": {},\n \"swap_log_lines_max\": {},\n \"records\": [\n  {}\n ]\n}}\n",
        label, elf.len(), corpus_pass, fx_pass, fx_total, init_cu, mean, median, sorted[0], sorted[99], mean_nolog, min_logs, max_logs, records.join(",\n  ")
    );
    std::fs::write(out_path, json).unwrap();
    if corpus_pass != 105 { std::process::exit(1); }
}
