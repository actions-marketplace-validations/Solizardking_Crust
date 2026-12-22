//! Runs Metaplex's agent registry instructions on the host and prints the accounts they leave.
//!
//! registry OWNER DELEGATE AGENT STRANGER AGENT_DATA   (hex)
//!
//! `register_executive_v1`, `delegate_execution_v1` and `revoke_execution_v1` run unmodified from
//! mpl-agent-tools at the commit in Cargo.toml, on accounts in the loader's own memory layout. This
//! file stands in for two parts of the runtime: the rent sysvar, and the System Program's transfer,
//! allocate and assign. The agent's identity account is written directly.
use mpl_agent_tools_program::processor::process_instruction;
use serde_json::{json, Value};
use solana_program::account_info::AccountInfo;
use solana_program::entrypoint::{deserialize, ProgramResult, MAX_PERMITTED_DATA_INCREASE};
use solana_program::instruction::Instruction;
use solana_program::program_error::ProgramError;
use solana_program::program_stubs::{set_syscall_stubs, SyscallStubs};
use solana_program::pubkey::Pubkey;
use solana_program::rent::Rent;
use solana_system_interface::instruction::SystemInstruction;

struct Host;

impl SyscallStubs for Host {
    fn sol_log(&self, _message: &str) {}

    fn sol_get_rent_sysvar(&self, to: *mut u8) -> u64 {
        unsafe { *(to as *mut Rent) = Rent::default() };
        0
    }

    /// The three System Program instructions the registry uses. A program address may sign only
    /// with seeds that derive it.
    fn sol_invoke_signed(&self, ix: &Instruction, infos: &[AccountInfo], seeds: &[&[&[u8]]]) -> ProgramResult {
        assert_eq!(ix.program_id, solana_system_interface::program::ID);
        let derived: Vec<Pubkey> = seeds.iter().map(|s| Pubkey::create_program_address(s, &mpl_agent_tools_program::ID).expect("seeds")).collect();
        let account = |i: usize| infos.iter().find(|a| *a.key == ix.accounts[i].pubkey).ok_or(ProgramError::NotEnoughAccountKeys);
        for meta in ix.accounts.iter().filter(|m| m.is_signer) {
            let info = infos.iter().find(|a| *a.key == meta.pubkey).ok_or(ProgramError::NotEnoughAccountKeys)?;
            if !info.is_signer && !derived.contains(info.key) {
                return Err(ProgramError::MissingRequiredSignature);
            }
        }
        match bincode::deserialize::<SystemInstruction>(&ix.data) {
            Ok(SystemInstruction::Transfer { lamports }) => {
                let (from, to) = (account(0)?, account(1)?);
                **from.try_borrow_mut_lamports()? -= lamports;
                **to.try_borrow_mut_lamports()? += lamports;
            }
            Ok(SystemInstruction::Allocate { space }) => account(0)?.resize(space as usize)?,
            Ok(SystemInstruction::Assign { owner }) => account(0)?.assign(&owner),
            other => panic!("unexpected system instruction {other:?}"),
        }
        Ok(())
    }
}

#[derive(Clone)]
struct Account {
    key: Pubkey,
    owner: Pubkey,
    lamports: u64,
    data: Vec<u8>,
}

fn align(n: usize) -> usize {
    (n + 7) & !7
}

/// Lays accounts out as the loader does, runs the registry, and reads them back on success.
fn run(accounts: &mut [&mut Account], signers: &[Pubkey], data: &[u8]) -> Result<(), u32> {
    let size: usize = 8 + accounts.iter().map(|a| 96 + align(a.data.len()) + MAX_PERMITTED_DATA_INCREASE).sum::<usize>() + 48 + data.len();
    let mut words = vec![0u64; size / 8 + 1];
    let input = unsafe { std::slice::from_raw_parts_mut(words.as_mut_ptr() as *mut u8, size) };
    input[..8].copy_from_slice(&(accounts.len() as u64).to_le_bytes());
    let (mut at, mut starts) = (8, vec![]);
    for a in accounts.iter() {
        starts.push(at);
        input[at] = 255;
        input[at + 1] = signers.contains(&a.key) as u8;
        input[at + 2] = 1;
        input[at + 8..at + 40].copy_from_slice(a.key.as_ref());
        input[at + 40..at + 72].copy_from_slice(a.owner.as_ref());
        input[at + 72..at + 80].copy_from_slice(&a.lamports.to_le_bytes());
        input[at + 80..at + 88].copy_from_slice(&(a.data.len() as u64).to_le_bytes());
        input[at + 88..at + 88 + a.data.len()].copy_from_slice(&a.data);
        at += 96 + align(a.data.len()) + MAX_PERMITTED_DATA_INCREASE;
    }
    input[at..at + 8].copy_from_slice(&(data.len() as u64).to_le_bytes());
    input[at + 8..at + 8 + data.len()].copy_from_slice(data);
    input[at + 8 + data.len()..at + 40 + data.len()].copy_from_slice(mpl_agent_tools_program::ID.as_ref());
    let pointer = input.as_mut_ptr();
    let (program, infos, args) = unsafe { deserialize(pointer) };
    // The arguments are read as an 8-byte aligned struct on some paths, so pass an aligned copy.
    let mut aligned = [0u64; 1];
    let copy = unsafe { std::slice::from_raw_parts_mut(aligned.as_mut_ptr() as *mut u8, 8) };
    copy[..args.len()].copy_from_slice(args);
    let infos: &'static [AccountInfo<'static>] = Box::leak(infos.into_boxed_slice());
    process_instruction(program, infos, copy).map_err(|e| match e {
        ProgramError::Custom(code) => code,
        other => panic!("unexpected error {other:?}"),
    })?;
    let input = unsafe { std::slice::from_raw_parts(pointer, size) };
    let word = |i: usize| u64::from_le_bytes(input[i..i + 8].try_into().unwrap());
    for (a, at) in accounts.iter_mut().zip(starts) {
        a.owner = Pubkey::new_from_array(input[at + 40..at + 72].try_into().unwrap());
        a.lamports = word(at + 72);
        a.data = input[at + 88..at + 88 + word(at + 80) as usize].to_vec();
    }
    std::mem::forget(words);
    Ok(())
}

fn bytes(text: &str) -> Vec<u8> {
    (0..text.len()).step_by(2).map(|i| u8::from_str_radix(&text[i..i + 2], 16).expect("hex")).collect()
}

fn hex(raw: &[u8]) -> String {
    raw.iter().map(|b| format!("{b:02x}")).collect()
}

fn main() {
    set_syscall_stubs(Box::new(Host));
    let args: Vec<String> = std::env::args().skip(1).collect();
    let key = |i: usize| Pubkey::new_from_array(bytes(&args[i]).try_into().expect("32 bytes"));
    let (owner, delegate, agent, stranger) = (key(0), key(1), key(2), key(3));
    let system = solana_system_interface::program::ID;
    let tools = mpl_agent_tools_program::ID;
    let wallet = |key| Account { key, owner: system, lamports: 1_000_000_000, data: vec![] };
    let empty = |key| Account { key, owner: system, lamports: 0, data: vec![] };
    let (profile_key, _) = Pubkey::find_program_address(&[b"executive_profile", delegate.as_ref()], &tools);
    let (record_key, _) = Pubkey::find_program_address(&[b"execution_delegate_record", profile_key.as_ref(), agent.as_ref()], &tools);
    let identity_program: Pubkey = mpl_agent_identity_id();
    let (identity_key, bump) = Pubkey::find_program_address(&[b"agent_identity", agent.as_ref()], &identity_program);

    let mut asset = Account { key: agent, owner: core_id(), lamports: 1_000_000, data: bytes(&args[4]) };
    let mut identity = Account { key: identity_key, owner: identity_program, lamports: 1_000_000, data: [vec![1, bump], vec![0; 38]].concat() };
    let (mut profile, mut record) = (empty(profile_key), empty(record_key));
    let (mut owner_wallet, mut delegate_wallet, mut stranger_wallet) = (wallet(owner), wallet(delegate), wallet(stranger));
    let mut system_program = Account { key: system, owner: Pubkey::default(), lamports: 1, data: vec![] };
    // An account given as the program itself means "not provided".
    let mut none = Account { key: tools, owner: Pubkey::default(), lamports: 1, data: vec![] };
    let mut steps: Vec<Value> = vec![];
    let mut note = |name: &str, result: Result<(), u32>, record: &Account| {
        steps.push(json!({
            "step": name, "accepted": result.is_ok(), "error": result.err(),
            "record": {"program": hex(record.owner.as_ref()), "lamports": record.lamports, "data": hex(&record.data)},
        }));
    };
    let r = run(&mut [&mut profile, &mut delegate_wallet, &mut none, &mut system_program], &[delegate], &[0; 8]);
    note("delegate registers a profile", r, &record);
    let mut arguments = [0; 8];
    arguments[0] = 1;
    let r = run(&mut [&mut profile, &mut asset, &mut identity, &mut record, &mut stranger_wallet, &mut none, &mut system_program], &[stranger], &arguments);
    note("a stranger tries to grant", r, &record);
    let r = run(&mut [&mut profile, &mut asset, &mut identity, &mut record, &mut owner_wallet, &mut none, &mut system_program], &[owner], &arguments);
    note("owner grants", r, &record);
    arguments[0] = 2;
    let mut destination = wallet(Pubkey::new_from_array([7; 32]));
    let r = run(&mut [&mut record, &mut asset, &mut destination, &mut stranger_wallet, &mut none, &mut system_program], &[stranger], &arguments);
    note("a stranger tries to revoke", r, &record);
    let r = run(&mut [&mut record, &mut asset, &mut destination, &mut owner_wallet, &mut none, &mut system_program], &[owner], &arguments);
    note("owner revokes", r, &record);
    println!("{}", json!({"record_address": hex(record_key.as_ref()), "profile_address": hex(profile_key.as_ref()), "steps": steps}));
}

fn core_id() -> Pubkey {
    "CoREENxT6tW1HoK8ypY1SxRMZTcVPm7R94rH4PZNhX7d".parse().expect("address")
}

fn mpl_agent_identity_id() -> Pubkey {
    IDENTITY.parse().expect("address")
}
const IDENTITY: &str = "1DREGFgysWYxLnRnKQnwrxnJQeSMk2HmGaC6whw2B2p";
