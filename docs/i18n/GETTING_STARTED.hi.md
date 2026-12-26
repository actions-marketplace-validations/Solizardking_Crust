<p align="center">
  <img src="../assets/readme-hero.svg" alt="Crust. Spec लिखें. Evidence जाँचें. usdc_checkout spec की 3 में से 3 obligations model level पर proved हैं।" width="100%">
</p>

# सरल हिंदी में Crust quickstart

इस page में छोटे वाक्य हैं। पूरा page [README](README.hi.md) है।

**अन्य भाषाएँ:** [English](../../GETTING_STARTED.md) · [日本語](GETTING_STARTED.ja.md)

> [!IMPORTANT]
> Crust language और tools [Apache 2.0](../../LICENSING.md) के तहत उपयोग के लिए free हैं, commercial उपयोग समेत। Crust unaudited है, इसलिए अभी इस पर असली funds का भरोसा न करें।

## Crust क्या करता है

Crust तीन अलग-अलग काम करता है:

1. यह rules को prove करता है। आप rules एक `.crust` file में लिखते हैं। Lean 4 उन्हें जाँचता है।
2. यह छोटे Solana programs build करता है और उनके bytes जाँचता है।
3. यह Rust और TypeScript clients generate करता है।

Rules का proof program का proof नहीं है। Program को जाँचने के लिए, step 4 का उपयोग करें।

<p align="center">
  <img src="../assets/readme-lanes.svg" alt="तीन अलग workflows: model को prove करना, program को build और check करना, और clients generate करना।" width="100%">
</p>

## शब्द

| शब्द | English | अर्थ |
| --- | --- | --- |
| spec | spec | एक `.crust` file. यह बताता है कि क्या सत्य होना चाहिए। |
| obligation | obligation | एक spec में एक statement. Lean उसे जाँचता है। |
| receipt | receipt | एक JSON file. यह record करता है कि क्या जाँचा गया। |
| ELF | ELF | Compiled program file. उसका नाम `.so` पर खत्म होता है। |
| IDL | IDL | Instructions, accounts और errors का एक JSON description. |
| client | client | Generated code जो एक instruction तैयार करता है। यह sign या send नहीं करता। |
| CU | compute units | Compute units. ये मापते हैं कि एक Solana program कितना काम करता है। |

## सबसे तेज़ शुरुआत

[Five-minute guide](../FIVE-MINUTES.md) करें। आप rules लिखते हैं, एक Solana program compile करते हैं और उसे prove करते हैं। आपको Lean की ज़रूरत नहीं। इस page के steps specs और पुराने fixed programs के लिए हैं।

<a id="install"></a>

## 1. Install करें

Python 3.10 या उससे नया उपयोग करें। हर command repository root से चलाएँ। आपको किसी wallet या RPC endpoint की ज़रूरत नहीं।

Step 2 और step 3 के लिए Lean 4.36.0 install करें। Version [`lean-toolchain`](../../lean-toolchain) में है।

Step 4 और step 6 के लिए ये packages install करें:

```bash
python3 -m pip install --only-binary=:all: -r native/requirements-replay.txt
python3 -m pip install z3-solver==5.5.0
```

<a id="prove"></a>

## 2. एक spec prove करें

```bash
./crust prove chains/demos/usdc_checkout.crust --out /tmp/usdc.json
```

आखिरी line में `VERIFIED: 3/3 obligations proved (model-level)` होना चाहिए। "Model-level" का मतलब है कि proof spec के बारे में है।

<a id="verify"></a>

## 3. Receipt verify करें

```bash
./crust verify /tmp/usdc.json
```

यह command Lean check फिर से चलाता है। Exit code 0 का मतलब है कि receipt सही है।

<a id="artifact"></a>

## 4. एक program build करें और उसके bytes जाँचें

```bash
./crust compile native/examples/counter.crust --target sbpf-counter --out /tmp/counter.so
./crust verify-artifact /tmp/counter.so --abi counter --spec counter.crust --out /tmp/counter.json
```

Output में `symbolic: proved` और `bytecode_verified: True` होना चाहिए। यह result केवल इस file के बारे में है। यह compute units, या Solana के उन हिस्सों को cover नहीं करता जिन्हें Crust model नहीं करता।

Crust 14 program shapes build कर सकता है। उन्हें देखने के लिए, `./crust build --list-targets` चलाएँ।

<a id="export"></a>

## 5. Clients generate करें

```bash
./crust idl-export sdk/x402-settlement/abi.json --format anchor --out /tmp/x402.idl.json
./crust client-gen sdk/x402-settlement/abi.json --out-dir /tmp/x402-clients
```

पहला command एक Anchor IDL लिखता है। दूसरा command एक Rust client, एक `no_std` CPI helper और एक TypeScript client लिखता है।

Crust Anchor IDLs और Rootbit manifests भी पढ़ता है। देखें [IDL import और export](../anchor-idl.md) और [client generation](../client-gen.md)।

<a id="benchmark"></a>

## 6. Compute units मापें

```bash
./crust bench draft-amm
```

यह command program को एक local test VM में चलाता है। Numbers केवल listed inputs के लिए हैं। ये network fees नहीं हैं।

अन्य tools के साथ तुलनाएँ, और उनकी सीमाएँ, [README](README.hi.md#benchmarks) में हैं।

## Deploy करने से पहले

इस page के commands local रूप से चलते हैं। ये किसी transaction पर sign या send नहीं करते।

`crust solana deploy` अलग है। यह EdgeNet, Devnet या Mainnet पर एक program रख सकता है। Programs experimental हैं और उनका कोई audit नहीं है। उनके साथ असली पैसा उपयोग न करें।

## आगे

- [README](README.hi.md): क्या proved है और क्या नहीं
- [Documentation index](../INDEX.md)
- [किसी दूसरी chain से आ रहे हैं](../COMING-FROM.md)

यह page एक अनुवाद है और English version से पुराना हो सकता है। यदि दोनों में अंतर हो, तो [English version](../../GETTING_STARTED.md) मान्य है।
