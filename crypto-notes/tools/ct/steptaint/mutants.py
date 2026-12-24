#!/usr/bin/env python3
"""mutants.py [WORKERS]: builds the tool with one rule spoilt at a time.  Each has to be noticed on leaks.c, by a wrong report,
by the trials of the rules or by the comparison of runs.  Run make first."""
import os, shutil, subprocess, sys, tempfile
from multiprocessing import Pool
HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.abspath(os.environ.get("OUT", HERE + "/../build"))
MUTANTS = [
    ("table", '(Lanes, 8, 8, 0, "paddq', '(Lanes, 4, 8, 0, "paddq'), ("table", '(Lanes, 8, 8, MXCSR', '(Lanes, 4, 8, MXCSR'),
    ("table", '(Lanes, 16, 1, 0', '(Lanes, 8, 1, 0'), ("table", '(Lanes, 64, 8, 0, "vpermq', '(Lanes, 32, 8, 0, "vpermq'),
    ("table", '(Copy, 64, 8, 0, "vmovdqu64', '(Copy, 64, 4, 0, "vmovdqu64'), ("table", '(Lanes, 8, 1, 0, "vpmul', '(Lanes, 1, 1, 0, "vpmul'),
    ("table", '(Lanes, 1, 8, 0, "vpandq', '(Lanes, 1, 4, 0, "vpandq'), ("table", '(Lanes, 8, 8, COUNT', '(Lanes, 4, 8, COUNT'),
    ("table", '(Lanes, 64, 0, COUNT', '(Lanes, 64, 0, 0'), ("table", '(Copy, 8, 0, 0, "movq', '(Copy, 4, 0, 0, "movq'),
    ("table", '(Copy, 2, 2, 0, "kmovw', '(Copy, 1, 1, 0, "kmovw'), ("table", '(Lanes, 64, 0, 0, "adc', '(Lanes, 64, 0, SAME, "adc'),
    ("main", '2 => table >> 1 & 0x55 == table & 0x55', '2 => table != 0x96'), ("main", 'for r in rest { self.set(r, t, false) }', ''),
    ("main", ' | A::CondWrite) } //', ') } //'), ("main", 'if blend { Some(', 'if false { Some('),
    ("main", ' | widen(secret, element) };', ' };'), ("main", '& value | secret)', '& value)'),
    ("main", 'self.flags & i.rflags_read() != 0 || ', ''), ("main", 'self.flags & !(i.rflags_modified() & !vague)', '0'),
    ("main", 'if legacy { self.vec[r.number()] & !ones(16) } else { 0 }', '0'), ("main", '*p & !(ones(r.size()) << high(r)) | ', ''),
    ("main", 'M::Push => self.store(rsp - 8, 8, self.get(i, 0))', 'M::Push => self.store(rsp - 8, 8, 0)'),
    ("main", 'if m == M::Vzeroall { 0 } else { ones(16) }', '0'), ("main", 'widen(self.get(i, 1), 8) }', 'self.get(i, 1) }'),
    ("main", ' || masked && memory);', ' || masked && i.op0_kind() == OpKind::Memory);'),
    ("main", 'i.op0_kind() == OpKind::Memory && self.get(i, 0) != 0;', 'false;'), ("main", '!self.stack.contains(&j)', 'j >= self.mem.len()'),
    ("main", 'ones(64 / rule', 'ones(32 / rule'),
    ("table", '(Lanes, 64, 0, 0, "vbroadcasti128', '(Lanes, 64, 8, 0, "vbroadcasti128'), ("main", 'raised & 0x1f != 0', 'raised & 0x0f != 0'),
    ("main", '8 * j + 7) >= 128', '8 * j + 7) < 128'), ("main", 't >> (8 * j)) } }', 't) } }'),
    ("main", 'self.load(at + 8 * j as u64, 8) << (8 * j))', 'self.load(at + 8 * j as u64, 8))'), ("main", 'v >> 52 & 0x7ff == 0x7ff || ', ''),
    ("main", ' || self.unusual(&i, 0) {', ' {'), ("main", 'if i.is_broadcast() { 0 } else { j }', '0'), ("main", 'self.mxcsr as u8, (self.mxcsr >> 8) as u8', '0x80, 0x1f'),
    ("main", ' + place[1]);', ');'), ("main", '(place[0], room', '(0, room'), ("main", 'page.add(16 * place[2])', 'page'),
    ("main", '(0..Self::size(i, 0) / 8).filter(|j| k >> j', '(0..2).filter(|j| k >> j'), ("main", '{ !0 } else { self.k[i.op_mask().number()] });', '{ !0 } else { 0 });'),
    ("table", '(Lanes, 2, 2, 0, "paddw', '(Lanes, 1, 2, 0, "paddw'), ("table", ' vpsignb"', '"), (Copy, 64, 1, 0, "vpsignb"'), ("table", ' vpacksswb"', '"), (Lanes, 8, 1, 0, "vpacksswb"'),
    ("main", '{ M::Movsq } else', '{ M::Stosq } else'), ("table", ' movsd vmovsd', '"), (Copy, 8, 0, 0, "movsd"), (Lanes, 64, 0, 0, "vmovsd'),
    ("table", ' movss vmovss', '"), (Copy, 4, 0, 0, "movss vmovss"), (Lanes, 64, 0, 0, "'), ("table", ' vpmovsxwq vpmovzxdq vpmovsxdq"', ' vpmovzxdq vpmovsxdq"), (Copy, 4, 0, 0, "vpmovsxwq"'),
    ("table", ' movmskps', '"), (Nothing, 0, 0, 0, "movmskps"), (Lanes, 64, 0, 0, "'),
    ("main", 'i.immediate8() as usize * n % 16', '0'), ("main", 'self.get(i, last - 1) & !(ones(n) << at) | ', ''), ("main", ' | (self.get(i, last) & ones(n)) << at', ''),
    ("main", 'M::Vpinsrw | M::Vpextrw => Some(2)', 'M::Vpinsrw | M::Vpextrw => Some(1)'), ("main", 'as usize * n % 16', 'as usize * n % 32'),
    ("main", 'if m == M::Lfence {', 'if m == M::Nop {'), ("main", 'ends.extend(flags(i.rflags_read()))', '()'), ("main", 'ends.extend([3, 5, 12, 13, 14, 15])', '()'),
    ("main", ' || u.register().size() < 4', ''), ("main", '.chain(flags(i.rflags_read()))', ''), ("main", '{ ends.push(1) }', '{}'),
    ("main", 'if m != M::Lea && m != M::Nop { ends', 'if false { ends'), ("main", 'reads(u.access()) && !same || u', 'reads(u.access()) || u'),
    ("main", 'else if kept { from.max(self.mark[f]) } ', ''),
    ("main", ' && control.map_or(0, |o| self.get(i, o)) == 0', ''), ("main", 'any && !masked && address == 0 && control', 'any && address == 0 && control'),
    ("main", 'M::Vblendvps => Some(3)', 'M::Vblendvps => None'), ("main", 'if self.get(i, 1) == 0 { 1 } else { 2 }', '1'), ("main", 'M::Vpermilpd => Some(2)', 'M::Vpermilpd => None'),
    ("main", 'M::Vpermi2pd => Some(0)', 'M::Vpermi2pd => None'), ("main", 'M::Vpermt2pd => Some(1)', 'M::Vpermt2pd => None'), ("main", 'M::Pshufb => Some(1), ', ''),
    ("main", '{ cpu.x[at] ^= 255 }', '{ cpu.x[at] ^= 1 }'), ("main", 'cpu.g[r] ^= bytes(self.gpr[r])', 'cpu.g[r] ^= 0'), ("main", '{ *p.add(b) ^= 255 }', '{ let _ = b; }'),
    ("main", '{ self.store(p as u64, n, t) } else', '{ self.store(p as u64, n, 0) } else'),
    ("main", 'for p in a..a + b {', 'for p in a..a + b + 1 {'), ("main", '{ *(p as *mut u8) = v }', '{}'), ("main", '.any(|&r| self.gpr[r] != 0)', '.any(|_| false)'),
    ("main", 'self.mark_byte(to + j, self.taint(a + j))', ''), ("main", 't != 0 || self.far.contains_key', 'self.far.contains_key'),
    ("main", 'let new = if lost { !0 } else { new };', ''), ("main", 'holds(i.condition_code() as usize, self.g[16]) as u32', '0'),
    ("main", 'holds(i.condition_code() as usize, self.g[16]) as u32', '1'), ("main", '& bytes(ones(Self::size(i, 1))) != 0', '& bytes(ones(Self::size(i, 1))) != 1'),
    ("main", "M::Bsf | M::Bsr | M::Cmpxchg", "M::Bsr | M::Cmpxchg"), ("main", "M::Bsf | M::Bsr | M::Cmpxchg", "M::Bsf | M::Cmpxchg"),
    ("main", "M::Cmpxchg) &&", "M::Nop) &&"),
    ("main", '(marks[j] != 0) as u8', '1'), ("main", 'item.starts_with(char::is_uppercase) as u8', '1'), ("main", 'reached.0 == 0 && public', 'false && public'),
    ("main", '"left in registers", held != 0', '"left in registers", false'), ("main", 'self.mem[j] & 5 == 1', 'self.mem[j] & 7 == 1'),
    ("main", 'if self.run == 0 || self.parted { self.freed', 'if false { self.freed'), ("main", 'self.mem[(to - self.base) as usize..][..n as usize].fill(0);', ''),
    ("main", ' || count == 3 && self.get(i, 2) != 0', ''), ("main", 'data & ones(lanes * n)', '0'), ("main", 'as u32, j, index)', 'as u32, 0, index)'),
    ("main", 'j * n + n - 1) >= 128', 'j * n + n - 1) < 128'), ("main", 'self.load(at, n) << b', 'self.load(at, n)'), ("main", '{ data >> b }', '{ data }'),
    ("main", ' | self.mask[i.op_mask().number()]) >> j', ') >> j'), ("main", 'if secret { !0 } else { data >> b }', 'data >> b'),
    ("table", '(Lanes, 16, 0, 0, "aesenc', '(Lanes, 8, 0, 0, "aesenc'), ("table", '(Lanes, 64, 0, 0, "sha1', '(Lanes, 8, 0, 0, "sha1'),
    ("main", 'choice && self.flags & i.rflags_read() != 0', 'false'), ("main", 'choice && self.flags & i.rflags_read() != 0', 'choice && self.flags != 0'),
    ("main", 'memory && count == 2 && i.cond', 'count == 2 && i.cond'), ("main", 'memory && count == 2 && i.cond', 'memory && i.cond'),
    ("table", '(Lanes, 2, 2, MXCSR', '(Lanes, 2, 2, 0'), ("table", '(Lanes, 64, 0, SLOW, "ucomisd', '(Lanes, 64, 0, 0, "ucomisd'),
]


def start(root):
    global at
    at = tempfile.mkdtemp(dir=root)
    for f in ("Cargo.toml", "Cargo.lock", "build.rs"):
        shutil.copy(f"{HERE}/{f}", at)
    shutil.copy(BUILD + "/sample", at)


def noticed(mutant):
    name, old, new = mutant
    shutil.copytree(HERE + "/src", at + "/src", dirs_exist_ok=True, copy_function=shutil.copy)
    text = open(f"{HERE}/src/{name}.rs").read()
    open(f"{at}/src/{name}.rs", "w").write(text.replace(old, new))
    subprocess.run(["cargo", "build", "-q", "--locked", "--release", "-j1", "--target-dir", at + "/target"], cwd=at, check=True,
                   env={**os.environ, "RUSTFLAGS": "-Awarnings", "CARGO_PROFILE_RELEASE_OPT_LEVEL": "1"})
    shutil.copy(at + "/target/release/steptaint", at)
    env = {k: v for k, v in os.environ.items() if k != "STEPTAINT_PLACE"}
    for place in ({}, {"STEPTAINT_PLACE": "3,5,1,9fc0"}):
        out = subprocess.run([sys.executable, HERE + "/steptaint.py", "--build", at, "--workers", "1", "--expect", BUILD + "/leaks.so"],
                             capture_output=True, text=True, env=env | place).stdout
        if wrong := [line.split()[3][:-1] for line in out.splitlines() if line.startswith("FAIL")]:
            return wrong[0]


if __name__ == "__main__":
    for name, old, _ in MUTANTS:
        assert open(f"{HERE}/src/{name}.rs").read().count(old) == 1, old
    with tempfile.TemporaryDirectory() as root, Pool(int((sys.argv + ["4"])[1]), start, (root,)) as pool:
        same, *seen = pool.imap(noticed, [("main", "", "")] + MUTANTS)
    assert not same, "the unchanged tool fails on " + same
    for (_, old, new), by in zip(MUTANTS, seen):
        print(by or "MISSED", "|", old, "|", new)
    print(f"{len(seen)} mutants, {seen.count(None)} missed")
    sys.exit(None in seen)
