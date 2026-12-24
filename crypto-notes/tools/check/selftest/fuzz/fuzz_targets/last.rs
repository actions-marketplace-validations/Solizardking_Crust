#![no_main]
libfuzzer_sys::fuzz_target!(|data: &[u8]| {
    read::last(data.starts_with(b"bug!") && option_env!("PLANT").is_some());
});
