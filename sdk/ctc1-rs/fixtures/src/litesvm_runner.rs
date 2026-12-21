use ctc1_client::{
    classify_transfer, decode_cell, decode_instruction_error, inspect_balances, transfer_account_metas,
    InstructionFailure, ProgramError, TransferAccounts,
};
use litesvm::LiteSVM;
use solana_account::Account;
use solana_address::Address;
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

pub fn run(elf: &[u8]) -> Result<SuiteReport, String> {
    let mut cases = Vec::new();
    let mut passed = true;
    for (index, case) in all_cases().into_iter().enumerate() {
        let result = run_case(elf, index, &case)?;
        if !result.passed {
            passed = false;
        }
        cases.push(result);
    }
    Ok(SuiteReport {
        runner: "litesvm".into(),
        passed,
        cases,
    })
}

fn run_case(elf: &[u8], index: usize, case: &FixtureCase) -> Result<CaseResult, String> {
    let mut svm = LiteSVM::new();
    let program_id = fixture_program_id();
    svm.add_program(program_id, elf)
        .map_err(|err| format!("add_program: {err}"))?;

    let source = fixture_keypair(index, "source");
    let destination = fixture_keypair(index, "destination");
    let payer = fixture_keypair(index, "payer");
    svm.airdrop(&payer.pubkey(), 1_000_000_000)
        .map_err(|err| format!("airdrop: {err:?}"))?;

    let dest_address = if case.alias_accounts {
        source.pubkey()
    } else {
        destination.pubkey()
    };
    let (source_data, dest_data) = encode_case_cells(case, source.pubkey(), destination.pubkey());
    let lamports = svm.minimum_balance_for_rent_exemption(96) + 1;
    let owner = if case.wrong_owner {
        Address::new_from_array([0u8; 32])
    } else {
        program_id
    };
    svm.set_account(
        source.pubkey(),
        Account {
            lamports,
            data: source_data.to_vec(),
            owner,
            executable: false,
            rent_epoch: 0,
        },
    )
    .map_err(|err| format!("set source: {err}"))?;
    if !case.alias_accounts {
        svm.set_account(
            destination.pubkey(),
            Account {
                lamports,
                data: dest_data.to_vec(),
                owner: program_id,
                executable: false,
                rent_epoch: 0,
            },
        )
        .map_err(|err| format!("set destination: {err}"))?;
    }

    let before_source = svm
        .get_account(&source.pubkey())
        .ok_or("missing source after setup")?;
    let before_dest = if case.alias_accounts {
        before_source.clone()
    } else {
        svm.get_account(&destination.pubkey())
            .ok_or("missing destination after setup")?
    };
    let before = inspect_balances(&before_source.data, &before_dest.data)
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

    let mut signers: Vec<&Keypair> = vec![&payer];
    if case.source_signs {
        signers.push(&source);
    }
    let tx = Transaction::new(
        &signers,
        Message::new(&[ix], Some(&payer.pubkey())),
        svm.latest_blockhash(),
    );

    let classified = classify_transfer(
        &TransferAccounts {
            program_id,
            source: source.pubkey(),
            destination: dest_address,
            source_owner: owner,
            destination_owner: if case.alias_accounts { owner } else { program_id },
            source_signer: case.source_signs,
            source_writable: true,
            destination_writable: case.destination_writable,
            source_data: &before_source.data,
            destination_data: &before_dest.data,
            instruction: &raw,
        },
        None,
    );

    let send = svm.send_transaction(tx);
    let after_source = svm
        .get_account(&source.pubkey())
        .ok_or("missing source after send")?;
    let after_dest = if case.alias_accounts {
        after_source.clone()
    } else {
        svm.get_account(&destination.pubkey())
            .ok_or("missing destination after send")?
    };
    let after = inspect_balances(&after_source.data, &after_dest.data).ok();

    match case.kind {
        CaseKind::Success => {
            let accepted = send.is_ok();
            let expected_source = case.source_balance - case.amount;
            let expected_dest = case.destination_balance + case.amount;
            let expected_nonce = case.source_nonce + 1;
            let after_ok = after
                .map(|view| {
                    view.source_balance == expected_source
                        && view.destination_balance == expected_dest
                        && view.source_nonce == expected_nonce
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
                    Some(format!("success mismatch: {send:?}"))
                },
            })
        }
        CaseKind::Rejection => {
            let (accepted, decoded) = match &send {
                Ok(_) => (true, None),
                Err(failed) => {
                    let decoded = decode_instruction_error(&format!("{}", failed.err));
                    (false, Some(decoded))
                }
            };
            let balances_unchanged = after_source.data == before_source.data
                && after_dest.data == before_dest.data
                && after
                    .map(|view| {
                        view.source_balance == before.source_balance
                            && view.destination_balance == before.destination_balance
                            && view.source_nonce == before.source_nonce
                    })
                    .unwrap_or(false);
            let decoded_ok = matches!(
                decoded,
                Some(InstructionFailure::Program(ProgramError::Rejected))
            );
            let reason_ok = classified == case.expected_reason;
            let passed = !accepted && decoded_ok && balances_unchanged && reason_ok;
            let _ = decode_cell(&after_source.data);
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
                        "rejection mismatch accepted={accepted} decoded={decoded:?} classified={classified:?} expected={:?} unchanged={balances_unchanged} send={send:?}",
                        case.expected_reason
                    ))
                },
            })
        }
    }
}
