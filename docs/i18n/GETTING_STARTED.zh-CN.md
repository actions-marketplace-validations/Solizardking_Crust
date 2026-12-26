<p align="center">
  <img src="../assets/readme-hero.svg" alt="Crust。写下规格。检查证据。usdc_checkout 规格的 3 项义务中已有 3 项在模型层面得到证明。" width="100%">
</p>

# Crust 快速入门（简明中文）

本页使用简短的句子。完整内容见 [README](README.zh-CN.md)。

**其他语言：** [English](../../GETTING_STARTED.md) · [日本語](GETTING_STARTED.ja.md)

> [!IMPORTANT]
> Crust 的语言和工具可依据 [Apache 2.0](../../LICENSING.md) 免费使用，包括商业用途。Crust 尚未经过审计，因此暂时不要用于真实资金。

## Crust 做什么

Crust 做三件互不相同的工作：

1. 它证明规则。你把规则写进一个 `.crust` 文件，Lean 4 对其进行检查。
2. 它构建小型 Solana 程序，并检查它们的字节。
3. 它生成 Rust 和 TypeScript 客户端。

证明规则并不等于证明程序。要检查程序，请看第 4 步。

<p align="center">
  <img src="../assets/readme-lanes.svg" alt="三条分开的工作流：证明模型、构建并检查程序、生成客户端。" width="100%">
</p>

## 词汇

| 词 | 英文 | 含义 |
| --- | --- | --- |
| 规格 | spec | 一个 `.crust` 文件。它写明必须成立的内容。 |
| 义务 | obligation | 规格中的一条命题。Lean 对其进行检查。 |
| 收据 | receipt | 一个 JSON 文件。它记录检查了什么。 |
| ELF | ELF | 编译后的程序文件。它的文件名以 `.so` 结尾。 |
| IDL | IDL | 一份 JSON 描述，说明指令、账户和错误。 |
| 客户端 | client | 生成的代码，用来准备一条指令。它不签名，也不发送。 |
| CU | compute units | 计算单元。它衡量一个 Solana 程序做了多少工作。 |

## 最快的开始

做一遍[五分钟指南](FIVE-MINUTES.zh-CN.md)。你会写下规则、编译一个 Solana 程序并证明它。不需要 Lean。本页的步骤是为规格和较早的固定程序准备的。

<a id="install"></a>

## 1. 安装

使用 Python 3.10 或更新版本。所有命令都从仓库根目录运行。不需要钱包或 RPC 端点。

第 2 步和第 3 步需要安装 Lean 4.36.0。版本写在 [`lean-toolchain`](../../lean-toolchain) 中。

第 4 步和第 6 步需要安装这些包：

```bash
python3 -m pip install --only-binary=:all: -r native/requirements-replay.txt
python3 -m pip install z3-solver==5.5.0
```

<a id="prove"></a>

## 2. 证明一份规格

```bash
./crust prove chains/demos/usdc_checkout.crust --out /tmp/usdc.json
```

最后一行必须写着 `VERIFIED: 3/3 obligations proved (model-level)`。“模型层面”（model-level）的意思是，这份证明针对的是规格。

<a id="verify"></a>

## 3. 验证收据

```bash
./crust verify /tmp/usdc.json
```

这条命令会再次运行 Lean 检查。退出代码为 0，说明这份收据是正确的。

<a id="artifact"></a>

## 4. 构建程序并检查它的字节

```bash
./crust compile native/examples/counter.crust --target sbpf-counter --out /tmp/counter.so
./crust verify-artifact /tmp/counter.so --abi counter --spec counter.crust --out /tmp/counter.json
```

输出必须写着 `symbolic: proved` 和 `bytecode_verified: True`。这个结果只针对这个文件。它不涵盖计算单元，也不涵盖 Crust 没有建模的那部分 Solana。

Crust 可以构建 14 种程序形态。要查看它们，运行 `./crust build --list-targets`。

<a id="export"></a>

## 5. 生成客户端

```bash
./crust idl-export sdk/x402-settlement/abi.json --format anchor --out /tmp/x402.idl.json
./crust client-gen sdk/x402-settlement/abi.json --out-dir /tmp/x402-clients
```

第一条命令写出一份 Anchor IDL。第二条命令写出一个 Rust 客户端、一个 `no_std` CPI 辅助工具和一个 TypeScript 客户端。

Crust 也能读取 Anchor IDL 和 Rootbit 清单。见 [IDL 的导入与导出](../anchor-idl.md) 和[客户端生成](../client-gen.md)。

<a id="benchmark"></a>

## 6. 测量计算单元

```bash
./crust bench draft-amm
```

这条命令在本地测试 VM 中运行程序。这些数字只针对列出的输入。它们不是网络费用。

与其他工具的比较及其局限，见 [README](README.zh-CN.md#benchmarks)。

## 部署之前

本页的命令都在本地运行。它们不签名，也不发送交易。

`crust solana deploy` 不同。它可以把程序部署到 EdgeNet、Devnet 或 Mainnet。这些程序是实验性的，且未经审计。不要把真实资金用在它们上面。

## 接下来

- [README](README.zh-CN.md)：证明了什么、没有证明什么
- [文档索引](../INDEX.md)
- [来自其他链](../COMING-FROM.md)

本页是翻译，可能比英文版旧。如有不一致，以[英文版](../../GETTING_STARTED.md)为准。
