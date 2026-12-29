"""Compile generated Rust and replay ordinary fictional cases."""
from pathlib import Path
import subprocess
import tempfile
from compiler.codegen_rust import generate_rust

source = Path(__file__).with_name('inert_record.crust').read_text()
runner = '''
fn main(){ for i in 0..=255u64 {
  assert_eq!(label(i, 2, 3), Some([i as u8,2,3]));
  assert_eq!(field([i as u8,2,3],0),Some(i));
  assert_eq!(first(i,2,3),Some(i));
  assert_eq!(identical([i as u8,2,3],[i as u8,2,3]),Some(true));
} println!("1024 ordinary Rust host assertions pass"); }
'''
with tempfile.TemporaryDirectory() as tmp:
    p=Path(tmp)/'runner.rs'; p.write_text(generate_rust(source)+runner)
    binary=Path(tmp)/'runner'
    subprocess.run(['rustc','--edition','2021',str(p),'-o',str(binary)],check=True)
    subprocess.run([str(binary)],check=True)
