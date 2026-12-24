//! An adapter for Rust, with the classes of classes.py: reduction of 64 values below 2q.
#[path = "../ct.rs"]
mod ct;
use ct::{Lib, Op};
use std::hint::black_box;

const Q: u16 = 3329;

unsafe fn each(out: *mut u8, work: *const u8, f: impl Fn(u16) -> u16) -> i32 {
    for i in 0..64 {
        unsafe { *out.cast::<u16>().add(i) = f(*work.cast::<u16>().add(i)) };
    }
    0
}
unsafe extern "C" fn reduce(_: &Op, out: *mut u8, work: *const u8) -> i32 {
    unsafe { each(out, work, |x| x.wrapping_sub(Q).wrapping_add(Q & black_box((x.wrapping_sub(Q) as i16 >> 15) as u16))) }
}
unsafe extern "C" fn leak_reduce(_: &Op, out: *mut u8, work: *const u8) -> i32 {
    unsafe { each(out, work, |x| if x >= Q { black_box(x - Q) } else { x }) }
}

static OPS: [Op; 2] = [Op::new(c"rust", c"reduce", c"Poly:128", 128, reduce), Op::new(c"rust", c"leak_reduce", c"Poly:128", 128, leak_reduce)];
static LIB: Lib = Lib::new(c"example", &OPS);

#[unsafe(no_mangle)]
pub extern "C" fn ct_open(_: *const u8) -> &'static Lib {
    &LIB
}
