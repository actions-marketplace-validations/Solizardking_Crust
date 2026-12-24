# AUDIT SURFACE REPORT for the insurance module (tools/spec_closure.py): per promise group, P2 statement lines and the
# statement/definition closure split P1 (declarations) / P3 (insurance spec, other programs' models) / O1 (svm-antt);
# P4 witness statements. Usage: python3 tools/surface_report.py SVM PERC < roots (lines 'label | Module:name ...')
import sys, runpy, re
sys.argv = ['x', sys.argv[1] if len(sys.argv) > 1 else '../svm-antt', sys.argv[2] if len(sys.argv) > 2 else '.']
g = runpy.run_path('tools/spec_closure.py', run_name='lib')
decl, closure = g['decl'], g['closure']
DECL = ('perc.Prog.InsDecl', 'perc.Prog.InsDecl2')
HAND = ('perc.Ins.', 'perc.Prog.Ins', 'perc.Prog.InsSpec', 'perc.Prog.InsFull', 'perc.Prog.InsCert', 'perc.Prog.InsS', 'perc.Prog.InsRt', 'perc.Prog.InsBridge')
OWN = ('perc.Prog.InsWorld', 'perc.ShareSum', 'perc.Receipts', 'perc.Queue', 'perc.Exit', 'perc.LpExit', 'perc.Liveness', 'perc.Bin.', 'perc.NonVacuity')
def grp(m):
    if m.startswith('svm.'): return 'O1-svm'
    if m in DECL: return 'P1-decl'
    if m.startswith(OWN): return 'P3-ins-own'
    if m == 'perc.Prog.Ins' or m.startswith(HAND): return 'P3-ins-model/prog'
    return 'P3-other-programs'
def run(roots, label):
    ks = [r for r in roots if r in decl]
    miss = [r for r in roots if r not in decl]
    c = closure(ks)
    tot = {}
    for x in c:
        if x in ks: continue
        k = grp(decl[x]['mod']); tot[k] = tot.get(k, 0) + decl[x]['lines']
    p2 = sum(decl[k]['lines'] for k in ks)
    print(f"== {label}: P2 statements {p2} ({len(ks)} roots{', missing ' + str(miss) if miss else ''})")
    for k in sorted(tot): print(f"   {k}: {tot[k]}")
    big = sorted((x for x in c if x not in ks and decl[x]['isdef'] and not decl[x]['mod'].startswith('svm.')), key=lambda x: -decl[x]['lines'])[:10]
    print('   10 largest perc defs:', ', '.join(f"{x.split(':')[1]}({decl[x]['mod'].replace('perc.','')})={decl[x]['lines']}" for x in big))
    return c
for line in sys.stdin.read().strip().split('\n'):
    label, rest = line.split('|'); run(rest.split(), label.strip())

# P4 witnesses (statement lines) and a leak-free declared view
W = {'share-trace': ['perc.LpExitFx:fx-ss'], 'ins-receipt-trace': ['perc.NonVacuity:nv-rec', 'perc.NonVacuity:nv-rec-safe', 'perc.NonVacuity:nv-rec-trace'],
     'ins-queue-trace': ['perc.NonVacuity:nv-queue', 'perc.NonVacuity:nv-queue-bound'], 'ins-exit-trace': ['perc.NonVacuity:nv-exit'],
     'lp-exit-bytes/instant': ['perc.LpExitFx:nv-instant', 'perc.LpExitFx:nv-instant-pays', 'perc.LpExitFx:nv-instant-sat'],
     'LINK deposit/withdraw': ['perc.NonVacuity:nv-ins-deposit', 'perc.NonVacuity:nv-ins-withdraw', 'perc.NonVacuity:nv-ins-withdraw-unsigned'],
     'cancel-promise': [], 'share-traceD': [], 'pool-runCode / ins345': []}
tot = 0
for p, ws in W.items():
    got = [(w, decl[w]['lines']) for w in ws if w in decl]; miss = [w for w in ws if w not in decl]
    tot += sum(n for _, n in got)
    lst = ', '.join(w.split(':')[1] + '=' + str(n) for w, n in got) or 'NO WITNESS'
    print('P4', p + ':', lst, ('MISSING ' + str(miss)) if miss else '')
print('P4 total statement lines', tot)
