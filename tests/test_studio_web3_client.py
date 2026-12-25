"""Studio's "Download TypeScript client (web3.js v4)" action: offered for a proved build, tailored to its IDL."""
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
PROGRAMS = ("piggy_bank", "agent_budget", "escrow", "token_escrow", "key_vault", "launch_curve")


def generate(program: str, folder: Path) -> dict:
    """Build the program, then run Studio's generator on its IDL, as the browser does."""
    out = folder / program
    subprocess.run([sys.executable, str(ROOT / "crust"), "program", str(ROOT / f"examples/programs/{program}.crust"), "--out-dir", str(out)],
                   check=True, capture_output=True, cwd=ROOT)
    script = ("const {crustWeb3V4Client}=require(process.argv[1]);const fs=require('fs');"
              "const idl=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));"
              "process.stdout.write(JSON.stringify(crustWeb3V4Client(idl, process.argv[3])));")
    run = subprocess.run([NODE, "-e", script, str(ROOT / "studio/web3_client.js"), str(out / f"{program}.idl.json"), program],
                         check=True, capture_output=True, text=True)
    return json.loads(run.stdout)


class StudioWeb3ClientTest(unittest.TestCase):
    def test_studio_offers_the_download_in_results_and_beginner_mode(self):
        page = (ROOT / "studio/index.html").read_text(encoding="utf-8")
        script = (ROOT / "studio/studio.js").read_text(encoding="utf-8")
        self.assertEqual(page.count("Download TypeScript client (web3.js v4)"), 2)   # results, and beginner step 3
        for marker in ('id="download-web3-client"', 'id="beginner-web3-client"', 'src="/web3_client.js"'):
            self.assertIn(marker, page)
        beginner = page[page.index('id="beginner-step-3"'):page.index("</ol>", page.index('id="beginner-step-3"'))]
        self.assertIn('id="beginner-web3-client"', beginner)
        self.assertIn("crustWeb3V4Client(data.idl, data.name)", script)
        self.assertIn('data.receipt.status === "proved"', script)          # never offered for an unproved build
        from studio import __main__ as server
        self.assertIn("/web3_client.js", server.STATIC)

    @unittest.skipUnless(NODE, "needs node")
    def test_the_client_matches_each_starter_program(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            for program in PROGRAMS:
                with self.subTest(program=program):
                    idl = None
                    client = generate(program, Path(tmp))
                    idl = json.loads((Path(tmp) / program / f"{program}.idl.json").read_text(encoding="utf-8"))
                    self.assertEqual(client["fileName"], f"{program}.web3-v4-client.ts")
                    src = client["source"]
                    self.assertIn(f'export const PROGRAM_NAME = "{program}";', src)
                    for word in ("TransactionV2", "toTransactionInstruction", "new App(IDL, programId)"):
                        self.assertIn(word, src)
                    for ins in idl["instructions"]:
                        self.assertIn(f'app.instruction({json.dumps(ins["name"])}', src)
                        for arg in ins["args"]:
                            self.assertIn(f'{arg["name"]}: {"string" if arg["type"] == "pubkey" else "bigint"}', src)
                    self.assertIn("npm ci", client["readme"])
                    self.assertIn("4.0.0-experimental-20261223183733", client["readme"])

    @unittest.skipUnless(NODE and (ROOT / "sdk/web3-experimental/node_modules/typescript").exists(),
                         "needs node and sdk/web3-experimental installed (npm ci)")
    def test_every_generated_client_typechecks(self):
        import tempfile
        examples = ROOT / "sdk/web3-experimental/examples"
        written = []
        try:
            with tempfile.TemporaryDirectory() as tmp:
                for program in PROGRAMS:
                    client = generate(program, Path(tmp))
                    path = examples / client["fileName"]
                    path.write_text(client["source"], encoding="utf-8")
                    written.append(path)
            tsc = ROOT / "sdk/web3-experimental/node_modules/typescript/bin/tsc"
            run = subprocess.run([NODE, str(tsc), "--noEmit", "-p", "tsconfig.json"],
                                 cwd=ROOT / "sdk/web3-experimental", capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        finally:
            for path in written:
                path.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
