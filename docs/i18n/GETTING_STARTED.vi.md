<p align="center">
  <img src="../assets/readme-hero.svg" alt="Crust. Viết đặc tả. Kiểm tra bằng chứng. Đặc tả usdc_checkout có 3 trong 3 nghĩa vụ được chứng minh ở mức mô hình." width="100%">
</p>

# Hướng dẫn nhanh Crust bằng tiếng Việt đơn giản

Trang này dùng các câu ngắn. Trang đầy đủ là [README.md](../../README.md).

Trang này cũng được dịch sang: [English](../../GETTING_STARTED.md) · [Deutsch](README.de.md) · [Español](README.es.md) · [Français](README.fr.md) · [中文](README.zh-CN.md) · [日本語](GETTING_STARTED.ja.md) · [한국어](README.ko.md)

> [!IMPORTANT]
> Ngôn ngữ và các công cụ Crust được dùng miễn phí theo [Apache 2.0](../../LICENSING.md), kể cả cho mục đích thương mại. Crust chưa được kiểm toán, vì vậy đừng tin nó với tiền thật.

## Crust làm gì

Crust làm ba việc riêng biệt:

1. Nó chứng minh các quy tắc. Bạn viết quy tắc trong một tệp `.crust`. Lean 4 kiểm tra chúng.
2. Nó xây dựng các chương trình Solana nhỏ và kiểm tra byte của chúng.
3. Nó sinh client Rust và TypeScript.

Chứng minh các quy tắc không phải là chứng minh chương trình. Để kiểm tra chương trình, hãy dùng bước 4.

<p align="center">
  <img src="../assets/readme-lanes.svg" alt="Ba quy trình tách biệt: chứng minh mô hình, xây dựng và kiểm tra chương trình, và sinh client." width="100%">
</p>

## Các từ

| Từ | Ý nghĩa |
| --- | --- |
| đặc tả (spec) | Một tệp `.crust`. Nó nêu điều gì phải đúng. |
| nghĩa vụ (obligation) | Một phát biểu trong đặc tả. Lean kiểm tra nó. |
| biên nhận (receipt) | Một tệp JSON. Nó ghi lại điều gì đã được kiểm tra. |
| ELF | Tệp chương trình đã biên dịch. Tên của nó kết thúc bằng `.so`. |
| IDL | Một mô tả JSON về các lệnh, tài khoản và lỗi. |
| client | Mã được sinh ra để chuẩn bị một lệnh. Nó không ký và không gửi lệnh. |
| CU | Đơn vị tính toán. Chúng đo công việc mà một chương trình Solana thực hiện. |

## Bắt đầu nhanh nhất

Hãy làm [hướng dẫn năm phút](../../docs/FIVE-MINUTES.md). Bạn viết các quy tắc, biên dịch một chương trình Solana và chứng minh nó. Bạn không cần Lean. Các bước trên trang này dành cho đặc tả và cho những chương trình cố định cũ.

<a id="install"></a>

## 1. Cài đặt

Dùng Python 3.10 trở lên. Chạy mọi lệnh từ thư mục gốc của kho. Bạn không cần ví hay điểm cuối RPC.

Cài Lean 4.36.0 cho bước 2 và bước 3. Phiên bản nằm trong [`lean-toolchain`](../../lean-toolchain).

Cài các gói sau cho bước 4 và bước 6:

```bash
python3 -m pip install --only-binary=:all: -r native/requirements-replay.txt
python3 -m pip install z3-solver==5.5.0
```

<a id="prove"></a>

## 2. Chứng minh một đặc tả

```bash
./crust prove chains/demos/usdc_checkout.crust --out /tmp/usdc.json
```

Dòng cuối phải nói `VERIFIED: 3/3 obligations proved (model-level)`. "Model-level" (mức mô hình) nghĩa là chứng minh nói về đặc tả.

<a id="verify"></a>

## 3. Xác minh biên nhận

```bash
./crust verify /tmp/usdc.json
```

Lệnh này chạy lại bước kiểm tra của Lean. Mã thoát 0 nghĩa là biên nhận đúng.

<a id="artifact"></a>

## 4. Xây dựng một chương trình và kiểm tra byte của nó

```bash
./crust compile native/examples/counter.crust --target sbpf-counter --out /tmp/counter.so
./crust verify-artifact /tmp/counter.so --abi counter --spec counter.crust --out /tmp/counter.json
```

Kết quả đầu ra phải nói `symbolic: proved` và `bytecode_verified: True`. Kết quả này chỉ nói về tệp này. Nó không bao gồm đơn vị tính toán, hay những phần của Solana mà Crust không mô hình hoá.

Crust có thể xây dựng 14 dạng chương trình. Để xem chúng, hãy chạy `./crust build --list-targets`.

<a id="export"></a>

## 5. Sinh client

```bash
./crust idl-export sdk/x402-settlement/abi.json --format anchor --out /tmp/x402.idl.json
./crust client-gen sdk/x402-settlement/abi.json --out-dir /tmp/x402-clients
```

Lệnh thứ nhất ghi một Anchor IDL. Lệnh thứ hai ghi một client Rust, một helper CPI `no_std` và một client TypeScript.

Crust cũng đọc được Anchor IDL và manifest Rootbit. Xem [Nhập và xuất IDL](../../docs/anchor-idl.md) và [sinh client](../../docs/client-gen.md).

<a id="benchmark"></a>

## 6. Đo đơn vị tính toán

```bash
./crust bench draft-amm
```

Lệnh này chạy chương trình trong một VM thử nghiệm cục bộ. Các con số chỉ dành cho những đầu vào được liệt kê. Chúng không phải phí mạng.

Các so sánh với công cụ khác, và giới hạn của chúng, nằm trong [README](../../README.md#benchmarks).

## Trước khi bạn triển khai

Các lệnh trên trang này chạy cục bộ. Chúng không ký và không gửi giao dịch.

`crust solana deploy` thì khác. Nó có thể đưa một chương trình lên EdgeNet, Devnet hoặc Mainnet. Các chương trình này là thử nghiệm và chưa được kiểm toán. Đừng dùng tiền thật với chúng.

## Tiếp theo

- [README](../../README.md): điều gì được chứng minh và điều gì không
- [Mục lục tài liệu](../../docs/INDEX.md)
- [Đến từ một chuỗi khác](../../docs/COMING-FROM.md)

---

*Bản dịch tiếng Việt này do máy/AI hỗ trợ thực hiện (machine/AI-assisted translation) dựa trên bản tiếng Anh ở revision 9309caf32363a818d8e8b066328b0384b5f71fe9 (trùng khớp với revision 70cb54b6d86a đã ghim trong DOCS-VI-01). Chưa có đánh giá của người bản ngữ; nếu nội dung khác biệt, [bản tiếng Anh](../../GETTING_STARTED.md) là bản có hiệu lực.*
