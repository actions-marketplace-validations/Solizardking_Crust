pub struct Secret(pub [u8; 8]);

impl Drop for Secret {
    fn drop(&mut self) {
        self.0.fill(0);
        core::hint::black_box(&mut self.0);
    }
}

pub fn sum(data: &[u8]) -> Option<u32> {
    if data.len() > 8 {
        return None;
    }
    let mut total = 0;
    for &byte in data {
        match byte {
            b if b != 0 => total += u32::from(b),
            _ => {}
        }
    }
    Some(core::hint::black_box(total) & 0xfff)
}

pub fn join(a: &[u8], b: &[u8]) -> Vec<u8> {
    [a, b].concat()
}

/// # Safety
/// None needed.
#[cfg(all(unix, not(kani)))]
pub unsafe fn twice(a: u8) -> u8 {
    a + a
}

#[cfg(test)]
mod tests {
    #[test]
    fn sums() {
        assert_eq!((super::sum(&[255; 8]), super::sum(&[1]), super::sum(&[0; 9])), (Some(2040), Some(1), None));
        assert_eq!(super::join(&[1], &[2]), [1, 2]);
    }
}
