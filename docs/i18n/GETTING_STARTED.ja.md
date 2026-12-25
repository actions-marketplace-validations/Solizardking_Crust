<p align="center">
  <img src="../assets/readme-hero.svg" alt="Crust。仕様を書き、証拠を確かめる。usdc_checkout 仕様の 3 件中 3 件の義務がモデルレベルで証明済み。" width="100%">
</p>

# Crust クイックスタート

このページでは、基本の手順を短く説明します。詳しくは [README](README.ja.md) をご覧ください。

**ほかの言語:** [English](../../GETTING_STARTED.md)

> [!IMPORTANT]
> Crust の言語とツールは [Apache 2.0](../../LICENSING.md)(英語)のもとで、商用も含めて無料で使えます。Crust は独立した監査を受けていません。実際の資金にはまだ使わないでください。

## Crust でできること

Crust には、互いに独立した 3 つの役割があります。

1. ルールを証明します。ルールは `.crust` ファイルに書き、Lean 4 が検査します。
2. 小さな Solana プログラムをビルドし、そのバイト列を検査します。
3. Rust と TypeScript のクライアントを生成します。

ルールを証明しても、プログラムを証明したことにはなりません。プログラムを検査するには、手順 4 を実行してください。

<p align="center">
  <img src="../assets/readme-lanes.svg" alt="3 つの独立したワークフロー。モデルの証明、プログラムのビルドと検査、クライアントの生成。" width="100%">
</p>

## 用語

| 用語 | 英語 | 意味 |
| --- | --- | --- |
| 仕様 | spec | `.crust` ファイル。成り立つべきことを記述します。 |
| 義務 | obligation | 仕様に含まれる個々の命題。Lean が検査します。 |
| レシート | receipt | 何を検査したかを記録した JSON ファイル。 |
| ELF | ELF | コンパイル済みのプログラムファイル。拡張子は `.so` です。 |
| IDL | IDL | 命令、アカウント、エラーを記述した JSON。 |
| クライアント | client | 命令を組み立てる生成コード。署名や送信はしません。 |
| CU | compute units | コンピュートユニット。Solana プログラムの処理量を表します。 |

## いちばん早い始め方

[5 分ガイド](FIVE-MINUTES.ja.md)をお試しください。ルールを書き、Solana プログラムをコンパイルして証明するところまで進めます。Lean は不要です。このページの手順は、仕様(spec)と、以前からある決まった形式のプログラムのためのものです。

<a id="install"></a>

## 1. インストール

Python 3.10 以降を使ってください。コマンドはすべてリポジトリのルートで実行します。ウォレットも RPC エンドポイントも要りません。

手順 2 と 3 には Lean 4.36.0 が必要です。バージョンは [`lean-toolchain`](../../lean-toolchain) に記載されています。

手順 4 と 6 には、次のパッケージが必要です。

```bash
python3 -m pip install --only-binary=:all: -r native/requirements-replay.txt
python3 -m pip install z3-solver==5.5.0
```

<a id="prove"></a>

## 2. 仕様を証明する

```bash
./crust prove chains/demos/usdc_checkout.crust --out /tmp/usdc.json
```

最後の行に `VERIFIED: 3/3 obligations proved (model-level)` と表示されれば成功です。「model-level」(モデルレベル)は、証明の対象が仕様であることを示します。

<a id="verify"></a>

## 3. レシートを検証する

```bash
./crust verify /tmp/usdc.json
```

このコマンドは、Lean による検査をもう一度実行します。終了コードが 0 なら、レシートは正しいものです。

<a id="artifact"></a>

## 4. プログラムをビルドし、バイト列を検査する

```bash
./crust compile native/examples/counter.crust --target sbpf-counter --out /tmp/counter.so
./crust verify-artifact /tmp/counter.so --abi counter --spec counter.crust --out /tmp/counter.json
```

出力に `symbolic: proved` と `bytecode_verified: True` が含まれていれば成功です。この結果が当てはまるのは、このファイルだけです。コンピュートユニットや、Crust がモデル化していない Solana の部分は対象外です。

Crust がビルドできるプログラム形式は 14 種類です。一覧は `./crust build --list-targets` で表示できます。

<a id="export"></a>

## 5. クライアントを生成する

```bash
./crust idl-export sdk/x402-settlement/abi.json --format anchor --out /tmp/x402.idl.json
./crust client-gen sdk/x402-settlement/abi.json --out-dir /tmp/x402-clients
```

1 つ目のコマンドは Anchor IDL を出力します。2 つ目のコマンドは、Rust クライアント、`no_std` の CPI ヘルパー、TypeScript クライアントを出力します。

Crust は Anchor IDL と Rootbit マニフェストも読み込めます。[IDL のインポートとエクスポート](../anchor-idl.md)と[クライアント生成](../client-gen.md)(いずれも英語)をご覧ください。

<a id="benchmark"></a>

## 6. コンピュートユニットを測定する

```bash
./crust bench draft-amm
```

このコマンドは、ローカルのテスト用 VM でプログラムを実行します。数値は、列挙した入力についてのものです。ネットワーク手数料ではありません。

ほかのツールとの比較と、その限界は [README](README.ja.md#benchmarks) にあります。

## デプロイする前に

このページのコマンドはローカルで動きます。トランザクションに署名したり、送信したりすることはありません。

`crust solana deploy` は例外です。EdgeNet、Devnet、Mainnet にプログラムをデプロイできます。これらのプログラムは実験的で、監査を受けていません。実際のお金を扱わないでください。

## 次に読むもの

- [README](README.ja.md): 何が証明され、何が証明されないか
- [ドキュメント索引](../INDEX.md)(英語)
- [ほかのチェーンから来た方へ](../COMING-FROM.md)(英語)

このページは翻訳で、英語版より古い場合があります。内容が異なる場合は[英語版](../../GETTING_STARTED.md)が優先します。
