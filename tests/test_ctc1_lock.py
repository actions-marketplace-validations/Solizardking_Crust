"""The CTC1 benchmark lock must track the sources it pins."""
import json, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path("benchmarks/ctc1-pinocchio")))
import check_lock  # noqa: E402

from compiler.sbpf_token import compile_token  # noqa: E402
import hashlib  # noqa: E402

HERE = Path("benchmarks/ctc1-pinocchio")


class Ctc1Lock(unittest.TestCase):
    def setUp(self):
        self.work = json.loads((HERE / "workload-v1.json").read_text())
        self.env = json.loads((HERE / "environment-v1.json").read_text())

    def test_pinned_inputs_unchanged(self):
        for rel, digest in self.env["input_digests"].items():
            self.assertEqual(check_lock.sha(rel), digest, f"{rel} changed: cut workload-v2")

    def test_crust_image_matches_lock(self):
        elf = compile_token(Path("stdlib/token.crust").read_text())
        self.assertEqual(len(elf), self.work["artifacts"]["crust"]["elf_bytes"])
        self.assertEqual(hashlib.sha256(elf).hexdigest(), self.work["artifacts"]["crust"]["elf_sha256"])

    def test_verdict_parity_locked(self):
        vs = {a["verdict_sha256"] for a in self.work["artifacts"].values()}
        self.assertEqual(vs, {self.work["verdict_sha256"]})

    def test_crust_replay_matches_lock(self):
        try:
            import solders  # noqa: F401
        except ImportError:
            self.skipTest("solders not installed")
        from native.token_replay import replay
        cases = replay(compile_token(Path("stdlib/token.crust").read_text()))["cases"]
        lock = self.work["artifacts"]["crust"]
        self.assertEqual(check_lock.outcome_digest(cases), lock["outcome_sha256"])
        self.assertEqual(check_lock.verdict_digest(cases), self.work["verdict_sha256"])


if __name__ == "__main__":
    unittest.main()
