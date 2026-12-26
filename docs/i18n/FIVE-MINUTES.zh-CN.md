# 五分钟，写出你的第一个经过检查的程序

你将编译一个 Solana 程序，证明它的规则，故意打破其中一条，并留下一份任何人都能检查的收据。你不需要钱包、RPC 端点、SOL 或 Lean。

这个程序是一个 AI 代理的支出限额：由所有者设定它，任何调用顺序都不能让支出超过它。

本指南也有一个网页版，后面的步骤都在上面：[crust.trade/start](https://crust.trade/start)。

**其他语言：** [English](../FIVE-MINUTES.md) · [日本語](FIVE-MINUTES.ja.md)

## 在浏览器中

1. [在 Studio 中打开起始程序](https://studio.crust.trade/#program=agent_budget)。编辑器里是 `agent_budget.crust`。
2. 选择 **Build and prove**，或按 Ctrl+Enter（Mac 上是 ⌘+Enter）。Studio 会编译这个程序，并针对每一种可能的输入检查每一条规则。预期会看到 *9 of 9 proved*。
3. 选择 **Break a rule**。这会打开一份去掉了检查限额那一行的副本。Studio 会显示不再成立的规则，以及一个能打破它的输入。**Go to line** 会带你到那条规则所在的行。
4. 回到 `agent_budget.crust` 标签页，再次构建它，然后选择 **Download receipt**。你会得到 `agent_budget.proof.json`。用 **Download .crust** 可以把源码一起保存。

要开始你自己的程序，选择 **New**。**Copy link** 会给出一个链接，任何收到它的人都能在 Studio 中打开你的文件。代码就在链接里面，所以不要分享指向你想保密的代码的链接。

要在自己的机器上运行 Studio，使用 `crust studio`，或用 `crust studio my_program.crust` 在其中打开一个文件。

Studio 会在 20 秒 CPU 时间后停止一次证明。更大的程序，比如 launchpad 示例，需要用命令行。

## 在你的机器上

Linux 或 macOS，Python 3.10 或更新版本：

```bash
curl -fsSL https://crust.trade/install.sh | sh
```

打开一个新终端，然后：

```bash
crust new solana-program --out my_program.crust
crust program my_program.crust --out-dir build
```

最后几行应该是：

```
agent_budget: PROVED. 9 of 9 rules, 1744 bytes, 0.8 s
Wrote agent_budget.idl.json, agent_budget.proof.json, agent_budget.so to build
```

现在删掉这一行 `require amount <= budget.limit - budget.spent;`，再运行第二条命令。Crust 会打印 `BROKEN`，并给出一个超支的输入，而且不会写出程序。

## 在 GitHub 上证明

GitHub 可以在每次推送时重新证明你的程序，不需要钱包、密钥或 RPC。把 `agent_budget.crust` 放在一个仓库的顶层，然后把下面的文件添加为 `.github/workflows/crust.yml`。[起始页面](https://crust.trade/start#github)可以在 GitHub 上为你打开这两个文件，内容都已填好。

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

只要有一条规则能被打破，这次运行就会失败。如果每条规则都成立，运行页面会显示每个程序的大小和哈希，名为 `crust` 的下载中包含程序、它的证明收据和一份[构建收据](../build-receipt.md)。它涵盖仓库顶层的每一个 `.crust` 文件，所以你可以添加自己的程序而不用改动它。Crust 被固定在一个具体的提交上。

## 检查一份收据

任何有源码的人都能检查一份收据，包括从 Studio 下载的收据：

```bash
crust program agent_budget.crust --receipt agent_budget.proof.json
```

`MATCHES` 表示 Crust 在这台机器上重新编译并证明了这个程序，得到了相同的字节和相同的判定。收据里的任何内容都不被预先信任。收据还会写明制作它所用的 Crust 版本、编译器哈希和 Z3 版本。

## 从应用中使用

[SDK 指南](../../sdk/README.md)中有用于支付、代币记账和代理策略的 Python 和 TypeScript 示例。Python 示例会在本地 Solana VM 中运行程序：

```bash
crust python ~/.crust/src/sdk/python/examples/agent_policy.py
```

## 你拥有什么、没有什么

这份证明覆盖编译后的字节和写在文件里的规则。你没有写下的规则不会被检查。这不是一次安全审计，Crust 本身也未经审计，所以暂时不要把它用于真实资金。见[证明了什么](../write-a-program.md#what-is-proved)。

## 如果有什么卡住了你

通过[第一个程序报告](https://github.com/Solizardking/Crust/issues/new?template=first-program.yml)告诉我们，不管成功还是失败。我们想知道你卡在哪里、花了多长时间。

接下来：[编写你自己的程序](../write-a-program.md)。

本页是翻译，可能比英文版旧。如有不一致，以[英文版](../FIVE-MINUTES.md)为准。
