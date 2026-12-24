fn main() { println!("cargo:rustc-link-arg-bins=-Wl,--export-dynamic-symbol=ct_mark,--export-dynamic-symbol=ct_public") } // for the adapters
