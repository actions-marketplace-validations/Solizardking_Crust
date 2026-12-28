<h1 align="center">Crust</h1>

<p align="center"><strong>Một ngôn ngữ cho các chương trình Solana mà bạn có thể tự kiểm tra quy tắc.</strong></p>

<p align="center">
  <a href="https://studio.crust.trade/#program=agent_budget"><strong>Dùng thử ngay trên trình duyệt</strong></a>
  · <a href="#quickstart"><strong>Bắt đầu nhanh</strong></a>
  · <a href="../../docs/INDEX.md">Tài liệu</a>
  · <a href="#benchmarks">Benchmark</a>
  · <a href="https://bounty.crust.trade/contribute"><strong>Đóng góp</strong></a>
  · <a href="https://crust.trade">Trang web</a>
  · <a href="https://x.ai/bot/ndRfSS3Jj4l3F8qHm-5KO"><strong>Lấy Crust Bot trên Grok</strong></a>
  · <a href="https://discord.gg/GHHR4vXNk">Discord</a>
  · <a href="https://x.com/crustlanguage">X</a>
</p>

<p align="center">
  <a href="https://bounty.crust.trade/contribute"><img src="https://bounty.crust.trade/api/board.svg" alt="Bảng tiền thưởng Crust trực tiếp: các suất đang mở, đang hoạt động, đã được chấp nhận và đã thanh toán, cùng các tài khoản GitHub đang làm việc trên đó. Dữ liệu này cũng có trong BOUNTIES.md." width="100%"></a>
</p>

<p align="center">
  <a href="https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml/badge.svg" alt="Kiểm tra bản xem trước"></a>
  <a href="https://github.com/Solizardking/Crust/actions/workflows/x402-settlement.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/x402-settlement.yml/badge.svg" alt="Quyết toán x402"></a>
  <a href="https://github.com/Solizardking/Crust/actions/workflows/ctc1-developer-preview.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/ctc1-developer-preview.yml/badge.svg" alt="Bản xem trước dành cho nhà phát triển của CTC1"></a>
</p>

Viết chương trình và các quy tắc của nó trong một tệp `.crust` duy nhất. Crust biên dịch tệp đó sang sBPF v3 và chứng minh các quy tắc trên những byte đã biên dịch bằng bộ giải Z3. Mỗi kết quả đi kèm một biên nhận cho biết điều gì đã được kiểm tra và điều gì chưa.

> [!IMPORTANT]
> Crust là bản xem trước dành cho nhà phát triển. Đây là mã nguồn mở theo giấy phép [Apache 2.0](../../LICENSING.md), kể cả cho mục đích thương mại. Nó chưa được kiểm toán độc lập, vì vậy đừng tin nó với tiền thật.

## Xem nó hoạt động

Một giới hạn chi tiêu cho tác nhân AI. [Mở nó trong Studio](https://studio.crust.trade/#program=agent_budget), chứng minh nó, rồi phá nó:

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

`crust program` chứng minh mọi `always` và `ensure` cho tất cả các đầu vào có thể, hoặc chỉ ra cho bạn một đầu vào làm một quy tắc bị phá vỡ. Đây là một phần của [chương trình khởi đầu](../../examples/programs/agent_budget.crust).

<a id="crust-for-solanasvm-developers"></a>
<a id="quickstart"></a>

## Bắt đầu nhanh

Linux hoặc macOS, Python 3.10 trở lên. Không cần ví hay điểm cuối RPC.

```bash
curl -fsSL https://crust.trade/install.sh | sh
crust new solana-program --out my_program.crust
crust program my_program.crust --out-dir build
```

Bạn nhận được chương trình, IDL của nó và một biên nhận chứng minh. [`install.sh`](../../install.sh) chỉ dành cho người dùng hiện tại và không bao giờ dùng sudo. Thêm `-s -- --lean` cho đặc tả Lean, hoặc `-s -- --uninstall` để gỡ cài đặt.

Nếu làm từ một bản checkout, hãy dùng `./crust` và tự cài bộ giải:

```bash
python3 -m pip install z3-solver==5.5.0
./crust new solana-program --out my_program.crust
./crust program my_program.crust --out-dir build
```

| Bước tiếp theo | Hướng dẫn |
| --- | --- |
| Mới làm quen với Solana | [Bắt đầu tại đây](https://crust.trade/start), [hướng dẫn cho người mới](../../docs/beginners-guide.md), [hướng dẫn năm phút](../../docs/FIVE-MINUTES.md), [hướng dẫn nhanh bằng tiếng Việt đơn giản](GETTING_STARTED.vi.md) |
| Đến từ một chuỗi khác | [Bắt đầu từ chuỗi mà bạn đã biết](../../docs/COMING-FROM.md) |
| Xây dựng ứng dụng | [SDK Python và TypeScript](../../sdk/README.md) |
| Làm việc với tác nhân AI | [Sổ tay vận hành](../../CRUST.md), [tệp kỹ năng](../../SKILL.md), hoặc máy chủ MCP tại `https://crust.trade/mcp` |

## Bạn có thể làm gì

| Tôi muốn | Lệnh | Hướng dẫn |
| --- | --- | --- |
| Viết một chương trình Solana và chứng minh các quy tắc của nó | `crust program` | [Viết một chương trình](../../docs/write-a-program.md) |
| Chứng minh một thiết kế trong Lean 4 trước khi viết nó | `crust prove`, `crust verify` | [Bộ công cụ](../../docs/crust-toolchain.md) |
| Tìm hoặc loại trừ một lỗi trong hàm C | `crust prove-c`, `crust verify-c` | [Ví dụ Crust-C](../../fixtures/crust-c/swap_quote/README.md) |
| Xây dựng một trong 14 đích sBPF v3 gốc | `crust compile` | [Ngôn ngữ và các đích](../../docs/language.md) |
| Kiểm tra một tệp `.so` đã biên dịch | `crust verify-artifact` | [Xác minh một hiện vật](../../docs/verify-artifact.md) |
| Xem đơn vị tính toán được dùng ở đâu | `crust cu-report`, `crust bench` | [Báo cáo CU](../../docs/cu-report.md), [bench](../../docs/crust-bench.md) |
| Chuyển đổi IDL và sinh client | `crust idl-import`, `idl-export`, `client-gen` | [IDL](../../docs/anchor-idl.md), [client](../../docs/client-gen.md) |
| Làm việc với các chương trình Rootbit | `crust rootbit-compile`, `rootbit-audit` | [Cầu nối Rootbit](../../docs/rootbit-bridge.md) |

`crust program` biên dịch và chứng minh trong một bước. Các lệnh còn lại tách riêng: chứng minh một đặc tả không biên dịch nó, và `crust compile` không chứng minh điều gì.

<details>
<summary><strong>Các quy trình tách biệt này khớp với nhau như thế nào</strong></summary>

<p align="center">
  <img src="../assets/readme-lanes.svg" alt="Ba quy trình tách biệt. Chứng minh mô hình: đặc tả, chứng minh, biên nhận, xác minh. Xây dựng và kiểm tra chương trình: kernel, biên dịch, verify-artifact, bench. Sinh client: ABI hoặc IDL, idl-export, client-gen." width="100%">
  <img src="../assets/readme-hero.svg" alt="Đặc tả usdc_checkout có 3 trong 3 nghĩa vụ được chứng minh ở mức mô hình." width="100%">
</p>

Hình thứ hai là [`usdc_checkout.crust`](../../chains/demos/usdc_checkout.crust), một đặc tả không có chương trình phía sau, được Lean kiểm tra.

</details>

## Kiểm tra mô hình Crust

Chạy [Crust Model Check](https://github.com/marketplace/actions/crust-model-check) trên mỗi pull request. Lưu đoạn sau vào `.github/workflows/crust.yml` và trỏ `spec` tới tệp của bạn:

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

Ví dụ này ghim action vào một commit cụ thể. Một lần `check` thành công sẽ báo `source-check-only` và không chạy Lean. Action cũng có thể biên dịch đặc tả và chứng minh một chương trình đã được xây dựng. Để có chứng minh, hãy cài `z3-solver` và đặt `require-proved: 'true'`; nếu thiếu cả hai thì một lần chạy qua không phải là một chứng minh. Xem [hướng dẫn về action](../../docs/github-action.md).

**Không có mã Crust trong dự án của bạn?** `mode: receipt` hoạt động trong mọi kho Solana. Nó ghi lại những gì mỗi lần chạy đã xây dựng, và không cần ví, khóa hay RPC. [Thêm nó trong một bước](../../docs/build-receipt.md#add-it-to-your-repository).

<a id="what-is-proved"></a>

## Điều gì được chứng minh

Một chứng minh chỉ bao phủ đúng điều mà nó nêu tên. Đây là các loại bằng chứng có trong kho này, và mỗi loại dừng lại ở đâu.

| Bằng chứng | Nội dung bao phủ | Nội dung không bao phủ | Ví dụ |
| --- | --- | --- | --- |
| **Chứng minh chương trình** | Z3 cho thấy các byte đã biên dịch khớp với mã nguồn của bạn và mọi quy tắc bạn viết đều đúng, với mọi đầu vào | Các quy tắc bạn không viết, đơn vị tính toán, môi trường chạy | [Viết một chương trình](../../docs/write-a-program.md#what-is-proved) |
| **Chứng minh mô hình** | Lean 4 kiểm tra các phát biểu về đặc tả | Chương trình đã biên dịch | [Quyết toán x402](../../docs/x402-settlement.md): 19 trong 19 nghĩa vụ |
| **Chứng minh tập con C** | Lean 4 kiểm tra một hàm C trong mô hình C11 của Crust | Mã máy từ trình biên dịch C | [`swap_quote`](../../fixtures/crust-c/swap_quote/README.md): tìm ra một lỗi tràn số, chứng minh bản sửa |
| **Kiểm tra bytecode** | Z3 không tìm thấy đầu vào nào mà ELF và đặc tả của nó mâu thuẫn | Đơn vị tính toán, syscall, CPI, môi trường chạy | Bộ đếm, và [hai thao tác tài chính](../../verify/receipts/finance-proofs.json) cùng các opcode chưa biết |
| **Chứng minh ELF chính xác** | Lean 4 kiểm tra một chương trình chuyển tiền cụ thể dài 880 byte | Bộ nạp và các quy tắc sBPF mà nó giả định | [Chuyển token CTC1](../../docs/crust-token-native.md) |
| **Đo lường cục bộ** | Đơn vị tính toán trên các đầu vào được liệt kê trong một VM thử nghiệm | Mọi đầu vào khác, phí, hành vi trên mạng thật | [Benchmark](#benchmarks) |

Bản thân trình biên dịch không được xác minh, và không có gì trong số này là một cuộc kiểm toán bảo mật.

Để xem điều này trên các giao thức thật, hãy đọc [Các giao thức Solana trong Crust](../../docs/solana-protocols.md): Percolator, Raydium, Token-2022 và Metaplex, mỗi giao thức được phát lại bên cạnh mã của chính nó.

<a id="native-solana-compute"></a>
<a id="benchmarks"></a>

## Benchmark

<p align="center">
  <img src="../assets/readme-bench.svg" alt="Đơn vị tính toán trung bình, càng thấp càng tốt. Chuyển token: Crust 95, Pinocchio 127. Tài chính: Crust 110.4, Rootbit 139.9. AMM nháp ở kích thước bể 500K: Crust 73, Rootbit 121." width="100%">
</p>

Đơn vị tính toán trung bình trên các giao dịch chuyển token được chấp nhận, trên tất cả các ca tài chính, và trên các giao dịch hoán đổi AMM. Mỗi hàng là một chương trình khác nhau với bộ kiểm thử riêng, vì vậy đừng so sánh các hàng với nhau.

| Chương trình | Crust | So với | Kết quả | Bằng chứng |
| --- | ---: | ---: | --- | --- |
| Chuyển token | **95 CU**, 880 B | Pinocchio 0.10.2: 127 CU, 1,688 B | 147 ca cho mỗi bản dựng | [Phương pháp](../../benchmarks/ctc1-pinocchio/README.md) |
| 14 thao tác tài chính | **110.4 CU**, 9,952 B | Rootbit 3.5: 139.9 CU, **8,392 B** | Trung bình thấp hơn; 70,267 thấp hơn, 30,401 bằng, 39,332 cao hơn | [Biên nhận](../../native/receipts/finance-full-14-op-rematch.json) |
| AMM nháp, bể từ 500K đến 5T | **73.0 đến 174.0 CU**, 4,744 B | Ứng viên Rootbit v3.5: 121.0 đến 180.2 CU | 771 thấp hơn, 29 bằng, 0 cao hơn | [Biên nhận](../../native/receipts/draft-amm-802.json) |
| AMM nháp, cùng 800 giao dịch hoán đổi | **73.0 đến 174.0 CU**, 4,744 B | Rattle v0.4.0: 202.5 đến 293.0 CU, 6,904 B | Thấp hơn ở cả 800 giao dịch hoán đổi | [Biên nhận](../../native/receipts/draft-amm-same-vm.json) |

Trước khi bạn trích dẫn một con số:

- **Đây là các phép đo cục bộ trên từng chương trình riêng lẻ,** không phải so sánh toàn bộ ngôn ngữ hay khung làm việc.
- **Kết quả tài chính là giá trị trung bình, không phải thắng trọn vẹn.** Crust thấp hơn ở 8 trong 14 thao tác và hoà một thao tác. Rootbit 3.5 thấp hơn từ 0.2 đến 1.5 CU ở năm thao tác còn lại và có tệp nhị phân nhỏ hơn. Xem [`BENCHMARK.md`](../../BENCHMARK.md#all-14-finance-operations).
- **Bài kiểm tra AMM chạy trên một client,** LiteSVM 0.13.1. [0sumTX](https://github.com/0sumTX/rootbit-amm-replay) đã chuyển các AMM của Rattle và Rootbit sang client này, và các số đọc của chúng tôi khớp với của họ. Tệp nhị phân của Rootbit nhỏ hơn: 2,392 byte so với 4,744.

[Kết quả theo kích thước bể](../../benchmarks/draft-amm-802/README.md#results-by-pool-size) · [Benchmark trực tiếp](https://benchmarks.crust.trade)

## Đóng góp

Tiền thưởng chi trả cho các lần phát lại độc lập, các bài đánh giá và nghiên cứu ngoại tuyến. Tấm thẻ ở trên cùng là trực tiếp. [Trang đóng góp](https://bounty.crust.trade/contribute) hiển thị các suất đang mở và, sau khi bạn đăng nhập bằng GitHub, cả suất của riêng bạn. [BOUNTIES.md](../../BOUNTIES.md) là bản sao trong kho này, và [danh bạ người đóng góp](https://crust.trade/contributors.html) liên kết đến công việc công khai của mọi người.

1. **Hỏi trước.** Đọc các điều khoản trong issue tiền thưởng, rồi bình luận nêu suất và kế hoạch của bạn. Một số suất còn yêu cầu bạn star và fork kho này. Hãy chờ người bảo trì kích hoạt bạn. Công việc bắt đầu trước khi được kích hoạt không được tính để thanh toán.
2. **Gửi bằng chứng.** Người bảo trì sẽ xem xét và đăng chấp nhận trên issue.
3. **Nhận tiền.** Kênh nhận tiền duy nhất là biểu mẫu tự động tại [crust.trade/claim](https://crust.trade/claim); không nhận tiền qua DM. Mốc 100 bounty được chấp nhận là một cột mốc, không phải giấy phép nhận tiền. Cửa sổ nhận tiền chỉ mở sau thông báo rõ ràng của chủ sở hữu; đợt mở theo giai đoạn đã lên kế hoạch bắt đầu vào ngày 29–30 tháng 12, với 20 người đóng góp đầu tiên, rồi 40 người tiếp theo. Các cam kết có ngày tháng gốc vẫn không thay đổi. Một yêu cầu nhận tiền đã gửi không phải là một khoản thanh toán. Các suất mà điều khoản gốc quy định star và fork là tùy chọn vẫn giữ nguyên các điều khoản đó; yêu cầu star hoặc fork chỉ áp dụng khi điều khoản đã công bố của suất đó yêu cầu. Đừng bao giờ đăng địa chỉ ví, khóa hay cụm từ hạt giống ở nơi công khai.

Được chấp nhận nghĩa là được duyệt, chưa phải được trả tiền. Một PR đã được merge tự nó không phải là một lần thanh toán, và không có ký quỹ. Hạn gửi bài cho Vòng 3 là **2027-01-06**.

Mã nguồn cũng được hoan nghênh ngay cả khi không có tiền thưởng: [CONTRIBUTING.md](../../CONTRIBUTING.md) có các điều khoản.

<a id="crust-launchpad"></a>

## Launchpad

[`examples/launchpad/`](../../examples/launchpad/README.md) là một đường cong trái phiếu thử nghiệm được viết bằng Crust. Z3 cho thấy [103 trong 103 quy tắc đã viết](../../examples/launchpad/results/proof.json) đều đúng trên các byte đã biên dịch của nó. **Nó chưa được kiểm toán và tuyệt đối NO-GO cho mainnet.** Đừng nạp tiền vào đó. [launch.crust.trade](https://launch.crust.trade) chỉ dành cho devnet.

[Đánh bại đường cong này](https://crust.trade/competition) là một cuộc thi mở về đơn vị tính toán, trên cùng 20,000 giao dịch ([thể lệ và bài dự thi](../../examples/launchpad/CHALLENGE.md)). @0sumTX đã thắng vòng 1 và vòng 2. Crust đang dẫn đầu vòng 3, và kết quả của nó được đóng băng để bất kỳ ai cũng có thể tái lập. Mục tiêu tiếp theo là một lệnh mua dưới 100.

## Triển khai

Các lệnh chứng minh, biên dịch, kiểm tra và benchmark chạy cục bộ và không bao giờ ký hay gửi giao dịch. `crust solana` là ngoại lệ: nó có thể tạo cặp khóa, xin SOL thử nghiệm và triển khai lên EdgeNet, Devnet hoặc Mainnet. Triển khai lên Mainnet yêu cầu `--confirm-mainnet`. Các đích gốc là thử nghiệm và chưa được kiểm toán, vì vậy đừng đặt tiền thật phía sau chúng.

<a id="ci-workflows"></a>

## Kiểm thử

```bash
python3 -m unittest -q
python3 -m unittest discover -s conformance/tests -p 'check_*.py' -q
```

Xem [tests/README.md](../../tests/README.md) để biết cách bố trí và các phụ thuộc tuỳ chọn, và [bản đồ kho](../../docs/repository-map.md) để biết mỗi thư mục chứa gì. CI cũng chạy các kiểm tra [hồi quy tài chính](https://github.com/Solizardking/Crust/actions/workflows/finance-regression.yml), [hiệu năng gốc](https://github.com/Solizardking/Crust/actions/workflows/native-performance.yml) và [mức sẵn sàng cho Solana](https://github.com/Solizardking/Crust/actions/workflows/solana-readiness.yml) khi các tệp liên quan thay đổi.

## Bảo mật và giấy phép

Hãy báo cáo các vấn đề bảo mật một cách riêng tư qua [SECURITY.md](../../SECURITY.md). Người đánh giá có thể bắt đầu với [hướng dẫn kiểm toán](../../docs/audit-guide.md).

Copyright © 2026 Solana Clawd. Ngôn ngữ và các công cụ được cấp phép theo [Apache 2.0](../../LICENSES/Apache-2.0.txt). Tên, logo, các trang web và Studio được lưu trữ của Crust thì không. [LICENSING.md](../../LICENSING.md) giải thích sự phân chia này. Crust độc lập với Solana Foundation và Solana Labs.

**Ngôn ngữ khác:** [English](../../README.md) · [Deutsch](README.de.md) · [Español](README.es.md) · [Français](README.fr.md) · [中文](README.zh-CN.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Tiếng Việt](README.vi.md) · [हिन्दी](README.hi.md) · [Bahasa Melayu](README.ms.md). Bản dịch có thể chậm hơn trang này.

---

*Bản dịch tiếng Việt này do máy/AI hỗ trợ thực hiện (machine/AI-assisted translation) dựa trên bản tiếng Anh ở revision 9309caf32363a818d8e8b066328b0384b5f71fe9 (trùng khớp với revision 70cb54b6d86a đã ghim trong DOCS-VI-01). Chưa có đánh giá của người bản ngữ; nếu nội dung khác biệt, [bản tiếng Anh](../../README.md) là bản có hiệu lực.*
