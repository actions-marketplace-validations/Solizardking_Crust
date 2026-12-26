<p align="center">
  <img src="../assets/readme-hero.svg" alt="Crust. Tulis spec. Semak bukti. Spec usdc_checkout mempunyai 3 daripada 3 obligation dibuktikan pada peringkat model." width="100%">
</p>

# Panduan pantas Crust dalam bahasa Melayu ringkas

Halaman ini menggunakan ayat yang pendek. Halaman penuh ialah [README](README.ms.md).

**Bahasa lain:** [English](../../GETTING_STARTED.md) · [日本語](GETTING_STARTED.ja.md)

> [!IMPORTANT]
> Bahasa dan alat Crust adalah percuma untuk digunakan di bawah [Apache 2.0](../../LICENSING.md), termasuk secara komersial. Crust tidak diaudit, jadi jangan percayakannya dengan dana sebenar lagi.

## Apa yang Crust lakukan

Crust melakukan tiga kerja berasingan:

1. Ia membuktikan peraturan. Anda menulis peraturan dalam fail `.crust`. Lean 4 menyemaknya.
2. Ia membina program Solana kecil dan menyemak baitnya.
3. Ia menjana client Rust dan TypeScript.

Bukti peraturan bukanlah bukti program. Untuk menyemak program, gunakan langkah 4.

<p align="center">
  <img src="../assets/readme-lanes.svg" alt="Tiga aliran kerja berasingan: buktikan model, bina dan semak program, dan jana client." width="100%">
</p>

## Istilah

| Istilah | Maksud |
| --- | --- |
| spec | Fail `.crust`. Ia menyatakan apa yang mesti benar. |
| obligation | Satu pernyataan dalam spec. Lean menyemaknya. |
| receipt | Fail JSON. Ia merekodkan apa yang disemak. |
| ELF | Fail program yang dikompil. Namanya berakhir dengan `.so`. |
| IDL | Penerangan JSON tentang instruction, akaun dan ralat. |
| client | Kod yang dijana yang menyediakan instruction. Ia tidak menandatangani atau menghantarnya. |
| CU | Unit pengiraan. Ia mengukur kerja yang dilakukan oleh program Solana. |

## Permulaan terpantas

Lakukan [panduan lima minit](../FIVE-MINUTES.md). Anda menulis peraturan, mengkompil program Solana dan membuktikannya. Anda tidak memerlukan Lean. Langkah pada halaman ini adalah untuk spec dan untuk program tetap yang lebih lama.

<a id="install"></a>

## 1. Pasang

Gunakan Python 3.10 atau lebih baharu. Jalankan setiap perintah dari akar repositori. Anda tidak memerlukan wallet atau titik akhir RPC.

Pasang Lean 4.36.0 untuk langkah 2 dan langkah 3. Versi ada dalam [`lean-toolchain`](../../lean-toolchain).

Pasang pakej ini untuk langkah 4 dan langkah 6:

```bash
python3 -m pip install --only-binary=:all: -r native/requirements-replay.txt
python3 -m pip install z3-solver==5.5.0
```

<a id="prove"></a>

## 2. Buktikan spec

```bash
./crust prove chains/demos/usdc_checkout.crust --out /tmp/usdc.json
```

Baris terakhir mesti menyebut `VERIFIED: 3/3 obligations proved (model-level)`. "Model-level" bermaksud bukti itu adalah tentang spec.

<a id="verify"></a>

## 3. Sahkan receipt

```bash
./crust verify /tmp/usdc.json
```

Perintah ini menjalankan semakan Lean sekali lagi. Kod keluar 0 bermaksud receipt itu betul.

<a id="artifact"></a>

## 4. Bina program dan semak baitnya

```bash
./crust compile native/examples/counter.crust --target sbpf-counter --out /tmp/counter.so
./crust verify-artifact /tmp/counter.so --abi counter --spec counter.crust --out /tmp/counter.json
```

Output mesti menyebut `symbolic: proved` dan `bytecode_verified: True`. Hasil ini adalah tentang fail ini sahaja. Ia tidak meliputi unit pengiraan, atau bahagian Solana yang tidak dimodelkan oleh Crust.

Crust boleh membina 14 bentuk program. Untuk melihatnya, jalankan `./crust build --list-targets`.

<a id="export"></a>

## 5. Jana client

```bash
./crust idl-export sdk/x402-settlement/abi.json --format anchor --out /tmp/x402.idl.json
./crust client-gen sdk/x402-settlement/abi.json --out-dir /tmp/x402-clients
```

Perintah pertama menulis IDL Anchor. Perintah kedua menulis client Rust, pembantu CPI `no_std` dan client TypeScript.

Crust juga membaca IDL Anchor dan manifest Rootbit. Lihat [Import dan eksport IDL](../anchor-idl.md) dan [penjanaan client](../client-gen.md).

<a id="benchmark"></a>

## 6. Ukur unit pengiraan

```bash
./crust bench draft-amm
```

Perintah ini menjalankan program dalam VM ujian tempatan. Angka adalah untuk input tersenarai sahaja. Ia bukan yuran rangkaian.

Perbandingan dengan alat lain, dan hadnya, ada dalam [README](README.ms.md#benchmarks).

## Sebelum penempatan

Perintah pada halaman ini berjalan secara tempatan. Ia tidak menandatangani atau menghantar transaksi.

`crust solana deploy` adalah berbeza. Ia boleh meletakkan program di EdgeNet, Devnet atau Mainnet. Program adalah eksperimen dan tiada audit. Jangan gunakan wang sebenar dengannya.

## Seterusnya

- [README](README.ms.md): apa yang dibuktikan dan apa yang tidak
- [Indeks dokumentasi](../INDEX.md)
- [Datang dari chain lain](../COMING-FROM.md)

Halaman ini ialah terjemahan dan mungkin ketinggalan di belakang versi bahasa Inggeris. Jika kedua-duanya berbeza, [versi bahasa Inggeris](../../GETTING_STARTED.md) yang berkuat kuasa.
