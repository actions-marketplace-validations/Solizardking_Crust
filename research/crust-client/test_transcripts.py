import tempfile
from pathlib import Path
import unittest

from transcripts import candidate, canonical, compare, fingerprint, reference


class TranscriptTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.c = Path(self.temp.name) / "client.json"
        self.r = Path(self.temp.name) / "reference.json"
        self.c.write_bytes(canonical(candidate()))
        self.r.write_bytes(canonical(reference()))

    def run_compare(self):
        return compare(self.c, self.r, fingerprint(self.c.read_bytes()),
                       fingerprint(self.r.read_bytes()))

    def test_match(self):
        self.assertEqual(self.run_compare(), 6)

    def test_bad_pin(self):
        with self.assertRaises(ValueError):
            compare(self.c, self.r, "0" * 64, fingerprint(self.r.read_bytes()))

    def test_different_state_even_with_new_pin(self):
        other = reference()
        other["steps"][0]["saved"] = 59
        self.r.write_bytes(canonical(other))
        with self.assertRaisesRegex(ValueError, "divergence"):
            self.run_compare()

    def test_missing_transition(self):
        other = reference()
        other["steps"].pop()
        self.r.write_bytes(canonical(other))
        with self.assertRaisesRegex(ValueError, "transitions"):
            self.run_compare()


if __name__ == "__main__":
    unittest.main()
