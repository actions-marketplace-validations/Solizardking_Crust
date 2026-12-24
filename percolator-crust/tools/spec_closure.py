#!/usr/bin/env python3
# AUDIT SURFACE (what a reader must read when the kernel checks every proof): the closure_loc rules (comments stripped,
# same-file shadowing, import-bounded name links, projections off locals not followed), but following only
#   * a theorem's STATEMENT (its header through the line before its first clause / `unfolding` line), never its proof;
#   * a definition's whole text (abbrev / unfoldable / data / record / unfolding lists, and plain `pub` declarations
#     whose result is data rather than a proposition).
# A plain `pub` declaration is a theorem when its statement's final result (after the last top-level arrow) is not a
# data type (ℕ, Bool, Db, Prog, Type ...): equations, ⊥, orders and named invariants are propositions.
#   python3 spec_closure.py SVM_ANTT_DIR PERC_ANTT_DIR Module:name ...   (prints per root: statement lines, then the
#   closure split by side, and the 15 largest definitions reached)
import re, sys, glob, os
sv, pr = sys.argv[1:3]; roots_arg = [a for a in sys.argv[3:] if not a.startswith('--')]
files = {}
for side, root, pre in (('lib', sv, 'svm'), ('repo', pr, 'perc')):
    for f in glob.glob(root + '/src/**/*.antt', recursive=True):
        files[pre + '.' + os.path.relpath(f, root + '/src')[:-5].replace('/', '.')] = (side, open(f).read())
def strip(t): return re.sub(r'--.*', '', t)
def imports(t):
    out = set(re.findall(r'^from\s+(\S+)\s+use', t, re.M))
    for q in re.findall(r"\b((?:perc|svm)(?:\.[\w'\-]+)+)", t):
        ps = q.split('.')
        for k in range(len(ps), 1, -1):
            if '.'.join(ps[:k]) in files: out.add('.'.join(ps[:k])); break
    return out
HDR = re.compile(r'^((?:unfoldable|abbrev|instance) )*(?:pub )?(?:record |data |ruleset )?([^\s\-][^\s]*) :')
HDR2 = re.compile(r'^(pub )(?:record|data|ruleset|unfolding) ([^\s]+)')
tok = re.compile(r"[A-Za-z_][\w'\-.]*"); ROOTS = {'perc', 'svm', 'std', 'native', 'Prim'}
DATA = {'ℕ', 'Bool', 'List', 'Db', 'Account', 'Ix', 'Prog', 'B', 'S', 'Val', 'Res', 'Type', 'PS', 'Lg', 'Loc', 'Env', 'World', 'Eff',
        'Fld', 'LS', 'Fs', 'Ln', 'KS', 'Seed', 'DField', 'KRef', 'Insn', 'Option', 'CEff', 'Op', 'Cn', 'C', 'St', 'Sha', 'Ctx', 'Meta',
        'Ids', 'Params', 'Lvl', 'Res', 'Elf', 'Bytes', 'Prod', 'Unit', 'Cfg'}
decl, byname = {}, {}
for m, (side, t) in files.items():
    raw = t.split('\n'); s = strip(t).split('\n')
    hs = []
    for i, l in enumerate(raw):
        h = HDR.match(l) or HDR2.match(l)
        if h: hs.append((i, h.group(2), l))
    for k, (i, name, l) in enumerate(hs):
        j = hs[k + 1][0] if k + 1 < len(hs) else len(raw)
        while j > i + 1 and s[j - 1].strip() == '': j -= 1
        body = s[i:j]; short = name.split('.')[-1]
        isdef = bool(re.match(r'^(unfoldable|abbrev|instance|pub record|pub data|pub unfolding|pub ruleset|record|data)\b', l)) or l.startswith('unfoldable') or ' mutual' in l
        # statement = header lines up to the first clause / unfolding / where line
        st = 1
        while st < len(body):
            b = body[st]
            if b.startswith('unfolding') or b.startswith(short + ' ') or b.startswith(short + '=') or b.startswith('  where') or (b and not b[0].isspace()): break
            st += 1
        stmt = ' '.join(body[:st])
        if not isdef:
            ty = stmt.split(' : ', 1)[1] if ' : ' in stmt else stmt
            depth, last = 0, 0; i2 = 0
            for idx, ch in enumerate(ty):
                if ch in '([{': depth += 1
                elif ch in ')]}': depth -= 1
                elif ch == '→' and depth == 0: last = idx + 1
            res = ty[last:].strip().lstrip('(')
            head = re.split(r'[\s(]', res, 1)[0].split('.')[-1] if res else ''
            isdef = head in DATA and '≡' not in res and '⊥' not in res
        key = m + ':' + name
        decl[key] = dict(side=side, mod=m, lines=(j - i) if isdef else st, isdef=isdef, text=' '.join(body) if isdef else stmt)
        byname.setdefault(short, []).append(key)
imp = {m: imports(files[m][1]) & set(files) for m in files}
clo = {}
def iclose(m):
    if m not in clo:
        seen, todo = set(), [m]
        while todo:
            x = todo.pop()
            if x not in seen: seen.add(x); todo += imp[x]
        clo[m] = seen
    return clo[m]
def target(w):
    w = w.rstrip('.'); ps = w.split('.')
    return ps[-1] if len(ps) == 1 or ps[0] in ROOTS else None
# EXACT name resolution (default): a qualified name `a.b.M.n` links to M's `n`; a bare name to its own file's `n`, else to the
# module its file's `from M use … n …` line names; nothing else (locals, binders, constructors of no listed module)
uses = {}
for m, (side, t) in files.items():
    u = {}
    for mod, names in re.findall(r'^from\s+(\S+)\s+use\s+(.*(?:\n  .*)*)', strip(t), re.M):
        for n in re.split(r'[\s,]+', names.strip()):
            if n: u[n] = mod
    uses[m] = u
def resolve(m, w):
    w = w.rstrip('.'); ps = w.split('.')
    if len(ps) > 1:
        if ps[0] not in ROOTS: return []
        for k in range(len(ps) - 1, 0, -1):
            mod = '.'.join(ps[:k]); nm = '.'.join(ps[k:])
            if mod in files:
                key = mod + ':' + nm
                if key in decl: return [key]
                return [mod + ':' + ps[-1]] if (mod + ':' + ps[-1]) in decl else []
        return []
    if m + ':' + w in decl: return [m + ':' + w]
    mod = uses[m].get(w)
    if mod and mod + ':' + w in decl: return [mod + ':' + w]
    return []
APPROX = '--approx' in sys.argv
def closure(ks):
    seen, todo = set(), list(ks)
    while todo:
        x = todo.pop()
        if x in seen: continue
        seen.add(x); ok = iclose(decl[x]['mod'])
        for w in set(tok.findall(decl[x]['text'])):
            if APPROX:
                cs = [c for c in byname.get(target(w), []) if decl[c]['mod'] in ok]
                here = [c for c in cs if decl[c]['mod'] == decl[x]['mod']]
                todo += [c for c in (here or cs) if c not in seen]
            else:
                todo += [c for c in resolve(decl[x]['mod'], w) if c not in seen]
    return seen
if __name__ == '__main__':
    ks = []
    for n in roots_arg:
        if n in decl: ks.append(n)
        else: print('?', n)
    c = closure(ks)
    for k in ks: print(f"root {k}: {'def' if decl[k]['isdef'] else 'statement'} {decl[k]['lines']}")
    for side in ('repo', 'lib'):
        print(side, sum(decl[x]['lines'] for x in c if decl[x]['side'] == side and x not in ks), 'decls', sum(1 for x in c if decl[x]['side'] == side))
    big = sorted((x for x in c if decl[x]['isdef'] and decl[x]['side'] == 'repo'), key=lambda x: -decl[x]['lines'])[:15]
    print('largest repo defs:', ', '.join(f"{x}={decl[x]['lines']}" for x in big))
    bym = {}
    for x in c:
        if x in ks: continue
        bym[decl[x]['mod']] = bym.get(decl[x]['mod'], 0) + decl[x]['lines']
    print('by module:', ', '.join(f"{m}={n}" for m, n in sorted(bym.items(), key=lambda t: -t[1])))
