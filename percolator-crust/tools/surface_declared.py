# AUDIT SURFACE of the declared insurance module (share-traceD + its witness), exact name resolution: P1 declarations /
# program helpers, P2 statement, P3 insurance definitions, OTHER programs' models, O1 svm-antt. python3 tools/surface_declared.py
import sys, runpy
sys.argv = ['x', '../svm-antt', '.']
g = runpy.run_path('tools/spec_closure.py', run_name='lib')
decl, closure = g['decl'], g['closure']
def cat(x, root):
    m = decl[x]['mod']; n = x.split(':')[1]
    if x == root: return 'P2'
    if m.startswith('svm.'): return 'O1'
    if m in ('perc.Prog.InsDecl', 'perc.Prog.InsDecl2'): return 'P1-decl'
    if m in ('perc.Prog.Ins', 'perc.Prog.InsFull'): return 'P1-helpers'
    if m in ('perc.Prog.InsWorld', 'perc.ShareSum', 'perc.Receipts', 'perc.Ins.Layout', 'perc.ShareSumD'): return 'P3-ins'
    return 'OTHER'
for root in ('perc.ShareSumD:share-traceD', 'perc.ShareSumDFx:nv-share-traceD'):
    c = closure([root]); t = {}
    for x in c:
        k = cat(x, root); t[k] = t.get(k, 0) + decl[x]['lines']
    print(root, dict(sorted(t.items())))
    if root.endswith('share-traceD') and 'nv-' not in root:
        p3 = sorted(((decl[x]['lines'], x) for x in c if cat(x, root) in ('P3-ins',)), reverse=True)
        print('  P3-ins:', ', '.join(f"{x.split(':')[1]}={n}" for n, x in p3))
        big = sorted(((decl[x]['lines'], x) for x in c if decl[x]['isdef'] and cat(x, root) in ('P1-decl','P1-helpers','P3-ins')), reverse=True)[:10]
        print('  10 largest insurance defs:', ', '.join(f"{x.split(':')[1]}={n}" for n, x in big))
        bigo = sorted(((decl[x]['lines'], x) for x in c if decl[x]['isdef'] and cat(x, root)=='OTHER'), reverse=True)[:10]
        print('  10 largest other-program defs:', ', '.join(f"{x.split(':')[1]}({decl[x]['mod'].replace('perc.','')})={n}" for n, x in bigo))
