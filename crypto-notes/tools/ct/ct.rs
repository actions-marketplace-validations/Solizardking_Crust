//! ct.h for adapters written in Rust: `#[path = "../../tools/ct/ct.rs"] mod ct;` in a staticlib that exports `ct_open`.
#![allow(dead_code)]
use core::ffi::{c_char, c_int, c_uint, c_void, CStr};

pub type Prepare = unsafe extern "C" fn(op: &Op, work: *mut u8, secret: *mut u8, inputs: *const u8);
pub type Run = unsafe extern "C" fn(op: &Op, out: *mut u8, work: *const u8) -> c_int;

#[repr(C)]
pub struct Op {
    set: *const c_char,
    name: *const c_char,
    inputs: *const c_char,
    pub out_len: usize,
    flags: c_uint,
    pub work_len: usize,
    prepare: Option<Prepare>,
    run: Run,
    pub arg: *const c_void,
    pub len: usize,
}

#[repr(C)]
pub struct Lib {
    abi: c_uint,
    name: *const c_char,
    n_ops: usize,
    ops: *const Op,
}

// SAFETY: the pointers lead to constants.
unsafe impl Sync for Op {}
unsafe impl Sync for Lib {}

impl Op {
    pub const fn new(set: &'static CStr, name: &'static CStr, inputs: &'static CStr, out_len: usize, run: Run) -> Op {
        let (set, name, inputs) = (set.as_ptr(), name.as_ptr(), inputs.as_ptr());
        Op { set, name, inputs, out_len, flags: 0, work_len: 0, prepare: None, run, arg: core::ptr::null(), len: 0 }
    }
    pub const fn prepared(self, work_len: usize, prepare: Prepare) -> Op {
        Op { work_len, prepare: Some(prepare), ..self }
    }
    pub const fn varies(self) -> Op {
        Op { flags: 1, ..self }
    }
    pub const fn len(self, len: usize) -> Op {
        Op { len, ..self }
    }
}

impl Lib {
    pub const fn new(name: &'static CStr, ops: &'static [Op]) -> Lib {
        Lib { abi: 2, name: name.as_ptr(), n_ops: ops.len(), ops: ops.as_ptr() }
    }
}

unsafe extern "C" {
    pub fn ct_mark();
    pub fn ct_public(p: *mut u8, n: usize);
}
