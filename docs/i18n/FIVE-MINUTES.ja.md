# 5 分で作る、はじめての検査済みプログラム

Solana プログラムをコンパイルしてルールを証明し、わざとルールを破り、誰でも確認できるレシートを残します。ウォレット、RPC エンドポイント、SOL、Lean はどれも要りません。

題材は、AI エージェントの支出上限です。上限は所有者が決めます。どのような順序で何度呼び出しても、支出が上限を超えることはありません。

このガイドには、続きの手順も載せたウェブ版があります: [crust.trade/start](https://crust.trade/start)(英語)。

**ほかの言語:** [English](../FIVE-MINUTES.md)

## ブラウザで試す

1. [Studio でスタータープログラムを開きます](https://studio.crust.trade/#program=agent_budget)。エディタに `agent_budget.crust` が表示されます。
2. **Build and prove** を選ぶか、Ctrl+Enter(Mac では ⌘+Enter)を押します。Studio がプログラムをコンパイルし、すべてのルールを、あり得るすべての入力について検査します。*9 of 9 proved* と表示されるはずです。
3. **Break a rule** を選びます。上限を確かめる行を取り除いたコピーが開きます。成り立たなくなったルールと、それを破る入力が表示されます。**Go to line** を選ぶと、そのルールの行に移動します。
4. `agent_budget.crust` のタブに戻り、もう一度ビルドして **Download receipt** を選びます。`agent_budget.proof.json` が手に入ります。ソースも一緒に保存するには **Download .crust** を使います。

自分のプログラムを始めるには **New** を選びます。**Copy link** で作ったリンクを送ると、相手の Studio であなたのファイルが開きます。コードはリンクの中に含まれています。公開したくないコードのリンクは共有しないでください。

Studio を自分のマシンで動かすには `crust studio` を使います。`crust studio my_program.crust` とすると、そのファイルが開きます。

Studio での証明は、CPU 時間 20 秒で打ち切られます。ローンチパッドの例のような大きなプログラムでは、コマンドラインを使ってください。

## 自分のマシンで試す

Linux または macOS と、Python 3.10 以降が必要です。

```bash
curl -fsSL https://crust.trade/install.sh | sh
```

新しいターミナルを開き、次を実行します。

```bash
crust new solana-program --out my_program.crust
crust program my_program.crust --out-dir build
```

最後に次のように表示されるはずです。

```
agent_budget: PROVED. 9 of 9 rules, 1744 bytes, 0.8 s
Wrote agent_budget.idl.json, agent_budget.proof.json, agent_budget.so to build
```

次に、`require amount <= budget.limit - budget.spent;` の行を削除して、2 つ目のコマンドをもう一度実行します。Crust は `BROKEN` と、上限を超えて支出できてしまう入力を表示し、プログラムは出力しません。

## GitHub で証明する

GitHub 上で、プッシュのたびにプログラムを証明し直せます。ウォレットも鍵も RPC も要りません。`agent_budget.crust` をリポジトリの最上位に置き、次のファイルを `.github/workflows/crust.yml` として追加します。[スタートページ](https://crust.trade/start#github)(英語)からは、両方のファイルを内容が入った状態で GitHub 上に開けます。

```yaml
name: Crust
on: [push, pull_request]
permissions:
  contents: read
jobs:
  prove:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683 # v4.2.2
        with:
          persist-credentials: false
      - uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683 # v4.2.2
        with:
          repository: Solizardking/Crust
          ref: cfdfa3b928a639d0c1dc462dd656dcd9d3a228b0
          path: .crust
          persist-credentials: false
      - uses: actions/setup-python@a26af69be951a213d495a4c3e4e4022e16d87065 # v5.6.0
        with:
          python-version: '3.12'
      - run: pip install z3-solver==5.5.0
      - name: Compile and prove every program
        run: for f in *.crust; do python .crust/crust program "$f" --out-dir target/deploy; done
      - uses: Solizardking/Crust@cfdfa3b928a639d0c1dc462dd656dcd9d3a228b0
        with:
          mode: receipt
      - uses: actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02 # v4.6.2
        with:
          name: crust
          path: |
            target/deploy
            ${{ runner.temp }}/crust-build-receipt.json
```

破れるルールが 1 つでもあれば、実行は失敗します。すべてのルールが成り立てば、実行ページに各プログラムのサイズとハッシュが表示されます。`crust` という名前のダウンロードには、プログラム、証明のレシート、[ビルドレシート](../build-receipt.md)(英語)が入っています。リポジトリの最上位にあるすべての `.crust` ファイルが対象なので、ワークフローを変えずに自分のプログラムを追加できます。Crust は特定のコミットに固定されています。

## レシートを確認する

ソースがあれば、誰でもレシートを確認できます。Studio からダウンロードしたレシートでも同じです。

```bash
crust program agent_budget.crust --receipt agent_budget.proof.json
```

`MATCHES` は、このマシンで Crust がプログラムをコンパイルして証明し直し、同じバイト列と同じ判定が得られたことを意味します。レシートに書かれた内容は、何ひとつ前提として信用しません。レシートには、作成に使った Crust のバージョン、コンパイラのハッシュ、Z3 のバージョンも記録されています。

## アプリから使う

[SDK ガイド](../../sdk/README.md)(英語)に、決済、トークン会計、エージェントのポリシーを扱う Python と TypeScript の例があります。Python の例は、ローカルの Solana VM でプログラムを実行します。

```bash
crust python ~/.crust/src/sdk/python/examples/agent_policy.py
```

## 証明されたこと、されていないこと

証明の対象は、コンパイル後のバイト列と、ファイルに書かれたルールです。書かなかったルールは検査されません。これはセキュリティ監査ではなく、Crust 自体も監査を受けていません。実際の資金にはまだ使わないでください。詳しくは[証明の範囲](../write-a-program.md#what-is-proved)(英語)をご覧ください。

## うまくいかないときは

うまくいった場合も、いかなかった場合も、[はじめてのプログラムの報告](https://github.com/Solizardking/Crust/issues/new?template=first-program.yml)でお知らせください。どこでつまずいたか、どのくらい時間がかかったかを知りたいと考えています。

次は、[自分のプログラムを書いてみましょう](../write-a-program.md)(英語)。

このページは翻訳で、英語版より古い場合があります。内容が異なる場合は[英語版](../FIVE-MINUTES.md)が優先します。
