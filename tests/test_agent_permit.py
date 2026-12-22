import hashlib
import json
import struct
import unittest
from importlib.util import find_spec

from compiler import sbpf_agent_permit as P
from compiler.errors import CompileError
from compiler.sbpf_finance_wide import elf
from native.agent_permit import DAY, PROOF, RECEIPT, SPEC, expected, key, note

SOURCE = SPEC.read_text(encoding="utf-8")
NOW = 1_800_000_000


def case(**change):
    """A permitted request, in Metaplex's layouts, without needing Metaplex's code."""
    owner, delegate, agent = key("t-owner"), key("t-delegate"), key("t-agent")
    out = {"delegate": delegate, "signer": "t-delegate", "signed": True,
           "record": {"key": key("t-record"), "program": P.TOOLS_PROGRAM, "lamports": 1_614_720,
                      "data": bytes([2, 254]) + bytes(6) + key("t-profile") + delegate + agent},
           "agent": {"key": agent, "program": P.CORE_PROGRAM, "data": bytes([1]) + owner + bytes([0]) + bytes(9)},
           "note": {"key": key("t-note"), "program": key("permit-program"), "data": note(agent, delegate, owner, NOW + DAY)}}
    for name, value in change.items():
        if isinstance(value, dict):
            out[name].update(value)
        else:
            out[name] = value
    return out


def cases():
    full = case()
    data, agent, text = full["record"]["data"], full["agent"]["data"], full["note"]["data"]
    yield 0, full
    yield 0, case(note={"data": text[:104] + (NOW + 1).to_bytes(8, "little")})
    yield 6006, case(note={"data": text[:104] + NOW.to_bytes(8, "little")})
    yield 6006, case(note={"data": text[:104] + bytes(8)})
    yield 6000, case(record={"data": b"", "program": bytes(32)})
    yield 6000, case(record={"data": bytes([1]) + data[1:]})
    yield 6000, case(record={"program": P.CORE_PROGRAM})
    yield 6001, case(record={"data": data[:103] + bytes([data[103] ^ 1])})
    yield 6002, case(record={"data": data[:40] + bytes([data[40] ^ 1]) + data[41:]})
    yield 6003, case(signed=False)
    yield 6004, case(note={"data": b"X" + text[1:]})
    yield 6004, case(note={"program": P.TOOLS_PROGRAM})
    yield 6005, case(agent={"data": bytes([1]) + key("t-buyer") + agent[33:]})
    yield 1, case(record={"data": data + b"\0"})
    yield 1, case(agent={"program": P.TOOLS_PROGRAM})
    yield 1, case(agent={"data": agent[:42]})
    yield 1, case(agent={"data": bytes([5]) + agent[1:]})


class AgentPermit(unittest.TestCase):
    @unittest.skipUnless(find_spec("solders"), "solders is not installed")
    def test_cases_match_the_written_rule(self):
        for want, c in cases():
            self.assertEqual(expected(c, NOW), want)

    def test_program_in_litesvm(self):
        try:
            from native.agent_permit import Lite
            lite = Lite(P.compile_agent_permit(SOURCE), NOW)
        except ImportError:
            self.skipTest("solders is not installed")
        for want, c in cases():
            code, _, same = lite.run(c)
            self.assertEqual((code, same), (want, True))

    def test_receipts_describe_this_program(self):
        receipt = json.loads(RECEIPT.read_text(encoding="utf-8"))
        digest = hashlib.sha256(P.compile_agent_permit(SOURCE)).hexdigest()
        self.assertEqual((receipt["binary"][0]["sha256"], receipt["binary_proof"]["elf_sha256"]), (digest, digest))
        self.assertEqual(receipt["crust"]["sources"][SPEC.name], hashlib.sha256(SOURCE.encode()).hexdigest())
        self.assertEqual([len(r["cases"]) for r in receipt["runtimes"]], [12, 12])
        self.assertTrue(PROOF.is_file())
        rows = {r["case"]: r for r in receipt["runtimes"][0]["cases"]}
        for name in ("grant expired a day ago", "agent sold after the grant"):   # what the check adds to Core
            self.assertEqual((rows[name]["metaplex_core"], rows[name]["crust_check"]), ("approves", "refuses"))

    def test_changed_signature_is_refused(self):
        with self.assertRaises(CompileError):
            P.compile_agent_permit(SOURCE.replace("setByOwner: bool", "setByOwner: u64"))


class AgentPermitProof(unittest.TestCase):
    def setUp(self):
        try:
            from verify import agent_permit
        except ImportError:
            self.skipTest("z3-solver is not installed")
        self.verify = agent_permit

    def test_program_is_proved(self):
        result = self.verify.prove(SOURCE, P.compile_agent_permit(SOURCE))["result"]
        self.assertEqual((result["status"], result["paths_by_exit_code"]["0"]), ("proved", 1))

    def test_edited_rules_are_refuted(self):
        image = P.compile_agent_permit(SOURCE)
        for old, new in (("now >= expiresAt", "now > expiresAt"), ("if !recordLive { 6000 }", "if !recordLive { 6001 }"),
                         ("else if !setByOwner { 6005 }", ""),
                         ("else if !forThisAgent { 6001 }\n    else if !forThisDelegate { 6002 }",
                          "else if !forThisDelegate { 6002 }\n    else if !forThisAgent { 6001 }")):
            self.assertEqual(SOURCE.count(old), 1, old)
            with self.assertRaises(self.verify.Unproved):
                self.verify.prove(SOURCE.replace(old, new), image)

    def test_edited_program_is_refuted(self):
        image = P.compile_agent_permit(SOURCE)
        body = image[120:]
        rows = [struct.unpack_from("<BBhi", body, 8 * k) for k in range(len(body) // 8)]
        for k, (op, regs, off, imm) in enumerate(rows):
            changed = None
            if op == 0x55 and off > 0 and imm in (4, 255, 112, 104):        # a shape check
                changed = struct.pack("<BBhi", op, regs, off, imm + 1)
            elif op == 0xa7 and imm == 2:                                   # the record kind
                changed = struct.pack("<BBhi", op, regs, off, 1)
            if changed:
                with self.assertRaises(self.verify.Unproved, msg=k):
                    self.verify.prove(SOURCE, elf(body[:8 * k] + changed + body[8 * k + 8:]))


if __name__ == "__main__":
    unittest.main()
