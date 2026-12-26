<h1 align="center">Crust</h1>

<p align="center"><strong>Un lenguaje para programas de Solana cuyas reglas puedes comprobar.</strong></p>

<p align="center">
  <a href="https://studio.crust.trade/#program=agent_budget"><strong>Pruébalo en tu navegador</strong></a>
  · <a href="#quickstart"><strong>Inicio rápido</strong></a>
  · <a href="../INDEX.md">Documentación</a>
  · <a href="#benchmarks">Mediciones</a>
  · <a href="https://bounty.crust.trade/contribute"><strong>Contribuir</strong></a>
  · <a href="https://crust.trade">Sitio web</a>
  · <a href="https://x.ai/bot/ndRfSS3Jj4l3F8qHm-5KO"><strong>Obtén Crust Bot en Grok</strong></a>
  · <a href="https://discord.gg/GHHR4vXNk">Discord</a>
  · <a href="https://x.com/crustlanguage">X</a>
</p>

<p align="center">
  <a href="https://bounty.crust.trade/contribute"><img src="https://bounty.crust.trade/api/board.svg" alt="Tablero de recompensas de Crust en vivo: espacios abiertos, activos, aceptados y pagados, y las cuentas de GitHub que trabajan en ellos. Los mismos datos están en BOUNTIES.md." width="100%"></a>
</p>

<p align="center">
  <a href="https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml/badge.svg" alt="Preview checks"></a>
  <a href="https://github.com/Solizardking/Crust/actions/workflows/x402-settlement.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/x402-settlement.yml/badge.svg" alt="x402 settlement"></a>
  <a href="https://github.com/Solizardking/Crust/actions/workflows/ctc1-developer-preview.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/ctc1-developer-preview.yml/badge.svg" alt="CTC1 developer preview"></a>
</p>

Escribe un programa y sus reglas en un solo archivo `.crust`. Crust lo compila a sBPF v3 y demuestra las reglas sobre los bytes compilados con el solucionador Z3. Cada resultado viene con un recibo que dice qué se comprobó y qué no.

> [!IMPORTANT]
> Crust es una vista previa para desarrolladores. Es código abierto bajo [Apache 2.0](../../LICENSING.md), también para uso comercial. No ha sido auditado de forma independiente, así que no confíes en él con fondos reales todavía.

## Véalo en acción

Un límite de gasto para un agente de IA. [Ábrelo en Studio](https://studio.crust.trade/#program=agent_budget), demuéstralo y luego rompe una regla:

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

`crust program` demuestra cada `always` y cada `ensure` para todas las entradas posibles, o te muestra una entrada que rompe alguno. Esto forma parte del [programa de inicio](../../examples/programs/agent_budget.crust).

<a id="crust-for-solanasvm-developers"></a>

<a id="quickstart"></a>

## Inicio rápido

Linux o macOS, Python 3.10 o más reciente. No se necesita monedero ni endpoint RPC.

```bash
curl -fsSL https://crust.trade/install.sh | sh
crust new solana-program --out my_program.crust
crust program my_program.crust --out-dir build
```

Obtienes el programa, su IDL y un recibo de la demostración. [`install.sh`](../../install.sh) instala solo para el usuario actual y nunca usa sudo. Añade `-s -- --lean` para las especificaciones Lean, o `-s -- --uninstall` para eliminarlo.

Desde una copia del repositorio, usa `./crust` e instala el solucionador tú mismo:

```bash
python3 -m pip install z3-solver==5.5.0
./crust new solana-program --out my_program.crust
./crust program my_program.crust --out-dir build
```

| Siguiente paso | Guía |
| --- | --- |
| Nuevo en Solana | [Empieza aquí](https://crust.trade/start), [guía para principiantes](../beginners-guide.md), [guía de cinco minutos](../FIVE-MINUTES.md), [inicio rápido en inglés sencillo](../../GETTING_STARTED.md) |
| Vienes de otra cadena | [Empieza desde la cadena que conoces](../COMING-FROM.md) |
| Construir una aplicación | [SDK de Python y TypeScript](../../sdk/README.md) |
| Trabajar con un agente de IA | [Runbook](../../CRUST.md), [archivo de skill](../../SKILL.md), o el servidor MCP en `https://crust.trade/mcp` |

## Qué puede hacer

| Quiero | Comando | Guía |
| --- | --- | --- |
| Escribir un programa de Solana y demostrar sus reglas | `crust program` | [Escribir un programa](../write-a-program.md) |
| Demostrar un diseño en Lean 4 antes de escribirlo | `crust prove`, `crust verify` | [Toolchain](../crust-toolchain.md) |
| Encontrar o descartar un error en una función de C | `crust prove-c`, `crust verify-c` | [Ejemplo de Crust-C](../../fixtures/crust-c/swap_quote/README.md) |
| Compilar uno de los 14 destinos nativos sBPF v3 | `crust compile` | [Lenguaje y destinos](../language.md) |
| Comprobar un `.so` compilado | `crust verify-artifact` | [Verificar un artefacto](../verify-artifact.md) |
| Ver a dónde van las unidades de cómputo | `crust cu-report`, `crust bench` | [Informe de CU](../cu-report.md), [bench](../crust-bench.md) |
| Convertir IDL y generar clientes | `crust idl-import`, `idl-export`, `client-gen` | [IDL](../anchor-idl.md), [clientes](../client-gen.md) |
| Trabajar con programas Rootbit | `crust rootbit-compile`, `rootbit-audit` | [Puente Rootbit](../rootbit-bridge.md) |

`crust program` compila y demuestra en un solo paso. Los demás comandos son independientes: demostrar una especificación no la compila, y `crust compile` no demuestra nada.

<details>
<summary><strong>Cómo encajan los flujos separados</strong></summary>

<p align="center">
  <img src="../assets/readme-lanes.svg" alt="Tres flujos separados. Demostrar el modelo: especificación, prove, recibo, verify. Construir y comprobar el programa: kernel, compile, verify-artifact, bench. Generar clientes: ABI o IDL, idl-export, client-gen." width="100%">
  <img src="../assets/readme-hero.svg" alt="La especificación usdc_checkout tiene 3 de 3 obligaciones demostradas a nivel de modelo." width="100%">
</p>

La segunda imagen es [`usdc_checkout.crust`](../../chains/demos/usdc_checkout.crust), una especificación sin programa detrás, comprobada por Lean.

</details>

## Crust Model Check

Ejecuta [Crust Model Check](https://github.com/marketplace/actions/crust-model-check) en cada pull request. Guarda esto como `.github/workflows/crust.yml` y apunta `spec` a tu archivo:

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

El ejemplo fija la acción a un commit concreto. Un `check` correcto informa de `source-check-only` y no ejecuta Lean. La acción también puede compilar especificaciones y demostrar un programa compilado. Para las demostraciones, instala `z3-solver` y establece `require-proved: 'true'`; sin ambas cosas, un resultado positivo no es una demostración. Consulta [la guía de la acción](../github-action.md).

**¿Sin código Crust en tu proyecto?** `mode: receipt` funciona en cualquier repositorio de Solana. Registra lo que construyó cada ejecución y no necesita monedero, clave ni RPC. [Añádelo en un paso](../build-receipt.md#add-it-to-your-repository).

<a id="what-is-proved"></a>

## Qué está demostrado

Una demostración cubre solo aquello que nombra. Estos son los tipos de evidencia de este repositorio, y dónde se detiene cada uno.

| Evidencia | Qué cubre | Qué no cubre | Ejemplo |
| --- | --- | --- | --- |
| **Demostración de programa** | Z3 muestra que los bytes compilados coinciden con tu fuente y que cada regla que escribiste se cumple para todas las entradas | Reglas que no escribiste, unidades de cómputo, el entorno de ejecución | [Escribir un programa](../write-a-program.md#what-is-proved) |
| **Demostración de modelo** | Lean 4 comprueba afirmaciones sobre la especificación | El programa compilado | [Liquidación x402](../x402-settlement.md): 19 de 19 obligaciones |
| **Demostración del subconjunto de C** | Lean 4 comprueba una función de C en el modelo C11 de Crust | El código máquina de un compilador de C | [`swap_quote`](../../fixtures/crust-c/swap_quote/README.md): encuentra un error de desbordamiento y demuestra la corrección |
| **Comprobación de bytecode** | Z3 no encuentra ninguna entrada en la que el ELF y su especificación difieran | Unidades de cómputo, syscalls, CPI, el entorno de ejecución | Counter, y [dos operaciones financieras](../../verify/receipts/finance-proofs.json) más opcodes desconocidos |
| **Demostración de un ELF exacto** | Lean 4 comprueba un programa de transferencia concreto de 880 bytes | El cargador y las reglas de sBPF que presupone | [Transferencia CTC1](../crust-token-native.md) |
| **Medición local** | Unidades de cómputo con entradas enumeradas en una VM de prueba | Cualquier otra entrada, comisiones, comportamiento en la red real | [Mediciones](#benchmarks) |

El compilador en sí no está verificado, y nada de esto es una auditoría de seguridad.

Para verlo en protocolos reales, lee [Protocolos de Solana en Crust](../solana-protocols.md): Percolator, Raydium, Token-2022 y Metaplex, cada uno reproducido junto al código propio del protocolo.

<a id="native-solana-compute"></a>

<a id="benchmarks"></a>

## Mediciones

<p align="center">
  <img src="../assets/readme-bench.svg" alt="Unidades de cómputo medias, cuanto menos mejor. Transferencia de token: Crust 95, Pinocchio 127. Finanzas: Crust 110.4, Rootbit 139.9. AMM borrador con pool de 500K: Crust 73, Rootbit 121." width="100%">
</p>

Unidades de cómputo medias en transferencias de token aceptadas, en todos los casos financieros y en swaps de AMM. Cada fila es un programa distinto con su propio conjunto de pruebas, así que no compares las filas entre sí.

| Programa | Crust | Comparado con | Resultado | Evidencia |
| --- | ---: | ---: | --- | --- |
| Transferencia de token | **95 CU**, 880 B | Pinocchio 0.10.2: 127 CU, 1,688 B | 147 casos por compilación | [Método](../../benchmarks/ctc1-pinocchio/README.md) |
| 14 operaciones financieras | **110.4 CU**, 9,952 B | Rootbit 3.5: 139.9 CU, **8,392 B** | Media más baja; 70,267 más bajas, 30,401 iguales, 39,332 más altas | [Recibo](../../native/receipts/finance-full-14-op-rematch.json) |
| AMM borrador, pools de 500K a 5T | **73.0 a 174.0 CU**, 4,744 B | Rootbit v3.5 candidate: 121.0 a 180.2 CU | 771 más bajas, 29 iguales, 0 más altas | [Recibo](../../native/receipts/draft-amm-802.json) |
| AMM borrador, los mismos 800 swaps | **73.0 a 174.0 CU**, 4,744 B | Rattle v0.4.0: 202.5 a 293.0 CU, 6,904 B | Más bajo en los 800 swaps | [Recibo](../../native/receipts/draft-amm-same-vm.json) |

Antes de citar una cifra:

- **Son mediciones locales de programas individuales,** no comparaciones de lenguajes o frameworks completos.
- **El resultado financiero es una media, no una victoria total.** Crust es más bajo en 8 de 14 operaciones y empata en una. Rootbit 3.5 es más bajo por 0.2 a 1.5 CU en las otras cinco y tiene el binario más pequeño. Consulta [`BENCHMARK.md`](../../BENCHMARK.md#all-14-finance-operations).
- **La prueba del AMM se ejecutó en un solo cliente,** LiteSVM 0.13.1. [0sumTX](https://github.com/0sumTX/rootbit-amm-replay) adaptó los AMM de Rattle y Rootbit a ese cliente, y nuestras lecturas coinciden con las suyas. El binario de Rootbit es más pequeño: 2,392 bytes frente a 4,744.

[Resultados por tamaño de pool](../../benchmarks/draft-amm-802/README.md#results-by-pool-size) · [Mediciones en vivo](https://benchmarks.crust.trade)

## Contribuir

Las recompensas pagan por reproducciones independientes, revisiones e investigación fuera de línea. La tarjeta del principio está en vivo. [La página de contribución](https://bounty.crust.trade/contribute) muestra los espacios abiertos y, una vez que inicias sesión con GitHub, los tuyos. [BOUNTIES.md](../../BOUNTIES.md) es la copia en este repositorio, y el [directorio de contribuidores](https://crust.trade/contributors.html) enlaza el trabajo público de todos.

1. **Pregunta primero.** Lee los términos en el issue de la recompensa y comenta con el espacio y tu plan. Algunos espacios también piden que des una estrella a este repositorio y hagas un fork. Espera a que un mantenedor te active. El trabajo empezado antes de la activación no cuenta para el pago.
2. **Envía evidencia.** Un mantenedor la revisa y publica la aceptación en el issue.
3. **Reclama.** Los pagos se podrán reclamar cuando Crust llegue a 100 recompensas aceptadas. Hasta entonces, el trabajo aceptado sigue aceptado y no tienes que enviar ninguna dirección. Después, envíala en privado en la [página de reclamación](https://bounty.crust.trade/claim). Nunca publiques direcciones de monedero, claves o frases semilla en público.

Aceptado significa aprobado, no pagado. Un PR fusionado no es por sí solo un pago, y no hay depósito en garantía. Las entregas de la ronda 3 vencen el **2027-01-06**.

El código también es bienvenido sin recompensa: [CONTRIBUTING.md](../../CONTRIBUTING.md) contiene los términos.

<a id="crust-launchpad"></a>

## Launchpad

[`examples/launchpad/`](../../examples/launchpad/README.md) es una curva de vinculación experimental escrita en Crust. Z3 muestra que [103 de 103 reglas escritas](../../examples/launchpad/results/proof.json) se cumplen en sus bytes compilados. **No está auditada y es estrictamente NO-GO para mainnet.** No la financies. [launch.crust.trade](https://launch.crust.trade) es solo devnet.

[Beat this curve](https://crust.trade/competition) es una competición abierta de unidades de cómputo, sobre las mismas 20,000 operaciones ([reglas y participaciones](../../examples/launchpad/CHALLENGE.md)). @0sumTX ganó las rondas 1 y 2. Crust lidera la ronda 3, y sus resultados están congelados para que cualquiera pueda reproducirlos. El siguiente objetivo es una compra por debajo de 100.

## Despliegue

Los comandos de demostración, compilación, comprobación y medición se ejecutan localmente y nunca firman ni envían una transacción. `crust solana` es la excepción: puede crear un par de claves, solicitar SOL de prueba y desplegar en EdgeNet, Devnet o Mainnet. Los despliegues en Mainnet requieren `--confirm-mainnet`. Los destinos nativos son experimentales y no están auditados, así que no pongas fondos reales detrás de ellos.

<a id="ci-workflows"></a>

## Pruebas

```bash
python3 -m unittest -q
python3 -m unittest discover -s conformance/tests -p 'check_*.py' -q
```

Consulta [tests/README.md](../../tests/README.md) para la estructura y las dependencias opcionales, y el [mapa del repositorio](../repository-map.md) para saber qué contiene cada carpeta. CI también ejecuta comprobaciones de [regresión financiera](https://github.com/Solizardking/Crust/actions/workflows/finance-regression.yml), [rendimiento nativo](https://github.com/Solizardking/Crust/actions/workflows/native-performance.yml) y [preparación para Solana](https://github.com/Solizardking/Crust/actions/workflows/solana-readiness.yml) cuando cambian los archivos relacionados.

## Seguridad y licencia

Informa de los problemas de seguridad en privado a través de [SECURITY.md](../../SECURITY.md). Quienes revisen pueden empezar por la [guía de auditoría](../audit-guide.md).

Copyright © 2026 Solana Clawd. El lenguaje y las herramientas tienen licencia [Apache 2.0](../../LICENSES/Apache-2.0.txt). El nombre Crust, el logotipo, los sitios web y el Studio alojado no. [LICENSING.md](../../LICENSING.md) explica la división. Crust es independiente de la Solana Foundation y de Solana Labs.

**Otros idiomas:** [English](../../README.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [中文](README.zh-CN.md) · [日本語](README.ja.md) · [한국어](README.ko.md). Las traducciones pueden ir por detrás de esta página.
