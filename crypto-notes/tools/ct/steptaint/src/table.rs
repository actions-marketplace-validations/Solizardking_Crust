//! What is assumed of each instruction.  A mnemonic that is not listed here stops the run.
use iced_x86::Mnemonic;

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Class {
    Unknown,
    Nothing, // moves no data
    Own,     // has a rule of its own in step()
    Copy,    // byte i of the result is byte i of the source (at most group bytes); the rest is constant
    Lanes,   // each group of bytes of the result depends on the same group of the sources; group 64: on everything
    Bits,    // mask registers, bit by bit
}
pub const SAME: u8 = 1; // a constant if both sources are one register
pub const MXCSR: u8 = 2; // multiplies or computes in floating point: needs MXCSR = 0x1fbf
pub const SLOW: u8 = 4; // time depends on the operands
pub const MOVE: u8 = 8; // moves bits to places that depend on a control operand alone (set below, from MOVES)
pub const DOUBLES: u8 = 32; // floating point: operands and results have to be zeros or normal numbers (set below, by name)
pub const COUNT: u8 = 16; // shifts: a count in a register holds for all lanes, and may leave the flags as they are

/// element: bytes of the result per bit of a mask (0: not stated, as in rows that mix sizes; a mask then clears nothing); for kmov and Bits the width.
#[derive(Clone, Copy)]
pub struct Rule { pub class: Class, pub group: usize, pub element: usize, pub flags: u8 }

use Class::*;
const TABLE: &[(Class, usize, usize, u8, &str)] = &[
    (Nothing, 0, 0, 0, "nop endbr64 lfence mfence sfence pause prefetcht0 prefetcht1 prefetcht2 prefetchnta prefetchw fldz ffreep emms wait cld clflush clflushopt
        jmp ja jae jb jbe je jg jge jl jle jne jno jnp jns jo jp js jrcxz"),
    (Own, 0, 0, 0, "push pop call ret leave xchg movsb movsq stosb stosd stosq vzeroupper vzeroall fstp ldmxcsr vldmxcsr stmxcsr vstmxcsr cpuid xgetbv"),
    (Lanes, 64, 0, 0, "cmpxchg xadd bsf bsr cmovp cmovnp setp setnp cwd xtest pcmpistri vpcmpistri"),
    // floating point, but for the vector forms on doubles below
    (Lanes, 64, 0, SLOW, "ucomisd ucomiss comisd comiss addsd addss subsd subss mulsd mulss minsd minss maxsd maxss cmpsd cmpss roundsd roundss sqrtss
        cvtsi2sd cvtsi2ss cvttsd2si cvttss2si cvtsd2si cvtss2si cvtss2sd cvtsd2ss addpd addps subpd subps mulpd mulps divpd divps sqrtpd
        vucomisd vucomiss vcomisd vcomiss vaddsd vaddss vsubsd vsubss vmulsd vmulss vminsd vminss vmaxsd vmaxss vcmpsd vcmpss vroundsd vroundss vsqrtss
        vcvtsi2sd vcvtsi2ss vcvttsd2si vcvttss2si vcvtsd2si vcvtss2si vcvtss2sd vcvtsd2ss vaddps vsubps vmulps vminpd vmaxpd vroundpd
        vfmadd132sd vfmadd213sd vfmadd231sd vfmsub132sd vfmsub213sd vfmsub231sd vfnmadd132sd vfnmadd213sd vfnmadd231sd
        cvtdq2pd cvttpd2dq vcvtdq2pd vcvttpd2dq vcvtpd2dq vcvtdq2ps vcvttps2dq
        vcvtqq2pd vcvtuqq2pd vcvtpd2qq vcvttpd2qq vcvttpd2uqq vcvtudq2pd vcvtusi2sd vcvttsd2usi vcvtps2pd vcvtpd2ps vcvtps2dq cvtdq2ps cvttps2dq cvtps2pd cvtpd2ps
        cmppd cmpps vcmppd vcmpps minpd maxpd minps maxps vminps vmaxps roundpd vroundps vrndscalesd vrndscaleps vhaddpd vaddsubpd vscalefpd vgetexppd vgetmantpd vrangepd
        vfmadd132ps vfmadd213ps vfmadd231ps vfmadd132ss vfmadd213ss vfmadd231ss vfmaddsub132pd vfmaddsub213pd vfmaddsub231pd vfmsubadd132pd vfmsubadd213pd vfmsubadd231pd
        vcompresspd vcompressps vexpandpd vexpandps vpconflictd vpconflictq"),
    (Own, 0, 0, SLOW, "vpgatherdd vpgatherdq vpgatherqd vpgatherqq vgatherdpd vgatherqpd vgatherdps vgatherqps"),
    (Own, 0, 0, 0, "vpscatterdd vpscatterdq vpscatterqd vpscatterqq vscatterdpd vscatterqpd vscatterdps vscatterqps"),
    (Copy, 64, 0, 0, "mov movzx movdqa movdqu movaps movups movapd movupd vmovdqa vmovdqu lddqu vlddqu movntdq vmovntdq movntps vmovntps movnti movntdqa vmovntdqa movntpd vmovntpd"),
    (Copy, 64, 1, 0, "vmovdqu8"), (Copy, 64, 2, 0, "vmovdqu16"), (Copy, 64, 4, 0, "vmovdqu32 vmovdqa32 vmovaps vmovups"),
    (Copy, 64, 8, 0, "vmovdqu64 vmovdqa64 vmovapd vmovupd"), (Copy, 2, 0, 0, "vmovw"), (Copy, 4, 0, 0, "movd vmovd"), (Copy, 8, 0, 0, "movq vmovq"),
    (Copy, 1, 1, 0, "kmovb"), (Copy, 2, 2, 0, "kmovw"), (Copy, 4, 4, 0, "kmovd"), (Copy, 8, 8, 0, "kmovq"),
    (Bits, 0, 1, 0, "kandb korb knotb kshiftlb kshiftrb"), (Bits, 0, 1, SAME, "kxorb kxnorb kandnb"),
    (Bits, 0, 2, 0, "kandw korw knotw kshiftlw kshiftrw"), (Bits, 0, 2, SAME, "kxorw kxnorw kandnw"),
    (Bits, 0, 4, 0, "kandd kord knotd kshiftld kshiftrd"), (Bits, 0, 4, SAME, "kxord kxnord kandnd"),
    (Bits, 0, 8, 0, "kandq korq knotq kshiftlq kshiftrq"), (Bits, 0, 8, SAME, "kxorq kxnorq kandnq"),
    // general registers
    (Lanes, 64, 0, 0, "adc adcx add adox and bextr blsi blsmsk blsr bswap bt btc btr bts bzhi cbw cdq cdqe clc cmc cqo cwde dec imul inc lea
        lzcnt movbe movsx movsxd mul mulx neg not or pdep pext popcnt rorx sarx shlx shrx stc test tzcnt
        cmova cmovae cmovb cmovbe cmove cmovg cmovge cmovl cmovle cmovne cmovno cmovns cmovo cmovs
        seta setae setb setbe sete setg setge setl setle setne setno setns seto sets
        kortestb kortestw kortestd kortestq ktestb ktestw ktestd ktestq kaddb kaddw kaddd kaddq kunpckbw kunpckwd kunpckdq"),
    (Lanes, 64, 0, SAME, "xor sub sbb cmp andn"), (Lanes, 64, 0, COUNT, "shl sal shr sar rol ror rcl rcr shld shrd"),
    (Lanes, 64, 0, SLOW, "div idiv divsd divss vdivsd vdivss vdivpd vdivps sqrtsd vsqrtsd vsqrtpd vsqrtps
        vpcompressb vpcompressw vpcompressd vpcompressq vpexpandb vpexpandw vpexpandd vpexpandq"),
    // vectors, within elements
    (Lanes, 1, 0, 0, "pand por vpand vpor vpblendd vpblendw vblendpd vblendps vpblendvb andps orps andpd orpd"),
    (Lanes, 1, 0, SAME, "pxor vpxor pandn vpandn xorps xorpd"),
    (Lanes, 1, 4, 0, "vpandd vpord vpternlogd vpblendmd vandps vorps"), (Lanes, 1, 4, SAME, "vpxord vpandnd vxorps vandnps"),
    (Lanes, 1, 8, 0, "vpandq vporq vpternlogq vpblendmq vblendmpd vandpd vorpd"), (Lanes, 1, 8, SAME, "vpxorq vpandnq vxorpd vandnpd"),
    (Lanes, 1, 1, 0, "paddb vpaddb vpaddusb vpminub vpmaxub vpblendmb vptestmb vptestnmb vpcmpb vpcmpub vpmovb2m vpmovm2b vpabsb vpsignb"),
    (Lanes, 1, 1, SAME, "psubb vpsubb pcmpeqb vpcmpeqb pcmpgtb vpcmpgtb"),
    (Lanes, 2, 2, 0, "paddw vpaddw vpmaxsw vpblendmw vptestmw vptestnmw vpcmpw vpcmpuw vpmovw2m vpmovm2w"),
    (Lanes, 2, 2, SAME, "psubw vpsubw pcmpeqw vpcmpeqw pcmpgtw vpcmpgtw"), (Lanes, 2, 2, COUNT, "psllw psrlw psraw vpsllw vpsrlw vpsraw"),
    (Lanes, 4, 4, 0, "paddd vpaddd vpmaxud vpminud vpmaxsd vpminsd vpsignd vpabsd vpsllvd vpsrlvd vpsravd vblendvps vptestmd vptestnmd vpcmpd vpcmpud
        vpmovd2m vpmovm2d vprold vprord"),
    (Lanes, 4, 4, SAME, "psubd vpsubd pcmpeqd vpcmpeqd pcmpgtd vpcmpgtd"), (Lanes, 4, 4, COUNT, "pslld psrld psrad vpslld vpsrld vpsrad"),
    (Lanes, 4, 4, MXCSR, "pmulld vpmulld pmaddwd vpmaddwd vpdpwssd vpdpbusd"),
    (Lanes, 2, 2, MXCSR, "pmullw pmulhw pmulhuw pmulhrsw pmaddubsw vpmullw vpmulhw vpmulhuw vpmulhrsw vpmaddubsw"),
    (Lanes, 2, 2, 0, "pminsw pmaxsw psubusw paddusw vpminsw vpminuw vpmaxuw vpabsw vpsignw vpsllvw vpsrlvw vpsravw vpaddsw vpsubsw vpaddusw vpsubusw vpavgw
        vpshldw vpshrdw vpshldvw vpshrdvw vpopcntw"),
    (Lanes, 1, 1, 0, "pminub pmaxub psubusb vpsubusb vpaddsb vpsubsb vpminsb vpmaxsb vpavgb vpopcntb"),
    (Lanes, 4, 4, 0, "vprolvd vprorvd vpshldd vpshrdd vpshldvd vpshrdvd vpopcntd"), (Lanes, 8, 8, 0, "psadbw vpsadbw vpopcntq"),
    (Lanes, 16, 2, 0, "vpshuflw vpshufhw vpackssdw"), (Lanes, 16, 0, 0, "packssdw packsswb vphaddw vphaddd vphsubw vphsubd unpcklps unpcklpd"),
    (Lanes, 64, 4, 0, "vpmovsxwd"),
    (Lanes, 64, 0, 0, "vpshufbitqmb vpmovswb vpmovuswb vpmovsdw vpmovusdw vpmovsdb vpmovusdb pinsrw pextrw pinsrb pextrb vphminposuw"),
    (Lanes, 8, 8, 0, "paddq vpaddq vpabsq vpsllvq vpsrlvq vpsravq vprolq vprorq vprolvq vprorvq vpshldq vpshrdq vpshldvq vpshrdvq vblendvpd
        vpmaxuq vpminuq vpmaxsq vpminsq vptestmq vptestnmq vpcmpq vpcmpuq vpmovq2m vpmovm2q"),
    (Lanes, 8, 8, SAME, "psubq vpsubq pcmpeqq vpcmpeqq vpcmpgtq"), (Lanes, 8, 8, COUNT, "psllq psrlq vpsllq vpsrlq vpsraq"),
    (Lanes, 8, 8, MXCSR, "pmuludq vpmuludq pmuldq vpmuldq vpmullq vpmadd52luq vpmadd52huq vaddpd vsubpd vmulpd vreducepd vrndscalepd
        vfmadd132pd vfmadd213pd vfmadd231pd vfmsub132pd vfmsub213pd vfmsub231pd vfnmadd132pd vfnmadd213pd vfnmadd231pd
        vfnmsub132pd vfnmsub213pd vfnmsub231pd"),
    (Lanes, 1, 1, 0, "psignb"), (Lanes, 8, 1, 0, "vpmultishiftqb vgf2p8affineqb vgf2p8affineinvqb"), (Lanes, 8, 4, 0, "vmovshdup vmovsldup"),
    (Lanes, 1, 1, 0, "gf2p8mulb vgf2p8mulb"), (Lanes, 8, 0, 0, "gf2p8affineqb gf2p8affineinvqb"),
    (Lanes, 16, 0, 0, "aesenc aesenclast aesdec aesdeclast aesimc aeskeygenassist vaesenc vaesenclast vaesdec vaesdeclast vaesimc vaeskeygenassist pclmulqdq vpclmulqdq"),
    (Lanes, 64, 0, 0, "sha1rnds4 sha1nexte sha1msg1 sha1msg2 sha256rnds2 sha256msg1 sha256msg2 crc32 pblendvb"),
    (Lanes, 1, 0, 0, "pblendw blendps blendpd"), (Lanes, 1, 0, SAME, "andnps andnpd"),
    (Lanes, 64, 0, 0, "pmovzxbw pmovzxbd pmovzxwd pmovzxwq pmovsxbw pmovsxbd pmovsxbq pmovsxwd pmovsxwq pmovsxdq movmskpd vtestps vtestpd"),
    (Lanes, 4, 0, 0, "pminud pmaxud pminsd pmaxsd pabsd psignd"), (Lanes, 2, 0, 0, "pminuw pmaxuw pabsw psignw paddsw psubsw"), (Lanes, 8, 0, SAME, "pcmpgtq"),
    (Lanes, 16, 0, 0, "phaddw phaddd movddup movshdup movsldup unpckhps unpckhpd"), (Lanes, 16, 4, 0, "vunpcklps vunpckhps"),
    (Lanes, 1, 0, 0, "paddsb psubsb paddusb pavgb pmaxsb pminsb pabsb"), (Lanes, 2, 0, 0, "pavgw"), (Lanes, 4, 4, 0, "vplzcntd"), (Lanes, 8, 8, 0, "vplzcntq"),
    (Lanes, 4, 4, MXCSR, "vpdpwssds vpdpbusds"), (Lanes, 1, 4, 0, "vblendmps"), (Lanes, 64, 4, 0, "vpermi2ps vpermt2ps vinserti32x8 vinsertf32x8 vextracti32x8 vextractf32x8
        vbroadcasti32x2 vbroadcasti32x8 vbroadcastf32x8"),
    (Lanes, 64, 0, 0, "lahf sahf insertps vinsertps extractps vextractps vpmovsqd vpmovusqd vpmovsqw vpmovusqw vpmovsqb vpmovusqb vpbroadcastmb2q vpbroadcastmw2d
        phsubw phsubd phminposuw blendvpd blendvps"),
    // vectors, within 16 bytes and across
    (Lanes, 16, 0, 0, "pshufb pshufd pshuflw pshufhw palignr pslldq psrldq vpslldq vpsrldq shufps shufpd movhlps movlhps punpcklbw punpcklwd punpckldq
        punpcklqdq punpckhbw punpckhwd punpckhdq punpckhqdq packuswb packusdw"),
    (Lanes, 16, 1, 0, "vpshufb vpalignr vpunpcklbw vpunpckhbw vpackuswb vpacksswb"), (Lanes, 16, 2, 0, "vpunpcklwd vpunpckhwd vpackusdw"),
    (Lanes, 16, 4, 0, "vpshufd vshufps vpunpckldq vpunpckhdq vpermilps"),
    (Lanes, 16, 8, 0, "vshufpd vpermilpd vpunpcklqdq vpunpckhqdq vunpcklpd vunpckhpd vmovddup"),
    (Lanes, 64, 1, 0, "vpermb vpermi2b vpermt2b"), (Lanes, 64, 2, 0, "vpermw vpermi2w vpermt2w"),
    (Lanes, 64, 4, 0, "vpermd vpermps vpermi2d vpermt2d"), (Lanes, 64, 8, 0, "vpermq vpermpd vpermi2q vpermt2q vpermi2pd vpermt2pd"),
    (Lanes, 64, 4, 0, "valignd vshufi32x4 vshuff32x4 vinserti32x4 vinsertf32x4"),
    (Lanes, 64, 8, 0, "valignq vshufi64x2 vshuff64x2 vinserti64x2 vinsertf64x2 vinserti64x4 vinsertf64x4"),
    (Lanes, 64, 1, 0, "vpbroadcastb"), (Lanes, 64, 2, 0, "vpbroadcastw vpmovzxbw vpmovsxbw"),
    (Lanes, 64, 4, 0, "vpbroadcastd vbroadcastss vbroadcasti32x4 vbroadcastf32x4 vextracti32x4 vextractf32x4 vpmovzxbd vpmovsxbd vpmovzxwd"),
    (Lanes, 64, 8, 0, "vpbroadcastq vbroadcastsd vbroadcasti64x2 vbroadcastf64x2 vbroadcasti64x4 vbroadcastf64x4 vextracti64x2 vextractf64x2
        vextracti64x4 vextractf64x4 vpmovzxbq vpmovsxbq vpmovzxwq vpmovsxwq vpmovzxdq vpmovsxdq"),
    (Lanes, 64, 0, 0, "vbroadcasti128 vbroadcastf128 vextracti128 vextractf128 vinserti128 vinsertf128 vperm2i128 vperm2f128 movsd vmovsd movss vmovss vmovhps vmovhpd
        vmovlps vmovlpd vmovhlps vmovlhps movhps movlps movhpd movlpd pinsrq pinsrd pextrq pextrd vpinsrb vpinsrw vpinsrd vpinsrq vpextrb vpextrw vpextrd
        vpextrq pmovmskb vpmovmskb vmovmskpd movmskps vmovmskps ptest vptest vpmaskmovd vpmaskmovq vmaskmovpd vmaskmovps pmovzxbq pmovzxdq insertq extrq vpmovqb vpmovqw vpmovqd vpmovdb vpmovdw vpmovwb"),
];

const MOVES: &str = "movhlps movlhps movhps movlps movhpd movlpd pshufb pshufd pshuflw pshufhw shufps shufpd palignr pslldq psrldq unpcklps unpcklpd
    punpcklbw punpcklwd punpckldq punpcklqdq punpckhbw punpckhwd punpckhdq punpckhqdq
    vpblendd vpblendw vblendpd vblendps vpblendvb vblendvpd vblendvps vpand vpandn vpor
    vpshufb vpalignr vpslldq vpsrldq vpshufd vpshuflw vpshufhw vshufps vshufpd vpermilps vpermilpd vmovddup vmovshdup vmovsldup
    vpunpcklbw vpunpckhbw vpunpcklwd vpunpckhwd vpunpckldq vpunpckhdq vpunpcklqdq vpunpckhqdq vunpcklpd vunpckhpd
    vpermb vpermw vpermd vpermq vpermps vpermpd vpermi2b vpermi2w vpermi2d vpermi2q vpermi2pd vpermt2b vpermt2w vpermt2d vpermt2q vpermt2pd vpmultishiftqb
    valignd valignq vshufi32x4 vshuff32x4 vshufi64x2 vshuff64x2 vperm2i128 vperm2f128 vinserti128 vinsertf128 vinserti32x4 vinsertf32x4 vinserti64x2 vinsertf64x2
    vinserti64x4 vinsertf64x4 vextracti128 vextractf128 vextracti32x4 vextractf32x4 vextracti64x2 vextractf64x2 vextracti64x4 vextractf64x4
    vpbroadcastb vpbroadcastw vpbroadcastd vpbroadcastq vbroadcastss vbroadcastsd vbroadcasti128 vbroadcastf128 vbroadcasti32x4 vbroadcastf32x4
    vbroadcasti64x2 vbroadcastf64x2 vbroadcasti64x4 vbroadcastf64x4 vmovhps vmovhpd vmovlps vmovlpd vmovhlps vmovlhps
    vpmovzxbw vpmovsxbw vpmovzxbd vpmovsxbd vpmovzxwd vpmovsxwd vpmovzxbq vpmovsxbq vpmovzxwq vpmovsxwq vpmovzxdq vpmovsxdq vpmovqb vpmovqw vpmovqd vpmovdb vpmovdw vpmovwb";

pub fn rules() -> Vec<Rule> {
    let mut by_name = std::collections::HashMap::new();
    for &(class, group, element, flags, names) in TABLE {
        for name in names.split_whitespace() {
            let flags = flags | if flags & MXCSR != 0 && name.ends_with("pd") { DOUBLES } else { 0 } | if MOVES.split_whitespace().any(|n| n == name) { MOVE } else { 0 };
            assert!(by_name.insert(name, Rule { class, group, element, flags }).is_none(), "{name} is listed twice");
        }
    }
    let all: Vec<Rule> = Mnemonic::values().map(|m| by_name.remove(format!("{m:?}").to_lowercase().as_str())
        .unwrap_or(Rule { class: Unknown, group: 0, element: 0, flags: 0 })).collect();
    assert!(by_name.is_empty(), "not known to the decoder: {:?}", by_name.keys());
    all
}
