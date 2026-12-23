<p align="center">
  <img src="../assets/readme-hero.svg" alt="Crust。编写规格，核对证据。usdc_checkout 规格的 3 / 3 项义务已在模型层面得到证明。" width="100%">
</p>

<p align="center">
  <a href="https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml/badge.svg" alt="Preview checks"></a>
  <a href="https://github.com/Solizardking/Crust/actions/workflows/x402-settlement.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/x402-settlement.yml/badge.svg" alt="x402 settlement"></a>
  <a href="https://github.com/Solizardking/Crust/actions/workflows/ctc1-developer-preview.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/ctc1-developer-preview.yml/badge.svg" alt="CTC1 developer preview"></a>
</p>

<p align="center">
  <a href="#quickstart"><strong>快速入门</strong></a>
  · <a href="#what-is-proved">证明了什么</a>
  · <a href="#benchmarks">基准测试</a>
  · <a href="../INDEX.md">文档</a>
  · <a href="https://crust.trade">网站</a>
</p>

# Crust

Crust 是面向 Solana 程序的语言和工具链，让程序规则可以被检查。把规则写进 `.crust` 文件，由 Lean 4 证明。另外，您可以把受支持的程序编译成小巧的 sBPF v3 二进制文件，检查这些文件，并生成 Rust 和 TypeScript 客户端。

每个结果都附有一份收据，写明检查了什么、没有检查什么。

> [!IMPORTANT]
> Crust 是开发者预览版。语言和工具以 [Apache 2.0](../../LICENSING.md)（英文）开源，也可用于商业用途。Crust 尚未经过独立审计，请暂时不要用于真实资金。

## 示例

这条结账规则规定：只有付款已最终确认，铸币地址、商户和参考号都匹配，并且金额完全一致时，订单才算完成：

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

## 快速入门

请在仓库根目录运行以下命令。需要 Python 3.10 或更高版本，不需要钱包，也不需要 RPC 端点。

**1. 检查规格。** 只用到 Python 标准库。

```bash
./crust check chains/demos/usdc_checkout.crust
```

**2. 证明规格。** 安装 [`lean-toolchain`](../../lean-toolchain) 中指定的 Lean 4.36.0，然后运行：

```bash
./crust prove chains/demos/usdc_checkout.crust --out /tmp/usdc.json
./crust verify /tmp/usdc.json
```

**3. 构建程序并检查其字节。** 需要 Solana 测试虚拟机和 Z3 求解器：

```bash
python3 -m pip install --only-binary=:all: -r native/requirements-replay.txt
python3 -m pip install z3-solver==5.5.0
./crust compile native/examples/counter.crust --target sbpf-counter --out /tmp/counter.so
./crust verify-artifact /tmp/counter.so --abi counter --spec counter.crust --out /tmp/counter.json
```

**4. 生成客户端**，来源可以是 Crust ABI、Anchor IDL 或 Rootbit 清单：

```bash
./crust client-gen sdk/x402-settlement/abi.json --out-dir /tmp/x402-clients
```

另有[简明英语快速入门](../../GETTING_STARTED.md)和[面向 AI 智能体的操作手册](../../CRUST.md)。

## 各部分如何配合

<p align="center">
  <img src="../assets/readme-lanes.svg" alt="三个独立流程。证明模型：规格、prove、收据、verify。构建并检查程序：内核、compile、verify-artifact、bench。生成客户端：ABI 或 IDL、idl-export、client-gen。" width="100%">
</p>

这些流程彼此独立。证明规格不会编译它，编译程序也不会证明它。原生编译只接受 [14 种特定的程序形式](../language.md)，而不是任意 Crust 代码。用 `./crust build --list-targets` 列出它们。

| 我想要 | 命令 | 指南 |
| --- | --- | --- |
| 证明规格中的规则 | `crust prove`, `crust verify` | [工具链](../crust-toolchain.md) |
| 查找或排除 C 函数中的错误 | `crust prove-c`, `crust verify-c` | [Crust-C 示例](../../fixtures/crust-c/swap_quote/README.md) |
| 构建 sBPF v3 程序 | `crust compile` | [语言与目标](../language.md) |
| 检查编译好的 `.so` | `crust verify-artifact` | [验证产物](../verify-artifact.md) |
| 查看计算单元花在哪里 | `crust cu-report`, `crust bench` | [CU 报告](../cu-report.md)、[bench](../crust-bench.md) |
| 转换 IDL 并生成客户端 | `crust idl-import`, `idl-export`, `client-gen` | [IDL](../anchor-idl.md)、[客户端](../client-gen.md) |
| 处理 Rootbit 程序 | `crust rootbit-compile`, `rootbit-audit` | [Rootbit 桥接](../rootbit-bridge.md) |

<a id="what-is-proved"></a>

## 证明了什么

证明只覆盖它所指明的对象。下面列出本仓库中的证据类型，以及各自的边界。

| 证据 | 覆盖范围 | 不覆盖 | 示例 |
| --- | --- | --- | --- |
| **模型证明** | Lean 4 检查关于规格的命题 | 编译后的程序 | [x402 结算](../x402-settlement.md)：19 / 19 项义务 |
| **C 子集证明** | Lean 4 在 Crust 的 C11 模型中检查一个 C 函数 | C 编译器生成的机器码 | [`swap_quote`](../../fixtures/crust-c/swap_quote/README.md)：找出一个溢出错误，并证明修复版本 |
| **字节码检查** | Z3 找不到使 ELF 与其规格不一致的输入 | 计算单元、系统调用、CPI、运行时 | Counter、[两项金融运算](../../verify/receipts/finance-proofs.json)以及未知操作码 |
| **特定 ELF 证明** | Lean 4 检查一个特定的 880 字节转账程序 | 加载器，以及证明所假定的 sBPF 规则 | [CTC1 转账](../crust-token-native.md) |
| **本地测量** | 测试虚拟机中所列输入的计算单元 | 其他输入、手续费、真实网络上的行为 | [基准测试](#benchmarks) |

编译器本身未经验证，以上内容也都不是安全审计。

<a id="native-solana-compute"></a>

<a id="benchmarks"></a>

## 基准测试

<p align="center">
  <img src="../assets/readme-bench.svg" alt="平均计算单元，越低越好。代币转账：Crust 95，Pinocchio 127。金融：Crust 110.4，Rootbit 139.9。500K 池规模的 Draft AMM：Crust 73，Rootbit 121。" width="100%">
</p>

以下为平均计算单元，分别统计被接受的代币转账、全部金融用例和 AMM 兑换。每一行都是不同的程序，使用各自的测试集，因此请不要在行与行之间比较。

| 程序 | Crust | 对比对象 | 结果 | 证据 |
| --- | ---: | ---: | --- | --- |
| 代币转账 | **95 CU**, 880 B | Pinocchio 0.10.2: 127 CU, 1,688 B | 每个构建 147 个用例 | [方法](../../benchmarks/ctc1-pinocchio/README.md) |
| 14 项金融运算 | **110.4 CU**, 9,952 B | Rootbit v2.5.0: 237.2 CU, 10,248 B | 全部 140,000 个用例都更低 | [收据](../../native/receipts/finance-full-14-op.json) |
| Draft AMM，500K 至 5T 池 | **73.0 至 174.0 CU**，4,744 B | Rootbit v3.5 candidate：121.0 至 180.2 CU | 771 次更低，29 次相同，0 次更高 | [收据](../../native/receipts/draft-amm-802.json) |

引用这些数字时，请一并说明以下限制：

- **AMM 对比使用了两个虚拟机版本。** Crust 在 solders 0.29.0 上运行。Rootbit 的数字来自公开的 [0sumTX 数据集](https://github.com/0sumTX/rootbit-amm-replay/blob/443a66affb037ba8a357e188c9227373f999d4f2/results/pool-sizes.csv)，用 LiteSVM 0.13.1 测得。
- **金融对比针对的是较早的 Rootbit 版本。** 没有测量后续版本。
- **代币转账只是一个范围很窄的程序，** 不是对整个框架的比较。

<details>
<summary><strong>按池规模列出的 Draft AMM 结果</strong></summary>

每种规模有 100 次兑换。另有两次边界兑换，分别在 2^32 − 1 和 2^32，收据合计 802 次。这两次分别花费 72 和 80 CU，Rootbit 两次均为 118。

| 池（每侧） | Crust 平均 CU | Rootbit 平均 CU | 更低 / 相同 / 更高 |
| --- | ---: | ---: | ---: |
| 500K | 73.00 | 121.00 | 100 / 0 / 0 |
| 5M | 73.00 | 121.00 | 100 / 0 / 0 |
| 50M | 73.00 | 121.00 | 100 / 0 / 0 |
| 500M | 73.00 | 121.00 | 100 / 0 / 0 |
| 5B | 78.04 | 121.00 | 100 / 0 / 0 |
| 50B | 158.35 | 176.25 | 100 / 0 / 0 |
| 500B | 171.01 | 179.37 | 91 / 9 / 0 |
| 5T | 173.95 | 180.16 | 80 / 20 / 0 |

ELF SHA-256：`c30498e7d726846a1e931466e968a7621089cec0ffe44e4b5df8890a5612f56c`。您可以[复现这次运行](../../benchmarks/draft-amm-802/README.md)，或用 `./crust bench draft-amm` 重放仓库内较小的测试集。

</details>

## 仓库内容

| 路径 | 内容 |
| --- | --- |
| [`crustcli/`](../../crustcli/), [`compiler/`](../../compiler/) | `crust` 命令、解析器、类型检查器和 sBPF 后端 |
| [`chains/`](../../chains/) | Solana、Bitcoin、Ethereum、Zcash 和 Cardano 的规格。除 Solana 外的四条链都只有模型 |
| [`native/`](../../native/) | sBPF 示例源码、Lean 模型和基准收据 |
| [`verify/`](../../verify/) | 字节码检查器 |
| [`crust_c/`](../../crust_c/) | C11 子集的分析器和证明器 |
| [`sdk/`](../../sdk/) | 为 x402 结算和 CTC1 代币生成的客户端 |
| [`fixtures/rootbit-abi-1/`](../../fixtures/rootbit-abi-1/) | Rootbit 测试夹具：[v1](../../fixtures/rootbit-abi-1/v1/ABI-SUBSET.md) 用于适配器，[v2](../../fixtures/rootbit-abi-1/v2/README.md) 由 Rootbit 编译器导出 |
| [`studio/`](../../studio/), [`editors/vscode/`](../../editors/vscode/README.md) | 本地浏览器编辑器和 VS Code 支持 |

来自其他链？请从[这份指南](../COMING-FROM.md)开始。其余内容见[文档索引](../INDEX.md)。

## 部署

证明、编译、检查和基准测试命令都在本地运行，绝不签名或发送交易。

`crust solana` 是例外。它可以创建密钥对、申请测试 SOL，并把编译好的程序部署到 EdgeNet、Devnet 或 Mainnet。部署到 Mainnet 必须加上 `--confirm-mainnet`。原生目标仍是实验性的，且未经审计，请不要投入真实资金。

<a id="ci-workflows"></a>

## 测试

```bash
python3 -m unittest -q
python3 -m unittest discover -s conformance/tests -p 'check_*.py' -q
```

CI 还会运行[金融回归](https://github.com/Solizardking/Crust/actions/workflows/finance-regression.yml)、[原生性能](https://github.com/Solizardking/Crust/actions/workflows/native-performance.yml)和 [Solana 就绪](https://github.com/Solizardking/Crust/actions/workflows/solana-readiness.yml)检查。其中一些只在相关文件变更时运行。

## 反馈、安全与许可

欢迎在 [issues](https://github.com/Solizardking/Crust/issues) 中提出想法和报告错误。贡献代码前需要先签订书面协议，说明见 [CONTRIBUTING.md](../../CONTRIBUTING.md)。安全问题请通过 [SECURITY.md](../../SECURITY.md) 私下报告。

Copyright © 2026 Solana Clawd。语言和工具采用 [Apache 2.0](../../LICENSING.md) 许可；名称、标志、网站和 Studio 除外。Crust 独立于 Solana Foundation 和 Solana Labs。

**其他语言：** [English](../../README.md) · [Deutsch](../../README.de.md) · [Español](README.es.md) · [Français](README.fr.md) · [日本語](README.ja.md) · [한국어](README.ko.md)。本页为译文，可能落后于英文版。如有出入，以英文版为准。
