#!/usr/bin/env python3
"""Slips in scripts that can destroy a reader's files or hide a failure. Run in a note's folder.

    quote   an expansion without quotes under rm, mv, cd or pushd
    empty   rm -r on "$x/…", or rm on "$x"/*, where x may be empty: the script lacks set -eu, and the word lacks ${x:?}
    cd      cd, pushd or x=$(mktemp) with nothing that takes up its failure: no set -e, if, && or ||
    tmp     a name that begins with /tmp/ and has no random part
    pipe    a pipeline into tee or tail under set -e without pipefail
    shell   a command line with rm, mv or cd that is built from unquoted values: by Python, in the call or in a variable,
            or for eval or sh -c; system or popen in C on a built line
    status  subprocess.run without check, subprocess.call or os.system as a statement; $? behind a $(…) in one command;
            in a recipe of make, a command whose failure is dropped
    make    rm -r on a path that begins with a variable of make, unless $(words $(X)) is tested

Options of set hold from their place on, to the end of parentheses that begin with it. Each line of a recipe is read as a script of its own.

A line that is right as it stands carries the comment "safe: REASON", on it or on the line before.
The program reads patterns, not meanings: it finds these forms and no others. An argument !PATTERN leaves files out.
"""
import ast, re, sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.dont_write_bytecode = True
import record

PATHS = {"rm", "mv", "cd", "pushd"}
BEFORE = {"if", "elif", "while", "until", "then", "else", "do", "!", "{", "time", "sudo", "command", "exec", "local", "export", "env", "nice", "xargs"}
TESTED = {"if", "elif", "while", "until"}
NUMBERS = r"\$([$?#!]|\{#|\(\(|RANDOM\b|BASHPID\b)"  # expansions without spaces
HERE = r'[./-]+|"\$\(dirname "\$(0|\{BASH_SOURCE\[0\]\}|\(realpath "\$0"\))"\)[./]*"[./]*'  # folders that exist
PLAIN = re.compile(r"""\$'(\\.|[^'\\])*'|'[^']*'|(?<![^\s;(])#.*""")  # text in single quotes, and comments
TMP = r"(?<![\w.}:-])(?<!:-)/tmp/(?![\w.-]*(XXX|\$\$))[\w.$-]"


def closing(text, at, end):
    """The place after the end of what opens before at: a substitution, braces or double quotes."""
    while at < len(text) and text[at] != end:
        if text[at] == "\\":
            at += 1
        elif end == ")" and (m := PLAIN.match(text, at)):
            at = m.end() - 1
        elif text[at] == '"':
            at = closing(text, at + 1, '"') - 1
        elif text[at:at + 2] in ("$(", "${") or text[at] == "(" and end == ")":
            opener = text[at + (text[at] == "$")]
            at = closing(text, at + 1 + (text[at] == "$"), ")" if opener == "(" else "}") - 1
        at += 1
    return min(at + 1, len(text) + 1)


def commands(text, at=0, end=None):
    """Simple commands as (place, words, operator after); a word is (text, has an expansion outside quotes, place)."""
    end, words, start, documents = len(text) if end is None else min(end, len(text)), [], at, []
    while at < end:
        if text[at] == "#":
            at = text.find("\n", at) % (len(text) + 1)
        elif text[at] in " \t" or text[at:at + 2] == "\\\n":
            at += 1 + (text[at] == "\\")
        elif m := re.compile(r"<<-?[ \t]*\\?(['\"]?)([^\s'\"<;|&()]+)\1").match(text, at):
            documents.append(m[2])
            at = m.end()
        elif m := re.compile(r"\(\(.*?\)\)").match(text, at):
            at = m.end()
        elif m := re.compile(r"&&|\|\||\|&|;;&?|&(?!>)|[\n;|()]").match(text, at):
            if words:
                yield start, words, m[0]
            words, at = [], m.end()
            while m[0] == "\n" and documents:
                last = re.compile(rf"^\s*{re.escape(documents.pop(0))}$", re.M).search(text, at)
                at = last.end() if last else end
        else:
            first, bare = at, False
            while at < end and (text[at] not in " \t\n;|&()" or text[at] == "&" and text[at - 1] in "<>" or text[at:at + 2] == "&>"):
                here = at
                if at > first and text[at:at + 2] == "<<" and text[at - 1:at + 3].count("<") == 2:
                    break
                if text[at] == "\\":
                    at += 2
                elif text[at] in "$'" and (m := PLAIN.match(text, at)):
                    at = m.end()
                elif text[at] == '"':
                    at = closing(text, at + 1, '"')
                elif text[at] == "`":
                    at, bare = text.find("`", at + 1) % (len(text) + 1) + 1, True
                    yield from commands(text, here + 1, at - 1)
                elif text[at:at + 2] in ("$(", "${", "<(", ">(", "=("):
                    at = closing(text, at + 2, "}" if text[at + 1] == "{" else ")")
                else:
                    at += 1
                bare |= bool(re.match(r"\$[\w{(@*]", text[here:here + 2]) and not re.match(NUMBERS, text[here:here + 9]))
                if text[here] in '$"<>':
                    while inner := re.compile(r"(?<!\\)[$<>]\((?!\()").search(text, here, at):
                        here = closing(text, inner.end(), ")")
                        yield from commands(text, inner.end(), here - 1)
            if not words:
                start = first
            words.append((text[first:at], bare, first))
    if words:
        yield start, words, "$)" if end < len(text) else "\n"


def late(line):
    """Whether $? stands behind a substitution, whose status it then gives."""
    at, seen = 0, False
    for m in re.finditer(r"\\.|\$\((?!\()|\$\?", line):
        if m.start() >= at:
            if m[0] == "$?" and seen:
                return True
            if m[0] == "$(":
                at, seen = closing(line, m.end(), ")"), True
    return False


def shell(text, options=""):
    found = list(commands(text))
    options += text.split("\n")[0] * text.startswith("#!")
    if any(words[0][0] in (".", "source") and "check/lib.sh" in words[1 % len(words)][0] for _, words, _ in found):
        options += " -eu -o pipefail"  # as stages run
    # An option holds from its place on, to the end of the parentheses that it opens.
    sets = [(-1, len(text), options)] + sorted(
        (at, closing(text, at, ")") if text[:at].rstrip()[-1:] == "(" else len(text), " ".join(w for w, *_ in words[1:]).partition("--")[0])
        for at, words, _ in found if words[0][0] == "set")
    on = lambda at, letter, name: ["+", *(m[1] for start, end, o in sets if start < at < end
                                          for m in re.finditer(rf"(?<!\S)([-+])([a-z]*o {name}|[a-z]*{letter})", o))][-1] == "-"
    values = lambda x: [w.partition("=")[2] for _, words, _ in found for w, *_ in words if w.startswith(x + "=")]
    # A value given further down counts only inside braces, which may hold a function.
    given = lambda x, at: any(place < at or text.count("{", 0, at) > text.count("}", 0, at) for _, words, _ in found for w, _, place in words if w.startswith(x + "="))
    filled = lambda x, at: given(x, at) and all(re.fullmatch(r'"?(\$\(mktemp.*|[\w./].*|\$\{?\w+\}?"?/.+|\$PWD"?)', v, re.S) for v in values(x))
    lines = lambda w: [w, *(values(m[1]) if (m := re.fullmatch(r'"?\$\{?(\w+)\}?"?', w)) else [])]
    piped = False
    for at, words, after in found:
        stops, unset = on(at, "e", "errexit"), on(at, "u", "nounset")
        tested, hidden = words[0][0] in TESTED or after in ("&&", "||"), words[0][0] in ("local", "export")
        words = words[2:] if words[0][0] == "function" else words
        while words and (words[0][0] in BEFORE or len(words) > 1 and re.match(r"\w+=|-|\d+$", words[0][0])):
            words = words[1:]
        name, rest = re.sub("^/(usr/)?bin/", "", words[0][0]) if words else "", [w for w in words[1:] if not re.match(r"\d*[<>]|&>|--$", w[0])]
        if (m := re.fullmatch(r"\$\{?(\w+)\}?", name)) and (held := [v.strip("'\"").split() for v in values(m[1]) if re.match(r"['\"]?(rm|mv|cd)\b", v)]):
            name, rest = held[0][0], [(w, False, at) for w in held[0][1:]] + rest
        if name == "eval" or name in ("sh", "bash") and any(re.fullmatch("-[a-z]*c", w) for w, *_ in rest):
            if any(re.match(r'"(.*[\s;&|(])?(rm|mv|cd) [^;&|]*(?<![\\])\$(?!\(printf|\{\w+@Q|[$?#!])', line, re.S) for w, *_ in rest for line in lines(w)):
                yield at, "shell"
        if name == "trap" and rest and rest[0][0][0] == "'":
            found += commands(text, rest[0][2] + 1, rest[0][2] + len(rest[0][0]) - 1)
        if name in PATHS and any(w[1] for w in rest) or name == "trap" and rest and re.match(r'".*\brm .*(?<![\\\'"])\$', rest[0][0]):
            yield at, "quote"
        if name == "rm" and not (stops and unset) and any(
                (m := re.match(r'"?\$\{?(\w+)\}?"?/', w)) and ("*" in w or any(re.match(r"-\w*[rR]|--rec", o[0]) for o in rest)) and not filled(m[1], at) for w, *_ in rest):
            yield at, "empty"
        if not stops and not tested and name in ("cd", "pushd") and rest and not re.fullmatch(HERE, rest[-1][0]) or (
                re.match(r'\w+="?\$\(mktemp', name) and (hidden or not stops and not tested)):
            yield at, "cd"
        if any(re.search(TMP, w) for w, *_ in words):
            yield at, "tmp"
        runs = len(text) - 1 if not stops and text.count("{", 0, at) > text.count("}", 0, at) else at  # a function runs later
        if on(runs, "e", "errexit") and piped and name in ("tee", "tail") and after not in ("|", "$)") and not on(runs, "$^", "pipefail") and "PIPESTATUS" not in text:
            yield at, "pipe"
        if "=" not in name and late(" ".join(w for w, *_ in words if w[0] != "'")):
            yield at, "status"
        piped = after in ("|", "|&") or piped and after == "$)"


QUIET = {"echo", "printf", "for", "done", "fi", "esac", "}", "set", "unset", "cat", "exit", "true", ":", "cd", "rm", "mkdir", "trap", "break", "continue", "case", "in"}


def make(text):
    """Recipes, with $$ read as $ and the variables of make as quoted words of the same length."""
    text = re.sub(r"^[^\t#\n:]*[:+?!]*=(\\\n|[^\n])*|^#.*", lambda m: m[0] if "SHELL" in m[0] else re.sub(".", " ", m[0]), text, flags=re.M)
    options = " ".join(re.findall(r"^\.?SHELL(?:FLAGS)? *[:+]*=(.*)", text, re.M)) + " -e" * bool(re.search(r"^\.POSIX:", text, re.M))
    for m in re.finditer(r"^(?:\t|[^\s#=][^#=\n]*:[^=;\n]*; *)[@+ \t]*(-?)((?:\\\n|[^\n])*)", text, re.M):
        line, at = m[2], 0
        while (at := line.find("$", at)) >= 0:
            if line[at:at + 2] == "$$":
                line, at = line[:at] + line[at + 1:], at + 1 + (line[at + 2:at + 4] == "$$")
            else:
                end = closing(line, at + 2, ")" if line[at + 1:at + 2] == "(" else "}") if line[at + 1:at + 2] in ("(", "{") else at + 2
                line = line[:at] + "%" + re.sub(r"\W", "%", line[at + 1:end]) + line[end:]
        yield from ((m.start(2), kind) for _, kind in shell(line, options))
        inner = [(s.end(), closing(line, s.end(), ")")) for s in re.finditer(r"\$\(", line)]
        found = [c for c in commands(line) if not any(start <= c[0] < end for start, end in inner)]
        stops = re.search(r"(^|\s)-[a-z]*e", options + " " + " ".join(w for _, words, _ in found if words[0][0] == "set" for w, *_ in words))
        if m[1]:
            yield m.start(2), "status"
        for number, (_, words, after) in enumerate(found, 1):
            tested, words = words[0][0] in TESTED, [w for w, *_ in words]
            while words and words[0] in BEFORE:
                words = words[1:]
            if words and words[0] in ("rm", "%%RM%") and any(re.match(r"-\w*[rR]|--rec|.*\*", w) for w in words):
                if any((v := re.match(r'"?%%(?!RM%)(\w+)', w)) and f"$(words $({v[1]}))" not in text for w in words):
                    yield m.start(2), "make"
            later = [w[0][0] for _, w, _ in found[number:]]
            if after == ";" and not stops and not tested and words and words[0] not in QUIET and "=" not in words[0] and (
                    set(later) - {"fi", "}", "esac"}) and not re.match(r"exit$|\w+=", later[0]) and "$?" not in line:
                yield m.start(2), "status"
            if after == "|" and later[:1] in (["tee"], ["tail"]) and "pipefail" not in options + line:
                yield m.start(2), "pipe"


def built(node):
    """Whether a string takes values that are not quoted for the shell."""
    if isinstance(node, ast.Call):
        called = ast.unparse(node.func)
        if called.endswith(("quote", "shlex.join")) or called in ("int", "len"):
            return False
        if called.endswith((".format", ".join")):
            return any(map(built, [node.func.value, *node.args, *(k.value for k in node.keywords)]))
    if isinstance(node, ast.FormattedValue):
        return built(node.value) and not (node.format_spec and ast.unparse(node.format_spec)[-2] in "dx")
    if isinstance(node, (ast.JoinedStr, ast.Tuple, ast.List)):
        return any(map(built, node.values if isinstance(node, ast.JoinedStr) else node.elts))
    if isinstance(node, ast.BinOp):
        return built(node.left) or built(node.right)
    if isinstance(node, (ast.GeneratorExp, ast.ListComp)):
        return built(node.elt)
    return not isinstance(node, ast.Constant)


def python(text):
    moves = lambda line: built(line) and any(re.search(r"\b(rm|mv|cd) ", c.value) for c in ast.walk(line) if isinstance(getattr(c, "value", 0), str))
    tree = ast.parse(text)
    held = {target.id for node in ast.walk(tree) if isinstance(node, (ast.Assign, ast.AugAssign)) and moves(node.value)
            for target in getattr(node, "targets", None) or [node.target] if isinstance(target, ast.Name)}
    direct, moves = moves, lambda line: direct(line) or isinstance(line, ast.Name) and line.id in held
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(call := node.value, ast.Call):
            if re.fullmatch(r"(subprocess|sp)\.(run|call)|os\.system", ast.unparse(call.func)) and not any(k.arg in ("check", None) for k in call.keywords):
                yield node.lineno, "status"
        if isinstance(node, ast.Call) and node.args:
            called, line = ast.unparse(node.func), node.args[0]
            through = called in ("os.system", "os.popen") or called.endswith(("getoutput", "getstatusoutput")) or any(
                k.arg == "shell" and ast.unparse(k.value) != "False" for k in node.keywords)
            if through and moves(line):
                yield node.lineno, "shell"
            if called == "tempfile.mktemp":
                yield node.lineno, "tmp"
        if isinstance(node, (ast.List, ast.Tuple)):
            words = [e.value if isinstance(e, ast.Constant) else None for e in node.elts]
            for at in range(len(words) - 2):
                if words[at] in ("sh", "bash", "/bin/sh", "/bin/bash") and words[at + 1] in ("-c", "-ec", "-lc"):
                    if moves(node.elts[at + 2]):
                        yield node.elts[at + 2].lineno, "shell"
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and re.match(TMP, node.value):
            yield node.lineno, "tmp"


def c(text, suffix):
    for m in re.finditer(r'(?<![\w.:>])(?<![\w>*&] )(?:std::)?(system|popen)\s*\((?!\s*("_*"\s*)+[,)])', record.blank(text, suffix, strings=True).replace("return ", "return;").replace("else ", "else;").replace("= ", "=;")):
        yield m.start(), "shell"
    for m in re.finditer('"' + TMP.removeprefix(r"(?<![\w.}:-])(?<!:-)"), record.blank(text, suffix)):
        yield m.start(), "tmp"


def slips(name):
    path = Path(name)
    if path.suffix not in (".sh", ".py", ".c", ".h", ".cc", ".cpp", ".mk", ""):
        return None
    text = path.read_text(errors="replace")
    line = lambda found: ((text.count("\n", 0, at) + 1, kind) for at, kind in found)
    if path.suffix == ".mk" or path.name in ("Makefile", "makefile", "GNUmakefile"):
        found = line(make(text))
    elif path.suffix == ".sh" or re.match(r"#!.*\b(ba)?sh\b", text):
        found = line(shell(text))
    elif path.suffix == ".py" or re.match(r"#!.*python", text):
        found = python(text)
    elif path.suffix:
        found = line(c(text, path.suffix))
    else:
        return None
    lines = ["", *text.split("\n")]
    safe = lambda n: re.search(r"(#|//|/\*) *safe: \S", lines[n]) or re.match(r"\s*(#|//|/\*) *safe: \S", lines[n - 1])
    try:
        return [f"{name}:{n}: {kind}: {lines[n].strip()[:120]}" for n, kind in sorted(set(found)) if not safe(n)]
    except SyntaxError as e:
        return [f"{name}:{e.lineno}: not Python {sys.version_info[0]}.{sys.version_info[1]}"]


if __name__ == "__main__":
    with ProcessPoolExecutor() as pool:
        read = [r for r in pool.map(slips, record.files([".", *sys.argv[1:]]), chunksize=64) if r is not None]
    faults = [f for r in read for f in r]
    print(*faults, f"COUNT {len(read)} scripts and programs", sep="\n")
    sys.exit(bool(faults))
