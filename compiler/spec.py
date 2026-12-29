"""Chain-spec declarations: the toolchain layer of the Crust compiler.

A `.crust` chain spec names one chain, optional helper functions (the
existing function layer), and proof obligations stated as Lean
propositions over that chain's execution model (see `chains/`):

    spec <name> {
      chain solana;
      fn helper(x: u64) -> u64 { x }
      obligation <name> {
        statement: "<Lean proposition over the chain model>";
        proof: "<Lean tactic script>";        // optional
        fidelity: model-level;                 // optional; the only
                                               // label this compiler
                                               // will mint
      }
    }

Statements and proof scripts are carried as string literals: the
compiler does not parse Lean, it transports the proposition verbatim
(hash-pinned into the obligations manifest) to the kernel check. The
fidelity discipline is enforced here: a spec may only claim
`model-level` fidelity. `fixture` and `bytecode` labels are refused —
the compiler never mints a fidelity label the pipeline cannot back.
"""
import re
from dataclasses import dataclass, field

from . import ast_nodes as A
from .errors import CompileError
from .lexer import KEYWORDS, tokenize
from .parser import Parser

CHAINS = ("solana", "bitcoin", "ethereum", "zcash", "cardano")
# Cross-domain composite models (chains.MODELS): model-proof targets only.
MODEL_TARGETS = ("solana_zcash_bridge", "solana_zcash_bridge_v2")
FIDELITY_MODEL = "model-level"
_IDENT = re.compile(r"[a-zA-Z][a-zA-Z0-9_]*")


@dataclass
class Obligation:
    name: str = ""
    statement: str = ""
    proof: str = None            # tactic script, or None (automation)
    fidelity: str = FIDELITY_MODEL
    line: int = 0
    col: int = 0


@dataclass
class SpecDecl:
    name: str = ""
    chain: str = ""
    helpers: list = field(default_factory=list)      # [A.FnDecl]
    obligations: list = field(default_factory=list)  # [Obligation]
    line: int = 0
    col: int = 0


class SpecParser(Parser):
    """Parses one spec declaration; helper fns reuse the fn parser."""
    fixed_bytes = False  # chain spec lowering has no fixed-byte-array semantics

    def parse_spec(self):
        kw = self.expect_ident("spec")
        name_tok = self.expect_ident()
        if name_tok.text in KEYWORDS:
            raise CompileError(f"spec name {name_tok.text!r} is a reserved word",
                               name_tok.line, name_tok.col)
        spec = SpecDecl(name=name_tok.text, line=kw.line, col=kw.col)
        self.expect_punct("{")
        # chain field, fixed first position (mirrors the policy grammar)
        self.expect_ident("chain")
        chain_tok = self.expect_ident()
        if chain_tok.text not in CHAINS + MODEL_TARGETS:
            raise CompileError(
                f"unknown chain {chain_tok.text!r} (expected one of "
                f"{list(CHAINS)} or model {list(MODEL_TARGETS)})",
                chain_tok.line, chain_tok.col)
        spec.chain = chain_tok.text
        self.expect_punct(";")
        seen_obligations = set()
        while not self.at_punct("}"):
            if self.peek().kind == "EOF":
                t = self.peek()
                raise CompileError("unterminated spec block", t.line, t.col)
            if self.at_ident("fn"):
                spec.helpers.append(self.parse_fn())
            elif self.at_ident("obligation"):
                ob = self._parse_obligation()
                if ob.name in seen_obligations:
                    raise CompileError(f"duplicate obligation {ob.name!r}",
                                       ob.line, ob.col)
                seen_obligations.add(ob.name)
                spec.obligations.append(ob)
            else:
                t = self.peek()
                raise CompileError(
                    f"expected 'fn' or 'obligation' in spec, found {t.text!r}",
                    t.line, t.col)
        self.expect_punct("}")
        if self.peek().kind != "EOF":
            t = self.peek()
            raise CompileError(
                f"unexpected content after spec declaration: {t.text!r}",
                t.line, t.col)
        if not spec.obligations:
            raise CompileError(
                f"spec {spec.name!r} declares no obligations",
                spec.line, spec.col)
        return spec

    def _parse_obligation(self):
        kw = self.expect_ident("obligation")
        name_tok = self.expect_ident()
        if not _IDENT.fullmatch(name_tok.text) or name_tok.text in KEYWORDS:
            raise CompileError(
                f"invalid obligation name {name_tok.text!r} (must be a "
                "plain identifier; it becomes a Lean theorem name)",
                name_tok.line, name_tok.col)
        ob = Obligation(name=name_tok.text, line=kw.line, col=kw.col)
        self.expect_punct("{")
        seen = set()
        while not self.at_punct("}"):
            field_tok = self.expect_ident()
            if field_tok.text in seen:
                raise CompileError(
                    f"duplicate obligation field {field_tok.text!r}",
                    field_tok.line, field_tok.col)
            seen.add(field_tok.text)
            self.expect_punct(":")
            if field_tok.text == "statement":
                ob.statement = self._string_value("statement")
            elif field_tok.text == "proof":
                ob.proof = self._string_value("proof")
            elif field_tok.text == "fidelity":
                ob.fidelity = self._fidelity_value(field_tok)
            else:
                raise CompileError(
                    f"unknown obligation field {field_tok.text!r} "
                    "(expected statement, proof or fidelity)",
                    field_tok.line, field_tok.col)
            self.expect_punct(";")
        self.expect_punct("}")
        if not ob.statement.strip():
            raise CompileError(
                f"obligation {ob.name!r} has no statement", ob.line, ob.col)
        return ob

    def _string_value(self, field):
        t = self.peek()
        if t.kind != "STRING":
            raise CompileError(
                f"obligation field {field!r} expects a string literal",
                t.line, t.col)
        self.next()
        return t.value

    def _fidelity_value(self, field_tok):
        first = self.expect_ident()
        value = first.text
        if self.at_punct("-"):
            self.next()
            value += "-" + self.expect_ident().text
        if value != FIDELITY_MODEL:
            raise CompileError(
                f"fidelity {value!r} refused: chain specs are "
                f"{FIDELITY_MODEL!r} — the compiler never mints a "
                "fixture or bytecode fidelity label for a model spec",
                field_tok.line, field_tok.col)
        return value


def parse_spec_source(source: str) -> SpecDecl:
    return SpecParser(tokenize(source)).parse_spec()


def is_spec_source(source: str) -> bool:
    """True when the source's first token is the `spec` keyword."""
    try:
        toks = tokenize(source)
    except CompileError:
        return False
    return len(toks) > 1 and toks[0].kind == "IDENT" and toks[0].text == "spec"


def check_spec(spec: SpecDecl):
    """Type-check a spec's helper functions with the existing checker."""
    from .typecheck import check_module
    if spec.helpers:
        check_module(A.Module(items=list(spec.helpers)))
    return spec
