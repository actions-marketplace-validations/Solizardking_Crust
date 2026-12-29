"""AST nodes for Crust. Every node carries the position of its first token."""
from dataclasses import dataclass, field


@dataclass
class Node:
    line: int = 0
    col: int = 0
    typ: str = None  # filled in by the type checker


@dataclass
class Module(Node):
    items: list = field(default_factory=list)


@dataclass
class PolicyDecl(Node):
    name: str = ""
    chain: str = ""          # e.g. "solana.edgenet"
    asset: str = ""          # e.g. "sol"
    amount_raw: str = ""     # literal as written
    amount: int = 0
    recipient: str = ""      # "quote"
    finality: str = ""       # "finalized"
    pq_signature: str = ""   # none | pq_required
    encryption: str = ""     # none | aead_required | pq_aead_required
    boundary: str = ""       # public_fixture | isolated
    bind: str = ""           # "request"


@dataclass
class FnDecl(Node):
    name: str = ""
    params: list = field(default_factory=list)   # [(name, type_name)]
    ret_type: str = ""
    body: object = None                          # Block


@dataclass
class Block(Node):
    stmts: list = field(default_factory=list)
    tail: object = None                          # final expression or None


@dataclass
class Let(Node):
    name: str = ""
    type_ann: str = None
    expr: object = None


@dataclass
class Return(Node):
    expr: object = None


@dataclass
class ExprStmt(Node):
    expr: object = None


@dataclass
class If(Node):
    cond: object = None
    then: object = None      # Block
    otherwise: object = None  # Block or If or None


@dataclass
class Match(Node):
    scrut: object = None
    arms: list = field(default_factory=list)     # [(Pattern, expr)]


@dataclass
class Pattern(Node):
    kind: str = ""           # "lit" | "wildcard" | "binding"
    value: object = None     # literal value for kind == "lit"
    name: str = None         # for kind == "binding"


@dataclass
class Compare(Node):
    first: object = None
    ops: list = field(default_factory=list)      # [(op, expr)] one or more


@dataclass
class BinOp(Node):
    op: str = ""             # && || + - * / %
    left: object = None
    right: object = None


@dataclass
class Unary(Node):
    op: str = ""             # !
    expr: object = None


@dataclass
class Call(Node):
    name: str = ""
    args: list = field(default_factory=list)


@dataclass
class Ident(Node):
    name: str = ""


@dataclass
class IntLit(Node):
    value: int = 0
    raw: str = ""


@dataclass
class StrLit(Node):
    value: str = ""


@dataclass
class BoolLit(Node):
    value: bool = False


@dataclass
class ByteArray(Node):
    items: list = field(default_factory=list)


@dataclass
class ByteIndex(Node):
    array: object = None
    index: object = None
