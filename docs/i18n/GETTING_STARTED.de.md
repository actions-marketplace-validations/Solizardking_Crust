<p align="center">
  <img src="../assets/readme-hero.svg" alt="Crust. Schreiben Sie die Spec. Prüfen Sie die Belege. Für die Spec usdc_checkout sind 3 von 3 Obligationen auf Modellebene bewiesen." width="100%">
</p>

# Crust-Schnellstart in einfachem Deutsch

Diese Seite verwendet kurze Sätze. Die vollständige Seite ist das [README](README.de.md).

**Andere Sprachen:** [English](../../GETTING_STARTED.md) · [日本語](GETTING_STARTED.ja.md)

> [!IMPORTANT]
> Die Crust-Sprache und die Werkzeuge sind unter [Apache 2.0](../../LICENSING.md) frei nutzbar, auch kommerziell. Crust ist nicht auditiert, vertrauen Sie ihm also noch keine echten Vermögenswerte an.

## Was Crust tut

Crust hat drei getrennte Aufgaben:

1. Es beweist Regeln. Sie schreiben die Regeln in eine `.crust`-Datei. Lean 4 prüft sie.
2. Es baut kleine Solana-Programme und prüft ihre Bytes.
3. Es erzeugt Rust- und TypeScript-Clients.

Ein Beweis der Regeln ist kein Beweis des Programms. Um das Programm zu prüfen, verwenden Sie Schritt 4.

<p align="center">
  <img src="../assets/readme-lanes.svg" alt="Drei getrennte Abläufe: das Modell beweisen, das Programm bauen und prüfen, und Clients erzeugen." width="100%">
</p>

## Begriffe

| Begriff | Englisch | Bedeutung |
| --- | --- | --- |
| Spec | spec | Eine `.crust`-Datei. Sie legt fest, was gelten muss. |
| Obligation | obligation | Eine einzelne Aussage in einer Spec. Lean prüft sie. |
| Receipt | receipt | Eine JSON-Datei. Sie hält fest, was geprüft wurde. |
| ELF | ELF | Die kompilierte Programmdatei. Ihr Name endet auf `.so`. |
| IDL | IDL | Eine JSON-Beschreibung von Instruktionen, Konten und Fehlern. |
| Client | client | Erzeugter Code, der eine Instruktion vorbereitet. Er signiert und sendet nichts. |
| CU | compute units | Compute Units. Sie messen, wie viel Arbeit ein Solana-Programm leistet. |

## Der schnellste Start

Machen Sie die [Fünf-Minuten-Anleitung](../FIVE-MINUTES.md). Sie schreiben die Regeln, kompilieren ein Solana-Programm und beweisen es. Sie brauchen kein Lean. Die Schritte auf dieser Seite sind für Specs und für die älteren festen Programme.

<a id="install"></a>

## 1. Installieren

Verwenden Sie Python 3.10 oder neuer. Führen Sie jeden Befehl aus dem Repository-Wurzelverzeichnis aus. Sie brauchen keine Wallet und keinen RPC-Endpunkt.

Installieren Sie Lean 4.36.0 für Schritt 2 und Schritt 3. Die Version steht in [`lean-toolchain`](../../lean-toolchain).

Installieren Sie diese Pakete für Schritt 4 und Schritt 6:

```bash
python3 -m pip install --only-binary=:all: -r native/requirements-replay.txt
python3 -m pip install z3-solver==5.5.0
```

<a id="prove"></a>

## 2. Eine Spec beweisen

```bash
./crust prove chains/demos/usdc_checkout.crust --out /tmp/usdc.json
```

Die letzte Zeile muss `VERIFIED: 3/3 obligations proved (model-level)` lauten. „Model-level" (Modellebene) bedeutet, dass der Beweis die Spec betrifft.

<a id="verify"></a>

## 3. Den Receipt verifizieren

```bash
./crust verify /tmp/usdc.json
```

Dieser Befehl führt die Lean-Prüfung erneut aus. Exit-Code 0 bedeutet, dass der Receipt korrekt ist.

<a id="artifact"></a>

## 4. Ein Programm bauen und seine Bytes prüfen

```bash
./crust compile native/examples/counter.crust --target sbpf-counter --out /tmp/counter.so
./crust verify-artifact /tmp/counter.so --abi counter --spec counter.crust --out /tmp/counter.json
```

Die Ausgabe muss `symbolic: proved` und `bytecode_verified: True` enthalten. Dieses Ergebnis gilt nur für diese Datei. Es deckt keine Compute Units ab und auch nicht die Teile von Solana, die Crust nicht modelliert.

Crust kann 14 Programmformen bauen. Um sie zu sehen, führen Sie `./crust build --list-targets` aus.

<a id="export"></a>

## 5. Clients erzeugen

```bash
./crust idl-export sdk/x402-settlement/abi.json --format anchor --out /tmp/x402.idl.json
./crust client-gen sdk/x402-settlement/abi.json --out-dir /tmp/x402-clients
```

Der erste Befehl schreibt eine Anchor-IDL. Der zweite Befehl schreibt einen Rust-Client, einen `no_std`-CPI-Helfer und einen TypeScript-Client.

Crust liest auch Anchor-IDLs und Rootbit-Manifeste. Siehe [IDL-Import und -Export](../anchor-idl.md) und [Client-Erzeugung](../client-gen.md).

<a id="benchmark"></a>

## 6. Compute Units messen

```bash
./crust bench draft-amm
```

Dieser Befehl führt das Programm in einer lokalen Test-VM aus. Die Zahlen gelten nur für die aufgeführten Eingaben. Es sind keine Netzwerkgebühren.

Die Vergleiche mit anderen Werkzeugen und ihre Grenzen stehen im [README](README.de.md#benchmarks).

## Bevor Sie deployen

Die Befehle auf dieser Seite laufen lokal. Sie signieren keine Transaktion und senden keine.

`crust solana deploy` ist anders. Es kann ein Programm auf EdgeNet, Devnet oder Mainnet bringen. Die Programme sind experimentell und nicht auditiert. Verwenden Sie kein echtes Geld mit ihnen.

## Weiter geht es

- [README](README.de.md): was bewiesen ist und was nicht
- [Dokumentationsindex](../INDEX.md)
- [Von einer anderen Chain kommend](../COMING-FROM.md)

Diese Seite ist eine Übersetzung und kann älter sein als die englische Fassung. Bei Unterschieden gilt die [englische Fassung](../../GETTING_STARTED.md).
