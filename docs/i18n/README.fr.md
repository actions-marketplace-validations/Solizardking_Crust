<p align="center">
  <img src="../assets/readme-hero.svg" alt="Crust. Écrivez la spécification. Vérifiez les preuves. La spécification usdc_checkout a 3 obligations sur 3 prouvées au niveau du modèle." width="100%">
</p>

<p align="center">
  <a href="https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml/badge.svg" alt="Preview checks"></a>
  <a href="https://github.com/Solizardking/Crust/actions/workflows/x402-settlement.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/x402-settlement.yml/badge.svg" alt="x402 settlement"></a>
  <a href="https://github.com/Solizardking/Crust/actions/workflows/ctc1-developer-preview.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/ctc1-developer-preview.yml/badge.svg" alt="CTC1 developer preview"></a>
</p>

<p align="center">
  <a href="#quickstart"><strong>Démarrage rapide</strong></a>
  · <a href="#what-is-proved">Ce qui est prouvé</a>
  · <a href="#benchmarks">Mesures</a>
  · <a href="../INDEX.md">Documentation</a>
  · <a href="https://crust.trade">Site web</a>
</p>

# Crust

Crust est un langage et une chaîne d'outils pour des programmes Solana dont on peut vérifier les règles. Écrivez les règles dans un fichier `.crust` et Lean 4 les prouve. Séparément, compilez les programmes pris en charge en petits binaires sBPF v3, contrôlez ces binaires et générez des clients Rust et TypeScript.

Chaque résultat est accompagné d'un reçu qui indique ce qui a été vérifié et ce qui ne l'a pas été.

> [!IMPORTANT]
> Crust est une version préliminaire pour développeurs, sous licence propriétaire. Chacun peut l'exécuter gratuitement pour l'évaluer, selon la [licence d'évaluation](../../EVALUATION-LICENSE.md) (en anglais). L'usage en production, avec des fonds réels, ou la redistribution demandent une autorisation écrite.

## Un exemple

Selon cette règle de paiement, une commande n'est honorée que si le paiement est final, si le mint, le marchand et la référence correspondent, et si le montant est exact :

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

## Démarrage rapide

Lancez ces commandes depuis la racine du dépôt. Il vous faut Python 3.10 ou plus récent. Aucun portefeuille ni point d'accès RPC n'est nécessaire.

**1. Contrôlez une spécification.** La bibliothèque standard de Python suffit.

```bash
./crust check chains/demos/usdc_checkout.crust
```

**2. Prouvez-la.** Installez Lean 4.36.0, la version indiquée dans [`lean-toolchain`](../../lean-toolchain), puis :

```bash
./crust prove chains/demos/usdc_checkout.crust --out /tmp/usdc.json
./crust verify /tmp/usdc.json
```

**3. Compilez un programme et vérifiez ses octets.** Il faut la machine virtuelle de test Solana et le solveur Z3 :

```bash
python3 -m pip install --only-binary=:all: -r native/requirements-replay.txt
python3 -m pip install z3-solver
./crust compile native/examples/counter.crust --target sbpf-counter --out /tmp/counter.so
./crust verify-artifact /tmp/counter.so --abi counter --spec counter.crust --out /tmp/counter.json
```

**4. Générez des clients** à partir d'une ABI Crust, d'une IDL Anchor ou d'un manifeste Rootbit :

```bash
./crust client-gen sdk/x402-settlement/abi.json --out-dir /tmp/x402-clients
```

Il existe aussi un [guide rapide en anglais simple](../../GETTING_STARTED.md) et un [guide pour les agents d'IA](../../CRUST.md).

## Vue d'ensemble

<p align="center">
  <img src="../assets/readme-lanes.svg" alt="Trois processus séparés. Prouver le modèle : spécification, prove, reçu, verify. Compiler et vérifier le programme : noyau, compile, verify-artifact, bench. Générer des clients : ABI ou IDL, idl-export, client-gen." width="100%">
</p>

Ces processus sont séparés. Prouver une spécification ne la compile pas, et compiler un programme ne le prouve pas. La compilation native accepte [14 formes précises de programme](../language.md), pas n'importe quel code Crust. Pour les lister : `./crust build --list-targets`.

| Je veux | Commande | Guide |
| --- | --- | --- |
| Prouver les règles d'une spécification | `crust prove`, `crust verify` | [Chaîne d'outils](../crust-toolchain.md) |
| Trouver ou exclure un bug dans une fonction C | `crust prove-c`, `crust verify-c` | [Exemple Crust-C](../../fixtures/crust-c/swap_quote/README.md) |
| Compiler un programme sBPF v3 | `crust compile` | [Langage et cibles](../language.md) |
| Vérifier un `.so` compilé | `crust verify-artifact` | [Vérifier un artefact](../verify-artifact.md) |
| Voir où partent les unités de calcul | `crust cu-report`, `crust bench` | [Rapport CU](../cu-report.md), [bench](../crust-bench.md) |
| Convertir des IDL et générer des clients | `crust idl-import`, `idl-export`, `client-gen` | [IDL](../anchor-idl.md), [clients](../client-gen.md) |
| Travailler avec des programmes Rootbit | `crust rootbit-compile`, `rootbit-audit` | [Pont Rootbit](../rootbit-bridge.md) |

<a id="what-is-proved"></a>

## Ce qui est prouvé

Une preuve ne couvre que ce qu'elle nomme. Voici les types d'éléments probants de ce dépôt et la limite de chacun.

| Élément probant | Ce qu'il couvre | Ce qu'il ne couvre pas | Exemple |
| --- | --- | --- | --- |
| **Preuve du modèle** | Lean 4 vérifie des énoncés sur la spécification | Le programme compilé | [Règlement x402](../x402-settlement.md) : 19 obligations sur 19 |
| **Preuve du sous-ensemble C** | Lean 4 vérifie une fonction C dans le modèle C11 de Crust | Le code machine d'un compilateur C | [`swap_quote`](../../fixtures/crust-c/swap_quote/README.md) : trouve un dépassement et prouve la correction |
| **Contrôle du bytecode** | Z3 ne trouve aucune entrée pour laquelle l'ELF et sa spécification divergent | Unités de calcul, appels système, CPI, environnement d'exécution | Counter et [deux opérations financières](../../verify/receipts/finance-proofs.json), ainsi que les opcodes inconnus |
| **Preuve d'un ELF exact** | Lean 4 vérifie un programme de transfert précis de 880 octets | Le chargeur et les règles sBPF supposées | [Transfert CTC1](../crust-token-native.md) |
| **Mesure locale** | Unités de calcul pour les entrées indiquées dans une machine virtuelle de test | Toute autre entrée, les frais, le comportement sur le réseau réel | [Mesures](#benchmarks) |

Le compilateur lui-même n'est pas vérifié, et rien de tout cela n'est un audit de sécurité.

<a id="native-solana-compute"></a>

<a id="benchmarks"></a>

## Mesures

<p align="center">
  <img src="../assets/readme-bench.svg" alt="Moyenne d'unités de calcul, moins c'est mieux. Transfert de token : Crust 95, Pinocchio 127. Finance : Crust 110.4, Rootbit 139.9. Draft AMM avec un pool de 500K : Crust 73, Rootbit 121." width="100%">
</p>

Moyenne d'unités de calcul pour les transferts de token acceptés, pour tous les cas financiers et pour les swaps de l'AMM. Chaque ligne est un programme différent avec ses propres tests : ne comparez donc pas les lignes entre elles.

| Programme | Crust | Comparé à | Résultat | Élément probant |
| --- | ---: | ---: | --- | --- |
| Transfert de token | **95 CU**, 880 B | Pinocchio 0.10.2: 127 CU, 1,688 B | 147 cas par binaire | [Méthode](../../benchmarks/ctc1-pinocchio/README.md) |
| 14 opérations financières | **110.4 CU**, 9,952 B | Rootbit v2.5.0: 237.2 CU, 10,248 B | Plus bas dans les 140,000 cas | [Reçu](../../native/receipts/finance-full-14-op.json) |
| Draft AMM, pools de 500K à 5T | **73.0 à 174.0 CU**, 4,744 B | Rootbit v3.5 candidate : 121.0 à 180.2 CU | 771 plus bas, 29 égaux, 0 plus haut | [Reçu](../../native/receipts/draft-amm-802.json) |

Ces limites comptent si vous citez les chiffres :

- **La comparaison de l'AMM utilise deux versions de la machine virtuelle.** Crust a tourné sur solders 0.29.0. Les chiffres de Rootbit viennent d'un [jeu de données 0sumTX](https://github.com/0sumTX/rootbit-amm-replay/blob/443a66affb037ba8a357e188c9227373f999d4f2/results/pool-sizes.csv) publié et mesuré avec LiteSVM 0.13.1.
- **La comparaison financière porte sur un Rootbit plus ancien.** Les versions suivantes n'ont pas été mesurées.
- **Le transfert de token est un seul programme très ciblé,** pas une comparaison de frameworks entiers.

<details>
<summary><strong>Résultats de Draft AMM par taille de pool</strong></summary>

Chaque taille compte 100 swaps. Avec deux swaps limites de plus, à 2^32 − 1 et 2^32, le reçu en compte 802. Ils coûtent 72 et 80 CU, contre 118 pour Rootbit dans les deux cas.

| Pool, chaque côté | CU moyen de Crust | CU moyen de Rootbit | Plus bas / égal / plus haut |
| --- | ---: | ---: | ---: |
| 500K | 73.00 | 121.00 | 100 / 0 / 0 |
| 5M | 73.00 | 121.00 | 100 / 0 / 0 |
| 50M | 73.00 | 121.00 | 100 / 0 / 0 |
| 500M | 73.00 | 121.00 | 100 / 0 / 0 |
| 5B | 78.04 | 121.00 | 100 / 0 / 0 |
| 50B | 158.35 | 176.25 | 100 / 0 / 0 |
| 500B | 171.01 | 179.37 | 91 / 9 / 0 |
| 5T | 173.95 | 180.16 | 80 / 20 / 0 |

SHA-256 de l'ELF : `c30498e7d726846a1e931466e968a7621089cec0ffe44e4b5df8890a5612f56c`. [Reproduisez l'exécution](../../benchmarks/draft-amm-802/README.md) ou rejouez le jeu réduit du dépôt avec `./crust bench draft-amm`.

</details>

## Contenu du dépôt

| Chemin | Contenu |
| --- | --- |
| [`crustcli/`](../../crustcli/), [`compiler/`](../../compiler/) | La commande `crust`, l'analyseur, le vérificateur de types et les générateurs sBPF |
| [`chains/`](../../chains/) | Spécifications pour Solana, Bitcoin, Ethereum, Zcash et Cardano. Les quatre autres que Solana sont uniquement des modèles |
| [`native/`](../../native/) | Sources d'exemple sBPF, modèles Lean et reçus de mesure |
| [`verify/`](../../verify/) | Le vérificateur de bytecode |
| [`crust_c/`](../../crust_c/) | L'analyseur et prouveur du sous-ensemble C11 |
| [`sdk/`](../../sdk/) | Clients générés pour le règlement x402 et le token CTC1 |
| [`fixtures/rootbit-abi-1/`](../../fixtures/rootbit-abi-1/) | Jeux de test Rootbit : [v1](../../fixtures/rootbit-abi-1/v1/ABI-SUBSET.md) pour l'adaptateur, [v2](../../fixtures/rootbit-abi-1/v2/README.md) exporté par le compilateur de Rootbit |
| [`studio/`](../../studio/), [`editors/vscode/`](../../editors/vscode/README.md) | Un éditeur local dans le navigateur et la prise en charge de VS Code |

Vous venez d'une autre chaîne ? Commencez par [ce guide](../COMING-FROM.md). Tout le reste est dans l'[index de la documentation](../INDEX.md).

## Déploiement

Les commandes de preuve, de compilation, de vérification et de mesure s'exécutent en local et ne signent ni n'envoient jamais de transaction.

`crust solana` est l'exception. Cette commande peut créer une paire de clés, demander des SOL de test et déployer un programme compilé sur EdgeNet, Devnet ou Mainnet. Un déploiement sur Mainnet exige `--confirm-mainnet`. Les cibles natives sont expérimentales et non auditées : n'y placez pas de fonds réels.

<a id="ci-workflows"></a>

## Tests

```bash
python3 -m unittest -q
python3 -m unittest discover -s conformance/tests -p 'check_*.py' -q
```

L'intégration continue lance aussi des contrôles de [régression financière](https://github.com/Solizardking/Crust/actions/workflows/finance-regression.yml), de [performance native](https://github.com/Solizardking/Crust/actions/workflows/native-performance.yml) et de [préparation à Solana](https://github.com/Solizardking/Crust/actions/workflows/solana-readiness.yml). Certains ne tournent que lorsque les fichiers concernés changent.

## Retours, sécurité et licence

Les idées et les rapports de bug sont bienvenus dans les [issues](https://github.com/Solizardking/Crust/issues). Toute contribution de code demande d'abord un accord écrit, comme l'explique [CONTRIBUTING.md](../../CONTRIBUTING.md). Signalez les problèmes de sécurité en privé via [SECURITY.md](../../SECURITY.md).

Copyright © 2026 Solana Clawd. Tous droits réservés. Crust est propriétaire, et la visibilité publique n'est pas une licence d'utilisation. Crust est indépendant de la Solana Foundation et de Solana Labs.

**Autres langues :** [English](../../README.md) · [Deutsch](../../README.de.md) · [Español](README.es.md) · [中文](README.zh-CN.md) · [日本語](README.ja.md) · [한국어](README.ko.md). Cette page est une traduction et peut être en retard sur la version anglaise. En cas de différence, la version anglaise fait foi.
