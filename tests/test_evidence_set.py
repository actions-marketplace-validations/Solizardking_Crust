"""A set of evidence never says more than was checked. Anything missing, unknown or altered is refused or shown."""
import copy
import json
import os
import unittest
from importlib.util import find_spec
from pathlib import Path

from prover.engine import find_lean
from verify import evidence_set as es

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "examples/evidence-set/agent_budget.json"
MODEL = "examples/evidence-set/AgentBudget.lean"


class FormatTest(unittest.TestCase):
    def setUp(self):
        self.raw = FILE.read_bytes()
        self.data = es.load(self.raw)

    def test_the_example_is_canonical_and_order_does_not_matter(self):
        other = copy.deepcopy(self.data)
        other["rows"].reverse()
        for row in other["rows"]:
            row["obligations"].reverse()
        self.assertEqual(es.canonical(other), self.raw)

    def test_model_and_program_stay_apart(self):
        self.assertEqual({r["kind"] for r in self.data["rows"]}, set(es.KINDS))
        self.assertIn("There is no overall verdict", es.show(self.data))
        self.assertNotIn("status", self.data)

    def test_incomplete_or_unknown_evidence_is_refused(self):
        def change(at, value, drop=False):
            data = copy.deepcopy(self.data)
            node = data
            for k in at[:-1]:
                node = node[k]
            if drop:
                del node[at[-1]]
            else:
                node[at[-1]] = value
            return data
        exe, model = 0, 1
        self.assertEqual([r["kind"] for r in self.data["rows"]], ["executable", "model"])
        ob = ("rows", exe, "obligations")
        bad = {
            "other schema": change(("schema",), "crust/evidence-set/v9"),
            "extra field": change(("verified",), True),
            "no rows": change(("rows",), []),
            "row field missing": change(("rows", exe, "assumptions"), None, drop=True),
            "no assumptions": change(("rows", exe, "assumptions"), []),
            "no obligations": change(ob, []),
            "unknown verdict": change((*ob, 0, "verdict"), "verified"),
            "not run, no reason": change((*ob, 0, "verdict"), "not_run"),
            "proved with a reason": change((*ob, 0, "reason"), "almost"),
            "same id twice": change((*ob, 1, "id"), self.data["rows"][exe]["obligations"][0]["id"]),
            "program without bytes": change(("rows", exe, "artifact"), None),
            "model with bytes": change(("rows", model, "artifact"), self.data["rows"][exe]["artifact"]),
            "model called executable": change(("rows", model, "kind"), "executable"),
            "wider scope": change(("rows", model, "scope"), es.KINDS["executable"]),
            "size is true": change(("rows", exe, "artifact", "bytes"), True),
            "path outside": change(("rows", exe, "source", "path"), "../secret"),
            "absolute path": change(("rows", exe, "source", "path"), "/etc/passwd"),
            "path is a list": change(("rows", exe, "source", "path"), []),
            "verdict is a list": change((*ob, 0, "verdict"), []),
            "kind is a list": change(("rows", exe, "kind"), []),
            "short hash": change(("rows", exe, "source", "sha256"), "ab"),
        }
        for name, data in bad.items():
            with self.subTest(name):
                self.assertTrue(es.problems(data))
                with self.assertRaises(ValueError):
                    es.canonical(data)

    def test_only_the_canonical_bytes_load(self):
        for raw in (self.raw + b"\n", json.dumps(self.data).encode(), b"[]", b"{", b"\xff", b"[" * 100_000,
                    self.raw.replace(b'{\n "rows"', b'{\n "schema": "x",\n "rows"', 1)):
            with self.subTest(raw[:20]), self.assertRaises(ValueError):
                es.load(raw)

    def test_unresolved_is_shown_and_never_counted(self):
        self.data["rows"][1]["obligations"][0].update(verdict="unresolved", reason="ran out of time")
        text = es.show(es.load(es.canonical(self.data)))
        self.assertIn("MODEL: 1 of 2 proved", text)
        self.assertIn("ran out of time", text)


@unittest.skipUnless(find_spec("z3"), "needs z3-solver")
class ProgramTest(unittest.TestCase):
    def test_the_program_row_is_reproduced(self):
        data = es.load(FILE.read_bytes())
        data["rows"] = data["rows"][:1]
        self.assertEqual(es.again(data), [])
        data["rows"][0]["artifact"]["sha256"] = "0" * 64
        data["rows"][0]["obligations"].pop()
        self.assertEqual([w.split(": ")[1] for w in es.again(data)], ["artifact differs", "obligations differs"])


@unittest.skipUnless(os.environ.get("CRUST_LEAN") or find_lean(), "needs Lean")
class ModelTest(unittest.TestCase):
    def test_the_model_row_is_reproduced(self):
        data = es.load(FILE.read_bytes())
        data["rows"] = data["rows"][1:]
        self.assertEqual(es.again(data), [])

    def test_a_missing_theorem_is_unresolved(self):
        row = es.model_row(MODEL, ["spent_never_passes_the_limit", "not_there"])
        self.assertEqual([o["verdict"] for o in row["obligations"]], ["proved", "unresolved"])


if __name__ == "__main__":
    unittest.main()
