"""Every EdgeNet genesis pin names the network crustcli pins, so a restart cannot leave one file refusing it."""
import re
import unittest
from pathlib import Path

from crustcli.solana_ops import EDGENET_GENESIS

ROOT = Path(__file__).resolve().parents[1]
OLD_EDGENET_GENESIS = "wnK3YuJPu95kQmNkCsSNZVphQBANPDxqXVrwBQndFWk"  # EdgeNet before its 2026-12-23 restart
B58 = r"[1-9A-HJ-NP-Za-km-z]{32,44}"
# file -> pattern whose first group is the EdgeNet genesis hash that file relies on
PINS = {
    "shield_edgenet.py": rf'^GENESIS = "({B58})"',
    ".github/workflows/solana-deploy.yml": rf'\.genesis_hash dist/cluster-info\.json\)" = "({B58})"',
    "native/solana_practice.py": rf'^EDGENET = "({B58})"',
    "examples/solana-practice/developer.crust": rf'genesis == "({B58})" \|\|',
    "examples/launchpad/pq-verifier/src/lib.rs": (  # one GENESIS for each network feature; only EdgeNet's is pinned here
        rf'^#\[cfg\(feature = "edgenet"\)\]\npub const GENESIS: Address = Address::from_str_const\("({B58})"\);'),
}


class EdgeNetGenesisPinTest(unittest.TestCase):
    def test_every_pin_matches_crustcli(self):
        for name, pattern in PINS.items():
            found = re.findall(pattern, (ROOT / name).read_text(encoding="utf-8"), re.M)
            self.assertEqual(found, [EDGENET_GENESIS], name)

    def test_the_launchpad_receipts_record_the_pinned_network(self):
        import json
        results = ROOT / "examples/launchpad/results"
        self.assertEqual(json.loads((results / "live.json").read_text())["genesis"], EDGENET_GENESIS)
        self.assertEqual(json.loads((results / "walk.json").read_text())["signed_for_genesis"], EDGENET_GENESIS)

    def test_studio_display_matches_crustcli_prefix(self):
        studio_html = (ROOT / "studio/index.html").read_text(encoding="utf-8")
        self.assertIn(f"matches {EDGENET_GENESIS[:8]}…", studio_html)

    def test_the_retired_genesis_is_gone(self):
        skip = {".git"}
        left = []
        for path in ROOT.rglob("*"):
            if not path.is_file() or skip & set(path.relative_to(ROOT).parts) or path.suffix in {".so", ".gz", ".png", ".webp", ".woff2"}:
                continue
            if path.resolve() == Path(__file__).resolve():
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            if OLD_EDGENET_GENESIS in text or OLD_EDGENET_GENESIS[:8] in text:
                left.append(str(path.relative_to(ROOT)))
        self.assertEqual(left, [])


if __name__ == "__main__":
    unittest.main()
