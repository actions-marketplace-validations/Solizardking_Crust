<h1 align="center">Crust</h1>

<p align="center"><strong>一种用于 Solana 程序的语言，程序的规则可以被检查。</strong></p>

<p align="center">
  <a href="https://studio.crust.trade/#program=agent_budget"><strong>在浏览器中试用</strong></a>
  · <a href="#quickstart"><strong>快速入门</strong></a>
  · <a href="../INDEX.md">文档</a>
  · <a href="#benchmarks">基准测试</a>
  · <a href="https://bounty.crust.trade/contribute"><strong>参与贡献</strong></a>
  · <a href="https://crust.trade">网站</a>
  · <a href="https://x.ai/bot/ndRfSS3Jj4l3F8qHm-5KO"><strong>在 Grok 上使用 Crust Bot</strong></a>
  · <a href="https://discord.gg/GHHR4vXNk">Discord</a>
  · <a href="https://x.com/crustlanguage">X</a>
</p>

<p align="center">
  <a href="https://bounty.crust.trade/contribute"><img src="https://bounty.crust.trade/api/board.svg" alt="Crust 实时赏金看板：开放中、进行中、已接受和已支付的席位，以及正在处理它们的 GitHub 账号。同样的数据也在 BOUNTIES.md 中。" width="100%"></a>
</p>

<p align="center">
  <a href="https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml/badge.svg" alt="Preview checks"></a>
  <a href="https://github.com/Solizardking/Crust/actions/workflows/x402-settlement.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/x402-settlement.yml/badge.svg" alt="x402 settlement"></a>
  <a href="https://github.com/Solizardking/Crust/actions/workflows/ctc1-developer-preview.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/ctc1-developer-preview.yml/badge.svg" alt="CTC1 developer preview"></a>
</p>

把程序和它的规则写进同一个 `.crust` 文件。Crust 将它编译为 sBPF v3，并用 Z3 求解器在编译后的字节上证明这些规则。每个结果都附有一份收据，写明检查了什么、没有检查什么。

> [!IMPORTANT]
> Crust 是开发者预览版。它以 [Apache 2.0](../../LICENSING.md) 开源，也可用于商业用途。它尚未经过独立审计，因此暂时不要用于真实资金。

## 查看实际运行

一个 AI 代理的支出限额。[在 Studio 中打开它](https://studio.crust.trade/#program=agent_budget)，证明它，然后打破一条规则：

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

`crust program` 会为所有可能的输入证明每条 `always` 和 `ensure`，否则会给出一个能打破其中一条的输入。这是[起始程序](../../examples/programs/agent_budget.crust)的一部分。

<a id="crust-for-solanasvm-developers"></a>

<a id="quickstart"></a>

## 快速入门

Linux 或 macOS，Python 3.10 或更新版本。不需要钱包或 RPC 端点。

```bash
curl -fsSL https://crust.trade/install.sh | sh
crust new solana-program --out my_program.crust
crust program my_program.crust --out-dir build
```

你会得到程序、它的 IDL 和一份证明收据。[`install.sh`](../../install.sh) 只为当前用户安装，从不使用 sudo。加上 `-s -- --lean` 可包含 Lean 规格，或用 `-s -- --uninstall` 将其移除。

在仓库克隆中，使用 `./crust` 并自行安装求解器：

```bash
python3 -m pip install z3-solver==5.5.0
./crust new solana-program --out my_program.crust
./crust program my_program.crust --out-dir build
```

| 下一步 | 指南 |
| --- | --- |
| 刚接触 Solana | [从这里开始](https://crust.trade/start)、[新手指南](../beginners-guide.md)、[五分钟指南](FIVE-MINUTES.zh-CN.md)、[简明中文快速入门](GETTING_STARTED.zh-CN.md) |
| 来自其他链 | [从你熟悉的链开始](../COMING-FROM.md) |
| 构建应用 | [Python 和 TypeScript SDK](../../sdk/README.md) |
| 与 AI 代理协作 | [运行手册](../../CRUST.md)、[技能文件](../../SKILL.md)，或 MCP 服务器 `https://crust.trade/mcp` |

## 可以做什么

| 我想 | 命令 | 指南 |
| --- | --- | --- |
| 编写 Solana 程序并证明其规则 | `crust program` | [编写程序](../write-a-program.md) |
| 在编写之前用 Lean 4 证明一个设计 | `crust prove`、`crust verify` | [工具链](../crust-toolchain.md) |
| 找出或排除 C 函数中的错误 | `crust prove-c`、`crust verify-c` | [Crust-C 示例](../../fixtures/crust-c/swap_quote/README.md) |
| 构建 14 个原生 sBPF v3 目标之一 | `crust compile` | [语言与目标](../language.md) |
| 检查已编译的 `.so` | `crust verify-artifact` | [验证产物](../verify-artifact.md) |
| 查看计算单元用在哪里 | `crust cu-report`、`crust bench` | [CU 报告](../cu-report.md)、[bench](../crust-bench.md) |
| 转换 IDL 并生成客户端 | `crust idl-import`、`idl-export`、`client-gen` | [IDL](../anchor-idl.md)、[客户端](../client-gen.md) |
| 处理 Rootbit 程序 | `crust rootbit-compile`、`rootbit-audit` | [Rootbit 桥](../rootbit-bridge.md) |

`crust program` 一步完成编译和证明。其他命令是分开的：证明一份规格并不会编译它，`crust compile` 也不会证明任何东西。

<details>
<summary><strong>这些分开的工作流如何配合</strong></summary>

<p align="center">
  <img src="../assets/readme-lanes.svg" alt="三条分开的工作流。证明模型：规格、prove、收据、verify。构建并检查程序：内核、compile、verify-artifact、bench。生成客户端：ABI 或 IDL、idl-export、client-gen。" width="100%">
  <img src="../assets/readme-hero.svg" alt="usdc_checkout 规格的 3 项义务中已有 3 项在模型层面得到证明。" width="100%">
</p>

第二张图是 [`usdc_checkout.crust`](../../chains/demos/usdc_checkout.crust)，一份没有对应程序的规格，由 Lean 检查。

</details>

## Crust Model Check

在每个拉取请求上运行 [Crust Model Check](https://github.com/marketplace/actions/crust-model-check)。把下面内容保存为 `.github/workflows/crust.yml`，并让 `spec` 指向你的文件：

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

这个示例把该 Action 固定到一个具体的提交。成功的 `check` 会报告 `source-check-only`，并不运行 Lean。该 Action 也可以编译规格并证明已构建的程序。要进行证明，请安装 `z3-solver` 并设置 `require-proved: 'true'`；两者缺一，成功也不构成证明。参见 [Action 指南](../github-action.md)。

**你的项目里没有 Crust 代码？** `mode: receipt` 可在任何 Solana 仓库中使用。它记录每次运行构建了什么，不需要钱包、密钥或 RPC。[一步添加](../build-receipt.md#add-it-to-your-repository)。

<a id="what-is-proved"></a>

## 证明了什么

一份证明只覆盖它所指明的内容。以下是本仓库中的证据种类，以及每种证据到哪里为止。

| 证据 | 覆盖什么 | 不覆盖什么 | 示例 |
| --- | --- | --- | --- |
| **程序证明** | Z3 表明编译后的字节与你的源码一致，且你写下的每条规则对所有输入成立 | 你没有写下的规则、计算单元、运行时 | [编写程序](../write-a-program.md#what-is-proved) |
| **模型证明** | Lean 4 检查关于规格的命题 | 编译后的程序 | [x402 结算](../x402-settlement.md)：19 项义务中的 19 项 |
| **C 子集证明** | Lean 4 在 Crust 的 C11 模型中检查一个 C 函数 | C 编译器生成的机器码 | [`swap_quote`](../../fixtures/crust-c/swap_quote/README.md)：找出一个溢出错误并证明修复 |
| **字节码检查** | Z3 找不到使 ELF 与其规格不一致的输入 | 计算单元、系统调用、CPI、运行时 | Counter，以及[两项金融运算](../../verify/receipts/finance-proofs.json)和未知操作码 |
| **精确 ELF 证明** | Lean 4 检查一个具体的 880 字节转账程序 | 加载器以及它所假定的 sBPF 规则 | [CTC1 转账](../crust-token-native.md) |
| **本地测量** | 测试 VM 中所列输入的计算单元 | 其他任何输入、费用、真实网络行为 | [基准测试](#benchmarks) |

编译器本身没有经过验证，这些也都不是安全审计。

想看它在真实协议上的表现，请读 [Crust 中的 Solana 协议](../solana-protocols.md)：Percolator、Raydium、Token-2022 和 Metaplex，各自与协议自身的代码并排重演。

<a id="native-solana-compute"></a>

<a id="benchmarks"></a>

## 基准测试

<p align="center">
  <img src="../assets/readme-bench.svg" alt="平均计算单元，越低越好。代币转账：Crust 95，Pinocchio 127。金融：Crust 110.4，Rootbit 139.9。500K 池的 Draft AMM：Crust 73，Rootbit 121。" width="100%">
</p>

被接受的代币转账、所有金融案例以及 AMM 交换的平均计算单元。每一行都是一个独立的程序，有自己的测试集，所以不要把各行互相比较。

| 程序 | Crust | 对比对象 | 结果 | 证据 |
| --- | ---: | ---: | --- | --- |
| 代币转账 | **95 CU**，880 B | Pinocchio 0.10.2：127 CU，1,688 B | 每次构建 147 个案例 | [方法](../../benchmarks/ctc1-pinocchio/README.md) |
| 14 项金融运算 | **110.4 CU**，9,952 B | Rootbit 3.5：139.9 CU，**8,392 B** | 平均更低；70,267 次更低，30,401 次相同，39,332 次更高 | [收据](../../native/receipts/finance-full-14-op-rematch.json) |
| Draft AMM，500K 到 5T 的池 | **73.0 到 174.0 CU**，4,744 B | Rootbit v3.5 candidate：121.0 到 180.2 CU | 771 次更低，29 次相同，0 次更高 | [收据](../../native/receipts/draft-amm-802.json) |
| Draft AMM，相同的 800 次交换 | **73.0 到 174.0 CU**，4,744 B | Rattle v0.4.0：202.5 到 293.0 CU，6,904 B | 800 次全部更低 | [收据](../../native/receipts/draft-amm-same-vm.json) |

在引用数字之前：

- **这些是单个程序的本地测量，**不是对整个语言或框架的比较。
- **金融结果是平均值，不是全胜。**Crust 在 14 项运算中的 8 项更低，1 项相同。其余 5 项 Rootbit 3.5 低 0.2 到 1.5 CU，且二进制更小。参见 [`BENCHMARK.md`](../../BENCHMARK.md#all-14-finance-operations)。
- **AMM 测试只在一个客户端上运行，**即 LiteSVM 0.13.1。[0sumTX](https://github.com/0sumTX/rootbit-amm-replay) 把 Rattle 和 Rootbit 的 AMM 适配到了这个客户端，我们的读数与他们的一致。Rootbit 的二进制更小：2,392 字节对 4,744 字节。

[按池规模列出的结果](../../benchmarks/draft-amm-802/README.md#results-by-pool-size) · [实时基准测试](https://benchmarks.crust.trade)

## 参与贡献

赏金为独立重演、评审和离线研究付费。顶部的卡片是实时的。[贡献页面](https://bounty.crust.trade/contribute)展示开放的席位，用 GitHub 登录后也能看到你自己的席位。[BOUNTIES.md](../../BOUNTIES.md) 是本仓库中的副本，[贡献者名录](https://crust.trade/contributors.html)链接了每个人的公开工作。

1. **先询问。**阅读赏金 issue 上的条款，然后评论席位和你的计划。有些席位还会要求你给本仓库加星并复刻它。等待维护者激活你。在激活之前开始的工作不计入付款。
2. **提交证据。**维护者会审核，并在 issue 上发布接受结果。
3. **领取。**当 Crust 达到 100 个已接受的赏金时，才会开放领取。在此之前，已接受的工作仍然有效，你无需发送地址。开放后，请通过[领取页面](https://bounty.crust.trade/claim)私下提交。绝不要公开粘贴钱包地址、密钥或助记词。

已接受意味着已批准，而不是已支付。合并一个 PR 本身并不构成付款，也没有托管。第三轮的提交截止日期为 **2027-01-06**。

没有赏金的代码也同样欢迎：条款见 [CONTRIBUTING.md](../../CONTRIBUTING.md)。

<a id="crust-launchpad"></a>

## Launchpad

[`examples/launchpad/`](../../examples/launchpad/README.md) 是一条用 Crust 编写的实验性联合曲线。Z3 表明[写下的 103 条规则中的 103 条](../../examples/launchpad/results/proof.json)在其编译后的字节上成立。**它未经审计，严格禁止用于主网。**不要向它注资。[launch.crust.trade](https://launch.crust.trade) 仅限 devnet。

[Beat this curve](https://crust.trade/competition) 是一场公开的计算单元竞赛，使用相同的 20,000 笔交易（[规则与参赛作品](../../examples/launchpad/CHALLENGE.md)）。@0sumTX 赢得了第 1 轮和第 2 轮。Crust 领跑第 3 轮，其结果已被冻结，以便任何人都能复现。下一个目标是把一次买入降到 100 以下。

## 部署

证明、编译、检查和测量命令都在本地运行，从不签名或发送交易。`crust solana` 是例外：它可以创建密钥对、请求测试 SOL，并部署到 EdgeNet、Devnet 或 Mainnet。主网部署需要 `--confirm-mainnet`。原生目标是实验性的且未经审计，不要在其后放置真实资金。

<a id="ci-workflows"></a>

## 测试

```bash
python3 -m unittest -q
python3 -m unittest discover -s conformance/tests -p 'check_*.py' -q
```

布局和可选依赖见 [tests/README.md](../../tests/README.md)，每个文件夹的内容见[仓库地图](../repository-map.md)。当相关文件变化时，CI 还会运行[金融回归](https://github.com/Solizardking/Crust/actions/workflows/finance-regression.yml)、[原生性能](https://github.com/Solizardking/Crust/actions/workflows/native-performance.yml)和 [Solana 就绪](https://github.com/Solizardking/Crust/actions/workflows/solana-readiness.yml)检查。

## 安全与许可

请通过 [SECURITY.md](../../SECURITY.md) 私下报告安全问题。评审者可以从[审计指南](../audit-guide.md)开始。

Copyright © 2026 Solana Clawd。语言和工具以 [Apache 2.0](../../LICENSES/Apache-2.0.txt) 授权。Crust 的名称、标志、网站和托管的 Studio 不在此列。[LICENSING.md](../../LICENSING.md) 说明了这一划分。Crust 独立于 Solana Foundation 和 Solana Labs。

**其他语言：** [English](../../README.md) · [Deutsch](README.de.md) · [Español](README.es.md) · [Français](README.fr.md) · [日本語](README.ja.md) · [한국어](README.ko.md)。翻译可能落后于本页。
