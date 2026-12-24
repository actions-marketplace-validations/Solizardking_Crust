"""The changes that mutate.py makes, generated from the text of the definitions and statements, or read from mutants.txt."""
import collections, itertools, os, re, sys
import note

SWAPS = {
    "+": "-", "-": "+", "*": "+", "/": "*", "%": "/", "^": "*", "•": "+", "^^": "&& ||", "&&": "||", "||": "&&",
    "^^^": "&&&", "&&&": "|||", "|||": "&&&", "<<<": ">>>", ">>>": "<<<", "<": "≤ >", "≤": "< ≥", ">": "≥ <",
    "≥": "> ≤", "=": "≠", "≠": "=", "==": "!=", "!=": "==", "∧": "∨", "∨": "∧", "∣": "≤", "↔": "→", "∀": "∃", "∃": "∀",
    "∈": "∉", "∉": "∈", "⊆": "⊇", "∪": "∩", "∩": "∪", "true": "false", "false": "true", "True": "False", "False": "True",
    "max": "min", "min": "max", "rotateLeft": "rotateRight", "rotateRight": "rotateLeft", ".all": ".any", ".any": ".all",
    ".take": ".drop", ".drop": ".take", ".1": ".2", ".2": ".1", ".fst": ".snd", ".snd": ".fst", "inl": "inr", "inr": "inl",
    "<+:": "<:+", "<:+": "<+:",
}
DROPPED = ("~~~", "!", "¬", ".reverse", "⁻¹")
# Fields that SWAPS names, names, numbers, signs of several characters, and any other sign.
TOKEN = re.compile(r"\.(?:reverse|all|any|take|drop|fst|snd|1|2)\b|[^\W\d][\w'!?]*|0x[0-9a-fA-F]+|[0-9]+|"
                   r"⁻¹|=>|:=|->|<-|<;>|<:\+:?|<\+:|<\||\|>|\+\+|==|!=|\^+|&+|\|+|<+|>+|~+|•+|[^\s\w]")
# Places where names are bound and not used.
BINDER = re.compile("|".join([
    r"(?<![|<])\| [^=|]*=>|^ *\|[^=]*=>",  # patterns
    r"[({⦃][^(){}:]*:(?!=)|\(\w+ :=|^ +[\w' ]+:=",  # arguments, named arguments, fields
    r"\bfun [^=↦]*(?:=>|↦)|[∀∃∑∏] [^,:∈]*",
    r"\b(?:let mut|let|for|def|abbrev|theorem|lemma|if) \(?[\w', .]+?\)?(?= [:({i])",
]))
KEYWORDS = set("def let mut for in do if then else fun match with".split())
TYPED = re.compile(r"[({⦃∀∃] ?([\w' ]+) : ([^(){}⦃⦄,\n]+)")  # names and their type
OPEN, CLOSE = "([{⟨⦃", ")]}⟩⦄"
# The word that begins a command, after attributes and modifiers.
COMMAND = re.compile(r"(?:@\[.*?\]\s*|(?:set_option|open) .*? in\s+|(?:private|protected|noncomputable) )*(#?\w+)")
Mutant = collections.namedtuple("Mutant", "owner what edits expect")  # edits: (module, offset in the file, old, new)


def command(text):
    return m[1] if (m := COMMAND.match(text)) else ""


def blank(text):
    """The text with comments, strings, attributes and tactic blocks replaced by spaces."""
    spaces = lambda m: re.sub(r"[^\n]", " ", m[0])
    given = text
    out = list(text := re.sub(r'/-.*?-/|--[^\n]*|"(?:\\.|[^"\\])*"|@\[.*?\]', spaces, text, flags=re.S))
    i = 0
    while m := re.compile(r"\b(by|termination_by|decreasing_by|deriving)\b").search(text, i):
        depth, i = 0, m.start()
        field = re.fullmatch(r"( +)[\w' ]+ := .*", text[text.rfind("\n", 0, i) + 1:i])  # its proof ends where the next field begins
        if field and re.compile(r"by\s*\n {0,%d}\S" % len(field[1])).match(text, i):
            field = None  # the last line of a statement
        end = re.compile(r"\n(\n| {0,%d}\S)" % (len(field[1]) if field else 0))
        while i < len(text) and depth >= 0 and not end.match(text, i) and given[i:i + 2] != "\n@":
            depth += (text[i] in OPEN) - (text[i] in CLOSE)
            if depth >= 0 and text[i] != "\n":
                out[i] = " "
            i += 1
    return "".join(out)


def statement_end(code):
    """Where the proof of a theorem begins."""
    depth = lets = arms = 0
    last = None  # where arms begin that stand further left than those before
    for m in re.finditer(r":=|\b(?:let|have|match)\b|\bwhere\b|\n\s*\|(?= [^\n]*=>)|[([{⟨⦃)\]}⟩⦄]", code):
        depth += (m[0] in OPEN) - (m[0] in CLOSE)
        if depth or m[0] in OPEN + CLOSE:
            continue
        if m[0] in ("let", "have"):
            lets += 1
        elif m[0] == "match":
            inline = re.compile(r"[^\n]*?\bwith +\|").match(code, m.end())
            arms = arms or (inline.end() - code.rfind("\n", 0, inline.end()) - 1 if inline else -1)
        elif arms and m[0][0] == "\n":  # the arms of a match belong to the statement
            column = len(m[0][:m[0].index("|")].rsplit("\n")[-1]) + 1
            last = m.start() if column < arms and last is None else last
            arms = column if arms < 0 else arms
        elif m[0] == ":=" and lets:
            lets -= 1
        else:
            return m.start() if last is None else last
    return len(code) if last is None else last


WORD = r"(?<![\w.'])(?:%s)(?![\w'!?])"
SIGN = re.compile(WORD % "fun|b?if|then|else|letI?|haveI?|match|with|do|for|while|unless|try|catch|finally|repeat|return|where"
                  + r"|::|<:\+:?|<\+:|:=|=>|<-|<\|>?|//|[⋃⋂](?!₀)|Σ(?![.\w])|𝔼(?= )|"
                  r"(?<!\S)\$(?=\s)|(?<!\|)\|(?![|>])|[∧∨→↔,:;↦←λ∀∃∑∏⨆⨅∫([{⟨⦃)\]}⟩⦄]|\n(?=[ \t]*\S)|\Z")
SAME = {"λ": "fun", "↦": "=>", "<-": "←", "bif": "if", "∃": "∀", "Σ": "∀", "unless": "while", "for": "while",
        **dict.fromkeys(("have", "letI", "haveI"), "let"), **dict.fromkeys(("try", "finally", "repeat"), "do"),
        **dict.fromkeys(("$", "<|", "return"), "rest"), **dict.fromkeys("∏⨆⨅⋃⋂∫𝔼", "∑")}
# Forms that reach as far to the right as they can. For each part of a form: the signs that end it, and the next part.
# After the comma of ∑ the form is over, since its body binds more tightly than the signs of logic.
PARTS = {
    "∀": {":": "∀", ",": "rest"}, "∑": {":": "∑", "with": "∑", ",": None}, "fun": {":": "fun", "=>": "rest", "|": "pattern"},
    "if": {":": "if", "then": "then"}, "then": {"else": "else"}, "while": {":": "while", ",": "while", "do": "do"},
    "catch": {":": "catch", "=>": "do", "|": "pattern"},
    "let": {":": "let", ":=": "value", "←": "value", "|": "case"}, "value": {";": "rest", "|": "value"},
    "case": {"|": "case", ":": "case", ",": "case", "=>": "result"}, "result": {";": "rest", "|": "case"},
    "match": {":": "match", ",": "match", "with": "with"}, "with": {"|": "pattern"},
    "pattern": {"|": "pattern", ":": "pattern", ",": "pattern", "=>": "arm"}, "arm": {"|": "pattern"},
    "else": {}, "do": {}, "rest": {},
}
BEGINS = ("∀", "∑", "fun", "if", "while", "let", "match", "do", "catch", "rest")
FIELD = re.compile(r"(?!%s)[\w'.?!]+(?: [\w']+| [({\[⦃⟨][^(){}⦃⦄⟨⟩\n]*[)}\]⦄⟩])* :(=?)(?!:)"
                   % WORD % "letI?|haveI?|if|fun|match|return|for|while|unless")
GOES_ON = re.compile(r"(then|else|with)\b|\|[\s>]|=>|[∧∨→↔]")  # a line that begins so continues the line before


class Frame:
    """An open bracket (part is None), or a form in one of its parts.
    bar is the column of let or of the first alternative of match, block that of the statements of do."""

    def __init__(self, start, left, part=None, bar=None, block=None):
        self.start, self.left, self.part, self.bar, self.block = start, left, part, bar, block
        self.opened = left

    def edge(self):
        return self.bar if self.part in ("value", "result") else self.block


def operands(code):
    """The parts beside ∧, ∨, → and ↔, and the types of arguments, fields and results: (start, end, sign before, sign after)."""
    stack, found = [Frame(0, "")], []
    column = lambda at: at - code.rfind("\n", 0, at) - 1

    def end(at, sign, frame):
        """Ends the present part of the frame, and the frames above it."""
        i = stack.index(frame)
        for f in stack[i:]:
            beside = {f.left, sign} & set("∧∨→↔")
            if (beside or (f.left == ":" and sign in (")", "\n", ""))) and code[f.start:at].strip():
                found.append((f.start, at, f.left, sign))
        del stack[i + 1:]

    for m in SIGN.finditer(code):
        sign, at, ahead = SAME.get(m[0], m[0]), m.start(), re.compile(r"\s*").match(code, m.end()).end()
        forms = list(itertools.takewhile(lambda f: f.part, reversed(stack)))
        top, bracket, doing = stack[-1], stack[-1 - len(forms)], any(f.block is not None for f in forms)
        if sign in ("::", "<|>", "<:+:", "<:+", "<+:") or (sign == "←" and top.part != "let" and top.block is None):
            continue
        if sign == "|":
            since, spaced = code[top.start:at], not (code[at - 1:at] + code[at + 1:at + 2]).strip()
            if bracket.opened == "|":  # the end of an absolute value
                sign = ")"
            elif spaced and (since.rstrip()[-1:] or top.left[-1:] or " ") in "(,:=>≠≤<≥+-*/∧∨→↔" and "|" in code[at + 1:].split("\n")[0]:
                stack.append(Frame(m.end(), sign))
                continue
            elif not spaced and not (top.opened == "{" and since.strip() and "|" not in since
                                     and (top.left == "{" or top.left == ":" and since[-1] != " ")):
                continue  # else the bar of a set
        if sign == "\n":
            last = code[top.start:at].rstrip()[-1:]
            if GOES_ON.match(code, ahead) or (last or top.left) in (*"∧∨→↔,=≠≤<≥+-*/∈⊆&^", "=>", ":="):
                continue
            if ended := [f for f in forms if f.edge() is not None and column(ahead) <= f.edge()]:
                frame = ended[-1]  # a line no further right than let or the statements acts as a semicolon
                end(at, ";", frame)
                if column(ahead) < (frame.block or 0):  # and one further left ends the block
                    stack.pop()
                else:
                    frame.start, frame.left, frame.part = m.end(), ";", "rest" if frame.block is None else frame.part
                continue
            if doing or not (field := FIELD.match(code, ahead)) or not (field[1] or column(ahead) == 2):
                continue  # else the next field of a structure begins
        if sign in set(OPEN):
            stack.append(Frame(m.end(), sign))
        elif sign in BEGINS and not (m[0] == "do" and any(f.part == "while" for f in forms)):
            stack.append(Frame(m.end(), sign, sign, column(at), column(ahead) if sign == "do" else None))
        else:
            outer = lambda f: (sign, f.part) == ("|", "arm") and column(at) < f.bar  # an alternative of an outer match
            takes = lambda f: (sign in PARTS[f.part] and not outer(f)) or (f.block is not None and sign in (";", ":", ":=", "←"))
            frame = top if sign in set("∧∨→↔") else next(filter(takes, forms), bracket)
            end(at, sign, frame)
            if (sign in set(CLOSE) and len(stack) > 1) or (frame.part, sign) == ("∑", ","):
                stack.pop()
                continue
            frame.start, frame.left = m.end(), sign
            if frame.part and sign in PARTS[frame.part]:
                frame.bar = column(at) if sign == "|" and frame.part in ("fun", "with", "catch") else frame.bar
                frame.part = PARTS[frame.part][sign]
                inside = frame.part == "do" or (doing and frame.part in ("then", "else", "arm")
                                                and not re.compile(r" *(if|do|match)\b").match(code, m.end()))
                frame.block = column(ahead) if inside else None
    return found


def alike(a, b, types):
    """Two names may substitute for each other: one declared type, one stem, or neighbours in the alphabet."""
    stem = lambda n: re.sub(r"[\d₀-₉']+$", "", n)
    s, t = types.get(a, ""), types.get(b, "")
    if s and t and "let" not in (s, t):
        return s == t and not s.startswith(("Type", "Sort"))
    letters = re.fullmatch("[a-z]{2}", a + b) and abs(ord(a) - ord(b)) == 1
    return stem(a) == stem(b) or (letters and (s == t or "let" in (s, t)))


def in_line(line, types):
    """(column, old, new) for operators, numbers and names."""
    binders = [m.span() for m in BINDER.finditer(line)]
    tokens = list(TOKEN.finditer(line))
    names = sorted({t[0] for t in tokens if t[0][0].isalpha() and line[t.start() - 1] != "."} - KEYWORDS)
    for t in tokens:
        s, bound = t[0], any(a <= t.start() < b for a, b in binders)
        if s.startswith("0x"):
            new = [hex(int(s, 16) ^ 1)]
        elif s[0] in "0123456789":
            new = [str(v) for v in (int(s) + 1, int(s) - 1) if v >= 0]
        elif s in DROPPED:
            new = [""]
        elif s in SWAPS:
            new = [] if bound and s in ("inl", "inr") else SWAPS[s].split()
        elif s in names and not bound and line[t.start() - 1] not in ".#":
            new = [n for n in names if n != s and alike(s, n, types)]
        else:
            new = []
        yield from ((t.start(), s, x) for x in new)
    for m in re.finditer(r"([\w'.]+|\[[^][]*\]) \+\+ ([\w'.]+|\[[^][]*\])", line):
        yield m.start(), m[0], f"{m[2]} ++ {m[1]}"


def clauses(code, text):
    """(offset, old, new): True, and False where it weakens, for what resembles a proposition."""
    for start, end, left, right in operands(code):
        start += len(code[start:end]) - len(code[start:end].lstrip())
        old = text[start:start + len(code[start:end].rstrip())]
        if left == ":":
            named = re.search(r"\(h\S* :\s*$", code[:start])
        else:
            named = " " in old and re.search(r"\b(theorem|lemma|Prop)\b", text)
        if {left, right} & set("∧∨↔") or re.search("[=≠<≤>≥∈∉∣⊆¬∀∃]", old) or named:
            premise = right == "→" or (left, right) == (":", ")")
            if (premise or "∨" in (left, right)) and old != "False":
                yield start, old, "False"
            if old != "True":
                yield start, old, "True"


def changes(code, text, types):
    """(offset, old, new). code is the text with spaces where nothing is to be changed."""
    at = 0
    for line in code.split("\n"):
        yield from ((at + column, old, new) for column, old, new in in_line(line, types))
        for m in re.finditer(r"\bif (?:\w+ : )?(.*?) then", line):
            yield from ((at + m.start(1), text[at + m.start(1):at + m.end(1)], x) for x in ("True", "False"))
        assignment = re.fullmatch(r" +(?!let |have )(\S[\w'(), ]* (?::=|←) .*\S) *", line)
        if assignment and " do" in code[:at]:
            yield at + assignment.start(1), text[at + assignment.start(1):at + assignment.end(1)], "pure ()"
        at += len(line) + 1
    yield from clauses(code, text)


def places(part, facts):
    """Where the claims and the definitions under them are written."""
    claims = [c for c in facts.claims.values() if c.kind == "claim"]
    found = {c.place for c in claims} | {facts.definitions[d].place for c in claims for d in facts.closure(c)}
    return [p for p in found if p.first and not note.under(p.module, part.words["skip"] + part.words["library"])]


def generated(part, facts):
    end = ("", 0)
    for p in sorted(places(part, facts), key=lambda p: (p.module, p.first, -p.last, p.owner)):
        if not part.source(p.module):
            continue
        if (p.module, p.last) <= end:
            continue  # inside the one before, as a field of a structure is
        end = (p.module, p.last)
        lines = open(part.source(p.module), encoding="utf-8").read().split("\n")
        offset, text = sum(len(l) + 1 for l in lines[:p.first - 1]), "\n".join(lines[p.first - 1:p.last])
        code = blank(text)
        around = "".join(re.findall(r"^variable.*(?:\n .*)*", "\n".join(lines[:p.first]), re.M)) + code
        types = dict.fromkeys(re.findall(r"\blet (?:mut )?([\w']+) :=", code), "let")
        types.update({n: t.strip() for names, t in TYPED.findall(around) for n in names.split()})
        cut = statement_end(code)
        if command(code.lstrip()) in ("theorem", "lemma"):
            code = code[:cut]
        elif cut < len(code):  # of a definition, the value
            code = re.sub(r"[^\n]", " ", code[:cut]) + code[cut:]
        for at, old, new in changes(code, text, types):
            before, after = text[:at].rsplit("\n", 1)[-1], text[at + len(old):].split("\n", 1)[0]
            what = " ".join(f"{before}⟦{old} ↦ {new}⟧{after}".split())
            yield Mutant(part.key(p.owner), what, ((p.module, offset + at, old, new),), "")


def written(part, file):
    found, expected = {}, {}
    for row in open(file, encoding="utf-8") if os.path.exists(file) else []:
        if row.strip() and row[0] != "#":
            module, what, old, new, *expect = row.rstrip("\n").replace("\\n", "\n").split("\t")
            only, _, module = module.rpartition(":")
            if only in ("", part.name) and part.source(module):
                text = open(part.source(module), encoding="utf-8").read()
                if text.count(old) != 1:
                    sys.exit(f"{file}: {text.count(old)} places in {module} have the old text of: {what}")
                found.setdefault(what, []).append((module, text.index(old), old, new))
                expected[what] = expected.get(what) or "".join(expect)
    return [Mutant(part.key(edits[0][0]), what, tuple(edits), expected[what]) for what, edits in found.items()]
