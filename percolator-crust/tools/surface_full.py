# AUDIT SURFACE of the declared insurance module's promise set (share-sum, owner-only, conservation, no double claim, rent,
# delay, liveness) and their witnesses; named trust assumptions listed apart, exact name resolution. python3 tools/surface_full.py
import sys, runpy
sys.argv = ['x', '../svm-antt', '.']
g = runpy.run_path('tools/spec_closure.py', run_name='lib')
decl, closure = g['decl'], g['closure']
PR = ['perc.ShareSumD:share-traceD', 'perc.InsPromisesD:owner-onlyD', 'perc.InsPromisesD:dep-cons', 'perc.InsPromisesD:wd-claim', 'perc.InsPromisesD:req-cons',
      'perc.InsPromisesD:cancel-cons', 'perc.InsPromisesD:close-rent', 'perc.InsPromisesD:delay-wd',
      'perc.CorePaysD:req-live-world', 'perc.CorePaysD:wd-live-world']
NV = ['perc.ShareSumDFx:nv-share-traceD', 'perc.ShareSumDFx:nv-owner-onlyD', 'perc.ShareSumDFx:nv-delay-wd', 'perc.ShareSumDFx:nv-wd-claim', 'perc.ShareSumDFx:nv-dep-cons',
      'perc.ShareSumDFx:nv-close-rent', 'perc.ShareSumDFx:nv-req-cancel',
      'perc.CorePaysD:nv-req-world', 'perc.CorePaysD:nv-wd-world', 'perc.CorePaysD:nv-claim-no-exit-world']
TRUST = []   # none: Core's run of the payout CPI is derived (perc.CorePaysD.core-paysD); liveness has pre-state premises only
PREM = ['perc.CorePaysD:CoreOk', 'perc.InsPromisesD:WdOk', 'perc.InsPromisesD:ReqOk']
def cat(x, roots):
    m = decl[x]['mod']
    if x in roots: return 'P2' if x in PR else 'P4'
    if x in ('perc.Ins.Module:kindOf', 'perc.Ins.Module:cashOff'): return 'P3-ins'   # the pool's kind and its cash bucket, used by CoreOk
    if m.startswith('svm.'): return 'O1'
    if m in ('perc.Prog.InsDecl', 'perc.Prog.InsDecl2'): return 'P1-decl'
    if m in ('perc.Prog.Ins', 'perc.Prog.InsFull'): return 'P1-helpers'
    if m in ('perc.Prog.InsWorld', 'perc.ShareSum', 'perc.Receipts', 'perc.Ins.Layout', 'perc.ShareSumD', 'perc.InsPromisesD', 'perc.CorePaysD'): return 'P3-ins'
    if m == 'perc.ShareSumDFx': return 'P4-fixture'
    return 'OTHER'
for label, roots in (('promises only', PR), ('promises + witnesses', PR + NV)):
    c = closure(roots); t = {}
    for x in c:
        k = cat(x, roots); t[k] = t.get(k, 0) + decl[x]['lines']
    print(label, dict(sorted(t.items())))
for r in PR + NV:
    print(' ', r.split(':')[1], 'statement', decl[r]['lines'])
c = closure(PR)
print('P3-ins defs:', ', '.join(f"{x.split(':')[1]}={decl[x]['lines']}" for x in sorted(c, key=lambda x: -decl[x]['lines']) if cat(x, PR) == 'P3-ins'))
for t in TRUST:
    print('NAMED TRUST', t.split(':')[1], 'lines', decl[t]['lines'], 'cat', cat(t, PR))
for t in PREM:
    print('PRE-STATE PREMISE', t.split(':')[1], 'lines', decl[t]['lines'])
# O2: the bytes chain end's closure, by owner
o2 = closure(['perc.InsBytesD:entry-on-bytes3']); t = {}
for x in o2:
    m = decl[x]['mod']; k = 'svm' if m.startswith('svm.') else ('declared module' if m.startswith('perc.Prog.Ins') or m in ('perc.InsBytesD', 'perc.Ins.Layout') else m)
    t[k] = t.get(k, 0) + decl[x]['lines']
print('O2 entry-on-bytes3 closure', sorted(t.items(), key=lambda z: -z[1])[:14])
