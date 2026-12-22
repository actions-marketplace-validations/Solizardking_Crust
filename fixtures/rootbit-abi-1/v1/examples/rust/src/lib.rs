//! Compare the generated `vault` client to `expected-vectors.json`.

use std::path::{Path, PathBuf};

use serde_json::Value;
use vault_client::{decode_custom_error, vault_instruction, VaultArgs};

pub fn fixture_dir() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../..")
        .canonicalize()
        .expect("fixtures/rootbit-abi-1/v1")
}

pub fn repo_root() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../../../../..")
        .canonicalize()
        .expect("Crust repository root")
}

fn read_json(path: &Path) -> Result<Value, String> {
    let text =
        std::fs::read_to_string(path).map_err(|err| format!("read {}: {err}", path.display()))?;
    serde_json::from_str(&text).map_err(|err| format!("parse {}: {err}", path.display()))
}

fn bytes_of(value: &Value, what: &str) -> Result<Vec<u8>, String> {
    let items = value
        .as_array()
        .ok_or_else(|| format!("{what} is not a byte array"))?;
    let mut out = Vec::with_capacity(items.len());
    for item in items {
        let byte = item
            .as_u64()
            .ok_or_else(|| format!("{what} contains a non-byte"))?;
        if byte > 255 {
            return Err(format!("{what} contains {byte}"));
        }
        out.push(byte as u8);
    }
    Ok(out)
}

fn u64_of(value: &Value, what: &str) -> Result<u64, String> {
    if let Some(number) = value.as_u64() {
        return Ok(number);
    }
    if let Some(text) = value.as_str() {
        return text
            .parse::<u64>()
            .map_err(|err| format!("{what} is not a u64: {err}"));
    }
    Err(format!("{what} is not a u64"))
}

fn bytes32(value: &Value, what: &str) -> Result<[u8; 32], String> {
    let raw = bytes_of(value, what)?;
    raw.try_into()
        .map_err(|got: Vec<u8>| format!("{what} is {} bytes", got.len()))
}

fn hex_of(bytes: &[u8]) -> String {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let mut out = String::with_capacity(bytes.len() * 2);
    for byte in bytes {
        out.push(HEX[(byte >> 4) as usize] as char);
        out.push(HEX[(byte & 0xf) as usize] as char);
    }
    out
}

fn expect_hex(bytes: &[u8], value: &Value, what: &str) -> Result<(), String> {
    let hex = value
        .as_str()
        .ok_or_else(|| format!("{what} hex is missing"))?;
    let rendered = hex_of(bytes);
    if hex != rendered {
        return Err(format!("{what} hex does not match its byte array"));
    }
    Ok(())
}

fn same_error_row(got: &Value, expected: &Value) -> bool {
    got.get("code") == expected.get("code")
        && got.get("name") == expected.get("name")
        && got.get("msg") == expected.get("msg")
}

pub fn check_vectors() -> Result<(), String> {
    let root = fixture_dir();
    let vectors = read_json(&root.join("expected-vectors.json"))?;
    let idl = read_json(&root.join("idl.anchor.json"))?;
    let manifest = read_json(&root.join("clients/abi.json"))?;

    if vectors["program"] != "vault" || vectors["instructionCount"] != 1 {
        return Err("fixture program must be the single vault instruction".into());
    }
    if vectors["nativeWire"]["instructionDiscriminator"] != false {
        return Err("native wire records an instruction discriminator".into());
    }
    let instructions = vectors["instructions"]
        .as_array()
        .ok_or("instructions is not an array")?;
    if instructions.len() != 1 || instructions[0]["name"] != "vault" {
        return Err("expected exactly one vault instruction".into());
    }
    let spec = &instructions[0];
    let inputs = &spec["inputs"];
    let amount = u64_of(&inputs["amount"], "amount")?;
    let bump = inputs["bump"].as_u64().ok_or("bump is not a byte")?;
    if bump > 255 {
        return Err(format!("bump {bump} does not fit in u8"));
    }
    let owner = bytes32(&inputs["owner"]["bytes"], "owner")?;
    expect_hex(&owner, &inputs["owner"]["hex"], "owner")?;

    let program_id = bytes32(&vectors["programId"]["bytes"], "program id")?;
    expect_hex(&program_id, &vectors["programId"]["hex"], "program id")?;
    if vectors["programId"]["address"] != vectors["programId"]["hex"] {
        return Err("program id address string is not the hex encoding".into());
    }

    let accounts = spec["accounts"]
        .as_array()
        .ok_or("accounts is not an array")?;
    if accounts.len() != 4 {
        return Err(format!("expected 4 accounts, found {}", accounts.len()));
    }
    let mut keys = Vec::with_capacity(4);
    let mut pairs = Vec::with_capacity(4);
    let names = ["authority", "delegate", "vault", "mint"];
    for (index, account) in accounts.iter().enumerate() {
        if account["name"] != names[index] {
            return Err(format!("account {index} name is {}", account["name"]));
        }
        if account["index"] != index {
            return Err(format!(
                "account {index} index field is {}",
                account["index"]
            ));
        }
        let key = bytes32(&account["bytes"], "account pubkey")?;
        expect_hex(&key, &account["hex"], "account pubkey")?;
        if account["address"] != account["hex"] {
            return Err(format!(
                "account {index} address string is not the hex encoding"
            ));
        }
        let signer = account["is_signer"]
            .as_bool()
            .ok_or("is_signer is not a bool")?;
        let writable = account["is_writable"]
            .as_bool()
            .ok_or("is_writable is not a bool")?;
        pairs.push((signer, writable));
        keys.push(key);
    }
    if pairs.as_slice() != [(true, true), (true, false), (false, true), (false, false)] {
        return Err(format!("account flag pairs are {pairs:?}"));
    }

    let built = vault_instruction(
        program_id,
        keys[0],
        keys[1],
        keys[2],
        keys[3],
        &VaultArgs {
            amount,
            bump: bump as u8,
            owner,
        },
    )
    .map_err(|err| format!("vault_instruction failed: {err:?}"))?;

    if built.program_id != program_id {
        return Err("program id was not copied onto the instruction".into());
    }
    let wire = bytes_of(&spec["wire"]["bytes"], "wire")?;
    expect_hex(&wire, &spec["wire"]["hex"], "wire")?;
    if spec["wire"]["length"] != wire.len() {
        return Err("wire length field does not match the byte array".into());
    }
    if built.data != wire {
        return Err(format!(
            "instruction bytes {} != {}",
            hex_of(&built.data),
            hex_of(&wire)
        ));
    }
    let disc = bytes_of(&spec["wire"]["discriminator"]["bytes"], "discriminator")?;
    expect_hex(
        &disc,
        &spec["wire"]["discriminator"]["hex"],
        "discriminator",
    )?;
    if spec["wire"]["discriminator"]["onWire"] != false
        || spec["wire"]["discriminator"]["preimage"] != "global:vault"
    {
        return Err("discriminator mapping metadata is wrong".into());
    }
    if built.data.len() >= disc.len() && built.data[..disc.len()] == disc[..] {
        return Err("native instruction bytes start with the Anchor discriminator".into());
    }
    let idl_disc = bytes_of(
        &idl["instructions"][0]["discriminator"],
        "idl discriminator",
    )?;
    if idl_disc != disc {
        return Err("Anchor IDL discriminator does not match the vector".into());
    }
    if idl["rootbit"]["instructionDiscriminator"] != false {
        return Err("Anchor IDL marks the native discriminator as present".into());
    }

    let args = spec["wire"]["args"]
        .as_array()
        .ok_or("wire args is not an array")?;
    let mut covered = vec![false; built.data.len()];
    for arg in args {
        let offset = arg["offset"].as_u64().ok_or("arg offset")? as usize;
        let length = arg["length"].as_u64().ok_or("arg length")? as usize;
        let end = offset + length;
        if end > built.data.len() {
            return Err(format!("{} exceeds the instruction", arg["name"]));
        }
        let slice = &built.data[offset..end];
        let expected = bytes_of(&arg["bytes"], "arg")?;
        expect_hex(&expected, &arg["hex"], "arg")?;
        if slice != expected.as_slice() {
            return Err(format!("{} bytes do not match the client", arg["name"]));
        }
        for slot in &mut covered[offset..end] {
            *slot = true;
        }
    }
    if covered.iter().any(|slot| !*slot) {
        return Err("packed args do not cover every instruction byte".into());
    }

    if built.accounts.len() != accounts.len() {
        return Err("account meta count".into());
    }
    for (index, meta) in built.accounts.iter().enumerate() {
        if meta.pubkey != keys[index] {
            return Err(format!("account {index} pubkey mismatch"));
        }
        if meta.is_signer != pairs[index].0 || meta.is_writable != pairs[index].1 {
            return Err(format!(
                "account {index} flags signer={} writable={}",
                meta.is_signer, meta.is_writable
            ));
        }
    }

    let errors = vectors["errors"]
        .as_array()
        .ok_or("errors is not an array")?;
    if errors.len() < 3 {
        return Err("expected at least 3 custom errors".into());
    }
    for row in errors {
        let code = row["code"].as_u64().ok_or("error code")? as u32;
        let name = row["name"].as_str().ok_or("error name")?;
        match decode_custom_error(code) {
            Some(got) if got == name => {}
            other => {
                return Err(format!(
                    "error {code} decoded as {other:?}, expected {name}"
                ));
            }
        }
    }
    if decode_custom_error(0).is_some() || decode_custom_error(6000).is_some() {
        return Err("error decoder applied an Anchor 6000 offset or a zero code".into());
    }
    for (label, table) in [("idl", &idl["errors"]), ("manifest", &manifest["errors"])] {
        let rows = table
            .as_array()
            .ok_or_else(|| format!("{label} errors are missing"))?;
        if rows.len() != errors.len()
            || rows
                .iter()
                .zip(errors)
                .any(|(got, expected)| !same_error_row(got, expected))
        {
            return Err(format!(
                "{label} error table does not match expected-vectors.json"
            ));
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    #[test]
    fn vault_vectors_match() {
        super::check_vectors().unwrap_or_else(|err| panic!("{err}"));
    }
}
