"""Studio's five-minute path: build, prove, see a broken rule, and take a receipt the command line accepts."""
import base64
import http.client
import re
import socket
import subprocess
import sys
import unittest
import zlib
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from studio import sandbox
from studio.programs import programs
from tests.test_studio_safety import Server

ROOT = Path(__file__).resolve().parents[1]
BUDGET = (ROOT / "examples/programs/agent_budget.crust").read_text(encoding="utf-8")
PAGE = (ROOT / "studio/index.html").read_text(encoding="utf-8")
SCRIPT = (ROOT / "studio/studio.js").read_text(encoding="utf-8")
CHECK = "    require amount <= budget.limit - budget.spent;\n"


@unittest.skipUnless(find_spec("z3"), "needs z3-solver")
class ProveTest(Server):
    def prove(self, source):
        return self.post("/api/prove-program", {"source": source})

    def test_a_proof_comes_with_its_program_and_a_receipt_that_checks(self):
        from verify.program import check_receipt
        code, made = self.prove(BUDGET)
        self.assertEqual(code, 200, made)
        self.assertEqual((made["receipt"]["status"], made["evidence"]["proof"]["status"]), ("proved", "proved"))
        self.assertEqual(made["sha256"], made["receipt"]["elf_sha256"])
        self.assertEqual(made["evidence"]["built_twice"], "same bytes")
        self.assertEqual((made["filename"], made["idl"]["metadata"]["name"]), ("agent_budget.so", "agent_budget"))
        self.assertEqual(check_receipt(BUDGET, made["receipt"]), [])

    def test_a_broken_rule_comes_with_an_input_that_breaks_it(self):
        code, made = self.prove(BUDGET.replace(CHECK, ""))
        self.assertEqual((code, made["evidence"]["proof"]["status"]), (200, "failed"))
        broken = [r for r in made["receipt"]["rules"] if r["status"] != "proved"]
        self.assertEqual([(r["instruction"], r["status"]) for r in broken], [("spend", "broken")])
        self.assertIn("example", broken[0])

    def test_no_rules_is_not_shown_as_proved(self):
        code, made = self.prove("program t; instruction go(x: u64) { require x > 0; }")
        self.assertEqual((code, made["evidence"]["proof"]["status"]), (200, "bytes"))

    def test_other_files_and_mistakes_get_a_plain_answer(self):
        code, answer = self.prove("fn hello() -> str { \"hi\" }")
        self.assertEqual((code, "program name;" in answer["error"]), (422, True))
        self.assertIn("playground.crust:2:", self.prove("program t;\ninstruction go(x: u64) { require x; }")[1]["error"])

    def test_a_proof_that_takes_too_long_claims_nothing(self):
        with patch.object(sandbox, "WALL_SECONDS", 0.001), \
                patch.object(sandbox.run, "__kwdefaults__", {"wall_seconds": 0.001}):
            code, answer = self.prove(BUDGET)
        self.assertEqual(code, 422)
        self.assertIn("Nothing was proved", answer["error"])

    def test_proofs_count_towards_the_build_quota(self):
        self.assertEqual([self.prove("nope")[0] for _ in range(6)], [422] * 5 + [429])


class PageTest(unittest.TestCase):
    def test_every_part_the_script_uses_is_on_the_page_once(self):
        ids = re.findall(r'\bid="([^"]+)"', PAGE)
        used = set(re.findall(r'\$\("([^"]+)"\)', SCRIPT))
        self.assertEqual(used - set(ids) - {"hero-wallet-btn"}, set())   # the script allows for that one being absent
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn('<option value="sbpf-program">', PAGE)

    def test_z3_receipt_view_names_scope_and_provenance(self):
        self.assertIn('Proof receipt explained · Z3', PAGE)
        self.assertIn('does not perform an independent proof', PAGE)
        self.assertIn('describeZ3Receipt(row)', SCRIPT)
        for field in ('source_sha256', 'elf_sha256', 'compiler_sha256', 'row.limits'):
            self.assertIn(field, SCRIPT)
        self.assertIn('counts.unresolved++', SCRIPT)
        self.assertIn('counts.notRun++', SCRIPT)

    def test_every_studio_link_opens_a_program_it_has(self):
        known, seen = {p["id"] for p in programs()}, set()
        for path in ("README.md", "SKILL.md", "docs/FIVE-MINUTES.md", "docs/write-a-program.md", "examples/programs/README.md",
                     "site/index.html"):
            found = set(re.findall(r"studio\.crust\.trade/#program=(\w+)", (ROOT / path).read_text(encoding="utf-8")))
            self.assertTrue(found and found <= known, (path, found - known))
            seen |= found
        self.assertEqual(seen, known)


class ProgramsTest(unittest.TestCase):
    def test_each_program_is_the_file_in_the_repository(self):
        for p in programs():
            self.assertEqual(p["source"], (ROOT / f"examples/programs/{p['id']}.crust").read_text(encoding="utf-8"))
            self.assertIn(f"program {p['id']};", p["source"])
            self.assertIn(p["breaks"], p["source"])

    @unittest.skipUnless(find_spec("z3"), "needs z3-solver")
    def test_break_a_rule_breaks_one_and_shows_an_input(self):
        from compiler.program_sbpf import compile_program
        from verify.program import prove_program
        for p in programs():
            if p["breaks"]:
                with self.subTest(p["id"]):
                    source = p["source"].replace(p["breaks"], "", 1)
                    rules = prove_program(source, compile_program(source))["rules"]
                    self.assertTrue([r for r in rules if r["status"] == "broken" and r["example"]])

    @unittest.skipUnless(find_spec("z3"), "needs z3-solver")
    def test_the_program_behind_new_is_proved(self):
        from compiler.program_sbpf import compile_program
        from verify.program import prove_program
        source = re.search(r"const BLANK = `(.*?)`;", SCRIPT, re.S).group(1)
        self.assertEqual(prove_program(source, compile_program(source))["status"], "proved")


class FindTest(Server):
    def test_search_engines_get_the_page_and_not_the_api(self):
        for path, words in (("/robots.txt", "Disallow: /api/"), ("/sitemap.xml", "<loc>https://studio.crust.trade/</loc>")):
            c = http.client.HTTPConnection("127.0.0.1", self.httpd.server_port, timeout=10)
            c.request("GET", path)
            r = c.getresponse()
            self.assertEqual((r.status, words in r.read().decode()), (200, True))


class CommandTest(unittest.TestCase):
    def run_studio(self, *args):
        return subprocess.Popen([sys.executable, str(ROOT / "crust"), "studio", "--no-open", *map(str, args)],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    def test_crust_studio_serves_the_page_and_links_to_the_file(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        path = ROOT / "examples/programs/escrow.crust"
        process = self.run_studio(path, "--port", port)
        self.addCleanup(process.communicate)
        self.addCleanup(process.kill)
        link = process.stdout.readline().split()[-1]
        code = re.search(r"#name=escrow\.crust&code=([\w-]+)$", link).group(1)
        self.assertEqual(zlib.decompress(base64.urlsafe_b64decode(code + "=" * (-len(code) % 4))).decode(), path.read_text(encoding="utf-8"))
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
        c.request("GET", "/")
        self.assertIn(b'id="go"', c.getresponse().read())
        second = self.run_studio("--port", port)              # the port is taken
        self.assertIn("Try --port", second.communicate(timeout=60)[1])
        self.assertEqual(second.returncode, 3)

    def test_mistakes(self):
        for args, code in ((("nope.crust",), 3), (("--port", 0), 2)):
            process = self.run_studio(*args)
            process.communicate(timeout=60)
            self.assertEqual(process.returncode, code)


if __name__ == "__main__":
    unittest.main()
