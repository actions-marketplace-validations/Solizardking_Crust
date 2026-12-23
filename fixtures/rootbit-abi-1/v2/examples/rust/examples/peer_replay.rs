//! Encode a peer's input-only cases with the generated Rust client.
//!
//!     cargo run --locked --example peer_replay -- peer-inputs.json > receipt.json
//!
//! Prints a receipt in the shape Rootbit's PEER-REPLAY.md asks for. Bytes,
//! accounts, flags and error names all come from the generated client.

use serde_json::{json, Map, Value};
use vault_client::{decode_custom_error, vault_instruction, VaultArgs};

fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

fn key(value: &Value) -> [u8; 32] {
    let text = value.as_str().expect("hex string");
    assert_eq!(text.len(), 64, "key length");
    let bytes: Vec<u8> = (0..32)
        .map(|i| u8::from_str_radix(&text[2 * i..2 * i + 2], 16).expect("hex digit"))
        .collect();
    bytes.try_into().unwrap()
}

fn main() {
    let path = std::env::args().nth(1).expect("usage: peer_replay peer-inputs.json");
    let input: Value = serde_json::from_slice(&std::fs::read(path).unwrap()).unwrap();
    let manifest: Value = serde_json::from_str(include_str!("../../../manifest.rootbit-abi-1.json")).unwrap();
    assert_eq!(input["profile"], manifest["format"], "profile");

    let names: Vec<&Value> = input["accounts"].as_array().unwrap().iter().map(|a| &a["name"]).collect();
    assert_eq!(names, ["authority", "delegate", "vault", "mint"], "account order");
    let keys: Vec<[u8; 32]> = input["accounts"].as_array().unwrap().iter().map(|a| key(&a["key"])).collect();

    let cases: Vec<Value> = input["cases"].as_array().unwrap().iter().map(|args| {
        let built = vault_instruction([0; 32], keys[0], keys[1], keys[2], keys[3], &VaultArgs {
            amount: args["amount"].as_str().unwrap().parse().unwrap(),
            bump: args["bump"].as_u64().unwrap().try_into().unwrap(),
            owner: key(&args["owner"]),
        }).expect("encode");
        assert_eq!(built.accounts.len(), names.len());
        let metas: Vec<Value> = names.iter().zip(&built.accounts)
            .map(|(name, m)| json!([name, hex(&m.pubkey), m.is_signer, m.is_writable])).collect();
        json!({ "args": args, "wire": hex(&built.data), "metas": metas })
    }).collect();

    // Ask the client for each code's name; the manifest supplies the codes.
    let errors: Map<String, Value> = manifest["errors"].as_object().unwrap().values().map(|code| {
        let name = decode_custom_error(code.as_u64().unwrap().try_into().unwrap()).expect("known code");
        (name.to_string(), code.clone())
    }).collect();

    let receipt = json!({ "profile": input["profile"], "manifest": input["manifest"], "errors": errors, "cases": cases });
    println!("{}", serde_json::to_string_pretty(&receipt).unwrap());
}
