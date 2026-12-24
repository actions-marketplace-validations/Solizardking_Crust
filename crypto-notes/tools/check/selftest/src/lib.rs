/// Reads one byte too far if asked to.
pub fn last(beyond: bool) -> u8 {
    let bytes = vec![0u8; 4];
    unsafe { bytes.as_ptr().add(3 + beyond as usize).read_volatile() }
}

#[test]
fn inside() {
    last(false);
}

#[test]
fn beyond() {
    last(true);
}
