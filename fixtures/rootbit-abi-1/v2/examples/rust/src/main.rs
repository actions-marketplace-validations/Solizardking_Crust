fn main() {
    if let Err(err) = rootbit_abi_1_v2_example::check_vectors() {
        eprintln!("{err}");
        std::process::exit(1);
    }
    println!("rootbit-abi-1 v2 vault vectors match");
}
