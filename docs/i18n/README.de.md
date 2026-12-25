<p align="center">
  <img src="../assets/readme-hero.svg" alt="Crust. Schreibe die Spec. Prüfe die Belege. Für die Spec usdc_checkout sind 3 von 3 Obligationen auf Modellebene bewiesen." width="100%">
</p>

<p align="center">
  <a href="https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml/badge.svg" alt="Preview checks"></a>
  <a href="https://github.com/Solizardking/Crust/actions/workflows/x402-settlement.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/x402-settlement.yml/badge.svg" alt="x402 settlement"></a>
  <a href="https://github.com/Solizardking/Crust/actions/workflows/ctc1-developer-preview.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/ctc1-developer-preview.yml/badge.svg" alt="CTC1 developer preview"></a>
</p>

<p align="center">
  <a href="#quickstart"><strong>Schnellstart</strong></a>
  · <a href="#what-is-proved">Was bewiesen ist</a>
  · <a href="#benchmarks">Benchmarks</a>
  · <a href="../INDEX.md">Dokumentation</a>
  · <a href="https://crust.trade">Website</a>
</p>

# Crust

Crust ist eine Sprache und Toolchain für Solana-Programme, deren Regeln sich prüfen lassen. Schreiben Sie die Regeln in eine `.crust`-Datei, und Lean 4 beweist sie. Davon getrennt kompilieren Sie unterstützte Programme zu kleinen sBPF-v3-Binärdateien, prüfen diese Binärdateien und erzeugen Rust- und TypeScript-Clients.

Zu jedem Ergebnis gehört ein Receipt, der festhält, was geprüft wurde und was nicht.

> [!IMPORTANT]
> Crust ist eine Entwicklervorschau. Sprache und Werkzeuge sind Open Source unter [Apache 2.0](../../LICENSING.md) (Englisch), auch für kommerzielle Nutzung. Crust wurde nicht unabhängig geprüft, also vertraue ihm noch keine echten Vermögenswerte an.

## Ein Beispiel

Nach dieser Checkout-Regel gilt eine Bestellung nur dann als erfüllt, wenn die Zahlung final ist, Mint, Händler und Referenz stimmen und der Betrag exakt passt:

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

## Schnellstart

Führen Sie die Befehle im Wurzelverzeichnis des Repositorys aus. Sie brauchen Python 3.10 oder neuer. Eine Wallet oder ein RPC-Endpunkt ist nicht nötig.

**1. Eine Spec prüfen.** Dafür genügt die Python-Standardbibliothek.

```bash
./crust check chains/demos/usdc_checkout.crust
```

**2. Die Spec beweisen.** Installieren Sie Lean 4.36.0, die Version aus [`lean-toolchain`](../../lean-toolchain), und dann:

```bash
./crust prove chains/demos/usdc_checkout.crust --out /tmp/usdc.json
./crust verify /tmp/usdc.json
```

**3. Ein Programm bauen und seine Bytes prüfen.** Dafür brauchen Sie die Solana-Test-VM und den Solver Z3:

```bash
python3 -m pip install --only-binary=:all: -r native/requirements-replay.txt
python3 -m pip install z3-solver==5.5.0
./crust compile native/examples/counter.crust --target sbpf-counter --out /tmp/counter.so
./crust verify-artifact /tmp/counter.so --abi counter --spec counter.crust --out /tmp/counter.json
```

**4. Clients erzeugen** aus einer Crust-ABI, einer Anchor-IDL oder einem Rootbit-Manifest:

```bash
./crust client-gen sdk/x402-settlement/abi.json --out-dir /tmp/x402-clients
```

Es gibt außerdem einen [Schnellstart in einfachem Englisch](../../GETTING_STARTED.md) und eine [Anleitung für KI-Agenten](../../CRUST.md).

## Wie alles zusammenhängt

<p align="center">
  <img src="../assets/readme-lanes.svg" alt="Drei getrennte Abläufe. Modell beweisen: Spec, prove, Receipt, verify. Programm bauen und prüfen: Kernel, compile, verify-artifact, bench. Clients erzeugen: ABI oder IDL, idl-export, client-gen." width="100%">
</p>

Diese Abläufe sind getrennt. Wer eine Spec beweist, kompiliert sie nicht, und wer ein Programm kompiliert, beweist es nicht. Die native Kompilierung akzeptiert [14 bestimmte Programmformen](../language.md), nicht beliebigen Crust-Code. `./crust build --list-targets` listet sie auf.

| Ich möchte | Befehl | Anleitung |
| --- | --- | --- |
| Die Regeln einer Spec beweisen | `crust prove`, `crust verify` | [Toolchain](../crust-toolchain.md) |
| Einen Fehler in einer C-Funktion finden oder ausschließen | `crust prove-c`, `crust verify-c` | [Crust-C-Beispiel](../../fixtures/crust-c/swap_quote/README.md) |
| Ein sBPF-v3-Programm bauen | `crust compile` | [Sprache und Targets](../language.md) |
| Eine kompilierte `.so` prüfen | `crust verify-artifact` | [Artefakt prüfen](../verify-artifact.md) |
| Sehen, wo Compute Units verbraucht werden | `crust cu-report`, `crust bench` | [CU-Bericht](../cu-report.md), [bench](../crust-bench.md) |
| IDLs umwandeln und Clients erzeugen | `crust idl-import`, `idl-export`, `client-gen` | [IDL](../anchor-idl.md), [Clients](../client-gen.md) |
| Mit Rootbit-Programmen arbeiten | `crust rootbit-compile`, `rootbit-audit` | [Rootbit-Brücke](../rootbit-bridge.md) |

<a id="what-is-proved"></a>

## Was bewiesen ist

Ein Beweis gilt nur für das, was er benennt. Diese Arten von Belegen gibt es in diesem Repository, und hier endet jede von ihnen.

| Beleg | Was er abdeckt | Was er nicht abdeckt | Beispiel |
| --- | --- | --- | --- |
| **Modellbeweis** | Lean 4 prüft Aussagen über die Spec | Das kompilierte Programm | [x402-Settlement](../x402-settlement.md): 19 von 19 Obligationen |
| **Beweis für die C-Teilmenge** | Lean 4 prüft eine C-Funktion in Crusts C11-Modell | Maschinencode eines C-Compilers | [`swap_quote`](../../fixtures/crust-c/swap_quote/README.md): findet einen Überlauffehler und beweist die Korrektur |
| **Bytecode-Prüfung** | Z3 findet keine Eingabe, bei der ELF und Spec voneinander abweichen | Compute Units, Syscalls, CPI, die Laufzeitumgebung | Counter und [zwei Finanzoperationen](../../verify/receipts/finance-proofs.json) sowie unbekannte Opcodes |
| **Beweis für ein exaktes ELF** | Lean 4 prüft ein bestimmtes Transferprogramm mit 880 Byte | Den Loader und die vorausgesetzten sBPF-Regeln | [CTC1-Transfer](../crust-token-native.md) |
| **Lokale Messung** | Compute Units für aufgeführte Eingaben in einer Test-VM | Andere Eingaben, Gebühren, Verhalten im Live-Netz | [Benchmarks](#benchmarks) |

Der Compiler selbst ist nicht verifiziert, und nichts davon ist ein Sicherheitsaudit.

<a id="native-solana-compute"></a>

<a id="benchmarks"></a>

## Benchmarks

<p align="center">
  <img src="../assets/readme-bench.svg" alt="Mittlere Compute Units, weniger ist besser. Token-Transfer: Crust 95, Pinocchio 127. Finanzen: Crust 110.4, Rootbit 139.9. Draft AMM mit 500K-Pool: Crust 73, Rootbit 121." width="100%">
</p>

Mittlere Compute Units für akzeptierte Token-Transfers, für alle Finanzfälle und für AMM-Swaps. Jede Zeile ist ein anderes Programm mit eigenen Testfällen, vergleichen Sie die Zeilen also nicht miteinander.

| Programm | Crust | Verglichen mit | Ergebnis | Beleg |
| --- | ---: | ---: | --- | --- |
| Token-Transfer | **95 CU**, 880 B | Pinocchio 0.10.2: 127 CU, 1,688 B | 147 Fälle je Build | [Methode](../../benchmarks/ctc1-pinocchio/README.md) |
| 14 Finanzoperationen | **110.4 CU**, 9,952 B | Rootbit v2.5.0: 237.2 CU, 10,248 B | Niedriger in allen 140,000 Fällen | [Receipt](../../native/receipts/finance-full-14-op.json) |
| Draft AMM, Pools von 500K bis 5T | **73.0 bis 174.0 CU**, 4,744 B | Rootbit v3.5 candidate: 121.0 bis 180.2 CU | 771 niedriger, 29 gleich, 0 höher | [Receipt](../../native/receipts/draft-amm-802.json) |

Diese Einschränkungen gehören dazu, wenn Sie die Zahlen zitieren:

- **Der AMM-Vergleich nutzt zwei VM-Versionen.** Crust lief auf solders 0.29.0. Die Rootbit-Werte stammen aus einem veröffentlichten [0sumTX-Datensatz](https://github.com/0sumTX/rootbit-amm-replay/blob/443a66affb037ba8a357e188c9227373f999d4f2/results/pool-sizes.csv), gemessen mit LiteSVM 0.13.1.
- **Der Finanzvergleich gilt für ein älteres Rootbit.** Spätere Versionen wurden nicht gemessen.
- **Der Token-Transfer ist ein einzelnes, eng gefasstes Programm,** kein Vergleich ganzer Frameworks.

<details>
<summary><strong>Draft-AMM-Ergebnisse nach Pool-Größe</strong></summary>

Jede Größe umfasst 100 Swaps. Zwei zusätzliche Grenzfälle bei 2^32 − 1 und 2^32 ergeben zusammen die 802 des Receipts. Sie kosten 72 und 80 CU, Rootbit braucht in beiden Fällen 118.

| Pool, je Seite | Crust, mittlere CU | Rootbit, mittlere CU | Niedriger / gleich / höher |
| --- | ---: | ---: | ---: |
| 500K | 73.00 | 121.00 | 100 / 0 / 0 |
| 5M | 73.00 | 121.00 | 100 / 0 / 0 |
| 50M | 73.00 | 121.00 | 100 / 0 / 0 |
| 500M | 73.00 | 121.00 | 100 / 0 / 0 |
| 5B | 78.04 | 121.00 | 100 / 0 / 0 |
| 50B | 158.35 | 176.25 | 100 / 0 / 0 |
| 500B | 171.01 | 179.37 | 91 / 9 / 0 |
| 5T | 173.95 | 180.16 | 80 / 20 / 0 |

ELF-SHA-256: `c30498e7d726846a1e931466e968a7621089cec0ffe44e4b5df8890a5612f56c`. [Lauf reproduzieren](../../benchmarks/draft-amm-802/README.md) oder den kleineren Satz aus dem Repository mit `./crust bench draft-amm` abspielen.

</details>

## Was im Repository liegt

| Pfad | Inhalt |
| --- | --- |
| [`crustcli/`](../../crustcli/), [`compiler/`](../../compiler/) | Der Befehl `crust`, Parser, Typprüfer und sBPF-Backends |
| [`chains/`](../../chains/) | Specs für Solana, Bitcoin, Ethereum, Zcash und Cardano. Die vier außer Solana sind reine Modelle |
| [`native/`](../../native/) | sBPF-Beispielquellen, Lean-Modelle und Benchmark-Receipts |
| [`verify/`](../../verify/) | Der Bytecode-Prüfer |
| [`crust_c/`](../../crust_c/) | Analyse und Beweis für die C11-Teilmenge |
| [`sdk/`](../../sdk/) | Erzeugte Clients für das x402-Settlement und das CTC1-Token |
| [`fixtures/rootbit-abi-1/`](../../fixtures/rootbit-abi-1/) | Rootbit-Testfixtures: [v1](../../fixtures/rootbit-abi-1/v1/ABI-SUBSET.md) für den Adapter, [v2](../../fixtures/rootbit-abi-1/v2/README.md) vom Rootbit-Compiler exportiert |
| [`studio/`](../../studio/), [`editors/vscode/`](../../editors/vscode/README.md) | Ein lokaler Browser-Editor und VS-Code-Unterstützung |

Sie kommen von einer anderen Chain? Beginnen Sie mit [dieser Anleitung](../COMING-FROM.md). Alles Weitere steht im [Dokumentationsindex](../INDEX.md).

## Deployment

Die Befehle zum Beweisen, Kompilieren, Prüfen und Messen laufen lokal und signieren oder senden nie eine Transaktion.

`crust solana` ist die Ausnahme. Der Befehl kann ein Schlüsselpaar erzeugen, Test-SOL anfordern und ein kompiliertes Programm auf EdgeNet, Devnet oder Mainnet deployen. Mainnet-Deployments verlangen `--confirm-mainnet`. Die nativen Targets sind experimentell und nicht auditiert, setzen Sie also kein echtes Geld darauf.

<a id="ci-workflows"></a>

## Tests

```bash
python3 -m unittest -q
python3 -m unittest discover -s conformance/tests -p 'check_*.py' -q
```

Die CI führt außerdem Prüfungen für [Finanzregression](https://github.com/Solizardking/Crust/actions/workflows/finance-regression.yml), [native Leistung](https://github.com/Solizardking/Crust/actions/workflows/native-performance.yml) und [Solana-Bereitschaft](https://github.com/Solizardking/Crust/actions/workflows/solana-readiness.yml) aus. Manche laufen nur, wenn sich zugehörige Dateien ändern.

## Feedback, Sicherheit und Lizenz

Ideen und Fehlerberichte sind in den [Issues](https://github.com/Solizardking/Crust/issues) willkommen. Codebeiträge brauchen vorher eine schriftliche Vereinbarung, siehe [CONTRIBUTING.md](../../CONTRIBUTING.md). Melden Sie Sicherheitsprobleme vertraulich über [SECURITY.md](../../SECURITY.md).

Copyright © 2026 Solana Clawd. Sprache und Werkzeuge stehen unter [Apache 2.0](../../LICENSING.md); Name, Logo, Websites und Studio nicht. Crust ist unabhängig von der Solana Foundation und Solana Labs.

**Andere Sprachen:** [English](../../README.md) · [Español](README.es.md) · [Français](README.fr.md) · [中文](README.zh-CN.md) · [日本語](README.ja.md) · [한국어](README.ko.md). Diese Seite ist eine Übersetzung und kann hinter der englischen Fassung zurückliegen. Bei Abweichungen gilt die englische Fassung.
