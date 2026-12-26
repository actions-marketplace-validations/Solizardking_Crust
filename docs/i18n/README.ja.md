<h1 align="center">Crust</h1>

<p align="center"><strong>ルールを検査できる Solana プログラムのための言語。</strong></p>

<p align="center">
  <a href="https://studio.crust.trade/#program=agent_budget"><strong>ブラウザで試す</strong></a>
  · <a href="#quickstart"><strong>クイックスタート</strong></a>
  · <a href="../INDEX.md">ドキュメント</a>
  · <a href="#benchmarks">ベンチマーク</a>
  · <a href="https://bounty.crust.trade/contribute"><strong>参加する</strong></a>
  · <a href="https://crust.trade">ウェブサイト</a>
  · <a href="https://x.ai/bot/ndRfSS3Jj4l3F8qHm-5KO"><strong>Grok で Crust Bot を使う</strong></a>
  · <a href="https://discord.gg/GHHR4vXNk">Discord</a>
  · <a href="https://x.com/crustlanguage">X</a>
</p>

<p align="center">
  <a href="https://bounty.crust.trade/contribute"><img src="https://bounty.crust.trade/api/board.svg" alt="Crust バウンティの最新状況。募集中、進行中、承認済み、支払い済みの枠と、担当している GitHub アカウント。同じデータが BOUNTIES.md にもあります。" width="100%"></a>
</p>

<p align="center">
  <a href="https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml/badge.svg" alt="Preview checks"></a>
  <a href="https://github.com/Solizardking/Crust/actions/workflows/x402-settlement.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/x402-settlement.yml/badge.svg" alt="x402 settlement"></a>
  <a href="https://github.com/Solizardking/Crust/actions/workflows/ctc1-developer-preview.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/ctc1-developer-preview.yml/badge.svg" alt="CTC1 developer preview"></a>
</p>

プログラムとそのルールを、1 つの `.crust` ファイルに書きます。Crust はそれを sBPF v3 にコンパイルし、コンパイル後のバイト列についてルールを Z3 ソルバーで証明します。どの結果にも、何を検査し、何を検査していないかを記したレシートが付きます。

> [!IMPORTANT]
> Crust は開発者プレビューです。[Apache 2.0](../../LICENSING.md)(英語)のオープンソースで、商用利用もできます。独立した監査は受けていないため、実際の資金にはまだ使わないでください。

## 動かしてみる

AI エージェントの支出上限です。[Studio で開いて](https://studio.crust.trade/#program=agent_budget)証明し、そのあとルールを破ってみてください。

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

`crust program` は、すべての `always` と `ensure` を、あり得るすべての入力について証明します。成り立たないルールがあれば、それを破る入力を示します。上のコードは[スタータープログラム](../../examples/programs/agent_budget.crust)の一部です。

<a id="crust-for-solanasvm-developers"></a>

<a id="quickstart"></a>

## クイックスタート

Linux または macOS と、Python 3.10 以降が必要です。ウォレットも RPC エンドポイントも要りません。

```bash
curl -fsSL https://crust.trade/install.sh | sh
crust new solana-program --out my_program.crust
crust program my_program.crust --out-dir build
```

プログラム、IDL、証明のレシートが出力されます。[`install.sh`](../../install.sh) は現在のユーザーにだけインストールし、sudo は使いません。Lean の仕様も使う場合は `-s -- --lean` を、アンインストールするには `-s -- --uninstall` を付けてください。

リポジトリをチェックアウトして使う場合は `./crust` を実行し、ソルバーを自分でインストールします。

```bash
python3 -m pip install z3-solver==5.5.0
./crust new solana-program --out my_program.crust
./crust program my_program.crust --out-dir build
```

| 次のステップ | ガイド |
| --- | --- |
| Solana がはじめての方 | [ここから始める](https://crust.trade/start)(英語)、[初心者ガイド](../beginners-guide.md)(英語)、[5 分ガイド](FIVE-MINUTES.ja.md)、[基本のクイックスタート](GETTING_STARTED.ja.md) |
| ほかのチェーンから来た方 | [知っているチェーンから始める](../COMING-FROM.md)(英語) |
| アプリを作る方 | [Python と TypeScript の SDK](../../sdk/README.md)(英語) |
| AI エージェントと使う方 | [手順書](../../CRUST.md)、[スキルファイル](../../SKILL.md)(いずれも英語)、または MCP サーバー `https://crust.trade/mcp` |

## できること

リンク先のガイドは英語です。

| やりたいこと | コマンド | ガイド |
| --- | --- | --- |
| Solana プログラムを書き、ルールを証明する | `crust program` | [プログラムを書く](../write-a-program.md) |
| プログラムを書く前に、設計を Lean 4 で証明する | `crust prove`, `crust verify` | [ツールチェーン](../crust-toolchain.md) |
| C 関数のバグを見つける、またはないことを示す | `crust prove-c`, `crust verify-c` | [Crust-C の例](../../fixtures/crust-c/swap_quote/README.md) |
| 14 種類のネイティブ sBPF v3 ターゲットのいずれかをビルドする | `crust compile` | [言語とターゲット](../language.md) |
| コンパイル済みの `.so` を検査する | `crust verify-artifact` | [成果物の検証](../verify-artifact.md) |
| コンピュートユニットの使われ方を調べる | `crust cu-report`, `crust bench` | [CU レポート](../cu-report.md)、[bench](../crust-bench.md) |
| IDL を変換し、クライアントを生成する | `crust idl-import`, `idl-export`, `client-gen` | [IDL](../anchor-idl.md)、[クライアント](../client-gen.md) |
| Rootbit プログラムを扱う | `crust rootbit-compile`, `rootbit-audit` | [Rootbit ブリッジ](../rootbit-bridge.md) |

`crust program` は、コンパイルと証明を 1 回で行います。ほかのコマンドは別々のものです。仕様を証明してもコンパイルはされず、`crust compile` は何も証明しません。

<details>
<summary><strong>別々のワークフローの関係</strong></summary>

<p align="center">
  <img src="../assets/readme-lanes.svg" alt="3 つの独立したワークフロー。モデルの証明: 仕様、prove、レシート、verify。プログラムのビルドと検査: カーネル、compile、verify-artifact、bench。クライアントの生成: ABI または IDL、idl-export、client-gen。" width="100%">
  <img src="../assets/readme-hero.svg" alt="usdc_checkout 仕様の 3 件中 3 件の義務がモデルレベルで証明済み。" width="100%">
</p>

2 枚目の図は [`usdc_checkout.crust`](../../chains/demos/usdc_checkout.crust) です。対応するプログラムのない仕様で、Lean が検査します。

</details>

## Crust Model Check

プルリクエストごとに [Crust Model Check](https://github.com/marketplace/actions/crust-model-check) を実行できます。次の内容を `.github/workflows/crust.yml` として保存し、`spec` に自分のファイルを指定してください。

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

この例では、アクションを特定のコミットに固定しています。`check` が成功すると `source-check-only` と報告されます。このとき Lean は実行されません。このアクションでは、仕様のコンパイルや、ビルド済みプログラムの証明もできます。証明するには `z3-solver` をインストールし、`require-proved: 'true'` を設定してください。両方がそろっていなければ、成功と表示されても証明にはなりません。詳しくは[アクションのガイド](../github-action.md)(英語)をご覧ください。

**プロジェクトに Crust のコードがない場合。** `mode: receipt` は、どの Solana リポジトリでも使えます。実行ごとに何をビルドしたかを記録し、ウォレットも鍵も RPC も要りません。[1 ステップで追加できます](../build-receipt.md#add-it-to-your-repository)(英語)。

<a id="what-is-proved"></a>

## 証明の範囲

証明が及ぶのは、その証明が名指しする対象だけです。このリポジトリにある証拠の種類と、それぞれの限界を示します。

| 証拠 | 対象 | 対象外 | 例 |
| --- | --- | --- | --- |
| **プログラムの証明** | コンパイル後のバイト列がソースと一致し、書かれたルールがすべての入力で成り立つことを Z3 が示す | 書かなかったルール、コンピュートユニット、ランタイム | [プログラムを書く](../write-a-program.md#what-is-proved) |
| **モデルの証明** | 仕様についての命題を Lean 4 が検査 | コンパイル後のプログラム | [x402 決済](../x402-settlement.md): 19 件中 19 件の義務 |
| **C サブセットの証明** | Crust の C11 モデル上の C 関数を Lean 4 が検査 | C コンパイラが出力する機械語 | [`swap_quote`](../../fixtures/crust-c/swap_quote/README.md): オーバーフローのバグを見つけ、修正版を証明 |
| **バイトコードの検査** | ELF と仕様が食い違う入力を Z3 が見つけられないこと | コンピュートユニット、システムコール、CPI、ランタイム | Counter、[2 つの金融演算](../../verify/receipts/finance-proofs.json)、未知のオペコード |
| **特定の ELF の証明** | 特定の 880 バイトの送金プログラムを Lean 4 が検査 | ローダーと、前提としている sBPF の規則 | [CTC1 送金](../crust-token-native.md) |
| **ローカル測定** | テスト用 VM で、列挙した入力のコンピュートユニットを測定 | それ以外の入力、手数料、実ネットワークでの挙動 | [ベンチマーク](#benchmarks) |

コンパイラ自体は検証されていません。また、いずれもセキュリティ監査ではありません。

実際のプロトコルでの例は [Crust で書く Solana プロトコル](../solana-protocols.md)(英語)にあります。Percolator、Raydium、Token-2022、Metaplex のそれぞれを、元のプロトコルのコードと並べて再実行しています。

<a id="native-solana-compute"></a>

<a id="benchmarks"></a>

## ベンチマーク

<p align="center">
  <img src="../assets/readme-bench.svg" alt="平均コンピュートユニット。小さいほど良い。トークン送金: Crust 95、Pinocchio 127。金融: Crust 110.4、Rootbit 139.9。500K プールの Draft AMM: Crust 73、Rootbit 121。" width="100%">
</p>

受理されたトークン送金、すべての金融ケース、AMM スワップの平均コンピュートユニットです。各行は別々のプログラムで、テストセットも異なります。行どうしは比較しないでください。

| プログラム | Crust | 比較対象 | 結果 | 証拠 |
| --- | ---: | ---: | --- | --- |
| トークン送金 | **95 CU**、880 B | Pinocchio 0.10.2: 127 CU、1,688 B | ビルドごとに 147 ケース | [方法](../../benchmarks/ctc1-pinocchio/README.md) |
| 14 の金融演算 | **110.4 CU**、9,952 B | Rootbit 3.5: 139.9 CU、**8,392 B** | 平均は低い。70,267 件で低く、30,401 件で同じ、39,332 件で高い | [レシート](../../native/receipts/finance-full-14-op-rematch.json) |
| Draft AMM、500K から 5T のプール | **73.0 から 174.0 CU**、4,744 B | Rootbit v3.5 candidate: 121.0 から 180.2 CU | 771 件で低く、29 件で同じ、0 件で高い | [レシート](../../native/receipts/draft-amm-802.json) |
| Draft AMM、同じ 800 回のスワップ | **73.0 から 174.0 CU**、4,744 B | Rattle v0.4.0: 202.5 から 293.0 CU、6,904 B | 800 回すべてで低い | [レシート](../../native/receipts/draft-amm-same-vm.json) |

数値を引用する前に、次の点をご確認ください。

- **これは個々のプログラムのローカル測定です。** 言語やフレームワーク全体の比較ではありません。
- **金融の結果は平均値で、全勝ではありません。** Crust は 14 演算のうち 8 つで低く、1 つで同じです。残りの 5 つでは Rootbit 3.5 のほうが 0.2 から 1.5 CU 低く、バイナリも小さくなっています。[`BENCHMARK.md`](../../BENCHMARK.md#all-14-finance-operations)(英語)をご覧ください。
- **AMM のテストは 1 つのクライアント、** LiteSVM 0.13.1 で実行しました。Rattle と Rootbit の AMM は [0sumTX](https://github.com/0sumTX/rootbit-amm-replay) がこの環境に合わせたもので、測定値は両者で一致しています。バイナリは Rootbit のほうが小さく、4,744 バイトに対して 2,392 バイトです。

[プール規模別の結果](../../benchmarks/draft-amm-802/README.md#results-by-pool-size) · [最新のベンチマーク](https://benchmarks.crust.trade)

## 参加する

世界中の開発者と一緒に取り組めることを、心から光栄に思います。Crust はアメリカのニュージャージー州で開発しています。日本からのご参加も歓迎します。

バウンティは、独立した再現、レビュー、オフラインの研究に報酬を支払う仕組みです。冒頭のカードは最新の状況を表示しています。[参加ページ](https://bounty.crust.trade/contribute)では募集中の枠を確認でき、GitHub でサインインすると自分の枠も表示されます。[BOUNTIES.md](../../BOUNTIES.md) はリポジトリ内にある写しです。[貢献者一覧](https://crust.trade/contributors.html)からは、全員の公開された成果をたどれます(いずれも英語)。

1. **先に確認する。** バウンティの issue で条件を読み、希望する枠と計画をコメントしてください。リポジトリへのスターとフォークをお願いしている枠もあります。メンテナーが有効化するまでお待ちください。有効化の前に始めた作業は、支払いの対象になりません。
2. **証拠を提出する。** メンテナーが確認し、issue で承認を知らせます。
3. **請求する。** 支払いの請求は、承認済みのバウンティが 100 件に達した時点で始まります。それまで承認は有効なままで、アドレスを送る必要はありません。開始後は、[請求ページ](https://bounty.crust.trade/claim)から非公開で送ってください。ウォレットアドレス、鍵、シードフレーズは決して公開の場に書かないでください。

「承認済み」は認められたという意味で、支払い済みという意味ではありません。PR がマージされても、それだけで支払いが行われるわけではなく、エスクローもありません。第 3 ラウンドの提出期限は **2027-01-06** です。

バウンティと関係のないコードの提供も歓迎します。条件は [CONTRIBUTING.md](../../CONTRIBUTING.md)(英語)をご覧ください。

<a id="crust-launchpad"></a>

## ローンチパッド

[`examples/launchpad/`](../../examples/launchpad/README.md) は、Crust で書かれた実験的なボンディングカーブです。[書かれた 103 件のルールのうち 103 件](../../examples/launchpad/results/proof.json)がコンパイル後のバイト列で成り立つことを、Z3 が示しています。**監査は受けておらず、Mainnet での使用は厳禁です。** 資金を入れないでください。[launch.crust.trade](https://launch.crust.trade) は Devnet 専用です。

[Beat this curve](https://crust.trade/competition) は、同じ 20,000 回の取引でコンピュートユニットを競う公開コンペティションです([ルールと応募作品](../../examples/launchpad/CHALLENGE.md))。第 1・第 2 ラウンドは @0sumTX が優勝しました。第 3 ラウンドは Crust が首位で、誰でも再現できるように結果を固定しています。次の目標は、買いを 100 CU 未満にすることです。

## デプロイ

証明、コンパイル、検査、ベンチマークのコマンドはローカルで動き、トランザクションに署名したり送信したりすることはありません。`crust solana` は例外です。鍵ペアの作成、テスト用 SOL の取得、EdgeNet、Devnet、Mainnet へのデプロイができます。Mainnet へのデプロイには `--confirm-mainnet` が必要です。ネイティブターゲットは実験的で、監査も受けていません。実際の資金を預けないでください。

<a id="ci-workflows"></a>

## テスト

```bash
python3 -m unittest -q
python3 -m unittest discover -s conformance/tests -p 'check_*.py' -q
```

構成と任意の依存関係は [tests/README.md](../../tests/README.md)、各フォルダーの内容は[リポジトリの地図](../repository-map.md)をご覧ください(いずれも英語)。CI では、関連ファイルが変わったときに[金融の回帰テスト](https://github.com/Solizardking/Crust/actions/workflows/finance-regression.yml)、[ネイティブ性能](https://github.com/Solizardking/Crust/actions/workflows/native-performance.yml)、[Solana 対応状況](https://github.com/Solizardking/Crust/actions/workflows/solana-readiness.yml)の検査も実行します。

## セキュリティとライセンス

セキュリティの問題は、[SECURITY.md](../../SECURITY.md) の手順に従って非公開で報告してください。レビューをする方は[監査ガイド](../audit-guide.md)から始められます(いずれも英語)。

Copyright © 2026 Solana Clawd. 言語とツールは [Apache 2.0](../../LICENSES/Apache-2.0.txt) で提供されます。Crust の名称、ロゴ、ウェブサイト、ホスト版の Studio は対象外です。区分の説明は [LICENSING.md](../../LICENSING.md)(英語)にあります。Crust は Solana Foundation および Solana Labs から独立しています。

**ほかの言語:** [English](../../README.md) · [Deutsch](README.de.md) · [Español](README.es.md) · [Français](README.fr.md) · [中文](README.zh-CN.md) · [한국어](README.ko.md)。このページは翻訳で、英語版より古い場合があります。内容が異なる場合は英語版が優先します。
