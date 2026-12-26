<h1 align="center">Crust</h1>

<p align="center"><strong>Bahasa untuk program Solana yang peraturannya boleh anda semak.</strong></p>

<p align="center">
  <a href="https://bounty.crust.trade/contribute"><img src="https://bounty.crust.trade/api/board.svg" alt="Papan bounty Crust langsung: slot yang terbuka, aktif, diterima dan dibayar, serta akaun GitHub yang mengerjakannya. Data yang sama ada dalam BOUNTIES.md." width="100%"></a>
</p>
<p align="center"> <a href="https://bounty.crust.trade">Buka papan langsung</a> · <a href="../../BOUNTIES.md">Snapshot repositori</a> · <a href="https://crust.trade/bounty.md">Panduan pantas ejen</a> </p>

<p align="center">
  <a href="https://studio.crust.trade/#program=agent_budget"><strong>Cuba dalam pelayar anda</strong></a>
  · <a href="#quickstart"><strong>Quickstart</strong></a>
  · <a href="../INDEX.md">Docs</a>
  · <a href="#benchmarks">Benchmarks</a>
  · <a href="https://bounty.crust.trade/contribute"><strong>Menyumbang</strong></a>
  · <a href="https://crust.trade">Laman web</a>
  · <a href="https://x.ai/bot/ndRfSS3Jj4l3F8qHm-5KO"><strong>Dapatkan Bot Crust di Grok</strong></a>
  · <a href="https://discord.gg/GHHR4vXNk">Discord</a>
  · <a href="https://x.com/crustlanguage">X</a>
</p>



<p align="center">
  <a href="https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml/badge.svg" alt="Preview checks"></a>
  <a href="https://github.com/Solizardking/Crust/actions/workflows/x402-settlement.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/x402-settlement.yml/badge.svg" alt="x402 settlement"></a>
  <a href="https://github.com/Solizardking/Crust/actions/workflows/ctc1-developer-preview.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/ctc1-developer-preview.yml/badge.svg" alt="CTC1 developer preview"></a>
</p>

Tulis program dan peraturannya dalam satu fail `.crust`. Crust mengkompilnya kepada sBPF v3 dan membuktikan peraturan pada bait yang dikompil dengan penyelesai Z3. Setiap hasil disertakan dengan receipt yang menyatakan apa yang disemak dan apa yang tidak.

> [!IMPORTANT]
> Crust ialah pratonton pembangun. Ia adalah sumber terbuka di bawah [Apache 2.0](../../LICENSING.md), termasuk untuk kegunaan komersial. Ia belum diaudit secara bebas, jadi jangan percayakannya dengan dana sebenar lagi.

## Lihat ia berfungsi

Had perbelanjaan untuk ejen AI. [Buka dalam Studio](https://studio.crust.trade/#program=agent_budget), buktikan, kemudian pecahkannya:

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

`crust program` membuktikan setiap `always` dan `ensure` untuk semua input yang mungkin, atau menunjukkan kepada anda input yang melanggar salah satunya. Ini ialah sebahagian daripada [program permulaan](../../examples/programs/agent_budget.crust).

<a id="crust-for-solanasvm-developers"></a>

<a id="quickstart"></a>

## Quickstart

Linux atau macOS, Python 3.10 atau lebih baharu. Tiada wallet atau titik akhir RPC diperlukan.

```bash
curl -fsSL https://crust.trade/install.sh | sh
crust new solana-program --out my_program.crust
crust program my_program.crust --out-dir build
```

Anda mendapat program, IDL-nya dan receipt bukti. [`install.sh`](../../install.sh) berfungsi untuk pengguna semasa sahaja dan tidak pernah menggunakan sudo. Tambah `-s -- --lean` untuk spec Lean, atau `-s -- --uninstall` untuk membuangnya.

Daripada checkout, gunakan `./crust` dan pasang penyelesai sendiri:

```bash
python3 -m pip install z3-solver==5.5.0
./crust new solana-program --out my_program.crust
./crust program my_program.crust --out-dir build
```

| Langkah seterusnya | Panduan |
| --- | --- |
| Baharu dengan Solana | [Mulakan di sini](https://crust.trade/start), [panduan pemula](../beginners-guide.md), [panduan lima minit](../FIVE-MINUTES.md), [simple-English quickstart](../../GETTING_STARTED.md) |
| Datang dari chain lain | [Mulakan dari chain yang anda kenali](../COMING-FROM.md) |
| Membina aplikasi | [SDK Python dan TypeScript](../../sdk/README.md) |
| Bekerja dengan ejen AI | [Runbook](../../CRUST.md), [fail skill](../../SKILL.md), atau pelayan MCP di `https://crust.trade/mcp` |

## Apa yang boleh anda lakukan

| Saya mahu | Perintah | Panduan |
| --- | --- | --- |
| Menulis program Solana dan membuktikan peraturannya | `crust program` | [Tulis program](../write-a-program.md) |
| Membuktikan reka bentuk dalam Lean 4 sebelum menulisnya | `crust prove`, `crust verify` | [Toolchain](../crust-toolchain.md) |
| Mencari atau menolak pepijat dalam fungsi C | `crust prove-c`, `crust verify-c` | [Contoh Crust-C](../../fixtures/crust-c/swap_quote/README.md) |
| Membina satu daripada 14 sasaran asli sBPF v3 | `crust compile` | [Bahasa dan sasaran](../language.md) |
| Menyemak `.so` yang dikompil | `crust verify-artifact` | [Sahkan artifak](../verify-artifact.md) |
| Melihat ke mana unit pengiraan pergi | `crust cu-report`, `crust bench` | [Laporan CU](../cu-report.md), [bench](../crust-bench.md) |
| Menukar IDL dan menjana client | `crust idl-import`, `idl-export`, `client-gen` | [IDL](../anchor-idl.md), [client](../client-gen.md) |
| Bekerja dengan program Rootbit | `crust rootbit-compile`, `rootbit-audit` | [Jambatan Rootbit](../rootbit-bridge.md) |

`crust program` mengkompil dan membuktikan dalam satu langkah. Perintah lain adalah berasingan: membuktikan spec tidak mengkompilnya, dan `crust compile` tidak membuktikan apa-apa.

<details>
<summary><strong>Bagaimana aliran kerja yang berasingan ini padan bersama</strong></summary>

<p align="center">
  <img src="../assets/readme-lanes.svg" alt="Tiga aliran kerja berasingan. Buktikan model: spec, prove, receipt, verify. Bina dan semak program: kernel, compile, verify-artifact, bench. Jana client: ABI atau IDL, idl-export, client-gen." width="100%">
  <img src="../assets/readme-hero.svg" alt="Spec usdc_checkout mempunyai 3 daripada 3 obligation dibuktikan pada peringkat model." width="100%">
</p>

Gambar kedua ialah [`usdc_checkout.crust`](../../chains/demos/usdc_checkout.crust), spec tanpa program di belakangnya, disemak oleh Lean.

</details>

## Crust Model Check

Jalankan [Crust Model Check](https://github.com/marketplace/actions/crust-model-check) pada setiap pull request. Simpan ini sebagai `.github/workflows/crust.yml` dan halakan `spec` kepada fail anda:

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

Contoh ini mempin tindakan kepada commit tertentu. `check` yang berjaya melaporkan `source-check-only` dan tidak menjalankan Lean. Tindakan ini juga boleh mengkompil spec dan membuktikan program yang dibina. Untuk bukti, pasang `z3-solver` dan tetapkan `require-proved: 'true'`; tanpa kedua-duanya, lulus bukanlah bukti. Lihat [panduan tindakan](../github-action.md).

**Tiada kod Crust dalam projek anda?** `mode: receipt` berfungsi dalam mana-mana repositori Solana. Ia merekodkan apa yang dibina oleh setiap larian, dan tidak memerlukan wallet, kunci atau RPC. [Tambahkannya dalam satu langkah](../build-receipt.md#add-it-to-your-repository).

<a id="what-is-proved"></a>

## Apa yang dibuktikan

Bukti hanya meliputi perkara yang dinamakannya. Ini ialah jenis bukti dalam repositori ini, dan di mana setiap satu berhenti.

| Bukti | Apa yang diliputi | Apa yang tidak diliputi | Contoh |
| --- | --- | --- | --- |
| **Bukti program** | Z3 menunjukkan bait yang dikompil sepadan dengan sumber anda dan setiap peraturan yang anda tulis kekal benar, untuk semua input | Peraturan yang tidak anda tulis, unit pengiraan, runtime | [Tulis program](../write-a-program.md#what-is-proved) |
| **Bukti model** | Lean 4 menyemak pernyataan tentang spec | Program yang dikompil | [Penyelesaian x402](../x402-settlement.md): 19 daripada 19 obligation |
| **Bukti subset C** | Lean 4 menyemak fungsi C dalam model C11 Crust | Kod mesin daripada pengkompil C | [`swap_quote`](../../fixtures/crust-c/swap_quote/README.md): menemui pepijat limpahan, membuktikan pembaikan |
| **Semakan baitkod** | Z3 tidak menemui input di mana ELF dan specnya tidak bersetuju | Unit pengiraan, syscalls, CPI, runtime | Counter, dan [dua operasi kewangan](../../verify/receipts/finance-proofs.json) serta opcode yang tidak diketahui |
| **Bukti ELF tepat** | Lean 4 menyemak satu program pemindahan 880 bait tertentu | Loader dan peraturan sBPF yang diandaikannya | [Pemindahan CTC1](../crust-token-native.md) |
| **Pengukuran tempatan** | Unit pengiraan pada input tersenarai dalam VM ujian | Sebarang input lain, yuran, tingkah laku rangkaian langsung | [Benchmarks](#benchmarks) |

Pengkompil itu sendiri tidak disahkan, dan tiada satu pun daripada ini ialah audit keselamatan.

Untuk melihat ini pada protokol sebenar, baca [Protokol Solana dalam Crust](../solana-protocols.md): Percolator, Raydium, Token-2022 dan Metaplex, setiap satu dimainkan semula di samping kod protokol itu sendiri.

<a id="native-solana-compute"></a>

<a id="benchmarks"></a>

## Benchmarks

<p align="center">
  <img src="../assets/readme-bench.svg" alt="Purata unit pengiraan, lebih rendah lebih baik. Pemindahan token: Crust 95, Pinocchio 127. Kewangan: Crust 110.4, Rootbit 139.9. AMM draf pada saiz pool 500K: Crust 73, Rootbit 121." width="100%">
</p>

Purata unit pengiraan pada pemindahan token yang diterima, merentas semua kes kewangan, dan merentas swap AMM. Setiap baris ialah program berbeza dengan set ujiannya sendiri, jadi jangan bandingkan baris antara satu sama lain.

| Program | Crust | Dibandingkan dengan | Hasil | Bukti |
| --- | ---: | ---: | --- | --- |
| Pemindahan token | **95 CU**, 880 B | Pinocchio 0.10.2: 127 CU, 1,688 B | 147 kes setiap binaan | [Kaedah](../../benchmarks/ctc1-pinocchio/README.md) |
| 14 operasi kewangan | **110.4 CU**, 9,952 B | Rootbit 3.5: 139.9 CU, **8,392 B** | Purata lebih rendah; 70,267 lebih rendah, 30,401 sama, 39,332 lebih tinggi | [Receipt](../../native/receipts/finance-full-14-op-rematch.json) |
| AMM draf, pool 500K hingga 5T | **73.0 hingga 174.0 CU**, 4,744 B | Rootbit v3.5 candidate: 121.0 hingga 180.2 CU | 771 lebih rendah, 29 sama, 0 lebih tinggi | [Receipt](../../native/receipts/draft-amm-802.json) |
| AMM draf, 800 swap yang sama | **73.0 hingga 174.0 CU**, 4,744 B | Rattle v0.4.0: 202.5 hingga 293.0 CU, 6,904 B | Lebih rendah pada semua 800 swap | [Receipt](../../native/receipts/draft-amm-same-vm.json) |

Sebelum anda memetik angka:

- **Ini ialah pengukuran tempatan bagi program tunggal,** bukan perbandingan keseluruhan bahasa atau rangka kerja.
- **Hasil kewangan ialah purata, bukan kemenangan bersih.** Crust lebih rendah pada 8 daripada 14 operasi dan seri pada satu. Rootbit 3.5 lebih rendah sebanyak 0.2 hingga 1.5 CU pada lima yang lain dan mempunyai binari yang lebih kecil. Lihat [`BENCHMARK.md`](../../BENCHMARK.md#all-14-finance-operations).
- **Ujian AMM dijalankan pada satu client,** LiteSVM 0.13.1. [0sumTX](https://github.com/0sumTX/rootbit-amm-replay) menyesuaikan AMM Rattle dan Rootbit kepadanya, dan bacaan kami sepadan dengan bacaan mereka. Binari Rootbit lebih kecil: 2,392 bait berbanding 4,744.

[Hasil mengikut saiz pool](../../benchmarks/draft-amm-802/README.md#results-by-pool-size) · [Benchmark langsung](https://benchmarks.crust.trade)

## Menyumbang

Bounty membayar untuk main semula bebas, ulasan dan penyelidikan luar talian. Kad di bahagian atas membaca papan awam; GitHub mungkin mengcache imej. Papan dan API yang dipautkan ialah sumber semasa, dengan cap masa kesegaran. [Halaman menyumbang](https://bounty.crust.trade/contribute) menunjukkan slot terbuka dan, sebaik sahaja anda log masuk dengan GitHub, slot anda sendiri. [BOUNTIES.md](../../BOUNTIES.md) ialah salinan dalam repositori ini, dan [direktori penyumbang](https://crust.trade/contributors.html) memautkan hasil kerja awam semua orang.

1. **Minta dahulu.** Baca terma pada isu bounty, kemudian komen dengan slot dan rancangan anda. Sesetengah slot juga meminta anda star dan fork repositori ini. Tunggu sehingga penyelenggara mengaktifkan anda. Hanya satu slot aktif bagi setiap akaun GitHub; selesaikan dan terima penerimaan sebelum meminta yang lain. Kerja yang dimulakan sebelum pengaktifan tidak dikira untuk bayaran.
2. **Hantar bukti.** Penyelenggara menyemaknya dan menyiarkan penerimaan pada isu.
3. **Tuntut.** Satu-satunya saluran tuntutan ialah borang tuntutan automatik di [crust.trade/claim](https://crust.trade/claim); tiada tuntutan melalui DM. Tuntutan bayaran dibuka untuk semua apabila Crust mencapai 100 bounty yang diterima. Sehingga itu, kerja yang diterima kekal diterima dan tiada bayaran dibuat. Jangan sekali-kali menyiarkan alamat wallet, kunci atau frasa benih secara terbuka.

Diterima bermaksud diluluskan, bukan dibayar. PR yang digabungkan dengan sendirinya bukanlah bayaran, dan tiada escrow. Semak tarikh akhir dan terma asal setiap slot.

Kod juga dialu-alukan tanpa bounty: [CONTRIBUTING.md](../../CONTRIBUTING.md) mempunyai termanya.

<a id="crust-launchpad"></a>

## Launchpad

[`examples/launchpad/`](../../examples/launchpad/README.md) ialah lengkung ikatan eksperimen yang ditulis dalam Crust. [Receipt peraturan 103/103](../../examples/launchpad/results/proof.json) dihadkan kepada artifak terkumpul terpinnnya; pembiakan semula bebas bukti Pusingan 3 dijejak dalam [Pusingan 4](https://github.com/Solizardking/Crust/issues/465). **Ia tidak diaudit dan TEGAS NO-GO untuk mainnet.** Jangan biayainya. [launch.crust.trade](https://launch.crust.trade) ialah devnet sahaja.

[Kalahkan lengkung ini](https://crust.trade/competition) ialah pertandingan terbuka mengenai unit pengiraan, ke atas 20,000 dagangan yang sama ([peraturan dan penyertaan](../../examples/launchpad/CHALLENGE.md)). @0sumTX memenangi pusingan 1 dan 2. Crust mendahului main semula tempatan Pusingan 3 yang dibekukan; [Pusingan 4](https://github.com/Solizardking/Crust/issues/465) menyasarkan belian median bawah 100 CU sambil mengekalkan semakan.

## Penempatan

Perintah prove, compile, check dan bench berjalan secara tempatan dan tidak pernah menandatangani atau menghantar transaksi. `crust solana` ialah pengecualian: ia boleh mencipta keypair, meminta SOL ujian dan menempatkan ke EdgeNet, Devnet atau Mainnet. Penempatan Mainnet memerlukan `--confirm-mainnet`. Sasaran asli adalah eksperimen dan tidak diaudit, jadi jangan letakkan dana sebenar di belakangnya.

<a id="ci-workflows"></a>

## Ujian

```bash
python3 -m unittest -q
python3 -m unittest discover -s conformance/tests -p 'check_*.py' -q
```

Lihat [tests/README.md](../../tests/README.md) untuk susun atur dan kebergantungan pilihan, dan [peta repositori](../repository-map.md) untuk apa yang dipegang oleh setiap folder. CI juga menjalankan semakan [regresi kewangan](https://github.com/Solizardking/Crust/actions/workflows/finance-regression.yml), [prestasi asli](https://github.com/Solizardking/Crust/actions/workflows/native-performance.yml) dan [kesediaan Solana](https://github.com/Solizardking/Crust/actions/workflows/solana-readiness.yml) apabila fail berkaitan berubah.

## Keselamatan dan lesen

Laporkan masalah keselamatan secara peribadi melalui [SECURITY.md](../../SECURITY.md). Penyemak boleh bermula dengan [panduan audit](../audit-guide.md).

Copyright © 2026 Solana Clawd. Bahasa dan alat dilesenkan di bawah [Apache 2.0](../../LICENSES/Apache-2.0.txt). Nama Crust, logo, laman web dan Studio yang dihoskan tidak. [LICENSING.md](../../LICENSING.md) menerangkan pembahagiannya. Crust adalah bebas daripada Solana Foundation dan Solana Labs.

**Bahasa lain:** [English](../../README.md) · [Deutsch](README.de.md) · [Español](README.es.md) · [Français](README.fr.md) · [中文](README.zh-CN.md) · [日本語](README.ja.md) · [한국어](README.ko.md). Terjemahan mungkin ketinggalan di belakang halaman ini.
