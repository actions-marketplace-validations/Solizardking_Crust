// CA-06 error/edge differential harness: checks Rust panic semantics for the
// lowered div_ceil (division by zero) and extreme boundary inputs. The Crust
// interpreter traps (CrustTrap) on division by zero; here we record whether
// Rust panics, in a separate thread with catch_unwind so the program survives.
use std::panic;

fn div_ceil(lhs: usize, rhs: usize) -> usize {
    if lhs % rhs == 0 {
        lhs / rhs
    } else {
        (lhs / rhs) + 1
    }
}

fn main() {
    let cases: Vec<(usize, usize)> = vec![
        (0, 0), (5, 0), (0, 1), (usize::MAX, 0), (usize::MAX, 2), (usize::MAX, 3),
        (usize::MAX / 2, 2), (1, usize::MAX),
    ];
    for (a, b) in cases {
        let r = panic::catch_unwind(|| div_ceil(a, b));
        match r {
            Ok(v) => println!("div_ceil {} {} ok {}", a, b, v),
            Err(_) => println!("div_ceil {} {} panic", a, b),
        }
    }
}
