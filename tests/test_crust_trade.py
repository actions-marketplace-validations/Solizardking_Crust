"""crust.trade: host routing, site files, installer and the MCP toolchain tools."""
import base64
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import hashlib
import html
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from studio import gateway, hub, site_app, toolchain
from studio.__main__ import LocalHandler

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"


def chain_rpc(name, change=False):
    """A devnet stand-in that serves the current build of one program."""
    elf, _ = toolchain._build(name)
    if change:
        elf = elf[:-1] + bytes([elf[-1] ^ 1])
    raw = bytes(12) + b"\x01" + bytes(32) + elf + bytes(16)

    def rpc(method, params):
        if params[1]["encoding"] == "jsonParsed":
            return {"value": {"data": {"parsed": {"info": {"programData": "data"}}}}}
        return {"context": {"slot": 7}, "value": {"data": [base64.b64encode(raw).decode(), "base64"]}}
    return rpc


class ToolchainTests(unittest.TestCase):
    def test_check_reports_position(self):
        self.assertTrue(toolchain.check("fn f(a: u64) -> u64 { a + 1 }")["ok"])
        bad = toolchain.check("fn f(a: u64) -> u64 {\n  b\n}")
        self.assertEqual((bad["ok"], bad["line"]), (False, 2))
        spec = (ROOT / "chains/demos/usdc_checkout.crust").read_text(encoding="utf-8")
        self.assertEqual(toolchain.check(spec)["kind"], "chain-spec")
        for source in ("", "x" * (toolchain.MAX_SOURCE + 1), None):
            with self.assertRaises(ValueError):
                toolchain.check(source)

    def test_compile_returns_the_real_elf(self):
        out = toolchain.compile_source((ROOT / "stdlib/token.crust").read_text(), "sbpf-token")
        elf = base64.b64decode(out["elf_base64"])
        self.assertEqual((len(elf), hashlib.sha256(elf).hexdigest()), (880, hub.BASELINE_ELF_SHA256))
        self.assertFalse(toolchain.compile_source("fn increment(v: u64) -> u64 { v + 2 }", "sbpf-counter")["ok"])
        with self.assertRaises(ValueError):
            toolchain.compile_source("fn f() -> u64 { 1 }", "python")

    def test_every_hosted_example_compiles(self):
        for target in toolchain.list_targets()["targets"]:
            if target["hosted"]:
                with self.subTest(target=target["name"]):
                    source = toolchain.example(target["name"])["source"]
                    self.assertTrue(toolchain.compile_source(source, target["name"])["ok"])

    def test_devnet_compare_verdicts(self):
        for name in toolchain.DEVNET_PROGRAMS:
            self.assertEqual(toolchain.devnet_compare(name, chain_rpc(name))["status"], "match")
        out = toolchain.devnet_compare("token", chain_rpc("token", change=True))
        self.assertEqual((out["status"], out["upgradeable"]), ("different", True))

        def down(*_):
            raise OSError("offline")
        self.assertEqual(toolchain.devnet_compare("token", down)["status"], "unavailable")
        with self.assertRaises(ValueError):
            toolchain.devnet_compare("https://example.com")

    def test_benchmarks_show_losses(self):
        rows = toolchain.benchmarks()["rows"]
        self.assertGreater(rows[1]["crust_paired"]["higher"], 0)
        self.assertGreater(rows[2]["crust"]["bytes"], rows[2]["rootbit"]["bytes"])

    def test_mcp_tools(self):
        def call(name, args):
            return hub.mcp_handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                   "params": {"name": name, "arguments": args}}, client="t")[1]["result"]
        self.assertTrue(call("crust_check", {"source": "fn f() -> u64 { 1 }"})["structuredContent"]["ok"])
        self.assertTrue(call("crust_check", {"source": "x", "path": "/etc/passwd"})["isError"])
        self.assertTrue(call("crust_check", {})["isError"])
        self.assertEqual(call("crust_targets", {})["structuredContent"]["count"], 15)
        with patch.object(hub, "_TOOL_LIMITER", hub.SlidingWindowLimiter(1, 60.0)):
            call("crust_check", {"source": "fn f() -> u64 { 1 }"})
            status, _ = hub.mcp_handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                        "params": {"name": "crust_check", "arguments": {"source": "x"}}}, client="t")
            self.assertEqual(status, 429)


class SiteFileTests(unittest.TestCase):
    def test_copies_are_current(self):
        for name in ("SKILL.md", "install.sh"):
            self.assertEqual((ROOT / name).read_bytes(), (SITE / name).read_bytes(), f"cp {name} site/")
        self.assertEqual(toolchain.site_programs(), (SITE / "programs.json").read_text(encoding="utf-8"),
                         "python3 -m studio.toolchain > site/programs.json")

    def test_home_page_numbers_match_the_build_and_receipts(self):
        page = (SITE / "index.html").read_text(encoding="utf-8")
        for item in json.loads((SITE / "programs.json").read_text(encoding="utf-8"))["programs"]:
            row = page.split(f'<tr data-program="{item["program"]}">')[1].split("</tr>")[0]
            self.assertIn(item["address"], row)
            self.assertIn(item["build_sha256"], row)
            self.assertIn(f'>{item["build_bytes"]:,}<', row)
        for row in toolchain.benchmarks()["rows"]:
            for value in row.values():
                if isinstance(value, dict) and "cu" in value:
                    self.assertIn(f'{value["cu"]:g} CU <small>· {value["bytes"]:,} B', page)

    def test_home_page_program_matches_the_example(self):
        import html
        page = (SITE / "index.html").read_text(encoding="utf-8")
        section = page.split('<section class="alt" id="program"')[1].split("</section>")[0]
        shown = html.unescape(re.sub(r"<[^>]+>", "", section.split('aria-label="Crust source">')[1].split("</pre>")[0]))
        source = (ROOT / "examples/programs/agent_budget.crust").read_text(encoding="utf-8")
        for part in shown.split("\n\ninstruction"):
            self.assertIn(part.strip(), source)
        try:
            import z3  # noqa: F401
        except ImportError:
            self.skipTest("z3-solver is not installed")
        limit = "    require amount <= budget.limit - budget.spent;\n"
        self.assertEqual(source.count(limit), 1)
        with tempfile.TemporaryDirectory() as tmp:
            for text, code, wanted in ((source, 0, "PROVED. 9 of 9 rules, 1744 bytes"),
                                       (source.replace(limit, ""), 1, "NOT PROVED. 8 of 9 rules")):
                spec = Path(tmp) / "p.crust"
                spec.write_text(text, encoding="utf-8")
                run = subprocess.run([sys.executable, "-m", "crustcli", "program", str(spec), "--out-dir", tmp + "/out"],
                                     cwd=ROOT, capture_output=True, text=True)
                self.assertEqual(run.returncode, code, run.stdout + run.stderr)
                self.assertIn(wanted, run.stdout)
                self.assertIn(wanted, re.sub(r"<[^>]+>", "", section))

    def test_home_page_example_benchmarks_match_the_method_page(self):
        page = (SITE / "index.html").read_text(encoding="utf-8").split('<div class="bench two">')[1].split('<div class="shots">')[0]
        table = (ROOT / "benchmarks/program-examples/README.md").read_text(encoding="utf-8")
        found = re.findall(r"<dd>([\d,]+) CU <small>· ([\d,]+) B", page)
        self.assertEqual(len(found), 9)
        for cu, size in found:
            self.assertIn(f"| {cu} | {size} |", table)

    def test_local_links_resolve(self):
        for page in SITE.glob("*.html"):
            text = page.read_text(encoding="utf-8")
            for link in re.findall(r'(?:href|src)="([^"#:$+\']+)(?:#[^"]*)?"', text):
                path = "/" + link.lstrip("/")
                with self.subTest(page=page.name, link=link):
                    path = gateway.ALIASES.get(path, path)
                    self.assertTrue(path in gateway.files() or path + ".html" in gateway.files()
                                    or path in site_app.ROUTES_GET or path in ("/claim", "/claim/"), "broken link")

    def test_skill_lists_every_toolchain_tool(self):
        skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(skill.startswith("---\nname: crust\ndescription: "))
        for tool in toolchain.TOOLS:
            self.assertIn(f"`{tool['name']}`", skill)

    def test_installer_syntax_and_refusals(self):
        script = str(ROOT / "install.sh")
        self.assertEqual(subprocess.run(["sh", "-n", script]).returncode, 0)
        self.assertIn(hub.BASELINE_ELF_SHA256, (ROOT / "install.sh").read_text())
        with tempfile.TemporaryDirectory() as home:
            (Path(home) / "mine").mkdir()
            (Path(home) / "mine/keep.txt").write_text("x")
            refused = []
            try:
                (Path(home) / "link").symlink_to(Path(home) / "mine")
                refused.append(["--prefix", home + "/link"])
            except OSError:  # a normal Windows account may not create links
                if os.name != "nt":
                    raise
            env = {"HOME": home, "PATH": "/usr/local/bin:/usr/bin:/bin"}
            for args in (["--prefix", home], ["--prefix", "relative"], ["--prefix", home + "/mine"],
                         ["--prefix", home + "/mine", "--uninstall"], ["--ref", "$(id)"], ["--ref", "--x"],
                         ["--prefix", home + "/a/../mine"], ["--prefix", "/"], ["--nope"],
                         *refused):
                with self.subTest(args=args):
                    run = subprocess.run(["sh", script, *args], env=env, capture_output=True, text=True)
                    self.assertEqual(run.returncode, 1, run.stdout + run.stderr)
            self.assertTrue((Path(home) / "mine/keep.txt").exists())


class HostRoutingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), LocalHandler)
        cls.server.public_mode = True
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def call(self, host, path, method="GET", body=None, **headers):
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        try:
            data = None if body is None else json.dumps(body)
            if data:
                headers["Content-Type"] = "application/json"
            conn.request(method, path, data, {"Host": host, **headers})
            res = conn.getresponse()
            return res.status, res.read(), res.headers
        finally:
            conn.close()

    def test_each_host_serves_its_site(self):
        for host in ("crust.trade", "www.crust.trade", "CRUST.trade:443"):
            status, body, headers = self.call(host, "/")
            self.assertEqual((status, body), (200, (SITE / "index.html").read_bytes()))
            self.assertIn("script-src 'self';", headers["Content-Security-Policy"])
        status, body, headers = self.call("install.crust.trade", "/")
        self.assertEqual((status, body), (200, (ROOT / "install.sh").read_bytes()))
        self.assertTrue(headers["Content-Type"].startswith("text/plain"))
        status, body, headers = self.call("benchmarks.crust.trade", "/")
        self.assertEqual((status, body), (200, (SITE / "benchmarks.html").read_bytes()))
        self.assertIn("connect-src 'self' https://api.github.com https://raw.githubusercontent.com;",
                      headers["Content-Security-Policy"])
        self.assertIn("connect-src 'self';", self.call("crust.trade", "/")[2]["Content-Security-Policy"])
        for host in ("studio.crust.trade", "crust-computer.onrender.com", "crust.trade.evil.example"):
            self.assertIn(b"Crust Studio", self.call(host, "/")[1])

    def test_claim_redirect(self):
        for host in ("crust.trade", "www.crust.trade"):
            for path in ("/claim", "/claim/"):
                status, body, headers = self.call(host, path)
                self.assertEqual((status, body), (302, b""))
                self.assertEqual(headers["Location"], "https://bounty.crust.trade/claim")

    def test_public_files(self):
        for path in ("/SKILL.md", "/skill.md", "/CRUST.md", "/llms.txt", "/robots.txt", "/sitemap.xml",
                     "/.well-known/mcp.json", "/install.sh", "/evidence", "/start", "/start.js", "/competition", "/competition.md", "/competition.png", "/fonts/inter.woff2"):
            with self.subTest(path=path):
                self.assertEqual(self.call("crust.trade", path)[0], 200)
        self.assertEqual(self.call("studio.crust.trade", "/fonts/inter.woff2")[0], 200)
        status, body, headers = self.call("crust.trade", "/competition.md")
        self.assertEqual(status, 200)
        self.assertTrue(headers["Content-Type"].startswith("text/markdown"))
        text = body.decode("utf-8")
        self.assertIn("35.4691", text)
        self.assertIn("295.50", text)
        self.assertIn("95.50", text)
        self.assertIn("3,288 B", text)
        self.assertIn("3a38b58f", text)
        page = self.call("crust.trade", "/competition")[1].decode("utf-8")
        self.assertIn("35.4691", page)
        self.assertIn("295.50", page)
        self.assertIn('href="/competition.md"', page)
        for path in ("/../install.sh", "/%2e%2e/LICENSE", "/studio.js", "/nope"):
            self.assertEqual(self.call("crust.trade", path)[0], 404)
        etag = self.call("crust.trade", "/")[2]["ETag"]
        self.assertEqual(self.call("crust.trade", "/", **{"If-None-Match": etag})[:2], (304, b""))

    def test_start_page_matches_the_guide_and_the_starter(self):
        page = (SITE / "start.html").read_text(encoding="utf-8")
        shown = {k: html.unescape(v) for k, v in re.findall(r'<code id="(c-\w+)">(.*?)</code>', page, re.S)}
        self.assertEqual(shown["c-prog"], (ROOT / "examples/programs/agent_budget.crust").read_text(encoding="utf-8"))
        guide = (ROOT / "docs/FIVE-MINUTES.md").read_text(encoding="utf-8")
        self.assertIn("```yaml\n" + shown["c-flow"] + "```", guide)
        self.assertEqual(len(set(re.findall(r"(?:Solizardking/Crust@|ref: )(\w+)", shown["c-flow"]))), 1)

    def test_head_has_no_body(self):
        for host in ("crust.trade", "install.crust.trade", "studio.crust.trade"):
            status, body, headers = self.call(host, "/", "HEAD")
            self.assertEqual((status, body), (200, b""))
            self.assertGreater(int(headers["Content-Length"]), 0)

    def test_website_hosts_expose_no_studio_api(self):
        for host in ("crust.trade", "benchmarks.crust.trade", "install.crust.trade"):
            self.assertEqual(self.call(host, "/api/solana/keygen", "POST", {}, Origin=f"https://{host}")[0], 404)
            self.assertEqual(self.call(host, "/api/github/me")[0], 404)
            self.assertEqual(json.loads(self.call(host, "/api/health")[1])["status"], "ok")
        for host in ("benchmarks.crust.trade", "install.crust.trade"):
            self.assertEqual(self.call(host, "/mcp", "POST", {})[0], 404)

    def test_mcp_on_the_website(self):
        ping = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
        self.assertEqual(self.call("crust.trade", "/mcp", "POST", ping)[0], 401)
        self.assertEqual(self.call("studio.crust.trade", "/mcp", "POST", ping)[0], 421)
        self.assertEqual(self.call("crust.trade", "/mcp", "POST", ping, Origin="https://evil.example")[0], 403)
        status, _, headers = self.call("crust.trade", "/mcp", Accept="text/event-stream")
        self.assertEqual(status, 401)
        self.assertIn("oauth-protected-resource/mcp", headers["WWW-Authenticate"])
        self.assertEqual(self.call("crust.trade", "/mcp", Accept="text/html")[0], 401)

    def test_rate_limit_key_trusts_only_the_platform(self):
        headers = {"CF-Connecting-IP": "203.0.113.9", "X-Real-IP": "198.51.100.4"}
        with patch.dict("os.environ", {}, clear=True):
            self.assertEqual(gateway.client_key(headers, "peer"), "peer")
        with patch.dict("os.environ", {"RENDER": "true"}, clear=True):
            self.assertEqual(gateway.client_key(headers, "peer"), "203.0.113.9")
        with patch.dict("os.environ", {"RAILWAY_ENVIRONMENT_ID": "x"}, clear=True):
            self.assertEqual(gateway.client_key(headers, "peer"), "198.51.100.4")


if __name__ == "__main__":
    unittest.main()
