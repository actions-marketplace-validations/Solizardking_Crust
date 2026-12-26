import importlib.util, math, unittest
from pathlib import Path
from compiler.interp import load_module,call,CrustTrap

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('translate',HERE/'translate.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class BootstrapTests(unittest.TestCase):
    def test_pinned_fixture(self):
        out,records=m.translate((HERE/'fixtures/factorial.rs').read_text())
        self.assertEqual([x['status'] for x in records],['blocked','generated_core_checked','blocked'])
        port=load_module(out)
        for n in range(21):self.assertEqual(call(port,'factorial_recursive',n),math.factorial(n))
        with self.assertRaises(CrustTrap):call(port,'factorial_recursive',21)
    def test_reject_rust_only_syntax(self):
        out,rows=m.translate('pub fn foo(a: i64) -> i64 { a } pub fn bar(a: u64) -> u64 { a.wrapping_add(1) }')
        self.assertTrue(all(r['status']=='blocked' for r in rows))
    def test_no_cfg_count_claim(self):
        self.assertEqual(list(m.candidates('mod tests { pub fn thing() -> bool { true } }')),[])
if __name__=='__main__':unittest.main()
