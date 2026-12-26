# SPDX-License-Identifier: Apache-2.0
"""Local first-error check for synthetic JUP-01 records only.

No I/O, fixture IDs or expected results. Names and behavior are for the
pinned QuoteResponse profile in README.md. Unknown keys pass through.
The original OAS30Validator path remains the external reference.
"""


def scalar(*types, choices=None, minimum=None):
    def check(value, path):
        # True is an int subclass. The pinned integer check rejects it and 1.0.
        if type(value) not in types:
            return path, "type"
        if choices is not None and value not in choices:
            return path, "enum"
        if minimum is not None and value < minimum:
            return path, "minimum"
        return None
    return check


def fields(required, **checks):
    def check(value, path=()):
        if type(value) is not dict:
            return path, "type"
        if any(key not in value for key in required):
            return path, "required"
        for key, rule in checks.items():
            if key in value:
                problem = rule(value[key], path + (key,))
                if problem is not None:
                    return problem
        return None
    return check


def sequence(rule):
    def check(value, path):
        if type(value) is not list:
            return path, "type"
        for i, item in enumerate(value):
            problem = rule(item, path + (i,))
            if problem is not None:
                return problem
        return None
    return check


text = scalar(str)
integer = scalar(int)
pair = ("inputMint", "outputMint", "inAmount", "outAmount")
info = fields(
    ("ammKey", *pair),
    ammKey=text, label=text, inputMint=text, outputMint=text, inAmount=text, outAmount=text,
)
step = fields(
    ("swapInfo",), swapInfo=info, percent=scalar(int, type(None)), bps=integer,
)
# The nullable instructionVersion still has a separate enum without null.
# The upstream validator has no format checker; widths belong to the local
# arithmetic profile in normalize.py, after this check.
reject = fields(
    (*pair, "otherAmountThreshold", "swapMode", "slippageBps", "priceImpactPct", "routePlan"),
    inputMint=text, inAmount=text, outputMint=text, outAmount=text, otherAmountThreshold=text,
    instructionVersion=scalar(str, type(None), choices=("V1", "V2")),
    swapMode=scalar(str, choices=("ExactIn", "ExactOut")),
    slippageBps=scalar(int, minimum=0),
    platformFee=fields((), amount=text, feeBps=integer),
    priceImpactPct=text,
    routePlan=sequence(step),
    contextSlot=integer,
    timeTaken=scalar(int, float),
)
