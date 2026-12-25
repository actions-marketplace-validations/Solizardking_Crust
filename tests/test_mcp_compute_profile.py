import unittest
from studio import toolchain

class ComputeProfileTests(unittest.TestCase):
    def test_example_profile_matches_compiled_artifact(self):
        target = "sbpf-counter"
        src = toolchain.example(target)["source"]
        compiled = toolchain.call_tool("crust_compile", {"target": target, "source": src})
        profile = toolchain.call_tool("crust_compute_profile", {"target": target})
        self.assertTrue(profile["ok"])
        self.assertEqual(profile["sha256"], compiled["sha256"])
        self.assertEqual(profile["size_bytes"], compiled["size_bytes"])
        self.assertEqual(profile["instruction_count"], 19)
        self.assertEqual((profile["static_cu"]["min"], profile["static_cu"]["max"]), (4, 19))
        self.assertNotIn("elf_base64", profile)

    def test_refuses_arbitrary_source_and_unknown_targets(self):
        for args in ({"target": "file:///tmp/anything"}, {"target": "sbpf-counter", "source": "x"}):
            with self.assertRaises(ValueError):
                toolchain.call_tool("crust_compute_profile", args)
