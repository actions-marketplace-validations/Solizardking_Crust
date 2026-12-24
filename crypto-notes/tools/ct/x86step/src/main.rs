//! x86step-table PROGRAM TABLE: for each byte of the code of a static x86-64 program, the instruction that begins there, as a Row of step.h.
use iced_x86::{Code, CodeSize, ConditionCode, Decoder, DecoderOptions, FlowControl as F, Instruction, InstructionInfoFactory, Mnemonic as M, OpAccess as A, OpKind, Register as R};

const UNKNOWN: u8 = 0;
const PLAIN: u8 = 1;
const JUMP: u8 = 2;
const CONDITIONAL: u8 = 3;
const CALL: u8 = 4;
const RETURN: u8 = 5;
const SYSCALL: u8 = 6;
const NONE: u8 = 16;

fn number(r: R) -> Option<u8> {
    if r == R::None { Some(NONE) } else if r.is_gpr64() { Some(r.number() as u8) } else { None }
}

fn row(i: &Instruction, relative_at: usize, factory: &mut InstructionInfoFactory) -> Option<[u8; 40]> {
    let mut row = [0; 40];
    let near = i.op_count() == 1 && i.op0_kind() == OpKind::NearBranch64;
    let class = match i.flow_control() {
        _ if i.code() == Code::Syscall => SYSCALL,
        F::Next | F::Exception => PLAIN,
        F::UnconditionalBranch if near => JUMP,
        F::ConditionalBranch if near && i.condition_code() != ConditionCode::None && (i.is_jcc_short() || i.is_jcc_near()) => CONDITIONAL,
        F::Call if near => CALL,
        F::IndirectBranch if i.code() == Code::Jmp_rm64 => JUMP,
        F::IndirectCall if i.code() == Code::Call_rm64 => CALL,
        F::Return if i.code() == Code::Retnq => RETURN,
        _ => UNKNOWN,
    };
    // Refused: a direction flag that is set, masks in vector registers, and bit offsets that move the address.
    let refused = matches!(i.mnemonic(), M::Std | M::Popfq | M::Popf | M::Vpmaskmovd | M::Vpmaskmovq | M::Vmaskmovps | M::Vmaskmovpd | M::Maskmovdqu | M::Vmaskmovdqu | M::Maskmovq | M::Enter)
        || matches!(i.mnemonic(), M::Bt | M::Bts | M::Btr | M::Btc) && i.op0_kind() == OpKind::Memory && i.op1_kind() == OpKind::Register;
    if class == UNKNOWN || refused || i.is_invalid() {
        return None;
    }
    let repeated = i.is_string_instruction() && (i.has_rep_prefix() || i.has_repne_prefix());
    if repeated && !matches!(i.mnemonic(), M::Movsb | M::Movsw | M::Movsd | M::Movsq | M::Stosb | M::Stosw | M::Stosd | M::Stosq) {
        return None;
    }
    row[0] = i.len() as u8;
    row[1] = class;
    row[2] = if class == CONDITIONAL { i.condition_code() as u8 - 1 } else if near || class == PLAIN || i.op0_kind() != OpKind::Register { NONE } else { number(i.op0_register())? };
    row[3] = if i.is_ip_rel_memory_operand() { relative_at as u8 } else { 0 };
    row[4] = if i.op_mask() == R::None { 0 } else { i.op_mask().number() as u8 };
    row[5] = u8::from(repeated) | u8::from(near) << 1;
    let mut n = 0;
    let mut put = |kind: u8, base: R, index: R, scale: u32, segment: R, size: usize, displacement: u64| {
        let at = 8 + 16 * n;
        if n == 2 || size == 0 && kind != 4 || segment == R::GS {
            return None;
        }
        row[at..at + 6].copy_from_slice(&[kind, number(base)?, number(index)?, scale as u8, u8::from(segment == R::FS), 0]);
        row[at + 6..at + 8].copy_from_slice(&(size as u16).to_le_bytes());
        row[at + 8..at + 16].copy_from_slice(&displacement.to_le_bytes());
        n += 1;
        Some(())
    };
    for u in factory.info(i).used_memory() {
        let kind = match u.access() {
            A::Read | A::CondRead => 1,
            A::Write | A::CondWrite => 2,
            A::ReadWrite | A::ReadCondWrite => 3,
            _ => continue,
        };
        if u.address_size() != CodeSize::Code64 || u.vsib_size() != 0 {
            return None;
        }
        let size = if repeated { i.memory_size().size() } else { u.memory_size().size() };
        put(kind, u.base(), u.index(), u.scale(), u.segment(), size, u.displacement())?;
    }
    let hint = matches!(i.mnemonic(), M::Prefetchnta | M::Prefetcht0 | M::Prefetcht1 | M::Prefetcht2 | M::Prefetchw | M::Prefetch | M::Prefetchwt1 | M::Cldemote);
    if hint && factory.info(i).used_memory().is_empty() {
        let base = if i.is_ip_rel_memory_operand() { R::None } else { i.memory_base() };
        put(4, base, i.memory_index(), i.memory_index_scale(), i.memory_segment(), 0, i.memory_displacement64())?;
    }
    let named = (0..i.op_count()).any(|k| i.op_kind(k) == OpKind::Memory);
    if named && n == 0 && !matches!(i.mnemonic(), M::Lea | M::Nop) {
        return None;
    }
    if near {
        row[32..40].copy_from_slice(&i.near_branch64().to_le_bytes()); // a near call has one access
    }
    row[6] = n as u8;
    Some(row)
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let file = std::fs::read(&args[1]).unwrap();
    let word = |at: usize| u64::from_le_bytes(file[at..at + 8].try_into().unwrap());
    let sections = (0..(word(56) >> 32 & 0xffff) as usize).map(|k| word(40) as usize + 64 * k);
    let code: Vec<_> = sections.filter(|s| word(s + 8) & 6 == 6 && word(s + 32) != 0).map(|s| (word(s + 16), word(s + 24) as usize, word(s + 32) as usize)).collect();
    let low = code.iter().map(|c| c.0).min().unwrap();
    let high = code.iter().map(|c| c.0 + c.2 as u64).max().unwrap();
    let mut table = vec![0; 40 * (high - low + 1) as usize];
    table[..8].copy_from_slice(&low.to_le_bytes());
    table[8..16].copy_from_slice(&high.to_le_bytes());
    let sum = file.iter().fold(0xcbf29ce484222325, |s: u64, &b| (s ^ b as u64).wrapping_mul(0x100000001b3)); // FNV-1a; step.h compares it
    table[16..24].copy_from_slice(&sum.to_le_bytes());
    let mut factory = InstructionInfoFactory::new();
    for (at, offset, size) in code {
        let mut decoder = Decoder::with_ip(64, &file[offset..offset + size], at, DecoderOptions::NONE);
        for k in 0..size {
            decoder.set_position(k).unwrap();
            decoder.set_ip(at + k as u64);
            let i = decoder.decode();
            if let Some(row) = row(&i, decoder.get_constant_offsets(&i).displacement_offset(), &mut factory) {
                table[40 * (at - low + 1 + k as u64) as usize..][..40].copy_from_slice(&row);
            }
        }
    }
    std::fs::write(&args[2], table).unwrap();
}
