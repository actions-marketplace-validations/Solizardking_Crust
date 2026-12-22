<p align="center">
  <img src="../assets/readme-hero.svg" alt="Crust. Escriba la especificación. Compruebe la evidencia. La especificación usdc_checkout tiene 3 de 3 obligaciones demostradas a nivel de modelo." width="100%">
</p>

<p align="center">
  <a href="https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml/badge.svg" alt="Preview checks"></a>
  <a href="https://github.com/Solizardking/Crust/actions/workflows/x402-settlement.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/x402-settlement.yml/badge.svg" alt="x402 settlement"></a>
  <a href="https://github.com/Solizardking/Crust/actions/workflows/ctc1-developer-preview.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/ctc1-developer-preview.yml/badge.svg" alt="CTC1 developer preview"></a>
</p>

<p align="center">
  <a href="#quickstart"><strong>Inicio rápido</strong></a>
  · <a href="#what-is-proved">Qué está demostrado</a>
  · <a href="#benchmarks">Mediciones</a>
  · <a href="../INDEX.md">Documentación</a>
  · <a href="https://crust.trade">Sitio web</a>
</p>

# Crust

Crust es un lenguaje y un conjunto de herramientas para programas de Solana cuyas reglas se pueden comprobar. Escriba las reglas en un archivo `.crust` y Lean 4 las demuestra. Por separado, compile los programas admitidos a binarios sBPF v3 pequeños, compruebe esos binarios y genere clientes en Rust y TypeScript.

Cada resultado incluye un recibo que indica qué se comprobó y qué no.

> [!IMPORTANT]
> Crust es una vista previa para desarrolladores y es software propietario. Cualquiera puede ejecutarlo gratis para evaluarlo, según la [licencia de evaluación](../../EVALUATION-LICENSE.md) (en inglés). El uso en producción, con fondos reales o la redistribución requieren permiso por escrito.

## Un ejemplo

Según esta regla de pago, un pedido solo se da por cumplido cuando el pago es final, coinciden el mint, el comerciante y la referencia, y el importe es exacto:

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

## Inicio rápido

Ejecute estos comandos desde la raíz del repositorio. Necesita Python 3.10 o posterior. No hace falta una cartera ni un punto de acceso RPC.

**1. Compruebe una especificación.** Solo usa la biblioteca estándar de Python.

```bash
./crust check chains/demos/usdc_checkout.crust
```

**2. Demuéstrela.** Instale Lean 4.36.0, la versión indicada en [`lean-toolchain`](../../lean-toolchain), y después:

```bash
./crust prove chains/demos/usdc_checkout.crust --out /tmp/usdc.json
./crust verify /tmp/usdc.json
```

**3. Compile un programa y compruebe sus bytes.** Necesita la máquina virtual de pruebas de Solana y el solucionador Z3:

```bash
python3 -m pip install --only-binary=:all: -r native/requirements-replay.txt
python3 -m pip install z3-solver
./crust compile native/examples/counter.crust --target sbpf-counter --out /tmp/counter.so
./crust verify-artifact /tmp/counter.so --abi counter --spec counter.crust --out /tmp/counter.json
```

**4. Genere clientes** a partir de una ABI de Crust, una IDL de Anchor o un manifiesto de Rootbit:

```bash
./crust client-gen sdk/x402-settlement/abi.json --out-dir /tmp/x402-clients
```

También hay una [guía rápida en inglés sencillo](../../GETTING_STARTED.md) y una [guía para agentes de IA](../../CRUST.md).

## Cómo encaja todo

<p align="center">
  <img src="../assets/readme-lanes.svg" alt="Tres flujos separados. Demostrar el modelo: especificación, prove, recibo, verify. Compilar y comprobar el programa: kernel, compile, verify-artifact, bench. Generar clientes: ABI o IDL, idl-export, client-gen." width="100%">
</p>

Son flujos separados. Demostrar una especificación no la compila, y compilar un programa no lo demuestra. La compilación nativa acepta [14 formas concretas de programa](../language.md), no cualquier código Crust. Para verlas, ejecute `./crust build --list-targets`.

| Quiero | Comando | Guía |
| --- | --- | --- |
| Demostrar las reglas de una especificación | `crust prove`, `crust verify` | [Herramientas](../crust-toolchain.md) |
| Encontrar o descartar un error en una función C | `crust prove-c`, `crust verify-c` | [Ejemplo de Crust-C](../../fixtures/crust-c/swap_quote/README.md) |
| Compilar un programa sBPF v3 | `crust compile` | [Lenguaje y destinos](../language.md) |
| Comprobar un `.so` compilado | `crust verify-artifact` | [Verificar un artefacto](../verify-artifact.md) |
| Ver en qué se gastan las unidades de cómputo | `crust cu-report`, `crust bench` | [Informe de CU](../cu-report.md), [bench](../crust-bench.md) |
| Convertir IDL y generar clientes | `crust idl-import`, `idl-export`, `client-gen` | [IDL](../anchor-idl.md), [clientes](../client-gen.md) |
| Trabajar con programas de Rootbit | `crust rootbit-compile`, `rootbit-audit` | [Puente con Rootbit](../rootbit-bridge.md) |

<a id="what-is-proved"></a>

## Qué está demostrado

Una demostración solo cubre lo que nombra. Estos son los tipos de evidencia de este repositorio y el límite de cada uno.

| Evidencia | Qué cubre | Qué no cubre | Ejemplo |
| --- | --- | --- | --- |
| **Demostración del modelo** | Lean 4 comprueba afirmaciones sobre la especificación | El programa compilado | [Liquidación x402](../x402-settlement.md): 19 de 19 obligaciones |
| **Demostración del subconjunto de C** | Lean 4 comprueba una función C en el modelo C11 de Crust | El código máquina de un compilador de C | [`swap_quote`](../../fixtures/crust-c/swap_quote/README.md): encuentra un error de desbordamiento y demuestra la corrección |
| **Comprobación del bytecode** | Z3 no encuentra ninguna entrada en la que el ELF y su especificación difieran | Unidades de cómputo, llamadas al sistema, CPI, el entorno de ejecución | Counter y [dos operaciones financieras](../../verify/receipts/finance-proofs.json), además de los opcodes desconocidos |
| **Demostración de un ELF exacto** | Lean 4 comprueba un programa de transferencia concreto de 880 bytes | El cargador y las reglas de sBPF que da por supuestas | [Transferencia CTC1](../crust-token-native.md) |
| **Medición local** | Unidades de cómputo con las entradas indicadas en una máquina virtual de pruebas | Otras entradas, comisiones, comportamiento en la red real | [Mediciones](#benchmarks) |

El compilador en sí no está verificado y nada de esto es una auditoría de seguridad.

<a id="native-solana-compute"></a>

<a id="benchmarks"></a>

## Mediciones

<p align="center">
  <img src="../assets/readme-bench.svg" alt="Media de unidades de cómputo, menos es mejor. Transferencia de token: Crust 95, Pinocchio 127. Finanzas: Crust 110.4, Rootbit 139.9. Draft AMM con pool de 500K: Crust 73, Rootbit 121." width="100%">
</p>

Media de unidades de cómputo en las transferencias de token aceptadas, en todos los casos financieros y en los swaps del AMM. Cada fila es un programa distinto con sus propias pruebas, así que no compare unas filas con otras.

| Programa | Crust | Comparado con | Resultado | Evidencia |
| --- | ---: | ---: | --- | --- |
| Transferencia de token | **95 CU**, 880 B | Pinocchio 0.10.2: 127 CU, 1,688 B | 147 casos por compilación | [Método](../../benchmarks/ctc1-pinocchio/README.md) |
| 14 operaciones financieras | **110.4 CU**, 9,952 B | Rootbit v2.5.0: 237.2 CU, 10,248 B | Menor en los 140,000 casos | [Recibo](../../native/receipts/finance-full-14-op.json) |
| Draft AMM, pools de 500K a 5T | **73.0 a 174.0 CU**, 4,744 B | Rootbit v3.5 candidate: 121.0 a 180.2 CU | 771 menores, 29 iguales, 0 mayores | [Recibo](../../native/receipts/draft-amm-802.json) |

Tenga en cuenta estos límites al citar las cifras:

- **La comparación del AMM usa dos versiones de la máquina virtual.** Crust se ejecutó en solders 0.29.0. Las cifras de Rootbit proceden de un [conjunto de datos de 0sumTX](https://github.com/0sumTX/rootbit-amm-replay/blob/443a66affb037ba8a357e188c9227373f999d4f2/results/pool-sizes.csv) publicado y medido con LiteSVM 0.13.1.
- **La comparación financiera es con un Rootbit anterior.** No se midieron versiones posteriores.
- **La transferencia de token es un solo programa muy concreto,** no una comparación de frameworks completos.

<details>
<summary><strong>Resultados de Draft AMM por tamaño de pool</strong></summary>

Cada tamaño tiene 100 swaps. Con dos swaps límite adicionales, en 2^32 − 1 y 2^32, el recibo llega a 802. Cuestan 72 y 80 CU, frente a 118 de Rootbit en ambos.

| Pool, cada lado | CU media de Crust | CU media de Rootbit | Menor / igual / mayor |
| --- | ---: | ---: | ---: |
| 500K | 73.00 | 121.00 | 100 / 0 / 0 |
| 5M | 73.00 | 121.00 | 100 / 0 / 0 |
| 50M | 73.00 | 121.00 | 100 / 0 / 0 |
| 500M | 73.00 | 121.00 | 100 / 0 / 0 |
| 5B | 78.04 | 121.00 | 100 / 0 / 0 |
| 50B | 158.35 | 176.25 | 100 / 0 / 0 |
| 500B | 171.01 | 179.37 | 91 / 9 / 0 |
| 5T | 173.95 | 180.16 | 80 / 20 / 0 |

SHA-256 del ELF: `c30498e7d726846a1e931466e968a7621089cec0ffe44e4b5df8890a5612f56c`. [Reproduzca la ejecución](../../benchmarks/draft-amm-802/README.md) o repita el conjunto menor del repositorio con `./crust bench draft-amm`.

</details>

## Qué hay en el repositorio

| Ruta | Contenido |
| --- | --- |
| [`crustcli/`](../../crustcli/), [`compiler/`](../../compiler/) | El comando `crust`, el analizador sintáctico, el verificador de tipos y los generadores sBPF |
| [`chains/`](../../chains/) | Especificaciones para Solana, Bitcoin, Ethereum, Zcash y Cardano. Las cuatro distintas de Solana son solo modelos |
| [`native/`](../../native/) | Fuentes de ejemplo sBPF, modelos de Lean y recibos de mediciones |
| [`verify/`](../../verify/) | El verificador de bytecode |
| [`crust_c/`](../../crust_c/) | El analizador y demostrador del subconjunto de C11 |
| [`sdk/`](../../sdk/) | Clientes generados para la liquidación x402 y el token CTC1 |
| [`fixtures/rootbit-abi-1/`](../../fixtures/rootbit-abi-1/) | Datos de prueba de Rootbit: [v1](../../fixtures/rootbit-abi-1/v1/ABI-SUBSET.md) para el adaptador y [v2](../../fixtures/rootbit-abi-1/v2/README.md) exportado por el compilador de Rootbit |
| [`studio/`](../../studio/), [`editors/vscode/`](../../editors/vscode/README.md) | Un editor local en el navegador y compatibilidad con VS Code |

¿Viene de otra cadena? Empiece por [esta guía](../COMING-FROM.md). Todo lo demás está en el [índice de la documentación](../INDEX.md).

## Despliegue

Los comandos para demostrar, compilar, comprobar y medir se ejecutan en local y nunca firman ni envían una transacción.

`crust solana` es la excepción. Puede crear un par de claves, pedir SOL de prueba y desplegar un programa compilado en EdgeNet, Devnet o Mainnet. Los despliegues en Mainnet exigen `--confirm-mainnet`. Los destinos nativos son experimentales y no están auditados, así que no ponga fondos reales en ellos.

<a id="ci-workflows"></a>

## Pruebas

```bash
python3 -m unittest -q
python3 -m unittest discover -s conformance/tests -p 'check_*.py' -q
```

La integración continua también ejecuta comprobaciones de [regresión financiera](https://github.com/Solizardking/Crust/actions/workflows/finance-regression.yml), [rendimiento nativo](https://github.com/Solizardking/Crust/actions/workflows/native-performance.yml) y [preparación para Solana](https://github.com/Solizardking/Crust/actions/workflows/solana-readiness.yml). Algunas solo se ejecutan cuando cambian archivos relacionados.

## Comentarios, seguridad y licencia

Las ideas y los informes de errores son bienvenidos en [issues](https://github.com/Solizardking/Crust/issues). Las contribuciones de código requieren antes un acuerdo por escrito, como explica [CONTRIBUTING.md](../../CONTRIBUTING.md). Comunique los problemas de seguridad en privado mediante [SECURITY.md](../../SECURITY.md).

Copyright © 2026 Solana Clawd. Todos los derechos reservados. Crust es software propietario y la visibilidad pública no es una licencia de uso. Crust es independiente de Solana Foundation y Solana Labs.

**Otros idiomas:** [English](../../README.md) · [Deutsch](../../README.de.md) · [Français](README.fr.md) · [中文](README.zh-CN.md) · [日本語](README.ja.md) · [한국어](README.ko.md). Esta página es una traducción y puede ir por detrás de la versión inglesa. Si hay diferencias, prevalece la versión inglesa.
