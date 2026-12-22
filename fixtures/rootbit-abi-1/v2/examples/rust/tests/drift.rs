//! Regenerate the v2 artifacts and compare them to the committed files.

use std::fs;
use std::path::Path;
use std::process::Command;

use rootbit_abi_1_v2_example::{fixture_dir, repo_root};

const CLIENT_FILES: &[&str] = &[
    "abi.json",
    "README.md",
    "rust/Cargo.toml",
    "rust/src/lib.rs",
    "rust/src/cpi.rs",
    "cpi/Cargo.toml",
    "cpi/src/lib.rs",
    "ts/client.ts",
    "ts/client.test.ts",
];

fn crust(repo: &Path, args: &[String]) -> Result<std::process::Output, String> {
    let output = Command::new("python3")
        .current_dir(repo)
        .arg("-m")
        .arg("crustcli")
        .args(args)
        .output()
        .map_err(|err| format!("spawn python3: {err}"))?;
    if !output.status.success() {
        return Err(format!(
            "crustcli {} failed\n{}{}",
            args.join(" "),
            String::from_utf8_lossy(&output.stderr),
            String::from_utf8_lossy(&output.stdout)
        ));
    }
    Ok(output)
}

fn same_bytes(got: &[u8], expected: &[u8], what: &str) -> Result<(), String> {
    if got != expected {
        return Err(format!(
            "{what} drifted ({} bytes vs {} bytes)",
            got.len(),
            expected.len()
        ));
    }
    Ok(())
}

fn read(path: &Path) -> Result<Vec<u8>, String> {
    fs::read(path).map_err(|err| format!("read {}: {err}", path.display()))
}

#[test]
fn regenerated_idl_and_clients_match_committed_files() {
    let repo = repo_root();
    let fixture = fixture_dir();
    let manifest = fixture.join("manifest.rootbit-abi-1.json");
    let scratch = std::env::temp_dir().join(format!(
        "rootbit-abi-1-v2-{}-{}",
        std::process::id(),
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .expect("clock")
            .as_nanos()
    ));
    fs::create_dir_all(&scratch).expect("scratch");

    let result = (|| {
        let imported = crust(
            &repo,
            &[
                "idl-import".into(),
                manifest.display().to_string(),
                "--json".into(),
            ],
        )?;
        same_bytes(
            &imported.stdout,
            &read(&fixture.join("clients/abi.json"))?,
            "idl-import --json",
        )?;

        let imported_path = scratch.join("abi.json");
        fs::write(&imported_path, &imported.stdout).map_err(|err| err.to_string())?;
        for (format, file) in [("anchor", "idl.anchor.json"), ("codama", "idl.codama.json")] {
            let from_manifest = crust(
                &repo,
                &[
                    "idl-export".into(),
                    manifest.display().to_string(),
                    "--format".into(),
                    format.into(),
                ],
            )?;
            let from_import = crust(
                &repo,
                &[
                    "idl-export".into(),
                    imported_path.display().to_string(),
                    "--format".into(),
                    format.into(),
                ],
            )?;
            let committed = read(&fixture.join(file))?;
            same_bytes(&from_manifest.stdout, &committed, file)?;
            same_bytes(&from_import.stdout, &committed, file)?;
        }

        for (label, source) in [
            ("manifest", manifest.clone()),
            ("imported", imported_path.clone()),
        ] {
            let out = scratch.join(label);
            crust(
                &repo,
                &[
                    "client-gen".into(),
                    source.display().to_string(),
                    "--out-dir".into(),
                    out.display().to_string(),
                ],
            )?;
            for rel in CLIENT_FILES {
                same_bytes(
                    &read(&out.join(rel))?,
                    &read(&fixture.join("clients").join(rel))?,
                    &format!("{label} {rel}"),
                )?;
            }
        }
        Ok(())
    })();

    let _ = fs::remove_dir_all(&scratch);
    result.unwrap_or_else(|err: String| panic!("{err}"));
}

fn run(cmd: &str, args: &[&str], cwd: &Path) -> Result<(), String> {
    let output = Command::new(cmd)
        .current_dir(cwd)
        .args(args)
        .env_remove("CARGO_TARGET_DIR")
        .output()
        .map_err(|err| format!("spawn {cmd}: {err}"))?;
    if !output.status.success() {
        return Err(format!(
            "{cmd} {} failed\n{}{}",
            args.join(" "),
            String::from_utf8_lossy(&output.stderr),
            String::from_utf8_lossy(&output.stdout)
        ));
    }
    Ok(())
}

#[test]
fn generated_clients_and_typescript_example_pass() {
    let repo = repo_root();
    run(
        "cargo",
        &[
            "test",
            "--manifest-path",
            "fixtures/rootbit-abi-1/v2/clients/rust/Cargo.toml",
        ],
        &repo,
    )
    .unwrap_or_else(|err| panic!("{err}"));
    run(
        "cargo",
        &[
            "check",
            "--manifest-path",
            "fixtures/rootbit-abi-1/v2/clients/cpi/Cargo.toml",
        ],
        &repo,
    )
    .unwrap_or_else(|err| panic!("{err}"));
    let ts = [
        "fixtures/rootbit-abi-1/v2/clients/ts/client.test.ts",
        "fixtures/rootbit-abi-1/v2/examples/ts/check.ts",
    ];
    for path in ts {
        run("node", &["--experimental-strip-types", path], &repo)
            .unwrap_or_else(|err| panic!("{err}"));
    }
}
