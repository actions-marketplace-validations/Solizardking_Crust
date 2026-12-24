//! steptaint ADAPTER[:ARG] SET OP TABLE        (x86-64 Linux; see README.md)
//! Executes one operation of a ct.h adapter instruction by instruction and follows its secret inputs.
mod table;
use iced_x86::{Decoder, DecoderOptions, EncodingKind, FlowControl, Instruction, InstructionInfoFactory, Mnemonic as M, OpAccess as A, OpKind, Register as R};
use std::collections::{BTreeMap, HashMap, HashSet};
use std::ffi::{c_char, c_int, c_void, CStr, CString};
use std::ops::Range;
use table::{Class, Rule, COUNT, DOUBLES, MOVE, MXCSR, SAME, SLOW};

const FLAG_BIT: [u32; 7] = [11, 7, 6, 4, 0, 2, 10]; // the decoder's OF, SF, ZF, AF, CF, PF, DF in rflags
const PLAIN: &str = "plain load";
const LOADED: &str = "loaded word";
const STACK: usize = 8 << 20;

/// Taint is a set of bytes (bit i: byte i); of mask registers a set of bits.
#[derive(Default)]
struct State {
    gpr: [u64; 16], vec: [u64; 32], mask: [u64; 8], flags: u32,
    mem: Vec<u8>, base: u64, // from base on: input, output, heap, stack; 1 tainted, 2 written, 4 counted as left in a freed block
    writer: Vec<u64>, // the instruction that wrote each word of mem last
    far: HashMap<u64, Box<[u8; 4096]>>, // all other memory, by page
    result: Range<usize>, heap: Range<usize>, stack: Range<usize>, brk: usize, free: HashMap<u64, Vec<u64>>, freed: usize, // the parts of mem that the call may fill; the end of the heap in use, free blocks by size, tainted bytes in them
    read: std::cell::RefCell<Vec<usize>>, wrote: bool, again: std::cell::Cell<usize>, // input bytes: the step that read them; read twice or after a result
    g: [u64; 17], k: [u64; 8], rip: u64, fs: u64, copy: u64, // values before the instruction; the place of its copy
    rules: Vec<Rule>, offset: [usize; 8], found: BTreeMap<(&'static str, u64, u64), u64>, seen: HashMap<u64, (Instruction, u64)>,
    trace: Vec<u64>, run: usize, steps: usize, code: u64, mxcsr: usize, on_secrets: HashSet<u64>, tried: usize, kinds: HashSet<iced_x86::Code>,
    mark: [(usize, u64); 23], counted: HashSet<usize>, entry: (u64, u64), // registers and flags: step and place of the load they come from; the function and its rsp
    home: Range<u64>, site: u64, alone: bool, // the adapter's object; its last instruction, which reports in other objects name; no run to compare
    hooks: HashMap<u64, &'static str>, // functions that are not stepped
    released: Vec<u8>, at: usize, opened: usize, // what ct_public got in the first run; the place in it; tainted bytes among it
    path: u64, // a hash of the places, addresses and masks of a run, secret or not
    loose: bool, parted: bool, // a report explains that this run may leave the path of the first; the run is no longer compared
}
fn ones(n: usize) -> u64 { if n >= 64 { !0 } else { (1 << n) - 1 } }
fn spread(t: u64, group: usize) -> u64 { if group == 1 { return t } (0..64).step_by(group).map(|i| if t >> i & ones(group) != 0 { ones(group) << i } else { 0 }).fold(0, |a, b| a | b) }
fn shrink(t: u64, group: usize) -> u64 { (0..64 / group).map(|i| ((t >> (i * group) & ones(group) != 0) as u64) << i).fold(0, |a, b| a | b) }
fn widen(bits: u64, group: usize) -> u64 { (0..64 / group).map(|i| (bits >> i & 1) * (ones(group) << (i * group))).fold(0, |a, b| a | b) }
/// The bits of a word whose bytes are among the low eight of t.
fn bytes(t: u64) -> u64 { (((t & 255).wrapping_mul(0x0101010101010101) & 0x8040201008040201) + 0x7f7f7f7f7f7f7f7f >> 7 & 0x0101010101010101) * 255 }
/// Word j of vector register r in an XSAVE area: the component and the place in it.
fn slot(r: usize, j: usize) -> (usize, usize) {
    if r >= 16 { (7, 64 * (r - 16) + 8 * j) } else { match j { 0..2 => (1, 16 * r + 8 * j), 2..4 => (2, 16 * r + 8 * j - 16), _ => (6, 32 * r + 8 * j - 32) } }
}
fn reads(a: A) -> bool { matches!(a, A::Read | A::CondRead | A::ReadWrite | A::ReadCondWrite | A::CondWrite) } // a skipped write keeps the old value
fn writes(a: A) -> bool { matches!(a, A::Write | A::CondWrite | A::ReadWrite | A::ReadCondWrite) }
fn high(r: R) -> u32 { matches!(r, R::AH | R::BH | R::CH | R::DH) as u32 }

impl State {
    fn report(&mut self, what: &'static str, yes: bool) {
        if yes { *self.found.entry((what, self.rip, if self.home.contains(&self.rip) { 0 } else { self.site })).or_default() += 1; self.loose |= matches!(what, "branch" | "target" | "address" | "mask") }
    }
    fn taint(&self, at: u64) -> u8 {
        *self.mem.get(at.wrapping_sub(self.base) as usize).or_else(|| self.far.get(&(at >> 12)).map(|p| &p[at as usize & 4095])).unwrap_or(&0) & 1
    }
    fn load(&self, at: u64, n: usize) -> u64 {
        for j in (0..n).map(|j| at.wrapping_sub(self.base) as usize + j).take_while(|&j| j < self.result.start) {
            let last = std::mem::replace(&mut self.read.borrow_mut()[j], self.steps + 1);
            self.again.set(self.again.get() + (last != self.steps + 1 && (last != 0 || self.wrote)) as usize);
        }
        (0..n as u64).map(|i| (self.taint(at + i) as u64) << i).fold(0, |a, b| a | b)
    }
    fn mark_byte(&mut self, at: u64, t: u8) {
        let j = at.wrapping_sub(self.base) as usize;
        if let Some(p) = self.mem.get_mut(j) { *p = 2 | t; self.writer[j / 8] = if self.home.contains(&self.rip) { self.rip } else { self.site } }
        else if t != 0 || self.far.contains_key(&(at >> 12)) { self.far.entry(at >> 12).or_insert_with(|| Box::new([0; 4096]))[at as usize & 4095] = t }
    }
    fn store(&mut self, at: u64, n: usize, t: u64) {
        for i in 0..n as u64 {
            let j = (at + i).wrapping_sub(self.base) as usize;
            self.wrote |= self.result.contains(&j);
            self.mark_byte(at + i, (t >> i & 1) as u8);
            self.report("stored", t >> i & 1 != 0 && !self.stack.contains(&j) && !self.heap.contains(&j) && !self.result.contains(&j));
        }
    }
    fn reg(&self, r: R) -> u64 {
        if r.is_gpr() { self.gpr[r.full_register().number()] >> high(r) & ones(r.size()) }
        else if r.is_vector_register() { self.vec[r.number()] & ones(r.size()) }
        else if r.is_k() { shrink(self.mask[r.number()], 8) }
        else { assert!(r == R::None || r.is_ip() || r.is_segment_register(), "register {r:?} at {:x}", self.rip); 0 }
    }
    fn set(&mut self, r: R, t: u64, legacy: bool) {
        let t = t & ones(r.size());
        if r.is_gpr() {
            let p = &mut self.gpr[r.full_register().number()];
            *p = if r.size() >= 4 { t } else { *p & !(ones(r.size()) << high(r)) | t << high(r) };
        } else if r.is_vector_register() { self.vec[r.number()] = t | if legacy { self.vec[r.number()] & !ones(16) } else { 0 } }
        else if r.is_k() { self.mask[r.number()] = widen(t, 8) }
        else { panic!("register {r:?} at {:x}", self.rip) }
    }
    fn value(&self, r: R) -> Option<u64> {
        if r.is_gpr() { Some(self.g[r.full_register().number()]) } else if r == R::FS { Some(self.fs) }
        else if r.is_segment_register() && r != R::GS { Some(0) } else { None }
    }
    /// Byte b of a vector register.
    fn byte(&self, r: R, b: usize) -> u8 {
        let (x, (part, at)) = (unsafe { &(*&raw const CPU).x }, slot(r.number(), b / 8));
        if x[512] >> part & 1 != 0 { x[self.offset[part] + at + b % 8] } else { 0 }
    }
    fn address(&self, i: &Instruction, op: u32) -> u64 { i.virtual_address(op, 0, |r, _, _| self.value(r)).expect("address") }
    fn size(i: &Instruction, op: u32) -> usize {
        match i.op_kind(op) { OpKind::Register => i.op_register(op).size(), OpKind::Memory => i.memory_size().size(), _ => 0 }
    }
    fn get(&self, i: &Instruction, op: u32) -> u64 {
        match i.op_kind(op) {
            OpKind::Register => self.reg(i.op_register(op)),
            OpKind::Memory if self.reg(i.memory_base()) | self.reg(i.memory_index()) != 0 => ones(Self::size(i, op)),
            OpKind::Memory => self.load(self.address(i, op), Self::size(i, op)),
            _ => 0,
        }
    }
    /// Writes the first operand under the instruction's mask; kept is what unselected elements hold afterwards.
    fn put(&mut self, i: &Instruction, new: u64, element: usize, kept: Option<u64>) {
        let (n, k) = (Self::size(i, 0), i.op_mask());
        let lost = i.op0_kind() == OpKind::Memory && self.reg(i.memory_base()) | self.reg(i.memory_index()) != 0; // what lies at a secret place is secret
        let new = if lost { !0 } else { new };
        let mut t = new;
        if k != R::None {
            let (secret, value) = (self.mask[k.number()], self.k[k.number()]);
            let kept = kept.unwrap_or(if i.zeroing_masking() { 0 } else { self.get(i, 0) });
            t = if element == 0 { new | kept | if secret != 0 { !0 } else { 0 } }
                else { new & widen(value, element) | kept & !widen(value, element) | widen(secret, element) };
            if i.op0_kind() == OpKind::Memory && element != 0 { // only what may be written counts as written
                let at = self.address(i, 0);
                for b in (0..n).filter(|b| widen(value | secret, element) >> b & 1 != 0) { self.store(at + b as u64, 1, t >> b) }
                return;
            }
        }
        if i.op0_kind() == OpKind::Memory { self.store(self.address(i, 0), n, t) } else { self.set(i.op0_register(), t, i.encoding() == EncodingKind::Legacy) }
    }

    fn step(&mut self, i: &Instruction, mxcsr: u32, factory: &mut InstructionInfoFactory) -> bool {
        let m = if i.mnemonic() == M::Movsd && i.is_string_instruction() { M::Movsq } else { i.mnemonic() }; // the string move; its size comes from the decoder
        let (rule, count, rsp) = (self.rules[m as usize], i.op_count(), self.g[4]);
        let memory = (0..count).any(|o| i.op_kind(o) == OpKind::Memory) && m != M::Lea && m != M::Nop;
        let bit_string = matches!(m, M::Bt | M::Bts | M::Btr | M::Btc) && memory && i.op1_kind() == OpKind::Register;
        let odd = (0..count).any(|o| i.op_kind(o) == OpKind::Register && i.op_register(o).is_mm()) || m == M::Fstp && memory || i.has_repne_prefix() && i.is_string_instruction()
            || i.is_string_instruction() && (i.op0_kind() != OpKind::MemoryESRDI || i.has_segment_prefix()) || i.is_jmp_far_indirect() || i.is_call_far_indirect()
            || matches!(m, M::Push | M::Pop) && i.stack_pointer_increment().abs() != 8 || m == M::Pop && memory || i.code() == iced_x86::Code::Leavew;
        if rule.class == Class::Unknown || bit_string || odd { self.report("unknown instruction", true); return false }
        let mut bare = *i; // without its mask, so that the old value of the destination is no input
        if !i.is_vsib() { bare.set_op_mask(R::None); bare.set_zeroing_masking(false) }
        let info = factory.info(&bare);
        let mut address = if memory { self.reg(i.memory_base()) | self.reg(i.memory_index()) } else { 0 };
        for u in info.used_memory() { address |= self.reg(u.base()) | self.reg(u.index()) }
        if i.is_string_instruction() { address |= (self.flags as u64 & 64) | if i.has_rep_prefix() { self.gpr[1] } else { 0 } }
        self.report("address", address != 0);
        let choice = memory && count == 2 && i.condition_code() as usize != 0; // cmov from memory
        let mask = if choice { holds(i.condition_code() as usize, self.g[16]) as u64 }
            else if i.op_mask() != R::None && (memory || rule.flags & SLOW != 0) { self.k[i.op_mask().number()] } else { 0 };
        let places = info.used_memory().iter().map(|u| u.virtual_address(0, |r, _, _| self.value(r)).unwrap_or(0));
        self.path = places.chain([self.rip, mask, if i.has_rep_prefix() { self.g[1] } else { 0 }]).fold(self.path, |h, v| (h ^ v).wrapping_mul(0x9e3779b97f4a7c15).rotate_left(29));
        let used = ones(64 / rule.element.max(1)); // no more bits of a mask than a register has elements
        let masked = i.op_mask() != R::None && self.mask[i.op_mask().number()] & used != 0;
        let maskmov = matches!(m, M::Vpmaskmovd | M::Vpmaskmovq | M::Vmaskmovpd | M::Vmaskmovps);
        self.report("cmov load", choice && self.flags & i.rflags_read() != 0);
        self.report("mask", maskmov && self.get(i, 1) != 0 || masked && memory);
        let plain = memory && i.memory_index() == R::None && !i.memory_base().is_ip() && i.op1_kind() == OpKind::Memory && i.op0_register().is_gpr()
            && (m == M::Mov && Self::size(i, 0) >= 4 || m == M::Movzx && Self::size(i, 1) == 1);
        self.report(PLAIN, plain && self.get(i, 1) != 0);

        // The sources: all that the decoder lists, less a register that cancels against itself.
        let (a, b) = if count >= 3 { (1, 2) } else { (0, 1) };
        let same = rule.flags & SAME != 0 && i.op_kind(a) == OpKind::Register && i.op_kind(b) == OpKind::Register && i.op_register(a) == i.op_register(b);
        let mut any = self.flags & i.rflags_read() != 0 || address != 0
            || matches!(m, M::Insertq | M::Extrq) && self.get(i, 0) != 0 // part of the destination stays
            || maskmov && i.op0_kind() == OpKind::Memory && self.get(i, 0) != 0; // what such a store skips stays; the decoder calls it written
        if matches!(rule.class, Class::Lanes | Class::Nothing) || rule.flags & SLOW != 0 {
            for u in info.used_registers() { any |= reads(u.access()) && !same && !u.register().is_st() && self.reg(u.register()) != 0 }
            for u in info.used_memory().iter().filter(|u| reads(u.access()) && u.vsib_size() == 0) {
                any |= self.load(u.virtual_address(0, |r, _, _| self.value(r)).expect("address"), u.memory_size().size()) != 0
            }
        }
        if any || masked || match (rule.class, m) { // for the list of forms that meet secrets
            (Class::Copy, _) => self.get(i, 1) != 0, (Class::Bits, _) => (1..count).any(|o| self.get(i, o) != 0 || i.op_register(o).is_k() && self.mask[i.op_register(o).number()] != 0),
            (_, M::Push) => self.get(i, 0) != 0, (_, M::Pop) => self.load(rsp, 8) != 0, (_, M::Xchg) => self.get(i, 0) | self.get(i, 1) != 0,
            (_, M::Stosb | M::Stosd | M::Stosq) => self.gpr[0] != 0, (_, M::Movsb | M::Movsq) => self.g[1] != 0, _ => false,
        } { self.on_secrets.insert(self.rip); }
        match i.flow_control() {
            FlowControl::ConditionalBranch => self.report("branch", any),
            FlowControl::IndirectBranch | FlowControl::IndirectCall => self.report("target", self.get(i, 0) != 0),
            FlowControl::Return => self.report("target", self.load(rsp, 8) != 0),
            _ => (),
        }
        self.report("variable time", rule.flags & SLOW != 0 && (any || masked) || matches!(m, M::Pdep | M::Pext) && self.get(i, 2) != 0);
        self.report("MXCSR", rule.flags & MXCSR != 0 && (any || masked) && mxcsr != 0x1fbf || matches!(m, M::Ldmxcsr | M::Vldmxcsr) && self.get(i, 0) != 0);

        let by_register = rule.flags & COUNT != 0 && Self::size(i, count - 1) != 0;
        let control = match m { // the operand that says where the bytes of a move go
            _ if i.op_kind(count.max(1) - 1) == OpKind::Immediate8 => None,
            M::Vpblendvb | M::Vblendvpd | M::Vblendvps => Some(3),
            M::Vpand | M::Vpandn | M::Vpor => Some(if self.get(i, 1) == 0 { 1 } else { 2 }), // a public operand picks bits of the other
            M::Pshufb => Some(1), M::Vpshufb | M::Vpermilps | M::Vpermilpd => Some(2),
            M::Vpermi2b | M::Vpermi2w | M::Vpermi2d | M::Vpermi2q | M::Vpermi2pd => Some(0),
            M::Vpermb | M::Vpermw | M::Vpermd | M::Vpermq | M::Vpermps | M::Vpermpd | M::Vpmultishiftqb
                | M::Vpermt2b | M::Vpermt2w | M::Vpermt2d | M::Vpermt2q | M::Vpermt2pd => Some(1),
            _ => None };
        let to_mask = count > 0 && i.op0_kind() == OpKind::Register && i.op0_register().is_k();
        let from_mask = count > 1 && i.op1_kind() == OpKind::Register && i.op1_register().is_k();
        match rule.class {
            Class::Copy if to_mask => self.mask[i.op0_register().number()] = ones(8 * rule.element)
                & if from_mask { self.mask[i.op1_register().number()] } else { widen(self.get(i, 1), 8) },
            Class::Copy => self.put(i, self.get(i, 1) & ones(rule.group), rule.element, None),
            Class::Bits => {
                let (w, t) = (ones(8 * rule.element), self.mask[i.op1_register().number()]);
                self.mask[i.op0_register().number()] = w & match m {
                    _ if same => 0,
                    M::Kshiftlb | M::Kshiftlw | M::Kshiftld | M::Kshiftlq => t.checked_shl(i.immediate8() as u32).unwrap_or(0),
                    M::Kshiftrb | M::Kshiftrw | M::Kshiftrd | M::Kshiftrq => (t & w).checked_shr(i.immediate8() as u32).unwrap_or(0),
                    _ => t | if count == 3 { self.mask[i.op2_register().number()] } else { 0 },
                }
            }
            Class::Lanes if rule.flags & MOVE != 0 && !same && any && !masked && address == 0 && control.map_or(0, |o| self.get(i, o)) == 0 => unsafe { self.moved(i) },
            Class::Lanes if rule.group < 64 => {
                let n = Self::size(i, to_mask as u32);
                let table = if matches!(m, M::Vpternlogd | M::Vpternlogq) { i.immediate8() } else { 0x96 }; // 0x96 needs all three
                let blend = matches!(m, M::Vpblendmb | M::Vpblendmw | M::Vpblendmd | M::Vpblendmq | M::Vblendmpd | M::Vblendmps);
                let mut t = if from_mask { widen(self.mask[i.op1_register().number()], rule.element) } else { 0 };
                for o in (0..count).filter(|&o| reads(info.op_access(o)) && !same && !from_mask && !(blend && o == 1)) {
                    let ignored = match o { 0 => table >> 4 == table & 15, 1 => table >> 2 & 0x33 == table & 0x33, 2 => table >> 1 & 0x55 == table & 0x55, _ => false };
                    let s = if ignored { 0 } else { self.get(i, o) };
                    t |= if Self::size(i, o) == n && !(by_register && o == count - 1) { spread(s, rule.group) } else if s != 0 { !0 } else { 0 };
                }
                if to_mask { // a mask here clears bits
                    let k = i.op_mask();
                    let (secret, value) = if k == R::None { (0, !0) } else { (self.mask[k.number()], self.k[k.number()]) };
                    self.mask[i.op0_register().number()] = (shrink(t, rule.element) & value | secret) & ones(n / rule.element);
                } else { self.put(i, t, rule.element, if blend { Some(if i.zeroing_masking() { 0 } else { self.get(i, 1) }) } else { None }) }
            }
            Class::Lanes if m == M::Vpmaskmovq && self.get(i, 1) == 0 => { // a public mask: word by word
                let store = i.op0_kind() == OpKind::Memory;
                let at = self.address(i, if store { 0 } else { 2 });
                let words: Vec<usize> = (0..Self::size(i, 1) / 8).filter(|j| self.byte(i.op1_register(), 8 * j + 7) >= 128).collect();
                if store { let t = self.get(i, 2); for j in words { self.store(at + 8 * j as u64, 8, t >> (8 * j)) } }
                else { let t = words.iter().fold(0, |t, &j| t | self.load(at + 8 * j as u64, 8) << (8 * j)); self.set(i.op0_register(), t, false) }
            }
            Class::Lanes if matches!(m, M::Bsf | M::Bsr) && i.op1_kind() == OpKind::Register && self.get(i, 1) == 0 => { // the old value stays only if the source is zero
                any = false;
                if self.g[i.op1_register().full_register().number()] & bytes(ones(Self::size(i, 1))) != 0 { self.put(i, 0, 0, None) }
            }
            Class::Lanes if i.condition_code() as usize != 0 && count == 2 && self.flags & i.rflags_read() == 0 && address == 0 => // cmov under public flags
                self.put(i, self.get(i, holds(i.condition_code() as usize, self.g[16]) as u32), 0, None),
            Class::Lanes if piece(m).is_some() => { // one element goes out of a register, or into it
                let (n, last) = (piece(m).unwrap(), count - 2);
                let at = i.immediate8() as usize * n % 16;
                if Self::size(i, 0) == 16 { self.put(i, self.get(i, last - 1) & !(ones(n) << at) | (self.get(i, last) & ones(n)) << at, 0, None) }
                else { self.put(i, self.get(i, last) >> at & ones(n), 0, None) }
            }
            Class::Lanes => {
                let t = if any { !0 } else { 0 };
                let first = count > 0 && writes(info.op_access(0));
                let rest: Vec<R> = info.used_registers().iter().filter(|u| writes(u.access())).map(|u| u.register())
                    .filter(|r| !(first && r.full_register() == i.op0_register().full_register())).collect();
                assert!(info.used_memory().iter().filter(|u| writes(u.access())).count() == (first && i.op0_kind() == OpKind::Memory) as usize);
                if first { self.put(i, t, rule.element, None) }
                for r in rest { self.set(r, t, false) }
                if any && matches!(m, M::Bsf | M::Bsr | M::Cmpxchg) && Self::size(i, 0) == 4 { // a write that is skipped may keep the upper half
                    for u in info.used_registers().iter().filter(|u| writes(u.access())) { self.gpr[u.register().full_register().number()] |= 0xf0 }
                }
            }
            Class::Own => match m {
                M::Push => self.store(rsp - 8, 8, self.get(i, 0)),
                M::Call => self.store(rsp - 8, 8, 0),
                M::Pop | M::Leave => {
                    let t = self.load(if m == M::Pop { rsp } else { self.g[5] }, 8);
                    self.report(PLAIN, t != 0);
                    if m == M::Pop { self.set(i.op0_register(), t, false) } else { self.gpr[4] = self.gpr[5]; self.gpr[5] = t }
                }
                M::Cpuid | M::Xgetbv => { self.report("variable time", self.gpr[0] | self.gpr[1] != 0); self.gpr[0] = 0; self.gpr[2] = 0; if m == M::Cpuid { self.gpr[1] = 0; self.gpr[3] = 0 } }
                M::Xchg => { let (x, y) = (self.get(i, 0), self.get(i, 1)); self.put(i, y, 0, None); self.set(i.op1_register(), x, false) }
                M::Movsb | M::Movsq | M::Stosb | M::Stosd | M::Stosq => {
                    let n = i.memory_size().size();
                    assert!(self.g[16] & 0x400 == 0, "direction flag");
                    for j in (0..if i.has_rep_prefix() { self.g[1] } else { 1 }).map(|j| j * n as u64) {
                        self.store(self.g[7] + j, n, if matches!(m, M::Movsb | M::Movsq) { self.load(self.g[6] + j, n) } else { self.gpr[0] });
                    }
                }
                M::Vzeroupper | M::Vzeroall => for v in &mut self.vec[..16] { *v &= if m == M::Vzeroall { 0 } else { ones(16) } },
                M::Stmxcsr | M::Vstmxcsr => self.put(i, 0, 0, None), // its flags can't hold secrets unless MXCSR was reported
                _ if i.is_vsib() => { // gathers and scatters: element by element
                    let (n, step, scatter) = (i.memory_size().size(), if i.is_vsib64() { 8 } else { 4 }, i.op0_kind() == OpKind::Memory);
                    let (data, secret) = (self.get(i, scatter as u32), address != 0 || masked || count == 3 && self.get(i, 2) != 0);
                    let index = |r: R, j: usize, size: usize| if r.is_vector_register() { Some((0..size).fold(0, |v, b| v | (self.byte(r, j * size + b) as u64) << (8 * b))) } else { self.value(r) };
                    let chosen = |&j: &usize| if count == 3 { self.byte(i.op2_register(), j * n + n - 1) >= 128 } else { (self.k[i.op_mask().number()] | self.mask[i.op_mask().number()]) >> j & 1 != 0 };
                    let lanes = (Self::size(i, scatter as u32) / n).min(i.memory_index().size() / step);
                    let places: Vec<_> = (0..lanes).filter(chosen).map(|j| (j * n, i.virtual_address(!scatter as u32, j, index).expect("address"))).collect();
                    if scatter { for (b, at) in places { self.store(at, n, if secret { !0 } else { data >> b }) } }
                    else {
                        let t = places.iter().fold(data & ones(lanes * n), |t, &(b, at)| t & !(ones(n) << b) | self.load(at, n) << b);
                        self.set(i.op0_register(), if secret { !0 } else { t }, false)
                    }
                }
                _ => (),
            },
            _ => (),
        }
        let (set, vague) = (i.rflags_written() | i.rflags_undefined(), if by_register { !0 } else { i.rflags_undefined() });
        self.flags = self.flags & !(i.rflags_modified() & !vague) | if any { set } else { 0 };
        true
    }
}

fn holds(c: usize, f: u64) -> bool { // o no b ae e ne be a s ns p np l ge le g
    let less = f >> 7 ^ f >> 11;
    [f >> 11, f, f >> 6, f | f >> 6, f >> 7, f >> 2, less, less | f >> 6][(c - 1) / 2] & 1 == c as u64 & 1
}

/// The bytes that an insertion or extraction moves.
fn piece(m: M) -> Option<usize> {
    match m { M::Vpinsrb | M::Vpextrb => Some(1), M::Vpinsrw | M::Vpextrw => Some(2), M::Pinsrd | M::Pextrd | M::Vpinsrd | M::Vpextrd => Some(4),
        M::Pinsrq | M::Pextrq | M::Vpinsrq | M::Vpextrq => Some(8), _ => None }
}

/// The registers of the code under test while it rests: rax, rcx, .. r15, rflags; then an XSAVE area.
#[repr(C, align(64))]
struct Cpu { g: [u64; 17], host: u64, go: u64, pad: [u64; 5], x: [u8; 4096] }
static mut CPU: Cpu = Cpu { g: [0; 17], host: 0, go: 0, pad: [0; 5], x: [0; 4096] };
extern "C" { fn enter(code: u64); static leave: u8; static ct_public: u8; }
macro_rules! each { ($a:literal, $b:literal) => { concat!(".set n, 0\n.irp r, rax,rcx,rdx,rbx,rsp,rbp,rsi,rdi,r8,r9,r10,r11,r12,r13,r14,r15\nmov ", $a, ", ", $b, "\n.set n, n + 8\n.endr") } }
std::arch::global_asm!(".globl enter, leave, ct_mark, ct_public", "ct_mark: ret", "ct_public: ret", "enter: push rbx; push rbp; push r12; push r13; push r14; push r15",
    "mov [rip + {0} + 144], rdi; mov [rip + {0} + 136], rsp; mov eax, 0xe7; xor edx, edx; xrstor [rip + {0} + 192]; push [rip + {0} + 128]; popfq",
    each!("\\r", "[rip + {0} + n]"), "jmp [rip + {0} + 144]",
    "leave:", each!("[rip + {0} + n]", "\\r"), "mov rsp, [rip + {0} + 136]; pushfq; pop [rip + {0} + 128]; cld",
    "mov eax, 0xe7; xor edx, edx; xsave [rip + {0} + 192]; vzeroupper; pop r15; pop r14; pop r13; pop r12; pop rbp; pop rbx; ret", sym CPU);

impl State {
    /// Each instruction is copied once, followed by a jump back; an address relative to rip is adjusted.
    unsafe fn fetch(&mut self) -> (Instruction, u64) {
        if let Some(&known) = self.seen.get(&self.rip) { return known }
        let mut decoder = Decoder::with_ip(64, std::slice::from_raw_parts(self.rip as *const u8, 15), self.rip, DecoderOptions::NONE);
        let (i, at) = (decoder.decode(), self.code as *mut u8);
        at.copy_from(self.rip as *const u8, i.len());
        if i.is_ip_rel_memory_operand() {
            let to = i32::try_from(i.ip_rel_memory_address().wrapping_sub(self.code + i.len() as u64) as i64).expect("within 2 GiB");
            (at.add(decoder.get_constant_offsets(&i).displacement_offset()) as *mut i32).write_unaligned(to);
        }
        at.add(i.len()).copy_from([0xff, 0x25, 0, 0, 0, 0].as_ptr(), 6);
        (at.add(i.len() + 6) as *mut u64).write_unaligned(&raw const leave as u64);
        self.code += 32;
        self.kinds.insert(i.code());
        *self.seen.entry(self.rip).or_insert((i, at as u64))
    }
    /// Jumps, calls and returns are done here, all else by the processor.
    unsafe fn execute(&mut self, i: &Instruction, copy: u64) {
        let (g, f) = (&mut (*&raw mut CPU).g, self.g[16]);
        let target = || match i.op0_kind() {
            OpKind::Register => self.g[i.op0_register().number()],
            OpKind::Memory => *(self.address(i, 0) as *const u64),
            _ => i.near_branch_target(),
        };
        self.rip = match i.flow_control() {
            FlowControl::Next => { enter(copy); i.next_ip() }
            FlowControl::UnconditionalBranch | FlowControl::IndirectBranch => target(),
            FlowControl::Call | FlowControl::IndirectCall => { g[4] -= 8; let to = target(); *(g[4] as *mut u64) = i.next_ip(); to }
            FlowControl::Return => { assert!(i.op_count() == 0); g[4] += 8; *((g[4] - 8) as *const u64) }
            _ => {
                let taken = if i.mnemonic() == M::Jrcxz { g[1] == 0 } else { holds(i.condition_code() as usize, f) };
                if taken { i.near_branch_target() } else { i.next_ip() }
            }
        }
    }
    /// An instruction that moves bits to places that do not depend on secrets is executed twice, the second time with all tainted bytes inverted.
    /// The bytes of the result that differ are tainted.
    unsafe fn moved(&mut self, i: &Instruction) {
        let cpu = &mut *&raw mut CPU;
        let (g, x, wide) = (cpu.g, cpu.x, self.offset[7] != 0);
        let memory = (0..i.op_count()).find(|&o| i.op_kind(o) == OpKind::Memory).map(|o| (self.address(i, o) as *mut u8, Self::size(i, o), self.get(i, o)));
        let stores = i.op0_kind() == OpKind::Memory;
        let old: Vec<u8> = memory.map_or(vec![], |(p, n, _)| std::slice::from_raw_parts(p, n).to_vec());
        let place = |r: usize, b: usize| { let (part, at) = slot(r, b / 8); (wide || part < 3).then(|| (part, self.offset[part] + at + b % 8)) };
        let mut result = [[0u8; 64]; 2];
        for (invert, result) in result.iter_mut().enumerate() {
            for (part, size) in [(1, 256), (2, 256), (6, 512), (7, 1024)] { // parts in their initial state are written out
                if (wide || part < 3) && cpu.x[512] >> part & 1 == 0 { cpu.x[self.offset[part]..][..size].fill(0); cpu.x[512] |= 1 << part }
            }
            if invert == 1 {
                for r in 0..32 { for b in (0..64).filter(|b| self.vec[r] >> b & 1 != 0) { if let Some((_, at)) = place(r, b) { cpu.x[at] ^= 255 } } }
                for r in 0..16 { cpu.g[r] ^= bytes(self.gpr[r]) }
                if let Some((p, n, t)) = memory { for b in (0..n).filter(|b| t >> b & 1 != 0) { *p.add(b) ^= 255 } }
            }
            enter(self.copy);
            for b in 0..64 {
                result[b] = if stores { if b < old.len() { *memory.unwrap().0.add(b) } else { 0 } }
                    else { place(i.op0_register().number(), b).map_or(0, |(part, at)| if cpu.x[512] >> part & 1 != 0 { cpu.x[at] } else { 0 }) }
            }
            (cpu.g, cpu.x) = (g, x);
            if let Some((p, n, t)) = memory { if stores || t != 0 { p.copy_from(old.as_ptr(), n) } }
        }
        let t = (0..64).fold(0, |t, b| t | ((result[0][b] != result[1][b]) as u64) << b);
        if let (true, Some((p, n, _))) = (stores, memory) { self.store(p as u64, n, t) } else { self.vec[i.op0_register().number()] = t }
    }
    /// A block of the heap, with its size before it.
    unsafe fn allocate(&mut self, n: u64, align: u64) -> u64 {
        if let Some(at) = self.free.get_mut(&n).and_then(|v| v.pop_if(|at| *at % align == 0)) { return at }
        let at = (self.base + self.brk as u64 + 8).next_multiple_of(align.max(16));
        self.brk = (at + n - self.base) as usize;
        assert!(self.brk <= self.heap.end, "the heap is full (STEPTAINT_HEAP)");
        *((at - 8) as *mut u64) = n;
        at
    }
    /// Counts the secrets that lie in a part of mem and have not been counted.
    fn left(&mut self, what: &'static str, part: Range<usize>) -> usize {
        let all: Vec<usize> = part.filter(|&j| self.mem[j] & 5 == 1).collect();
        for &j in &all { self.mem[j] |= 4; *self.found.entry((what, self.writer[j / 8], 0)).or_default() += 1 }
        all.len()
    }
    unsafe fn release(&mut self, p: u64) {
        let j = p.wrapping_sub(self.base) as usize;
        if !self.heap.contains(&j) { return }
        let n = *((p - 8) as *const u64);
        if self.run == 0 || self.parted { self.freed += self.left("left on the heap", j..j + n as usize) }
        self.free.entry(n).or_default().push(p);
    }
    /// ct_public removes taint; later runs get the bytes of the first, so that public values stay the same.
    /// The allocator is replaced, so that all runs get the same addresses and what a freed block holds is counted.
    unsafe fn hook(&mut self, name: &str) {
        let g = &mut (*&raw mut CPU).g;
        let (a, b, c) = (g[7], g[6], g[2]);
        let args = match name { "malloc" | "free" => 1, "posix_memalign" => 3, _ => 2 };
        self.report("address", [7, 6, 2][..args].iter().any(|&r| self.gpr[r] != 0));
        g[0] = match name {
            "ct_public" => {
                for p in a..a + b {
                    if self.run == 0 { self.released.push(*(p as *const u8)); self.opened += self.taint(p) as usize }
                    else if let (false, Some(&v)) = (self.parted, self.released.get(self.at)) { if *(p as *const u8) != v { *(p as *mut u8) = v } }
                    self.at += 1;
                    if self.taint(p) != 0 { self.mark_byte(p, 0) }
                }
                0
            }
            "malloc" => self.allocate(a, 16),
            "calloc" => {
                let (n, to) = (a * b, self.allocate(a.checked_mul(b).unwrap(), 16));
                (to as *mut u8).write_bytes(0, n as usize);
                self.mem[(to - self.base) as usize..][..n as usize].fill(0);
                to
            }
            "aligned_alloc" | "memalign" => self.allocate(b, a),
            "posix_memalign" => { *(a as *mut u64) = self.allocate(c, b); self.store(a, 8, 0); 0 }
            "realloc" => {
                let ours = self.heap.contains(&(a.wrapping_sub(self.base) as usize));
                let (old, to) = (if ours { *((a - 8) as *const u64) } else { libc::malloc_usable_size(a as _) as u64 }, self.allocate(b, 16));
                for j in 0..old.min(b) { *((to + j) as *mut u8) = *((a + j) as *const u8); self.mark_byte(to + j, self.taint(a + j)) }
                self.release(a);
                to
            }
            _ => { self.release(a); 0 } // free
        };
        (self.gpr[0], self.mark[0]) = (0, (0, 0));
        self.report("target", self.load(g[4], 8) != 0);
        g[4] += 8;
        self.rip = *((g[4] - 8) as *const u64);
    }
    /// What is not tainted has to be the same in all runs.
    unsafe fn public(&mut self) -> u64 {
        let x = &(*&raw const CPU).x;
        let word = |part: usize, at: usize| if x[512] >> part & 1 != 0 { (x.as_ptr().add(self.offset[part] + at) as *const u64).read() } else { 0 };
        let mut hash = self.rip;
        let mut mix = |v: u64, t: u64| hash = (hash ^ v & !bytes(t)).wrapping_mul(0x9e3779b97f4a7c15).rotate_left(29);
        self.g = (*&raw const CPU).g;
        for r in 0..16 { mix(self.g[r], self.gpr[r]) }
        for r in 0..8 { self.k[r] = word(5, 8 * r); mix(self.k[r] & !self.mask[r], 0) }
        if self.alone { return 0 }
        for r in 0..32 { for j in 0..8 { let (part, at) = slot(r, j); mix(word(part, at), self.vec[r] >> (8 * j)) } }
        mix((0..7).map(|f| self.g[16] >> FLAG_BIT[f] & 1 & !(self.flags as u64 >> f)).fold(x[24] as u64 + 256 * x[25] as u64, |a, b| 2 * a + b), 0);
        hash
    }
    /// Tries the rule of one instruction against the processor: random values, random taint, and two executions
    /// that differ in the tainted values only.  False if they differ afterwards in something that counts as public.
    unsafe fn try_rule(&mut self, i: &Instruction, copy: u64, seed: &mut u64, factory: &mut InstructionInfoFactory) -> bool {
        let next = |s: &mut u64| { *s ^= *s << 13; *s ^= *s >> 7; *s ^= *s << 17; *s }; // Marsaglia's xorshift
        let (m, base, index, middle, cpu) = (i.mnemonic(), i.memory_base(), i.memory_index(), self.base + 256, &mut *&raw mut CPU);
        let memory = (0..i.op_count()).any(|o| i.op_kind(o) == OpKind::Memory) && m != M::Lea && !base.is_ip();
        let to = middle.wrapping_sub(i.memory_displacement64());
        let mut fixed = vec![(4, middle)]; // registers that make addresses
        if i.is_string_instruction() { fixed.extend([(7, middle), (6, middle + 64), (1, next(seed) % 4)]) }
        if m == M::Leave { fixed.push((5, middle)) }
        if memory && base != R::None { fixed.push((base.number(), to)); if index != R::None { fixed.push((index.number(), 0)) } }
        else if memory { fixed.push((index.number(), to / i.memory_index_scale() as u64)) }
        if i.flow_control() != FlowControl::Next || i.is_vsib() || self.rules[m as usize].flags & SLOW != 0 || matches!(m, M::Ldmxcsr | M::Vldmxcsr)
            || memory && (base == index || m == M::Push && base == R::RSP || i.memory_segment() == R::FS || base == R::None && index == R::None) || base.is_ip() && i.op0_kind() == OpKind::Memory
            || matches!(m, M::Cpuid | M::Xgetbv) { return true }
        let (start, wide, mut hash) = (next(seed), self.offset[7] != 0, [0; 2]);
        for h in &mut hash {
            let mut s = start;
            let mut taint = |n: u64| match next(&mut s) % 8 { 0..4 => 0, 4..6 => 1 << (next(&mut s) % n), 6 => next(&mut s), _ => !0 } & ones(n as usize);
            (self.gpr, self.vec, self.mask) = ([0; 16].map(|_| taint(8)), [0; 32].map(|_| taint(64)), [0; 8].map(|_| taint(64)));
            self.flags = taint(6) as u32;
            for j in 0..8 { let t = taint(64); self.store(self.base + 64 * j, 64, t) }
            let mut word = |t: u64| { let short = next(&mut s) & 7 == 0; (next(&mut s) >> if short { 60 } else { 0 }) & !t | next(seed) & t };
            for r in 0..16 { cpu.g[r] = word(bytes(self.gpr[r])) }
            for &(r, v) in &fixed { (cpu.g[r], self.gpr[r]) = (v, 0) }
            cpu.g[16] = 0x202 | word((0..6).map(|f| (self.flags as u64 >> f & 1) << FLAG_BIT[f]).sum()) & 0x8d5;
            (cpu.x[512], cpu.x[24], cpu.x[25]) = (if wide { 0xe6 } else { 6 }, 0xbf, 0x1f);
            let place = |(part, at): (usize, usize)| cpu.x.as_ptr().add(self.offset[part] + at) as *mut u64;
            for r in 0..32 { for j in 0..8 { if wide || slot(r, j).0 < 3 { *place(slot(r, j)) = word(bytes(self.vec[r] >> (8 * j))) } } }
            for r in 0..8 { if wide { *place((5, 8 * r)) = word(self.mask[r]) } }
            for j in 0..64 { *(self.base as *mut u64).add(j) = word(bytes(self.load(self.base + 8 * j as u64, 8))) }
            self.public();
            self.copy = copy;
            if !self.step(i, 0x1fbf, factory) { return true }
            enter(copy);
            *h = (0..64).fold(self.public(), |h, j| h.rotate_left(7) ^ *(self.base as *const u64).add(j) & !bytes(self.load(self.base + 8 * j as u64, 8)));
        }
        self.tried += 1;
        hash[0] == hash[1]
    }
    /// Whether a lane of this operand that the mask lets through holds a subnormal number, an infinity or a NaN.
    unsafe fn unusual(&self, i: &Instruction, op: u32) -> bool {
        let (x, k) = (&(*&raw const CPU).x, if i.op_mask() == R::None { !0 } else { self.k[i.op_mask().number()] });
        (0..Self::size(i, 0) / 8).filter(|j| k >> j & 1 != 0).any(|j| {
            let v = match i.op_kind(op) {
                OpKind::Register => { let (part, at) = slot(i.op_register(op).number(), j);
                    if x[512] >> part & 1 != 0 { (x.as_ptr().add(self.offset[part] + at) as *const u64).read() } else { 0 } }
                OpKind::Memory => (self.address(i, op) as *const u64).add(if i.is_broadcast() { 0 } else { j }).read_unaligned(),
                _ => 0,
            };
            v >> 52 & 0x7ff == 0x7ff || v >> 52 & 0x7ff == 0 && v << 12 != 0
        })
    }
    /// Counts the loads, secret or not, whose word reaches an address, a jump or a saved register of the caller through general registers and flags, with no lfence between.
    fn follow(&mut self, i: &Instruction, factory: &mut InstructionInfoFactory) {
        let (m, info, gpr) = (i.mnemonic(), factory.info(i), |r: R| r.is_gpr().then(|| r.full_register().number()));
        let flags = |set: u32| (0..7).filter(move |b| set >> b & 1 != 0).map(|b| 16 + b);
        if m == M::Lfence { self.mark = Default::default() }
        if self.rip == self.entry.0 { self.entry.1 = self.g[4] }
        let mut ends: Vec<usize> = info.used_memory().iter().flat_map(|u| [u.base(), u.index()]).filter_map(gpr).collect();
        if m != M::Lea && m != M::Nop { ends.extend([i.memory_base(), i.memory_index()].into_iter().filter_map(gpr)) }
        if i.has_rep_prefix() && i.is_string_instruction() || m == M::Jrcxz { ends.push(1) }
        match i.flow_control() {
            FlowControl::ConditionalBranch => ends.extend(flags(i.rflags_read())),
            FlowControl::IndirectBranch | FlowControl::IndirectCall => { ends.extend(gpr(i.op0_register())); self.report(LOADED, i.op0_kind() == OpKind::Memory) }
            FlowControl::Return if self.g[4] == self.entry.1 => ends.extend([3, 5, 12, 13, 14, 15]),
            _ => (),
        }
        for (step, at) in ends.into_iter().map(|r| self.mark[r]).collect::<Vec<_>>() { if at != 0 && self.counted.insert(step) { *self.found.entry((LOADED, at, 0)).or_default() += 1 } }
        let (a, b) = if i.op_count() >= 3 { (1, 2) } else { (0, 1) };
        let same = self.rules[m as usize].flags & SAME != 0 && i.op_kind(b) == OpKind::Register && i.op_register(a) == i.op_register(b);
        let from = if info.used_memory().iter().any(|u| reads(u.access())) && !i.is_string_instruction() && !i.op0_register().is_vector_register() { (self.steps, self.rip) } else {
            info.used_registers().iter().filter(|u| reads(u.access()) && !same || u.register().size() < 4).filter_map(|u| gpr(u.register())).chain(flags(i.rflags_read())).map(|r| self.mark[r]).max().unwrap_or_default() };
        let stack = i.stack_pointer_increment() != 0 && m != M::Leave; // these move rsp by a constant
        for r in info.used_registers().iter().filter(|u| writes(u.access())).filter_map(|u| gpr(u.register())) { if !(stack && r == 4) { self.mark[r] = from } }
        if m == M::Leave { self.mark[4] = Default::default() }
        let kept = self.rules[m as usize].flags & COUNT != 0 && Self::size(i, i.op_count() - 1) != 0; // a count of 0 in a register leaves the flags
        for f in flags(i.rflags_modified()) { self.mark[f] = if i.rflags_written() >> (f - 16) & 1 == 0 && !kept { Default::default() } else if kept { from.max(self.mark[f]) } else { from } }
    }

    /// Tries the rule of every instruction that ran, with memory operands at page; gives the places that met secrets.
    unsafe fn try_all(&mut self, page: u64) -> HashSet<u64> {
        let (kept, mut seed, mut factory) = (self.found.clone(), 0x9e3779b97f4a7c15, InstructionInfoFactory::new());
        let on_secrets = std::mem::take(&mut self.on_secrets);
        (self.base, self.alone) = (page, false);
        let trials = std::env::var("STEPTAINT_TRIALS").map_or(4, |n| n.parse().unwrap());
        let mut places: Vec<_> = self.seen.iter().map(|(&at, &known)| (at, known)).collect();
        places.sort_by_key(|p| p.0);
        let wrong: Vec<u64> = places.iter().filter(|(_, (i, copy))| !(0..trials).all(|_| self.try_rule(i, *copy, &mut seed, &mut factory))).map(|p| p.0).collect();
        self.found = kept;
        self.found.extend(wrong.iter().map(|&at| (("rule refuted by the processor", at, 0), 1)));
        on_secrets
    }
    /// Follows and executes one instruction; false if it is unknown.
    unsafe fn advance(&mut self, factory: &mut InstructionInfoFactory) -> bool {
        let cpu = &mut *&raw mut CPU;
        let (i, copy) = self.fetch();
        self.copy = copy;
        if self.home.contains(&self.rip) && i.mnemonic() != M::Endbr64 && !(i.is_jmp_near_indirect() && i.is_ip_rel_memory_operand()) { self.site = self.rip } // not the linker's stubs
        self.follow(&i, factory);
        if !self.step(&i, cpu.x[24] as u32 + 256 * cpu.x[25] as u32, factory) { return false }
        let last = self.rip;
        self.steps += 1;
        // double-precision floating point: operands and results are read, and the flags are cleared for this one instruction to see what it raises
        let (doubles, flags) = (self.rules[i.mnemonic() as usize].flags & DOUBLES != 0, cpu.x[24]);
        let odd = doubles && (i.mnemonic() as usize >= M::Vfmadd132pd as usize && i.mnemonic() as usize <= M::Vfnmsub231ss as usize && self.unusual(&i, 0)
            || (1..i.op_count()).any(|o| self.unusual(&i, o)));
        if doubles { cpu.x[24] &= 0xc0 }
        self.execute(&i, copy);
        if doubles {
            let raised = (*&raw const CPU).x[24];
            if odd || raised & 0x1f != 0 || self.unusual(&i, 0) { *self.found.entry(("unusual double", last, 0)).or_default() += 1 }
            (*&raw mut CPU).x[24] = flags | raised;
        }
        true
    }
    /// Calls f(a, b, c) from cleared registers; None if an instruction is unknown.
    unsafe fn call(&mut self, f: *const c_void, args: [u64; 3], stack: u64) -> Option<c_int> {
        let (cpu, mut factory, mut last) = (&mut *&raw mut CPU, InstructionInfoFactory::new(), f as u64);
        (cpu.g, cpu.x, self.gpr, self.vec, self.mask, self.flags, self.rip) = ([0; 17], [0; 4096], [0; 16], [0; 32], [0; 8], 0, f as u64);
        (self.mark, self.counted, self.entry.1) = Default::default();
        (cpu.g[7], cpu.g[6], cpu.g[2], cpu.g[4], cpu.g[16], cpu.x[24], cpu.x[25]) = (args[0], args[1], args[2], stack - 8, 0x202, self.mxcsr as u8, (self.mxcsr >> 8) as u8);
        while self.rip != 0 { // the return address
            let hash = self.public();
            if self.run == 0 { if !self.alone { self.trace.push(hash) } }
            else if !self.parted && self.trace.get(self.steps) != Some(&hash) {
                if !self.loose { self.found.insert(("taint lost", last, 0), 1); }
                self.parted = true;
            }
            last = self.rip;
            if let Some(&name) = self.hooks.get(&self.rip) { self.steps += 1; self.hook(name) }
            else if !self.advance(&mut factory) { return None }
        }
        self.rip = f as u64;
        Some((*&raw const CPU).g[0] as c_int)
    }
}

#[repr(C)]
struct Op { set: *const c_char, name: *const c_char, inputs: *const c_char, out_len: usize, flags: u32, work_len: usize,
    prepare: Option<extern "C" fn(*const Op, *mut u8, *mut u8, *const u8)>, run: extern "C" fn(*const Op, *mut u8, *const u8) -> c_int }
#[repr(C)]
struct Entry { op: Op, arg: *const c_void, len: usize }
#[repr(C)]
struct Lib { abi: u32, name: *const c_char, n_ops: usize, ops: *const Entry }

/// What run reads, and 1 for each of its bytes that is secret (prepare in load.h).
unsafe fn prepare(op: &Op, inputs: &[u8]) -> (Vec<u8>, Vec<u8>) {
    let Some(f) = op.prepare else {
        let each = |item: &str| vec![item.starts_with(char::is_uppercase) as u8; item.split([':', '=']).nth(1).unwrap().parse().unwrap_or(1)];
        return (inputs.to_vec(), CStr::from_ptr(op.inputs).to_str().unwrap().split(',').flat_map(each).collect());
    };
    let (mut room, mut secret) = (vec![0; op.work_len + 64], vec![0; op.work_len]);
    let at = room.as_ptr().align_offset(64);
    f(op, room.as_mut_ptr().add(at), secret.as_mut_ptr(), inputs.as_ptr());
    (room[at..][..op.work_len].to_vec(), secret)
}

fn main() { unsafe {
    let args: Vec<String> = std::env::args().collect();
    assert!(args.len() == 5, "usage: steptaint ADAPTER[:ARG] SET OP TABLE");
    let text = |p| CStr::from_ptr(p).to_str().unwrap();
    let (path, arg) = args[1].split_once(':').unwrap_or((&args[1], ""));
    let (path, arg) = (CString::new(path).unwrap(), CString::new(arg).unwrap());
    let open = libc::dlsym(libc::dlopen(path.as_ptr(), libc::RTLD_NOW), c"ct_open".as_ptr());
    assert!(!open.is_null(), "{}", text(libc::dlerror()));
    let lib = std::mem::transmute::<_, extern "C" fn(*const c_char) -> *const Lib>(open)(arg.as_ptr()).as_ref().expect("adapter refused");
    assert!(lib.abi == 2, "adapter refused");
    let op = &std::slice::from_raw_parts(lib.ops, lib.n_ops).iter().find(|e| text(e.op.set) == args[2] && text(e.op.name) == args[3]).expect("no such operation").op;
    // A table of load.h.  The first byte of a record is 1 if it keeps its own public bytes; others get those of the first record and are compared with it.
    let table = std::fs::read(&args[4]).unwrap();
    let size = u32::from_le_bytes(table[4..8].try_into().unwrap()) as usize;
    let (first, secret) = prepare(op, &table[9..9 + size]);
    assert!(secret.len() == first.len() && secret.contains(&1), "no secret");
    let area = |n: usize, how| libc::mmap(std::ptr::null_mut(), n, how, libc::MAP_PRIVATE | libc::MAP_ANONYMOUS | libc::MAP_NORESERVE, -1, 0) as *mut u8;
    let code = area(32 << 20, 7) as u64; // first, so that it lies near the libraries
    // STEPTAINT_PLACE=A,B,C,M (hexadecimal): input and output A and B bytes further on, these and the stack 16 C bytes more, and MXCSR at entry
    let place: Vec<usize> = std::env::var("STEPTAINT_PLACE").unwrap_or("0,0,0,1f80".into()).split(',').map(|n| usize::from_str_radix(n, 16).unwrap()).collect();
    assert!(place.len() == 4 && place[0].max(place[1]) < 4096 && place[2] < 256, "STEPTAINT_PLACE is out of range");
    let room = |n: usize| (n + 8192) & !4095;
    let (a, b) = (place[0], room(first.len()) + place[1]);
    let end = room(first.len()) + room(op.out_len);
    let heap = std::env::var("STEPTAINT_HEAP").map_or(64, |n| n.parse::<usize>().unwrap()) << 20;
    let (all, runs) = (end + heap + STACK, (table.len() - 8) / (size + 1));
    let (page, want) = (area(all + 8192, 3).add(4096), area(room(op.out_len), 3));
    let base = page.add(16 * place[2]);
    let (work, out, top) = (base.add(a), base.add(b), base as u64 + all as u64 - 64);
    let mut s = State { rules: table::rules(), base: base as u64, mxcsr: place[3], code,
        writer: vec![0; all / 8 + 1], result: b..b + op.out_len, heap: end..end + heap, stack: end + heap + 4096..all - 72, ..Default::default() };
    for name in ["malloc", "calloc", "realloc", "free", "aligned_alloc", "memalign", "posix_memalign"] {
        s.hooks.insert(libc::dlsym(libc::RTLD_DEFAULT, CString::new(name).unwrap().as_ptr()) as u64, name);
    }
    s.hooks.insert(&raw const ct_public as u64, "ct_public");
    let place = |at: u64| { let mut d: libc::Dl_info = std::mem::zeroed(); if libc::dladdr(at as _, &mut d) == 0 { ("?", at) } else { (text(d.dli_fname), at - d.dli_fbase as u64) } };
    let (home, start) = (place(op.run as u64).0, op.run as u64 - place(op.run as u64).1);
    let header = &*(start as *const libc::Elf64_Ehdr);
    let parts = std::slice::from_raw_parts((start + header.e_phoff) as *const libc::Elf64_Phdr, header.e_phnum as usize);
    (s.home, s.alone) = (start..start + parts.iter().map(|p| p.p_vaddr + p.p_memsz).max().unwrap(), runs == 1);
    std::arch::asm!("mov {}, fs:[0]", out(reg) s.fs);
    s.entry.0 = op.run as u64;
    for part in 1..8 { s.offset[part] = if part == 1 { 160 } else { std::arch::x86_64::__cpuid_count(13, part as u32).ebx as usize } }
    let (mut paths, cold) = (vec![], std::env::var_os("STEPTAINT_COLD").is_some()); // cold: the direct call comes after
    let (mut reached, mut public, mut left, mut held, mut again, mut compared, mut steps) = ((0, 0), true, (0, 0, 0), 0, 0, 0, 0);
    for (run, record) in table[8..].chunks(size + 1).enumerate() {
        let (mut input, mut marks) = prepare(op, &record[1..]);
        if record[0] == 0 {
            for j in (0..input.len()).filter(|&j| secret[j] == 0) { input[j] = first[j] }
            marks = secret.clone();
        }
        base.add(b).write_bytes(0, s.brk.max(end) - b);
        base.add(end + heap).write_bytes(0, STACK);
        work.copy_from(input.as_ptr(), input.len());
        want.write_bytes(0, op.out_len);
        let mut expect = if cold { 0 } else { (op.run)(op, want, work) };
        s.mem = vec![0; all];
        for j in 0..marks.len() { s.mem[a + j] = (marks[j] != 0) as u8 }
        (s.run, s.steps, s.at, s.brk, s.loose, s.parted, s.path) = (run, 0, 0, end, false, record[0] != 0, 0);
        (s.free, s.far, s.wrote, s.again, s.read) = (HashMap::new(), HashMap::new(), false, 0.into(), vec![0; b].into());
        let Some(status) = s.call(op.run as _, [op as *const Op as u64, out as u64, work as u64], top) else { break };
        if cold { expect = (op.run)(op, want, work) }
        s.report("another result when stepped", (run == 0 || s.released.is_empty()) && (status != expect || libc::memcmp(out as _, want as _, op.out_len) != 0));
        s.report("runs differ in length", run > 0 && !s.parted && (s.steps != s.trace.len() || s.at != s.released.len()));
        s.report("public status differs", !s.parted && s.gpr[0] & 15 == 0 && status != 0);
        compared += (run > 0 && !s.parted) as usize;
        if record[0] == 0 { paths.push(s.path) }
        let status_taint = s.gpr[0] & 15;
        let kept = s.gpr.iter().chain(&s.vec).map(|t| t.count_ones()).chain(s.mask.iter().map(|&t| shrink(t, 8).count_ones())).sum::<u32>()
            - status_taint.count_ones() + (s.flags & !8).count_ones(); // not AF, which most instructions leave undefined
        if run > 0 && record[0] != 0 { s.left("left on the stack", end + heap..all); s.left("left on the heap", end..s.brk); s.report("left in registers", kept > 0) }
        if run > 0 { continue }
        s.report("valid inputs refused", status != 0);
        let count = |part: &[u8], bit| part.iter().filter(|&b| b & bit != 0).count();
        (reached, public, again) = ((count(&s.mem[s.result.clone()], 1), count(&s.mem[s.result.clone()], 2)), s.gpr[0] & 15 == 0, s.again.get());
        steps = s.steps;
        left = (s.left("left on the stack", end + heap..all), s.freed + s.left("left on the heap", end..s.brk), s.far.values().map(|p| count(&p[..], 1)).sum());
        s.gpr[0] &= !15; // the status
        held = kept;
        if std::env::var_os("STEPTAINT_HELD").is_some() {
            println!("     held {:x?} {:x?} {:x?} {:x}", s.gpr, s.vec, s.mask, s.flags);
            let hex = |r: Range<usize>| r.map(|j| if s.mem[j] & 1 != 0 { format!("{:02x}", *base.add(j)) } else { " ".into() }).collect::<String>().split_whitespace().collect::<Vec<_>>().join(" ");
            println!("     output {}\n     heap {}\n     stack {}", hex(s.result.clone()), hex(end..s.brk), hex(end + heap..all));
        }
        s.report("left in registers", held != 0);
        s.report("output without taint", reached.0 == 0 && public && s.opened == 0);
    }
    let on_secrets = s.try_all(page as u64);
    let counted = |what| { let v: Vec<_> = s.found.iter().filter(|(k, _)| k.0 == what && place(k.1).0 == home).collect(); (v.iter().map(|p| p.1).sum::<u64>().div_ceil(runs as u64), v.len()) };
    println!("{} {} {}: {} instructions at {} places, {} runs, {} compared, {}/{} on one path, {} trials, output {}/{} bytes tainted, {} made public, status {}, left on stack {}, heap {}, elsewhere {}, registers {}, \
        input {} reread, plain loads {} at {} places, loaded words {} at {} places",
        text(lib.name), args[2], args[3], steps, s.seen.len(), runs, compared, paths.iter().filter(|&&p| p == paths[0]).count(), paths.len(), s.tried, reached.0, reached.1, s.opened, if public { "public" } else { "tainted" },
        left.0, left.1, left.2, held, again, counted(PLAIN).0, counted(PLAIN).1, counted(LOADED).0, counted(LOADED).1);
    let loads = std::env::var("STEPTAINT_LOADS");
    for (&(what, at, site), n) in s.found.iter().filter(|(k, _)| k.0 != PLAIN && k.0 != LOADED || loads.as_ref().is_ok_and(|l| k.0 == PLAIN || l != "plain" && place(k.1).0 == home)) {
        let (file, offset) = place(at);
        let i = Decoder::with_ip(64, std::slice::from_raw_parts(at as *const u8, 15), offset, DecoderOptions::NONE).decode();
        println!("{what}\t{file}\t{offset:#x}\t{i}\t{n}\t{home}\t{:#x}", site.saturating_sub(start));
    }
    if std::env::var_os("STEPTAINT_KINDS").is_some() {
        let met: HashSet<_> = on_secrets.iter().filter(|&&at| place(at).0 == home).map(|at| s.seen[at].0.code()).collect();
        for kind in &s.kinds { println!("     kind {kind:?}{}", if met.contains(kind) { " on secrets" } else { "" }) }
    }
} }
