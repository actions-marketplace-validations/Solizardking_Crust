// SVMN-B03 independent Rust runner: checked_add/checked_sub per type.
// Usage: runner <corpus.csv> <canonical-out.csv>
// Canonical out: type,op,a,b,result  (result = value or "overflow")
// Exits 1 if any row disagrees with expected.
use std::env;
use std::fs;
use std::process::exit;

fn checked(ty: &str, op: &str, a: &str, b: &str) -> String {
    macro_rules! go {
        ($t:ty) => {{
            let (x, y): ($t, $t) = (a.parse().unwrap(), b.parse().unwrap());
            let r = if op == "add" { x.checked_add(y) } else { x.checked_sub(y) };
            match r { Some(v) => v.to_string(), None => "overflow".to_string() }
        }};
    }
    match ty {
        "u8" => go!(u8),
        "u64" => go!(u64),
        "i64" => go!(i64),
        "u128" => go!(u128),
        _ => panic!("unknown type {ty}"),
    }
}

fn main() {
    let args: Vec<String> = env::args().collect();
    let corpus = fs::read_to_string(&args[1]).unwrap();
    let mut out = String::from("type,op,a,b,result\n");
    let (mut rows, mut bad) = (0u64, 0u64);
    for line in corpus.lines().skip(1) {
        if line.is_empty() { continue; }
        let f: Vec<&str> = line.split(',').collect();
        let result = checked(f[0], f[1], f[2], f[3]);
        if result != f[4] { bad += 1; }
        out.push_str(&format!("{},{},{},{},{}\n", f[0], f[1], f[2], f[3], result));
        rows += 1;
    }
    fs::write(&args[2], out).unwrap();
    println!("{{\"rows\":{rows},\"mismatches\":{bad},\"os\":\"{}\",\"arch\":\"{}\"}}",
             env::consts::OS, env::consts::ARCH);
    if bad > 0 { exit(1); }
}
