# Read by build.sh.  A stock Memcheck reports branches and addresses.  These changes make it report each division and each
# operation in floating point with a marked operand, leave the marks of a value that it has reported, and not mark fresh stack.
test='op == Iop_DivModU64to32'
for op in DivModS64to32 DivModU128to64 DivModS128to64 DivModU64to64 DivModS64to64 DivModU32to32 DivModS32to32 \
  DivU32 DivS32 DivU64 DivS64; do
  test="$test || op == Iop_$op"
done
report='complainIfUndefined(mce, atom1, NULL); complainIfUndefined(mce, atom2, NULL);'
if [ "${PLAIN:-}" = divisions ]; then
  sed -i "/^IRAtom\* expr2vbits_Binop /,/switch (op) {/s/^ *switch (op) {/   if ($test) { $report }\n&/" memcheck/mc_translate.c
  grep -q 'Iop_DivS64) { complain' memcheck/mc_translate.c
  return
fi
# Operations in floating point are known by name. Moves, changes of sign and decimal forms are left out.
floats=$(cc -fpreprocessed -E -P VEX/pub/libvex_ir.h | grep -oE 'Iop_\w+' | sort -u |
  grep -E 'F(16|32|64|128)|[0-9]F0?x' | grep -vE 'Reinterp|(HL|HI|LO)to|D(32|64|128)|_(Abs|Neg)[0-9]*F')
cases() { grep "$1" <<<"$floats" | sed 's/.*/case &:/' | tr '\n' ' '; }
# The report names the size 754. The scalar forms read the lowest lane alone, and the result keeps its marks.
cat > floats.c <<END
#include "pub_tool_debuginfo.h"
#include "pub_tool_guest.h"
#include "pub_tool_seqmatch.h"

static Bool isFloat ( IROp op )
{
   switch (op) {
      $(cases .)
         return True;
      default:
         return False;
   }
}

static void complainOfFloat ( MCEnv* mce, IROp op, IRExpr** operands )
{
   IRAtom *marks = mkU64(0), *origin = mkU32(0);
   for (IRExpr** e = operands; *e; e++) {
      IRType type = shadowTypeV(typeOfIRExpr(mce->sb->tyenv, *e));
      IRAtom* v = assignNew('V', mce, type, expr2vbits(mce, *e, HuOth));
      switch (op) {
         $(cases 64F0x)
            v = assignNew('V', mce, Ity_I64, unop(Iop_V128to64, v));
            break;
         $(cases 32F0x)
            v = assignNew('V', mce, Ity_I32, unop(Iop_V128to32, v));
            break;
         default:
            break;
      }
      if (type == Ity_V256)
         v = mkUifUV128(mce, assignNew('V', mce, Ity_V128, unop(Iop_V256toV128_0, v)),
                             assignNew('V', mce, Ity_V128, unop(Iop_V256toV128_1, v)));
      marks = mkUifU64(mce, marks, mkPCastTo(mce, Ity_I64, v));
      if (MC_(clo_mc_level) == 3)
         origin = assignNew('B', mce, Ity_I32,
                            binop(Iop_Max32U, origin, assignNew('B', mce, Ity_I32, schemeE(mce, *e))));
   }
   IRDirty* di = unsafeIRDirty_0_N(2, "MC_(helperc_value_checkN_fail_w_o)",
      VG_(fnptr_to_fnentry)(&MC_(helperc_value_checkN_fail_w_o)),
      mkIRExprVec_2(mkU64(754), assignNew('B', mce, Ity_I64, unop(Iop_32Uto64, origin))));
   di->guard = mkPCastTo(mce, Ity_I1, marks);
   setHelperAnns(mce, di);
   stmt('V', mce, IRStmt_Dirty(di));
}

#if defined(VGA_arm64)
#define FIRST guest_X0
#define SECOND guest_X1
#define FLOAT guest_Q0
#else
#define FIRST guest_RDI
#define SECOND guest_RSI
#define FLOAT guest_YMM0
#endif

/* Conversions from and to 128 bits are calls of code in integers, so their arguments are read on entry. */
static void complainIfConversion ( MCEnv* mce, Addr at )
{
   const HChar* name;
   if (!VG_(get_fnname_if_entry)(VG_(current_DiEpoch)(), at, &name))
      return;
   if (VG_(string_match)("*__float*ti?f", name))
      complainOfFloat(mce, Iop_INVALID, mkIRExprVec_2(IRExpr_Get(offsetof(VexGuestArchState, FIRST), Ity_I64),
                                                      IRExpr_Get(offsetof(VexGuestArchState, SECOND), Ity_I64)));
   if (VG_(string_match)("*__fix*?fti", name))
      complainOfFloat(mce, Iop_INVALID, mkIRExprVec_1(IRExpr_Get(offsetof(VexGuestArchState, FLOAT),
                                                      VG_(string_match)("*sfti", name) ? Ity_I32 : Ity_I64)));
}

END
# Each line goes before the first switch of the function that handles operations on one to four values. The
# instructions fxam and fxtract are calls of helpers. A value that has been reported keeps its marks.
awk -v integers="   if ($test) { $report }" '
  function floats(n, v) { return "   if (isFloat(op)) complainOfFloat(mce, op, mkIRExprVec_" n "(" v "));" }
  /^static void complainIfUndefined \(/ && !/;$/ { while ((getline text < "floats.c") > 0) print text; done++; keep = 1 }
  keep && sub(/if \(vatom->tag == Iex_RdTmp\)/, "if (0)") { keep = 0; done++ }
  /^IRExpr\* expr2vbits_Unop / { line = floats(1, "atom") }
  /^IRAtom\* expr2vbits_Binop / { line = integers "\n" floats(2, "atom1, atom2") }
  /^IRAtom\* expr2vbits_Triop / { line = floats(2, "atom2, atom3") }
  /^IRAtom\* expr2vbits_Qop / { line = floats(3, "atom2, atom3, atom4") }
  line && /^ *switch \(op\) \{/ { print line; line = ""; done++ }
  /return mkLazyN\( mce, e->Iex.CCall.args,/ {
    print "         if (VG_(string_match)(\"*_FX*\", e->Iex.CCall.cee->name))"
    print "            complainOfFloat(mce, Iop_INVALID, e->Iex.CCall.args);"
    done++
  }
  { print }
  /complainIfUndefined\( &mce, st->Ist.Exit.guard, NULL \);/ { last = 1 }
  last && /case Ist_IMark:/ { print "            complainIfConversion(&mce, st->Ist.IMark.addr);"; last = 0; done++ }
  END { exit done != 8 }' memcheck/mc_translate.c > changed.c
mv changed.c memcheck/mc_translate.c
sed -i '/^void do_AbiHint/,/^{/s/^{/{ return;/' memcheck/mc_translate.c
sed -i -E '/new_mem_stack_signal/!s/^( *)VG_\(track_(new|die)_mem_stack/\1if (0) VG_(track_\2_mem_stack/' memcheck/mc_main.c
# A dynamic linker without symbols is no reason to stop.
sed -i -E 's/^( +)complain_about_stripped_glibc_ldso$/\1NULL/' coregrind/m_redir.c
# Blocks with fused operations are cut shorter, since their reports would pass the size that Valgrind translates.
sed -i 's|(n_instrs_allowed - 2) / 2|(n_instrs_allowed - 2) / 6|' VEX/*/guest_generic_bb_to_IR.c
grep -q '(n_instrs_allowed - 2) / 6' VEX/*/guest_generic_bb_to_IR.c
grep -q '^{ return;' memcheck/mc_translate.c
grep -q 'if (0) VG_(track_die_mem_stack)' memcheck/mc_main.c
