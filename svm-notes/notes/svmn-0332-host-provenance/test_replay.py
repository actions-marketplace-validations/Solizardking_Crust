"""Parser controls. No compiler, repository or network access required."""
import copy
import json
import unittest

import replay as r


class Reader(unittest.TestCase):
    def setUp(self):
        self.source = b"test\n"
        self.rows = {
            key: {"source": r.describe(self.source + suffix), "object": r.describe(b"abc")}
            for key, suffix in (("first", b""), ("repeat", b""), ("comment", r.COMMENT))
        }
        self.record = {
            "schema": r.SCHEMA, "source_commit": "1" * 40, "builds": self.rows,
            "toolchain": {"version": "fixture", "target": "local",
                          "compiler_sha256": "2" * 64, "arguments": r.FLAGS.copy()},
        }

    def test_key_order_irrelevant(self):
        left = json.dumps(self.record).encode()
        right = json.dumps(self.record, sort_keys=True).encode()
        self.assertNotEqual(left, right)
        self.assertEqual(r.decode(left), r.decode(right))
        r.validate(r.decode(right), self.source)

    def test_duplicate_names_at_any_depth(self):
        for data in (b'{"a": 1, "a": 1}', b'{"a": [{"b": 1, "b": 2}]}',
                     br'{"toolchain":{"target":1,"t\u0061rget":2}}'):
            with self.subTest(data=data), self.assertRaisesRegex(ValueError, "duplicate field"):
                r.decode(data)

    def test_reject_noninteger_and_nonfinite_numbers(self):
        for data in (b"1.0", b"1e0", b"NaN", b"Infinity", b"-Infinity"):
            with self.subTest(data=data), self.assertRaises(ValueError):
                r.decode(data)

    def test_wrong_schema_or_revision(self):
        for key, value in (("schema", r.SCHEMA + "0"), ("source_commit", "z" * 40)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                r.validate({**self.record, key: value}, self.source)

    def test_unknown_or_missing_field(self):
        with self.assertRaises(ValueError):
            r.validate({**self.record, "other": True}, self.source)
        del self.rows["repeat"]
        with self.assertRaises(ValueError):
            r.validate(self.record, self.source)

    def test_malformed_object(self):
        obj = self.rows["repeat"]["object"]
        for key, value in (("bytes", True), ("bytes", -1), ("bytes", 0),
                           ("sha256", "0" * 63), ("sha256", "g" * 64)):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.rows["repeat"]["object"] = {**obj, key: value}
                r.validate(self.record, self.source)

    def test_matching_objects_cannot_hide_wrong_source(self):
        self.rows["comment"] = copy.deepcopy(self.rows["first"])
        with self.assertRaisesRegex(ValueError, "comment: source mismatch"):
            r.validate(self.record, self.source)

    def test_negative_result_is_representable(self):
        self.rows["repeat"]["object"] = r.describe(b"different object")
        r.validate(self.record, self.source)
        self.assertNotEqual(self.rows["first"], self.rows["repeat"])

    def test_fixed_build_arguments(self):
        self.record["toolchain"]["arguments"].append("-g")
        with self.assertRaisesRegex(ValueError, "compilation arguments"):
            r.validate(self.record, self.source)


if __name__ == "__main__":
    unittest.main()
