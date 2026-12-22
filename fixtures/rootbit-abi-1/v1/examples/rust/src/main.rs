fn main() {
    if let Err(err) = rootbit_abi_1_v1_example::check_vectors() {
        eprintln!("{err}");
        std::process::exit(1);
    }
    println!("rootbit-abi-1 v1 vault vectors match");
}
