<p align="center">
  <img src="../assets/readme-hero.svg" alt="Crust。仕様を書き、証拠を確かめる。usdc_checkout 仕様の 3 件中 3 件の義務がモデルレベルで証明済み。" width="100%">
</p>

<p align="center">
  <a href="https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml/badge.svg" alt="Preview checks"></a>
  <a href="https://github.com/Solizardking/Crust/actions/workflows/x402-settlement.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/x402-settlement.yml/badge.svg" alt="x402 settlement"></a>
  <a href="https://github.com/Solizardking/Crust/actions/workflows/ctc1-developer-preview.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/ctc1-developer-preview.yml/badge.svg" alt="CTC1 developer preview"></a>
</p>

<p align="center">
  <a href="#quickstart"><strong>クイックスタート</strong></a>
  · <a href="#what-is-proved">証明の範囲</a>
  · <a href="#benchmarks">ベンチマーク</a>
  · <a href="../INDEX.md">ドキュメント</a>
  · <a href="https://crust.trade">ウェブサイト</a>
</p>

# Crust

Crust は、ルールを検査できる Solana プログラムのための言語とツールチェーンです。ルールを `.crust` ファイルに書くと、Lean 4 が証明します。これとは別に、対応するプログラムを小さな sBPF v3 バイナリにコンパイルし、そのバイナリを検査し、Rust と TypeScript のクライアントを生成できます。

どの結果にも、何を検査し、何を検査していないかを記したレシートが付きます。

> [!IMPORTANT]
> Crust は開発者プレビューで、プロプライエタリなソフトウェアです。評価目的であれば、誰でも無料で実行できます。[評価ライセンス](../../EVALUATION-LICENSE.md)(英語)をご覧ください。本番利用、実際の資金での利用、再配布には書面による許可が必要です。

## 使用例

この決済ルールでは、支払いが確定し、ミント、加盟店、参照番号が一致し、金額が正確な場合にだけ注文が完了します。

```crust
spec usdc_checkout {
  chain solana;
  fn fulfill(finalized: bool, mintOk: bool, merchantOk: bool, referenceOk: bool,
             paid: u64, due: u64) -> bool {
    finalized && mintOk && merchantOk && referenceOk && due > 0 && paid == due
  }
  obligation wrong_mint_denied {
    statement: "∀ (f m r : Bool) (paid due : Nat), fulfill f false m r paid due = false";
    proof: "by intros; simp [fulfill]";
  }
  // two more obligations in chains/demos/usdc_checkout.crust
}
```

```console
$ ./crust prove chains/demos/usdc_checkout.crust --out /tmp/usdc.json
wrong_mint_denied: proved via lean-local
quote_match: proved via lean-local
one_usdc_fixture: proved via lean-local
receipt -> /tmp/usdc.json
VERIFIED: 3/3 obligations proved (model-level)
```

<a id="crust-for-solanasvm-developers"></a>

<a id="quickstart"></a>

## クイックスタート

リポジトリのルートで実行してください。Python 3.10 以降が必要です。ウォレットも RPC エンドポイントも要りません。

**1. 仕様を検査する。** Python の標準ライブラリだけで動きます。

```bash
./crust check chains/demos/usdc_checkout.crust
```

**2. 証明する。** [`lean-toolchain`](../../lean-toolchain) に記載の Lean 4.36.0 をインストールしてから、次を実行します。

```bash
./crust prove chains/demos/usdc_checkout.crust --out /tmp/usdc.json
./crust verify /tmp/usdc.json
```

**3. プログラムをビルドし、バイト列を検査する。** Solana のテスト用 VM と Z3 ソルバーが必要です。

```bash
python3 -m pip install --only-binary=:all: -r native/requirements-replay.txt
python3 -m pip install z3-solver
./crust compile native/examples/counter.crust --target sbpf-counter --out /tmp/counter.so
./crust verify-artifact /tmp/counter.so --abi counter --spec counter.crust --out /tmp/counter.json
```

**4. クライアントを生成する。** 入力は Crust ABI、Anchor IDL、Rootbit マニフェストのいずれかです。

```bash
./crust client-gen sdk/x402-settlement/abi.json --out-dir /tmp/x402-clients
```

[やさしい英語のクイックスタート](../../GETTING_STARTED.md)と [AI エージェント向けの手順書](../../CRUST.md)もあります。

## 全体の構成

<p align="center">
  <img src="../assets/readme-lanes.svg" alt="3 つの独立したワークフロー。モデルの証明: 仕様、prove、レシート、verify。プログラムのビルドと検査: カーネル、compile、verify-artifact、bench。クライアントの生成: ABI または IDL、idl-export、client-gen。" width="100%">
</p>

これらは別々のワークフローです。仕様を証明してもコンパイルはされず、プログラムをコンパイルしても証明はされません。ネイティブコンパイルが受け付けるのは [14 種類の決まったプログラム形式](../language.md)で、任意の Crust コードではありません。一覧は `./crust build --list-targets` で表示できます。

| やりたいこと | コマンド | ガイド |
| --- | --- | --- |
| 仕様のルールを証明する | `crust prove`, `crust verify` | [ツールチェーン](../crust-toolchain.md) |
| C 関数のバグを見つける、またはないことを示す | `crust prove-c`, `crust verify-c` | [Crust-C の例](../../fixtures/crust-c/swap_quote/README.md) |
| sBPF v3 プログラムをビルドする | `crust compile` | [言語とターゲット](../language.md) |
| コンパイル済みの `.so` を検査する | `crust verify-artifact` | [成果物の検証](../verify-artifact.md) |
| コンピュートユニットの使われ方を調べる | `crust cu-report`, `crust bench` | [CU レポート](../cu-report.md)、[bench](../crust-bench.md) |
| IDL を変換し、クライアントを生成する | `crust idl-import`, `idl-export`, `client-gen` | [IDL](../anchor-idl.md)、[クライアント](../client-gen.md) |
| Rootbit プログラムを扱う | `crust rootbit-compile`, `rootbit-audit` | [Rootbit ブリッジ](../rootbit-bridge.md) |

<a id="what-is-proved"></a>

## 証明の範囲

証明が及ぶのは、その証明が名指しする対象だけです。このリポジトリにある証拠の種類と、それぞれの限界を示します。

| 証拠 | 対象 | 対象外 | 例 |
| --- | --- | --- | --- |
| **モデルの証明** | 仕様についての命題を Lean 4 が検査 | コンパイル後のプログラム | [x402 決済](../x402-settlement.md): 19 件中 19 件の義務 |
| **C サブセットの証明** | Crust の C11 モデル上の C 関数を Lean 4 が検査 | C コンパイラが出力する機械語 | [`swap_quote`](../../fixtures/crust-c/swap_quote/README.md): オーバーフローのバグを見つけ、修正版を証明 |
| **バイトコードの検査** | ELF と仕様が食い違う入力を Z3 が見つけられないこと | コンピュートユニット、システムコール、CPI、ランタイム | Counter、[2 つの金融演算](../../verify/receipts/finance-proofs.json)、未知のオペコード |
| **特定の ELF の証明** | 特定の 880 バイトの送金プログラムを Lean 4 が検査 | ローダーと、前提としている sBPF の規則 | [CTC1 送金](../crust-token-native.md) |
| **ローカル測定** | テスト用 VM で、列挙した入力のコンピュートユニットを測定 | それ以外の入力、手数料、実ネットワークでの挙動 | [ベンチマーク](#benchmarks) |

コンパイラ自体は検証されていません。また、いずれもセキュリティ監査ではありません。

<a id="native-solana-compute"></a>

<a id="benchmarks"></a>

## ベンチマーク

<p align="center">
  <img src="../assets/readme-bench.svg" alt="平均コンピュートユニット。小さいほど良い。トークン送金: Crust 95、Pinocchio 127。金融: Crust 110.4、Rootbit 139.9。500K プールの Draft AMM: Crust 73、Rootbit 121。" width="100%">
</p>

受理されたトークン送金、すべての金融ケース、AMM スワップの平均コンピュートユニットです。各行は別々のプログラムで、テストセットも異なります。行どうしは比較しないでください。

| プログラム | Crust | 比較対象 | 結果 | 証拠 |
| --- | ---: | ---: | --- | --- |
| トークン送金 | **95 CU**, 880 B | Pinocchio 0.10.2: 127 CU, 1,688 B | ビルドごとに 147 ケース | [方法](../../benchmarks/ctc1-pinocchio/README.md) |
| 14 の金融演算 | **110.4 CU**, 9,952 B | Rootbit v2.5.0: 237.2 CU, 10,248 B | 140,000 ケースすべてで低い | [レシート](../../native/receipts/finance-full-14-op.json) |
| Draft AMM、500K から 5T のプール | **73.0 から 174.0 CU**、4,744 B | Rootbit v3.5 candidate: 121.0 から 180.2 CU | 771 件で低く、29 件で同じ、0 件で高い | [レシート](../../native/receipts/draft-amm-802.json) |

数値を引用するときは、次の制限も併せて示してください。

- **AMM の比較では 2 つの VM バージョンを使っています。** Crust は solders 0.29.0 で実行しました。Rootbit の数値は、LiteSVM 0.13.1 で測定された公開の [0sumTX データセット](https://github.com/0sumTX/rootbit-amm-replay/blob/443a66affb037ba8a357e188c9227373f999d4f2/results/pool-sizes.csv)によるものです。
- **金融の比較対象は古い Rootbit です。** その後のバージョンは測定していません。
- **トークン送金は範囲の狭い 1 つのプログラムです。** フレームワーク全体の比較ではありません。

<details>
<summary><strong>プール規模別の Draft AMM の結果</strong></summary>

各規模につき 100 回のスワップです。2^32 − 1 と 2^32 での境界スワップ 2 回を加えて、レシートは 802 回になります。この 2 回は 72 CU と 80 CU で、Rootbit はどちらも 118 です。

| プール(片側) | Crust 平均 CU | Rootbit 平均 CU | 低い / 同じ / 高い |
| --- | ---: | ---: | ---: |
| 500K | 73.00 | 121.00 | 100 / 0 / 0 |
| 5M | 73.00 | 121.00 | 100 / 0 / 0 |
| 50M | 73.00 | 121.00 | 100 / 0 / 0 |
| 500M | 73.00 | 121.00 | 100 / 0 / 0 |
| 5B | 78.04 | 121.00 | 100 / 0 / 0 |
| 50B | 158.35 | 176.25 | 100 / 0 / 0 |
| 500B | 171.01 | 179.37 | 91 / 9 / 0 |
| 5T | 173.95 | 180.16 | 80 / 20 / 0 |

ELF の SHA-256: `c30498e7d726846a1e931466e968a7621089cec0ffe44e4b5df8890a5612f56c`。[実行を再現する](../../benchmarks/draft-amm-802/README.md)か、`./crust bench draft-amm` でリポジトリ内の小さなセットを再実行できます。

</details>

## リポジトリの内容

| パス | 内容 |
| --- | --- |
| [`crustcli/`](../../crustcli/), [`compiler/`](../../compiler/) | `crust` コマンド、パーサー、型検査器、sBPF バックエンド |
| [`chains/`](../../chains/) | Solana、Bitcoin、Ethereum、Zcash、Cardano の仕様。Solana 以外の 4 つはモデルのみ |
| [`native/`](../../native/) | sBPF のサンプルソース、Lean モデル、ベンチマークのレシート |
| [`verify/`](../../verify/) | バイトコード検査器 |
| [`crust_c/`](../../crust_c/) | C11 サブセットの解析器と証明器 |
| [`sdk/`](../../sdk/) | x402 決済と CTC1 トークン用に生成したクライアント |
| [`fixtures/rootbit-abi-1/`](../../fixtures/rootbit-abi-1/) | Rootbit のテストフィクスチャ: [v1](../../fixtures/rootbit-abi-1/v1/ABI-SUBSET.md) はアダプター用、[v2](../../fixtures/rootbit-abi-1/v2/README.md) は Rootbit のコンパイラが出力 |
| [`studio/`](../../studio/), [`editors/vscode/`](../../editors/vscode/README.md) | ローカルのブラウザエディタと VS Code 対応 |

ほかのチェーンから来た方は、[このガイド](../COMING-FROM.md)から始めてください。そのほかは[ドキュメント索引](../INDEX.md)にあります。

## デプロイ

証明、コンパイル、検査、ベンチマークのコマンドはローカルで動き、トランザクションに署名したり送信したりすることはありません。

`crust solana` は例外です。鍵ペアの作成、テスト用 SOL の取得、EdgeNet、Devnet、Mainnet へのプログラムのデプロイができます。Mainnet へのデプロイには `--confirm-mainnet` が必要です。ネイティブターゲットは実験的で、監査も受けていません。実際の資金を預けないでください。

<a id="ci-workflows"></a>

## テスト

```bash
python3 -m unittest -q
python3 -m unittest discover -s conformance/tests -p 'check_*.py' -q
```

CI では[金融の回帰テスト](https://github.com/Solizardking/Crust/actions/workflows/finance-regression.yml)、[ネイティブ性能](https://github.com/Solizardking/Crust/actions/workflows/native-performance.yml)、[Solana 対応状況](https://github.com/Solizardking/Crust/actions/workflows/solana-readiness.yml)の検査も実行します。一部は、関連ファイルが変わったときだけ動きます。

## フィードバック、セキュリティ、ライセンス

アイデアやバグ報告は [issues](https://github.com/Solizardking/Crust/issues) で歓迎します。コードの提供には、事前に書面での合意が必要です。詳しくは [CONTRIBUTING.md](../../CONTRIBUTING.md) をご覧ください。セキュリティの問題は [SECURITY.md](../../SECURITY.md) の手順で非公開で報告してください。

Copyright © 2026 Solana Clawd. All rights reserved. Crust はプロプライエタリなソフトウェアで、公開されていることは利用の許諾を意味しません。Crust は Solana Foundation と Solana Labs から独立しています。

**ほかの言語:** [English](../../README.md) · [Deutsch](../../README.de.md) · [Español](README.es.md) · [Français](README.fr.md) · [中文](README.zh-CN.md) · [한국어](README.ko.md)。このページは翻訳で、英語版より古い場合があります。内容が異なる場合は英語版が優先します。
