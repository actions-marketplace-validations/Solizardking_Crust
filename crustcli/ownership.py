"""Experimental affine resource checker for an isolated lexical DSL.

The inferred regions are lexical block extents. No reference escape, aliases,
control-flow joins, FFI, heap layout, or runtime code generation are admitted.
"""
import json
import re
from dataclasses import dataclass
from compiler.errors import CompileError
from .ownership_model import State, next_state

TOKEN = re.compile(r"//[^\n]*|\s+|[A-Za-z_][A-Za-z_0-9]*|[{};]")
KEYWORDS = {"own", "move", "use", "drop", "borrow", "mut", "as", "scope"}


@dataclass
class Owner:
    region: int
    state: State = State()

    @property
    def available(self):
        return self.state.live

    @property
    def readers(self):
        return self.state.readers

    @property
    def writer(self):
        return self.state.writer

    def transition(self, op):
        result = next_state(self.state, op)
        if result is None:
            raise CompileError("resource transition is not permitted: " + op)
        self.state = result


@dataclass
class Loan:
    owner: Owner
    mutable: bool
    region: int


class Checker:
    def __init__(self, source):
        self.tokens = []
        self.positions = []          # 1-based (line, column) of each token
        self.at = (1, 1)             # where a diagnostic raised now should point
        pos, line, start = 0, 1, 0
        for token in TOKEN.finditer(source):
            if token.start() != pos:
                break
            pos = token.end()
            val = token.group()
            if not val.isspace() and not val.startswith("//"):
                self.tokens.append(val)
                self.positions.append((line, token.start() - start + 1))
            if "\n" in val:
                line += val.count("\n")
                start = token.start() + val.rindex("\n") + 1
        self.end = (line, pos - start + 1)
        if pos != len(source):
            raise CompileError("unrecognized ownership syntax", *self.end)
        self.index = 0
        self.frames = []
        self.regions = []
        self.events = []
        self.names = {}

    def take(self):
        if self.index == len(self.tokens):
            self.at = self.end
            raise CompileError("unexpected end of ownership input")
        token, self.at = self.tokens[self.index], self.positions[self.index]
        self.index += 1
        return token

    def expect(self, token):
        before = self.at
        if self.take() != token:
            raise CompileError("expected " + token)
        self.at = before             # keep pointing at the name or operation being checked

    def name(self):
        token = self.take()
        if token in KEYWORDS or not token.isidentifier():
            raise CompileError("expected an identifier")
        return token

    def bind(self, name, value):
        if name in self.names:
            raise CompileError("duplicate active binding " + name)
        self.names[name] = value
        self.frames[-1].append(name)

    def lookup(self, name):
        if name not in self.names:
            raise CompileError("unknown or out-of-scope binding " + name)
        return self.names[name]

    def available(self, name):
        value = self.lookup(name)
        if not isinstance(value, Owner) or not value.available:
            raise CompileError("expected an available owner: " + name)
        return value

    def event(self, action, name, **extra):
        self.events.append(dict(action=action, name=name, region=self.regions[-1], **extra))

    def block(self, loan=None):
        self.expect("{")
        region = len(self.events) + 1
        self.frames.append([])
        self.regions.append(region)
        self.event("enter", "")
        if loan:
            name, value, mutable = loan
            value.transition("exclusive" if mutable else "shared")
            self.bind(name, Loan(value, mutable, region))
            self.event("borrow", name, mode="mutable" if mutable else "shared")
        while self.index < len(self.tokens) and self.tokens[self.index] != "}":
            op = self.take()
            if op == "own":
                name = self.name()
                self.expect(";")
                self.bind(name, Owner(region))
                self.event("own", name)
            elif op in {"move", "drop"}:
                name = self.name()
                obj = self.available(name)
                if obj.readers or obj.writer:
                    raise CompileError("cannot consume a borrowed owner: " + name)
                if op == "move":
                    self.expect("as")
                    dest = self.name()
                    self.bind(dest, Owner(region))
                    self.event("move", name, destination=dest)
                else:
                    self.event("drop", name)
                self.expect(";")
                obj.transition("consume")
            elif op == "use":
                name = self.name()
                obj = self.lookup(name)
                if isinstance(obj, Owner) and (not obj.available or obj.writer):
                    raise CompileError("owner is unavailable: " + name)
                self.expect(";")
                self.event("use", name)
            elif op == "scope":
                self.block()
            elif op == "borrow":
                mutable = self.index < len(self.tokens) and self.tokens[self.index] == "mut"
                if mutable:
                    self.take()
                name = self.name()
                obj = self.available(name)
                if obj.writer or (mutable and obj.readers):
                    raise CompileError("conflicting lexical borrow: " + name)
                self.expect("as")
                alias = self.name()
                self.block((alias, obj, mutable))
            else:
                raise CompileError("unsupported ownership operation: " + op)
        self.expect("}")
        for name in reversed(self.frames.pop()):
            value = self.names.pop(name)
            if isinstance(value, Loan):
                value.owner.transition("endExclusive" if value.mutable else "endShared")
                self.event("end-loan", name)
            elif value.available:
                value.transition("consume")
                self.event("implicit-drop", name)
        self.event("exit", "")
        self.regions.pop()

    def check(self):
        try:
            self.block()
            if self.index != len(self.tokens):
                self.at = self.positions[self.index]
                raise CompileError("trailing ownership input")
        except CompileError as exc:
            if exc.line is None:
                exc.line, exc.col = self.at
            raise
        return {"schema": "crust/lexical-ownership-preview/v1", "regions": self.events,
                "scope": "straight-line lexical resource model", "formal_proof": False,
                "codegen": False, "full_lifetime_inference": False}


def check(source):
    return Checker(source).check()


def run(args):
    import sys
    try:
        result = check(args.source.read_text(encoding="utf-8"))
    except CompileError as exc:
        print(exc.format(str(args.source)), file=sys.stderr)
        return 2
    except (OSError, UnicodeError) as exc:
        print("crust: " + str(exc), file=sys.stderr)
        return 3
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0
