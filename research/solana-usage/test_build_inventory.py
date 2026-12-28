"""Offline tests. Run from the repository root:

    python3 -B -m unittest discover -s research/solana-usage -v
"""
import csv
import io
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import build_inventory as b

A = "Synthetic" + "1" * 26 + "aaaaaa"
B = "Synthetic" + "1" * 26 + "bbbbbb"
HEADER = "label,program_id,basis,source\n"


def page(n=55, **override):
    """Synthetic leaderboard text in the layout copied from the page."""
    out = ["Total 999 records", "7D", "30D", "No", "Program name"]
    for rank in range(1, n + 1):
        total = 2000 * (100 - rank)
        row = {"label": f"Synthetic {rank}", "total": f"{total:,}",
               "success": f"{total // 2:,}", "rate": "50%"}
        if rank == 7:
            row.update(override)
        out += [str(rank), *(["image"] if rank % 2 else []), row["label"], row["total"],
                row["success"], row["rate"], "1,234", "0.5%", "$1,000.5"]
    return "\n".join(out) + "\nShow\n\n40\nper page\n"


class Leaderboard(unittest.TestCase):
    def test_parses_layout(self):
        rows = b.load_leaderboard(page())
        self.assertEqual(len(rows), 55)
        self.assertEqual(rows[1], {"rank": 2, "label": "Synthetic 2", "transactions": 196000,
                                   "successful_transactions": 98000,
                                   "interaction_volume_usd": "1000.5"})

    def test_rejects_bad_rows(self):
        cases = {
            "success rate": {"rate": "49%"},
            "not sorted": {"total": "900,000", "success": "450,000"},
            "not readable": {"total": "18,60"},
            "duplicate": {"label": "Synthetic 6"},
        }
        for message, override in cases.items():
            with self.subTest(message), self.assertRaisesRegex(ValueError, message):
                b.load_leaderboard(page(**override))

    def test_rejects_short_list(self):
        with self.assertRaisesRegex(ValueError, "at least 50"):
            b.load_leaderboard(page(49))


class Addresses(unittest.TestCase):
    def check(self, message, *lines):
        with self.assertRaisesRegex(ValueError, message):
            b.load_addresses(HEADER + "\n".join(lines), {A: {}})

    def test_accepts_each_basis(self):
        out = b.load_addresses(HEADER + f"One,{A},confirmed_program,x\n"
                               f"Synthebbbbbb,{B},short_address,x\nThree,,pending,\n", {A: {}})
        self.assertIsNone(out["Three"]["program_id"])
        self.assertEqual(out["Synthebbbbbb"]["program_id"], B)

    def test_rejects_bad_entries(self):
        self.check("short form", f"Synthebbbbbc,{B},short_address,x")
        self.check("not in", f"Other,{B},confirmed_program,x")
        self.check("no address", f"Other,{B},pending,")
        self.check("full address", "Other,Synthe,third_party_label,x")
        self.check("unknown basis", f"Other,{B},guess,x")
        self.check("two labels", f"X,{B},third_party_label,x", f"Y,{B},third_party_label,x")


class Registry(unittest.TestCase):
    def setUp(self):
        self.doc = json.loads(b.REGISTRY.read_text(encoding="utf-8"))

    def check(self, message):
        with self.assertRaisesRegex(ValueError, message):
            b.load_registry(json.dumps(self.doc))

    def test_committed_registry_is_valid(self):
        self.assertEqual(len(b.load_registry(json.dumps(self.doc))), 23)

    def test_rejects_duplicate(self):
        self.doc["programs"].append(self.doc["programs"][0])
        self.check("duplicate")

    def test_rejects_unpinned_repository(self):
        next(p for p in self.doc["programs"] if p["repository"])["revision"] = "main"
        self.check("pinned revision")

    def test_rejects_missing_evidence(self):
        self.doc["programs"][0]["address_stated_in"] = ""
        self.check("missing address_stated_in")


class Sampling(unittest.TestCase):
    def test_finds_known_step(self):
        values = [round(k * 1234.56) for k in (35, 36, 37, 41, 76, 790, 12866)]
        self.assertAlmostEqual(b.sampling_step(values), 1234.56, delta=0.05)

    def test_exact_counts_have_no_large_step(self):
        self.assertIsNone(b.sampling_step([582331, 599003, 615607, 700001, 1264483, 214062497]))


class Fixture(unittest.TestCase):
    def setUp(self):
        self.table, self.receipt = b.build(b.FIXTURE, b.FIXTURE / "programs.json")
        self.rows = list(csv.DictReader(io.StringIO(self.table)))

    def test_replay_matches_committed_outputs(self):
        self.assertEqual((b.FIXTURE / "expected_inventory.csv").read_text(encoding="utf-8"), self.table)
        self.assertEqual((b.FIXTURE / "expected_receipt.json").read_text(encoding="utf-8"),
                         b.as_json(self.receipt))

    def test_table_shape(self):
        self.assertEqual([int(r["rank"]) for r in self.rows], list(range(1, 51)))
        for row in self.rows:
            self.assertEqual(row["identity"] == "confirmed", bool(row["docs"]))
            self.assertRegex(row["program_id"], "^Synthetic1+")

    def test_missing_core_programs_are_reported(self):
        self.assertEqual(self.receipt["confirmed_programs_missing_from_ranking"],
                         ["Synthetic core A", "Synthetic core B"])

    def test_missing_label_is_rejected(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder)
        for name in (b.LEADERBOARD, b.CROSSCHECK, b.ADDRESSES):
            shutil.copy(b.FIXTURE / name, folder / name)
        path = folder / b.ADDRESSES
        path.write_text("\n".join(path.read_text().splitlines()[:-1]) + "\n")
        with self.assertRaisesRegex(ValueError, "exactly the ranked labels"):
            b.build(folder, b.FIXTURE / "programs.json")


class NoThirdPartyData(unittest.TestCase):
    def test_snapshot_receipt_has_only_public_fields(self):
        receipt = json.loads(b.SNAPSHOT_RECEIPT.read_text(encoding="utf-8"))
        self.assertEqual(set(receipt), set(b.PUBLIC_FIELDS))
        self.assertEqual(receipt["identities_confirmed"] + receipt["identities_unconfirmed"], 50)

    def test_local_folder_is_ignored_by_git(self):
        try:
            tracked = subprocess.run(["git", "ls-files", "--", "local"], cwd=b.HERE,
                                     capture_output=True, text=True, check=True).stdout
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("not a Git checkout")
        self.assertEqual(tracked, "")
        self.assertIn("local/", (b.HERE / ".gitignore").read_text().splitlines())


if __name__ == "__main__":
    unittest.main()
