<h1 align="center">Crust</h1>

<p align="center"><strong>Eine Sprache für Solana-Programme, deren Regeln Sie prüfen können.</strong></p>

<p align="center">
  <a href="https://studio.crust.trade/#program=agent_budget"><strong>Im Browser ausprobieren</strong></a>
  · <a href="#quickstart"><strong>Schnellstart</strong></a>
  · <a href="../INDEX.md">Dokumentation</a>
  · <a href="#benchmarks">Benchmarks</a>
  · <a href="https://bounty.crust.trade/contribute"><strong>Mitwirken</strong></a>
  · <a href="https://crust.trade">Website</a>
  · <a href="https://x.ai/bot/ndRfSS3Jj4l3F8qHm-5KO"><strong>Crust Bot auf Grok holen</strong></a>
  · <a href="https://discord.gg/GHHR4vXNk">Discord</a>
  · <a href="https://x.com/crustlanguage">X</a>
</p>

<p align="center">
  <a href="https://bounty.crust.trade/contribute"><img src="https://bounty.crust.trade/api/board.svg" alt="Live-Bounty-Board von Crust: offene, aktive, akzeptierte und ausgezahlte Slots und die GitHub-Konten, die daran arbeiten. Dieselben Daten stehen in BOUNTIES.md." width="100%"></a>
</p>

<p align="center">
  <a href="https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml/badge.svg" alt="Preview checks"></a>
  <a href="https://github.com/Solizardking/Crust/actions/workflows/x402-settlement.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/x402-settlement.yml/badge.svg" alt="x402 settlement"></a>
  <a href="https://github.com/Solizardking/Crust/actions/workflows/ctc1-developer-preview.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/ctc1-developer-preview.yml/badge.svg" alt="CTC1 developer preview"></a>
</p>

Schreiben Sie ein Programm und seine Regeln in eine einzige `.crust`-Datei. Crust kompiliert sie zu sBPF v3 und beweist die Regeln auf den kompilierten Bytes mit dem Z3-Solver. Zu jedem Ergebnis gehört ein Receipt, der festhält, was geprüft wurde und was nicht.

> [!IMPORTANT]
> Crust ist eine Entwicklervorschau. Es ist Open Source unter [Apache 2.0](../../LICENSING.md), auch für kommerzielle Nutzung. Es wurde nicht unabhängig auditiert, also vertrauen Sie ihm noch keine echten Vermögenswerte an.

## In Aktion sehen

Ein Ausgabelimit für einen KI-Agenten. [Öffnen Sie es in Studio](https://studio.crust.trade/#program=agent_budget), beweisen Sie es und brechen Sie dann eine Regel:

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

`crust program` beweist jedes `always` und `ensure` für alle möglichen Eingaben oder zeigt Ihnen eine Eingabe, die eines davon bricht. Dies ist Teil des [Starterprogramms](../../examples/programs/agent_budget.crust).

<a id="crust-for-solanasvm-developers"></a>

<a id="quickstart"></a>

## Schnellstart

Linux oder macOS, Python 3.10 oder neuer. Keine Wallet und kein RPC-Endpunkt nötig.

```bash
curl -fsSL https://crust.trade/install.sh | sh
crust new solana-program --out my_program.crust
crust program my_program.crust --out-dir build
```

Sie erhalten das Programm, seine IDL und einen Beweis-Receipt. [`install.sh`](../../install.sh) installiert nur für den aktuellen Benutzer und nutzt nie sudo. Fügen Sie `-s -- --lean` für Lean-Specs hinzu oder `-s -- --uninstall`, um es zu entfernen.

Aus einem Checkout verwenden Sie `./crust` und installieren den Solver selbst:

```bash
python3 -m pip install z3-solver==5.5.0
./crust new solana-program --out my_program.crust
./crust program my_program.crust --out-dir build
```

| Nächster Schritt | Anleitung |
| --- | --- |
| Neu bei Solana | [Hier starten](https://crust.trade/start), [Anfängeranleitung](../beginners-guide.md), [Fünf-Minuten-Anleitung](../FIVE-MINUTES.md), [Schnellstart in einfachem Deutsch](GETTING_STARTED.de.md) |
| Von einer anderen Chain kommend | [Starten Sie von der Chain, die Sie kennen](../COMING-FROM.md) |
| Eine App bauen | [Python- und TypeScript-SDK](../../sdk/README.md) |
| Mit einem KI-Agenten arbeiten | [Runbook](../../CRUST.md), [Skill-Datei](../../SKILL.md) oder der MCP-Server unter `https://crust.trade/mcp` |

## Was Sie tun können

| Ich möchte | Befehl | Anleitung |
| --- | --- | --- |
| Ein Solana-Programm schreiben und seine Regeln beweisen | `crust program` | [Ein Programm schreiben](../write-a-program.md) |
| Ein Design in Lean 4 beweisen, bevor ich es schreibe | `crust prove`, `crust verify` | [Toolchain](../crust-toolchain.md) |
| Einen Fehler in einer C-Funktion finden oder ausschließen | `crust prove-c`, `crust verify-c` | [Crust-C-Beispiel](../../fixtures/crust-c/swap_quote/README.md) |
| Eines der 14 nativen sBPF-v3-Targets bauen | `crust compile` | [Sprache und Targets](../language.md) |
| Eine kompilierte `.so` prüfen | `crust verify-artifact` | [Ein Artefakt prüfen](../verify-artifact.md) |
| Sehen, wohin Compute Units gehen | `crust cu-report`, `crust bench` | [CU-Bericht](../cu-report.md), [bench](../crust-bench.md) |
| IDLs umwandeln und Clients erzeugen | `crust idl-import`, `idl-export`, `client-gen` | [IDL](../anchor-idl.md), [Clients](../client-gen.md) |
| Mit Rootbit-Programmen arbeiten | `crust rootbit-compile`, `rootbit-audit` | [Rootbit-Brücke](../rootbit-bridge.md) |

`crust program` kompiliert und beweist in einem Schritt. Die anderen Befehle sind getrennt: Eine Spec zu beweisen kompiliert sie nicht, und `crust compile` beweist nichts.

<details>
<summary><strong>Wie die getrennten Abläufe zusammenhängen</strong></summary>

<p align="center">
  <img src="../assets/readme-lanes.svg" alt="Drei getrennte Abläufe. Modell beweisen: Spec, prove, Receipt, verify. Programm bauen und prüfen: Kernel, compile, verify-artifact, bench. Clients erzeugen: ABI oder IDL, idl-export, client-gen." width="100%">
  <img src="../assets/readme-hero.svg" alt="Für die Spec usdc_checkout sind 3 von 3 Obligationen auf Modellebene bewiesen." width="100%">
</p>

Das zweite Bild ist [`usdc_checkout.crust`](../../chains/demos/usdc_checkout.crust), eine Spec ohne Programm dahinter, geprüft von Lean.

</details>

## Crust Model Check

Führen Sie [Crust Model Check](https://github.com/marketplace/actions/crust-model-check) bei jedem Pull Request aus. Speichern Sie dies als `.github/workflows/crust.yml` und lassen Sie `spec` auf Ihre Datei zeigen:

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

Das Beispiel fixiert die Action auf einen bestimmten Commit. Ein erfolgreicher `check` meldet `source-check-only` und führt Lean nicht aus. Die Action kann Specs auch kompilieren und ein gebautes Programm beweisen. Für Beweise installieren Sie `z3-solver` und setzen `require-proved: 'true'`; ohne beides ist ein Bestehen kein Beweis. Siehe [die Anleitung zur Action](../github-action.md).

**Kein Crust-Code in Ihrem Projekt?** `mode: receipt` funktioniert in jedem Solana-Repository. Es hält fest, was jeder Lauf gebaut hat, und braucht keine Wallet, keinen Schlüssel und kein RPC. [In einem Schritt hinzufügen](../build-receipt.md#add-it-to-your-repository).

<a id="what-is-proved"></a>

## Was bewiesen ist

Ein Beweis gilt nur für das, was er benennt. Dies sind die Arten von Belegen in diesem Repository, und hier endet jede von ihnen.

| Beleg | Was er abdeckt | Was er nicht abdeckt | Beispiel |
| --- | --- | --- | --- |
| **Programmbeweis** | Z3 zeigt, dass die kompilierten Bytes mit Ihrer Quelle übereinstimmen und jede geschriebene Regel für alle Eingaben gilt | Regeln, die Sie nicht geschrieben haben, Compute Units, die Laufzeitumgebung | [Ein Programm schreiben](../write-a-program.md#what-is-proved) |
| **Modellbeweis** | Lean 4 prüft Aussagen über die Spec | Das kompilierte Programm | [x402-Settlement](../x402-settlement.md): 19 von 19 Obligationen |
| **Beweis für die C-Teilmenge** | Lean 4 prüft eine C-Funktion in Crusts C11-Modell | Maschinencode eines C-Compilers | [`swap_quote`](../../fixtures/crust-c/swap_quote/README.md): findet einen Überlauffehler und beweist die Korrektur |
| **Bytecode-Prüfung** | Z3 findet keine Eingabe, bei der ELF und Spec voneinander abweichen | Compute Units, Syscalls, CPI, die Laufzeitumgebung | Counter und [zwei Finanzoperationen](../../verify/receipts/finance-proofs.json) sowie unbekannte Opcodes |
| **Beweis für ein exaktes ELF** | Lean 4 prüft ein bestimmtes Transferprogramm mit 880 Byte | Den Loader und die vorausgesetzten sBPF-Regeln | [CTC1-Transfer](../crust-token-native.md) |
| **Lokale Messung** | Compute Units für aufgeführte Eingaben in einer Test-VM | Andere Eingaben, Gebühren, Verhalten im Live-Netz | [Benchmarks](#benchmarks) |

Der Compiler selbst ist nicht verifiziert, und nichts davon ist ein Sicherheitsaudit.

Wie das an echten Protokollen aussieht, lesen Sie in [Solana-Protokolle in Crust](../solana-protocols.md): Percolator, Raydium, Token-2022 und Metaplex, jedes neben dem eigenen Code des Protokolls erneut abgespielt.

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
| 14 Finanzoperationen | **110.4 CU**, 9,952 B | Rootbit 3.5: 139.9 CU, **8,392 B** | Niedriger im Mittel; 70,267 niedriger, 30,401 gleich, 39,332 höher | [Receipt](../../native/receipts/finance-full-14-op-rematch.json) |
| Draft AMM, Pools von 500K bis 5T | **73.0 bis 174.0 CU**, 4,744 B | Rootbit v3.5 candidate: 121.0 bis 180.2 CU | 771 niedriger, 29 gleich, 0 höher | [Receipt](../../native/receipts/draft-amm-802.json) |
| Draft AMM, dieselben 800 Swaps | **73.0 bis 174.0 CU**, 4,744 B | Rattle v0.4.0: 202.5 bis 293.0 CU, 6,904 B | Bei allen 800 Swaps niedriger | [Receipt](../../native/receipts/draft-amm-same-vm.json) |

Bevor Sie eine Zahl zitieren:

- **Dies sind lokale Messungen einzelner Programme,** keine Vergleiche ganzer Sprachen oder Frameworks.
- **Das Finanzergebnis ist ein Mittelwert, kein klarer Sieg.** Crust liegt bei 8 von 14 Operationen niedriger und einmal gleichauf. Bei den anderen fünf liegt Rootbit 3.5 um 0.2 bis 1.5 CU niedriger und hat die kleinere Binärdatei. Siehe [`BENCHMARK.md`](../../BENCHMARK.md#all-14-finance-operations).
- **Der AMM-Test lief auf einem Client,** LiteSVM 0.13.1. [0sumTX](https://github.com/0sumTX/rootbit-amm-replay) hat die AMMs von Rattle und Rootbit dafür angepasst, und unsere Werte stimmen mit deren überein. Rootbits Binärdatei ist kleiner: 2,392 Byte gegenüber 4,744.

[Ergebnisse nach Pool-Größe](../../benchmarks/draft-amm-802/README.md#results-by-pool-size) · [Live-Benchmarks](https://benchmarks.crust.trade)

## Mitwirken

Bounties zahlen für unabhängige Wiederholungen, Reviews und Offline-Forschung. Die Karte oben liest das öffentliche Board; GitHub kann das Bild zwischenspeichern. Das verlinkte Board und die API sind die aktuelle Quelle, mit Zeitstempeln zur Aktualität. [Die Mitwirkungsseite](https://bounty.crust.trade/contribute) zeigt offene Slots und, sobald Sie sich mit GitHub anmelden, Ihre eigenen. [BOUNTIES.md](../../BOUNTIES.md) ist die Kopie in diesem Repository, und das [Verzeichnis der Beitragenden](https://crust.trade/contributors.html) verlinkt die öffentliche Arbeit aller.

1. **Fragen Sie zuerst.** Lesen Sie die Bedingungen auf dem Bounty-Issue und kommentieren Sie dann mit dem Slot und Ihrem Plan. Manche Slots bitten außerdem darum, dieses Repository zu sternen und zu forken. Warten Sie, bis ein Maintainer Sie aktiviert. Nur ein aktiver Slot pro GitHub-Konto; schließen Sie einen Slot ab und erhalten Sie die Annahme, bevor Sie einen weiteren anfragen. Arbeit, die vor der Aktivierung begonnen wurde, zählt nicht für die Zahlung.
2. **Reichen Sie Belege ein.** Ein Maintainer prüft sie und postet die Annahme auf dem Issue.
3. **Fordern Sie die Zahlung an.** Auszahlungen können beantragt werden, sobald Crust 100 akzeptierte Bounties erreicht. Bis dahin bleibt akzeptierte Arbeit akzeptiert, und Sie müssen keine Adresse senden. Danach reichen Sie sie privat über die [Claim-Seite](https://bounty.crust.trade/claim) ein. Posten Sie Wallet-Adressen, Schlüssel oder Seed-Phrasen niemals öffentlich.

Akzeptiert heißt genehmigt, nicht ausgezahlt. Ein gemergter PR ist für sich allein keine Auszahlung, und es gibt kein Escrow. Prüfen Sie die Frist und die ursprünglichen Bedingungen jedes Slots.

Code ist auch ohne Bounty willkommen: [CONTRIBUTING.md](../../CONTRIBUTING.md) enthält die Bedingungen.

<a id="crust-launchpad"></a>

## Launchpad

[`examples/launchpad/`](../../examples/launchpad/README.md) ist eine experimentelle Bonding Curve, geschrieben in Crust. Der [Beleg zu 103 von 103 Regeln](../../examples/launchpad/results/proof.json) ist auf sein gepinntes kompiliertes Artefakt beschränkt; die unabhängige Reproduktion des Round-3-Beweises wird in [Round 4](https://github.com/Solizardking/Crust/issues/465) verfolgt. **Sie ist nicht auditiert und für Mainnet strikt NO-GO.** Finanzieren Sie sie nicht. [launch.crust.trade](https://launch.crust.trade) ist nur Devnet.

[Beat this curve](https://crust.trade/competition) ist ein offener Wettbewerb um Compute Units über dieselben 20,000 Trades ([Regeln und Einreichungen](../../examples/launchpad/CHALLENGE.md)). @0sumTX hat Runde 1 und 2 gewonnen. Crust führt im eingefrorenen lokalen Round-3-Replay; [Round 4](https://github.com/Solizardking/Crust/issues/465) zielt auf einen Median-Kauf unter 100 CU, bei unveränderten Prüfungen.

## Deployment

Die Befehle zum Beweisen, Kompilieren, Prüfen und Messen laufen lokal und signieren oder senden nie eine Transaktion. `crust solana` ist die Ausnahme: Es kann ein Schlüsselpaar erzeugen, Test-SOL anfordern und auf EdgeNet, Devnet oder Mainnet deployen. Mainnet-Deployments verlangen `--confirm-mainnet`. Die nativen Targets sind experimentell und nicht auditiert, setzen Sie also kein echtes Geld darauf.

<a id="ci-workflows"></a>

## Tests

```bash
python3 -m unittest -q
python3 -m unittest discover -s conformance/tests -p 'check_*.py' -q
```

Siehe [tests/README.md](../../tests/README.md) für die Gliederung und optionale Abhängigkeiten und die [Repository-Karte](../repository-map.md) dafür, was jeder Ordner enthält. Die CI führt außerdem Prüfungen für [Finanzregression](https://github.com/Solizardking/Crust/actions/workflows/finance-regression.yml), [native Leistung](https://github.com/Solizardking/Crust/actions/workflows/native-performance.yml) und [Solana-Bereitschaft](https://github.com/Solizardking/Crust/actions/workflows/solana-readiness.yml) aus, wenn sich zugehörige Dateien ändern.

## Sicherheit und Lizenz

Melden Sie Sicherheitsprobleme vertraulich über [SECURITY.md](../../SECURITY.md). Reviewer können mit dem [Audit-Leitfaden](../audit-guide.md) beginnen.

Copyright © 2026 Solana Clawd. Die Sprache und die Werkzeuge stehen unter [Apache 2.0](../../LICENSES/Apache-2.0.txt). Der Crust-Name, das Logo, die Websites und das gehostete Studio nicht. [LICENSING.md](../../LICENSING.md) erklärt die Aufteilung. Crust ist unabhängig von der Solana Foundation und Solana Labs.

**Andere Sprachen:** [English](../../README.md) · [Español](README.es.md) · [Français](README.fr.md) · [中文](README.zh-CN.md) · [日本語](README.ja.md) · [한국어](README.ko.md). Übersetzungen können hinter dieser Seite zurückliegen.
