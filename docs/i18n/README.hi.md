<h1 align="center">Crust</h1>

<p align="center"><strong>Solana programs के लिए एक भाषा, जिनके rules आप जाँच सकते हैं।</strong></p>

<p align="center">
  <a href="https://studio.crust.trade/#program=agent_budget"><strong>अपने browser में आज़माएँ</strong></a>
  · <a href="#quickstart"><strong>Quickstart</strong></a>
  · <a href="../INDEX.md">Docs</a>
  · <a href="#benchmarks">Benchmarks</a>
  · <a href="https://bounty.crust.trade/contribute"><strong>योगदान करें</strong></a>
  · <a href="https://crust.trade">Website</a>
  · <a href="https://x.ai/bot/ndRfSS3Jj4l3F8qHm-5KO"><strong>Grok पर Crust Bot पाएँ</strong></a>
  · <a href="https://discord.gg/GHHR4vXNk">Discord</a>
  · <a href="https://x.com/crustlanguage">X</a>
</p>

<p align="center">
  <a href="https://bounty.crust.trade/contribute"><img src="https://bounty.crust.trade/api/board.svg" alt="Live Crust bounty board: खुले, active, accepted और paid slots, और उन पर काम करने वाले GitHub accounts. वही data BOUNTIES.md में भी है।" width="100%"></a>
</p>

<p align="center">
  <a href="https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml/badge.svg" alt="Preview checks"></a>
  <a href="https://github.com/Solizardking/Crust/actions/workflows/x402-settlement.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/x402-settlement.yml/badge.svg" alt="x402 settlement"></a>
  <a href="https://github.com/Solizardking/Crust/actions/workflows/ctc1-developer-preview.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/ctc1-developer-preview.yml/badge.svg" alt="CTC1 developer preview"></a>
</p>

एक program और उसके rules एक ही `.crust` file में लिखें। Crust उसे sBPF v3 में compile करता है और Z3 solver से compiled bytes पर rules को prove करता है। हर result के साथ एक receipt आता है जो बताता है कि क्या जाँचा गया और क्या नहीं।

> [!IMPORTANT]
> Crust एक developer preview है। यह [Apache 2.0](../../LICENSING.md) के तहत open source है, commercial उपयोग समेत। इसका कोई स्वतंत्र audit (independent audit) नहीं हुआ है, इसलिए अभी इस पर असली funds का भरोसा न करें।

## इसे काम करते देखें

एक AI agent के लिए spending limit. [Studio में खोलें](https://studio.crust.trade/#program=agent_budget), इसे prove करें, फिर एक rule तोड़ें:

```crust
account Budget {
    owner: key,
    agent: key,
    limit: u64,
    spent: u64,

    always spent <= limit;
    always owner == old(owner);
}

instruction spend(budget: mut Budget, agent: signer, amount: u64) {
    require agent == budget.agent;
    require amount > 0;
    require amount <= budget.limit - budget.spent;
    budget.spent = budget.spent + amount;
    ensure budget.spent == old(budget.spent) + amount;
}
```

`crust program` हर `always` और `ensure` को सभी संभव inputs के लिए prove करता है, या आपको एक ऐसा input दिखाता है जो उनमें से किसी एक को तोड़ता है। यह [starter program](../../examples/programs/agent_budget.crust) का हिस्सा है।

<a id="crust-for-solanasvm-developers"></a>

<a id="quickstart"></a>

## Quickstart

Linux या macOS, Python 3.10 या उससे नया। किसी wallet या RPC endpoint की ज़रूरत नहीं।

```bash
curl -fsSL https://crust.trade/install.sh | sh
crust new solana-program --out my_program.crust
crust program my_program.crust --out-dir build
```

आपको program, उसका IDL और एक proof receipt मिलता है। [`install.sh`](../../install.sh) केवल current user के लिए काम करता है और कभी sudo का उपयोग नहीं करता। Lean specs के लिए `-s -- --lean` जोड़ें, या हटाने के लिए `-s -- --uninstall`।

किसी checkout से, `./crust` का उपयोग करें और solver खुद install करें:

```bash
python3 -m pip install z3-solver==5.5.0
./crust new solana-program --out my_program.crust
./crust program my_program.crust --out-dir build
```

| अगला कदम | Guide |
| --- | --- |
| Solana पर नए हैं | [यहाँ से शुरू करें](https://crust.trade/start), [beginner's guide](../beginners-guide.md), [five-minute guide](../FIVE-MINUTES.md), [simple-English quickstart](../../GETTING_STARTED.md) |
| किसी दूसरी chain से आ रहे हैं | [जिस chain को आप जानते हैं, वहाँ से शुरू करें](../COMING-FROM.md) |
| एक app बना रहे हैं | [Python और TypeScript SDK](../../sdk/README.md) |
| एक AI agent के साथ काम कर रहे हैं | [Runbook](../../CRUST.md), [skill file](../../SKILL.md), या `https://crust.trade/mcp` पर MCP server |

## आप क्या कर सकते हैं

| मुझे करना है | Command | Guide |
| --- | --- | --- |
| एक Solana program लिखना और उसके rules prove करना | `crust program` | [एक program लिखें](../write-a-program.md) |
| लिखने से पहले Lean 4 में एक design prove करना | `crust prove`, `crust verify` | [Toolchain](../crust-toolchain.md) |
| एक C function में bug ढूँढना या उसकी संभावना खत्म करना | `crust prove-c`, `crust verify-c` | [Crust-C उदाहरण](../../fixtures/crust-c/swap_quote/README.md) |
| 14 native sBPF v3 targets में से एक build करना | `crust compile` | [Language और targets](../language.md) |
| एक compiled `.so` जाँचना | `crust verify-artifact` | [एक artifact verify करें](../verify-artifact.md) |
| देखना कि compute units कहाँ जाते हैं | `crust cu-report`, `crust bench` | [CU report](../cu-report.md), [bench](../crust-bench.md) |
| IDLs convert करना और clients generate करना | `crust idl-import`, `idl-export`, `client-gen` | [IDL](../anchor-idl.md), [clients](../client-gen.md) |
| Rootbit programs के साथ काम करना | `crust rootbit-compile`, `rootbit-audit` | [Rootbit bridge](../rootbit-bridge.md) |

`crust program` एक ही step में compile और prove करता है। बाकी commands अलग हैं: किसी spec को prove करना उसे compile नहीं करता, और `crust compile` कुछ भी prove नहीं करता।

<details>
<summary><strong>अलग-अलग workflows एक साथ कैसे fit होते हैं</strong></summary>

<p align="center">
  <img src="../assets/readme-lanes.svg" alt="तीन अलग workflows. Model को prove करें: spec, prove, receipt, verify. Program को build और check करें: kernel, compile, verify-artifact, bench. Clients generate करें: ABI या IDL, idl-export, client-gen।" width="100%">
  <img src="../assets/readme-hero.svg" alt="usdc_checkout spec की 3 में से 3 obligations model level पर proved हैं।" width="100%">
</p>

दूसरी तस्वीर [`usdc_checkout.crust`](../../chains/demos/usdc_checkout.crust) है, एक ऐसी spec जिसके पीछे कोई program नहीं है, जिसे Lean ने जाँचा है।

</details>

## Crust Model Check

हर pull request पर [Crust Model Check](https://github.com/marketplace/actions/crust-model-check) चलाएँ। इसे `.github/workflows/crust.yml` के रूप में save करें और `spec` को अपनी file की ओर इंगित करें:

```yaml
name: Crust Model Check
on: [pull_request]
permissions:
  contents: read
jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          persist-credentials: false
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'
      - uses: Solizardking/Crust@1ff00474c9c938ec1839e149b9ee8eb79171d806
        id: crust
        with:
          mode: check
          spec: specs/payment.crust
      - run: echo "Evidence = ${{ steps.crust.outputs.fidelity }}"
```

उदाहरण action को एक specific commit पर pin करता है। एक सफल `check` `source-check-only` report करता है और Lean नहीं चलाता। Action specs को compile भी कर सकता है और एक बने हुए program को prove भी कर सकता है। Proofs के लिए, `z3-solver` install करें और `require-proved: 'true'` set करें; दोनों के बिना, एक pass कोई proof नहीं है। देखें [action guide](../github-action.md)।

**आपके project में कोई Crust code नहीं है?** `mode: receipt` किसी भी Solana repository में काम करता है। यह record करता है कि हर run ने क्या build किया, और इसे किसी wallet, key या RPC की ज़रूरत नहीं। [एक step में जोड़ें](../build-receipt.md#add-it-to-your-repository)।

<a id="what-is-proved"></a>

## क्या proved है

एक proof केवल उसी चीज़ को cover करता है जिसका वह नाम लेता है। इस repository में ये evidence के प्रकार हैं, और हर एक कहाँ रुकता है।

| Evidence | यह क्या cover करता है | यह क्या cover नहीं करता | उदाहरण |
| --- | --- | --- | --- |
| **Program proof** | Z3 दिखाता है कि compiled bytes आपके source से match करते हैं और आपके लिखे हर rule सभी inputs पर लागू होते हैं | वे rules जो आपने नहीं लिखे, compute units, runtime | [एक program लिखें](../write-a-program.md#what-is-proved) |
| **Model proof** | Lean 4 spec के बारे में statements जाँचता है | Compiled program | [x402 settlement](../x402-settlement.md): 19 में से 19 obligations |
| **C subset proof** | Lean 4 Crust के C11 model में एक C function जाँचता है | किसी C compiler का machine code | [`swap_quote`](../../fixtures/crust-c/swap_quote/README.md): एक overflow bug ढूँढता है, fix को prove करता है |
| **Bytecode check** | Z3 को कोई ऐसा input नहीं मिलता जहाँ ELF और उसकी spec असहमत हों | Compute units, syscalls, CPI, runtime | Counter, और [दो finance operations](../../verify/receipts/finance-proofs.json) तथा unknown opcodes |
| **Exact-ELF proof** | Lean 4 एक specific 880-byte transfer program जाँचता है | Loader और वे sBPF rules जिन्हें वह मानता है | [CTC1 transfer](../crust-token-native.md) |
| **Local measurement** | एक test VM में listed inputs पर compute units | कोई अन्य input, fees, live network behavior | [Benchmarks](#benchmarks) |

Compiler खुद verified नहीं है, और इनमें से कुछ भी security audit नहीं है।

इसे असली protocols पर देखने के लिए, पढ़ें [Crust में Solana protocols](../solana-protocols.md): Percolator, Raydium, Token-2022 और Metaplex, हर एक protocol के अपने code के साथ replay किया गया।

<a id="native-solana-compute"></a>

<a id="benchmarks"></a>

## Benchmarks

<p align="center">
  <img src="../assets/readme-bench.svg" alt="औसत compute units, कम बेहतर है। Token transfer: Crust 95, Pinocchio 127. Finance: Crust 110.4, Rootbit 139.9. 500K pool size पर Draft AMM: Crust 73, Rootbit 121।" width="100%">
</p>

Accepted token transfers पर, सभी finance cases में, और AMM swaps में औसत compute units. हर row एक अलग program है जिसका अपना test set है, इसलिए rows की आपस में तुलना न करें।

| Program | Crust | तुलना | Result | Evidence |
| --- | ---: | ---: | --- | --- |
| Token transfer | **95 CU**, 880 B | Pinocchio 0.10.2: 127 CU, 1,688 B | प्रति build 147 cases | [Method](../../benchmarks/ctc1-pinocchio/README.md) |
| 14 finance operations | **110.4 CU**, 9,952 B | Rootbit 3.5: 139.9 CU, **8,392 B** | औसत कम; 70,267 कम, 30,401 बराबर, 39,332 अधिक | [Receipt](../../native/receipts/finance-full-14-op-rematch.json) |
| Draft AMM, 500K से 5T pools | **73.0 से 174.0 CU**, 4,744 B | Rootbit v3.5 candidate: 121.0 से 180.2 CU | 771 कम, 29 बराबर, 0 अधिक | [Receipt](../../native/receipts/draft-amm-802.json) |
| Draft AMM, वही 800 swaps | **73.0 से 174.0 CU**, 4,744 B | Rattle v0.4.0: 202.5 से 293.0 CU, 6,904 B | सभी 800 swaps पर कम | [Receipt](../../native/receipts/draft-amm-same-vm.json) |

कोई number उद्धृत करने से पहले:

- **ये एकल programs के local measurements हैं,** पूरे languages या frameworks की तुलनाएँ नहीं।
- **Finance result एक औसत है, clean sweep नहीं।** Crust 14 operations में से 8 पर कम है और एक पर बराबर। बाकी पाँच पर Rootbit 3.5 0.2 से 1.5 CU कम है और उसका binary छोटा है। देखें [`BENCHMARK.md`](../../BENCHMARK.md#all-14-finance-operations)।
- **AMM test एक client पर चला,** LiteSVM 0.13.1. [0sumTX](https://github.com/0sumTX/rootbit-amm-replay) ने Rattle और Rootbit AMMs को इसके लिए adapt किया, और हमारी readings उनसे match करती हैं। Rootbit का binary छोटा है: 4,744 के मुकाबले 2,392 bytes।

[Pool size के अनुसार results](../../benchmarks/draft-amm-802/README.md#results-by-pool-size) · [Live benchmarks](https://benchmarks.crust.trade)

## योगदान करें

Bounties स्वतंत्र replays, reviews और offline research के लिए भुगतान करती हैं। ऊपर का card public board को पढ़ता है; GitHub image को cache कर सकता है। Linked board और API current source हैं, freshness timestamps के साथ। [Contribute page](https://bounty.crust.trade/contribute) खुले slots दिखाता है और, GitHub से sign in करने के बाद, आपके अपने slots भी। [BOUNTIES.md](../../BOUNTIES.md) इस repository की copy है, और [contributor directory](https://crust.trade/contributors.html) हर किसी के public work को link करता है।

1. **पहले पूछें।** Bounty issue पर terms पढ़ें, फिर slot और अपनी योजना के साथ comment करें। कुछ slots आपसे इस repository को star और fork करने के लिए भी कहते हैं। किसी maintainer के activate करने की प्रतीक्षा करें। प्रति GitHub account केवल एक active slot; दूसरा माँगने से पहले पहले slot को पूरा करें और acceptance प्राप्त करें। Activation से पहले शुरू किया गया काम payment में नहीं गिना जाता।
2. **Evidence जमा करें।** एक maintainer उसकी review करता है और issue पर acceptance post करता है।
3. **Claim करें।** Claim का एकमात्र माध्यम [crust.trade/claim](https://crust.trade/claim) पर automated claim form है; DM से claim नहीं होते। Payout claims सभी के लिए तब खुलते हैं जब Crust 100 accepted bounties तक पहुँचता है। तब तक accepted काम accepted ही रहता है और कोई भुगतान नहीं होता। Wallet addresses, keys या seed phrases कभी सार्वजनिक रूप से post न करें।

Accepted का मतलब है approved, paid नहीं। केवल एक merged PR अपने आप में payout नहीं है, और कोई escrow नहीं है। हर slot की deadline और मूल terms जाँचें।

Bounty के बिना भी code स्वागत योग्य है: [CONTRIBUTING.md](../../CONTRIBUTING.md) में terms हैं।

<a id="crust-launchpad"></a>

## Launchpad

[`examples/launchpad/`](../../examples/launchpad/README.md) Crust में लिखी एक experimental bonding curve है। [103/103 rule receipt](../../examples/launchpad/results/proof.json) उसके pinned compiled artifact तक सीमित है; Round 3 proof का स्वतंत्र reproduction [Round 4](https://github.com/Solizardking/Crust/issues/465) में track किया जाता है। **यह unaudited है और mainnet के लिए सख्ती से NO-GO है।** इसे fund न करें। [launch.crust.trade](https://launch.crust.trade) केवल devnet है।

[Beat this curve](https://crust.trade/competition) उन्हीं 20,000 trades पर compute units की एक खुली प्रतियोगिता है ([rules और entries](../../examples/launchpad/CHALLENGE.md))। @0sumTX ने rounds 1 और 2 जीते। Crust frozen Round 3 local replay में आगे है; [Round 4](https://github.com/Solizardking/Crust/issues/465) checks को बरकरार रखते हुए sub-100 CU median buy का लक्ष्य रखता है।

## Deployment

Prove, compile, check और bench commands local रूप से चलते हैं और कभी किसी transaction पर sign या send नहीं करते। `crust solana` अपवाद है: यह एक keypair बना सकता है, test SOL माँग सकता है और EdgeNet, Devnet या Mainnet पर deploy कर सकता है। Mainnet deploys के लिए `--confirm-mainnet` ज़रूरी है। Native targets experimental और unaudited हैं, इसलिए उनके पीछे असली funds न रखें।

<a id="ci-workflows"></a>

## Tests

```bash
python3 -m unittest -q
python3 -m unittest discover -s conformance/tests -p 'check_*.py' -q
```

Layout और optional dependencies के लिए [tests/README.md](../../tests/README.md) देखें, और हर folder में क्या है इसके लिए [repository map](../repository-map.md)। जब संबंधित files बदलती हैं तो CI [finance regression](https://github.com/Solizardking/Crust/actions/workflows/finance-regression.yml), [native performance](https://github.com/Solizardking/Crust/actions/workflows/native-performance.yml) और [Solana readiness](https://github.com/Solizardking/Crust/actions/workflows/solana-readiness.yml) checks भी चलाता है।

## Security और license

Security समस्याओं की report निजी तौर पर [SECURITY.md](../../SECURITY.md) से करें। Reviewers [audit guide](../audit-guide.md) से शुरू कर सकते हैं।

Copyright © 2026 Solana Clawd. Language और tools [Apache 2.0](../../LICENSES/Apache-2.0.txt) के तहत licensed हैं। Crust का नाम, logo, websites और hosted Studio नहीं हैं। [LICENSING.md](../../LICENSING.md) इस विभाजन को समझाता है। Crust Solana Foundation और Solana Labs से स्वतंत्र है।

**अन्य भाषाएँ:** [English](../../README.md) · [Deutsch](README.de.md) · [Español](README.es.md) · [Français](README.fr.md) · [中文](README.zh-CN.md) · [日本語](README.ja.md) · [한국어](README.ko.md). अनुवाद इस page से पीछे रह सकते हैं।
